"""MS-DOS 4.00 by hand from the install floppy built from Microsoft's source (msdos4.py), as
msdos331 is installed (dos331-install.py): no SELECT.

The floppy boots to the date and time questions (no AUTOEXEC.BAT) and `A>`. FDISK (menu-driven since
DOS 4.0) creates the primary DOS partition at the maximum size and makes it active (DOS 4.0 has large
FAT16 partitions, up to 2 GB: the whole 1 GiB disk), then restarts the machine with the floppy still in
A:. `FORMAT C: /S` formats it, transfers the system and asks for a volume label (none), `MD C:\\DOS`
and `COPY A:*.* C:\\DOS` copy every file of the floppy, the floppy is removed and Ctrl-Alt-Del starts
the installed system: the date and time again, then `C>`.

Variables: DRIVE (floppy0), TIMEOUT (per step, seconds; 300), FILES (at least this many files copied; 50).
Own QEMU: FLOPPY=msdos400-disk1.img DISK=/work/dos4.raw DISK_MB=1024.
"""
import re

import _dos

DEFAULTS = {"DRIVE": "floppy0", "TIMEOUT": "300", "DISK_MB": "1024", "FILES": "50"}


def qemu_args(v, out):
    return _dos.qemu_args(v, out)


def answer(m, pattern, keys, t):
    """Wait for a question on the cursor's line, then type `keys` ("\\n" is Enter)."""
    s = m.vga_expect(pattern, timeout=t, tail=1)
    _dos.type_text(m, keys)
    _dos.wait_changed(m, s, timeout=t)
    return s


def run(m, v):
    t = int(v["TIMEOUT"])
    drive = v["DRIVE"]
    _dos.boot_to_prompt(m, t)
    m.vga_snap("the floppy's prompt")
    ver = _dos.run(m, "VER")
    if not re.search(r"Version 4\.0", ver):
        raise AssertionError(f"VER printed {ver!r}, expected MS-DOS 4.00")
    # FDISK: 1 (create), 1 (primary), Y (maximum size, active)
    _dos.type_text(m, "FDISK\n")
    m.vga_expect(r"FDISK Options", timeout=t)
    answer(m, r"Enter choice: \[1\]", "\n", t)
    m.vga_expect(r"Create Primary DOS Partition", timeout=t)
    answer(m, r"Enter choice: \[1\]", "\n", t)
    m.vga_expect(r"Do you wish to use the maximum available size", timeout=t)
    m.vga_snap("FDISK: the maximum size, active")
    _dos.type_text(m, "\n")
    m.vga_expect(r"Press any key when ready", timeout=t)
    m.vga_snap("FDISK: restart")
    _dos.key(m, "spc")
    m.vga_expect(r"Booting from Floppy", timeout=t)
    _dos.boot_to_prompt(m, t)
    _dos.type_text(m, "FORMAT C: /S\n")
    answer(m, r"Proceed with Format \(Y/N\)\?", "Y\n", t)
    m.vga_expect(r"System transferred", timeout=t * 2)
    answer(m, r"Volume label \(11 characters, ENTER for none\)\?", "\n", t)
    _dos.at_prompt(m, t)
    m.vga_snap("FORMAT C: /S")
    _dos.run(m, "MD C:\\DOS")
    out = _dos.run(m, "COPY A:*.* C:\\DOS", timeout=t)
    copied = re.search(r"(\d+) File\(s\) copied", out)
    if not copied or int(copied.group(1)) < int(v["FILES"]):
        raise AssertionError(f"COPY A:*.* C:\\DOS printed {out!r}")
    m.log(f"{copied.group(1)} files copied to C:\\DOS")
    m.vga_snap("the floppy copied to C:\\DOS")
    m.change_medium(drive, "none")
    m.fb_key("ctrl", "alt", "delete")
    m.vga_expect(r"Booting from Hard Disk", timeout=t)
    _dos.boot_to_prompt(m, t)
    s = m.vga_screen()
    if not re.search(r"^C>$", s.cursor_line(), re.M):
        raise AssertionError(f"the first boot from the hard disk ends at {s.cursor_line()!r}, expected C>")
    m.vga_snap("first boot from the hard disk: C>")
