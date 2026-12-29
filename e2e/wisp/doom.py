#!/usr/bin/env python3
"""Boot a Freedoom DEMO1 (Phase 1 or Phase 2) and check its fixed length and framebuffer output, or
play it (--play). With a games disk and --shell, the timedemo hands over to PID 1's shell
(wisp_after=shell), which then plays it again (play), with --wshdemo also wshdemo's -check, and shows
its prompt on the framebuffer."""

import argparse
import asyncio
import collections
import importlib.util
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
from typing import NamedTuple
from urllib.request import urlopen

import framebuffer
import run
import sound
import tier2


class Game(NamedTuple):
    wad: str        # fbDOOM identifies the game by this file name (d_iwad.c)
    demo: str       # the lump -timedemo plays
    gametics: int   # its ticcmds, which the timedemo must report
    keys: tuple     # play --check: from the title screen to a started game


# Freedoom 0.13.0's single-player DEMO1 lumps: a 13-byte vanilla 1.9 header, one four-byte ticcmd
# per gametic, then DEMOMARKER (demo_tics() counts them in the WAD).
GAMES = {
    # Phase 1, E1M6. Esc, New Game, episode 1, the default skill.
    "freedoom1": Game("freedoom1.wad", "DEMO1", 7117, ("esc", "ret", "ret", "ret")),
    # Phase 2, MAP03. Doom II has no episode menu: Esc, New Game, the default skill.
    "freedoom2": Game("freedoom2.wad", "DEMO1", 2664, ("esc", "ret", "ret")),
}
TIMED = re.compile(rb"timed (\d+) gametics in (\d+) realtics \(([\d.]+) fps\)")
# -fps, once a second: the rate and, since patch 07 prints them, the frames and time behind it
FPS_LINE = rb"^fbdoom: fps (\d+)(?: \((\d+) in (\d+) ms\))?$"
# The prebuilt kernel-fb and fbdoom per architecture, with SHA256SUMS (.github/workflows/wisp-fb.yml)
RELEASE = "https://github.com/hwinther/wsh-pve/releases/download/wisp-fb"
# The response file on the data disk, by play mode
RESPONSE = {False: "demo.rsp", True: "play.rsp"}
# What PID 1 runs from the data disk doom.py builds
PAYLOAD = {play: ("/data/fbdoom", rsp) for play, rsp in RESPONSE.items()}


def demo_tics(wad, lump="DEMO1"):
    """The gametics of a vanilla 1.9 demo lump in a WAD file: ticcmds (four bytes per player in the
    game) up to DEMOMARKER, read the way G_ReadDemoTiccmd reads them."""
    data = Path(wad).read_bytes()
    kind, count, offset = struct.unpack_from("<4sii", data)
    if kind not in (b"IWAD", b"PWAD"):
        raise ValueError(f"{wad} is not a WAD")
    for i in range(count):
        pos, size, name = struct.unpack_from("<ii8s", data, offset + 16 * i)
        if name.rstrip(b"\0").upper() == lump.upper().encode():
            demo = data[pos:pos + size]
            break
    else:
        raise ValueError(f"no {lump} lump in {wad}")
    players = sum(1 for flag in demo[9:13] if flag)
    if len(demo) < 14 or demo[0] != 109 or not players:
        raise ValueError(f"{lump} is not a vanilla 1.9 demo")
    for tic, at in enumerate(range(13, len(demo), 4 * players)):
        if demo[at] == 0x80:
            return tic
    raise ValueError(f"{lump} has no end marker")


def choose_game(game=None, wad=None):
    """--game, else the game --wad is named after, else Phase 1. fbDOOM identifies the game by the
    WAD's file name, so a WAD named after the other game is refused."""
    named = next((name for name, g in GAMES.items() if wad and Path(wad).name.lower() == g.wad), None)
    if game and named and named != game:
        raise ValueError(f"{Path(wad).name} is {named}'s WAD, not {game}'s")
    return game or named or "freedoom1"


def payload_args(program, rsp, after_shell=False):
    """The kernel arguments that run fbDOOM from the data disk with a response file on it.
    The response file keeps the OpenBIOS arguments short. after_shell: PID 1 starts its shell when
    the game has ended (wisp_after=shell) instead of powering off."""
    after = ["wisp_after=shell"] if after_shell else []
    return ["quiet", "wisp=run", *after, "wisp_data=/dev/sda", f"wisp_run={program}", "--", f"@/data/{rsp}"]


# --- the games disk (games.py): fbdoom-<arch> for each architecture, both WADs, a response file per
# game and mode, selected on the kernel command line

def games_payload(arch, game, play=False, with_sound=False):
    """(wisp_run, response file) for a game on the games disk."""
    rsp = f"{game}-sound.rsp" if play and with_sound else f"{game}.rsp" if play else f"{game}-demo.rsp"
    return f"/data/fbdoom-{arch}", rsp


def check_frame(data, scale=None):
    """Check the game frame in a screendump; scale None means the largest integer factor that fits."""
    header, dimensions, maximum, pixels = data.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    if (header != b"P6" or maximum != b"255" or width < 320 or height < 200
            or len(pixels) != width * height * 3):
        raise ValueError("invalid QEMU screendump")
    # Count colours inside the game frame. Firmware text can survive in the margins.
    largest = min(width // 320, height // 200)
    if scale is None:
        scale = largest
    elif not 1 <= scale <= largest:
        raise ValueError(f"scale {scale} doesn't fit {width}x{height}")
    left = (width - 320 * scale) // 2
    top = (height - 200 * scale) // 2
    colours = set()
    for y in range(top, top + 200 * scale, scale):
        start = (y * width + left) * 3
        row = pixels[start:start + 320 * scale * 3]
        samples = [row[i:i+3] for i in range(0, len(row), scale * 3)]
        if (row != b"".join(pixel * scale for pixel in samples)
                or any(pixels[start + n * width * 3:start + n * width * 3 + len(row)] != row
                       for n in range(1, scale))):
            raise ValueError("incorrect framebuffer scaling")
        colours.update(samples)
    if len(colours) >= 16:
        return scale
    raise ValueError("missing game image in the centre of the screendump")


async def check(proc, monitor, ppm, log, boot_time, want_scale=None, gametics=GAMES["freedoom1"].gametics):
    mounted = exited = False
    started = scale = None
    result = None
    async for raw in proc.stdout:
        log.write(raw)
        log.flush()
        line = raw.strip()
        if line == b"WISP-DATA v=1 dev=/dev/sda fs=squashfs mounted=1":
            mounted = True
            print(line.decode(), flush=True)
        elif mounted and line == b"WISP-RUN v=1 start":
            started = time.monotonic() - boot_time
        elif started and line == b"fbdoom: frame 70":
            reader, writer = await asyncio.open_unix_connection(monitor)
            try:
                if "QMP" not in json.loads(await reader.readline()):
                    raise RuntimeError("missing QMP greeting")
                await framebuffer.qmp(reader, writer, "qmp_capabilities")
                await framebuffer.qmp(reader, writer, "screendump", filename=str(ppm))
            finally:
                writer.close()
                await writer.wait_closed()
            scale = check_frame(ppm.read_bytes(), want_scale)
        elif started and (match := TIMED.fullmatch(line)):
            tics, real = map(int, match.groups()[:2])
            fps = float(match[3])
            if tics != gametics or real <= 0 or abs(fps - 35 * tics / real) > 0.01:
                raise ValueError(f"unexpected timing: {line!r}")
            result = tics, real, fps
        elif result and re.fullmatch(rb"WISP-RUN v=1 exit=0 signal=0 ms=\d+", line):
            exited = True
    rc = await proc.wait()
    if rc or not (scale and exited):
        raise RuntimeError(f"QEMU exit {rc}, screenshot scale {scale}, clean demo exit {exited}; see {log.name}")
    return (*result, started, scale)


def check_effects(path, play_seconds):
    """Count the times the stereo mix gets clearly louder: a sound effect starts, often over others."""
    rate, data = sound.read_pcm(path)
    duration = len(data) / (4 * rate)
    if not max(1, play_seconds / 2) <= duration <= play_seconds * 1.5 + 2:
        raise ValueError(f"unexpected WAV duration {duration:.2f} s for {play_seconds:.2f} s demo")
    # The faster the host, the more the accelerated demo's effects overlap: there may be no quiet
    # between them. So compare the level (RMS over the last 50 ms, every 10 ms) with itself: a burst
    # starts when it is loud and twice the lowest level since the last one, which ended at half its peak.
    # 50 ms hides clicks and the short gaps of an underrun.
    window = struct.Struct(f"<{2 * max(1, rate // 100)}h")
    usable = len(data) - len(data) % window.size
    recent = collections.deque(maxlen=5)
    bursts = low = peak = 0
    in_burst = False
    for samples in window.iter_unpack(memoryview(data)[:usable]):
        recent.append(sum(s * s for s in samples) / len(samples))
        if len(recent) < recent.maxlen:
            continue
        power = sum(recent) / len(recent)
        if in_burst:
            peak = max(peak, power)
            if power * 4 <= peak:
                in_burst = False
                low = power
        else:
            low = min(low, power)
            if power >= 6144 ** 2 and power >= low * 4:
                in_burst = True
                peak = power
                bursts += 1
    # Silence and clicks give 0; a tone or noise that never changes gives 1. A demo played at 500 FPS
    # on a GitHub runner gives 8-9, at 200 FPS over 20.
    if bursts < 2:
        raise ValueError(f"expected several sound effects, found {bursts} bursts")
    return bursts, duration


async def boot(arch, display, disk, dest, timeout, scale=None, with_sound=False, kernel=None,
               game="freedoom1", payload=PAYLOAD[False]):
    machine = run.ARCHES[arch][1][1]
    suffix = "-sound" if with_sound else ""
    # Phase 1 keeps the names CI and earlier runs used
    name = "" if game == "freedoom1" else f"-{game}"
    stem = dest / f"{machine}-{display}{name}{suffix}"
    wav = stem.with_suffix(".wav")
    audio = []
    if with_sound:
        wav.unlink(missing_ok=True)
        audio = sound.wav_device(arch, wav)
    ppm = stem.with_suffix(".ppm")
    with tempfile.TemporaryDirectory() as tmp, stem.with_suffix(".log").open("wb") as log:
        monitor = Path(tmp) / "qmp"
        # Each machine's first tier-2 disk is sda, where PID 1 mounts the payload.
        disk_profile = {"disks": tier2.PROFILES[tier2.family(arch)][0]["disks"][:1]}
        drive = tier2.qemu_args(disk_profile, [disk])
        cmd = run.qemu_command(
            arch, kernel=str(kernel or Path(run.HERE) / "out" / arch / "kernel-fb"),
            memory=128 if arch == "sparc32" else 256,
            firmware=os.getenv("WISP_FIRMWARE"),
            append_extra=payload_args(*payload),
            extra=[*audio, "-accel", "tcg", "-snapshot", *drive, *framebuffer.display_args(display, arch),
                   "-qmp", f"unix:{monitor},server=on,wait=off"])
        start = time.monotonic()
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=subprocess.DEVNULL,
                                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            tics, real, fps, started, scale = await asyncio.wait_for(
                check(proc, monitor, ppm, log, start, scale, GAMES[game].gametics), timeout)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.communicate()
        wall = time.monotonic() - start
        if with_sound:
            bursts, duration = check_effects(wav, real / 35)
            print(f"{machine}/{display} {game}: {bursts} bursts in {duration:.2f} s, {wav}", flush=True)
        print(f"{machine}/{display} {game}: {tics} gametics, {real} realtics, {fps:.2f} FPS, "
              f"{wall:.2f} s wall, {started:.2f} s boot-to-start, {scale}x, {ppm}", flush=True)


# --- the shell: wisp_after=shell, and games and play at its prompt (doom.py --disk --shell) ---------

# The shell's prompt (init.c), coloured: "wisp:<arch>> "
def prompt(arch):
    return rb"wisp\x1b\[0m:\x1b\[1;34m" + re.escape(arch.encode()) + rb"\x1b\[0m> "


# fbcon's bold green and bold blue (the prompt's "wisp" and architecture): the VT palette's
# bright colours 10 and 12
PROMPT_COLOURS = {"green": (85, 255, 85), "blue": (85, 85, 255)}


def console_rows(data, colour):
    """The pixel rows of a screendump that have the colour, sorted."""
    _, dimensions, _, pixels = data.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    want = bytes(colour)
    rows = []
    for y in range(height):
        row = pixels[y * width * 3:(y + 1) * width * 3]
        if any(row[x:x + 3] == want for x in range(0, len(row), 3)):
            rows.append(y)
    return rows


def check_console(data, top_only=False, one_prompt=False):
    """The shell's prompt on the framebuffer console: its green and blue in the screendump (with
    top_only, after `clear`, nothing of them below the first text rows; with one_prompt, on one text
    row of the 8x8 font). Returns the green rows."""
    rows = {name: console_rows(data, colour) for name, colour in PROMPT_COLOURS.items()}
    if not rows["green"] or not rows["blue"]:
        raise ValueError("no shell prompt (bold green and blue) on the framebuffer console")
    if one_prompt and max(rows["green"]) - min(rows["green"]) >= 8:
        raise ValueError(f"more than one prompt line: green on rows {rows['green'][0]}-{rows['green'][-1]}")
    if top_only and max(rows["green"] + rows["blue"]) >= 32:
        raise ValueError(f"after clear, prompt colours down to row {max(rows['green'] + rows['blue'])}")
    # the game's last frame must be gone: fbcon has to clear what it didn't draw
    try:
        check_frame(data, 1)
    except ValueError:
        return rows["green"]
    raise ValueError("a game frame is still on the framebuffer console")


class Console:
    """The serial console as one byte string, for the shell, whose prompt ends without a newline."""

    def __init__(self, proc, log):
        self.proc, self.log = proc, log
        self.data = bytearray()
        self.changed = asyncio.Event()
        self.task = asyncio.ensure_future(self.read())

    async def read(self):
        while chunk := await self.proc.stdout.read(4096):
            self.log.write(chunk)
            self.log.flush()
            self.data += chunk
            self.changed.set()
        self.changed.set()

    async def wait(self, pattern, start=0, timeout=120):
        """The first match from offset start on."""
        regex = pattern if isinstance(pattern, re.Pattern) else re.compile(pattern, re.M)
        deadline = time.monotonic() + timeout
        while True:
            match = regex.search(self.data, start)
            if match:
                return match
            if self.task.done():
                raise RuntimeError(f"QEMU exited before {pattern!r}; see {self.log.name}")
            self.changed.clear()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError(f"no {pattern!r} in {timeout:.0f} s; see {self.log.name}")
            try:
                await asyncio.wait_for(self.changed.wait(), remaining)
            except asyncio.TimeoutError:
                pass

    async def command(self, arch, line, timeout=120):
        """Type a line at the prompt; its answer (up to the next prompt) and where that prompt ends."""
        start = len(self.data)
        self.proc.stdin.write(line.encode() + b"\n")
        await self.proc.stdin.drain()
        match = await self.wait(prompt(arch), start, timeout)
        return bytes(self.data[start:match.start()]), match.end()


async def timedemo_lines(console, monitor_dump, start, gametics, prefix=b""):
    """A timedemo from start on: frame 70 checked in a screendump, the timing line, a clean exit."""
    # whole lines (\n): $ would also match at the end of a line that has only partly arrived
    await console.wait(rb"^fbdoom: frame 70\r?\n", start, timeout=600)
    scale = check_frame(await monitor_dump(), 1)
    match = await console.wait(TIMED, start, timeout=900)
    tics, real = map(int, match.groups()[:2])
    fps = float(match[3])
    if tics != gametics or real <= 0 or abs(fps - 35 * tics / real) > 0.01:
        raise ValueError(f"unexpected timing: {match[0]!r}")
    end = await console.wait(rb"^" + re.escape(prefix) + rb"WISP-RUN v=1 exit=0 signal=0 ms=\d+\r?\n",
                             match.end(), timeout=60)
    return tics, real, fps, scale, end.end()


# wshdemo's lines (e2e/wisp/wshdemo.py has the same patterns)
WSHDEMO_LAYOUT = re.compile(rb"WSHDEMO: INFO fb \d+x\d+ (?:8|16|32) bpp, line \d+ bytes, frame (\d+)x(\d+) at (\d+)x")
WSHDEMO_CHECK = re.compile(rb"WSHDEMO: CHECK part=(\w+) (PASS|FAIL)")
WSHDEMO_PARTS = 3  # cube, tunnel, plasma


async def wshdemo_lines(console, screendump, start):
    """wshdemo -check -hold 3 from start on: the three parts' checks, and the frame it holds on the screen
    (every frame pixel filling its block, 16 colours or more). Returns ({part: verdict}, colours, offset)."""
    import wshdemo  # it imports this module
    # the layout comes with the first frame shown, which can be after the first part's check
    layout = await console.wait(WSHDEMO_LAYOUT, start, timeout=300)
    width, height, scale = map(int, layout.groups())
    checks, at = {}, start
    for _ in range(WSHDEMO_PARTS):
        match = await console.wait(WSHDEMO_CHECK, at, timeout=300)
        checks[match[1].decode()] = match[2].decode()
        at = match.end()
    frame = await console.wait(rb"WSHDEMO: FRAME\r?\n", at, timeout=60)
    # DRM's fbdev emulation copies to the scanout from a deferred worker (wshdemo.py's check_boot)
    await asyncio.sleep(1)
    colours = wshdemo.check_frame(wshdemo.frame_pixels(await screendump(), width, height, scale))
    return checks, colours, frame.end()


async def shell_check(proc, arch, game, monitor, dest, stem, log, with_wshdemo=False):
    """wisp=run with wisp_after=shell: the timedemo, then the shell on serial (info); games and play
    of the same timedemo from the prompt and back to it; with with_wshdemo, play wshdemo-check too; the
    shell on the framebuffer console in a screendump, `clear` typed there with the machine's keyboard;
    poweroff."""
    console = Console(proc, log)
    gametics = GAMES[game].gametics
    reader, writer = None, None

    async def connect():
        nonlocal reader, writer
        for _ in range(100):  # QEMU makes the socket once it has started
            if monitor.exists():
                break
            await asyncio.sleep(0.1)
        reader, writer = await asyncio.open_unix_connection(monitor)
        if "QMP" not in json.loads(await reader.readline()):
            raise RuntimeError("missing QMP greeting")
        await framebuffer.qmp(reader, writer, "qmp_capabilities")

    async def screendump(name):
        path = dest / f"{stem}-{name}.ppm"
        await framebuffer.qmp(reader, writer, "screendump", filename=str(path))
        return path.read_bytes()

    async def screen(name, check, attempts=20):
        """A screendump that passes check, retried while fbcon (or DRM's deferred copy) catches up."""
        for attempt in range(attempts):
            data = await screendump(name)
            try:
                return check(data)
            except ValueError:
                if attempt == attempts - 1:
                    raise
                await asyncio.sleep(0.5)

    try:
        await connect()
        # (a) the timedemo from the kernel command line, then the shell instead of the power-off
        await console.wait(rb"^WISP-DATA v=1 dev=/dev/sda fs=squashfs mounted=1\r?\n")
        start = (await console.wait(rb"^WISP-RUN v=1 start\r?\n")).end()
        tics, real, fps, scale, end = await timedemo_lines(
            console, lambda: screendump("run"), start, gametics)
        print(f"{stem}: wisp=run timedemo {tics} gametics, {real} realtics, {fps:.2f} FPS, {scale}x", flush=True)
        await console.wait(prompt(arch), end, timeout=60)
        answer, _ = await console.command(arch, "info")
        if not re.search(rb"^  arch +" + re.escape(arch.encode()) + rb" ", answer, re.M):
            raise ValueError(f"info after the game: {answer!r}")
        print(f"{stem}: wisp_after=shell gave the prompt, info answered", flush=True)
        # (b) games and play at the prompt
        answer, _ = await console.command(arch, "games")
        name = f"{game}-demo"
        for listed in [name] + (["wshdemo-check"] if with_wshdemo else []):
            if not re.search(rb"^  " + re.escape(listed.encode()) + rb" +\S", answer, re.M):
                raise ValueError(f"games doesn't list {listed}: {answer!r}")
        start = len(console.data)
        proc.stdin.write(f"play {name}\n".encode())
        await proc.stdin.drain()
        tics2, real2, fps2, _, end = await timedemo_lines(
            console, lambda: screendump("play"), start, gametics, prefix=b"  ")
        await console.wait(prompt(arch), end, timeout=60)
        print(f"{stem}: play {name} {tics2} gametics, {real2} realtics, {fps2:.2f} FPS, back at the prompt",
              flush=True)
        answer, _ = await console.command(arch, "info")
        if b"  pid       1" not in answer:
            raise ValueError(f"info after play: {answer!r}")
        if with_wshdemo:
            start = len(console.data)
            proc.stdin.write(b"play wshdemo-check\n")
            await proc.stdin.drain()
            checks, colours, at = await wshdemo_lines(console, lambda: screendump("wshdemo"), start)
            end = await console.wait(rb"^  WISP-RUN v=1 exit=(-?\d+) signal=(\d+) ms=\d+\r?\n", at, timeout=60)
            await console.wait(prompt(arch), end.end(), timeout=60)
            verdicts = " ".join(f"{part} {verdict}" for part, verdict in checks.items())
            if set(checks.values()) != {"PASS"} or end[1] != b"0" or end[2] != b"0":
                raise ValueError(f"play wshdemo-check: {verdicts}, exit {end[1].decode()}, signal {end[2].decode()}")
            print(f"{stem}: play wshdemo-check {verdicts}, {colours} colours on the screen, back at the prompt",
                  flush=True)
        # (c) the shell on the framebuffer console, and the machine's keyboard there
        # one prompt: the VT shell, stopped and continued around the game, didn't take that for input
        rows = await screen("shell", lambda data: check_console(data, one_prompt=True))
        print(f"{stem}: shell prompt on the framebuffer console (rows {rows[0]}-{rows[-1]})", flush=True)
        for key in ("c", "l", "e", "a", "r", "ret"):
            await framebuffer.qmp(reader, writer, "send-key", keys=[{"type": "qcode", "data": key}],
                                  **{"hold-time": 50})
            await asyncio.sleep(0.15)
        rows = await screen("shell-clear", lambda data: check_console(data, top_only=True))
        print(f"{stem}: clear typed on the VT keyboard, prompt at the top (rows {rows[0]}-{rows[-1]})", flush=True)
    finally:
        if writer:
            writer.close()
            await writer.wait_closed()
    proc.stdin.write(b"poweroff\n")
    await proc.stdin.drain()
    await console.wait(rb"powering off", 0, timeout=60)
    await console.task
    if await proc.wait():
        raise RuntimeError(f"QEMU exited with {proc.returncode}; see {log.name}")
    print(f"{stem}: poweroff, QEMU exit 0", flush=True)
    return tics, real, fps, tics2, real2, fps2


async def shell_boot(arch, display, disk, dest, timeout, kernel=None, game="freedoom1", with_wshdemo=False):
    machine = run.ARCHES[arch][1][1]
    name = "" if game == "freedoom1" else f"-{game}"
    stem = f"{machine}-{display}{name}-shell"
    program, rsp = games_payload(arch, game)
    with tempfile.TemporaryDirectory() as tmp, (dest / f"{stem}.log").open("wb") as log:
        monitor = Path(tmp) / "qmp"
        disk_profile = {"disks": tier2.PROFILES[tier2.family(arch)][0]["disks"][:1]}
        cmd = run.qemu_command(
            arch, kernel=str(kernel or Path(run.HERE) / "out" / arch / "kernel-fb"),
            memory=128 if arch == "sparc32" else 256, firmware=os.getenv("WISP_FIRMWARE"),
            append_extra=payload_args(program, rsp, after_shell=True),
            extra=["-accel", "tcg", "-snapshot", *tier2.qemu_args(disk_profile, [disk]),
                   *framebuffer.display_args(display, arch), "-qmp", f"unix:{monitor},server=on,wait=off"])
        start = time.monotonic()
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=subprocess.PIPE,
                                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            await asyncio.wait_for(shell_check(proc, arch, game, monitor, dest, stem, log, with_wshdemo), timeout)
        finally:
            # the console reader still owns stdout: only end QEMU here
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        print(f"{stem}: passed in {time.monotonic() - start:.2f} s", flush=True)


def response(scale=None, with_sound=False, play=False, fps=False, game="freedoom1"):
    """fbDOOM's arguments in the response file: the game's timedemo, or play from the title screen."""
    # fbDOOM's own -scaling; without it, the largest integer factor that fits the screen
    words = ["-iwad", f"/data/{GAMES[game].wad}", "-nomusic" if with_sound else "-nosound"]
    if scale:
        words += ["-scaling", str(scale)]
    if fps:
        words.append("-fps")
    if not play:
        words += ["-timedemo", GAMES[game].demo.lower()]
    return " ".join(words) + "\n"


def build_disk(directory, executable, wad, scale=None, with_sound=False, play=False, fps=False,
               game="freedoom1"):
    """fbdoom, the game's WAD under the game's own file name, and the response file."""
    root = directory / "data"
    root.mkdir()
    binary = root / "fbdoom"
    shutil.copyfile(executable, binary)
    binary.chmod(0o755)
    shutil.copyfile(wad, root / GAMES[game].wad)
    (root / RESPONSE[play]).write_text(response(scale, with_sound, play, fps, game))
    disk = directory / "doom.squashfs"
    subprocess.run(["mksquashfs", root, disk, "-comp", "xz", "-no-xattrs", "-all-root",
                    "-noappend", "-quiet", "-no-progress"], check=True)
    return disk


# --- play mode -----------------------------------------------------------------------------------

def load_fetch():
    """e2e/wisp/doom/fetch.py (doom/ is a directory next to this module, so not `import doom.fetch`)."""
    spec = importlib.util.spec_from_file_location("wisp_doom_fetch", Path(run.HERE) / "doom" / "fetch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_sums(text):
    """{name: sha256} from sha256sum output."""
    sums = {}
    for line in text.splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"bad SHA256SUMS line: {line!r}")
            sums[name.lstrip("*")] = digest
    return sums


def from_release(arch, directory, base=RELEASE):
    """Download kernel-fb-<arch> and fbdoom-<arch> from the wisp-fb release; check their SHA-256."""
    fetch = load_fetch()
    directory.mkdir(parents=True, exist_ok=True)
    with urlopen(f"{base}/SHA256SUMS", timeout=90) as response_:
        sums = parse_sums(response_.read().decode())
    paths = []
    for name in (f"kernel-fb-{arch}", f"fbdoom-{arch}"):
        if name not in sums:
            raise ValueError(f"{name} is not in the release's SHA256SUMS")
        fetch.fetch(directory, name, f"{base}/{name}", sums[name])
        paths.append(directory / name)
    return paths


def audio_backend(arch, qemu=None, env=os.environ):
    """A host audio backend QEMU has and the host offers (pipewire, pa, alsa), else None."""
    qemu = qemu or run.ARCHES[arch][0]
    try:
        out = subprocess.run([qemu, "-audiodev", "help"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    have = set(out.split())
    runtime = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    if "pipewire" in have and (Path(env.get("PIPEWIRE_RUNTIME_DIR") or runtime) / "pipewire-0").exists():
        return "pipewire"
    if "pa" in have and (env.get("PULSE_SERVER") or (runtime / "pulse" / "native").exists()):
        return "pa"
    if "alsa" in have and Path("/dev/snd").is_dir():
        return "alsa"
    return None


def local_display(arch, qemu=None, env=os.environ):
    """gtk or sdl when QEMU has it and there is a desktop session, else None."""
    if not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        return None
    qemu = qemu or run.ARCHES[arch][0]
    try:
        out = subprocess.run([qemu, "-display", "help"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return next((d for d in ("gtk", "sdl") if d in out.split()), None)


def accel(arch):
    """KVM for the pc on an x86_64 host that lets us open /dev/kvm, else TCG."""
    if arch == "x86_64" and os.uname().machine == "x86_64" and os.access("/dev/kvm", os.R_OK | os.W_OK):
        return "kvm"
    return "tcg"


def play_command(arch, display, kernel, disk, out=("vnc", 0), audio=None, monitor=None, accelerator=None,
                 payload=PAYLOAD[True]):
    """The QEMU command for play mode: the machine's display and keyboard, the data disk, and VNC
    on 0.0.0.0:590N or a local window."""
    disk_profile = {"disks": tier2.PROFILES[tier2.family(arch)][0]["disks"][:1]}
    extra = []
    if audio:
        extra += ["-audiodev", f"{audio},id=snd0", *sound.DEVICES[arch]]
    extra += ["-accel", accelerator or accel(arch), "-snapshot", *tier2.qemu_args(disk_profile, [disk]),
              *framebuffer.display_args(display, arch)]
    if monitor:
        extra += ["-qmp", f"unix:{monitor},server=on,wait=off"]
    cmd = run.qemu_command(arch, kernel=str(kernel), memory=128 if arch == "sparc32" else 256,
                           firmware=os.getenv("WISP_FIRMWARE"),
                           append_extra=payload_args(*payload), extra=extra)
    kind, value = out
    if kind == "vnc":
        cmd += ["-vnc", f"0.0.0.0:{value}"]
    else:
        # run.qemu_command's -display none is replaced by the local window
        cmd[cmd.index("-display") + 1] = value
    return cmd


class Lines:
    """Serial lines from QEMU, written to a log, waited for by pattern."""

    def __init__(self, proc, log, echo=False):
        self.proc, self.log, self.echo = proc, log, echo
        self.lines = []
        self.changed = asyncio.Event()
        self.task = asyncio.ensure_future(self.read())

    async def read(self):
        async for raw in self.proc.stdout:
            self.log.write(raw)
            self.log.flush()
            if self.echo:
                sys.stdout.buffer.write(raw)
                sys.stdout.flush()
            self.lines.append(raw.rstrip(b"\r\n"))
            self.changed.set()
        self.changed.set()

    async def wait(self, pattern, start=0, timeout=120):
        """The index and match of the first line from `start` on that matches."""
        regex = re.compile(pattern)
        deadline = time.monotonic() + timeout
        index = start
        while True:
            while index < len(self.lines):
                match = regex.search(self.lines[index])
                if match:
                    return index, match
                index += 1
            if self.task.done():
                raise RuntimeError(f"QEMU exited before {pattern!r}; see {self.log.name}")
            self.changed.clear()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError(f"no {pattern!r} in {timeout:.0f} s; see {self.log.name}")
            try:
                await asyncio.wait_for(self.changed.wait(), remaining)
            except asyncio.TimeoutError:
                pass


def check_overlay(data, scale):
    """The FPS box in the game frame's top-left corner: dark background, bright digits, nothing else."""
    _, dimensions, _, pixels = data.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    s = max(2, scale)
    left = (width - 320 * scale) // 2
    top = (height - 200 * scale) // 2
    seen = set()
    # the box spans at least one digit: (4 + 1) x 7 cells of s pixels
    for y in range(top + s, top + 8 * s):
        start = (y * width + left + s) * 3
        row = pixels[start:start + 5 * s * 3]
        seen.update(row[i:i + 3] for i in range(0, len(row), 3))
    if len(seen) != 2:
        raise ValueError(f"expected two colours in the FPS box, found {len(seen)}")
    dark, bright = sorted(seen, key=sum)
    if sum(dark) > 96 or sum(bright) < 600:
        raise ValueError(f"FPS box colours {tuple(dark)} and {tuple(bright)} don't contrast")


def status_bar_differs(before, after, scale):
    """Whether the bottom 32 game rows (DOOM's status bar in a game) changed."""
    _, dimensions, _, a = before.split(b"\n", 3)
    b = after.split(b"\n", 3)[3]
    width, height = map(int, dimensions.split())
    top = (height - 200 * scale) // 2 + 168 * scale
    left = (width - 320 * scale) // 2
    return any(a[(y * width + left) * 3:(y * width + left + 320 * scale) * 3] !=
               b[(y * width + left) * 3:(y * width + left + 320 * scale) * 3]
               for y in range(top, top + 32 * scale))


async def play_check(proc, monitor, dest, stem, log, scale, fps, step_time, keys=GAMES["freedoom1"].keys):
    """Wait for the title, start a game with the game's keys (Phase 1: Esc, Enter, Enter, Enter), check
    the frames, the FPS lines and the ` toggle, then quit with Backspace and expect PID 1's clean exit."""
    lines = Lines(proc, log)
    index, _ = await lines.wait(rb"^fbdoom: frame 70$", timeout=600)
    reader, writer = await asyncio.open_unix_connection(monitor)
    try:
        if "QMP" not in json.loads(await reader.readline()):
            raise RuntimeError("missing QMP greeting")
        await framebuffer.qmp(reader, writer, "qmp_capabilities")

        async def screendump(name):
            path = dest / f"{stem}-{name}.ppm"
            await framebuffer.qmp(reader, writer, "screendump", filename=str(path))
            return path.read_bytes()

        async def key(name):
            await framebuffer.qmp(reader, writer, "send-key", keys=[{"type": "qcode", "data": name}],
                                  **{"hold-time": 100})
            await asyncio.sleep(step_time)

        title = await screendump("title")
        found = check_frame(title, scale)
        print(f"{stem}: title frame {found}x", flush=True)
        if fps:
            index, match = await lines.wait(FPS_LINE, index, timeout=60)
            await lines.wait(FPS_LINE, index + 1, timeout=60)
            check_overlay(await screendump("overlay"), found)
            print(f"{stem}: {match[0].decode()}, overlay drawn", flush=True)
        for name in keys:
            await key(name)
        await asyncio.sleep(2 * step_time)
        game = await screendump("game")
        check_frame(game, found)
        if not status_bar_differs(title, game, found):
            raise ValueError("the bottom of the frame didn't change after starting a game")
        print(f"{stem}: game started (status bar drawn)", flush=True)
        if fps:
            await key("grave_accent")
            quiet = len(lines.lines)
            await asyncio.sleep(max(3, 2 * step_time))
            if any(line.startswith(b"fbdoom: fps ") for line in lines.lines[quiet:]):
                raise ValueError("FPS lines continued after ` turned the overlay off")
            await key("grave_accent")
            _, match = await lines.wait(FPS_LINE, quiet, timeout=60)
            print(f"{stem}: ` toggled the overlay off and on ({match[0].decode()})", flush=True)
        await key("backspace")
    finally:
        writer.close()
        await writer.wait_closed()
    await lines.wait(rb"^WISP-RUN v=1 exit=0 signal=0 ms=\d+$", index, timeout=120)
    await lines.task
    if await proc.wait():
        raise RuntimeError(f"QEMU exited with {proc.returncode}; see {log.name}")
    print(f"{stem}: Backspace quit, PID 1 reported exit=0", flush=True)


async def play(args, kernel, disk, display, audio, out, payload=PAYLOAD[True]):
    machine = run.ARCHES[args.arch][1][1]
    name = "" if args.game == "freedoom1" else f"-{args.game}"
    stem = f"{machine}-{display}{name}-play"
    dest = args.output.resolve()
    with tempfile.TemporaryDirectory() as tmp, (dest / f"{stem}.log").open("wb") as log:
        monitor = Path(tmp) / "qmp"
        cmd = play_command(args.arch, display, kernel, disk, out, audio, monitor, payload=payload)
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=subprocess.DEVNULL,
                                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            if args.check:
                scale = args.scale or None
                step = 1.0 if accel(args.arch) == "kvm" else args.step_time
                await asyncio.wait_for(play_check(proc, monitor, dest, stem, log, scale, args.fps, step,
                                                  GAMES[args.game].keys), args.timeout)
            else:
                lines = Lines(proc, log, echo=True)
                await lines.task
                await proc.wait()
        finally:
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), 10)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()


def play_main(parser, args):
    if args.from_release and (args.kernel or args.binary):
        parser.error("--from-release downloads the kernel and fbdoom: drop --kernel/--binary")
    display = args.display or framebuffer.DISPLAYS[args.arch][0]
    cache = args.cache.resolve()
    if args.from_release:
        kernel, binary = from_release(args.arch, cache, args.release_url)
        print(f"wisp-fb release: {kernel.name}, {binary.name} (SHA-256 checked) in {cache}", flush=True)
    else:
        kernel = args.kernel or Path(run.HERE) / "out" / args.arch / "kernel-fb"
        binary = args.binary
        if not (binary or args.disk):
            parser.error("--play needs --binary (or --from-release, or a games disk with --disk)")
        if not kernel.exists():
            parser.error(f"no {kernel}: build it (TIER_FB=1 build.sh {args.arch}), or --kernel/--from-release")
    if args.disk:
        if args.scale or args.fps:
            parser.error("--disk: the games disk plays at the largest scale without -fps (` turns the overlay on)")
        payload = games_payload(args.arch, args.game, play=True, with_sound=args.sound)
    else:
        wad = args.wad or load_fetch().wad(cache, GAMES[args.game].wad)
        if not shutil.which("mksquashfs"):
            parser.error("the data disk needs mksquashfs: apt install squashfs-tools")
        payload = PAYLOAD[True]
    audio = None
    if args.sound:
        audio = audio_backend(args.arch)
        if not audio:
            print("sound: no host audio backend (pipewire, pa or alsa) found; QEMU's 'none' instead", flush=True)
            audio = "none"
    if args.local:
        local = local_display(args.arch)
        if not local:
            parser.error("--local: QEMU has no gtk/sdl display here or there is no desktop session; use --vnc")
        out = ("local", local)
    else:
        out = ("vnc", int(args.vnc.lstrip(":")))
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        disk = args.disk or build_disk(Path(tmp), binary, wad, args.scale or None, args.sound, play=True,
                                       fps=args.fps, game=args.game)
        where = f"VNC on 0.0.0.0:{5900 + out[1]} (display :{out[1]})" if out[0] == "vnc" else f"a {out[1]} window"
        print(f"{args.arch} {display} {args.game}: {where}; ` toggles the FPS overlay, Backspace quits", flush=True)
        asyncio.run(play(args, kernel, disk, display, audio, out, payload))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=framebuffer.DISPLAYS, required=True)
    parser.add_argument("--display", help="default: all framebuffer devices for this architecture "
                                          "(--play: the first, cg3 on sparc32)")
    parser.add_argument("--game", choices=GAMES,
                        help="freedoom1 (Phase 1) or freedoom2 (Phase 2); default: the game --wad is named "
                             "after, else freedoom1")
    parser.add_argument("--binary", type=Path, help="the static fbdoom executable")
    parser.add_argument("--wad", type=Path,
                        help="the game's WAD, which goes on the disk under the game's own name "
                             "(default: extracted into --cache from Freedoom's release by doom/fetch.py's pin)")
    parser.add_argument("--disk", type=Path,
                        help="boot a games disk (games.py: fbdoom-<arch>, both WADs and their response files) "
                             "instead of building one from --binary and --wad")
    parser.add_argument("--kernel", type=Path, help="kernel-fb (default out/<arch>/kernel-fb)")
    parser.add_argument("--output", type=Path, default=Path(run.HERE) / "out/doom")
    parser.add_argument("--cache", type=Path, default=Path(run.HERE) / "out/wisp-fb",
                        help="where downloads go (out/wisp-fb)")
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--scale", type=int,
                        help="fbDOOM's frame scale: 1 (the timedemo's default, the fast check), 2, ...; "
                             "0 for the largest integer factor that fits (--play's default)")
    parser.add_argument("--sound", action="store_true",
                        help="timedemo: enable OSS effects and check the WAV capture; --play: a host audio backend")
    parser.add_argument("--fps", action="store_true", help="pass -fps: the FPS overlay and 'fbdoom: fps N' lines")
    play_args = parser.add_argument_group("play mode")
    play_args.add_argument("--play", action="store_true",
                           help="play from the title screen instead of the timedemo")
    play_args.add_argument("--vnc", default=":0", metavar=":N", help="VNC on 0.0.0.0:590N (:0)")
    play_args.add_argument("--local", action="store_true", help="a local gtk or sdl window instead of VNC")
    play_args.add_argument("--from-release", action="store_true",
                           help="download kernel-fb and fbdoom from the wisp-fb release (SHA-256 checked)")
    play_args.add_argument("--release-url", default=RELEASE, help=argparse.SUPPRESS)
    play_args.add_argument("--check", action="store_true",
                           help="drive it instead of a person: QMP screendumps, Esc and Enter to start a game, "
                                "the FPS lines and the ` toggle, Backspace to quit")
    play_args.add_argument("--step-time", type=float, default=3.0, help=argparse.SUPPRESS)
    parser.add_argument("--shell", action="store_true",
                        help="with --disk: the timedemo with wisp_after=shell, then games and play of it at the "
                             "shell's prompt, the prompt on the framebuffer console and clear typed there")
    parser.add_argument("--wshdemo", action="store_true",
                        help="with --shell: also play wshdemo-check at the prompt (a games disk with wshdemo-<arch>)")
    args = parser.parse_args()
    displays = framebuffer.DISPLAYS[args.arch]
    if args.display and args.display not in displays:
        parser.error(f"choose a display from {displays}")
    try:
        args.game = choose_game(args.game, args.wad)
    except ValueError as error:
        parser.error(str(error))
    if args.disk and (args.binary or args.wad):
        parser.error("--disk has fbdoom and both WADs: drop --binary/--wad")
    if args.shell:
        if args.play or not args.disk or args.scale or args.fps or args.sound:
            parser.error("--shell needs a games disk (--disk) and runs its timedemo: no --play, --scale, "
                         "--fps or --sound")
        args.output.mkdir(parents=True, exist_ok=True)
        for display in [args.display] if args.display else displays:
            asyncio.run(shell_boot(args.arch, display, args.disk, args.output.resolve(), args.timeout,
                                   args.kernel, args.game, args.wshdemo))
        return None
    if args.wshdemo:
        parser.error("--wshdemo goes with --shell")
    if args.play:
        if args.scale is None:
            args.scale = 0
        return play_main(parser, args)
    if args.scale is None:
        args.scale = 1
    if args.disk:
        if args.scale != 1 or args.fps or args.sound:
            parser.error("--disk: the games disk's timedemos run at 1x with -nosound and without -fps")
    elif not args.binary:
        parser.error("the timedemo needs --binary (or a games disk with --disk)")
    game = GAMES[args.game]
    args.output.mkdir(parents=True, exist_ok=True)
    kernel = args.kernel or Path(run.HERE) / "out" / args.arch / "kernel-fb"
    with tempfile.TemporaryDirectory() as tmp:
        scale = args.scale or None
        if args.disk:
            disk, payload = args.disk, games_payload(args.arch, args.game)
        else:
            wad = args.wad or load_fetch().wad(args.cache.resolve(), game.wad)
            tics = demo_tics(wad, game.demo)
            if tics != game.gametics:
                parser.error(f"{wad}'s {game.demo} has {tics} gametics, not {game.gametics} (Freedoom 0.13.0)")
            disk = build_disk(Path(tmp), args.binary, wad, scale, args.sound, fps=args.fps, game=args.game)
            payload = PAYLOAD[False]
        for display in [args.display] if args.display else displays:
            asyncio.run(boot(args.arch, display, disk, args.output.resolve(), args.timeout, scale, args.sound,
                             kernel, args.game, payload))


if __name__ == "__main__":
    main()
