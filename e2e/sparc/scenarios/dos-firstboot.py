"""The first boot of an installed DOS from its hard disk: make the result predictable.

MS-DOS (FLAVOUR=msdos): replaces SETUP's CONFIG.SYS and AUTOEXEC.BAT with known ones (CONFIG below:
"himem" = HIMEM.SYS and DOS=HIGH; "emm386" adds EMM386 NOEMS and DOS=HIGH,UMB) without SMARTDRV, so
a VM that is stopped from outside loses nothing; KEYBOARD (us) other than us adds `KEYB <layout>`.
IDLE picks the idle driver, so the VM doesn't keep a host core busy at the prompt: "wshidle"
(default: WSHIDLE.COM from dos_tools.py, typed in with DEBUG as C:\\DOS\\WSHIDLE.COM and loaded by
AUTOEXEC.BAT; HLT in INT 28h, busy programs keep their speed), "power" (MS-DOS's own POWER.EXE in
CONFIG.SYS: idles as well, but programs that poll the keyboard run 2.5-10 times slower) or "none".
CONFIG "plain" (DOS 3.31, which has no HIMEM.SYS) is FILES and BUFFERS only. DOSDIR (C:\\DOS) is where
the DOS files are (MS-DOS 7.1's setup puts them in C:\\DOS71); DEBUG is the command that starts DEBUG
(C:\\DOS\\DEBUG where nothing has set a PATH yet, as after DOS 3.31's install by hand). KEEP_CONFIG=yes
keeps the CONFIG.SYS and AUTOEXEC.BAT that the installer wrote (MS-DOS 7.1's: its CD-ROM driver and
MSCDEX, no SMARTDRV) and only appends the idle driver to AUTOEXEC.BAT. CD_DRIVERS=yes: the first medium in
SWAPS is the CD-ROM driver floppy (answer_media.freedos_cdrom: FreeDOS's UDVD2.SYS, SHSUCDX.COM and,
for CONFIG "plain", the XMS driver HIMEMX.EXE), whose drivers are copied to DOSDIR and loaded by
CONFIG.SYS (UDVD2 /D:CDROM1) and AUTOEXEC.BAT (SHSUCDX /D:CDROM1: the CD drive becomes D:); the VM
needs a CD drive (ide2), empty or not. FreeDOS (FLAVOUR=freedos) keeps
its own FDCONFIG.SYS/FDAUTO.BAT. Both write the marker C:\\WSHLAB.TXT
(MARKER: its lines, from install.Job.marker()) and end at the prompt; the lab then stops the VM.
"""
import os
import re
import sys
import time

import _dos

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dos_tools  # noqa: E402

DEFAULTS = {"FLAVOUR": "msdos", "CONFIG": "himem", "KEYBOARD": "us", "MARKER": "target=manual", "TIMEOUT": "300",
            "IDLE": "wshidle", "DOSDIR": "C:\\DOS", "DEBUG": "DEBUG", "CD_DRIVERS": "no"}

# {d}: DOSDIR
CONFIGS = {
    "himem": ["DEVICE={d}\\HIMEM.SYS", "DOS=HIGH", "FILES=30", "BUFFERS=20"],
    "emm386": ["DEVICE={d}\\HIMEM.SYS", "DEVICE={d}\\EMM386.EXE NOEMS", "DOS=HIGH,UMB", "FILES=30",
               "BUFFERS=20"],
    "plain": ["FILES=30", "BUFFERS=20"],
}


WSHIDLE = "{d}\\WSHIDLE.COM"
POWER = "DEVICE={d}\\POWER.EXE"
# CD_DRIVERS=yes: the drivers from the CD-ROM driver floppy; HIMEMX.EXE only without HIMEM.SYS (UDVD2 needs XMS)
CD_NAME = "CDROM1"
CD_CONFIG = ["DEVICE={d}\\UDVD2.SYS /D:" + CD_NAME]
CD_XMS = "DEVICE={d}\\HIMEMX.EXE"
CD_AUTOEXEC = "{d}\\SHSUCDX /D:" + CD_NAME


def cd_files(v):
    """The files the first boot copies from the CD-ROM driver floppy."""
    return ["UDVD2.SYS", "SHSUCDX.COM"] + (["HIMEMX.EXE"] if v["CONFIG"] == "plain" else [])


def qemu_args(v, out):
    return _dos.qemu_args({**v, "BOOT": v.get("BOOT", "c")}, out)


def dosdir(v):
    return v.get("DOSDIR") or DEFAULTS["DOSDIR"]


def config(v):
    lines = CONFIGS[v["CONFIG"]] + ([POWER] if v["IDLE"] == "power" else [])
    if v.get("CD_DRIVERS") == "yes":
        lines = lines + ([CD_XMS] if v["CONFIG"] == "plain" else []) + CD_CONFIG
    return [x.format(d=dosdir(v)) for x in lines]


def autoexec(v):
    d = dosdir(v)
    lines = ["@ECHO OFF", "PROMPT $P$G", f"PATH {d}", f"SET TEMP={d}"]
    if v["KEYBOARD"].lower() != "us":
        lines.append(f"KEYB {v['KEYBOARD'].upper()},,{d}\\KEYBOARD.SYS")
    if v.get("CD_DRIVERS") == "yes":
        lines.append(CD_AUTOEXEC.format(d=d))
    if v["IDLE"] == "wshidle":
        lines.append(WSHIDLE.format(d=d))
    return lines


def copy_cd_drivers(m, v):
    """CD_DRIVERS=yes: the CD-ROM driver floppy (the first medium in SWAPS) into A:, its drivers copied to
    DOSDIR, the drive emptied again."""
    swaps = _dos.swaps(v)
    if not swaps:
        raise ValueError("CD_DRIVERS=yes needs the CD-ROM driver floppy as the first medium in SWAPS")
    drive, volume = swaps[0]
    m.change_medium(drive, volume)
    time.sleep(1)
    for name in cd_files(v):
        out = _dos.run(m, f"COPY A:\\{name} {dosdir(v)}")
        if not re.search(r"\b1 [Ff]ile\(s\) copied", out):
            raise AssertionError(f"COPY A:\\{name} printed {out!r}")
    m.change_medium(drive, "none")
    m.vga_snap("the CD-ROM drivers copied")
    _dos.run(m, "CLS")


def run(m, v):
    _dos.boot_to_prompt(m, int(v["TIMEOUT"]))
    m.vga_snap("first boot: the prompt")
    if v["FLAVOUR"] == "msdos":
        _dos.run(m, "CLS")
        if v["IDLE"] not in ("wshidle", "power", "none"):
            raise ValueError(f"IDLE={v['IDLE']!r}: wshidle, power or none")
        if v["IDLE"] == "wshidle":
            _dos.debug_write(m, WSHIDLE.format(d=dosdir(v)), dos_tools.idle_tsr(), debug=v.get("DEBUG", "DEBUG"))
            _dos.run(m, "CLS")
        if v.get("CD_DRIVERS") == "yes":
            copy_cd_drivers(m, v)
        if v.get("KEEP_CONFIG") == "yes":
            if v["IDLE"] == "wshidle":
                _dos.run(m, f"ECHO {WSHIDLE.format(d=dosdir(v))}>>C:\\AUTOEXEC.BAT")
        else:
            _dos.write_file(m, "C:\\CONFIG.SYS", config(v))
            _dos.write_file(m, "C:\\AUTOEXEC.BAT", autoexec(v))
    _dos.run(m, "CLS")
    _dos.write_file(m, "C:\\WSHLAB.TXT", v["MARKER"].splitlines())
    out = _dos.run(m, "TYPE C:\\WSHLAB.TXT")
    m.vga_snap("the marker")
    first = v["MARKER"].splitlines()[0]
    # a marker longer than the screen has scrolled its first line off; write_file checked its size
    if first not in out and not _dos.readback_scrolled([x.rstrip() for x in out.splitlines()],
                                                       v["MARKER"].splitlines()):
        raise AssertionError(f"C:\\WSHLAB.TXT doesn't start with {first!r}:\n{out}")
