#!/usr/bin/env python3
"""Verify framebuffer images, keyboard input and mouse input through serial and QMP."""
import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time

import run
from shell import MANDEL_ITER, MANDEL_X0, mandel_count

DISPLAYS = {"sparc32": ("cg3", "tcx"), "sparc64": ("std", "ffb"), "x86_64": ("std",),
            "aarch64": ("bochs-display",)}
# The keyboard and mouse keytest and mousetest must find (evdev names): the pc's and sun4u's PS/2
# devices on the 8042, the SS-5's on the ESCC, virt's on virtio; with the Creator3D (ffb) sun4u has
# the Sun keyboard and mouse on two su ports of the EBus, as an Ultra 10 with the card has.
INPUT_DEVICES = {"sparc32": ("Sun Type 5 keyboard", "Sun Mouse"),
                 "sparc64": ("AT Translated Set 2 keyboard", "ImExPS/2 Generic Explorer Mouse"),
                 "x86_64": ("AT Translated Set 2 keyboard", "ImExPS/2 Generic Explorer Mouse"),
                 "aarch64": ("QEMU Virtio Keyboard", "QEMU Virtio Mouse"),
                 ("sparc64", "ffb"): ("Sun Type 5 keyboard", "Sun Mouse")}
# Packets a Sun mouse sends before mousetest, for Linux to find its rate (find_sun_mouse_rate())
SUN_MOUSE_SEARCH_PACKETS = 24
RGB = [bytes(255 if index & bit else 0 for bit in (4, 2, 1)) for index in range(8)]
MODE = re.compile(rb"WISP-FB v=1 dev=/dev/fb0 xres=(\d+) yres=(\d+) bpp=(8|16|32) "
                  rb"visual=(\d+) line=(\d+) drawn=1\r?\n")
# Displays whose firmware draws a console of its own with the card's engine, which Linux's driver
# then draws with too: the Creator3D's FCode (openbios/ffb) draws with the FBC, and Linux's ffb
# writes the raster op and colours only when its cached copy changes. If the firmware leaves the
# FBC set otherwise, fbcon's text comes out as cells of one colour. check_fbcon() boots these with
# fbcon on the screen (console=tty0) and looks at the text.
FBCON_DISPLAYS = {("sparc64", "ffb")}
# The VT shell's prompt (init.c) in fbcon's colours: "wisp" bold green, the architecture bold blue
# (the VT palette's 10 and 12), and the fewest pixels of each that count as drawn text
FBCON_COLOURS = {"green": (85, 255, 85), "blue": (85, 85, 255)}
FBCON_MIN_PIXELS = 16


def display_args(display, arch=None):
    """Display and input devices for the selected machine."""
    args = ["-device" if display == "bochs-display" else "-vga", display]
    if display == "bochs-display":
        args += ["-device", "virtio-keyboard-pci", "-device", "virtio-mouse-pci"]
    elif display == "ffb":
        # The Creator3D in the UPA slot (OpenBIOS probes it and runs the card's FCode), with the Sun
        # keyboard and mouse on the EBus's su ports instead of the 8042
        args += ["-machine", "sun-keyboard=on"]
    elif arch == "sparc64":
        # The EBus 8042's PS/2 keyboard and mouse: Linux's sparc i8042 probe needs the mouse child
        # that openbios-sparc64 0035 adds with this option (older firmware ignores it)
        args += ["-prom-env", "ps2-mouse?=true"]
    return args


def ffb_takes_bytes(firmware=None):
    """Whether this QEMU's Creator3D takes a byte written through its 24-bit view (dfb24), as Linux's
    write() on /dev/fb0 stores (pve-qemu wsh/0416): without it the guest hangs in its first write().
    Asked of the device itself through qtest, so a published package from before the patch is
    skipped rather than failed."""
    pixel, dfb24 = 0x1fc03000000, 0x1fc02000000
    cmd = [run.ARCHES["sparc64"][0], "-M", "sun4u", "-vga", "ffb", "-display", "none",
           "-accel", "qtest", "-qtest", "stdio", *(["-L", firmware] if firmware else [])]
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return False
    # qtest answers each command with one line and runs until it is stopped
    timer = threading.Timer(30, proc.kill)
    timer.start()
    answers = []
    try:
        proc.stdin.write(f"writel {pixel:#x} 0\nwriteb {dfb24 + 1:#x} 0x11\nreadl {pixel:#x}\n")
        proc.stdin.flush()
        while len(answers) < 3:
            line = proc.stdout.readline()
            if not line:
                break
            if line.startswith(("OK", "FAIL", "ERR")):
                answers.append(line.split())
    except OSError:
        pass
    finally:
        timer.cancel()
        proc.kill()
        proc.wait()
    return len(answers) == 3 and answers[2][:1] == ["OK"] and int(answers[2][1], 16) == 0x110000


def mandel_image(width, height):
    """Return the sum of the iteration counts and the packed visible RGB rows."""
    xs = [MANDEL_X0 + 12288 * x // width for x in range(width)]
    rows = []
    checksum = 0
    palette = [RGB[0]] + [RGB[1 + (n - 1) % 7] for n in range(1, MANDEL_ITER)] + [RGB[0]]
    for y in range(height):
        cy = -4712 + 9424 * y // height
        counts = [mandel_count(cx, cy) for cx in xs]
        checksum += sum(counts)
        rows.append(b"".join(palette[n] for n in counts))
    return checksum & 0xffffffff, rows


def check_ppm(data, width, height, rows=None):
    header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\n", data)
    if not header or tuple(map(int, header.groups())) != (width, height):
        raise ValueError(f"expected a {width}x{height} P6 screendump")
    pixels = memoryview(data)[header.end():]
    if width < 16 or height < 3 or len(pixels) != width * height * 3:
        raise ValueError("invalid raster dimensions or length")
    border = RGB[7] * width
    interior = RGB[7] + b"".join(RGB[x * 8 // width] for x in range(1, width - 1)) + RGB[7]
    for y in range(height):
        expected = rows[y] if rows is not None else (border if y in (0, height - 1) else interior)
        row = pixels[y * width * 3:(y + 1) * width * 3]
        if row != expected:
            x = next(i for i, (a, b) in enumerate(zip(row, expected)) if a != b) // 3
            raise ValueError(f"pixel ({x},{y}) is {tuple(row[3*x:3*x+3])}, "
                             f"expected {tuple(expected[3*x:3*x+3])}")


def check_fbcon(data):
    """The VT shell's prompt as fbcon draws it: its green and blue on the screen, not cells of one
    colour. Returns the pixel count of each prompt colour."""
    header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\n", data)
    if not header:
        raise ValueError("expected a P6 screendump")
    width, height = map(int, header.groups())
    pixels = data[header.end():]
    if len(pixels) != width * height * 3:
        raise ValueError("invalid raster length")
    counts = Counter(zip(pixels[0::3], pixels[1::3], pixels[2::3]))
    found = {name: counts[colour] for name, colour in FBCON_COLOURS.items()}
    if min(found.values()) < FBCON_MIN_PIXELS:
        white = counts[(255, 255, 255)] * 100 // (width * height)
        raise ValueError("no shell prompt in fbcon's colours on the console (" +
                         ", ".join(f"{name} {n}" for name, n in found.items()) +
                         f" pixels; {white}% of the screen white: text drawn as solid cells?)")
    return found


async def qmp(reader, writer, command, **arguments):
    writer.write(json.dumps({"execute": command, "arguments": arguments}).encode() + b"\n")
    await writer.drain()
    while True:
        reply = json.loads(await reader.readline())
        if "return" in reply:
            return
        if "event" not in reply:
            raise RuntimeError(f"{command}: {reply}")


def sun_input(arch, display):
    """Whether the machine's keyboard and mouse are Sun ones (the SS-5's, sun4u's with the FFB)."""
    return (arch, display) in INPUT_DEVICES or arch == "sparc32"


def input_device(line, kind, arch, display=None):
    """The evdev name from keytest's or mousetest's WISP-KEYBOARD/WISP-MOUSE line, which must be the
    machine's own device: a fallback keyboard or mouse would hide a broken one."""
    match = re.search(rb"WISP-" + kind.upper().encode() + rb" dev=\S+ name=(.*?)\r?$", line)
    want = INPUT_DEVICES.get((arch, display), INPUT_DEVICES[arch])[kind == "mouse"]
    if not match or match[1].decode(errors="replace") != want:
        raise ValueError(f"{arch}: expected the {kind} {want!r}, found {line!r}")
    return want


async def check_keyboard(proc, arch, display, reader, writer, until, prompt):
    proc.stdin.write(b"keytest\n")
    # Inject only after the keyboard is open.
    while True:
        line = await until(b"\n")
        if b"WISP-KEYBOARD dev=" in line:
            input_device(line, "keyboard", arch, display)
            break
        if b"keytest:" in line:
            raise RuntimeError(line.decode().strip())
    keys = ("a", "b", "ret", "esc")
    for key in keys:
        await qmp(reader, writer, "send-key", keys=[{"type": "qcode", "data": key}],
                  **{"hold-time": 30})
        await asyncio.sleep(0.06)
    answer = await until(prompt)
    codes = [int(n) for n in re.findall(rb"^WISP-KEY v=1 code=(\d+) value=1\r?$", answer, re.M)]
    if codes != [30, 48, 28, 1]:
        raise ValueError(f"sent {keys}, received {answer!r}")
    print(f"{arch}/{display} {line.decode().strip()} sent {keys}, received {codes}", flush=True)


def mouse_events(answer, exact=None):
    """The mouse events; the net motion must be right and down (exactly `exact`, (dx, dy), when
    given), the buttons left press and release, then right press."""
    events = [tuple(map(int, match)) for match in re.findall(
        rb"^WISP-MOUSE-EV type=(\d+) code=(\d+) value=(-?\d+)\r?$", answer, re.M)]
    motion = [sum(v for t, c, v in events if t == 2 and c == axis) for axis in (0, 1)]
    buttons = [(c, v) for t, c, v in events if t == 1]
    if (min(motion) <= 0 or (exact is not None and tuple(motion) != exact)
            or buttons != [(272, 1), (272, 0), (273, 1)]):
        raise ValueError(f"unexpected mouse motion or buttons: {answer!r}")
    return events


async def find_sun_mouse_rate(reader, writer):
    """Move a Sun mouse until Linux has its rate. A Sun mouse sends at 1200 baud;
    Linux opens it at 4800 and finds 1200 from what a receiver at another rate makes of the packets:
    a break makes it try the next rate, 9600, 1200, but not within 8 characters of the last try, and
    after a try it takes nothing until a 0x87, the first byte of a packet with no button down
    (suncore_mouse_baud_detection()). The first packets are lost, as when one first moves the mouse
    of a real Sun: about 3 on the ESCC and 9 on the su port (sun4u-sunmouse-test), here 24. Always the
    same way: the moves the mouse adds up while a packet is on its way must not cancel out to none."""
    for _ in range(SUN_MOUSE_SEARCH_PACKETS):
        await qmp(reader, writer, "input-send-event", events=[
            {"type": "rel", "data": {"axis": "x", "value": 2}}])
        await asyncio.sleep(0.06)


async def check_mouse(proc, arch, display, reader, writer, until, prompt):
    if sun_input(arch, display):
        await find_sun_mouse_rate(reader, writer)
    proc.stdin.write(b"mousetest\n")
    while True:
        line = await until(b"\n")
        if b"WISP-MOUSE dev=" in line:
            input_device(line, "mouse", arch, display)
            break
        if b"mousetest:" in line:
            raise RuntimeError(line.decode().strip())
    move = (10, 5)
    await qmp(reader, writer, "input-send-event", events=[
        {"type": "rel", "data": {"axis": axis, "value": value}}
        for axis, value in zip(("x", "y"), move)])
    for button in ("left", "right"):
        for down in (True, False):
            await qmp(reader, writer, "input-send-event", events=[
                {"type": "btn", "data": {"button": button, "down": down}}])
            await asyncio.sleep(0.06)
    # A Sun mouse splits the move and adds a compensating step: only its direction counts
    events = mouse_events(await until(prompt), None if sun_input(arch, display) else move)
    print(f"{arch}/{display} {line.decode().strip()} events={events}", flush=True)


async def exercise(proc, arch, display, monitor, ppm, log):
    async def until(marker):
        try:
            data = await proc.stdout.readuntil(marker)
        except asyncio.IncompleteReadError as exc:
            log.write(exc.partial)
            raise RuntimeError(f"QEMU exited before {marker!r}; see {log.name}") from exc
        log.write(data)
        return data

    prompt = b"\x1b[0m> "
    await until(prompt)
    proc.stdin.write(b"fbtest\n")
    answer = await until(prompt)
    mode = MODE.search(answer)
    if not mode:
        raise RuntimeError(f"{arch}/{display}: {answer.decode(errors='replace')}")
    print(f"{arch}/{display} {mode[0].decode().strip()}", flush=True)
    width, height, bpp, visual, stride = map(int, mode.groups())
    if (bpp, visual) not in ((8, 3), (16, 2), (32, 2)) or stride < width * (bpp // 8):
        raise ValueError(f"unexpected framebuffer layout: {mode[0]!r}")
    reader, writer = await asyncio.open_unix_connection(monitor)
    try:
        if "QMP" not in json.loads(await reader.readline()):
            raise RuntimeError("missing QMP greeting")
        await qmp(reader, writer, "qmp_capabilities")

        async def check_screen(path, rows=None):
            # DRM may defer copying the fbdev shadow buffer to VGA memory.
            for attempt in range(10):
                await qmp(reader, writer, "screendump", filename=str(path))
                try:
                    check_ppm(path.read_bytes(), width, height, rows)
                    break
                except ValueError:
                    if attempt == 9:
                        raise
                    await asyncio.sleep(0.1)
            print(f"{path.name}: all {width * height} pixels passed", flush=True)

        await check_screen(ppm)
        start = time.monotonic()
        proc.stdin.write(b"mandel fb\n")
        answer = await until(prompt)
        elapsed = time.monotonic() - start
        checksum, rows = mandel_image(width, height)
        expected = (f"WISP-FBMANDEL v=1 xres={width} yres={height} bpp={bpp} "
                    f"iter={MANDEL_ITER} sum={checksum}")
        if expected.encode() not in answer.splitlines():
            raise ValueError(f"expected {expected!r}, received {answer!r}")
        print(f"{arch}/{display} {expected} ({elapsed:.2f} s)", flush=True)
        await check_screen(ppm.with_name(ppm.stem + "-mandel.ppm"), rows)

        await check_keyboard(proc, arch, display, reader, writer, until, prompt)
        await check_mouse(proc, arch, display, reader, writer, until, prompt)
    finally:
        writer.close()
        await writer.wait_closed()
    proc.stdin.write(b"poweroff\n")
    log.write(await proc.stdout.read())
    if await proc.wait():
        raise RuntimeError(f"{arch}/{display}: QEMU exited with {proc.returncode}")


async def exercise_fbcon(proc, arch, display, monitor, ppm, log):
    """fbcon's text on the screen: the VT shell's prompt in its colours (check_fbcon)."""
    prompt = b"\x1b[0m> "
    try:
        log.write(await proc.stdout.readuntil(prompt))
    except asyncio.IncompleteReadError as exc:
        log.write(exc.partial)
        raise RuntimeError(f"QEMU exited before {prompt!r}; see {log.name}") from exc
    reader, writer = await asyncio.open_unix_connection(monitor)
    try:
        if "QMP" not in json.loads(await reader.readline()):
            raise RuntimeError("missing QMP greeting")
        await qmp(reader, writer, "qmp_capabilities")
        # PID 1 waits for the VT shell's first prompt (up to 5 s) before it prints its own
        for attempt in range(20):
            await qmp(reader, writer, "screendump", filename=str(ppm))
            try:
                found = check_fbcon(ppm.read_bytes())
                break
            except ValueError:
                if attempt == 19:
                    raise
                await asyncio.sleep(0.5)
        print(f"{ppm.name}: fbcon's prompt in its colours (" +
              ", ".join(f"{name} {n}" for name, n in found.items()) + " pixels)", flush=True)
    finally:
        writer.close()
        await writer.wait_closed()
    proc.stdin.write(b"poweroff\n")
    log.write(await proc.stdout.read())
    if await proc.wait():
        raise RuntimeError(f"{arch}/{display}: QEMU exited with {proc.returncode}")


async def boot(arch, display, dest, timeout, fbcon=False):
    """One boot of the framebuffer kernel: fbtest, mandel fb, keyboard and mouse, or with fbcon,
    fbcon's text with console=tty0 (before console=ttyS0, which stays /dev/console: PID 1's shell
    on serial, the VT shell's on the screen)."""
    machine = run.ARCHES[arch][1][1]
    stem = dest / f"{machine}-{display}{'-fbcon' if fbcon else ''}"
    with tempfile.TemporaryDirectory() as tmp, stem.with_suffix(".log").open("wb") as log:
        monitor = Path(tmp) / "qmp"
        extra = [*display_args(display, arch), "-qmp", f"unix:{monitor},server=on,wait=off"]
        cmd = run.qemu_command(arch, kernel=str(Path(run.HERE) / "out" / arch / "kernel-fb"),
                               firmware=os.getenv("WISP_FIRMWARE"), interactive=True, extra=extra)
        if fbcon:
            at = cmd.index("-append") + 1
            cmd[at] = "console=tty0 " + cmd[at]
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE,
                                                    stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT)
        try:
            await asyncio.wait_for((exercise_fbcon if fbcon else exercise)(
                proc, arch, display, monitor, stem.with_suffix(".ppm"), log), timeout)
        finally:
            if proc.returncode is None:
                proc.kill()
                log.write((await proc.communicate())[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=DISPLAYS, action="append")
    parser.add_argument("--display", action="append",
                        help="only these displays (default: each display of each architecture)")
    parser.add_argument("--output", type=Path, default=Path(run.HERE) / "out/framebuffer")
    parser.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    failures = 0
    for arch in args.arch or DISPLAYS:
        for display in DISPLAYS[arch]:
            if args.display and display not in args.display:
                continue
            if (arch, display) in FBCON_DISPLAYS:
                try:
                    asyncio.run(boot(arch, display, args.output.resolve(), args.timeout, fbcon=True))
                except (OSError, ValueError, RuntimeError, EOFError, asyncio.TimeoutError) as exc:
                    print(f"{arch}/{display} fbcon: {type(exc).__name__}: {exc}", file=sys.stderr)
                    failures += 1
            if display == "ffb" and not ffb_takes_bytes(os.getenv("WISP_FIRMWARE")):
                print(f"{arch}/{display}: skipped, this QEMU's FFB takes no byte through dfb24 "
                      "(pve-qemu wsh/0416)", flush=True)
                continue
            try:
                asyncio.run(boot(arch, display, args.output.resolve(), args.timeout))
            except (OSError, ValueError, RuntimeError, EOFError, asyncio.TimeoutError) as exc:
                print(f"{arch}/{display}: {type(exc).__name__}: {exc}", file=sys.stderr)
                failures += 1
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
