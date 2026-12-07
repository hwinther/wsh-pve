"""The first boot of the MS-DOS 6.22 install, then Windows 3.x on top of it (the `wfw311` and `win31`
targets): everything dos-firstboot.py does (WSHIDLE.COM, CONFIG.SYS, AUTOEXEC.BAT, the marker), then
the Windows floppies (SWAPS, inserted by this scenario: install.py hands it the target's media with
`at: "firstboot"`) copied into C:\\WININST, Windows' batch setup (`SETUP /H:` with the lab's settings
file, _win3.settings()) run from there and followed through its graphical part until it exits to DOS,
and CONFIG.SYS / AUTOEXEC.BAT extended with what Windows needs (IFSHLP.SYS, C:\\WINDOWS on the PATH).
Setup's own proposals (C:\\WINDOWS\\CONFIG.WIN, AUTOEXEC.WIN) go into the evidence. Ends at the prompt.

With DRIVERS (the `-modern` targets: the file names of the retro driver pack's floppies, which come in
SWAPS after the Windows disks), the drivers are installed last from those floppies
(_win3.install_drivers(): WINVBE's INSTALL at MODE, WINUSB's INSTUSB), the guest is restarted
(Ctrl-Alt-Del) so that WINUSB.SYS loads, and Windows is started once (`WIN`): it must come up in MODE
(the screenshot and the display's DISPI registers), and this first start makes the WINVBE and WINUSB
groups in Program Manager (their installers put that into WIN.INI), so the check finds a settled
desktop. Then Windows is ended. With WINAUDIO among the floppies (the `-audio` targets) its installer
runs as well (INSTAUD); the restart loads WINAUDIO.SYS too.

Variables: those of dos-firstboot.py, WINDOWS (wfw311 | win31), SWAPS, SETUP_TIMEOUT (seconds for
SETUP; 3600), DRIVERS (empty: none), MODE (WIDTHxHEIGHTxBPP; 1024x768x16), WIN_TIMEOUT (600), SETUP
(no: Windows is on the disk already, only the drivers are installed; with DOS=no, for the disk of an
earlier first boot). Own QEMU: DISK=<a copy of an installed msdos622 disk> SWAPS="floppy0=Disk01.img
..."; the drivers on a copy of a stored wfw311/win31 disk: DISK=<copy> DOS=no SETUP=no TABLET=1
DRIVERS="winvbe-<c>.img winusb-<c>.img" SWAPS="floppy0=<dir>/winvbe-<c>.img floppy0=<dir>/winusb-<c>.img".
"""
import os

import _dos
import _win3
import lab

dos_firstboot = lab.load_scenario(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dos-firstboot.py"))

DEFAULTS = {**dos_firstboot.DEFAULTS, "WINDOWS": "wfw311", "SWAPS": "", "SETUP_TIMEOUT": "3600", "DOS": "yes",
            "DRIVERS": "", "MODE": "1024x768x16", "WIN_TIMEOUT": "600", "SETUP": "yes"}


def qemu_args(v, out):
    return dos_firstboot.qemu_args(v, out)


def run(m, v):
    if v["FLAVOUR"] != "msdos":
        raise ValueError("Windows 3.x goes on top of MS-DOS (FLAVOUR=msdos)")
    if v["DOS"] == "yes":  # "no": the DOS part is done already (a disk from an earlier first boot)
        dos_firstboot.run(m, v)
    else:
        _dos.boot_to_prompt(m, int(v["TIMEOUT"]))
    windows, drivers = _win3.split_swaps(_dos.swaps(v), v["DRIVERS"])
    if v["SETUP"] == "yes":
        setup(m, v, windows)
    if drivers:
        modern(m, v, drivers)


def setup(m, v, windows):
    """The Windows disks copied, SETUP /H, CONFIG.SYS and AUTOEXEC.BAT for Windows, the probe."""
    _dos.run(m, "CLS")
    files = _win3.copy_disks(m, windows)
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


def modern(m, v, drivers):
    """The retro driver pack: install WINVBE and WINUSB (and WINAUDIO), restart (WINUSB.SYS and
    WINAUDIO.SYS load from CONFIG.SYS), and start Windows once in the new mode."""
    _win3.install_drivers(m, drivers, v["MODE"])
    names = [_win3.driver_key(vol).upper() for _, vol in drivers]
    _dos.run(m, "CLS")
    m.vga_snap(f"{', '.join(names)} installed")
    m.fb_key("ctrl", "alt", "delete")
    m.log("Ctrl-Alt-Del: the restart loads the DOS drivers")
    # WINUSB.SYS's banner and its "USB active": the restart happened and the driver loaded (the prompt
    # of the screen before the restart is never taken for the new one)
    m.vga_expect(r"WINUSB: USB active", timeout=int(v["TIMEOUT"]))
    _dos.boot_to_prompt(m, int(v["TIMEOUT"]))
    m.vga_snap("restarted with the DOS drivers")
    _dos.run(m, "CLS")
    _dos.type_text(m, "WIN\n")
    m.log("typed WIN")
    _win3.wait_graphics(m, int(v["WIN_TIMEOUT"]))
    m.fb_stable(seconds=15, timeout=int(v["WIN_TIMEOUT"]))
    w, h, bpp = _win3.parse_mode(v["MODE"])
    step = m.snap("Windows' first start with WINVBE (it makes the WINVBE and WINUSB groups)", fb=True, term=False)
    _win3.check_display(m, step.get("fb_png") or m.screendump("first-start"), (w, h), bpp)
    _win3.exit_windows(m)
    m.vga_snap("Windows ended: back at the prompt")
