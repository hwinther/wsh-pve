"""MS-DOS 3.31 by hand from its one bootable 1.44 MB disk, as its manual describes it (no SETUP).

The disk boots to the date and time questions (no AUTOEXEC.BAT) and the bare `A>` prompt. FDISK
creates the primary DOS partition at its maximum size and makes it active (on a disk larger than
32 MB it warns that "This partition may not be accessible by other DOS versions": MS-DOS 3.31's large
FAT16 partitions, up to 512 MB), then restarts the machine with the disk still in A:. `FORMAT C: /S`
formats the partition and transfers the system, `MD C:\\DOS` and `COPY A:*.* C:\\DOS` copy every file of
the disk, the floppy is removed and Ctrl-Alt-Del starts the installed system: the date and time
again, then `C>`. The screen is read from the VGA text buffer, keys go through send-key.

Variables: DRIVE (floppy0), TIMEOUT (per step, seconds; 300).
Own QEMU: FLOPPY=Disk1.img DISK=/work/dos331.raw DISK_MB=512.
"""
import re

import _dos

DEFAULTS = {"DRIVE": "floppy0", "TIMEOUT": "300", "DISK_MB": "512"}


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
    if not re.search(r"Version 3\.31", ver):
        raise AssertionError(f"VER printed {ver!r}, expected MS-DOS 3.31")
    # FDISK: 1 (create), 1 (primary), Y (maximum size, active), Y to the large partition's warning
    _dos.type_text(m, "FDISK\n")
    answer(m, r"Enter choice: \[1\]", "\n", t)
    m.vga_expect(r"Create Primary DOS partition", timeout=t)
    answer(m, r"Enter choice: \[1\]", "\n", t)
    m.vga_expect(r"Do you wish to use the maximum size", timeout=t)
    m.vga_snap("FDISK: the maximum size, active")
    _dos.type_text(m, "\n")
    i, s = m.vga_expect_any([r"may not be accessible\s+by other DOS versions", r"System will now restart"],
                            timeout=t)
    if i == 0:
        m.vga_snap("FDISK: a partition larger than 32 MB")
        answer(m, r"Continue \(Y/N\)\s+\[N\]", "Y\n", t)
    m.vga_expect(r"Press any key when ready", timeout=t)
    m.vga_snap("FDISK: restart")
    _dos.key(m, "spc")
    m.vga_expect(r"Booting from Floppy", timeout=t)
    _dos.boot_to_prompt(m, t)
    _dos.type_text(m, "FORMAT C: /S\n")
    answer(m, r"continue the format \(Y/N\)\? ?\[N\]", "Y\n", t)
    i, s = m.vga_expect_any([r"Press ENTER to begin formatting", r"Format complete"], timeout=t)
    if i == 0:
        _dos.key(m, "ret")
    m.vga_expect(r"System transferred", timeout=t * 2)
    _dos.at_prompt(m, t)
    m.vga_snap("FORMAT C: /S")
    _dos.run(m, "MD C:\\DOS")
    out = _dos.run(m, "COPY A:*.* C:\\DOS", timeout=t)
    copied = re.search(r"(\d+) File\(s\) copied", out)
    if not copied or int(copied.group(1)) < 50:
        raise AssertionError(f"COPY A:*.* C:\\DOS printed {out!r}")
    m.log(f"{copied.group(1)} files copied to C:\\DOS")
    m.vga_snap("the disk copied to C:\\DOS")
    m.change_medium(drive, "none")
    m.fb_key("ctrl", "alt", "delete")
    m.vga_expect(r"Booting from Hard Disk", timeout=t)
    _dos.boot_to_prompt(m, t)
    s = m.vga_screen()
    if not re.search(r"^C>$", s.cursor_line(), re.M):
        raise AssertionError(f"the first boot from the hard disk ends at {s.cursor_line()!r}, expected C>")
    m.vga_snap("first boot from the hard disk: C>")
