"""Helpers for Windows 3.x on top of an installed MS-DOS (the `wfw311` and `win31` targets): the batch
setup's settings file, the floppies copied to the hard disk, SETUP /H followed through its graphical
part, and Windows started and ended from the DOS prompt. Shared by win3-firstboot.py and
win3-boot-disk.py; the console is the VGA text screen (_dos.py) while DOS runs and the framebuffer
(OCR) while Windows does.

Nothing from Microsoft's disks is in here: the settings file is the lab's own, with profile names
that SETUP.INF and WINNET.INF on Disk 1 and Disk 6 define.
"""
import os
import re
import time

import _dos
import lab

SOURCE = "C:\\WININST"  # the disks' files, copied from the floppies (Setup finds every disk there)
SETTINGS = SOURCE + "\\WSHLAB.SHH"
WINDIR = "C:\\WINDOWS"
# Run by `WIN C:\WSHWIN.BAT` in the check: an MS-DOS application started by Windows, whose environment
# Windows gives `windir` (only inside Windows), written to a file the check reads back from DOS.
PROBE = "C:\\WSHWIN.BAT"
PROBE_OUT = "C:\\WSHWIN.TXT"


def settings(flavour, user="wsh-lab", company="wsh-pve"):
    """The lines of the batch setup's settings file (SETUP /H:<file>): no System Configuration screen,
    an IBM-compatible PC with VGA (640x480x16, Windows' own driver), a PS/2 mouse, the US enhanced
    keyboard, C:\\WINDOWS, no network (WfW: `nonet`), no printer, no tutorial, nothing set up from the
    disk, and Setup leaves CONFIG.SYS and AUTOEXEC.BAT alone (its proposals go to CONFIG.WIN and
    AUTOEXEC.WIN in C:\\WINDOWS; the first boot adds what Windows needs) and exits to DOS.
    `flavour`: "wfw311" or "win31". Every line can be typed with ECHO (_dos.write_file)."""
    if flavour not in ("wfw311", "win31"):
        raise ValueError(f"flavour {flavour!r}: wfw311 or win31")
    lines = ["[sysinfo]", "showsysinfo=no",
             "[configuration]", "machine=ibm_compatible", "display=vga", "mouse=ps2mouse",
             "network=nonet", "keyboard=t4s0enha", "language=enu", "kblayout=nodll",
             "[windir]", WINDIR.lower(),
             "[userinfo]", f'"{user}"', f'"{company}"']
    if flavour == "wfw311":
        # WfW's own section; with network=nonet it isn't used, but MakeProtocol=no keeps Setup from
        # asking for a network card should it look
        lines += ["[network]", "MakeProtocol=no"]
    lines += ["[endinstall]", "configfiles=save", "endopt=exit"]
    for line in lines:
        if re.search(r"[<>|]", line) or len(line) > 100:
            raise ValueError(f"can't ECHO {line!r}")
    return lines


def config_sys(base, wfw=True):
    """CONFIG.SYS for Windows: the first boot's (HIMEM.SYS, which Windows needs) plus what Setup proposes
    in CONFIG.WIN apart from SMARTDRV (a write cache, which a VM stopped from outside would lose):
    IFSHLP.SYS (WfW 3.11 only: the real-mode helper of its 32-bit file access) and STACKS=9,256."""
    return list(base) + ([f"DEVICE={WINDIR}\\IFSHLP.SYS"] if wfw else []) + ["STACKS=9,256"]


def autoexec_bat(base):
    """AUTOEXEC.BAT for Windows: the first boot's, with C:\\WINDOWS on the PATH."""
    return [f"PATH C:\\DOS;{WINDIR}" if line.upper().startswith("PATH ") else line for line in base]


def probe_bat():
    """C:\\WSHWIN.BAT: `SET` writes the environment to C:\\WSHWIN.TXT. Written with DEBUG (ECHO can't
    put a `>` into a file)."""
    return f"@ECHO OFF\r\nSET>{PROBE_OUT}\r\n".encode("ascii")


def probe_ok(text):
    """Whether the probe's output shows it ran inside Windows: `windir=C:\\WINDOWS` (Windows puts the
    variable, in lower case, only into the environment of what it starts)."""
    return re.search(r"(?m)^windir=C:\\WINDOWS\s*$", text, re.I) is not None


def copy_disks(m, swaps, drive="floppy0", timeout=900):
    """Copy every Windows floppy (SWAPS, in order) into C:\\WININST, inserting each one itself, and
    empty the drive afterwards. Returns the number of files copied."""
    if not swaps:
        raise AssertionError("no Windows floppies (SWAPS) for the first boot")
    _dos.run(m, f"MD {SOURCE}")
    total = 0
    for n, (drv, vol) in enumerate(swaps, 1):
        old = m.medium(drive)
        m.change_medium(drv, vol)
        if old is not None:
            _dos.wait_medium_change(m, drive, old)
        _dos.run(m, "CLS")
        out = _dos.run(m, f"COPY A:\\*.* {SOURCE}", timeout=timeout)
        got = re.search(r"(\d+) file\(s\) copied", out)
        if not got or not int(got.group(1)):
            raise AssertionError(f"disk {n}: COPY printed {out[-400:]!r}")
        total += int(got.group(1))
        m.log(f"disk {n}: {got.group(1)} files copied")
        m.vga_snap(f"Windows disk {n} copied to {SOURCE}")
    m.change_medium(drive, "none")
    return total


def wait_graphics(m, timeout):
    """Wait until the VGA leaves text mode (Windows has started); returns the seconds it took."""
    t0, end = time.time(), time.time() + timeout
    while time.time() < end:
        m._check_alive()
        if not m.vga_screen().text_mode:
            m.log(f"graphics mode after {time.time() - t0:.0f}s")
            return time.time() - t0
        time.sleep(1)
    raise lab.Timeout(f"still in text mode after {timeout}s:\n{m.vga_screen().text}")


def wait_back_at_prompt(m, timeout, snap_every=120, what="Windows"):
    """After a command that starts Windows (SETUP's graphical part, WIN): wait until the VGA is in a
    graphics mode, then until DOS's prompt is back in text mode. A screenshot every `snap_every`
    seconds while Windows runs goes into the evidence. Returns the seconds Windows ran."""
    end = time.time() + timeout
    t_gfx, last_snap = None, 0
    while time.time() < end:
        m._check_alive()
        s = m.vga_screen()
        if not s.text_mode:
            if t_gfx is None:
                t_gfx = time.time()
                m.log(f"{what}: graphics mode")
            if time.time() - last_snap >= snap_every:
                m.snap(f"{what} running", fb=True, term=False)
                last_snap = time.time()
        elif t_gfx is not None and re.search(_dos.PROMPT, s.cursor_line(), re.M):
            ran = time.time() - t_gfx
            m.log(f"{what}: back at the prompt after {ran:.0f}s in graphics mode")
            return ran
        time.sleep(1)
    png = m.screendump("_timeout")
    raise lab.Timeout(f"{what}: not back at the DOS prompt within {timeout}s; OCR of the screen:\n"
                      f"{m.fb_text(png)}")


def split_swaps(swaps, drivers):
    """SWAPS as (Windows disks, driver floppies): a swap whose volume's file name is one of `drivers`
    (the DRIVERS variable: the retro driver pack's floppies, targets_dos.RETRO_DRIVERS) is a driver
    floppy, the rest are Windows' Setup disks, each list in its order."""
    names = set(drivers.split())
    def name(vol):
        return re.split(r"[/:]", vol.split(",")[0])[-1]
    return ([s for s in swaps if name(s[1]) not in names], [s for s in swaps if name(s[1]) in names])


def parse_mode(mode):
    """"1024x768x16" -> (1024, 768, 16); "1024x768" -> (1024, 768, None)."""
    got = re.fullmatch(r"(\d+)x(\d+)(?:x(\d+))?", mode or "")
    if not got:
        raise ValueError(f"mode {mode!r}: WIDTHxHEIGHT[xBPP]")
    return int(got[1]), int(got[2]), int(got[3]) if got[3] else None


def driver_command(volume, mode):
    """The DOS command that installs a driver floppy of the retro driver pack from A: (by the floppy's
    name: winvbe-*.img or winusb-*.img), and a regex the command's file check must find afterwards.
    WINVBE: INSTALL at the mode, unattended, for C:\\WINDOWS; WINUSB: INSTUSB for C:\\WINDOWS only,
    without its sound driver (the profile has no USB sound device)."""
    name = re.split(r"[/:]", volume.split(",")[0])[-1].lower()
    if name.startswith("winvbe"):
        w, h, bpp = parse_mode(mode)
        return f"A:\\INSTALL /W:{w} /H:{h} /D:{bpp or 16} /DIR:{WINDIR}"
    if name.startswith("winusb"):
        return f"A:\\DOS\\INSTUSB /W:{WINDIR} /NOSOUND"
    raise ValueError(f"{volume}: not a floppy of the retro driver pack")


# What the installers leave: (command whose output is checked, regex), per driver
DRIVER_CHECKS = {
    "winvbe": [(f"FIND /I \"display.drv\" {WINDIR}\\SYSTEM.INI", r"(?im)^display\.drv=winvbe\.drv\s*$"),
               (f"FIND /I \"Width\" {WINDIR}\\SYSTEM.INI", r"(?im)^Width=\d+\s*$")],
    "winusb": [(f"FIND /I \"mouse.drv\" {WINDIR}\\SYSTEM.INI", r"(?im)^mouse\.drv=winmouse\.drv\s*$"),
               ("FIND /I \"WINUSB.SYS\" C:\\CONFIG.SYS", r"(?im)^DEVICE=.*\\WINUSB\.SYS")],
}


def install_drivers(m, swaps, mode, drive="floppy0", timeout=600):
    """Insert each driver floppy (from split_swaps()) and run its installer from DOS (driver_command()),
    then check what it changed (DRIVER_CHECKS) and empty the drive. Ends at the prompt; the drivers
    load at the next boot (WINUSB.SYS) and the next start of Windows."""
    for drv, vol in swaps:
        old = m.medium(drive)
        m.change_medium(drv, vol)
        if old is not None:
            _dos.wait_medium_change(m, drive, old)
        command = driver_command(vol, mode)
        _dos.run(m, "CLS")
        out = _dos.run(m, command, timeout=timeout)
        m.metrics.setdefault("drivers", {})[command] = out
        m.vga_snap(f"{command}")
        key = "winvbe" if "INSTALL" in command else "winusb"
        for check, rx in DRIVER_CHECKS[key]:
            _dos.run(m, "CLS")
            got = _dos.run(m, check)
            if not re.search(rx, got):
                raise AssertionError(f"after {command}: {check} printed {got!r}, expected {rx!r}")
        if key == "winvbe":
            winvbe_settings(m, WINVBE_SETTINGS)
        m.log(f"{key} installed")
    m.change_medium(drive, "none")


# WINVBE settings the lab adds to SYSTEM.INI [WINVBE] after INSTALL. VddMode=1: WINVBE.386 tells the
# driver to leave and set its mode around a full-screen MS-DOS box (INT 2Fh 4001h/4002h). WINVBE's
# default on QEMU's std VGA (0, the VDD alone) came back from a full-screen DOS box to a black text
# screen with the DISPI interface off (Windows 3.1, TCG; the DOS program had run); with 1 Windows'
# desktop comes back from the shadow buffer.
WINVBE_SETTINGS = {"VddMode": "1"}


def winvbe_settings(m, settings):
    """Append settings to [WINVBE] of SYSTEM.INI: INSTALL writes that section last (checked with FIND /N,
    so an append can't land in another section), then check each is there."""
    _dos.run(m, "CLS")
    sections = re.findall(r"(?m)^\[\d+\](\[[^\]]+\])", _dos.run(m, f"FIND /N \"[\" {WINDIR}\\SYSTEM.INI"))
    if not sections or sections[-1].upper() != "[WINVBE]":
        raise AssertionError(f"[WINVBE] isn't the last section of SYSTEM.INI: {sections}")
    for k, val in settings.items():
        _dos.run(m, f"ECHO {k}={val}>>{WINDIR}\\SYSTEM.INI")
    _dos.run(m, "CLS")
    got = _dos.run(m, f"FIND /N \"=\" {WINDIR}\\SYSTEM.INI")
    for k, val in settings.items():
        if not re.search(rf"(?im)^\[\d+\]{k}={val}\s*$", got):
            raise AssertionError(f"SYSTEM.INI has no {k}={val} after the append: {got[-400:]!r}")
    m.metrics["winvbe_settings"] = dict(settings)


# The Bochs DISPI registers of QEMU's std VGA (vendor 1234, device 1111) in its MMIO BAR (BAR 2, at
# 0x500: index * 2), as QEMU's vga-pci.c maps them: the mode the display really is in, whatever the
# guest driver says
DISPI_OFFSET = 0x500
DISPI_INDEX = {"id": 0, "xres": 1, "yres": 2, "bpp": 3, "enable": 4}


def dispi(m):
    """{"id", "xres", "yres", "bpp", "enable"} of the std VGA's Bochs DISPI interface, read through QMP
    (query-pci for BAR 2, pmemsave of its registers)."""
    import struct

    for bus in m.qmp.cmd("query-pci"):
        for dev in bus.get("devices", []):
            if (dev["id"]["vendor"], dev["id"]["device"]) == (0x1234, 0x1111):
                bar = next((r for r in dev.get("regions", []) if r.get("bar") == 2 and r.get("type") == "memory"), None)
                if not bar or not bar.get("address"):
                    raise AssertionError("the std VGA has no MMIO BAR 2 (mmio=off?)")
                regs = struct.unpack("<10H", m.pmem(bar["address"] + DISPI_OFFSET, 20))
                return {k: regs[i] for k, i in DISPI_INDEX.items()}
    raise AssertionError("no std VGA (1234:1111) in query-pci")


def check_display(m, png, size, bpp=None):
    """The display in the mode the check expects: the screenshot `size` (width, height) and not one
    flat colour (Machine.fb_check), more than a handful of colours (a desktop, not a blank or a text
    screen), and with `bpp` the DISPI registers: enabled, that size and depth. Returns the registers."""
    from PIL import Image

    m.fb_check(png, size)
    colours = Image.open(png).convert("RGB").getcolors(1 << 16)
    if colours is not None and len(colours) < 4:
        raise AssertionError(f"{os.path.basename(png)}: only {len(colours)} colours: not a desktop")
    regs = dispi(m)
    m.metrics["dispi"] = regs
    m.log(f"DISPI: {regs}")
    if bpp is not None and (not regs["enable"] & 1 or (regs["xres"], regs["yres"], regs["bpp"]) != (*size, bpp)):
        raise AssertionError(f"the display's DISPI mode is {regs['xres']}x{regs['yres']}x{regs['bpp']} "
                             f"(enable {regs['enable']:#x}), expected {size[0]}x{size[1]}x{bpp}")
    return regs


ABS_MAX = 0x7FFF  # QEMU's absolute axes (INPUT_EVENT_ABS_MAX); the usb-tablet reports them as they are


def move_abs(m, x, y, size):
    """Put the pointer at pixel (x, y) of a `size` screen through the absolute axes (QMP
    input-send-event: QEMU gives them to the device that takes absolute events, the USB tablet)."""
    w, h = size
    m.qmp.cmd("input-send-event", events=[
        {"type": "abs", "data": {"axis": "x", "value": min(ABS_MAX, int((x + 0.5) * (ABS_MAX + 1) / w))}},
        {"type": "abs", "data": {"axis": "y", "value": min(ABS_MAX, int((y + 0.5) * (ABS_MAX + 1) / h))}}])


# Pointer positions for pointer_check(), as fractions of the screen: far apart, none at an edge
POINTER_SPOTS = ((0.30, 0.65), (0.70, 0.30), (0.45, 0.85))
POINTER_SLACK = 3  # pixels between where the tablet put the pointer and the arrow's tip on the screen
POINTER_BOX = 40  # the arrow fits in this many pixels right of and below its tip


def pointer_tip(diff, x, y):
    """Where the pointer's arrow starts near (x, y) in a difference image (PIL "1" or "L"): the top-left
    of the changed pixels in the box from (x, y) - POINTER_BOX/2 to (x, y) + POINTER_BOX, or None."""
    half = POINTER_BOX // 2
    box = (max(0, x - half), max(0, y - half), min(diff.width, x + POINTER_BOX), min(diff.height, y + POINTER_BOX))
    bbox = diff.crop(box).getbbox()
    return None if bbox is None else (box[0] + bbox[0], box[1] + bbox[1])


def changed_outside(diff, spots):
    """The bounding box of changed pixels outside the boxes around `spots` (pixel positions), or None."""
    from PIL import ImageDraw

    rest = diff.copy()
    draw = ImageDraw.Draw(rest)
    half = POINTER_BOX // 2
    for x, y in spots:
        draw.rectangle((x - half, y - half, x + POINTER_BOX, y + POINTER_BOX), fill=0)
    return rest.getbbox()


def pointer_check(m, size, settle=2.0):
    """Move the pointer with absolute positions on the USB tablet to each of POINTER_SPOTS and prove
    from screenshots that Windows' pointer went exactly there: between two screenshots only the
    pointer moved, the changed pixels are the arrow at the old spot and at the new one, and the new
    arrow's tip is within POINTER_SLACK pixels of the position sent. WINVBE draws the pointer into the
    frame buffer on std VGA, so the screenshot has it. Returns the tips found."""
    from PIL import Image, ImageChops

    w, h = size
    spots = [(int(fx * w), int(fy * h)) for fx, fy in POINTER_SPOTS]
    found = []
    move_abs(m, *spots[0], size)
    time.sleep(settle)
    before = Image.open(m.screendump("_pointer0")).convert("RGB")
    for n, (x, y) in enumerate(spots[1:] + spots[:1], 1):
        prev = spots[n - 1]
        move_abs(m, x, y, size)
        time.sleep(settle)
        png = m.screendump(f"_pointer{n}")
        after = Image.open(png).convert("RGB")
        diff = ImageChops.difference(before, after).convert("L").point(lambda p: 255 if p else 0)
        tip = pointer_tip(diff, x, y)
        old = pointer_tip(diff, *prev)
        outside = changed_outside(diff, [prev, (x, y)])
        m.log(f"pointer to {(x, y)}: arrow at {tip}, gone from {prev}: {old}, other changes: {outside}")
        if tip is None:
            raise AssertionError(f"the pointer didn't move to {(x, y)}: nothing changed there (USB tablet not driven?)")
        if abs(tip[0] - x) > POINTER_SLACK or abs(tip[1] - y) > POINTER_SLACK:
            raise AssertionError(f"the pointer went to {tip}, not {(x, y)} (more than {POINTER_SLACK} px off)")
        if old is None:
            raise AssertionError(f"nothing changed at the pointer's previous spot {prev}")
        if outside is not None:
            raise AssertionError(f"more than the pointer changed between the screenshots: {outside}")
        found.append({"sent": [x, y], "tip": list(tip)})
        before = after
    m.metrics["pointer"] = found
    return found


def exit_windows(m, timeout=180):
    """End Windows from Program Manager (focused): Alt-F4 and Enter on "This will end your Windows
    session". Retries once when the first keys were lost. Returns at the DOS prompt."""
    for attempt in range(3):
        _dos.key(m, "alt-f4")
        time.sleep(3)
        _dos.key(m, "ret")
        end = time.time() + timeout / 3
        while time.time() < end:
            s = m.vga_screen()
            if s.text_mode and re.search(_dos.PROMPT, s.cursor_line(), re.M):
                m.log(f"Windows ended (attempt {attempt + 1})")
                return s
            m._check_alive()
            time.sleep(1)
        m.snap(f"still in Windows after Alt-F4, Enter (attempt {attempt + 1})", fb=True, term=False)
    raise lab.Timeout("Windows didn't end after Alt-F4, Enter (3 attempts)")
