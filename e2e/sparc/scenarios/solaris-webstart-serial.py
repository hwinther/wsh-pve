"""Solaris 8 (1/01, 2/02) and 9 (the original DVD, 9/05) initial install with Web Start on the serial
console, to an installed disk that is powered off. Solaris 8: the Installation CD, then Software 1 of
2 and 2 of 2 swapped in when the installer asks; Solaris 9: the DVD. Written for `lab.py install`
of sol8-ss20, sol9-ss20, sol8-ss5 and sol9-ss5 (attach mode, a PVE VM); the VM needs
`auto-boot?=false` in OpenBIOS (install.py sets `-prom-env` for the install phase only, targets.py "prom_env"):

  1. Solaris 8: the Installation CD's mini-root asks to format the boot disk and put a swap slice at
     its start, copies a mini-root there and reboots with `reboot -- <that slice>`. OpenBIOS drops
     the boot string, so with auto-boot? true it boots slice a, finds nothing (`ufsboot: cannot
     determine filesystem type of root device`) and powers off; with false it stops at `0 >` and
     this scenario boots slice b by path. Solaris 9: the DVD asks for the language, the locale and
     the terminal type, and runs Web Start from the DVD.
  2. Web Start runs in command line mode (no framebuffer): the system identification questions
     (host name, address, netmask, IPv6, 9: default route and Kerberos, name service, time zone,
     root password), then the installer's: 9: no automatic reboot or eject; media (CD), 8: "Please
     insert the Solaris 8 Software 1 of 2 CD"; Custom Install (8's Default Install also wants the
     Documentation and Computer Systems Supplement CDs), the C locale, no extra CDs or products,
     32-bit, the software group (SOFTWARE), its default packages, auto-layout on c0t3d0. Solaris 8
     asks for Software 2 of 2 after the first CD's packages.
  3. At the end it asks for Return to reboot; the reboot stops at `0 >` and this scenario powers the
     VM off there (`power-off`; on sun4u it stops the VM at the firmware's banner). The first boot is
     solaris-firstboot.py's.

Under the Sun PROM (sol8-ss5-prom: BIOS ss5.bin, no auto-boot? change) the PROM honours the reboot's
boot string and boots the mini-root's slice by itself (mini_root() only waits for it), and the reboot
at the end tries the network and stops at `ok`, where the VM is stopped (the SS-5 PROM has no
power-off).

On sun4u (sol8-sun4u, sol9-sun4u: ARCH sparc64 from the VM's config, the IDE disk c0t0d0 in DISK, the
CD on the IDE) the same answers, with three differences:

  - the 64-bit question defaults to "64-bit and 32-bit support"; that default is kept;
  - a reboot resets the machine (openbios-sparc64 with patch 0030: the firmware's banner comes back).
    With 0041 the firmware keeps the reboot's boot string and, with auto-boot? true (sol8-sun4u has
    no prom_env), boots the mini-root's slice by itself after the mini-root copy (Solaris 8),
    `Rebooting with command: boot <the slice>`, as the Sun PROM does; with auto-boot? false it
    stops at `0 >` and the mini-root is booted there (`disk:b`). At the end the VM
    is stopped as soon as the banner shows (Solaris has synced by then; 9 has auto-boot? true and
    would boot the DVD again). With firmware before 0030 the reboot doesn't come back: the
    client-interface `boot` returns, Solaris panics on it (`prom_reboot: reboot call returned!`) and
    exits to `0 >`. The VM is then power-cycled through PVE for the mini-root
    (lab.PveMachine.power_cycle(): `qm stop`, `qm start`; `reset-all` wasn't enough, the boot
    program's bss kept the old RAM contents and the mini-root's kernel panicked in `page_free`) and
    stopped at `0 >` at the end, as solaris10-install-sparc64.py does;
  - on the Ultra 2 (sol9-ultra2) the disk is SCSI, at the same c0t0d0, and a reboot ends at OpenBoot's
    banner, where the VM is stopped as well;
  - with auto-boot? false the CD is booted at `0 >` (`cdrom:f`, _sparc32.prom_boot); without it the
    VM's boot order boots it.

Variables:
  HOSTNAME, IP, NETMASK   the system identification answers        (solaris, 10.0.2.15, 255.255.255.0)
  TIMEZONE                a file under /usr/share/lib/zoneinfo     (MET)
  ROOT_PASSWORD           set by the installer (doesn't echo)       (none)
  SOFTWARE                the software group: 1 Entire Plus OEM, 2 Entire, 3 Developer, 4 End User,
                          5 Core                                   (2)
  SWAPS                   "scsi6=local:iso/<Software 1 of 2> scsi6=local:iso/<Software 2 of 2>": the
                          CDs, in order, for the "Please insert" prompts (install.py passes them)
  DISK                    the boot disk as Solaris names it         (c0t3d0; sun4u's IDE disk: c0t0d0)
  LAYOUT                  the slices instead of the automatic layout, as disk_layout.dumps() writes them:
                          "swap=512 /=4096 /export/home=rest" (MB)  (none)
  PROMPT_TIMEOUT          seconds to wait for the next prompt      (3600: package installation)
  DISK_TIME               seconds more than that, for the newfs of a large disk  (0)

LAYOUT goes into the installer's own menu, "Modify a disk's partition table" (set_layout): by cylinders,
because there the start of a slice is asked for too; by MB the installer places a changed slice where it
finds room, / behind /export/home in one try. The slices go on the disk in LAYOUT's order. Solaris 8's swap
slice is made before the mini-root is copied to it, and can't be changed afterwards: its size is the answer to
that question. The installer checks a layout only at Done, and Solaris 9's summary before the installation is
compared with LAYOUT. Even then the installation can refuse it (on sun4m a / that ends beyond 4 GB) and leave a
root shell without a word: gave_up().

Prompts are matched on the last lines of the screen, in the order of prompts(); an unknown prompt
fails the run with the screen in the evidence rather than guessing.
"""
import re
import time

import disk_layout
from _sparc32 import DEFAULTS as BASE, ESP, prom_boot, qemu_args as sparc32_args
from _sparc64 import FIRMWARE_BANNER

DEFAULTS = {**BASE, "VGA": "none", "HOSTNAME": "solaris", "IP": "10.0.2.15", "NETMASK": "255.255.255.0",
            "TIMEZONE": "MET", "ROOT_PASSWORD": "", "SOFTWARE": "2", "SWAPS": "", "DISK": "c0t3d0",
            "LAYOUT": "", "PROMPT_TIMEOUT": "3600", "DISK_TIME": "0"}
# Solaris's reboot on sun4u with openbios-sparc64 before patch 0030: the firmware's `boot` service
# returns, the kernel panics and exits to `0 >`
REBOOT_RETURNED = r"reboot call returned"
# ... and with 0030 the machine resets: the firmware's banner (the Ultra 2's is OpenBoot's)
SUN4U_BANNER = FIRMWARE_BANNER
# ... and with 0041 and auto-boot? true it boots the reboot's boot string: "Rebooting with command:
# boot /pci@1f,0/.../disk@0,0:b"
REBOOT_BOOTSPEC = r"Rebooting with command: boot \S+"
# A Sun PROM (ss5.bin) after a reboot with a boot string: it boots that device ("Boot device:
# /iommu/.../sd@3,0:b  File and args:") instead of stopping at a prompt
SUN_PROM_BOOT = r"Boot device: \S+"
# The end of a line that waits for input: "... [y,n,?,q]", "[n]:", "(y/n):", "(y/n)", "[]", "-->",
# "[?]", and on Solaris 9 the same followed by a key hint: "<Press ENTER to continue> {"!" exits}".
# A closing parenthesis counts only after a choice like "(y/n)": the line the installer prints when
# it starts a CD's packages, "Installing Solaris 8 packages (part 2)", stays on the screen for a while
# before the progress bar and is no prompt.
HINT = r'\s*\{"[^{}]*\}'
PROMPT_END = r"(?:[:?\]>]|\[[^\]]*\]|\([a-z]+(?:/[a-z]+)+\))(?:" + HINT + r")?\s*$"
# Prompts without such an ending: Solaris 9 9/05's license question ("Enter 'y' to accept the license
# agreement. Enter 'n' to decline the license agreement and exit the install.")
# and the root shell an installation that failed leaves
PROMPT_END_BARE = r"exit the install\.\s*$|^#\s*$"
# "Please insert the Solaris 8 Software 1 of 2 CD." (before the install), "Please insert the CD for
# Solaris 8 Software 2 of 2 (SPARC Platform Edition)." (after the first CD's packages); 8 2/02 asks
# for the first one as "Please insert the first Solaris Software disc from which you will install ...",
# the second as "Please insert the CD/DVD for Solaris 8 Software 2 of 2 (2/02 SPARC Platform Edition)."
INSERT = (r"Please insert the (?:CD for |CD/DVD for )?Solaris \d+ (?P<what>Software \d of 2)"
          r"|Please insert the (?P<which>\w+) Solaris Software disc")
CD_ROW = r"^\s*\[([X\- ])\]\s+(\d+)\s+(\S.*?)\s{2,}"


def qemu_args(v, out):
    return sparc32_args(v, out)


def tail(screen, n=6):
    """The last n non-empty lines of the screen, joined, whitespace collapsed (prompts wrap), without
    Solaris 9's key hint after a prompt (`{"<" goes back, "!" exits}`)."""
    lines = [x for x in screen.splitlines() if x.strip()][-n:]
    return re.sub(r"\s+", " ", re.sub(HINT, "", " ".join(lines))).strip()


def waits_for_input(screen):
    """Whether the screen's last non-empty line ends like a prompt."""
    last = next((x for x in reversed(screen.splitlines()) if x.strip()), "")
    return bool(re.search(PROMPT_END, last) or re.search(PROMPT_END_BARE, last))


def wait_prompt(m, since, timeout, expect="", settle=3):
    """Wait until output came after serial cursor `since` and the console settled on a prompt (the one
    `expect` matches, if given)."""
    end = time.time() + timeout
    while True:
        m.quiet(settle, timeout)
        screen = m.screen_text()
        if m.serial_cursor() > since and waits_for_input(screen) and re.search(expect, tail(screen)):
            return screen
        if time.time() > end:
            raise RuntimeError(f"no prompt {expect!r} within {timeout}s; the screen:\n{screen}" if expect else
                               f"no prompt within {timeout}s; the screen:\n{screen}")
        time.sleep(min(settle, 2))


def answer(m, text, title=None):
    """Type the answer; returns the serial cursor that output must pass before the next prompt
    counts (the echo of the answer and its line end don't)."""
    if title:
        m.snap(title)
    cursor = m.serial_cursor()
    m.send(text + "\r")
    return cursor + len(text) + 6


# The partition menu ("Modify a disk's partition table")
MENU = r"'Done' to proceed with the install \[\d\]:$"
PICK_DISK = r"Select a disk to modify, .* \[\d\]:$"
PICK_UNIT = r"Configure using Megabytes or Cylinders \[\d\]:$"
PICK_SLICE = r"Select a slice to modify, .* \[8\]:$"
# " 0.  /             1136 MB  1136 MB", " 3.  Unused"; by cylinders " 0.  /  1092 Cyl  8738 Cyls  2346 Cyls"
SLICE_ROW = r"^ *([0-7])\.  (\S+)(?: +(\d+) (?:MB|Cyls?))?(?: +(\d+) (?:MB|Cyls?))?(?: +(\d+) Cyls?)? *$"
# the summary before the installation: "c0t3d0s0 / 4096 MB"; its sizes may be off by the rounding to cylinders
SUMMARY_SLACK = 2  # MB, and more where a cylinder is larger than 1 MB (set_layout)
SUMMARY_ROW = r"^\W*{disk}s(\d) +(\S+) +(\d+) MB *$"


def slice_table(screen):
    """(the disk's size, {slice: (name, [numbers])}) of the last slice table on the screen, in the
    table's unit (MB or cylinders)."""
    table = screen[screen.rfind("Disk Name"):]
    total = re.search(r"TotalSpace(?:Cyl)? +(\d+)", table)
    if not total:
        raise RuntimeError(f"no slice table on the screen:\n{screen}")
    rows = {int(row[0]): (row[1], [int(x) for x in row[2:] if x]) for row in re.findall(SLICE_ROW, table, re.M)}
    return int(total[1]), rows


class Installer:
    def __init__(self, m, v):
        self.m, self.v = m, v
        self.layout = disk_layout.loads(v.get("LAYOUT", ""))
        self.laid_out = False
        self.slack = SUMMARY_SLACK
        self.mini_root = False  # the installer runs from the swap slice mini_root() made
        self.swaps = [tuple(x.split("=", 1)) for x in v["SWAPS"].split()]
        self.cd, self.mark = None, None  # the CD whose products are on screen, and its [X]/[-]/[ ]

    def insert(self, screen):
        found = list(re.finditer(INSERT, tail(screen, 8)))[-1]
        what = found["what"] or f"the {found['which']} Software disc"
        if not self.swaps:
            raise RuntimeError(f"the installer asks for {what}; SWAPS has no more CDs")
        drive, volume = self.swaps.pop(0)
        self.m.change_medium(drive, volume)
        time.sleep(5)  # the target notices the new medium (unit attention) before it is read
        return ""

    def finished(self, screen):
        """"Enter n when finished [n]": the CD list or one CD's product list, whichever header came
        last on the screen (a long product list scrolls its header off)."""
        # Solaris 8: "Select the CDs and products you would like to install."; 9: "Select the
        # products you would like to install." (and the same per-product "Products marked ...")
        cds = max(screen.rfind("Select the CDs and products"), screen.rfind("Select the products you would like"))
        if cds > screen.rfind("Products marked with an [X]"):
            return self.cd_list(screen[cds:])
        return self.products(screen)

    def cd_list(self, screen):
        """The CDs (Documentation, Software 2 of 2, Supplement): open each selected one to deselect
        it. Software 2 of 2 follows the software group, whatever its row says."""
        for mark, num, name in re.findall(CD_ROW, screen, re.M):
            if mark != " " and not re.search(r"Software \d of \d", name):
                self.cd, self.mark = num, mark
                return num
        return "n"

    def products(self, screen):
        """One CD's products: toggle the CD until its own row is [ ] (a partly selected one, [-],
        becomes [X] first), then back to the CD list."""
        if self.cd is None:
            raise RuntimeError(f"a product list without a CD chosen:\n{screen}")
        return self.cd if self.mark != " " else "n"

    def track(self, screen):
        """Note the current CD's mark whenever its row is on the screen (it scrolls off on long lists)."""
        if self.cd is not None:
            rows = [mk for mk, num, _ in re.findall(CD_ROW, screen, re.M) if num == self.cd]
            if rows:
                self.mark = rows[-1]

    def ask(self, text, expect):
        """Type `text` and wait for the prompt `expect`; the screen."""
        return wait_prompt(self.m, answer(self.m, text), 300, expect, settle=1)

    def set_layout(self, screen):
        """At the file system menu: LAYOUT's slices into the installer's table, back to the menu, and its
        default, Done. Without LAYOUT only the default: the automatic layout."""
        if not self.layout:
            return ""
        if self.laid_out:
            raise RuntimeError(f"the installer is back at the layout menu:\n{screen}")
        self.laid_out = True
        self.m.snap("automatic file system layout")
        disks = self.ask("2", PICK_DISK)
        found = re.search(rf"^ *(\d+)\. +{re.escape(self.v['DISK'])} *$", disks, re.M)
        if not found:
            raise RuntimeError(f"no {self.v['DISK']} in the list of disks:\n{disks}")
        self.ask(found[1], PICK_UNIT)
        total_mib, _ = slice_table(self.ask("1", PICK_SLICE))
        self.ask("8", PICK_DISK)
        self.ask(found[1], PICK_UNIT)
        total_cyl, rows = slice_table(self.ask("2", PICK_SLICE))
        self.slack = max(SUMMARY_SLACK, -(-total_mib // total_cyl) + 1)
        # Solaris 8: the swap slice stays as mini_root() made it
        keep = {disk_layout.SWAP: rows[1][1][1]} if self.mini_root else {}
        want = disk_layout.cylinders(self.layout, total_mib, total_cyl, keep)
        numbers = disk_layout.slices(self.layout)
        for i, (name, _) in rows.items():  # what the automatic layout has and LAYOUT hasn't
            if name != "Unused" and i not in numbers.values():
                self.ask(str(i), r"Enter new slice name:$")
                self.ask("", PICK_SLICE)
        for name, (start, size) in want.items():
            if name in keep:
                continue
            self.ask(str(numbers[name]), r"Enter new slice name:$")
            self.ask(name, r"Enter new start cylinder \[\d*\]:$")
            self.ask(str(start), r"Enter new slice size \(in Cyls\) \[\d*\]:$")
            screen = self.ask(str(size), PICK_SLICE)
        self.check_table(screen, want, numbers)
        self.m.snap("file system layout as asked for")
        self.ask("8", PICK_DISK)
        self.ask("", MENU)
        return ""

    def check_table(self, screen, want, numbers):
        """The installer's table has the wanted slices and no others, none below its minimum size."""
        _, rows = slice_table(screen)
        got = {name: (i, *n[:2]) for i, (name, n) in rows.items() if name != "Unused"}
        if got != {name: (numbers[name], *want[name]) for name in want}:
            raise RuntimeError(f"the installer's table isn't the layout {want}:\n{screen}")
        small = [f"{name} ({n[1]} of {n[2]} cylinders)" for name, n in rows.values() if len(n) > 2 and n[1] < n[2]]
        if small:
            raise RuntimeError(f"too small for this install: {', '.join(small)}\n{screen}")

    def gave_up(self, screen):
        """The root shell instead of the package installation: the reason is only in the installer's log."""
        self.m.snap("the installation failed")
        since = answer(self.m, "grep ERROR /tmp/install_log")
        raise RuntimeError(f"the installation failed:\n{wait_prompt(self.m, since, 60)}")

    def layout_errors(self, screen):
        raise RuntimeError(f"the installer refuses the layout:\n{screen}")

    def confirm(self, screen):
        """The summary before the installation: with LAYOUT, its file systems are the ones asked for (Solaris
        9's; Solaris 8's lists none, there check_table() saw them last)."""
        if self.layout and "File Systems:" in screen:
            row = SUMMARY_ROW.format(disk=re.escape(self.v["DISK"]))
            got = {name: (int(i), int(size)) for i, name, size in re.findall(row, screen, re.M)}
            numbers = disk_layout.slices(self.layout)
            wrong = [n for n, size in self.layout.items() if n not in got or got[n][0] != numbers[n]
                     or (size is not None and abs(got[n][1] - size) > self.slack)]
            if wrong or len(got) != len(numbers):
                raise RuntimeError(f"the summary isn't the layout {disk_layout.text(self.layout)}:\n{screen}")
        return "y"

    def locale(self, screen, what):
        rx = r"(\d+)\s+POSIX\b" if what == "region" else r"(\d+)\.\s+English \(POSIX C\)"
        found = re.search(rx, screen)
        if not found:
            raise RuntimeError(f"no POSIX {what} on the screen:\n{screen}")
        return found.group(1)


def prompts(inst, v):
    """(regex on the last lines, answer: a string or a function of the screen, step title or None)."""
    return [
        # system identification (command line mode)
        (r"<Press Return to continue>$", "", "Web Start command line"),
        (r"Is this machine networked \(y/n\) \[n\]\?$", "y", None),
        (r"configure using DHCP \[n\]\?$", "n", None),
        (r"Enter host name \[\]:$", v["HOSTNAME"], None),
        (r"Enter this machine's IP Address \[\]:$", v["IP"], None),
        (r"Enter the subnet netmask \[[\d.]*\]:$", v["NETMASK"], None),
        (r"Enable IPv6 \[n\]:$", "n", None),
        # Solaris 9: the default route (1 = find one: router discovery; it has no "none") and Kerberos
        (r"your router discovery method \[1\]:$", "1", None),
        (r"The route could not be detected at this time\..*1\. Accept 2\. Cancel .*\[1\]$", "1", None),
        (r"Kerberos.*\[n\]\s*[:?]?$", "n", None),
        (r"name service you would like \[\d\]:$", "5", "name service: none"),
        (r"how you would like to specify the time zone \[\d\]:$", "3", None),
        (r"time zone file or '-' for a list of files \[-\]:$", v["TIMEZONE"], None),
        (r"Do you want to use this date and time \(y/n\) \[y\]\?$", "y", None),
        (r"Enter the root password again \[\]:$", v["ROOT_PASSWORD"], None),  # doesn't echo
        (r"Enter the root password \[\]:$", v["ROOT_PASSWORD"], None),
        # an Energy Star machine (the Ultra 2, not QEMU's sun4u): with y Solaris may shut the machine down
        # when it is idle
        (r"Power Management.*\(y/n\) \[[yn]\]\?$", "n", "no power management"),
        (r"Enter 'y' to apply these values .*\(y/n\):$", "y", "system identification"),
        # the installer
        (r"(?:check your disk\(s\)|enter a larger value|disk's capacity|errors were detected in your disk layout).*"
         r"<Press ENTER to continue>$", inst.layout_errors, None),
        (r"<Press ENTER to continue>$", "", None),
        (r" #$", inst.gave_up, None),
        # Solaris 9's installer options: no reboot (it ends at a prompt instead) and no eject
        (r"Reboot automatically after software installation \[y\]\?$", "n", None),
        (r"Eject a CD/DVD automatically after software installation \[y\]\?$", "n", None),
        (r"Enter 'y' if this is correct, or 'n' to make changes \[y\]$", "y", "installer options"),
        (r"Media \[1\]:$", "1", None),
        (r"(?:" + INSERT + r").*\[\]$", inst.insert, "insert a CD"),
        (r"type of install you would like \[1\]:$", "2", "custom install"),
        (r"Enter n when finished\. \[n\]$", "", "regions"),  # the regions: English only
        (r"enter n to use the default\. \[n\]$", lambda s: inst.locale(s, "region"), None),
        (r"desired locale to be used after the system has been installed, or enter n to choose a new region\. \[n\]$",
         lambda s: inst.locale(s, "locale"), "locale C"),
        (r"Toggle .* \[n\]\?$", "y", None),
        (r"\[n To Finish\]-->$", "n", None),
        # Solaris 9 9/05: the license after the installer options (paged above, then this)
        (r"Enter 'y' to accept the license agreement\..* exit the install\.$", "y", "license agreement"),
        (r"Enter n when finished \[n\]$", inst.finished, "CDs and products"),
        (r"Web Start Ready product scan location \[1\]:$", "1", None),
        (r"installed with 32-bit support only\. Enter the number corresponding to your choice \[2\]$", "2",
         "32-bit only"),
        # sun4u: the default is 1, "64-bit and 32-bit support (Recommended)"
        (r"installed with 32-bit support only\. Enter the number corresponding to your choice \[1\]$", "1",
         "64-bit and 32-bit"),
        (r"desired Solaris software group \[\d\]:$", v["SOFTWARE"], "software group"),
        (r"Default Packages or Custom Packages \[1\]$", "1", None),
        (rf"Layout file systems on disk {re.escape(v['DISK'])} \(bootdisk\) \(y/n\) \[y\]\?$", "y", None),
        (r"Enter y to preserve data or n to skip data preservation\. \[n\]$", "n", None),  # Solaris 9
        (r"or 'Done' to proceed with the install \[\d\]:$", inst.set_layout, "file system layout"),  # Done: 3 (8), 4 (9)
        (r"Enter 'y' to accept these values and start the installation.*\(y/n\):$", inst.confirm,
         "start the installation"),
        # after each CD's packages (the default is Done), the media for Software 2 of 2 ("Media [1]:"
        # above), and the end
        (r"information, or enter \d to continue \[\d\]:$", "", "installation details"),
        # 8 2/02, after each CD after the first went in: "Ready to Install 1. Install Now 2. Start
        # Over ..." (anchored at the end: an answered copy, "... [1]? 1", is never matched again)
        (r"Ready to Install .*1\. Install Now .*What would you like to do \[1\]\?$", "1", "install the next CD"),
        # Solaris 9: a summary that moves on by itself after 30-90 s
        (r"Enter 'p' to pause\. Enter 'c' to continue\. \[c\]$", "c", None),
        (r"<Press Return to reboot the system>(?: \[\])?$", "", "reboot"),
    ]


def sun4u(v):
    return v.get("ARCH") == "sparc64"


def sun_prom(v):
    """A Sun PROM on sun4m (BIOS ss5.bin): it honours the reboot's boot string and stops at `ok`."""
    return not sun4u(v) and not v.get("BIOS", "openbios-sparc32").startswith("openbios")


def mini_root(m, v):
    """The Solaris 8 Installation CD: the boot disk becomes a swap slice at cylinder 0 (the default
    512 MB) with a mini-root on it, and the reboot into it ends at the OpenBIOS prompt (auto-boot?
    false), where the mini-root's slice is booted by path. On sun4u with firmware before openbios 0030
    the reboot ends in a panic at `0 >`, and the VM is power-cycled first (the docstring)."""
    answer(m, "y", "format the boot disk")
    swap = disk_layout.loads(v.get("LAYOUT", "")).get(disk_layout.SWAP) or ""
    for rx, reply, title in [(r"Enter a swap slice size between .*\[\?\]", str(swap), "swap slice size"),
                             (r"Can the swap slice start at the beginning of the disk\s+\[y,n,\?,q\]", "y", None),
                             (r"Is this OK\s+\[y,n,\?,q\]", "y", "swap slice")]:
        seen = m.expect(rx, 900)
        limits = re.search(r"between (\d+)MB and (\d+)MB", seen.group(0)) if reply and reply != "y" else None
        if limits and not int(limits[1]) <= int(reply) <= int(limits[2]):
            raise RuntimeError(f"swap {reply} MB: the installer takes {limits[1]}-{limits[2]} MB")
        m.quiet(1, 60)
        answer(m, reply, title)
    m.expect(r"Rebooting to continue the installation", 1800)
    seen = m.expect_any([r"0 >", REBOOT_RETURNED, SUN_PROM_BOOT, SUN4U_BANNER], 900)
    if seen == 2:
        # a Sun PROM (ss5.bin) takes the reboot's boot string and boots the mini-root's slice itself
        m.snap("the Sun PROM boots the mini-root")
        m.expect(r"SunOS Release 5\.\d", 600)
        return
    if seen == 1:
        m.expect(r"0 >", 300)
        m.quiet(1, 30)
        m.snap("reboot returned to the OpenBIOS prompt")
        if not hasattr(m, "power_cycle"):
            raise RuntimeError("the mini-root needs a fresh machine: run this through PVE (lab.py install)")
        m.power_cycle()
        m.expect(r"0 >", 300)
    elif seen == 3:
        # sun4u, openbios 0030: the machine reset. With 0041 and auto-boot? true the firmware boots
        # the reboot's boot string, the mini-root's slice, by itself; with auto-boot? false (an
        # install's prom_env) it stops at `0 >`
        m.metrics["resets"] = m.metrics.get("resets", 0) + 1
        if m.expect_any([r"0 >", REBOOT_BOOTSPEC], 300) == 1:
            m.snap("the firmware boots the mini-root")
            m.expect(r"SunOS Release 5\.\d", 600)
            return
    m.snap("OpenBIOS prompt after the mini-root copy")
    m.send(f"boot {'disk:b' if sun4u(v) else ESP + '/sd@3,0:b'}\r")
    m.expect(r"SunOS Release 5\.\d", 600)


def run(m, v):
    prom_boot(m, v, "cdrom")
    m.expect(r"SunOS Release 5\.\d", 900)
    m.snap("kernel banner")
    # Up to command line mode: the Solaris 8 Installation CD's mini-root first; the Solaris 9 DVD
    # runs Web Start from the DVD after asking for the language, the locale (a paged list, 0 is
    # English C) and the terminal type
    from_swap = False
    while True:
        # 8 1/01 asks "... c0t3d0? [y,n,?,q]", 8 2/02 without the question mark
        i = m.expect_any([rf"Do you want to format /dev/dsk/{re.escape(v['DISK'])}\??\s+\[y,n,\?,q\]",
                          r"Select a Language", r"Please make a choice \(0 - \d\d+\)",
                          r"What type of terminal are you using", r"Running in command line mode"], 1800)
        m.quiet(1, 60)
        if i == 0:
            mini_root(m, v)
            from_swap = True
        elif i in (1, 2):
            answer(m, "0", ["", "language", "locale"][i])
        elif i == 3:
            answer(m, "3", "terminal type")  # DEC VT100
        else:
            break

    inst = Installer(m, v)
    inst.mini_root = from_swap
    table = prompts(inst, v)
    since = m.serial_cursor()
    timeout = int(v["PROMPT_TIMEOUT"]) + int(v["DISK_TIME"])
    while True:
        screen = wait_prompt(m, since, timeout)
        inst.track(screen)
        text = tail(screen)
        for rx, reply, title in table:
            if re.search(rx, text):
                break
        else:
            m.snap("unknown prompt")
            raise RuntimeError(f"unknown prompt: {text[-300:]}")
        if callable(reply):
            reply = reply(screen)
        since = answer(m, reply, title)
        if title == "reboot":
            break
    if inst.swaps:
        raise RuntimeError(f"the installer never asked for {len(inst.swaps)} of the CDs in SWAPS")
    if sun_prom(v):
        # The Sun PROM resets, tries its boot device (the network under PVE: `Can't open boot device`)
        # and stops at `ok`; it has no power-off on the SS-5: the VM is stopped there
        m.expect(r"\nok ", 1800)
        m.quiet(1, 30)
        m.snap("Sun PROM prompt after the installation")
        m.stop()
        return
    # The reboot stops at the OpenBIOS prompt (auto-boot? false; sun4u before openbios 0030: after the
    # panic on the returned reboot call, once Solaris has synced): power off there; the first boot is
    # solaris-firstboot.py's. sun4u with 0030: the machine resets, and the VM is stopped at the banner
    seen = m.expect_any([r"0 >", REBOOT_RETURNED, SUN4U_BANNER], 1800)
    if seen == 2:
        m.metrics["resets"] = m.metrics.get("resets", 0) + 1
        m.snap("the firmware's banner after the installation")
        m.stop()  # through PVE: `qm stop` (the lab started the VM)
        return
    returned = seen == 1
    if returned:
        m.expect(r"0 >", 300)
        m.quiet(1, 30)
    m.snap("OpenBIOS prompt after the installation")
    if returned or sun4u(v):
        m.stop()  # through PVE: `qm stop` (the lab started the VM)
        return
    m.send("power-off\r")
    m.wait_exit(120)
