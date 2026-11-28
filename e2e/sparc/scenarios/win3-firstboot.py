"""The first boot of the MS-DOS 6.22 install, then Windows 3.x on top of it (the `wfw311` and `win31`
targets): everything dos-firstboot.py does (WSHIDLE.COM, CONFIG.SYS, AUTOEXEC.BAT, the marker), then
the Windows floppies (SWAPS, inserted by this scenario: install.py hands it the target's media with
`at: "firstboot"`) copied into C:\\WININST, Windows' batch setup (`SETUP /H:` with the lab's settings
file, _win3.settings()) run from there and followed through its graphical part until it exits to DOS,
and CONFIG.SYS / AUTOEXEC.BAT extended with what Windows needs (IFSHLP.SYS, C:\\WINDOWS on the PATH).
Setup's own proposals (C:\\WINDOWS\\CONFIG.WIN, AUTOEXEC.WIN) go into the evidence. Ends at the prompt.

Variables: those of dos-firstboot.py, WINDOWS (wfw311 | win31), SWAPS, SETUP_TIMEOUT (seconds for
SETUP; 3600). Own QEMU: DISK=<a copy of an installed msdos622 disk> SWAPS="floppy0=Disk01.img ...".
"""
import os

import _dos
import _win3
import lab

dos_firstboot = lab.load_scenario(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dos-firstboot.py"))

DEFAULTS = {**dos_firstboot.DEFAULTS, "WINDOWS": "wfw311", "SWAPS": "", "SETUP_TIMEOUT": "3600", "DOS": "yes"}


def qemu_args(v, out):
    return dos_firstboot.qemu_args(v, out)


def run(m, v):
    if v["FLAVOUR"] != "msdos":
        raise ValueError("Windows 3.x goes on top of MS-DOS (FLAVOUR=msdos)")
    if v["DOS"] == "yes":  # "no": the DOS part is done already (a disk from an earlier first boot)
        dos_firstboot.run(m, v)
    else:
        _dos.boot_to_prompt(m, int(v["TIMEOUT"]))
    _dos.run(m, "CLS")
    files = _win3.copy_disks(m, _dos.swaps(v))
    m.metrics["windows_files"] = files
    _dos.run(m, "CLS")
    _dos.write_file(m, _win3.SETTINGS, _win3.settings(v["WINDOWS"]))
    m.vga_snap("the batch setup's settings file")
    _dos.run(m, "CLS")
    _dos.run(m, f"CD {_win3.SOURCE}")
    command = f"SETUP /H:{_win3.SETTINGS}"
    _dos.type_text(m, command)
    _dos.type_text(m, "\n")
    m.log(f"typed {command}")
    ran = _win3.wait_back_at_prompt(m, int(v["SETUP_TIMEOUT"]), what="SETUP")
    m.metrics["setup_graphical_s"] = round(ran)
    m.vga_snap("SETUP done: back at the prompt")
    _dos.run(m, "CD \\")
    for name in ("CONFIG.WIN", "AUTOEXEC.WIN"):
        _dos.run(m, "CLS")
        out = _dos.run(m, f"TYPE {_win3.WINDIR}\\{name}")
        m.metrics[name.lower()] = out
        m.vga_snap(f"Setup's proposal: {name}")
    _dos.run(m, "CLS")
    listing = _dos.run(m, f"DIR /W {_win3.WINDIR}\\WIN.COM")
    if "WIN.COM" not in listing.upper():
        raise AssertionError(f"no {_win3.WINDIR}\\WIN.COM after SETUP:\n{listing}")
    _dos.write_file(m, "C:\\CONFIG.SYS", _win3.config_sys(dos_firstboot.config(v), v["WINDOWS"] == "wfw311"))
    _dos.run(m, "CLS")
    _dos.write_file(m, "C:\\AUTOEXEC.BAT", _win3.autoexec_bat(dos_firstboot.autoexec(v)))
    _dos.run(m, "CLS")
    _dos.debug_write(m, _win3.PROBE, _win3.probe_bat())
    _dos.run(m, "CLS")
    m.vga_snap("Windows installed; CONFIG.SYS and AUTOEXEC.BAT for it")
