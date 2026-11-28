"""MS-DOS 5.00a SETUP from its three 720 KB floppies, answered on the VGA text screen.

Disk 1 boots into SETUP (its AUTOEXEC.BAT runs NLSFUNC, KEYB US and SETUP). SETUP shows its welcome
screen, the system settings (date/time, country, keyboard, install to hard disk), the options
(C:\\DOS, "Run Shell on startup", which this scenario turns off so the first boot ends at the prompt),
offers to allocate all free hard disk space (FDISK and FORMAT without a restart on an empty disk),
copies, asks for "MS-DOS 5.0  Disk 2" and "Disk 3", then for the floppies to be removed, and starts
the installed system. Menus are answered by their highlighted line (_dos.select). The disk swaps are
done by install.MediaSwapper, or by the scenario itself when SWAPS lists the disks (a QEMU of the
lab's own). Ends at the C:\\> prompt of the first boot from the hard disk.

Variables: SWAPS (see _dos.swaps), DRIVE (floppy0), TIMEOUT (per screen, seconds; 300).
Own QEMU: FLOPPY=DISK01.IMG DISK=/work/dos5.raw SWAPS="floppy0=DISK02.IMG floppy0=DISK03.IMG".
"""
import _dos

DEFAULTS = {"DRIVE": "floppy0", "TIMEOUT": "300", "DISK_MB": "1024"}


def qemu_args(v, out):
    return _dos.qemu_args(v, out)


def run(m, v):
    t = int(v["TIMEOUT"])
    drive = v["DRIVE"]
    own = _dos.swaps(v)
    m.vga_expect(r"Welcome to Setup", timeout=t)
    m.vga_snap("SETUP: welcome")
    _dos.key(m, "ret")
    m.vga_expect(r"Setup has determined the following default settings", timeout=t)
    m.vga_snap("SETUP: system settings")
    _dos.select(m, r"The settings are correct\.")
    m.vga_expect(r"Setup has chosen the following options", timeout=t)
    # MS-DOS Shell on startup: no (the first boot types at the prompt)
    _dos.select(m, r"Run Shell on startup")
    m.vga_expect(r"Do not run MS-DOS Shell on startup", timeout=t)
    _dos.select(m, r"Do not run MS-DOS Shell on startup")
    m.vga_expect(r"Run Shell on startup\s+: NO", timeout=t)
    m.vga_snap("SETUP: C:\\DOS, no Shell")
    _dos.select(m, r"The listed options are correct\.")
    i, s = m.vga_expect_any([r"Allocate all free hard disk space", r"MS-DOS version 5\.0 is now being set up"],
                            timeout=t)
    if i == 0:
        m.vga_snap("SETUP: allocate all free hard disk space (FDISK)")
        _dos.select(m, r"Allocate all free hard disk space for MS-DOS\.")
    medium = m.medium(drive)
    n = 0
    while True:
        i, s = m.vga_expect_any([r"MS-DOS 5\.0\s+Disk (\d)", r"Setup is now complete\. Please remove any floppy"],
                                timeout=t * 2)
        if i == 0:
            n += 1
            m.vga_snap(f"SETUP: asks for disk {n + 1}")
            if own:
                m.change_medium(*own[n - 1])
            medium = _dos.wait_medium_change(m, drive, medium)
            m.log(f"{drive} now holds {medium}")
            _dos.key(m, "ret")
            # don't see the same prompt again before SETUP has read the disk
            _dos.wait_gone(m, r"MS-DOS 5\.0\s+Disk %d" % (n + 1), timeout=t)
        else:
            m.vga_snap("SETUP: complete, remove the floppy")
            m.change_medium(drive, "none")
            _dos.key(m, "ret")
            break
    if n != 2:
        raise AssertionError(f"SETUP asked for {n} more disks, expected 2")
    _dos.boot_to_prompt(m, t)
    m.vga_snap("first boot from the hard disk: C:\\>")
