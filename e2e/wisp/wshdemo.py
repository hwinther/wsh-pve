#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Boot wshdemo (e2e/3dfx/demo through the software renderer, e2e/3dfx/soft) on wisp's kernel-fb and
check it: -check (the three parts drawn and their probe pixels read back) with a QMP screendump of
the frame left on the screen, whose probes are checked again on the screen; optionally -bench, the
audio signature (-audiotest, recorded with QEMU's wav backend and checked by e2e/audio/wavcheck.py)
and a session driven by keys (Space from the keyboard, Space from the serial console, Esc).

    python3 wshdemo.py --arch sparc32 --binary wshdemo-sparc32 [--display cg3] [--bench 200]
                       [--sound] [--keys]

The binary comes from e2e/3dfx/demo/build-wisp.sh; the kernel is out/<arch>/kernel-fb (build.sh
with TIER_FB=1). Needs mksquashfs, and e2e/audio next to e2e/wisp for --sound (in a container:
/audio next to /wisp).

Copyright (c) 2026 Hans Christian Winther-Sorensen
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from doom import Lines, payload_args
import framebuffer
import run
import sound
import tier2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "audio"))
try:
    import wavcheck  # e2e/audio/wavcheck.py
except ImportError:  # checked when --sound asks for it
    wavcheck = None

PROGRAM = "/data/wshdemo"
RSP = "wshdemo.rsp"
PARTS = ("cube", "tunnel", "plasma")
# wshdemo's per-channel tolerance for its probes (demo.c's TOLERANCE)
TOLERANCE = 24
LAYOUT = re.compile(rb"WSHDEMO: INFO fb (\d+)x(\d+) (8|16|32) bpp, line \d+ bytes, frame (\d+)x(\d+) at (\d+)x")
PROBE = re.compile(rb"WSHDEMO: PROBE (\d+) (\d+) ([0-9a-f]{6})$")
BENCH = re.compile(rb"WSHDEMO: BENCH part=(\w+) frames=(\d+) secs=([\d.]+) fps=([\d.]+)$")
CHECK = re.compile(rb"WSHDEMO: CHECK part=(\w+) (PASS|FAIL)")
EXIT = re.compile(rb"WISP-RUN v=1 exit=(-?\d+) signal=(\d+) ms=\d+")


def response(words):
    """The response file: wshdemo's arguments, one line."""
    return " ".join(words) + "\n"


def build_disk(directory, binary, words):
    """A squashfs data disk with wshdemo and its response file."""
    root = Path(directory) / "data"
    root.mkdir()
    shutil.copyfile(binary, root / "wshdemo")
    (root / "wshdemo").chmod(0o755)
    (root / RSP).write_text(response(words))
    disk = Path(directory) / "wshdemo.squashfs"
    subprocess.run(["mksquashfs", root, disk, "-comp", "xz", "-no-xattrs", "-all-root", "-noappend",
                    "-quiet", "-no-progress"], check=True)
    return disk


def parse_ppm(data):
    """(width, height, pixels) of a binary PPM (QEMU's screendump)."""
    header, dimensions, maximum, pixels = data.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    if header != b"P6" or maximum != b"255" or len(pixels) != width * height * 3:
        raise ValueError("invalid QEMU screendump")
    return width, height, pixels


def frame_pixels(data, frame_w, frame_h, scale):
    """The frame's own pixels (rows of RGB triples) from a screendump of it shown at `scale`, centred;
    every frame pixel must fill its scale x scale block on the screen."""
    width, height, pixels = parse_ppm(data)
    if frame_w * scale > width or frame_h * scale > height:
        raise ValueError(f"a {frame_w}x{frame_h} frame at {scale}x doesn't fit {width}x{height}")
    left, top = (width - frame_w * scale) // 2, (height - frame_h * scale) // 2
    rows = []
    for y in range(frame_h):
        start = ((top + y * scale) * width + left) * 3
        line = pixels[start:start + frame_w * scale * 3]
        samples = [line[i:i + 3] for i in range(0, len(line), scale * 3)]
        if line != b"".join(px * scale for px in samples) or any(
                pixels[start + k * width * 3:start + k * width * 3 + len(line)] != line for k in range(1, scale)):
            raise ValueError(f"incorrect framebuffer scaling in frame row {y}")
        rows.append(samples)
    return rows


def check_frame(rows, minimum=16):
    """The number of colours in the frame; fewer than `minimum` is a blank or broken frame."""
    colours = {px for row in rows for px in row}
    if len(colours) < minimum:
        raise ValueError(f"only {len(colours)} colours in the frame")
    return len(colours)


def probe_colour(rows, x, y, bpp):
    """The colour shown at frame pixel (x, y): the pixel itself on truecolour displays, on 8-bit ones
    the average of the 4x4 dither cell around it (the ordered dither spreads a colour over the cell)."""
    if bpp != 8:
        return tuple(rows[y][x])
    x0 = min(max(x - 2, 0), len(rows[0]) - 4)
    y0 = min(max(y - 2, 0), len(rows) - 4)
    cell = [rows[j][i] for j in range(y0, y0 + 4) for i in range(x0, x0 + 4)]
    return tuple(round(sum(px[c] for px in cell) / len(cell)) for c in range(3))


def probe_tolerance(bpp):
    """Per channel: wshdemo's own, plus what the display loses: 5-6 bits per channel at 16 bpp, the
    6x7x6 cube's steps (51 and 42) averaged over a dither cell at 8 bpp."""
    return TOLERANCE + {8: 24, 16: 8, 32: 0}[bpp]


def check_probes(rows, probes, bpp):
    """[(x, y, want, got, ok)] for the PROBE lines' pixels on the screen."""
    tol = probe_tolerance(bpp)
    out = []
    for x, y, want in probes:
        got = probe_colour(rows, x, y, bpp)
        out.append((x, y, want, got, all(abs(g - w) <= tol for g, w in zip(got, want))))
    return out


def parse_probe(line):
    """(x, y, (r, g, b)) of a PROBE line, or None."""
    match = PROBE.search(line)
    if not match:
        return None
    rgb = bytes.fromhex(match[3].decode())
    return int(match[1]), int(match[2]), tuple(rgb)


def music_levels(path, window_s=0.5):
    """(rate, [RMS of each window of the stereo mix]) of a QEMU wav capture."""
    rate, data = sound.read_pcm(path)
    frames = max(1, int(rate * window_s))
    unpack = struct.Struct(f"<{2 * frames}h")
    usable = len(data) - len(data) % unpack.size
    levels = []
    for samples in unpack.iter_unpack(memoryview(data)[:usable]):
        levels.append((sum(s * s for s in samples) / len(samples)) ** 0.5)
    return rate, levels


def check_music(path, seconds, threshold=300):
    """The music played: at least `seconds` of the capture loud (RMS above threshold, about -40 dBFS)
    in half-second windows. Returns (loud seconds, capture seconds)."""
    rate, levels = music_levels(path)
    loud = sum(1 for level in levels if level >= threshold) * 0.5
    if loud < seconds:
        raise ValueError(f"only {loud:.1f} s of music in {len(levels) * 0.5:.1f} s of capture")
    return loud, len(levels) * 0.5


class Boot:
    """One boot of wshdemo with the data disk: QEMU, its serial lines and QMP."""

    def __init__(self, args, display, words, stem, wav=None):
        self.args, self.display, self.words, self.stem, self.wav = args, display, words, stem, wav

    async def __aenter__(self):
        a = self.args
        self.tmp = tempfile.TemporaryDirectory()
        disk = build_disk(self.tmp.name, a.binary, self.words)
        self.monitor = Path(self.tmp.name) / "qmp"
        disk_profile = {"disks": tier2.PROFILES[tier2.family(a.arch)][0]["disks"][:1]}
        audio = sound.wav_device(a.arch, self.wav) if self.wav else []
        cmd = run.qemu_command(
            a.arch, kernel=str(a.kernel), memory=128 if a.arch == "sparc32" else 256,
            firmware=os.getenv("WISP_FIRMWARE"), append_extra=payload_args(PROGRAM, RSP),
            extra=[*audio, "-accel", "tcg", "-snapshot", *tier2.qemu_args(disk_profile, [disk]),
                   *framebuffer.display_args(self.display, a.arch),
                   "-qmp", f"unix:{self.monitor},server=on,wait=off"])
        self.log = self.stem.with_suffix(".log").open("wb")
        self.start = time.monotonic()
        self.proc = await asyncio.create_subprocess_exec(*cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                         stderr=subprocess.STDOUT)
        self.lines = Lines(self.proc, self.log)
        self.qmp = None
        return self

    async def __aexit__(self, *exc):
        if self.qmp:
            self.qmp[1].close()
        if self.proc.returncode is None:
            self.proc.kill()
            await self.proc.wait()
        self.log.close()
        self.tmp.cleanup()

    async def wait(self, pattern, start=0, timeout=None):
        return await self.lines.wait(pattern, start, timeout or self.args.timeout)

    async def command(self, name, **arguments):
        if not self.qmp:
            reader, writer = await asyncio.open_unix_connection(str(self.monitor))
            if "QMP" not in json.loads(await reader.readline()):
                raise RuntimeError("missing QMP greeting")
            self.qmp = reader, writer
            await framebuffer.qmp(reader, writer, "qmp_capabilities")
        await framebuffer.qmp(*self.qmp, name, **arguments)

    async def screendump(self, name):
        path = self.stem.parent / f"{self.stem.name}-{name}.ppm"
        await self.command("screendump", filename=str(path))
        return path

    async def key(self, qcode):
        await self.command("send-key", keys=[{"type": "qcode", "data": qcode}], **{"hold-time": 100})

    async def serial(self, data):
        self.proc.stdin.write(data)
        await self.proc.stdin.drain()

    async def started(self):
        """wshdemo started and showed its first frame: (frame w, h, scale, bpp, index of PID 1's start
        line). The layout line comes with the first frame shown, after the lines before it."""
        await self.wait(rb"^WISP-DATA v=1 dev=/dev/sda fs=squashfs mounted=1")
        start, _ = await self.wait(rb"^WISP-RUN v=1 start")
        _, match = await self.wait(LAYOUT.pattern, start)
        return int(match[4]), int(match[5]), int(match[6]), int(match[3]), start

    async def exited(self, index):
        """wshdemo's exit status as PID 1 reports it, and QEMU's after the power-off."""
        _, match = await self.wait(EXIT.pattern, index)
        await self.lines.task
        rc = await self.proc.wait()
        return int(match[1]), int(match[2]), rc


def machine_name(arch, display):
    return f"{run.ARCHES[arch][1][1]}-{display}"


async def check_boot(args, display, dest):
    """-check (with -bench N first when asked) and -hold: the probes in the read-back buffer, then on
    the screen. Returns a dict for the summary."""
    words = ["-check", "-hold", "3", *args.extra]
    if args.bench:
        words = ["-bench", str(args.bench), *words]
    stem = dest / machine_name(args.arch, display)
    async with Boot(args, display, words, stem) as boot:
        w, h, scale, bpp, index = await boot.started()
        bench = {}
        if args.bench:
            for _ in PARTS:
                index, match = await boot.wait(BENCH.pattern, index + 1)
                bench[match[1].decode()] = float(match[4])
        checks = {}
        for _ in PARTS:
            index, match = await boot.wait(CHECK.pattern, index + 1)
            checks[match[1].decode()] = match[2].decode()
        frame_index, _ = await boot.wait(rb"^WSHDEMO: FRAME$", index)
        probes = [p for p in map(parse_probe, boot.lines.lines[index:frame_index]) if p]
        # DRM's fbdev emulation (bochs on the pc and sun4u, virtio-gpu) copies what was written to
        # the scanout buffer from a deferred worker (50 ms): a screendump right after FRAME can
        # still show the frame before. -hold 3 keeps it up for long enough.
        await asyncio.sleep(1)
        ppm = await boot.screendump("check")
        rows = frame_pixels(ppm.read_bytes(), w, h, scale)
        colours = check_frame(rows)
        shown = check_probes(rows, probes, bpp)
        status, signal, rc = await boot.exited(frame_index)
    result = {"display": display, "frame": f"{w}x{h}", "scale": scale, "bpp": bpp, "checks": checks,
              "bench": bench, "colours": colours, "probes": shown, "exit": status, "signal": signal,
              "qemu": rc, "screendump": str(ppm)}
    problems = [f"{part} {verdict}" for part, verdict in checks.items() if verdict != "PASS"]
    problems += [f"probe ({x},{y}) shown #{bytes(got).hex()} for #{bytes(want).hex()}"
                 for x, y, want, got, ok in shown if not ok]
    if not probes:
        problems.append("no PROBE lines")
    if status or signal or rc:
        problems.append(f"exit {status}, signal {signal}, QEMU {rc}")
    result["problems"] = problems
    return result


async def audiotest_boot(args, display, dest):
    """-audiotest: the audio signature at the device's rate, recorded, checked by wavcheck."""
    stem = dest / f"{machine_name(args.arch, display)}-audiotest"
    wav = stem.with_suffix(".wav")
    wav.unlink(missing_ok=True)
    async with Boot(args, display, ["-audiotest"], stem, wav) as boot:
        await boot.wait(rb"^WISP-RUN v=1 start")
        index, match = await boot.wait(rb"^WSHDEMO: AUDIOTEST (.*)$")
        line = match[0].decode()
        index, verdict = await boot.wait(rb"^WSHDEMO: (PASS|FAIL.*)$", index)
        status, signal, rc = await boot.exited(index)
    res = wavcheck.signatures(str(wav), 1)
    wav.with_suffix(".json").write_text(json.dumps(res, indent=1) + "\n")
    problems = list(res["reasons"])
    if verdict[1] != b"PASS" or status or signal or rc:
        problems.append(f"{verdict[1].decode()}, exit {status}, signal {signal}, QEMU {rc}")
    sig = res["signatures"][0] if res["signatures"] else None
    return {"line": line, "wav": str(wav), "problems": problems,
            "signature": f"{sig['duration_s']:.3f} s, longest gap {max(sig['max_gap_ms'])} ms" if sig else None}


async def keys_boot(args, display, dest):
    """The demo from the cube: Space on the machine's keyboard (evdev) goes to the tunnel, Space on the
    serial console to the plasma, Esc on the keyboard quits. With --sound the music is recorded."""
    stem = dest / f"{machine_name(args.arch, display)}-keys"
    wav = stem.with_suffix(".wav") if args.sound else None
    words = ["-part", "cube", "-secs", "1000", "-time", "600", *args.extra]
    if not args.sound:
        words.append("-nosound")
    else:
        wav.unlink(missing_ok=True)
    shots = {}
    async with Boot(args, display, words, stem, wav) as boot:
        w, h, scale, bpp, index = await boot.started()
        steps = (("cube", boot.key, "spc"), ("tunnel", boot.serial, b" "), ("plasma", boot.key, "esc"))
        for part, send, what in steps:
            # two frame-rate lines of the part: it runs, and a second has passed in it
            index, _ = await boot.wait(rb"^WSHDEMO: FPS part=" + part.encode() + rb" ", index + 1)
            index, fps = await boot.wait(rb"^WSHDEMO: FPS part=" + part.encode() + rb" fps=([\d.]+)", index + 1)
            ppm = await boot.screendump(part)
            shots[part] = (float(fps[1]), check_frame(frame_pixels(ppm.read_bytes(), w, h, scale)))
            await send(what)
        index, _ = await boot.wait(rb"^WSHDEMO: CLOSED$", index)
        status, signal, rc = await boot.exited(index)
    problems = [] if not (status or signal or rc) else [f"exit {status}, signal {signal}, QEMU {rc}"]
    music = None
    if wav:
        try:
            music = check_music(wav, 3)
        except ValueError as error:
            problems.append(str(error))
    return {"shots": shots, "music": music, "wav": str(wav) if wav else None, "problems": problems}


def summary(arch, display, kind, result):
    name = machine_name(arch, display)
    if kind == "check":
        bench = " ".join(f"{p} {fps:.1f}" for p, fps in result["bench"].items())
        ok = sum(1 for *_, good in result["probes"] if good)
        line = (f"{name}: check {' '.join(f'{p} {v}' for p, v in result['checks'].items())}; on the screen "
                f"{ok}/{len(result['probes'])} probes, {result['colours']} colours, frame {result['frame']} "
                f"at {result['scale']}x, {result['bpp']} bpp" + (f"; bench fps {bench}" if bench else ""))
    elif kind == "audiotest":
        line = f"{name}: {result['line']}; signature {result['signature']}"
    else:
        parts = ", ".join(f"{p} {fps:.1f} fps" for p, (fps, _) in result["shots"].items())
        line = f"{name}: keys Space (keyboard), Space (serial), Esc: {parts}"
        if result["music"]:
            line += f"; music {result['music'][0]:.1f} s loud of {result['music'][1]:.1f} s"
    return line


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arch", choices=framebuffer.DISPLAYS, required=True)
    parser.add_argument("--display", help="default: every framebuffer device of the architecture")
    parser.add_argument("--binary", type=Path, required=True, help="wshdemo-<arch> (build-wisp.sh)")
    parser.add_argument("--kernel", type=Path, help="default out/<arch>/kernel-fb")
    parser.add_argument("--output", type=Path, default=Path(run.HERE) / "out/wshdemo")
    parser.add_argument("--timeout", type=float, default=300, help="per step, seconds")
    parser.add_argument("--bench", type=int, default=0, metavar="N", help="-bench N before -check")
    parser.add_argument("--sound", action="store_true",
                        help="-audiotest recorded and checked; with --keys the music is recorded too")
    parser.add_argument("--keys", action="store_true", help="also the session driven by keys")
    parser.add_argument("--no-check", action="store_true", help="leave out the -check boot")
    parser.add_argument("extra", nargs="*", help="more wshdemo arguments (after --), such as -res 400x300 -scale 2")
    args = parser.parse_args()
    displays = framebuffer.DISPLAYS[args.arch]
    if args.display and args.display not in displays:
        parser.error(f"choose a display from {displays}")
    if args.sound and wavcheck is None:
        parser.error("--sound needs e2e/audio/wavcheck.py next to e2e/wisp")
    if not shutil.which("mksquashfs"):
        parser.error("the data disk needs mksquashfs: apt install squashfs-tools")
    args.kernel = args.kernel or Path(run.HERE) / "out" / args.arch / "kernel-fb"
    if not args.kernel.exists():
        parser.error(f"no {args.kernel}: build it (TIER_FB=1 build.sh {args.arch}) or pass --kernel")
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    failed = False
    for display in [args.display] if args.display else displays:
        runs = [] if args.no_check else [("check", check_boot)]
        if args.sound:
            runs.append(("audiotest", audiotest_boot))
        if args.keys:
            runs.append(("keys", keys_boot))
        for kind, fn in runs:
            try:
                result = asyncio.run(fn(args, display, dest))
            except (OSError, RuntimeError, ValueError, asyncio.TimeoutError) as error:
                print(f"{machine_name(args.arch, display)}: {kind} FAILED: {error}", flush=True)
                failed = True
                continue
            print(summary(args.arch, display, kind, result), flush=True)
            for problem in result["problems"]:
                print(f"{machine_name(args.arch, display)}: {kind} FAILED: {problem}", flush=True)
            failed |= bool(result["problems"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
