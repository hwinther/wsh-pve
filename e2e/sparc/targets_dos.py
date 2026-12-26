"""The x86 retro install targets (DOS from floppies, ReactOS and FreeBSD 4.11 from their CDs): merged into targets.MEDIA
and targets.TARGETS by targets.py, kept here so the x86 profiles and their media live in one place. Data
only, like targets.py.

The VM profile (X86_DOS) and why each option is what it is: e2e/sparc/README.md, "DOS install
targets", and docs/src/content/docs/guides/dos.md. In short: i440fx (`machine: pc`; `isapc` isn't
accepted by qemu-server), a Pentium (period plausible for DOS 6.22, enough for HIMEM/EMM386), TCG for
reproducible timing (`kvm: 0`; KVM works too), 32 MB without a balloon, no USB tablet, std VGA, a 1 GiB
IDE disk (one FAT16 partition, SeaBIOS translates the geometry), the floppy drive first in the boot
order, and an ne2k_pci NIC that the install doesn't use (ne2k_isa would cost no upper memory but
qemu-server puts it on the PCI bus and the VM doesn't start; see the guide).

Floppies are attached read only (`ro=1`): they are shared reference media, and a written image would no
longer match its sha256. Microsoft's media are never in the repository; FreeDOS is freely
redistributable and the CI test downloads it by sha256 (FREEDOS_ZIP).
"""

PACKAGES_2026_11_17 = {"pve-qemu-kvm": "11.1.3-2+wsh11", "qemu-server": "9.2.15+wsh6",
                       "pve-manager": "9.2.28+wsh4"}
# the published packages of 2026-11-20 (qemu-server with the branch's legacy-bios-layout overlaid, which
# the DOS profile doesn't use)
PACKAGES_2026_11_20 = {"pve-qemu-kvm": "11.1.3-2+wsh26", "qemu-server": "9.2.19+wsh2",
                       "pve-manager": "9.2.31+wsh4"}
# the published packages of 2026-11-27 (ReactOS)
PACKAGES_2026_11_27 = {"pve-qemu-kvm": "11.1.3-4+wsh37", "qemu-server": "9.2.24+wsh5",
                       "pve-manager": "9.3.1+wsh1"}
# the published packages of 2026-11-28 (Windows 3.x)
PACKAGES_2026_11_28 = {"pve-qemu-kvm": "11.1.3-4+wsh38", "qemu-server": "9.2.24+wsh5",
                       "pve-manager": "9.3.1+wsh1"}
# the published packages of 2026-11-28, later that day (MS-DOS 5.00a, 3.31 and 7.1)
PACKAGES_2026_11_28_WSH39 = {**PACKAGES_2026_11_28, "pve-qemu-kvm": "11.1.3-4+wsh39"}

X86_DOS = {"ostype": "other", "machine": "pc", "cpu": "pentium", "kvm": 0, "memory": 32, "balloon": 0,
           "tablet": 0, "vga": "std", "net0": "ne2k_pci", "boot": "order=floppy0;ide0"}

# The FreeDOS 1.4 Floppy Edition (GPL and other free licences), for CI and as a free target. The only pin
# of the zip: tests/test_freedos.py, the 3dfx DOS test (e2e/3dfx/dos/dos_test.py) and the audio matrix
# (e2e/audio/audio_matrix.py) import it, fetch_media.py downloads and checks it, and "cache" names its
# Actions cache entry (fetch_media.py --key; e2e/README.md, "Downloaded media in the Actions cache").
FREEDOS_ZIP = {"url": "https://www.ibiblio.org/pub/micro/pc-stuff/freedos/files/distributions/1.4/"
                      "FD14-FloppyEdition.zip",
               "sha256": "45b1fa7c52dd996c3bfa5e352ffcd410781b952a6ad629f15a4c9ec4bbaefc5a", "size": 23624258,
               "cache": "freedos-fd14-floppy"}

MEDIA = {
    "msdos622-disk1.img": {
        "title": "MS-DOS 6.22 Setup Disk 1 (1.44 MB, bootable)", "content": "floppy", "size": 1474560,
        "sha256": "b88030401122d234ea6aafba3cfed7de2b7b1782700a67be5498edca6f9fec5d", "lab": "msdos/622/Disk1.img"},
    "msdos622-disk2.img": {
        "title": "MS-DOS 6.22 Setup Disk 2", "content": "floppy", "size": 1474560,
        "sha256": "e1d48a415495a17d65316d5328a91d7df0910fb1e42b0b07e7dbf8a4b4df305a", "lab": "msdos/622/Disk2.img"},
    "msdos622-disk3.img": {
        "title": "MS-DOS 6.22 Setup Disk 3", "content": "floppy", "size": 1474560,
        "sha256": "52a3b4e7f5973c38f2517dbb20426bf5c8bd62f202e84a85d3d7283401d5e63c", "lab": "msdos/622/Disk3.img"},
    "msdos622-supp.img": {
        "title": "MS-DOS 6.22 Supplemental Disk", "content": "floppy", "size": 1474560,
        "sha256": "774ea0611b5602133f7719339294eb6936d1256bb534733ecdd9c9de47e57090", "lab": "msdos/622/Suppdisk.img"},
}
for _n, _sha in enumerate(["552f7cbb0625960c050a3e682a4d2121cc2ffdfa9dc9d592ccd49edf179333dc",
                           "b9dd5315f50a8b770b3d2ecb623b18ed067660e22f421504d199254f7f653516",
                           "4a951f15da8dd98e54ea84f07fe2a7802e914aa8e66942f646d2e11ca3943e59",
                           "fbfd172e1ac4bc4abb3f656cae94e2727d2b48b4d02cef0362564048f83f35da",
                           "894d49c4dfdd294e33878ca317e19a0322f267f639b247a6b2a669799b4720f8",
                           "0362e084497c5c995ccab1523c4e39f94b7139f988ffa3a4f7e871452c352f3c",
                           "7a93d1d4e47f5edd5d0a9f17d57c3417ae135052db9449a67aa374a3b4316d80"]):
    _src = "x86BOOT.img" if _n == 0 else f"x86DSK{_n:02d}.img"
    MEDIA["freedos14-boot.img" if _n == 0 else f"freedos14-disk{_n}.img"] = {
        "title": f"FreeDOS 1.4 Floppy Edition, {'boot disk' if _n == 0 else f'disk {_n}'} (1.44 MB)",
        "content": "floppy", "size": 1474560, "sha256": _sha, "lab": f"freedos/14/{_src}",
        "zip": f"144m/{_src}"}

# Windows for Workgroups 3.11 and Windows 3.1 (3.10.103), the retail 3.5" 1.44 MB Setup disks as raw
# images: user-provided like MS-DOS's, never in the repository. "lab" is where the lab keeps them under
# its floppy directory (the directory names as the images came, spaces and all); `lab.py media --dir`
# finds them there, and pve_matrix.py links them into the node's floppy storage under their names here.
WFW311_DIR = "windows/Microsoft Windows for Workgroups 3.11 (OEM) (3.5-1.44mb)"
WIN31_DIR = "windows/Microsoft Windows 3.1 (3.10.103) (3.5)"
for _n, _sha in enumerate(["e25b14977909417decc4f66552d0d9203e5e9fd7db218618045800689cd00b9a",
                           "605ad983dd31ef67530932b73859d9dd66b7ff8c4b98e1a5b9b2969090e61260",
                           "4cf217bd4d90c19810373ce220cb19ee179c47d65dd3381708be03f9c0fb3372",
                           "99746e8858d100c8e7101f7b78f730cb96e235b10160f3c29d73c49bf843ab85",
                           "89bf30cd8e3dbe0030f8765d7fabf2311169284b44e1b0c1e825a17b56e4d91a",
                           "5b740ab651fba8326adc85162e144684de5419104d0e3f05e415badbde6b75c2",
                           "68635c62f2664e9e53398a02305c22888a8d4ec720d05894d10b6b9a33f93fac",
                           "454c5aa20389c02ce7f518923523e0579495f1672aa1d3fc755e37c03b117f9e"], 1):
    MEDIA[f"wfw311-disk{_n}.img"] = {
        "title": f"Windows for Workgroups 3.11 Disk {_n} (1.44 MB)", "content": "floppy", "size": 1474560,
        "sha256": _sha, "lab": f"{WFW311_DIR}/Disk{_n:02d}.img"}
for _n, _sha in enumerate(["86a56b7068993037ae950d0c81b29029b154e8c068c3f72f5e5e51a5833be8e2",
                           "c8343fd2b8be589df1d3634cd73c7e6eb493e1009a7b58fdbaf856db113665c7",
                           "1f5e2bd0d96d1aabd4e83690f208f4b0b637f029bf53c93f0823291fe1fb6f0f",
                           "ba4f934f75b80d8e7652a077b49724db67c7daa5c529cc877cb91a32f99ae576",
                           "4560f34f960b54bec30a4d8cd90c94fc4e6d1f45814c8659d1e5626afce9c8c3",
                           "3747b2670dfbc5c5e91396853f372a1ffd6aa876e5af442518172bfb59a4ad15"], 1):
    MEDIA[f"win31-disk{_n}.img"] = {
        "title": f"Windows 3.1 Disk {_n} (1.44 MB)", "content": "floppy", "size": 1474560,
        "sha256": _sha, "lab": f"{WIN31_DIR}/Disk{_n:02d}.img"}

# Older and newer MS-DOS versions, user-provided like 6.22's and never in the repository: MS-DOS 5.00a
# (Microsoft's generic retail set, three 720 KB Setup disks), MS-DOS 3.31 (one bootable 1.44 MB disk, no
# SETUP: installed by hand) and MS-DOS 7.1 (the DOS of Windows 98 SE on a bootable CD with its own
# setup batch files, which lives in the lab's floppy directory like the others: "lab_dir").
MSDOS500A_DIR = "msdos/Microsoft MS-DOS 5.00a (3.5-720k)"
MSDOS331_DIR = "msdos/Microsoft DOS 3.31 (3.5)/Microsoft DOS 3.31 (3.5)"
MSDOS71_DIR = "msdos/Microsoft DOS 7.1 (CD)"
for _n, _sha in enumerate(["410ee98500c2f4a0061d1fc3581b1cb4b63f153719bf32cd228e992f9e4c50c7",
                           "d6f1b8411f62d9d8beaf7dc9d1b5518b7391d8b751804a48bdcde4974d15321b",
                           "92c1fa01d2618e46a192f83166d32fa37dabf544cd6255d0beada00952d0effd"], 1):
    MEDIA[f"msdos500a-disk{_n}.img"] = {
        "title": f"MS-DOS 5.00a Disk {_n} (720 KB{', bootable' if _n == 1 else ''})", "content": "floppy",
        "size": 737280, "sha256": _sha, "lab": f"{MSDOS500A_DIR}/DISK{_n:02d}.IMG"}
MEDIA["msdos331-disk1.img"] = {
    "title": "MS-DOS 3.31 (1.44 MB, bootable)", "content": "floppy", "size": 1474560,
    "sha256": "e78ad7cc47b84fa6fc00b576e46e6138b847c19d058229c53100bada92416f68", "lab": f"{MSDOS331_DIR}/Disk1.img"}
MEDIA["msdos71-cd.iso"] = {
    "title": "MS-DOS 7.1 installation CD (dos71cd.iso, bootable)", "content": "iso", "size": 9455616,
    "sha256": "522ab8d624ee31f295d51a90a721eb5817c5255abd4e0fd5f352dc5c7f80adaa", "lab": f"{MSDOS71_DIR}/dos71cd.iso",
    "lab_dir": "floppy"}

# The CD-ROM driver floppy for the MS-DOS targets: FreeDOS 1.4's UDVD2.SYS (CD/DVD driver), SHSUCDX.COM
# (in place of MSCDEX) and HIMEMX.EXE (XMS for UDVD2 on MS-DOS 3.31), taken out of the Floppy Edition's
# package disks by answer_media.freedos_cdrom, each file checked by its sha256, on a FAT12 image that
# comes out the same byte for byte. Made where it is needed with `lab.py media <target> --convert
# <directory with x86DSK01-06.img>` (pve_matrix.py does it from --floppy); never in the repository.
MEDIA["freedos14-cdrom.img"] = {
    "title": "CD-ROM drivers for MS-DOS from FreeDOS 1.4 (UDVD2, SHSUCDX, HimemX; 1.44 MB)", "content": "floppy",
    "size": 1474560, "sha256": "78ba1a1b3314e13b13aafa23a4bb4ea06cde6adb6962fa0cdd7607d579613afe",
    "lab": "freedos14-cdrom.img",  # not on the lab host: made from "dir"
    "from": {"convert": "freedos-cdrom", "dir": "freedos/14",
             "files": {f"x86DSK{n:02d}.img": (1474560, MEDIA[f"freedos14-disk{n}.img"]["sha256"])
                       for n in range(1, 7)}}}

# MS-DOS 4.00 built from Microsoft's open-source release (MIT licence): msdos4.py builds it from GitHub's
# archive of one commit (msdos4.SOURCE) under FreeDOS 1.4 in QEMU (the boot floppy, and HimemX from the
# package disks) and writes the bootable install floppy, the same bytes on every build. `lab.py media
# msdos400 --convert <dir>` does both, from the FreeDOS images' directory with the archive put beside
# them; pve_matrix.py does it from --floppy ("dir"). The floppy may also be published: the MIT licence
# allows it, and Microsoft's licence is on it. It is, as an asset of this repository's `media` release
# ("url"): CI downloads it from there with fetch_media.py (msdos400.yml; tests/test_msdos4.py) instead of
# building it, and msdos400.yml's weekly build job checks that the source still gives these bytes.
MEDIA["msdos400-disk1.img"] = {
    "title": "MS-DOS 4.00 built from the MIT-licensed source release (1.44 MB, bootable)", "content": "floppy",
    "size": 1474560, "sha256": "b1d5c18196e0a0e75ad40314c2845d66be938d7f39dba16a62e7aed44aeac645",
    "url": "https://github.com/hwinther/wsh-pve/releases/download/media/msdos400-disk1.img",
    "lab": "msdos400-disk1.img",  # not on the lab host: made from "dir"
    "from": {"convert": "msdos400-build", "dir": "freedos/14",
             "files": {"MS-DOS-2d04cacc.tar.gz": (123130683,
                                                  "a366c2528f1e3d33c85218bf02fb48cd8dd461ec36f36ca0917571c9e4231f96"),
                       "x86BOOT.img": (1474560, MEDIA["freedos14-boot.img"]["sha256"]),
                       **{f"x86DSK{n:02d}.img": (1474560, MEDIA[f"freedos14-disk{n}.img"]["sha256"])
                          for n in range(1, 7)}}}}

# The check fails when the guest idling at the prompt uses this much of a host core or more: with its idle
# driver DOS takes 1-2% (MS-DOS: WSHIDLE.COM, which the first boot puts in AUTOEXEC.BAT; FreeDOS: FDAPM
# APMDOS, which its installer puts in FDAUTO.BAT), without one 100%.
IDLE_BELOW = "25"

DOS_LOGIN = {"user": None, "password": False, "console": "VGA (noVNC console of VM <vmid>); no serial port"}

TARGETS = {
    "msdos622": {
        "title": "MS-DOS 6.22 from the three Setup floppies (i440fx, SeaBIOS, Pentium, std VGA)",
        "status": "automated",
        "method": "scripted",
        "profile": dict(X86_DOS),
        "disk": {"bus": "ide0", "size": 1, "label": None},
        "media": [{"name": "msdos622-disk1.img", "drive": "floppy0"},
                  {"name": "msdos622-disk2.img", "drive": "floppy0", "at": r"Setup Disk #2"},
                  {"name": "msdos622-disk3.img", "drive": "floppy0", "at": r"Setup Disk #3"}],
        # SETUP partitions (reboots), formats, copies with two disk swaps, asks for the floppy to be
        # removed and boots the disk; the first boot types in WSHIDLE.COM with DEBUG and writes CONFIG.SYS,
        # AUTOEXEC.BAT (which loads it) and the marker.
        "install": {"scenario": "dos622-install.py", "vars": {}, "timeout": 1800},
        "firstboot": {"scenario": "dos-firstboot.py", "vars": {"FLAVOUR": "msdos"}, "timeout": 900},
        "check": {"scenario": "dos-boot-disk.py", "vars": {"VERSION": r"MS-DOS Version 6\.22",
                                                           "IDLE_BELOW": IDLE_BELOW}, "timeout": 600},
        "boot": "ide0",
        "login": DOS_LOGIN,
        "marker": "C:\\WSHLAB.TXT",
        "hostname": "-",
        "network": "none: an ne2k_pci NIC (RTL8029) without a DOS driver loaded",
        "net_modes": ["none"],  # no network settings in the guest; --bridge and --vlan for the NIC
        "minutes": 8,  # 7.4 min: install ~79 s, first boot ~281 s (WSHIDLE.COM typed in), --check ~44 s (15 s idle)
        "tested": {"date": "2026-11-20", "packages": PACKAGES_2026_11_20, "with": "--check"},
    },
    "freedos14": {
        "title": "FreeDOS 1.4 from the Floppy Edition (base install, i440fx, SeaBIOS, Pentium, std VGA)",
        "status": "automated",
        "method": "scripted",
        "profile": dict(X86_DOS),
        "disk": {"bus": "ide0", "size": 1, "label": None},
        "media": [{"name": "freedos14-boot.img", "drive": "floppy0"}]
                 # FDI's later prompts name a file, not a disk ("Insert diskette containing file
                 # A:\FREEDOS.024"): the scenario inserts the disks in order (install passes SWAPS)
                 + [{"name": f"freedos14-disk{n}.img", "drive": "floppy0", "at": "scenario"} for n in range(1, 7)],
        "install": {"scenario": "freedos-install.py", "vars": {}, "timeout": 2400},
        "firstboot": {"scenario": "dos-firstboot.py", "vars": {"FLAVOUR": "freedos"}, "timeout": 900},
        "check": {"scenario": "dos-boot-disk.py", "vars": {"VERSION": r"Free(DOS|Com)",
                                                           "IDLE_BELOW": IDLE_BELOW}, "timeout": 600},
        "boot": "ide0",
        "login": DOS_LOGIN,
        "marker": "C:\\WSHLAB.TXT",
        "hostname": "-",
        "network": "none: an ne2k_pci NIC (RTL8029) without a DOS driver loaded",
        "net_modes": ["none"],  # no network settings in the guest; --bridge and --vlan for the NIC
        "minutes": 11,  # 10.3-11.3 min: install ~366 s, first boot ~180-300 s, --check ~35 s
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17, "with": "--check"},
    },
}


def _windows3(flavour, title, disks, minutes, tested):
    r"""A Windows 3.x target: msdos622's install and first boot, then (still in the first boot, with the
    Windows floppies it inserts itself: `at: "firstboot"`) the disks copied to C:\WININST and Windows'
    batch setup (SETUP /H with the lab's settings file, scenarios/_win3.py) to VGA 640x480x16, PS/2
    mouse, no network; the check starts Windows and proves it ran (scenarios/win3-boot-disk.py)."""
    t = dict(TARGETS["msdos622"])
    t.update({
        "title": title,
        "profile": dict(X86_DOS),
        "media": list(TARGETS["msdos622"]["media"])
                 + [{"name": f"{flavour}-disk{n}.img", "drive": "floppy0", "at": "firstboot"}
                    for n in range(1, disks + 1)],
        "firstboot": {"scenario": "win3-firstboot.py", "vars": {"FLAVOUR": "msdos", "WINDOWS": flavour},
                      "timeout": 5400},
        "check": {"scenario": "win3-boot-disk.py",
                  # the marker's eleven or nine medium= lines scroll it off the screen: show the rest
                  "vars": {"VERSION": r"MS-DOS Version 6\.22", "IDLE_BELOW": IDLE_BELOW, "WIN_IDLE_BELOW": IDLE_BELOW,
                           "MARKER_COMMAND": 'FIND /V "medium=" C:\\WSHLAB.TXT'},
                  "timeout": 1200},
        "minutes": minutes,
        "tested": tested,
    })
    return t


TARGETS["wfw311"] = _windows3(
    "wfw311", "Windows for Workgroups 3.11 on MS-DOS 6.22 (batch setup; i440fx, SeaBIOS, Pentium, std VGA)",
    # 18.0 min: install 41 s, first boot 881 s (MS-DOS's 385 s, the disks copied 76 s, the settings
    # file typed 147 s, SETUP 130 s of which 121 s in Windows), --check 110 s
    8, 18, {"date": "2026-11-28", "packages": PACKAGES_2026_11_28, "with": "--check"})
TARGETS["win31"] = _windows3(
    "win31", "Windows 3.1 on MS-DOS 6.22 (batch setup; i440fx, SeaBIOS, Pentium, std VGA)",
    # 15.1 min: install 41 s, first boot 712 s (MS-DOS's 355 s; SETUP 30 s, of which 22 s in Windows),
    # --check 110 s
    6, 15, {"date": "2026-11-28", "packages": PACKAGES_2026_11_28, "with": "--check"})

# The retro driver pack (retro-drivers/: built from source at the commits of retro-drivers/upstream.env,
# GPL-3.0, no Microsoft file on it): WINVBE, the VBE / Bochs DISPI display driver, WINUSB, the USB
# stack whose WINMOUSE.DRV takes a USB tablet's absolute position, and WINAUDIO, the HD Audio / AC'97
# sound driver, each on a 1.44 MB floppy that comes out the same byte for byte (`make retro-drivers`;
# the DOS guide, "Windows 3.x with a modern display, pointer and sound"). Published as assets of this
# repository's `media` release ("url", next to their source tarballs), from where pve_matrix.py and
# fetch_media.py take them when the lab's floppy directory doesn't have them. The sha256 values are build/retro-drivers/SHA256SUMS of `make retro-drivers`
# (the same in two builds, one without the Docker cache; build.sh gives __DATE__ the commit's date, so the
# day of the build no longer changes them, as it did up to 2026-12).
RETRO_DRIVERS = {
    "winvbe": {"name": "winvbe-aca0a2c.img", "version": "1.3", "commit": "aca0a2c602f393c73e80c328ceea1a1f67ceda41",
               "sha256": "206b8a9d0accf30375b8091a2cfa07c9b901be348c6075657bdef89c6eb3858d"},
    "winusb": {"name": "winusb-931b07f.img", "version": "1.2", "commit": "931b07fed072d1234be0c9c70c0760d43a746722",
               "sha256": "831a55673c617da1173d0c69e143312515e2fecef8d8db63441739e17bab959d"},
    "winaudio": {"name": "winaudio-458786f.img", "version": "1.2", "commit": "458786f17a5b14663024793e09d912e65e3c7b85",
                 "sha256": "9d14a3fce2265f7f09ab01f4d02096ce7cc2fdb32ad8065fdce75cfd6e2823c8"},
}
_MEDIA_RELEASE = "https://github.com/hwinther/wsh-pve/releases/download/media/"
for _key, _title in (("winvbe", "WINVBE {v} display driver for Windows 1.x-3.x (from source, 1.44 MB)"),
                     ("winusb", "WINUSB {v} USB stack and tablet mouse driver for DOS, Windows 1.x-3.x (from source, 1.44 MB)"),
                     ("winaudio", "WINAUDIO {v} HD Audio / AC'97 sound driver for DOS, Windows 3.x (from source, 1.44 MB)")):
    _d = RETRO_DRIVERS[_key]
    MEDIA[_d["name"]] = {"title": _title.format(v=_d["version"]), "content": "floppy", "size": 1474560,
                         "sha256": _d["sha256"], "url": _MEDIA_RELEASE + _d["name"], "lab": _d["name"],
                         "cache": f"retro-drivers-{_key}"}

# Windows 3.x with a modern display and pointer: the profile of the Windows 3.x targets plus a USB tablet
# (qemu-server: a piix3-usb-uhci controller and usb-tablet on it), std VGA as before (16 MB of video
# memory: QEMU's default; 1024x768 in 16 bpp takes 1.5 MB). Not bochs-display: it has no VGA core, and
# DOS, SETUP's text part and full-screen MS-DOS boxes need one.
X86_WIN3_MODERN = {**X86_DOS, "tablet": 1}
# The mode the first boot sets with WINVBE's INSTALL and the check expects (width, height, bpp)
WIN3_MODERN_MODE = (1024, 768, 16)


def _windows3_modern(flavour, title, minutes, tested):
    """A Windows 3.x target as _windows3() makes it, on X86_WIN3_MODERN, with the retro driver pack: the
    first boot also inserts the WINVBE and WINUSB floppies after Windows' setup and runs their
    installers (WINVBE's INSTALL at WIN3_MODERN_MODE, WINUSB's INSTUSB for C:\\WINDOWS), then starts
    Windows once; the check expects that mode on the display (the Bochs DISPI registers and the
    screenshot) and moves the pointer with absolute positions on the USB tablet
    (scenarios/_win3.py, install_drivers(), dispi(), pointer_check())."""
    t = _windows3(flavour, title, {"wfw311": 8, "win31": 6}[flavour], minutes, tested)
    w, h, bpp = WIN3_MODERN_MODE
    drivers = [RETRO_DRIVERS["winvbe"]["name"], RETRO_DRIVERS["winusb"]["name"]]
    t.update({
        "profile": dict(X86_WIN3_MODERN),
        "media": list(t["media"]) + [{"name": n, "drive": "floppy0", "at": "firstboot"} for n in drivers],
        "firstboot": {**t["firstboot"], "vars": {**t["firstboot"]["vars"], "DRIVERS": " ".join(drivers),
                                                 "MODE": f"{w}x{h}x{bpp}"}},
        "check": {**t["check"], "vars": {**t["check"]["vars"], "WIN_SIZE": f"{w}x{h}", "WIN_BPP": str(bpp),
                                         "POINTER": "tablet"}},
    })
    return t


TARGETS["wfw311-modern"] = _windows3_modern(
    "wfw311", "WfW 3.11 on MS-DOS 6.22, WINVBE 1024x768x16 and WINUSB tablet (i440fx, std VGA, USB)",
    25, None)
TARGETS["win31-modern"] = _windows3_modern(
    "win31", "Windows 3.1 on MS-DOS 6.22, WINVBE 1024x768x16 and WINUSB tablet (i440fx, std VGA, USB)",
    22, None)

# Windows 3.x with sound: the -modern profile plus qemu-server's HD Audio device (intel-hda with its
# hda-micro and hda-duplex codecs, behind the second PCI bridge), recorded by QEMU's wav backend
# (driver=wav: /var/run/qemu-server/<vmid>-audio0.wav on the node, which the check reads; the docs'
# audiodev reference).
X86_WIN3_AUDIO = {**X86_WIN3_MODERN, "audio0": "device=intel-hda,driver=wav"}


def _windows3_audio(flavour, title, minutes, tested):
    """A Windows 3.x target as _windows3_modern() makes it, on X86_WIN3_AUDIO, with WINAUDIO too: the
    first boot also inserts its floppy and runs INSTAUD for C:\\WINDOWS (the restart loads
    WINAUDIO.SYS); the check also plays WINAUDIO's test tone from DOS and expects it, and Windows'
    start sound, in the recording (scenarios/_win3.py, audtest(), sound_check()). The idle checks
    record the host CPU use but have no limit: WINAUDIO polls its core from the timer in DOS, switching
    to protected mode each time (38-53% of a core under TCG, with /NOSB or /NOV86 as well), and with
    its Sound Blaster emulation on (INSTAUD's default) Program Manager took 37-57% too (6% with
    WINAUDIO.SYS /NOSB or /NOV86)."""
    t = _windows3_modern(flavour, title, minutes, tested)
    name = RETRO_DRIVERS["winaudio"]["name"]
    t.update({
        "profile": dict(X86_WIN3_AUDIO),
        "media": list(t["media"]) + [{"name": name, "drive": "floppy0", "at": "firstboot"}],
        "firstboot": {**t["firstboot"], "vars": {**t["firstboot"]["vars"],
                                                 "DRIVERS": f"{t['firstboot']['vars']['DRIVERS']} {name}"}},
        "check": {**t["check"], "vars": {**t["check"]["vars"], "SOUND": "yes", "IDLE_BELOW": "",
                                         "WIN_IDLE_BELOW": ""}},
    })
    return t


TARGETS["wfw311-audio"] = _windows3_audio(
    "wfw311", "WfW 3.11 on MS-DOS 6.22 with WINVBE, WINUSB and WINAUDIO (HD Audio, recorded)", 26, None)
TARGETS["win31-audio"] = _windows3_audio(
    "win31", "Windows 3.1 on MS-DOS 6.22 with WINVBE, WINUSB and WINAUDIO (HD Audio, recorded)", 24, None)


def _msdos(title, media, install, firstboot, check, minutes, tested, disk=1, profile=None, cdrom=False):
    """Another MS-DOS version as msdos622 has it (X86_DOS, a FAT disk on ide0, the first boot's known
    CONFIG.SYS/AUTOEXEC.BAT with WSHIDLE.COM, the marker, the check's VER/marker/MEM/idle), with its own
    media, install scenario and first-boot/check variables. `cdrom`: an empty CD drive on ide2 and
    FreeDOS's CD-ROM drivers (the floppy freedos14-cdrom.img, which the first boot inserts itself:
    CD_DRIVERS=yes in dos-firstboot.py); the check finds the drive as D: (`SHSUCDX /D`)."""
    t = dict(TARGETS["msdos622"])
    profile = dict(profile or X86_DOS)
    firstboot, check, media = dict(firstboot), dict(check), list(media)
    if cdrom:
        profile["ide2"] = "none,media=cdrom"
        media.append({"name": "freedos14-cdrom.img", "drive": "floppy0", "at": "firstboot"})
        firstboot["CD_DRIVERS"] = "yes"
        check.update({"EXTRA_COMMANDS": "SHSUCDX /D", "EXTRA_CHECK": r"(?m)^\s*D:\s+CDROM1\s+0\s*$"})
    t.update({
        "title": title,
        "profile": profile,
        "disk": {"bus": "ide0", "size": disk, "label": None},
        "media": media,
        "install": install,
        "firstboot": {"scenario": "dos-firstboot.py", "vars": {"FLAVOUR": "msdos", **firstboot}, "timeout": 900},
        "check": {"scenario": "dos-boot-disk.py", "vars": {"IDLE_BELOW": IDLE_BELOW, **check}, "timeout": 600},
        "minutes": minutes,
        "tested": tested,
    })
    return t


TARGETS["msdos500a"] = _msdos(
    "MS-DOS 5.00a from the three 720 KB Setup floppies, CD-ROM driver (i440fx, SeaBIOS, Pentium)",
    [{"name": "msdos500a-disk1.img", "drive": "floppy0"},
     {"name": "msdos500a-disk2.img", "drive": "floppy0", "at": r"MS-DOS 5\.0\s+Disk 2"},
     {"name": "msdos500a-disk3.img", "drive": "floppy0", "at": r"MS-DOS 5\.0\s+Disk 3"}],
    # SETUP: settings, C:\DOS without the Shell on startup, all free space allocated (FDISK, FORMAT, no
    # restart), two disk swaps by the swapper, the floppy out, the first boot to C:\>
    {"scenario": "dos5-install.py", "vars": {}, "timeout": 1800},
    {}, {"VERSION": r"MS-DOS Version 5\.00"},
    # 7.0 min: install 36 s, first boot 317 s (WSHIDLE.COM typed in, the CD-ROM drivers copied), --check 41 s
    7, {"date": "2026-11-28", "packages": PACKAGES_2026_11_28_WSH39, "with": "--check"}, cdrom=True)
TARGETS["msdos331"] = _msdos(
    "MS-DOS 3.31 by hand from its one disk, 512 MB FAT16, CD-ROM driver (i440fx, SeaBIOS, Pentium)",
    [{"name": "msdos331-disk1.img", "drive": "floppy0"}],
    # FDISK (the maximum size: one 512 MB FAT16 partition, MS-DOS 3.31's limit), FORMAT C: /S, the disk
    # copied to C:\DOS, Ctrl-Alt-Del to C>; no HIMEM.SYS (CONFIG "plain"), no MEM (CHKDSK shows memory)
    {"scenario": "dos331-install.py", "vars": {}, "timeout": 1800},
    {"CONFIG": "plain", "DEBUG": "C:\\DOS\\DEBUG"},
    {"VERSION": r"MS-DOS Version 3\.31", "MEM_COMMAND": "CHKDSK"},
    # 6.9 min: install 61 s, first boot 292 s (WSHIDLE.COM typed in, the CD-ROM drivers copied), --check 43 s
    7, {"date": "2026-11-28", "packages": PACKAGES_2026_11_28_WSH39, "with": "--check"}, disk=0.5, cdrom=True)

TARGETS["msdos400"] = _msdos(
    "MS-DOS 4.00 built from the open-source release, by hand, CD-ROM driver (i440fx, SeaBIOS, Pentium)",
    [{"name": "msdos400-disk1.img", "drive": "floppy0"}],
    # FDISK (menus; the maximum size, active: the whole 1 GiB as one FAT16 partition), the restart,
    # FORMAT C: /S (no volume label), the floppy copied to C:\DOS, Ctrl-Alt-Del to C>; DOS 4.00 has no
    # HIMEM.SYS (CONFIG "plain"; HimemX from the CD-ROM driver floppy for UDVD2), MEM is there
    {"scenario": "dos4-install.py", "vars": {}, "timeout": 1800},
    {"CONFIG": "plain", "DEBUG": "C:\\DOS\\DEBUG"},
    {"VERSION": r"MS-DOS Version 4\.00"},
    # 6.6 min: install 38 s, first boot 293 s (WSHIDLE.COM typed in, the CD-ROM drivers copied), --check 42 s
    # (and once the floppy, `lab.py media --convert`: about 15 min of QEMU)
    7, {"date": "2026-11-28", "packages": PACKAGES_2026_11_28_WSH39, "with": "--check"}, cdrom=True)

# MS-DOS 7.1 boots from its CD (ide2) with the disk second: the CD's menu starts the setup by itself after
# 10 seconds, and after the install the lab leaves ide2 empty and boots ide0. A 4 GiB disk: the setup's
# GDISK makes it one FAT32 partition, which the check proves (CHKDSK's "Checking FAT32", more than 2 GB).
X86_DOS71 = {**X86_DOS, "boot": "order=ide2;ide0"}
TARGETS["msdos71"] = _msdos(
    "MS-DOS 7.1 from its CD with its own setup, FAT32, CD-ROM driver (i440fx, SeaBIOS, Pentium)",
    [{"name": "msdos71-cd.iso", "drive": "ide2"}],
    {"scenario": "dos71-install.py", "vars": {"DRIVE": "ide2"}, "timeout": 2400},
    # the setup's own CONFIG.SYS/AUTOEXEC.BAT stay (VIDE-CDD.SYS and MSCDEX, no SMARTDRV): only
    # WSHIDLE.COM is added
    {"KEEP_CONFIG": "yes", "DOSDIR": "C:\\DOS71"},
    {"VERSION": r"MS-DOS 7\.1 \[Version 7\.10\.1999\]", "EXTRA_COMMANDS": "CHKDSK C:;MEM /M MSCDEX",
     "EXTRA_CHECK": r"Checking FAT32[\s\S]*\b[2-9],\d{3},\d{3} kilobytes total disk space[\s\S]*MSCDEX"},
    # 6.8 min: install 104 s (the setup with its restart), first boot 214 s, --check 67 s (CHKDSK of 4 GB)
    7, {"date": "2026-11-28", "packages": PACKAGES_2026_11_28_WSH39, "with": "--check"}, disk=4, profile=X86_DOS71)


# ReactOS 0.4.16 (GPL): the release CD as published (github.com/reactos/reactos/releases, tag
# 0.4.16-release, ReactOS-0.4.16-iso.zip), and the same CD with the lab's answer file in i386/unattend.inf
# instead of the release's sample (answer_media.reactos_unattend, edited in place by
# answer_media.iso_replace: same size, nothing else changed). `lab.py media reactos0416 --convert
# ReactOS-0.4.16-i386.iso` writes it and checks both checksums. The README ("ReactOS") and the DOS
# guide's ReactOS section have the why of each option.
# The release zip itself (only the CD in it), for CI: the x86 display matrix (e2e/display) boots the
# CD's live environment. sha256 as the project's GitHub release publishes it (the asset's digest);
# fetch_media.py downloads and checks it, and "cache" names its Actions cache entry.
REACTOS_ZIP = {"url": "https://github.com/reactos/reactos/releases/download/0.4.16-release/ReactOS-0.4.16-i386.zip",
               "sha256": "e5851510cf5b79ef51a76b8155dd5ef7faca1155f44d0a1d41c35b77ece4ce2a", "size": 198087895,
               "cache": "reactos-0416-zip"}
MEDIA.update({
    "ReactOS-0.4.16-i386.iso": {
        "title": "ReactOS 0.4.16 boot CD (i386, release ISO)", "content": "iso", "size": 406847488,
        "sha256": "6f15ca6e1edf5527b8489958d16c54f0da0e7948c305d7c89e74687c6cbf6855",
        "lab": "other-os/reactos/ReactOS-0.4.16-i386.iso"},
    "reactos0416-wshlab.iso": {
        "title": "ReactOS 0.4.16 boot CD with the lab's unattend.inf (from ReactOS-0.4.16-i386.iso)",
        "content": "iso", "size": 406847488,
        "sha256": "215ac517acc28a0b2c99292a88311fa0efdb3ab682471bd431cc1e77cd3de559",
        "lab": "other-os/reactos/reactos0416-wshlab.iso",
        "from": {"name": "ReactOS-0.4.16-i386.iso", "convert": "reactos-unattend"}},
})

# A PC that ReactOS 0.4.16 has drivers for: i440fx with ACPI, IDE (ATA), std VGA (VBE, 1024x768x32 from
# the answer file), an RTL8139 (DHCP by default), PS/2 mouse and keyboard (no USB tablet), no balloon
# (no virtio driver: a device without a driver opens the New Hardware Wizard), TCG like the DOS targets
# (KVM not tried), COM1 for the install's debug log and the logon report. ostype wxp: ReactOS reports
# NT 5.2, and qemu-server keeps the RTC in local time as for Windows. tdf 0: for a Windows ostype
# qemu-server also adds `-rtc driftfix=slew` (ACPI on), and with it ReactOS's setup hung under TCG in
# its HAL before the first screen (the last line on COM1: "STUB Adjustment(Bus 0:ffffffff.0)").
X86_REACTOS = {"ostype": "wxp", "tdf": 0, "machine": "pc", "cpu": "qemu64", "kvm": 0, "memory": 1024,
               "balloon": 0, "tablet": 0, "vga": "std", "net0": "rtl8139", "serial0": "socket",
               "boot": "order=ide0;ide2"}

TARGETS["reactos0416"] = {
    "title": "ReactOS 0.4.16 from its CD, unattended (i440fx, SeaBIOS, std VGA 1024x768, RTL8139)",
    "status": "automated",
    "method": "scripted",
    "profile": dict(X86_REACTOS),
    "disk": {"bus": "ide0", "size": 4, "label": None},
    "media": [{"name": "reactos0416-wshlab.iso", "drive": "ide2"}],
    # the text-mode setup and the graphical second stage run from the answer file; the scenario picks
    # the setup in the CD's boot menu, answers the kernel debugger, and at the desktop types the boot
    # loader's default (no debugger) and the logon report C:\wshlab.cmd (README.md, "ReactOS")
    "install": {"scenario": "reactos-install.py", "vars": {}, "timeout": 3600},
    "firstboot": {"scenario": "reactos-firstboot.py", "vars": {}, "timeout": 900},
    "check": {"scenario": "reactos-boot-disk.py", "vars": {"VERSION": r"(?m)^Version 0\.4\.16-x86 ",
                                                          "IDLE_BELOW": "25"}, "timeout": 900},
    "boot": "ide0",
    "login": {"user": "Administrator", "console": "VGA (noVNC console of VM <vmid>; logs on by itself);"
                                                  " serial0 has the logon report"},
    "marker": "C:\\WSHLAB.TXT",
    "hostname": "reactos",  # ComputerName REACTOS in the answer file (ReactOS shows it in capitals)
    # the answer file on the CD sets them, so other values would need another medium
    "fixed": {"root_password": "the answer file on the CD sets it", "hostname": "the answer file on the CD sets it",
              "user": "not implemented for ReactOS"},
    "network": "none set by the lab: ReactOS takes an address by DHCP on its RTL8139",
    "net_modes": ["none"],
    "minutes": 17,  # 16.4 min: install 580 s, first boot 279 s (the marker typed at ~5 keys/s), --check 93 s
    "tested": {"date": "2026-11-27", "packages": PACKAGES_2026_11_27, "with": "--check"},
}


# FreeBSD 4.11-RELEASE (i386, January 2005: the last 4.x) and, on top of it, the retro net's dial-in ISP
# (RETRONET.md, "Stage 5: the FreeBSD ISP"). disc1 is FreeBSD's (the published CHECKSUM.MD5 matches). The
# packages disc is not an official one: FreeBSD published no packages CD for 4.11, so 46 packages of the
# release's package tree were put on one, unmodified; FreeBSD published no checksums for that tree.
# Both are user-provided media: not in the repository, not in CI.
MEDIA.update({
    "4.11-RELEASE-i386-disc1-gnome.iso": {
        "title": "FreeBSD 4.11-RELEASE i386 disc1 (ftp-archive.freebsd.org)", "content": "iso", "size": 590147584,
        "sha256": "826f63026bebed694c3d09eb6bf67cf7ecd0afaf9bff0f5dac43137987068f3d",
        "lab": "other-os/freebsd4.11/4.11-RELEASE-i386-disc1-gnome.iso"},
    "freebsd-4.11-i386-isp-packages.iso": {
        "title": "FreeBSD 4.11 packages for the retro net's ISP (made from the release's package tree)",
        "content": "iso", "size": 42975232,
        "sha256": "ecfb3aa5cbd10676910b0eb2043b07526ced36140fa08a1b02172c7ca970b0cc",
        "lab": "other-os/freebsd4.11/freebsd-4.11-i386-isp-packages.iso"},
})

# A PC of the time with drivers in 4.11's GENERIC kernel: i440fx, a SCSI disk on qemu-server's `lsi`
# (53C895A, sym(4); the IDE disk works by PIO only, scenarios/_freebsd4.py), an i82557B NIC (fxp(4)),
# std VGA, no USB tablet, no balloon. KVM works, and is what it was tested with.
X86_FREEBSD4 = {"ostype": "other", "machine": "pc", "cpu": "pentium3", "memory": 256, "balloon": 0, "tablet": 0,
                "vga": "std", "scsihw": "lsi", "net0": "i82557b", "serial0": "socket", "boot": "order=ide2;scsi0"}
FREEBSD4_SKIP = "its media are not in the lab's ISO directory yet, and it has not run through PVE"

TARGETS["freebsd411"] = {
    "title": "FreeBSD 4.11 i386, base system (i440fx, LSI SCSI disk, i82557B, console on COM1)",
    "status": "automated",
    "method": "unattended",  # sysinstall's scripted mode, install.cfg on a floppy
    "profile": dict(X86_FREEBSD4),
    "disk": {"bus": "scsi0", "size": 4, "label": None},
    "media": [{"name": "4.11-RELEASE-i386-disc1-gnome.iso", "drive": "ide2"}],
    "install": {"scenario": "freebsd4-install.py", "vars": {}, "timeout": 2400,
                "answers": {"format": "sysinstall4", "drive": "floppy0"}},
    "firstboot": {"scenario": "freebsd4-firstboot.py", "vars": {}, "timeout": 900},
    "check": {"scenario": "freebsd4-boot-disk.py", "vars": {"IDLE_BELOW": "25"}, "timeout": 900,
              "commands": "uname -a; cat /etc/wsh-lab-target; df -k; ifconfig fxp0; netstat -rn -f inet"},
    "boot": "scsi0",
    "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
    "hostname": "freebsd411",
    "nic": "fxp0",
    "network": "fxp0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
    "net_modes": ["static"],
    "matrix_skip": FREEBSD4_SKIP,
    "minutes": 4,
}

# The ISP: the same install, then the packages disc and isp-setup in the first boot. Its console is the
# screen; COM1 and COM2 are the dial-in lines (`wsh-retronet answer <vmid> 5570 --serial serial0,serial1`)
TARGETS["freebsd411-isp"] = {
    **TARGETS["freebsd411"],
    "title": "FreeBSD 4.11 i386 as the dial-in ISP of the retro net (two lines on COM1 and COM2)",
    "profile": {**X86_FREEBSD4, "serial1": "socket"},
    "media": [{"name": "4.11-RELEASE-i386-disc1-gnome.iso", "drive": "ide2"},
              {"name": "freebsd-4.11-i386-isp-packages.iso", "drive": "ide2", "at": "firstboot"}],
    "firstboot": {"scenario": "freebsd4-firstboot.py", "vars": {"ISP": "yes"}, "timeout": 1200},
    "check": {"scenario": "freebsd4-isp-check.py", "vars": {"IDLE_BELOW": "25"}, "timeout": 900,
              "commands": "cat /etc/wsh-lab-target"},
    "login": {"user": "root", "console": "VGA (noVNC console of VM <vmid>); serial0 and serial1 are the dial-in lines"},
    "hostname": "isp",
    "net_default": {"ip": "192.168.99.70", "gateway": "192.168.99.1"},  # the gateway's default subnet
    "network": "fxp0: the ISP on the retro net, 192.168.99.70/24 with the gateway 192.168.99.1 unless"
               " --ip/--netmask/--gateway; its callers get the next two addresses (/etc/isp.conf, isp-setup)",
    "minutes": 6,  # in the lab: install 75 s, first boot 173 s, check 100 s
}
