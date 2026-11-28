"""MS-DOS 7.1 from its bootable CD (dos71cd.iso: the DOS of Windows 98 SE, version 7.10.1999, packaged
with its own GPL setup batch files), answered on the VGA text screen.

The CD boots into a menu (EasyBoot) whose first entry, also the default after 10 seconds, starts the
setup floppy image DOS71INS.IMG (floppy emulation: A:, with an IDE CD-ROM driver and MSCDEX for the
CD). SETUP.BAT shows its dialogues as text-mode boxes (WBAT): this scenario recognises each by its
text and answers it with the button's hotkey (Alt and the red letter) or Enter on the focused one.
On an empty disk the partition check offers to create a primary partition (GDISK: the whole disk,
FAT32 when it is larger than 2 GB, formatted) and restarts; the CD menu starts the setup again. Then:
rewrite the MBR (yes), C:\\DOS71 (created), a full installation (both packages from the CD),
AccessDOS no, the Add-On Setup cancelled, no startup logo, no BOOTLOG.TXT, no drive locking, no
EMM386, the IDE CD driver and MSCDEX loaded, the default programs (SHARE, DOSLFN, CTMOUSE; no
SMARTDRV), code page 437. At "reboot now?" the CD is taken out of its drive and the machine restarts
into the installed system. Ends at its C:\\> prompt.

Variables: DRIVE (the CD drive: ide2 on PVE, ide1-cd0 for a QEMU of the lab's own), TIMEOUT (per
dialogue, seconds; 600).
Own QEMU: CDROM=dos71cd.iso DISK=/work/dos71.raw DISK_MB=4096 BOOT=dc DRIVE=ide1-cd0.
"""
import re
import time

import lab
import _dos

DEFAULTS = {"DRIVE": "ide2", "TIMEOUT": "600", "DISK_MB": "4096", "BOOT": "dc"}

# (name, regex on the screen, keys). Keys: a list of key names for _dos.key ("alt-n": Alt+N, the
# button whose letter is red), "eject" to empty the CD drive first. The first match in this order
# wins, so a dialogue's text must not appear in an earlier one.
DIALOGUES = [
    ("menu", r"Hit the key of choice", ["1"]),
    ("welcome", r"Welcome to MS-DOS 7\.10 Setup\.", ["alt-n"]),
    ("intro", r"MS-DOS is the most widely-used", ["alt-n"]),
    ("licence", r"you must obey the following licence", ["alt-n"]),
    # the dialogue, not the "Setup will now check ..." line that the batch file prints behind later ones
    ("check partitions", r"MS-DOS 7\.10 will now check the partitions", ["ret"]),
    ("no partition", r"There is no partition found on your hard drives", ["ret"]),
    ("restart", r"It must reboot in order to continue", ["ret"]),
    ("mbr", r"Do you want to rewrite the MBR code\?", ["alt-y"]),
    ("path", r"Destination \(full path\)", ["alt-n"]),
    ("create path", r"doesn't exist,\s+Do you want to create it\?", ["alt-y"]),
    ("overwrite path", r"already exists,\s+Do you want to overwrite it\?", ["alt-y"]),
    ("type", r"There are three installation types", ["alt-n"]),
    ("accessdos", r"Would you like to install AccessDOS\?", ["alt-n"]),
    ("ready", r"to start the installation\.", ["ret"]),
    # the Add-On Setup: Continue and Cancel share their letter, so Tab to Cancel
    ("add-ons", r"Welcome to MS-DOS 7\.10 Add-On Setup", ["tab", "ret"]),
    ("add-on", r"Do you want to install this Add-On now\?", ["alt-n"]),
    ("add-on disk", r"Please insert the MS-DOS 7\.10 Add-On Disk", ["tab", "tab", "ret"]),
    ("quit add-ons", r"Do you really want to quit from MS-DOS 7\.10\s+Add-On Setup", ["alt-y"]),
    ("logo", r"Would you like the DOS Startup Logo to be shown\?", ["alt-n"]),
    ("bootlog", r"DOS startup log file BOOTLOG\.TXT", ["alt-n"]),
    ("lock", r"enable direct disk write", ["alt-n"]),
    ("emm386", r"by loading EMM386\?", ["alt-d"]),
    ("cd driver", r"Load \.SYS driver only", ["ret"]),  # "Load both" has the focus
    ("programs", r"Please check the programs you want to load", ["alt-u"]),
    ("code page", r"what code page you are using", ["alt-u"]),
    ("keyboard", r"please select the keyboard layout", ["alt-u"]),
    ("done", r"You have completed MS-DOS 7\.10 installation", ["ret"]),
    ("reboot", r"Would you like to reboot now\?", ["eject", "alt-y"]),
]
FAIL = r"(Fatal Error|Are you sure you want to quit Setup\?|Error: Unable to start MS-DOS 7\.10 Setup)"


def qemu_args(v, out):
    return _dos.qemu_args(v, out)


def run(m, v):
    t = int(v["TIMEOUT"])
    drive = v["DRIVE"]
    rxs = [(name, re.compile(rx), keys) for name, rx, keys in DIALOGUES]
    seen = []
    # last: the dialogue answered last while it is still on the screen (never answered twice in a
    # row: the CD menu stays on the screen while DOS boots, a second "1" would go to the setup)
    last, since = None, time.time()
    while True:
        s = m.vga_screen()
        text = s.text if s.text_mode else ""
        if re.search(FAIL, text):
            m.vga_snap("setup failed")
            raise AssertionError(f"MS-DOS 7.1 setup stopped:\n{text}")
        hit = next(((name, keys) for name, rx, keys in rxs if rx.search(text)), None)
        if hit is None:
            last = None
        elif hit[0] != last:
            time.sleep(1)  # the box is drawn line by line: let it finish
            name, keys = hit
            m.vga_snap(f"setup: {name}")
            before = m.vga_screen()
            for k in keys:
                if k == "eject":
                    m.change_medium(drive, "none")
                else:
                    _dos.key(m, k)
            seen.append(name)
            m.log(f"answered {name}: {' '.join(keys)}")
            if name == "reboot":
                break
            last, since = name, time.time()
            _dos.wait_changed(m, before, timeout=t)
            continue
        if time.time() - since > t:
            raise lab.Timeout(f"no known setup dialogue within {t}s after {last!r}; screen:\n{text}")
        m._check_alive()
        time.sleep(0.5)
    for must in ("licence", "path", "type", "cd driver", "done"):
        if must not in seen:
            raise AssertionError(f"setup ended without the {must!r} dialogue (answered: {seen})")
    m.vga_expect(r"Booting from Hard Disk", timeout=t)
    _dos.boot_to_prompt(m, t)
    m.vga_snap("first boot from the hard disk: C:\\>")
