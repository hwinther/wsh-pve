"""Helpers for Windows 3.x on top of an installed MS-DOS (the `wfw311` and `win31` targets): the batch
setup's settings file, the floppies copied to the hard disk, SETUP /H followed through its graphical
part, and Windows started and ended from the DOS prompt. Shared by win3-firstboot.py and
win3-boot-disk.py; the console is the VGA text screen (_dos.py) while DOS runs and the framebuffer
(OCR) while Windows does.

Nothing from Microsoft's disks is in here: the settings file is the lab's own, with profile names
that SETUP.INF and WINNET.INF on Disk 1 and Disk 6 define.
"""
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
