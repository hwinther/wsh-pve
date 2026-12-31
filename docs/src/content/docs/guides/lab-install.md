---
title: Lab install targets
description: One command on a Proxmox VE node that creates a VM with a tested profile and installs a guest OS into it unattended, ending with known login details
---

An **install target** is a guest the sparc lab can install by itself: a tested VM profile (machine,
firmware, memory, display, disk and NIC), the install media it needs under expected file names, how
the installer is driven, and the login the finished VM has. One command on a PVE node creates the VM,
installs the guest, sets a known root password, ejects the media and leaves an installed VM that is
powered off, with its login details in the VM's notes.

:::caution[Publicly known passwords]
The targets' root password (`wshlab` unless you pass `--root-password`) is written in this public
documentation, in the repository and in each VM's notes. These are throwaway lab VMs: don't reuse a
real password, and change the password before a VM is reachable from anywhere untrusted. The tool
enables no network service beyond what the guest's installer enables by default (Solaris 2.6 runs
telnet and the r-services from inetd; Solaris 10 keeps its installer's default "remote services
enabled", which includes telnet; root logins are allowed on the console only).
:::

## Targets

| Target | What | Profile | Media (on `local:iso/`) | Login | Time |
| --- | --- | --- | --- | --- | --- |
| `sol26-ss5` | Solaris 2.6 5/98, End User | SS-5, OpenBIOS, 256 MB, serial console (`serial0`), Sun-labelled disk on `scsi3` (3G, or 9G with `--disk-size 9G`), lance | `solaris_2.6_598_sparc.iso` | `root` / `wshlab` | ~12 min |
| `sol21-ss10` | Solaris 2.1, End User Cluster (suninstall's Standalone Quick Install) | as `sol22-ss10`; needs `pve-qemu-kvm` 11.1.3-2+wsh29 or later | `solaris2_1_sparc.iso` | `root` / `wshlab` | ~11 min |
| `sol22-ss10` | Solaris 2.2, End User (Quick Install) | SS-10, OpenBIOS, 256 MB, one CPU, serial console, Sun-labelled 3G disk on `scsi3`, lance; the CD answers as a disk (`cd_as_disk=1`); needs `pve-qemu-kvm` 11.1.3-2+wsh22 or later | `Solaris_2.2.img` | `root` / `wshlab` | ~9 min |
| `sol23-ss5` | Solaris 2.3 Edition II, End User (Quick Install) | SS-5, OpenBIOS, 256 MB, otherwise as `sol22-ss10` (also needs +wsh22) | `Solaris2.3Edition-II.iso` | `root` / `wshlab` | ~10 min |
| `sol23-ss20` | Solaris 2.3 Edition II, End User (Quick Install) | SS-20, OpenBIOS, 512 MB, one CPU, otherwise as `sol23-ss5` | `Solaris2.3Edition-II.iso` | `root` / `wshlab` | ~9 min |
| `sol24-ss5` | Solaris 2.4 HW 3/95, End User | as `sol23-ss5` | `solaris_2.4_sparc.iso` | `root` / `wshlab` | ~8 min |
| `sol24-ss20` | Solaris 2.4 HW 3/95, End User | as `sol23-ss20` | `solaris_2.4_sparc.iso` | `root` / `wshlab` | ~8 min |
| `sol251-ss5` | Solaris 2.5.1 11/97, End User | SS-5, `ss5.bin` (Sun PROM), 256 MB, serial console, Sun-labelled 3G disk on `scsi3`, lance; the CD answers as a disk (`cd_as_disk=1`) | `solaris_2.5.1_1197.iso` | `root` / `wshlab` | ~45 min |
| `sol251-ss20` | Solaris 2.5.1 11/97, End User | SS-20, OpenBIOS, 512 MB, one CPU, serial console, Sun-labelled 3G disk on `scsi3`, lance; the CD answers as a disk (`cd_as_disk=1`) | `solaris_2.5.1_1197.iso` | `root` / `wshlab` | ~47 min |
| `sol21-ss600mp-prom` | Solaris 2.1, End User Cluster, as `sol21-ss10` | SS-600MP, `ss600mp.bin` (Sun PROM), 256 MB, one CPU, serial console, Sun-labelled 3G disk on `scsi3`, lance; the CD answers as a disk (`cd_as_disk=1`); see "The SPARCserver 600MP" below | `solaris2_1_sparc.iso` | `root` / `wshlab` | ~11 min |
| `sol22-ss600mp-prom` | Solaris 2.2, End User, as `sol22-ss10` | as `sol21-ss600mp-prom` | `Solaris_2.2.img` | `root` / `wshlab` | ~9 min |
| `sol23-ss600mp-prom` | Solaris 2.3 Edition II, End User, as `sol23-ss5` | as `sol21-ss600mp-prom` | `Solaris2.3Edition-II.iso` | `root` / `wshlab` | ~9 min |
| `sol24-ss600mp-prom` | Solaris 2.4 HW 3/95, End User, as `sol24-ss5` | as `sol21-ss600mp-prom` | `solaris_2.4_sparc.iso` | `root` / `wshlab` | ~9 min |
| `sol25-ss600mp-prom` | Solaris 2.5 HW 1/96, End User, as `sol25-ss5` | as `sol21-ss600mp-prom` | `solaris2.5_sparc.iso` | `root` / `wshlab` | ~9 min |
| `sol251-ss600mp-prom` | Solaris 2.5.1 11/97, End User, as `sol251-ss5` | as `sol21-ss600mp-prom` | `solaris_2.5.1_1197.iso` | `root` / `wshlab` | ~37 min |
| `sol25-ss5` | Solaris 2.5 HW 1/96, End User | SS-5, OpenBIOS, 256 MB, serial console, Sun-labelled 3G disk on `scsi3`, lance; the CD answers as a disk (`cd_as_disk=1`) | `solaris2.5_sparc.iso` | `root` / `wshlab` | ~9 min |
| `sol25-ss20` | Solaris 2.5 HW 1/96, End User | SS-20, OpenBIOS, 512 MB, one CPU, otherwise as `sol25-ss5` | `solaris2.5_sparc.iso` | `root` / `wshlab` | ~9 min |
| `sol26-ss20` | Solaris 2.6 5/98, End User | SS-20, OpenBIOS, 512 MB, one CPU, otherwise as above | `solaris_2.6_598_sparc.iso` | `root` / `wshlab` | ~12 min |
| `sol26-ss10` | Solaris 2.6 5/98, End User | SS-10, OpenBIOS, 512 MB, one CPU, serial console, Sun-labelled 3G disk on `scsi3`, lance | `solaris_2.6_598_sparc.iso` | `root` / `wshlab` | ~16 min |
| `sol7-ss5` | Solaris 7 3/99, End User | as `sol26-ss5` (3G disk, or 9G with `--disk-size 9G`) | `Sol7.399InstallationSparc.iso` | `root` / `wshlab` | ~11 min |
| `sol7-ss20` | Solaris 7 3/99, End User | as `sol26-ss20` (3G disk, or 9G with `--disk-size 9G`) | `Sol7.399InstallationSparc.iso` | `root` / `wshlab` | ~10 min |
| `sol7-ss10` | Solaris 7 3/99, End User | as `sol26-ss10` | `Sol7.399InstallationSparc.iso` | `root` / `wshlab` | ~12 min |
| `sol8-ss20` | Solaris 8 1/01, Entire Group, installed by Web Start from three CDs (swapped by the install) | SS-20, OpenBIOS, 512 MB, one CPU, 9G disk | `sun-solaris-8-0101-installation-sparc.iso`, `sun-solaris-8-0101-software-cd1-sparc.iso`, `sun-solaris-8-0101-software-cd2-sparc.iso` | `root` / `wshlab` | ~30 min |
| `sol9-ss20` | Solaris 9, End User, Web Start from the DVD | as `sol8-ss20` | `SOL_9_SPARC_DVD.iso` | `root` / `wshlab` | ~27 min |
| `sol8-ss5` | Solaris 8 2/02, Entire Group, installed by Web Start from three CDs (swapped by the install) | SS-5, OpenBIOS, 256 MB, 9G disk, otherwise as `sol26-ss5` | `Sol8.0202.Sparc.iso`, `Sol8.0202.Sparc-Software_1of2.iso`, `Sol8.0202.Sparc-Software_2of2.iso` | `root` / `wshlab` | ~37 min |
| `sol8-ss5-prom` | Solaris 8 2/02, Entire Group, as `sol8-ss5` | SS-5, `ss5.bin` (Sun PROM), 256 MB, 9G disk, otherwise as `sol8-ss5` | as `sol8-ss5` | `root` / `wshlab` | ~47 min |
| `sol9-ss5` | Solaris 9 9/05, End User, Web Start from the DVD | as `sol8-ss5` | `solaris-2.9-sparc.iso` | `root` / `wshlab` | ~30 min |
| `sol10-sun4u` | Solaris 10 1/13, the default software group | sparc64 (sun4u), OpenBIOS, 1024 MB, serial console, a blank 16 GiB disk on `ide0`, the DVD on `ide2`, `sunhme`; needs `pve-qemu-kvm` 11.1.3-2+wsh13 or later | `sol-10-u11-ga-sparc-dvd.iso` | `root` / `wshlab` | ~110 min |
| `sol10-sun4v-ldom` | Solaris 10 1/13, the default software group | sparc64 `sun4v-ldom` (a logical domain), `openbios-sun4v`, 2 CPUs, 2048 MB, serial console (the hypervisor console), a blank 16 GiB virtual disk on `scsi0`, the DVD as a virtual disk on `scsi1`, `vnet`; needs `pve-qemu-kvm` with `wsh/0325` and a `qemu-server` that leaves the ejected (empty) CD-ROM off the command line (wsh-pve#798) | `sol-10-u11-ga-sparc-dvd.iso` | `root` / `wshlab` | ~50 min |
| `sol9-sun4u` | Solaris 9 9/05, End User (64-bit), Web Start from the DVD | sparc64 (sun4u), OpenBIOS, 1024 MB, serial console, a blank 8 GiB disk on `ide0`, the DVD on `ide2`, `sunhme`; needs `pve-qemu-kvm` 11.1.3-2+wsh25 or later (OpenBIOS patches 0024 and 0025) | `solaris-2.9-sparc.iso` | `root` / `wshlab` | ~70 min |
| `sol9-ultra2` | as `sol9-sun4u` | Sun Ultra 2 (`ultra2`), Sun's OpenBoot 3.25 (`ultra2-obp-3.25.bin`), 1024 MB, serial console, a Sun-labelled 9G disk on `scsi0`, the DVD on `scsi6`, `sunhme` | `solaris-2.9-sparc.iso` | `root` / `wshlab` | ~38 min |
| `sol8-sun4u` | Solaris 8 2/02, End User (64-bit), Web Start from the Installation CD and Software 1 of 2 (swapped by the install) | as `sol9-sun4u`; needs `pve-qemu-kvm` 11.1.3-2+wsh23 or later (OpenBIOS patch 0024) | `Sol8.0202.Sparc.iso`, `Sol8.0202.Sparc-Software_1of2.iso` | `root` / `wshlab` | ~55 min |
| `sol7-sun4u` | Solaris 7 3/99, End User (64-bit), suninstall from the Installation CD | sparc64 (sun4u), OpenBIOS, 2048 MB, serial console, a Sun-labelled 3G disk on `ide0`, the CD on `ide2`, `sunhme`; needs `pve-qemu-kvm` 11.1.3-2+wsh23 or later (OpenBIOS patch 0024) | `Sol7.399InstallationSparc.iso` | `root` / `wshlab` | ~25 min |
| `sol26-sun4u` | Solaris 2.6 5/98, End User, suninstall from the CD | as `sol7-sun4u` with 1024 MB; needs pve-qemu-kvm 11.1.3-4+wsh15 or later (OpenBIOS patches 0036-0039) | `solaris_2.6_598_sparc.iso` | `root` / `wshlab` | ~28 min |
| `sol251-sun4u` | Solaris 2.5.1 11/97, End User, suninstall from the CD | as `sol26-sun4u` (static address only) | `solaris_2.5.1_1197.iso` | `root` / `wshlab` | ~67 min |
| `tribblix-m34-sun4u` | Tribblix m34 for SPARC (illumos), the base system on a ZFS root | sparc64 (sun4u), OpenBIOS, 2048 MB, serial console, a blank 8 GiB disk on `ide0`, the live CD on `ide2`, `sunhme`; needs pve-qemu-kvm 11.1.3-2+wsh20 or later (OpenBIOS patches 0016 and 0017, QEMU `wsh/0036`) | `tribblix-sparc-0m34.iso` | `root` / `wshlab` | ~4.3 h |
| `debian13-sun4u` | Debian 13 (debian-ports sparc64, sid) with the SSH server | sparc64 (sun4u), OpenBIOS, 1024 MB, serial console, a blank 8 GiB disk on `ide0`, the netinst on `ide2` (the answer CD on `ide3` while it installs), `sunhme`; needs pve-qemu-kvm 11.1.3-4+wsh4 or later and `--gateway`/`--dns` that reach deb.debian.org (or `--apt-proxy`) | `debian-13.0.0-sparc64-NETINST-1-2026-06-11.iso` | `root` / `wshlab` | ~3 h |
| `debian13-ultra2` | as `debian13-sun4u` | Sun Ultra 2 (`ultra2`), Sun's OpenBoot 3.25 (`ultra2-obp-3.25.bin`), 1024 MB, serial console, a blank 8 GiB disk on `scsi0`, the netinst on `scsi6` (the answer CD on `scsi8` while it installs), `sunhme`; needs `--gateway`/`--dns` that reach deb.debian.org (or `--apt-proxy`) | `debian-13.0.0-sparc64-NETINST-1-2026-06-11.iso` | `root` / `wshlab` | ~52 min |
| `sunos414-ss5` | SunOS 4.1.4 (Solaris 1.1.2), Programmer, suninstall's Quick install | SS-5, OpenBIOS, 256 MB (64 MB during the install), serial console, 3 GiB disk on `scsi3` (SUN2.9G label, `/usr` slice cut to 1 GB), lance | `sunos414-cd.iso` (made from the CD's raw BIN, see "Media") | `root` / `wshlab` | ~6 min |
| `sunos413u1b-ss5` | SunOS 4.1.3_U1B (Solaris 1.1.1B), Programmer, suninstall's Quick install | as `sunos414-ss5` | `sunos_4.1.3U1B.iso` | `root` / `wshlab` | ~6 min |
| `sunos413u1b-ss20` | SunOS 4.1.3_U1B (Solaris 1.1.1B), Programmer, suninstall's Quick install | SS-20, OpenBIOS, 512 MB (64 MB during the install), one CPU, otherwise as `sunos414-ss5` | `sunos_4.1.3U1B.iso` | `root` / `wshlab` | ~6 min |
| `sunos413-ss10` | SunOS 4.1.3 (Solaris 1.1), Programmer, suninstall's Quick install | SS-10, OpenBIOS, 256 MB (64 MB during the install), one CPU, otherwise as `sunos414-ss5`; needs `pve-qemu-kvm` 11.1.3-2+wsh31 or later | `Solaris_1.1.img` | `root` / `wshlab` | ~6 min |
| `msdos622` | MS-DOS 6.22 from the three Setup floppies | i440fx, SeaBIOS, Pentium, TCG, 32 MB, std VGA, 1 GiB IDE disk, ne2k_pci (unused), floppy first in the boot order; idle driver `WSHIDLE.COM` | `msdos622-disk1.img` ... `-disk3.img` (on `local:floppy/`) | none (no password; VGA console) | ~8 min |
| `freedos14` | FreeDOS 1.4, Floppy Edition, base install | as `msdos622` | `freedos14-boot.img`, `freedos14-disk1.img` ... `-disk6.img` (on `local:floppy/`) | none (VGA console) | ~11 min |
| `wfw311` | Windows for Workgroups 3.11 on MS-DOS 6.22: `msdos622`, then Windows' batch setup (`SETUP /H`) from the eight disks copied to `C:\WININST`; VGA 640x480x16, PS/2 mouse, no network (see the [DOS guide](/guides/dos/#windows-3x)) | as `msdos622` | `msdos622-disk1.img` ... `-disk3.img`, `wfw311-disk1.img` ... `-disk8.img` (on `local:floppy/`) | none (VGA console; `WIN` starts Windows) | ~18 min |
| `win31` | Windows 3.1 on MS-DOS 6.22, as `wfw311` from its six disks | as `msdos622` | `msdos622-disk1.img` ... `-disk3.img`, `win31-disk1.img` ... `-disk6.img` (on `local:floppy/`) | none (VGA console; `WIN` starts Windows) | ~15 min |
| `msdos500a` | MS-DOS 5.00a from its three 720 KB Setup floppies (SETUP without the Shell on startup), with FreeDOS's CD-ROM drivers (see the [DOS guide](/guides/dos/#ms-dos-500a-331-and-71)) | as `msdos622`, plus an empty CD drive on `ide2` | `msdos500a-disk1.img` ... `-disk3.img`, `freedos14-cdrom.img` (made from the FreeDOS disks, see "Media") (on `local:floppy/`) | none (VGA console) | ~7 min |
| `msdos331` | MS-DOS 3.31 by hand from its one bootable disk (FDISK, `FORMAT C: /S`, the disk copied to `C:\DOS`), with FreeDOS's CD-ROM drivers and HimemX | as `msdos622` with a 0.5 GiB disk (3.31's FAT16 limit is 512 MB), plus an empty CD drive on `ide2` | `msdos331-disk1.img`, `freedos14-cdrom.img` (on `local:floppy/`) | none (VGA console) | ~7 min |
| `msdos400` | MS-DOS 4.00 built from Microsoft's MIT-licensed source, by hand from its floppy (FDISK, `FORMAT C: /S`, the floppy copied to `C:\DOS`), with FreeDOS's CD-ROM drivers and HimemX (see the [DOS guide](/guides/dos/#ms-dos-400-from-microsofts-source)) | as `msdos622`, plus an empty CD drive on `ide2` | `msdos400-disk1.img` (built from the source, see "Media"), `freedos14-cdrom.img` (on `local:floppy/`) | none (VGA console) | ~7 min |
| `msdos71` | MS-DOS 7.1 (Windows 98 SE's DOS, 7.10.1999) from its CD with its own setup: FAT32, its IDE CD-ROM driver and MSCDEX | as `msdos622` with a 4 GiB disk (one FAT32 partition), the CD on `ide2`, `boot: order=ide2;ide0` while installing | `msdos71-cd.iso` (on `local:iso/`) | none (VGA console) | ~7 min |
| `reactos0416` | ReactOS 0.4.16, unattended from its CD (the open-source NT 5.2 workalike; see the [ReactOS guide](/guides/reactos/)) | i440fx, SeaBIOS, `qemu64`, TCG, 1024 MB, `ostype: wxp` with `tdf: 0` (no `-rtc driftfix=slew`), std VGA (1024x768x32), 4 GiB IDE disk, the CD on `ide2`, `rtl8139` (DHCP by ReactOS), `serial0` for the logon report; `--root-password`, `--hostname` and `--user` are refused (the answer file on the CD sets them) | `reactos0416-wshlab.iso` (made from `ReactOS-0.4.16-i386.iso`, see "Media") | `Administrator` / `wshlab`, logs on by itself (VGA console) | ~17 min |
| `openbsd80-sun4u` | OpenBSD 8.0, all sets but X11 (base, comp, man, game), ntpd off | sun4u, OpenBIOS, 512 MB, serial console, 8 GiB blank disk on `ide0`, CD on `ide2`, sunhme; needs `pve-qemu-kvm` 11.1.3-2+wsh22 or later (OpenBIOS patch 0023) | `install80.iso` | `root` / `wshlab` | ~19 min |
| `freebsd411` | FreeBSD 4.11 i386 (the last 4.x), base system, manual pages and crypto | i440fx, SeaBIOS, `pentium3`, KVM, 256 MB, console on `serial0`, 4 GiB blank disk on `scsi0` with `scsihw: lsi` (the IDE disk works by PIO only, very slowly), CD on `ide2`, `i82557b` (`fxp0`); the media storage needs `floppy` content for the answer floppy | `4.11-RELEASE-i386-disc1-gnome.iso` | `root` / `wshlab` | ~4 min in the lab |
| `freebsd411-isp` | The same as the retro net's dial-in ISP ([Retro net](/guides/retronet/)): two lines on COM1 and COM2, PPP, mail, web, news, FTP, a proxy and chat | as `freebsd411`, with `serial1`; the console is the screen | the same, and `freebsd-4.11-i386-isp-packages.iso` | `root` / `wshlab`; the ISP's users `alice` / `alice-isp`, `bob` / `bob-isp` | ~6 min in the lab |
| `freebsd124-sun4u` | FreeBSD 12.4 (the last release with sparc64), kernel and base | sun4u, OpenBIOS, 512 MB, serial console, 8 GiB blank disk on `ide0`, CD on `ide2`, sunhme; needs OpenBIOS patches 0032 and 0033 (not in a package yet: reboot and power-off) | `FreeBSD-12.4-RELEASE-sparc64-disc1.iso` | `root` / `wshlab` | ~16 min |
| `openbsd59-ss5` | OpenBSD 5.9 (the last release for 32-bit sparc), all sets but X11 (base, comp, man, game), checked against the release's signature by the installer, ntpd off | SS-5, OpenBIOS, 256 MB, serial console (needed: with a framebuffer the kernel panics), 8 GiB blank disk on `scsi3`, the boot CD on `scsi6`, the sets CD on `scsi5`, lance (`le0`) | `cd59.iso`, `openbsd59-sparc-sets.iso` (made on the node, below) | `root` / `wshlab` | ~10 min |
| `openbsd59-ss20` | as `openbsd59-ss5` | SS-20, OpenBIOS, 512 MB, one CPU (OpenBSD/sparc has no multiprocessor kernel), otherwise as `openbsd59-ss5` | `cd59.iso`, `openbsd59-sparc-sets.iso` | `root` / `wshlab` | ~10 min |
| `netbsd111-sparc64` | NetBSD 11.1, without X11 | sun4u, OpenBIOS, 512 MB, serial console, 8 GiB blank disk on `ide0`, CD on `ide2`, sunhme | `NetBSD-11.1-sparc64.iso` | `root` / `wshlab` | ~11 min |
| `netbsd111-ultra2` | NetBSD 11.1, without X11 | Sun Ultra 2 (`ultra2`), Sun's OpenBoot 3.25 (`ultra2-obp-3.25.bin`), 512 MB, serial console, 8 GiB blank disk on `scsi0`, CD on `scsi6`, sunhme | `NetBSD-11.1-sparc64.iso` | `root` / `wshlab` | ~10 min |
| `netbsd111-sparc` | NetBSD 11.1, Minimal | SS-5, OpenBIOS, 256 MB, serial console, 3 GiB blank disk on `scsi3`, lance | `NetBSD-11.1-sparc.iso` | `root` / `wshlab` | ~7 min |
| `netbsd111-sparc-ss20` | NetBSD 11.1, Minimal | SS-20, OpenBIOS, 512 MB, one CPU, otherwise as `netbsd111-sparc` | `NetBSD-11.1-sparc.iso` | `root` / `wshlab` | ~7 min |
| `netbsd93-sparc64` | NetBSD 9.3, without X11 | as `netbsd111-sparc64` | `NetBSD-9.3-sparc64.iso` | `root` / `wshlab` | ~18 min |
| `netbsd93-sparc` | NetBSD 9.3, Minimal | as `netbsd111-sparc` (SS-5) | `NetBSD-9.3-sparc.iso` | `root` / `wshlab` | ~7 min |
| `netbsd93-sparc-ss20` | NetBSD 9.3, Minimal | as `netbsd111-sparc-ss20` (SS-20, one CPU) | `NetBSD-9.3-sparc.iso` | `root` / `wshlab` | ~6 min |
| `redhat62-ss5` | Red Hat Linux 6.2, Base, installed by kickstart | SS-5, OpenBIOS, 256 MB, serial console, Sun-labelled 3G disk on `scsi3`, lance (`eth0`); an answer CD on `scsi5` during the install only | `redhat-6.2-sparc.iso` | `root` / `wshlab` | ~6 min |
| `redhat62-ss20` | Red Hat Linux 6.2, Base, installed by kickstart | SS-20, OpenBIOS, 512 MB, one CPU, otherwise as `redhat62-ss5` | `redhat-6.2-sparc.iso` | `root` / `wshlab` | ~5 min |
| `debian40-ss5` | Debian GNU/Linux 4.0 (etch), the base system, installed by preseed from the netinst CD and `archive.debian.org`; needs `pve-qemu-kvm` 11.1.3-2+wsh20 or later (the ESP fix `wsh/0038`) | SS-5, OpenBIOS, 256 MB, serial console, Sun-labelled 3G disk on `scsi3`, lance (`eth0`); an answer CD on `scsi5` during the install only; `--gateway` and `--dns` required | `debian-40r9-sparc-netinst.iso` | `root` / `wshlab` | ~22-26 min |
| `debian40-ss20` | as `debian40-ss5` | SS-20, OpenBIOS, 512 MB, one CPU, otherwise as `debian40-ss5` | `debian-40r9-sparc-netinst.iso` | `root` / `wshlab` | ~17-21 min |
| `debian7-sun4u` | Debian GNU/Linux 7.11 (wheezy), the base system (required and important packages, 182 in all) with the OpenSSH server, installed by preseed from CD 1 (nothing fetched) | sparc64 (sun4u), OpenBIOS, 512 MB, serial console, a blank 8 GiB disk on `ide0`, CD 1 on `ide2`, `sunhme` (`eth0`); an answer CD on `ide3` during the install only | `debian-7.11.0-sparc-CD-1.iso` | `root` / `wshlab` | ~69 min |

The DOS targets are driven on the VGA text screen (read exactly from the text buffer), swap the
floppies when the installer asks, write a known `CONFIG.SYS`/`AUTOEXEC.BAT` (MS-DOS: HIMEM, `DOS=HIGH`,
no SMARTDRV) and the marker `C:\WSHLAB.TXT`; `--keyboard no` adds `KEYB NO`. The [DOS
guide](/guides/dos/) has the VM settings and what DOS gets of the first megabyte.

`wsh-lab targets` also lists catalogue entries that don't install yet, each with what blocks it.
`nextstep33-ss5` and `openstep42-ss5` (NeXTSTEP 3.3 and OPENSTEP 4.2 on an SS-5 with `ss5.bin` and the
TCX) wait for framebuffer scenarios: their installs run on the TCX with the keyboard and mouse,
not on the serial console. Their profiles set `machine: SS-5,esp-irq-latency=500` (the [SCSI
interrupt delay](/guides/sparc/#scsi-interrupt-delay-esp-irq-latency), in pve-qemu-kvm
11.1.3-2+wsh24 and qemu-server 9.2.19+wsh2 and later); without it their installers hang on the disk.
`sunos412-ss600mp` (SunOS 4.1.2 on the SPARCserver 600MP, one CPU) installs like the other SunOS 4
targets; it needs `pve-qemu-kvm` 11.1.3-3+wsh13 or later and a qemu-server and pve-manager with the
[SS-600MP profile](/guides/sparc/#supported-sparc32-profiles).
`sunos412-ss600mp-prom` is the same install under Sun's own 600MP PROM (`bios: ss600mp.bin`): the
same CD, disk, answers and login, 256 MB in every phase (the PROM's self test loops with less) and no
`args`. QEMU gives the PROM a configuration with `auto-boot?` false, so each start stops at `ok` on
the serial console: the install types `boot cdrom` there, the PROM boots the miniroot from its reboot
string by itself, and the first boot and the check type `boot disk`. It needs a `pve-qemu-kvm` with
pve-qemu patches up to `wsh/0188`, a qemu-server with `ss600mp.bin` in the SS-600MP profile and the
PROM image in `/usr/share/kvm/` on the node, where `pve-qemu-kvm` from this repository puts it (see
[The SPARCserver 600MP](/guides/sparc/#the-sparcserver-600mp)); about 6.5 minutes through PVE.
**Solaris on the SPARCserver 600MP** (`sol21-ss600mp-prom` to `sol251-ss600mp-prom`): Solaris 2.1,
2.2, 2.3, 2.4, 2.5 and 2.5.1 install under the same PROM, each with the install of its SS-5 or SS-10
target unchanged (the CD as a disk, the same screens and answers, End User), 256 MB and one CPU. At
`ok` the install types `boot cdrom` and the first boot and the check `boot disk`, as for 4.1.2. They
need a `pve-qemu-kvm` with pve-qemu patches up to `wsh/0190` (without it every release hangs right
after the kernel's `clock gained ... days` warning), besides the qemu-server profile and the PROM
image above. Solaris 2.6 and later don't run on this machine under any firmware: their kernel halts
after its banner with `This hardware platform is not supported by this release of Solaris.` 2.1, 2.2
and 2.3 reboot instead of powering off at the end of the first boot and the check; the PROM then
stops in the boot program's `Enter filename` question, where the tool stops the VM.

An SS-5 install doesn't boot on SS-10/SS-20 (the device paths differ), so each machine has its own
target. Solaris 8 and 9 install on both: the SS-5 targets use the later updates (8 2/02, 9 9/05),
whose Web Start the install answers too; the SS-5 takes about as long as the SS-20 with 256 MB.
Solaris 9 is the last release for sun4m (Solaris 10 dropped it); its installer and installed 32-bit
kernel run on the emulated SS-5 and SS-20. During the Solaris 8 and 9 installs the VM has
`args: -prom-env auto-boot?=false` (Web Start reboots with a boot string that OpenBIOS ignores, so
the install stops at the firmware prompt and boots the right slice itself); the install removes it
again, the finished VM has no `args`. `sol8-ss5-prom` is the same install under the Sun PROM
(`bios: ss5.bin`), which needs no `args`: the PROM boots the mini-root from Web Start's boot string
by itself, and after the install it stops at `ok`, where the tool stops the VM.

All Solaris targets end with the host name of the target (`sol26-ss5`, `sol8-ss20`, ...), `le0` at 10.0.2.15/24
(static; no name service, no default route) unless the network options say otherwise (see
"Network": static or DHCP, VLAN, netmask, router, DNS), the time zone MET, and a marker file `/etc/wsh-lab-target` with the target, the install time and the media's
checksums. The Solaris 7, 8 and 9 targets take a static address only for now (`--ip dhcp` was
tested with 2.6, not with them, so `lab.py install` refuses it).

`sol10-sun4u` runs Solaris 10's text installer on the serial console with a static address on
`hme0` (host name `sol10-sun4u`, no DHCP: `--ip dhcp` is refused), the time zone the installer
lists first (Africa/Algiers), auto-layout (`/` 6.6 GB, swap 1 GB, the rest `/export/home`) and the
root password from `--root-password`. At its reboot at the end the tool stops the VM (at the
firmware's banner; with an `openbios-sparc64` before patch 0030 the reboot doesn't come back,
`prom_reboot: reboot call returned!`, and the tool stops it there), ejects the DVD and boots the
disk. In the installed guest `reboot` and `init 6` restart the VM with patch 0030; before it, stop
and start the VM instead.
Once in six DVD boots the kernel panicked before the installer's first question (a trap in the
firmware); the tool then runs the install once more, since nothing is on the disk yet.
With pve-qemu-kvm before `wsh/0034` every sun4u guest has the MAC address 52:54:00:12:34:56
whatever `net0` says, so two of them on one network clash; with it the guest uses `net0`'s address
(the [sparc guide](/guides/sparc/#solaris-10)).

`sol9-sun4u` and `sol8-sun4u` are the Web Start installs of `sol9-ss5` and `sol8-ss5` on sun4u: the
same answers on the serial console (static address on `hme0`, no name service, time zone MET, the root
password from `--root-password`), End User with 64-bit support, auto-layout on `c0t0d0`. As for
Solaris 10, the tool stops the VM at the reboot after the install (at the firmware's banner, or at
`0 >` after `prom_reboot: reboot call returned!` with an `openbios-sparc64` before patch 0030) and
boots the disk. Solaris 8's Installation CD copies a mini-root to the disk and reboots into it; the
firmware resets and stops at its prompt (`args: -prom-env auto-boot?=false` during the install
only, as for the sun4m Solaris 8 targets), where the tool boots the mini-root's slice. Before patch
0030 the tool power-cycles the VM through PVE there (the reboot returned, and a firmware reset kept
the old memory contents). The first boot of an installed Solaris 9 panics in the
floppy driver with an `openbios-sparc64` without patch 0025 (OpenBIOS's floppy node, which QEMU's
sun4u can't back); `pve-qemu-kvm` 11.1.3-2+wsh25 and later have it. `reboot` and `init 6` in these
guests need patch 0030; before it, stop and start the VM.

The three `*-ultra2` targets install on the [Sun Ultra 2](/guides/sparc/#the-sun-ultra-2). They need its PROM on
the node: upgrade `pve-qemu-kvm` from this repository, whose newer versions have it, or install your own copy
(`wsh-sun-proms install --source <your PROM source> ultra2-obp-3.25.bin`). Without it the install stops
before it creates the VM. Shut the guests down from inside: they don't answer `qm shutdown`.

`sol7-sun4u` runs the interactive installer of Solaris 2.6 and 7 (suninstall) on sun4u with the
sun4m targets' answers: a static address on `hme0`, no name service, time zone MET, End User with
the 64-bit support it selects on sun4u, auto-layout on `c0t0d0`. suninstall lists only labelled disks, so
the IDE disk gets the Sun label of the 3G template, as the sun4m targets' SCSI disks do. The VM has
2048 MB: with 1024 the installer's kernel panicked twice as the package copy began. The CD's boot
prints IDE timeouts and `Interrupt not seen after set_features` (the installed system once); they
cost a few minutes and nothing else. At the end the tool halts the installer at the firmware prompt
and stops the VM there, as for the other sun4u targets.

`sol26-sun4u` and `sol251-sun4u` do the same with the 2.6 5/98 and 2.5.1 11/97 CDs (Ultra 5/10 media)
and 1024 MB; both kernels are 32-bit. They need `pve-qemu-kvm` 11.1.3-4+wsh15 or later (OpenBIOS
patches 0036-0039): with older firmware 2.6 stops at the root mount from the CD and 2.5.1 before its
banner, and the installed systems don't boot. 2.5.1 has no DHCP client, and its install runs the CD's Maintenance Update as on
sun4m.

`tribblix-m34-sun4u` boots Tribblix's live CD (it imports its service descriptions on every boot,
so its login prompt takes 45-70 minutes), answers the keyboard question with US-English, logs in
as root and runs the CD's own installer (`live_install.sh -G`: a ZFS root pool on the whole disk)
with the network down, so the result doesn't depend on the internet (with a network the installer
fetches some packages from pkgs.tribblix.org; without one it skips those few, see the sparc lab's
README). The first boot sets root's password, writes the marker, sets a static address with `ipadm`,
the default route, DNS and the optional user, and locks the live CD's `jack` account that the
installer copies along. Before the install the scenario caps ZFS's I/O aggregation at 128 KB
(`set zfs:zfs_vdev_aggregation_limit = 0x20000` in `/etc/system`, copied to the installed system):
illumos ZFS joins I/Os up to 1 MB, the IDE disk driver refuses anything over 128 KB, ZFS retries
the parts, and without the cap the fault manager counted those retries and marked the disk
DEGRADED (no data errors). Most of the time goes to the SMF import:
through PVE the install took 141 minutes (the live CD's login after 61), the first boot 89 (its
login after 70: it imports the 99 service descriptions again) and `--check` 26. Only that first
boot from the disk imports them: later boots come to `console login:` in 12-14 minutes (two
measured, 736 and 817 s), and `init 5` takes another 6-11. Before pve-qemu `wsh/0036` the guest's
clock stopped in about one of three long runs (a race in QEMU, see the sparc guide). Like Solaris
10, don't `reboot` it: stop and start the VM.

**SunOS 4.1.4** (`sunos414-ss5`) copies the CD's miniroot to the swap slice, reboots into it and
runs `suninstall`'s Quick install (Programmer: everything but the full set; `/` 95 MB, swap 190 MB,
`/usr` 1 GB, the rest of the disk unused, since SunOS 4 file systems stop at 2 GB). The first boot
answers sys-config: the host name (`sunos414`), time zone GMT, the static address, no NIS, the root
password and the optional user. It differs from the Solaris targets in a few ways:

- The CD's install kernel stops QEMU with 256 MB (`qemu: fatal: Trap 0x29 (Data Access Error)` in the
  node's journal, and the VM is off), so the VM has 64 MB during the install and the target's 256 MB
  afterwards. Like Solaris 8 and 9 it has `args: -prom-env auto-boot?=false` during the install
  only: OpenBIOS drops the boot string of the miniroot's reboot, so the install boots it by path.
- Network: a static address only (SunOS 4.1.4 has no DHCP client), with `--netmask` and
  `--gateway`. `--dns` and `--domain` are refused: its C library resolves host names through
  `/etc/hosts` or NIS, not DNS. The address goes into `/etc/hostname.le0` and `/etc/hosts`
  (sys-config), the netmask into `/etc/netmasks`, the router into `/etc/defaultrouter`.
- `--user NAME` is made by sys-config: uid 1001, group `staff`, `csh`, home `/home/<host>/NAME`.
- Root's shell is `csh`; the console is the serial port (`qm terminal`).
- The disk has one size, so there is no `--disk-size`, and no `--data-disk`.

The NetBSD targets are installed by sysinst on the serial console (the sparc CD first runs a
small "microroot" that loads the installer from the CD), on a blank disk (sysinst writes its own
label). The first boot sets root's password, writes the marker `/etc/wsh-lab-target` and
`/etc/myname`, and sets up the network in NetBSD's own files: `/etc/ifconfig.hme0` (sparc64) or
`/etc/ifconfig.le0` (sparc) and `defaultroute=` in `/etc/rc.conf` for a static address,
`dhcpcd=YES` for DHCP (the host name stays the target's), `/etc/resolv.conf` for `--dns`. sshd is
off and nothing listens on the network (sysinst's defaults). Two things to know about sparc64: with
pve-qemu-kvm before `wsh/0034` every sparc64 VM has the same system MAC address (52:54:00:12:34:56,
whatever `net0` says), so put only one of them on a network segment (with it, `net0`'s address);
and without pve-qemu `wsh/0042` NetBSD/sparc64 keeps a host core at 100% for as long as it
runs (see the SPARC guide, "Idle on sun4u"). If a `halt -p` during the install never powers the VM off (seen once on
sparc64), the tool breaks into NetBSD's kernel debugger after 5 minutes, records its state in the
evidence and powers off from there.

The NetBSD 9.3 targets (`netbsd93-*`) have the 11.1 targets' profiles and answers. Where 9.3's
sysinst differs: after the sets it asks neither for root's password nor about entropy, and goes
straight to its configuration menu, where root's password is an item that stays empty until the
first boot sets it.

**Red Hat Linux 6.2** (`redhat62-ss5`, `redhat62-ss20`) installs unattended with kickstart, the
installer's own answer file: the tool writes a small CD with `ks.cfg` (made from your network
options, nothing secret on it) to the media storage as `wsh-lab-answers-<vmid>.iso`, puts it into
`scsi5` for the install, and removes the drive and the file afterwards, whether the install passed
or not. Only SILO's three screens, which 6.2's kickstart doesn't answer on SPARC, are typed on the
serial console. The disk gets `/boot` (32 MB) first, then `/` and 128 MB swap: SILO's first stage
can't load its second stage from far into the disk on these machines. The installed system has the
Base package group plus `ping`, the time zone MET, the console on the serial port (`ttyS0`) and
`eth0` with a static address (`--ip`, `--netmask`, `--gateway`, `--dns`, `--domain`; `--ip dhcp` is
refused, not tested yet); the first boot sets root's password, the host name
(`/etc/sysconfig/network`, `/etc/hosts`), the router and DNS, writes the marker
`/etc/wsh-lab-target` and adds the optional `--user` (home under `/home`). The only network
service is sendmail on port 25 (on every address; Base has no inetd), as the installer sets it up;
it is a 2000-era system with its known holes, so keep it off untrusted networks
(`chkconfig sendmail off` turns sendmail off). `poweroff` in the guest powers the VM off.

**Debian GNU/Linux 4.0 "etch"** (`debian40-ss5`, `debian40-ss20`), the last Debian release for
these machines, installs unattended from the netinst CD with a preseed file, debian-installer's own
answer file. The tool writes a small CD with the preseed file and a loader script (made from your
options, nothing secret on it) as `wsh-lab-answers-<vmid>.iso`, puts it into `scsi5` for the
install and removes it afterwards; the only thing typed is one boot line at SILO's prompt, which
makes the installer read that CD before its first question. The installer then fetches the base
system and the kernel from `archive.debian.org`, so the guest needs a way out: give `--gateway` and
`--dns` that reach the internet (the address defaults to 10.0.2.15/24 as for the other targets),
and optionally `--apt-proxy URL` for an HTTP proxy such as an apt-cacher-ng
(`--apt-proxy http://aptcache.example:3142`, or the `WSH_LAB_APT_PROXY` environment variable; the
installed system's apt keeps using it, from `/etc/apt/apt.conf`). A proxy given by address on the
guest's own network (`--apt-proxy http://10.0.2.2:3142` with the default address) replaces
`--gateway` and `--dns`: the installer hands the proxy whole URLs, so the guest needs no router and
no name server, and can be kept on a network where that proxy is the only way out (see Network). etch's archive signing keys
expired years ago, so the install runs with debian-installer's `allow_unauthenticated` (the
packages come from the archive without a signature check; the installed system's `apt-get` then
works as usual). The disk (blank,
3 GiB) gets `/boot` (64 MB) first, then `/` and swap; the system is the base system with the console
on `ttyS0`, `eth0` with the static address, the time zone UTC, no security updates (etch's are
gone). The first boot sets root's password, writes the marker and adds the optional `--user` (home
under `/home`). These targets need `pve-qemu-kvm` 11.1.3-2+wsh20 or later, which has the ESP fix
`wsh/0038` (Linux 2.6.18's SCSI driver takes the disk offline without it).

**Debian GNU/Linux 7 "wheezy"** (`debian7-sun4u`), the last official Debian release for sparc
(32-bit programs on a 64-bit Linux 3.2 kernel, the SILO boot loader), installs the same way on the
sparc64 profile, but everything comes from CD 1: no router, name server or proxy is needed, and
`--apt-proxy` is refused. The answer CD goes into `ide3` for the install. The disk (blank, 8 GiB)
gets `/boot` (128 MB) first, then `/` and swap; the system is the base system (no "standard system utilities" task) with the OpenSSH
server (on port 22, password logins allowed: change root's password before you put it on a real
network), the console on `ttyS0`, `eth0` with the static address, no package sources (the CD's line
in `/etc/apt/sources.list` is commented out; wheezy's packages are on `archive.debian.org`, whose
signing keys have expired). `poweroff` in the guest powers the VM off. `reboot` works too, but with
packages before pve-qemu patch `wsh/0112` the firmware takes about 5 minutes to come back.

**Solaris 2.4 and 2.5.1** (`sol24-ss5`, `sol24-ss20`, `sol251-ss5`) boot their installer only
from a CD that answers as a disk: the CD-ROM drive has `cd_as_disk=1` (`scsi6:
local:iso/<cd>.iso,media=cdrom,cd_as_disk=1`; needs qemu-server with that option). 2.5.1's VM has
the SPARCstation 5 PROM (`bios: ss5.bin`, part of the package's optional Sun PROM extra); 2.4 runs
under OpenBIOS with the OpenBIOS patches 0019-0022 (`pve-qemu-kvm` 11.1.3-2+wsh22 or later; before,
only under a Sun PROM, and the 2.4 target had `ss5.bin`). The
CD also shows up in the installer's disk list as `c0t6d0`; the install selects only `c0t3d0`. After
the install the CD is ejected as for every target (`none`, an empty CD-ROM drive). Both take a
static address only (no DHCP client before 2.6). 2.4 shows a year after 1999 as 19xx in its date
screen and refuses it; the install types the 4-digit year there. 2.4's auto-layout makes small
slices (`/` 25 MB, `/usr` 108 MB, swap 130 MB, the rest of the disk `/export/home`), and it has no
`hostname` command. 2.5.1's install ends with its Maintenance Update, which takes most of its time.
On the SS-20 (`sol251-ss20`) 2.5.1 needs no Sun PROM: OpenBIOS boots its CD (as a disk) and the
installed system.

**The SS-10** has its own Solaris 2.6 and 7 targets (`sol26-ss10`, `sol7-ss10`): the SS-20's
install unchanged, on QEMU's SS-10 with OpenBIOS, one CPU and 512 MB. Like the SS-5 and SS-20
targets they take the 3G disk; a static address only (DHCP was tested on the SS-5 and SS-20 only).

**Solaris 2.2, 2.3 and 2.5** need the same CD-as-disk drive. 2.3 Edition II (`sol23-ss5`,
`sol23-ss20`, the first release for the SS-5; the SS-20 needs 2.3 or later) runs under OpenBIOS
with the patches 0019-0022, like 2.4 (`pve-qemu-kvm` 11.1.3-2+wsh22 or later; with an older package
OpenBIOS stops right after the boot block, `Unhandled Exception 0x00000009`; until then the 2.3 and
2.4 targets had the Sun PROMs `ss5.bin` and `ss20_v2.25_rom`, and a VM of your own with them still
installs those releases).
Its installer asks one question per screen and installs with Quick Install (End User; `/` 17 MB,
swap 512 MB, `/opt` 9 MB, `/usr` 120 MB, the rest `/export/home`), then reboots by itself. Its
first boot asks for the root password on its own screen, and the first login may insist on a new
password: the install types the same one. 2.3 shows the year as 19xx like 2.4 (typed over), keeps
its clock in 1970 after a reboot, and its `init 5` reboots instead of powering off (OpenBIOS
starts again and boots the disk; stop the VM after `rebooting...`). **Solaris 2.2** (`sol22-ss10`)
runs only on the SS-10 of QEMU's machines (its only supported sun4m machine; under the SS-20 PROM
its kernel panics) and installs exactly like 2.3 (the same one-question screens and Quick Install).
Its CD image is `Solaris_2.2.img`, a plain 2048-byte-sector image with an `.img` name, which PVE's
ISO storage accepts as it is. **Solaris 2.1** (`sol21-ss10`), the first sun4m release, also runs
only on the SS-10: the same sysidtool screens as 2.2, then 2.1's own suninstall menus (Standalone
Quick Install, the End-User Cluster on `c0t3d0`), and it reboots by itself. It needs `pve-qemu-kvm`
11.1.3-2+wsh29 or later: with an older package QEMU itself stops right after the kernel's device
configuration (`Trap 0x21 (Instruction Access Error) while interrupts disabled`). At boot 2.1 leaves
`/opt` and `/export/home` unmounted (`mount /opt` by hand works), and it has no `hostname` command.
2.5 (HW 1/96; `sol25-ss5`, `sol25-ss20`) boots under OpenBIOS on both
machines and installs like 2.6, without 2.5.1's Maintenance Update. Static address only for all of
them. Now and then a CD boot of Solaris 2.2-2.6 hangs after the kernel banner, before the
installer's first question (seen once, 2.3 on the SS-20; QEMU's emulated SCSI controller is the
suspect): when no first question comes within 5 minutes, the tool boots the CD once more, since
nothing is on the disk yet.

**More CPUs on the SS-20 for 2.3 and 2.4.** The targets install with one CPU. Afterwards the VM
can have 2 or 4 (`qm set <vmid> --cores 4`; the SS-20 profile with OpenBIOS allows up to 4): 2.3 and
2.4 boot with every CPU on-line (`psrinfo`), share a parallel load across all of them, and stayed up
through 10 minutes of CPU and disk load on 4 CPUs (lab runs through PVE, 2026-11-19). Idle CPUs
don't keep the host busy (4 CPUs at the login prompt: 5% of a host core). Not on the SS-5 (one CPU)
and not with a Sun PROM (`ss20_v2.25_rom` starts one CPU only).

**FreeBSD 12.4** (`freebsd124-sun4u`) boots disc1 to bsdinstall, takes its Shell and runs bsdinstall's
own unattended mode (`bsdinstall script`): the automatic layout on `ada0` (VTOC8, `/` 7.6 GB, swap
410 MB), the kernel and base sets from the CD, the host name and the static address on `hme0`, sshd
on. The first boot sets root's password, the marker and the network (`--ip dhcp` gives
`ifconfig_hme0="DHCP"`; otherwise the address, `--gateway` as `defaultrouter`, `--dns`/`--domain` in
`/etc/resolv.conf`) and the optional user (group `wheel`). Root's shell is csh. Reboot and power-off
need OpenBIOS patches 0032 and 0033, which no published package has yet; until then the weekly
install matrix skips the target (`matrix_skip`).

**FreeBSD 4.11** (`freebsd411`, `freebsd411-isp`) boots disc1 with the console moved to COM1 at the
loader's prompt, and sysinstall reads its answers (`install.cfg`) from a floppy made on the node, the
only medium its Load Config takes: the whole disk, `/` 256 MB, swap 256 MB, `/var` 512 MB, the rest
`/usr`. The first boot sets root's password, the marker, the network and `apm(4)` for the power-off;
the ISP's also installs the packages and the ISP's setup, and moves the console to the screen, since
COM1 and COM2 become dial-in lines. FreeBSD 4.11 has no ACPI: `qm shutdown` does nothing, use
`shutdown -p now` in the guest. Both targets were installed and checked through Proxmox VE
(2026-12-26, about 5 and 6 minutes), and the weekly install matrix has them.

**OpenBSD 8.0** (`openbsd80-sun4u`) boots the install CD's `bsd.rd` and answers the installer's
questions on the serial console by what they ask, not by their order: the host name, `hme0` with the
static address (`--ip`, `--netmask`; no IPv6), root's password, sshd on (root logins over ssh off),
no user, the auto layout on `wd0` (`/` 1 GB, swap 256 MB, `/usr` 3 GB, `/home` 2 GB), the sets
from the CD without X11, the time zone UTC. Before the first boot the install turns **ntpd off**
(`ntpd_flags=NO` in `/etc/rc.conf.local`, what `rcctl disable ntpd` writes): with a network that
reaches NTP servers, the disk timed out (`wd0: timeout`) in 5 of 6 boots after ntpd started slewing
the clock (see the [sparc guide](/guides/sparc/#sparc64-sun4u)); turn it on again only if you want to
try that out. The disk can also time out without ntpd: through PVE once in five installs the CD
stopped answering while the sets were extracted (the tool notices 5 minutes of silence after the
`cd0: timeout` messages and runs the install once more), and one of several heavy disk boots hung
after `wd0: timeout` (stop and start the VM). The cause is being looked into (QEMU's sun4u interrupt
path, see the roadmap). The first boot writes the marker, `/etc/myname`, the network files
(`/etc/hostname.hme0`, `/etc/mygate` for `--gateway`, `/etc/resolv.conf` for `--dns`/`--domain`, the
address in `/etc/hosts`) and the optional `--user` (group `wheel`, `ksh`, home under `/home`), and
powers off with `halt -p`. Static address only (`--ip dhcp` is refused: not tested through the tool;
the lab's own runs got a DHCP address with `inet autoconf` in `/etc/hostname.hme0`). The first boot
takes about 5 minutes (key generation, the library relink); every boot relinks the kernel in the
background, and a `halt -p` before that ends says `reorder_kernel: failed` (harmless: the old
kernel stays). It needs `pve-qemu-kvm` 11.1.3-2+wsh22 or later: with older OpenBIOS the installed
kernel stops right after the loader (`Unhandled Exception 0x30`). Like the other sun4u targets, it
keeps a host core busy while it runs unless the package has the sun4u idle halt (pve-qemu `wsh/0042`).

**OpenBSD 5.9** (`openbsd59-ss5`, `openbsd59-ss20`) boots `cd59.iso`'s installer and answers it the
same way as 8.0 (5.9 words some questions differently): `le0` with the static address, root's
password, sshd on (root logins over ssh off), no user, the auto layout on `sd0` (on 8 GiB: `/` 111
MB, swap 480 MB, `/tmp`, `/var`, `/usr` 932 MB, `/usr/X11R6`, `/usr/local` 2.1 GB, `/usr/src`,
`/usr/obj`, `/home` 1.3 GB), the sets from the sets CD (`cd0`) with the installer's check of
`SHA256.sig` (the install fails without "Signature Verified"), time zone UTC, ntpd off before the
first boot (as for 8.0). The first boot (about 5 minutes: it generates the host keys) writes the
marker, `/etc/myname`, `/etc/hostname.le0`, `/etc/mygate`, `/etc/resolv.conf`, the address in
`/etc/hosts` and the optional `--user`, and powers off with `halt -p`. Static address only. The VM
keeps `vga: serial0`: with `cg3` or `tcx` QEMU adds the Sun keyboard, and OpenBSD 5.9's kernel
panics while it configures the devices ("crazy interrupts"). More CPUs on the SS-20 boot but stay
unused.

**SunOS 4.1.3_U1B** (`sunos413u1b-ss5`, `sunos413u1b-ss20`; Solaris 1.1.1B, the first SunOS 4 for
the SS-5 and SS-20) installs exactly like 4.1.4: the same miniroot, `suninstall` and sys-config
screens, the same disk layout, network options and refusals, 64 MB during the install. Its CD is a
plain image (no conversion). Sun lists the kernel patch 101508 for the SS-5's microSPARC-II; the CD's
kernel and the installed one run without it on QEMU's SS-5. Host name `sunos413`.

**SunOS 4.1.3** (`sunos413-ss10`; Solaris 1.1, the first SunOS 4 for the SS-10) runs only on the
SS-10 of QEMU's machines and installs exactly like 4.1.4 too, from its own CD (`Solaris_1.1.img`, a
plain image with 2048-byte sectors and an `.img` name, which PVE's ISO storage accepts as it is). It
needs `pve-qemu-kvm` 11.1.3-2+wsh31 or later: with an older package the CD's kernel panics after
`SUNW,fdtwo0` (`BAD TRAP: cpu=0 type=29`), in its probe for VME controllers, which the SS-10
doesn't have. Host name `sunos413`.

## Media

The media must be on the node's storage (`local` by default, content type ISO image) under these
names, and they must be the tested media: `lab.py install` checks the size and the sha256 and refuses
anything else unless `--allow-untested-media`. Nothing is downloaded by the install; Sun and Oracle
software is never part of this project.

| File name | Size (bytes) | sha256 |
| --- | --- | --- |
| `Solaris2.3Edition-II.iso` | 426979328 | `e1c85daa46da28704bf21cb0e5bb71471c78516da6550a8230ed89a1f61d1d8f` |
| `Solaris_2.2.img` | 388608000 | `276af9322e3f311b8bd8e4a567feb47ccc771cf9fd98a02aac61db749cbdafd8` |
| `solaris2.5_sparc.iso` | 378101760 | `33f7b716af2354725c510b54e9e5f1bf7962352302137604e7c3570941b22259` |
| `sunos_4.1.3U1B.iso` | 335851520 | `37bbb203e0e4267bb0977aa9237e777bdda840b03cb5a6044cf777bfe8ebb202` |
| `Solaris_1.1.img` | 325693440 | `66e076811d8a72554363f3a8831bbd648e0853272f9baab04912d0c30f41c5f1` |
| `solaris_2.4_sparc.iso` | 455819264 | `c23fe150a9963e5dacbfc988fa700c5f2c7506d36ad0b40910e77444709d1fa4` |
| `solaris_2.5.1_1197.iso` | 452157440 | `18da51043271d0aa69d6fc098b84156673ef4f0728dace4a9e679f79d70d2422` |
| `solaris_2.6_598_sparc.iso` | 565862400 | `17351669cb91a89562ed6bb23345879c4d18bd019a85085ad53f777e7b7a6b14` |
| `Sol7.399InstallationSparc.iso` | 588800000 | `3fe59c14307b924d40033f0f3a362c4384b4738a5a365a2f319d96883610c35d` |
| `sun-solaris-8-0101-installation-sparc.iso` | 584232960 | `d01915baa0503ad21fd9b99e0684e1231200ca3295e84f60a1bf310a956d51d4` |
| `sun-solaris-8-0101-software-cd1-sparc.iso` | 578023424 | `d50e437d82c96a906833fca182f813035d766b1645491eb06b221826ef9f39c8` |
| `sun-solaris-8-0101-software-cd2-sparc.iso` | 214757376 | `1b6fafd007673f924dc40103b3d2c565342b287d6ff8ad53ac07e1b4b73b44d4` |
| `SOL_9_SPARC_DVD.iso` | 3368878080 | `feb49d1fa21227a1493b5b4a083b2ca12e60577ccd84e4a22b5d3b86fd209911` |
| `sol-10-u11-ga-sparc-dvd.iso` | 2314731520 | `b1df86b976282145fd317d9def4efc27d7d64589f5542184a3e781c0787cf02b` |
| `sunos414-cd.iso` (made from the BIN below) | 329297920 | `7b9b092a63bf5dde9f09eea25614c6da58e5c065758a8c24b96be1574bcaa0c8` |
| `NetBSD-11.1-sparc64.iso` | 694026240 | `a782b26be57325c8419fdb02030ea4e686a6ccf097baad2dae0a1a0c39e96f4e` |
| `NetBSD-11.1-sparc.iso` | 367329280 | `4a8985ecf7d21dad66c34c184d1535a9f901ee4ccc4d962c37558545b63b4636` |
| `NetBSD-9.3-sparc64.iso` | 366673920 | `0db1b0bcde6c718d3f97fcade7d7dc31c030ab696d989ca45b431b8ac4d78a29` |
| `NetBSD-9.3-sparc.iso` | 270991360 | `cc60918c249c7382b418c7a7da8040298ccef201d65087de12f0ed49629fa91e` |
| `redhat-6.2-sparc.iso` | 623771648 | `74bdc6de56d3120f05372232cd4dae313d015e62be4b359672d9f8edca300987` |
| `debian-40r9-sparc-netinst.iso` | 146124800 | `91aeb8639d53252215c99b69fa07ef1ae0e2bafec1c3c77fdfb9094327dd3afd` |
| `debian-7.11.0-sparc-CD-1.iso` | 679512064 | `1a895390dd946ac11060ee057c785f8d37bb6293bc60405782de8a782d40db8e` |
| `install80.iso` (OpenBSD 8.0 sparc64) | 467599360 | `b8a80e5a10424ef32863d28dac7ae343666adfcfe0bbdfb4fc0230c130a560cb` |
| `4.11-RELEASE-i386-disc1-gnome.iso` (FreeBSD 4.11 i386) | 590147584 | `826f63026bebed694c3d09eb6bf67cf7ecd0afaf9bff0f5dac43137987068f3d` |
| `freebsd-4.11-i386-isp-packages.iso` (made from the 4.11 release's package tree, not an official disc) | 42975232 | `ecfb3aa5cbd10676910b0eb2043b07526ced36140fa08a1b02172c7ca970b0cc` |
| `FreeBSD-12.4-RELEASE-sparc64-disc1.iso` | 640942080 | `72abeb51bae9680b8354a623fcddadf98c67ae706c15f7e80054e1ba7764aaa9` |
| `cd59.iso` (OpenBSD 5.9 sparc) | 4048896 | `34fb9b618b8d36bd7425e4505f1604f1bd23e1795b41bb19dc2cb9958fccc330` |
| `openbsd59-sparc-sets.iso` (made from the 5.9 release's files, below) | 116387840 | `d1bd7d02404299396b57c3ed39e4c1fc928d9c1743e6702e10c11dcd05d8c6af` |
| `ReactOS-0.4.16-i386.iso` (the release CD) | 406847488 | `6f15ca6e1edf5527b8489958d16c54f0da0e7948c305d7c89e74687c6cbf6855` |
| `reactos0416-wshlab.iso` (made from it, below) | 406847488 | `215ac517acc28a0b2c99292a88311fa0efdb3ab682471bd431cc1e77cd3de559` |

The NetBSD CDs are freely redistributable: download them from
`https://cdn.netbsd.org/pub/NetBSD/NetBSD-11.1/images/` (the release's `SHA512` file has their
SHA512 checksums); 9.3's are on the archive server,
`https://archive.netbsd.org/pub/NetBSD-archive/NetBSD-9.3/images/`. The Debian 4.0 netinst CD is freely redistributable too:
`https://cdimage.debian.org/mirror/cdimage/archive/4.0_r9/sparc/iso-cd/debian-40r9-sparc-netinst.iso`;
so is Debian 7.11's CD 1: `https://cdimage.debian.org/cdimage/archive/7.11.0/sparc/iso-cd/debian-7.11.0-sparc-CD-1.iso`
(`SHA256SUMS` next to it, signed by the Debian CD signing key).
So is OpenBSD's: `https://cdn.openbsd.org/pub/OpenBSD/8.0/sparc64/install80.iso` (its sha256 is in
the release's `SHA256` file there); 5.9 is on the official EU mirror, which keeps the old releases:
`https://ftp.eu.openbsd.org/pub/OpenBSD/5.9/sparc/` (`cd59.iso` and the files for the sets CD).
Upload a medium through the storage's **ISO
Images** tab, or copy it to `/var/lib/vz/template/iso/` on a directory storage.

**The SunOS 4.1.4 CD** circulates as a raw CD image (a "BIN": 2352-byte sectors, each with a 16-byte
sync and header before its 2048 bytes of data), here named `sunos_4.1.4_install.iso` (378178080
bytes, sha256 `6088d836cf582128cdd69661c4b62399fbd6f4db9b817188b2d1509cebbb5f48`). QEMU reads it
as data from byte 0, so it has to be cut to its 2048-byte data first. The tool does that and checks
both files:

```sh
wsh-lab media sunos414-ss5 --convert /path/to/sunos_4.1.4_install.iso   # into local:iso/sunos414-cd.iso
wsh-lab media sunos414-ss5 --convert /path/to/sunos_4.1.4_install.iso --storage nas-iso
```

It refuses a source of another size or checksum and writes `sunos414-cd.iso` only when the result
has the checksum in the table above. The same by hand, from the BIN, is
`python3 -c 'import sys; f=open(sys.argv[1],"rb"); o=open(sys.argv[2],"wb"); [o.write(s[16:2064]) for s in iter(lambda: f.read(2352), b"")]' sunos_4.1.4_install.iso sunos414-cd.iso`,
then `sha256sum sunos414-cd.iso`.

**The OpenBSD 5.9 sets CD.** OpenBSD/sparc 5.9 has no install CD with the sets, only `cd59.iso`,
which boots the installer. The targets give it the sets on a second CD that the tool makes on the
node from the release's files: put `bsd`, `bsd.rd`, `base59.tgz`, `comp59.tgz`, `man59.tgz`,
`game59.tgz`, `SHA256.sig` and `INSTALL.sparc` (from `https://ftp.eu.openbsd.org/pub/OpenBSD/5.9/sparc/`)
in one directory, then

```sh
wsh-lab media openbsd59-ss5 --convert /path/to/openbsd5.9   # into local:iso/openbsd59-sparc-sets.iso
```

It checks each file's size and sha256 (those in the release's signed `SHA256`) and writes
`openbsd59-sparc-sets.iso` only when the result has the checksum in the table above (the image is
the same on every node: no dates, sorted names). The same CD serves `openbsd59-ss20`. The installer
checks the sets again itself, against `SHA256.sig` with the release's key.

**The ReactOS CD.** ReactOS is GPL and freely redistributable: `ReactOS-0.4.16-iso.zip` from the
release `0.4.16-release` on `https://github.com/reactos/reactos/releases` has
`ReactOS-0.4.16-i386.iso`. The target installs from a copy of it with the lab's answer file in
`i386/unattend.inf` (the release's has `UnattendSetupEnabled = no`); the tool writes that copy and
checks both files:

```sh
wsh-lab media reactos0416 --convert /path/to/ReactOS-0.4.16-i386.iso   # into local:iso/reactos0416-wshlab.iso
```

Only the answer file changes, in the sectors it already has on the CD; the result has the checksum
in the table above. The answers (computer name `REACTOS`, Administrator password `wshlab`,
1024x768x32, US English) are in `e2e/sparc/answer_media.py` (`REACTOS_UNATTEND`).

The DOS targets' floppy images go on a storage with the **Floppy image** content type (no storage
has it until it is enabled: `pvesm set local --content iso,vztmpl,backup,floppy`, the whole list),
through its **Floppy Images** tab or into `template/floppy/`. `lab.py media` says when the storage
lacks the content type. The install attaches them read only. `wfw311` and `win31` take the
retail 3.5" 1.44 MB Setup disks of Windows for Workgroups 3.11 and Windows 3.1 (3.10.103) as raw
images, in the order of their disk numbers. `msdos500a` takes Microsoft's generic MS-DOS 5.00a set
of three 3.5" 720 KB disks, `msdos331` the one bootable 1.44 MB disk of MS-DOS 3.31, and `msdos71`
the MS-DOS 7.1 installation CD `dos71cd.iso` (on the ISO storage). Microsoft's floppies are never part of
this project; FreeDOS is freely redistributable (`FD14-FloppyEdition.zip`, the `144m/` images).

| File name | Size (bytes) | sha256 |
| --- | --- | --- |
| `msdos622-disk1.img` | 1474560 | `b88030401122d234ea6aafba3cfed7de2b7b1782700a67be5498edca6f9fec5d` |
| `msdos622-disk2.img` | 1474560 | `e1d48a415495a17d65316d5328a91d7df0910fb1e42b0b07e7dbf8a4b4df305a` |
| `msdos622-disk3.img` | 1474560 | `52a3b4e7f5973c38f2517dbb20426bf5c8bd62f202e84a85d3d7283401d5e63c` |
| `msdos622-supp.img` (Supplemental Disk, not used by the install) | 1474560 | `774ea0611b5602133f7719339294eb6936d1256bb534733ecdd9c9de47e57090` |
| `wfw311-disk1.img` | 1474560 | `e25b14977909417decc4f66552d0d9203e5e9fd7db218618045800689cd00b9a` |
| `wfw311-disk2.img` | 1474560 | `605ad983dd31ef67530932b73859d9dd66b7ff8c4b98e1a5b9b2969090e61260` |
| `wfw311-disk3.img` | 1474560 | `4cf217bd4d90c19810373ce220cb19ee179c47d65dd3381708be03f9c0fb3372` |
| `wfw311-disk4.img` | 1474560 | `99746e8858d100c8e7101f7b78f730cb96e235b10160f3c29d73c49bf843ab85` |
| `wfw311-disk5.img` | 1474560 | `89bf30cd8e3dbe0030f8765d7fabf2311169284b44e1b0c1e825a17b56e4d91a` |
| `wfw311-disk6.img` | 1474560 | `5b740ab651fba8326adc85162e144684de5419104d0e3f05e415badbde6b75c2` |
| `wfw311-disk7.img` | 1474560 | `68635c62f2664e9e53398a02305c22888a8d4ec720d05894d10b6b9a33f93fac` |
| `wfw311-disk8.img` | 1474560 | `454c5aa20389c02ce7f518923523e0579495f1672aa1d3fc755e37c03b117f9e` |
| `win31-disk1.img` | 1474560 | `86a56b7068993037ae950d0c81b29029b154e8c068c3f72f5e5e51a5833be8e2` |
| `win31-disk2.img` | 1474560 | `c8343fd2b8be589df1d3634cd73c7e6eb493e1009a7b58fdbaf856db113665c7` |
| `win31-disk3.img` | 1474560 | `1f5e2bd0d96d1aabd4e83690f208f4b0b637f029bf53c93f0823291fe1fb6f0f` |
| `win31-disk4.img` | 1474560 | `ba4f934f75b80d8e7652a077b49724db67c7daa5c529cc877cb91a32f99ae576` |
| `win31-disk5.img` | 1474560 | `4560f34f960b54bec30a4d8cd90c94fc4e6d1f45814c8659d1e5626afce9c8c3` |
| `win31-disk6.img` | 1474560 | `3747b2670dfbc5c5e91396853f372a1ffd6aa876e5af442518172bfb59a4ad15` |
| `msdos500a-disk1.img` (`DISK01.IMG`) | 737280 | `410ee98500c2f4a0061d1fc3581b1cb4b63f153719bf32cd228e992f9e4c50c7` |
| `msdos500a-disk2.img` | 737280 | `d6f1b8411f62d9d8beaf7dc9d1b5518b7391d8b751804a48bdcde4974d15321b` |
| `msdos500a-disk3.img` | 737280 | `92c1fa01d2618e46a192f83166d32fa37dabf544cd6255d0beada00952d0effd` |
| `msdos331-disk1.img` | 1474560 | `e78ad7cc47b84fa6fc00b576e46e6138b847c19d058229c53100bada92416f68` |
| `msdos71-cd.iso` (`dos71cd.iso`, on `local:iso/`) | 9455616 | `522ab8d624ee31f295d51a90a721eb5817c5255abd4e0fd5f352dc5c7f80adaa` |
| `freedos14-cdrom.img` (made from the FreeDOS disks, below) | 1474560 | `78ba1a1b3314e13b13aafa23a4bb4ea06cde6adb6962fa0cdd7607d579613afe` |
| `msdos400-disk1.img` (built from Microsoft's MS-DOS source, below) | 1474560 | `b1d5c18196e0a0e75ad40314c2845d66be938d7f39dba16a62e7aed44aeac645` |

The FreeDOS images (`freedos14-boot.img` = `x86BOOT.img`, `freedos14-diskN.img` = `x86DSK0N.img`)
and their checksums are in `e2e/sparc/targets_dos.py`. `freedos14-cdrom.img`, the CD-ROM driver
floppy of `msdos500a` and `msdos331` (FreeDOS's UDVD2, SHSUCDX and HimemX; the
[DOS guide](/guides/dos/#cd-rom-drivers)), is made from the six package disks, each checked first,
and comes out with the checksum above:

```sh
wsh-lab media msdos500a --convert /path/to/FD14-FloppyEdition/144m   # x86DSK01-06.img; into local:floppy/
```

`msdos400-disk1.img`, the install floppy of `msdos400`, is built from Microsoft's MS-DOS source
(MIT licence) under FreeDOS in QEMU on the node: put GitHub's archive of the pinned commit,
`MS-DOS-2d04cacc.tar.gz` (sha256 `a366c2528f1e3d33c85218bf02fb48cd8dd461ec36f36ca0917571c9e4231f96`),
beside the FreeDOS images (`x86BOOT.img` and `x86DSK01-06.img`). Each input is checked, and the
result must have the checksum above ([DOS guide](/guides/dos/#ms-dos-400-from-microsofts-source)):

```sh
cd /path/to/FD14-FloppyEdition/144m
curl -L -o MS-DOS-2d04cacc.tar.gz \
  https://codeload.github.com/microsoft/MS-DOS/tar.gz/2d04cacc5322951f187bb17e017c12920ac8ebe2
wsh-lab media msdos400 --convert .    # ~15 min of QEMU; into local:floppy/
```

The same floppy is published as an asset of the repository's `media` release, which is where CI takes
it from (the `MS-DOS 4.00` workflow; a weekly job there builds it from the source and compares). To
skip the build, download it and check the sha256 above:

```sh
curl -L -o /var/lib/vz/template/floppy/msdos400-disk1.img \
  https://github.com/hwinther/wsh-pve/releases/download/media/msdos400-disk1.img
sha256sum /var/lib/vz/template/floppy/msdos400-disk1.img
```

Check what a node has:

```sh
wsh-lab media                 # every target's media on storage local, with sha256
wsh-lab media sol26-ss5 --storage nas-iso
wsh-lab media --dir /path/to/isos --no-checksum
```

A medium is found on a storage by its file name first, and otherwise by its size and sha256 among
the storage's volumes of that content type (only volumes of the right size are read), so a renamed
upload or a link in a [mirror storage](/reference/mirror/) counts:
`mirror:iso/Solaris__2.6__solaris_2.6_598_sparc.iso` is `solaris_2.6_598_sparc.iso`
(`wsh-lab media sol26-ss5 --storage mirror`, `wsh-lab install sol26-ss5 --media-storage mirror ...`).
`--dir` looks up file names only.

### Media on a NAS: a mirror storage

Instead of copying the media to the node, link them from a NAS folder tree into a `dir` storage with
`wsh-lab mirror`; the folders end up in the link names (`Solaris__2.6__....iso`) and the web UI
shows them as folders. The [Mirror Storage Reference](/reference/mirror/) has the naming rules and
the caveats (the NAS mounted at the same path on every node, dangling links):

```sh
pvesm add dir mirror --path /srv/mirror --content iso,floppy
wsh-lab mirror sync /mnt/pve/nas/media --storage mirror [--prune] [--dry-run]
wsh-lab mirror link <file> --storage mirror [--root DIR | --as NAME]
wsh-lab mirror list --storage mirror
```

## Install the lab on a node

The lab runs as root on the node, where `qm`, `pvesh` and the VMs' sockets are. On a node that has
the [wsh-pve repository](/guides/setup/):

```sh
apt install wsh-lab
wsh-lab --version
```

`wsh-lab` is an optional package (`Architecture: all`): nothing else depends on it, it depends on
none of the patched packages (it works with whatever `qemu-server` is installed, which is where the
sparc profiles come from), and it pulls in only Debian's `python3-pyte`, `python3-pil` and
`fonts-dejavu-core`. It puts the lab in `/usr/share/wsh-lab/` and two commands in `/usr/bin`:
`wsh-lab` (`lab.py`: `install`, `targets`, `media`, `run`, `serve`, ...) and `wsh-lab-mcp` (the
lab's [MCP server](https://github.com/hwinther/wsh-pve/tree/main/e2e/sparc#mcp-server)). Recommended,
so apt installs it unless recommends are turned off: `tesseract-ocr`, which targets driven on a
framebuffer or a graphical screen need (`reactos0416`'s setup). Suggested, not installed by default:
`vpx-tools` (the framebuffer video in the evidence) and `python3-venv` (for `wsh-lab-mcp --setup`).
`apt purge wsh-lab` removes everything it installed, including the MCP server's venv; the evidence
of your installs in `/var/lib/wsh-lab/installs/` stays.

The package's version is `0.<N>+g<commit>`: `N` counts the commits that changed the lab, so a
newer lab always has a higher version, and the commit is the newest of them. It is built by the
`wsh-lab package` workflow from the repository at that commit and published with the other
packages.

**Without the package**, from a clone of the repository: either Debian's packages and the files
as they are,

```sh
apt install python3-pyte python3-pil fonts-dejavu-core
alias wsh-lab='python3 /path/to/wsh-pve/e2e/sparc/lab.py'
```

or, without new system packages, a venv made by [uv](https://docs.astral.sh/uv/) with the pinned,
hash-checked dependencies:

```sh
uv venv /opt/wsh-lab --python /usr/bin/python3
uv pip install --python /opt/wsh-lab/bin/python --require-hashes -r e2e/sparc/lab-requirements.txt
install -d /opt/wsh-lab/lab/scenarios
install -m 644 e2e/sparc/{lab,recording,install,targets,targets_dos,vgatext,sunlabel,disk_layout,answer_media,guest_scripts,mirror,wisp_vm}.py /opt/wsh-lab/lab/
install -m 644 e2e/sparc/scenarios/*.py /opt/wsh-lab/lab/scenarios/
alias wsh-lab='/opt/wsh-lab/bin/python /opt/wsh-lab/lab/lab.py'
```

Removing that is `rm -r /opt/wsh-lab`.

## Run it

```sh
wsh-lab targets                                 # the catalogue
wsh-lab install sol26-ss5 --vmid 120 --check    # ~12 min
```

Options: `--storage` (the VM's disk, `local`), `--media-storage` (`local`), `--bridge` (`vmbr0`),
`--vlan`, `--ip` (an address or `dhcp`), `--netmask`, `--gateway`, `--dns`, `--domain` (see "Network"),
`--name`, `--hostname`, `--disk-size` (`3G`, the default, or `9G`; Solaris 7 to 10 also any other size, like `100G`: see "Disk size"), `--layout` (the slices of a Solaris 2.6 to 10 install: see "Disk layout"), `--data-disk GIB`
(a second disk, mounted on `/data`, or `/usr/local` with `--data-mount /usr/local`; Solaris only),
`--post-install sun26gnu` or `wsh-sol-apps` and `--local-env` (Solaris 2.6 and 7: see "Packages under /usr/local"),
`--packages PKG[,PKG...]` (Solaris 2.6 and 7, and 8 on sun4u: see "Packages from the install CD"),
`--script FILE` and `--script-timeout` (the Unix targets: see "Your own scripts after the install"),
`--vga cg3` or `tcx` and `--dbus-display` (Solaris 2.6 and 7), `--vga ati` (Solaris 8 on sun4u; see "A
framebuffer after the install"), `--root-password`, `--user NAME` (and `--user-password`; a non-root
user with its home under `/export/home`; SunOS 4.1.4: `/home/<host>`; NetBSD, Red Hat and Debian: `/home`), `--apt-proxy URL` (Debian 4.0: an HTTP proxy for the packages the installer fetches; also
`WSH_LAB_APT_PROXY`), `--check` (boot once more, log in with the documented
password and check the marker), `--template` (convert the finished VM to a template),
`--keep-on-failure`, `--allow-untested-media`, `--timeout` (seconds the install phase may take) and
`--out` (the evidence directory; default `/var/lib/wsh-lab/installs/<target>-<vmid>-<time>`).

What it does:

1. Checks the media (name, size, sha256) and refuses a VMID that exists anywhere in the cluster:
   it never overwrites a VM.
2. Creates the VM through the API with the target's profile, a disk with a Sun label (the Solaris
   2.6 installer lists only labelled disks; the label is written by the tool, no template needed;
   Solaris 10 labels a blank disk itself) and the CD in its drive, tagged `wsh-lab`.
3. Starts it and answers the installer on the serial console (the lab's scenario for that release;
   Red Hat 6.2 and Debian 4.0 read most answers from the kickstart or preseed CD the tool adds for this step only).
   The install ends with `halt`, which powers the VM off (Solaris 8, 9 and 10 on sun4u: the tool
   stops the VM at the installer's reboot; Red Hat: when the install reboots).
4. Ejects the CD (the drive stays, empty) and sets the boot order to the disk.
5. Boots the installed system once: answers the first-boot questions with the root password, writes
   `/etc/wsh-lab-target`, adds the optional user, shuts down with `init 5`.
6. With `--post-install`, boots once more with the package CD in a drive of its own, adds the
   packages to the data disk (and with `--local-env` sets up `PATH` and the user's shell), shuts
   down and removes the drive (see "Packages under /usr/local"). With `--packages`, boots once more
   with the install CD back in its drive and adds those packages from it (see "Packages from the
   install CD"). With `--script`, boots once more and runs your scripts as root (see "Your own
   scripts after the install").
7. With `--check`, boots again, logs in as root with the password and checks the marker (and the
   packages).
8. With `--vga`, moves the console from the serial port to the framebuffer: one boot to prepare, the
   VM's display switched, a reconfigure boot that must end at dtlogin (see "A framebuffer after the
   install").
9. Writes the login, console, host name, network, marker and media into the VM's notes
   (description), optionally converts it to a template, and prints a summary.

While it runs the tool owns the VM's serial console: close `qm terminal` and the web console's
xterm.js first, they would get nothing. Measured in the PVE test container on the lab host
(TCG, two host cores for the container, one guest at a time, packages of 2026-11-16): `sol26-ss5`
took 11.8 minutes (install 407 s, first boot 182 s, check 105 s), `sol26-ss20` 12.1 minutes (413 s,
191 s, 105 s). Without `--check` it is two minutes less. `sol10-sun4u` (packages of 2026-11-17,
`pve-qemu-kvm` 11.1.3-2+wsh13): 108.5, 109.6 and 110.7 minutes in three runs that passed (install about 81 minutes, first boot about 19, check about 9; the first boot imports Solaris's service descriptions, and `init 5` takes 3 to 6 minutes).

### Keep the installed disk, boot it again later

A slow install only has to run once. With `--export DIR` (together with `--check`), the installed
VM's first disk is copied to `DIR/install-<target>.raw` when the check passes, with
`install-<target>.json` beside it (install date, minutes, package versions, profile, network, media
checksums). The previous copy is replaced only when the new one is complete. `boot-test` then makes
a new VM with the target's profile from a copy of that disk, boots it, logs in and checks the marker
(the same check as `--check`), and destroys the VM:

```sh
wsh-lab install tribblix-m34-sun4u --vmid 130 --check --export /mnt/os/disks   # ~4.3 h, once
wsh-lab boot-test tribblix-m34-sun4u --disk /mnt/os/disks/install-tribblix-m34-sun4u.raw --vmid 131
```

`--export` stores only the target's default install (it refuses `--root-password`, `--user`,
`--data-disk`, `--layout`, `--post-install`, `--packages`, `--script`, `--vga` and `--template`) and never replaces a file it didn't write itself.
`boot-test` takes `--storage`, `--bridge`, `--name`, `--out` and `--keep` (keep the VM, stopped).

## Disk size

The first disk comes in the sizes a target was tested with; `wsh-lab targets` lists them. Solaris 7 to 10
also take any other size ("Larger disks" below); on the other targets any other `--disk-size` is refused with
the tested ones named. Both named sizes are the lab's disk templates byte for
byte (the label and its backup copies), written by the tool, so no template is needed:

| `--disk-size` | Image | Label (as `format` names it) | Template |
| --- | --- | --- | --- | --- |
| `3G` (default) | 3 GiB | `SUN2.9G cyl 2734 alt 2 hd 21 sec 99` (2775 MB usable) | `sparc-SUN2.9G.raw.template.xz` |
| `9G` | 8 GiB | `QEmu8G cyl 16202 alt 2 hd 16 sec 60` (7594 MB usable) | `sparc-Qemu9G.raw.template.xz` |

Solaris 2.6's installer asks the same questions on both; its auto-layout puts `/` first (slice 0
from cylinder 0, where OpenBIOS boots it), then swap, `/usr`, and gives the rest to `/export/home`.
On a 9G disk (`sol26-ss5`, measured):

| Slice | Mount | Size | Used after the install |
| --- | --- | --- | --- | --- |
| 0 | `/` | 80 MB | 22 MB |
| 1 | swap | 148 MB | |
| 6 | `/usr` | 233 MB | 153 MB (57 MB free) |
| 7 | `/export/home` | 7175 MB | 7103 MB free |

On `sol26-ss20` (512 MB of memory) swap is 295 MB and `/export/home` 6973 MB. Solaris 7
(`sol7-ss5`, `sol7-ss20`, measured) lays out the 9G disk the same way: `/` 86 MB (24 MB used),
`/usr` 288 MB (187 MB used, 72 MB free), swap 148 MB on SS-5 and 295 MB on SS-20, `/export/home`
7112 MB on SS-5 and 6963 MB on SS-20; the install takes about a minute longer than on the 3G disk.
3G stays the default for Solaris 2.6 and 7 (End User fits it); Solaris 8 and 9 have only the 9G
disk. `/` and `/usr` are as small as on the 3G disk (auto-layout sizes them for the software, End User
System Support), so the extra space is all in `/export/home`. Software that installs under `/opt`
or `/usr` needs a layout of its own ("Disk layout" below) or a link into `/export/home`
(for example `/usr/local` as a link to `/export/home/local`), or a `--data-disk` mounted there.

### Larger disks

Solaris 7, 8, 9 and 10 take any whole number of GiB:

```sh
wsh-lab install sol9-ultra2 --vmid 120 --disk-size 100G --layout "/=rest,swap=2G" --check
wsh-lab install sol10-sun4v-ldom --vmid 121 --disk-size 100G
```

| Targets | Sizes |
| --- | --- |
| Solaris 7, 8 and 9 on SPARCstations, `sol9-ultra2`, `sol10-sun4v-ldom` | up to `1023G` |
| `sol8-sun4u`, `sol9-sun4u`, `sol10-sun4u` (IDE) | up to `127G` |
| `sol7-sun4u` (IDE) | up to `31G` |

The smallest is the target's default. These are the limits of the Solaris release and its disk driver, and a larger size is
refused. A size that nobody has tested installs with a note in the log. Without `--layout` the
installer puts the extra space on `/export/home`. On SPARCstations `/` must still end within the first 4 GB.

**Use a storage with thin disks**, so that the disk takes only what the guest writes: a directory storage,
LVM-thin, Ceph, or ZFS with **Thin provision** set on the storage. There a 100G disk takes about 2.5 GB on the host after
Solaris 9 and 6 GB after Solaris 10. About 1.5% of the disk is for the file system's inode tables, which
`newfs` writes when it is made. Plain LVM, ZFS without thin provisioning and a directory storage with
`preallocation=full` set the whole 100 GB aside: `wsh-lab` warns, or refuses if there isn't room, before it makes the VM. Keep an eye
on the storage afterwards: the guest can fill the disk to its full size, and space of files it deletes isn't given back.

### Disk layout

Without an option every install takes the layout its installer suggests. On Solaris 8 and 9 that is `/`
just big enough for the software (0.8 to 1.2 GB), 512 MB of swap and the rest on `/export/home`, too
tight for OpenCSW or a compiler. `--layout` sets the slices instead:

```sh
wsh-lab install sol9-ss5 --vmid 120 --layout "/=4G,swap=1G,/export/home=rest"
wsh-lab install sol9-sun4u --vmid 121 --layout single        # everything on / apart from swap
wsh-lab install sol8-ss5 --vmid 122 --layout "/=2G,/var=1G,/opt=rest"
```

- **Names:** `/` (always needed), `swap`, `/usr`, `/var`, `/opt`, `/usr/local`, `/export` and
  `/export/home`, at most six file systems and swap. A directory without a slice of its own is on the one
  above it: with `single`, `/export/home` is a directory on `/`.
- **Sizes** are in `G` or `M` (`4G`, `1.5G`, `512M`); the installer rounds them to whole cylinders. One entry
  can be `rest`. Without one, what is left of the disk stays unused.
- **Swap** without an entry has the size in the table. Solaris 8 makes the swap slice first and runs its installer
  from it, so there it needs a size (384 MB or more), not `rest`. It can be 2 GB at most on
  SPARCstations and with Solaris 2.6 and 7: they don't use more of the slice.
- **SPARCstations: `/` ends within the first 4 GB of the disk.** Solaris 9's installer refuses it otherwise, so
  the 9G disk can't have `single` there: use `"/=4G,/export/home=rest"`. On Solaris 8 the swap slice comes
  before `/` on the disk and counts too: `/` and swap have 4 GB together. `/usr`, `/opt` and the others can be anywhere.

| Target | swap without an entry | `/` with everything on it, at least |
| --- | --- | --- |
| Solaris 2.6 and 7 (`sol26-*`, `sol7-*`) | 256 MB | 257 MB |
| Solaris 8 (`sol8-*`) | 512 MB | 1249 MB |
| Solaris 9 (`sol9-*`) | 512 MB | 1137 MB |
| Solaris 10 (`sol10-*`) | 1024 MB | 5310 MB |

The layout is checked before a VM is made: the names, each size against what that release's installer
wants for it, the total against the disk. The sizes go into the installer's own menus, which check them
again before anything is copied. The VM's notes and `/etc/wsh-lab-target` have the layout, and `--check`
looks at each mount point and swap in the installed guest. Other targets refuse the option and name
those that take it. `--layout` can't be combined with `--export`.

### A second disk

`--data-disk GIB` (1-32) adds a second disk on `scsi4` (`c0t4d0` in Solaris; `ide1`, `c0t1d0`, on sun4u) after the install,
with a Sun label whose slice 0 is the whole disk; the first boot makes its device nodes, puts a UFS
on it and mounts it on `/data` from `/etc/vfstab`. The same by hand for a VM that exists (powered
off), as root on the node and then in the guest:

```sh
python3 /usr/share/wsh-lab/sunlabel.py data 4 /var/tmp/data.raw   # 4 GiB, labelled (no format needed)
qm set 120 --scsi4 local:0,import-from=/var/tmp/data.raw,format=raw && rm /var/tmp/data.raw
qm start 120
# in the guest:
drvconfig; disks                     # device nodes for the new target
newfs /dev/rdsk/c0t4d0s0             # answer y
mkdir /data
echo '/dev/dsk/c0t4d0s0 /dev/rdsk/c0t4d0s0 /data ufs 2 yes -' >> /etc/vfstab
mount /data
```

A blank disk (`qm set 120 --scsi4 local:4`) instead needs a label from `format` in the guest
(`format c0t4d0`, then `type`, `Other` and the geometry, then `label`), since 2.6 can't work out an
emulated disk's geometry by itself; the labelled image avoids that. `python3
/usr/share/wsh-lab/sunlabel.py disk 9G <image>` writes the install targets' 9G disk the same way, and
`disk 100G` one of any other size up to 1023G.

`--data-mount /usr/local` mounts the data disk on `/usr/local` instead (whatever was in `/usr/local`
is copied onto it first). `/data` stays the default; `--post-install` below picks `/usr/local` by
itself.

### Packages under /usr/local

On Solaris 2.6 and 7 (`sol26-ss5`, `sol26-ss20`, `sol7-ss5`, `sol7-ss20`), `--post-install sun26gnu` adds the SVR4 packages from the
owner's own CD image of free software for Solaris 2.6 (bash 4.1, coreutils, vim 7.3, wget, curl,
less, screen, sudo, rsync and the libraries they need: 34 packages, all under `/usr/local`) after the
first boot. That image, `sun26gnu.iso`, is a local medium: it is not published or downloaded, and
`wsh-lab media` doesn't list it; put it on the media storage under that name (it is checked by size
and sha256 like the install media) or leave the option out.

```sh
wsh-lab install sol26-ss20 --vmid 120 --data-disk 2 --post-install sun26gnu --local-env --user lab --check
```

- `--post-install sun26gnu` needs `--data-disk` (1 GiB or more), which is then mounted on `/usr/local`:
  `/usr` has about 70 MB free on the 3G and 9G layouts, too little for the packages (164 MB
  installed). The CD goes into a drive of its own (`scsi5`) for one more boot and is removed again,
  also when that boot fails. Every package is added with `pkgadd -n` and an admin file, so nothing
  asks; the console shows one line per package, pkgadd's output is in `/var/sadm/wsh-lab-sun26gnu.log`
  in the guest, and one package that fails fails the install.
- `--local-env` (only with `--post-install`) puts `/usr/local/bin` and `/usr/local/sbin` at the end
  of `PATH` (and `/usr/local/man` in `MANPATH`) in `/etc/profile` and the `--user` account's
  `.profile`, and makes bash that account's login shell. Root keeps `/sbin/sh`: in single-user mode
  only the root file system is mounted, and root must still be able to log in when the data disk
  isn't there.
- With `--check`, the check boot also checks that `/usr/local` is the data disk, `bash --version`,
  `vim --version` and `wget --version`, that `pkginfo` lists every package, and with `--local-env`
  the user's login shell and `which bash`.

Measured (2026-11-18, the PVE test container, other installs running at the same time): the
post-install boot took 6 to 7.5 minutes, 4 to 5 of them adding the packages; with `--check` the whole
`sol26-ss20` install took 24.6 minutes, `sol26-ss5` 23.8, `sol7-ss20` 23.2 and `sol7-ss5` 21.7. `/usr/local` then
holds 164 MB (`df -k`: 168050 KB used).

`--post-install wsh-sol-apps` (`sol26-ss5`, `sol26-ss20`, `sol7-sun4u`) does the same with a larger
CD, `wsh-sol-apps.iso`: 112 free software packages for Solaris 2.6 (shells, the GNU tools, gcc 3.4.6,
binutils, make and gdb, the autotools, perl, python, vim, emacs, openssh with prngd, openssl, wget,
curl, lynx, links, ircii, hexedit and the libraries they need), and GCC 7.5.0 for each of the two
releases. It is a local medium as well: not published, not downloaded.

```sh
wsh-lab install sol26-ss20 --vmid 120 --data-disk 2 --post-install wsh-sol-apps --local-env --user lab --check
```

- It needs a data disk of 2 GiB or more (1.2 GB installed) and takes the packages in the order the CD
  lists. gmp and mpfr are built for UltraSPARC: they are added on sun4u and skipped on sun4m, where
  coreutils' `expr` and `factor` (in `/usr/local/bin`) therefore fail. Keep `/usr/bin` before
  `/usr/local/bin` in `PATH`, as `--local-env` does.
- `openssl` (`/usr/local/ssl/bin`), `gimp` and `gv` need `LD_LIBRARY_PATH=/usr/local/lib`. `ssh` needs
  `prngd` running, since Solaris 2.6 and 7 have no `/dev/random`. python's `bz2` module doesn't load.
- gcc needs three packages from the install CD before it can compile: End User System Support has
  neither Sun's headers nor the linker's start files. Add them in the same install with `--packages
  SUNWhea,SUNWarc,SUNWlibm` (see below).
- Measured on the lab host (2026-12-26, shared with other work): the post-install boot took 12 minutes on
  `sol26-ss20`, 18 on `sol26-ss5` and 34 on `sol7-sun4u`; with GCC 7.5.0 on the CD 15, 12 and 20 minutes.
  `/usr/local` then holds 1.2 GB. Whole installs through Proxmox VE with that CD, the three `--packages` below
  and `--check` took 30, 30 and 38 minutes.

#### Compiling with gcc

```sh
wsh-lab install sol7-sun4u --vmid 120 --data-disk 2 --post-install wsh-sol-apps --local-env --user lab \
  --packages SUNWhea,SUNWarc,SUNWlibm --check
```

- `SUNWhea` has the headers, `SUNWarc` the `values-*.o` files that every link needs and the static
  libraries, `SUNWlibm` what `<math.h>` includes. With all three, `--check` also compiles and runs a
  C and a C++ program. They take about 16 MB in `/usr`.
- gcc (3.4.6: C, C++ and Fortran 77) then uses GNU `as` from the CD and Sun's `ld`, which is already
  there; `gmake` and `make` are GNU make. Add `SUNWsprot` if you want Sun's `make` and `as`; gcc takes
  Sun's `as` when it is there. Both work.
- The gcc package was built on Solaris 2.6 and carries adapted copies of its headers. On Solaris 7 the
  install makes them again from the system's own headers with gcc's `mkheaders` and adjusts two lines
  for C++. If you add the packages by hand later, that step is missing: C++ and everything that includes
  `<sys/stat.h>` then fail to compile.
- Link C++ programs with `-Wl,-R/usr/local/lib`, or run them with `LD_LIBRARY_PATH=/usr/local/lib`;
  otherwise they don't find `libstdc++.so.6`.

#### GCC 7.5.0

`gcc` and `g++` on `PATH` are 3.4.6. For C++11, C++14 and C++17 the CD also has GCC 7.5.0 (C and C++, with
its own `as` and `ld`) in `/usr/local/gcc-7.5.0`; the install adds the package for the guest's own
release. It needs the same three packages from the install CD, and with all three the install also
makes its adapted headers and `--check` compiles and runs a C, a C++11 and a C++17 program with it.

```sh
PATH=/usr/local/gcc-7.5.0/bin:$PATH; export PATH
g++ -std=c++17 -Wl,-R/usr/local/gcc-7.5.0/lib -o prog prog.cc
```

- Always give g++ that `-R` (or `-static-libstdc++ -static-libgcc`): without it the program finds no
  `libstdc++.so.6`, or with `LD_LIBRARY_PATH=/usr/local/lib` the older one of 3.4.6. Add `-pthreads` for
  threads and `-latomic` for `std::atomic`. Don't mix C++ objects of the two compilers.
- Programs built on Solaris 2.6 or 7 are plain SPARC V8 and run on sun4m and sun4u.
- On Solaris 2.6 libstdc++ has no `wstring` or other `wchar_t` support, and `std::to_string` is missing on
  both releases.
- If you add `SUNWhea`, `SUNWarc` and `SUNWlibm` by hand later, run this once as root:
  `/usr/local/gcc-7.5.0/libexec/gcc/*/7.5.0/install-tools/mkheaders /usr/local/gcc-7.5.0`.
- An older `wsh-sol-apps.iso` without GCC 7.5.0 is refused before the VM is made, because its size is
  another. With `--allow-untested-media` it still installs, but not together with the three
  `--packages`: that step then fails with `no GCC 7.5.0: an older wsh-sol-apps.iso`.

### Packages from the install CD

The software group the installer puts on (End User System Support) leaves out packages that are on
the same CD, for example `SUNWaudmo` (the audio demo programs and their sound files) and
`SUNWxwoft` (the optional X fonts, which SimCity among others needs). `--packages` adds them after
the first boot, from the target's own install CD, so no other medium is needed:

```sh
wsh-lab install sol26-ss5 --vmid 120 --disk-size 9G --packages SUNWaudmo,SUNWxwoft --check
```

- Tested on the Solaris 2.6 targets `sol26-ss5`, `sol26-ss10` and `sol26-ss20` (from
  `Solaris_2.6/Product`) and the Solaris 7 targets `sol7-ss5`, `sol7-ss10` and `sol7-ss20`
  and `sol7-sun4u` (`Solaris_2.7/Product`), and `sol8-sun4u` (`Solaris_8/Product` on Software 1 of 2, the End
  User install's second CD, back in `ide2`); other targets refuse it before a VM is made. The names are the package directories on the CD (a
  per-platform package by its directory, for example `SUNWtcx.m`); `ls` the CD's `Product`
  directory to see what is there.
- The CD goes back into its drive (`scsi6`; `ide2` on sun4u) for one more boot and is ejected again, also when that
  boot fails. Each package is added with `pkgadd -n` and an admin file, so nothing asks, onto the
  package's own base directory: `SUNWaudmo` puts its files in `/usr/demo` (its sounds in
  `/usr/demo/SOUND/sounds`), `SUNWxwoft` in `/usr/openwin`. pkgadd's output is in
  `/var/sadm/wsh-lab-packages.log` in the guest. A package that isn't on the CD, fails to add or
  isn't known to `pkginfo` afterwards fails the install.
- The packages go into `/usr`, which has 57 MB (2.6) to 72 MB (7) free after the install on both
  disk sizes; `SUNWaudmo` and `SUNWxwoft` together take about 7 MB.
- The marker has a `packages=` line, and with `--check` the check boot also runs `pkginfo -q` and
  `pkgchk -n` for each package.

Measured in the lab (2026-11-30, the lab's own QEMU with the published `pve-qemu-kvm` 11.1.3-4+wsh39,
not through PVE): the packages boot for `SUNWaudmo,SUNWxwoft` took 2.5 to 3 minutes on `sol7-ss5` and
`sol26-ss5`; afterwards `/usr/demo/SOUND/sounds` holds 37 `.au` files.

### Your own scripts after the install

`--script FILE` runs a script of yours in the installed guest as root, once, without anyone logging
in: ssh keys, extra packages, settings, users. Give it more than once for more scripts; they run in
the order given:

```sh
wsh-lab install sol9-sun4u --vmid 120 --script ssh-key.sh --script my-packages.sh --check
```

It works on every Unix target (Solaris, SunOS, NetBSD, OpenBSD, FreeBSD, Red Hat, Debian, Tribblix).
The DOS, Windows and ReactOS targets refuse it before a VM is made, and so does the tool for a file
that is missing, empty, not text, larger than 1 MiB or saved with Windows (CRLF) line ends, and for
more than 16 scripts.

- **When.** In one extra boot after the first boot (and after `--post-install` and `--packages`), with
  the network set up as `--ip`, `--gateway` and `--dns` say, before `--check` and `--vga`.
- **How.** The scripts go into the guest on a small CD in the VM's own drive, which is emptied again
  and the CD image deleted afterwards, whatever happened. A script with a `#!` line is run by that
  interpreter, any other by `/bin/sh`, which on the old systems is a real Bourne shell (no `$(...)`).
  It starts in `/` with umask 022 and nothing on its standard input, so it can't ask questions: use
  `pkgadd -n` with an admin file, `apt-get -y` and the like. Don't reboot or shut down in a script;
  the tool shuts the guest down after the last one.
- **What it can use.** `WSH_LAB_TARGET` (the target's name), `WSH_LAB_HOSTNAME`, `WSH_LAB_USER`
  (`--user`, or empty), `WSH_LAB_NIC` (`le0`, `eth0`, ...) and `WSH_LAB_IP` (the address, or `dhcp`).
- **The network** is what you asked for: without `--gateway` and `--dns` the guest reaches nothing
  outside its own network, and a script that fetches packages fails.
- **Output** goes to `/var/wsh-lab-scripts.log` in the guest (readable by root only). The last 20 lines
  of each script also go to the console, and so into the evidence directory: don't print secrets.
- **Failure.** A script that ends with anything but exit status 0 stops the ones after it, and the
  install fails with its name and exit status, after a normal shutdown. With `--keep-on-failure` the VM
  is kept for a look at the log. A script's exit status is its last command's: put `exit 1` where it
  should fail, or `set -e` at the top.
- **Time.** All the scripts together may take an hour, or `--script-timeout SECONDS`; then the VM is
  stopped and the install fails.
- A script that changes root's password, root's shell or prompt, or the console's login breaks
  `--check` and `--vga`, which log in as root on the console: use `--root-password` for the password.

The marker file and the VM's notes name the scripts that ran.

For example, `ssh-key.sh`: root's ssh login with a key, on Solaris 9 and 10 and on Linux systems with
an ssh server (Solaris 9's and 10's is on by default, and refuses root until told otherwise):

```sh
key='ssh-rsa AAAA... you@example.com'
conf=/etc/ssh/sshd_config
home=/root
[ -d $home ] || home=/     # Solaris: root's home is /
[ -f $conf ] || { echo "no ssh server here"; exit 1; }
mkdir -p $home/.ssh
echo "$key" >> $home/.ssh/authorized_keys
chmod 700 $home/.ssh
chmod 600 $home/.ssh/authorized_keys
cp $conf $conf.orig
sed 's/^#*PermitRootLogin.*/PermitRootLogin without-password/' $conf.orig > $conf
```

These ssh servers are as old as the systems: a current ssh client needs old algorithms turned on
for them (`-o HostKeyAlgorithms=+ssh-rsa -o PubkeyAcceptedAlgorithms=+ssh-rsa -o
KexAlgorithms=+diffie-hellman-group1-sha1`, and an old cipher).

And `settings.sh` for Red Hat 6.2 (`wsh-lab install redhat62-ss5 --vmid 121 --script settings.sh`):
the time zone, mail off at boot, and a name for the file server:

```sh
#!/bin/bash
ln -sf ../usr/share/zoneinfo/Europe/Oslo /etc/localtime
/sbin/chkconfig sendmail off
echo "10.0.2.2 fileserver" >> /etc/hosts
```

Tested on a PVE node (2026-12-26): `sol24-ss5`, `sol26-ss5`, `sol9-sun4u`, `sol10-sun4u`,
`sol10-sun4v-ldom`, `redhat62-ss5` and `netbsd93-sparc64`, with `ssh-key.sh` on Solaris 9 and 10 and `settings.sh` on Red
Hat 6.2. The boot that runs the scripts adds one to three minutes, on Solaris 10 four to seven. The other
targets use the same runner, but their mount commands (Tribblix, SunOS 4, OpenBSD, FreeBSD, Debian)
have not been run in a guest yet.

### A framebuffer after the install

The installers are driven on the serial console, so every target installs with `vga: serial0`.
`--vga cg3` or `--vga tcx` switches the finished VM to that framebuffer, with the console and
dtlogin on it. cg3 is the better choice: TCX at 8 bits has nothing over it, and it draws text 4 to 8
times slower (see [cg3 or TCX](/guides/sparc/#cg3-or-tcx)).

```sh
wsh-lab install sol26-ss5 --vmid 120 --vga cg3 --check
```

After the install (and `--packages`, `--check`) the tool boots once more on the serial console to
prepare (a temporary root login on the serial port, `touch /reconfigure`), sets the VM's `vga` to
the framebuffer, and boots again: a reconfigure boot that attaches its driver and makes `/dev/fb`. On
the temporary serial login it checks that `/dev/fb` is that framebuffer (and links it by hand, for
example `drvconfig -i cgthree; devlinks`, where the boot didn't), waits for dtlogin on the framebuffer, removes the
temporary login again (root logs in on the console only, as before) and shuts down. The VM then
starts straight into dtlogin in the VM's console (VNC); the serial port has no login any more.

- Tested with `cg3` and `tcx` on `sol26-ss5`, `sol26-ss10`, `sol26-ss20`, `sol7-ss5`, `sol7-ss10` and
  `sol7-ss20` (all with OpenBIOS). Other targets are refused before a VM is made, and the message names
  the ones that were tested.
- `--vga tcx` adds Sun's TCX packages from the install CD in one more boot, the way `--packages` does:
  `SUNWtcx.m` (the driver), `SUNWtcxow` (the X server's module) and `SUNWtcxu` (XGL). A system
  installed on the serial console has none of them. Without any of them, or with the driver
  alone, dtlogin doesn't start. The desktop doesn't need `SUNWtcxu`.
- On the SS-10 and SS-20 the finished VM also runs with two CPUs (`qm set <vmid> --cores 2` with the
  VM stopped; qemu-server takes up to four with OpenBIOS, only two were tested). The tool itself
  installs with one.
- `--dbus-display` sets `vga: <type>,display=dbus`, so a client of the D-Bus display gets the picture
  (see the [display reference](/reference/display/#d-bus-display)). On the SS-5 it also sets `audio0:
  device=cs4231,driver=dbus` for the sound. The SS-10 and SS-20 get the picture only: they have no
  sound chip QEMU emulates, and qemu-server refuses `audio0` there.
  It needs the D-Bus display set up on the node; the tool only writes the VM's config.
- The notes' `Console:` line names the framebuffer, and the marker has a `vga=` line.
- `--vga ati` (`sol8-sun4u`): the Ultra 5/10's ATI Rage Pro, with the Sun keyboard and mouse that
  qemu-server adds with it (see [The ATI Rage Pro on sun4u](/guides/sparc/#the-ati-rage-pro-on-sun4u)).
  The End User install has the card's kernel driver but not its X module, so the tool first adds
  `SUNWm64w` and `SUNWm64cf` from Software 1 of 2, the way `--packages` does; without them Xsun
  doesn't start. The desktop is 1152x900 at 8 bits. Not with `--dbus-display` (not tested on sun4u).

```sh
wsh-lab install sol8-sun4u --vmid 120 --vga ati --check
```

Measured in the lab (2026-11-30, as above): on both `sol26-ss5` and `sol7-ss5` the reconfigure boot
made `/dev/fb` by itself, the two extra boots took 3.5 to 4 minutes together, and the finished disk
boots straight to dtlogin in about 70 seconds.

Tested in the lab (2026-12-01, the same QEMU, not through PVE): two runs each of `tcx` on both SS-5
targets, and of `cg3` and `tcx` on the four SS-10 and SS-20 targets, all on copies of disks this tool
had installed earlier (3G). Each run went through the tool's own `--check` and framebuffer steps, and
the package boot where packages were added. Then came a normal boot with one CPU, and on the SS-10 and
SS-20 another with two. Every normal boot had OpenBIOS and the kernel's messages on the framebuffer,
`/dev/fb` on the right device, dtlogin, root's CDE desktop (8-bit) and a power-off with `init 5`. All
20 runs passed, but two runs of a combination say nothing about how often it might fail. The TCX
package boot took about 3 minutes. `--dbus-display` was checked by unit tests only.

## Network

The VM's NIC goes on `--bridge` (`vmbr0`), with `--vlan TAG` as the `tag=` of `net0`. In the
guest, a target supports the modes its catalogue entry lists as tested (`wsh-lab targets --json`,
`net_modes`); anything else is refused before a VM is made:

- **Static** (default): `--ip` (`10.0.2.15`), `--netmask` (`255.255.255.0`), `--gateway` (none: no
  default route), `--dns` (up to three name servers; none: `/etc/hosts` only) and `--domain`.
- **DHCP**: `--ip dhcp`. Address, netmask, default router, name servers, domain and host name come
  from the DHCP server. `--dns`/`--domain` are used only if the server sends no name servers.

The Debian targets fetch their packages during the install and need `--gateway` and `--dns`, or an
`--apt-proxy` at an address on the guest's network. That makes a closed install network possible:
a bridge with no route out, where one address forwards only to your apt cache. The lab's own
install matrix does that on its test node (`pve_matrix.py --apt-cache aptcache.example:3142`):
`10.0.2.2/24` on `vmbr0`, IP forwarding off, and a socat service forwarding `10.0.2.2:3142` to the
cache; the guests get `--apt-proxy http://10.0.2.2:3142` and nothing else. By hand on a node, the
same (as root; the bridge must carry no other traffic you care about):

```sh
ip addr add 10.0.2.2/24 dev vmbr9
systemd-run --unit=apt-pinhole socat TCP4-LISTEN:3142,bind=10.0.2.2,fork,reuseaddr TCP:aptcache.example:3142
wsh-lab install debian40-ss5 --vmid 9900 --bridge vmbr9 --check --apt-proxy http://10.0.2.2:3142
```

Solaris 10 (`sol10-sun4u`) supports the static mode only: its installer gets the host name, the
address and the netmask (and no default route); the first boot writes `/etc/defaultrouter` and,
with `--dns`, `/etc/resolv.conf` and `hosts: files dns`. DHCP isn't offered yet because it wasn't
tested through the tool (the lab's own runs used it).

How Solaris 2.6 does it (both machines): its installer asks only for a static address and whether
the system is on a subnet, and its name service choices are NIS+, NIS, Other and None, so the
installer gets the address and the first boot writes the rest into the files 2.6's start-up
scripts read: `/etc/netmasks` (the netmask, filed under the class A/B/C network number, which is
what 2.6 looks up), `/etc/defaultrouter`, `/etc/resolv.conf` with `hosts: files dns` in
`/etc/nsswitch.conf`; for DHCP, `/etc/dhcp.le0`. The DHCP client (`/sbin/dhcpagent`, 1997) is part
of the core software, so the End User install has it; with `/etc/dhcp.le0` the start-up scripts
run `ifconfig le0 auto-dhcp primary`, take the default router from the lease, and write
`/etc/resolv.conf`, the `hosts:` line and the address in `/etc/hosts` from it.

Two things to know about Solaris 2.6 under DHCP:

- **The host name is the one the DHCP server answers with** (option 12). 2.6's client sends its
  current name (the target's host name) in its request; a server that echoes it, as dnsmasq does,
  keeps it, and a server with its own name for the VM's MAC address (in its notes and `qm config`;
  dnsmasq `dhcp-host=bc:24:11:12:34:56,myname`) renames the system. A server that sends no name
  leaves it as `unknown` (2.6's start-up script sets that: tooltalk and sendmail need a name).
- Before this change the installer's address had no netmask entry, so `le0` came up as
  `10.0.2.15 netmask ff000000` (class A), not /24 as the notes said; every install now writes
  `/etc/netmasks`.

## What it leaves

- The VM, powered off (or a template), booting from its disk, the CD drive empty, with the notes:

  ```text
  wsh-lab target: sol26-ss5 - Solaris 2.6 5/98 End User on a SPARCstation 5 (OpenBIOS)
  Installed 2026-11-16 20:30 UTC by lab.py install (wsh-pve e2e/sparc)

  Login: root / wshlab
  These passwords are public lab defaults (targets.py): change them before ...
  Console: serial0 (qm terminal 120)
  ...
  ```

- The evidence directory: `install.log`, `result.json` (phases, times, media checksums), `vm.conf`
  and one directory per phase (`install/`, `firstboot/`, `scripts/`, `check/`), each with the serial log, a
  step-by-step `index.html` with screenshots of the console, and the console recording. Passwords
  are masked in the `result.json` files and aren't echoed on the console, so they are in no log or
  recording (except the VM's notes, on purpose).

On a failure (a missing or different medium, an existing VMID, an installer that stops answering
within the time limit) the exit code is 1, the evidence stays, and the VM is destroyed, or with
`--keep-on-failure` kept, stopped, with `FAILED ...` and the evidence path in its notes.

Start it with `qm start 120` and log in on the serial console (`qm terminal 120`) as `root` with the
password from the notes. The notes say how the network was set up ("Network" above); to change it
later, edit the same files (`/etc/hostname.le0`, `hostname.hme0` on Solaris 10, and `/etc/hosts` for the address, `/etc/netmasks`,
`/etc/defaultrouter`, `/etc/resolv.conf`, or `/etc/dhcp.le0` for DHCP) and reboot. On Red Hat 6.2:
`/etc/sysconfig/network` (host name, `GATEWAY=`),
`/etc/sysconfig/network-scripts/ifcfg-eth0`, `/etc/hosts` and `/etc/resolv.conf`. On Debian 4.0:
`/etc/network/interfaces`, `/etc/hostname`, `/etc/hosts` and `/etc/resolv.conf`.

## wisp in a VM (wisp-vm)

`wsh-lab wisp-vm` creates a VM with wisp, the project's tiny Linux test system
([wisp guide](../wisp/)), or with its games disk (Freedoom in fbDOOM, wshdemo), from the project's
published files. Nothing is installed into the VM: it boots a kernel with `-kernel` in the VM's `args`
(root only, so run it as root on the node) and, for the games, a read-only squashfs data disk.

```sh
wsh-lab wisp-vm x86_64 --vmid 900 --start           # the wisp shell on the serial console
wsh-lab wisp-vm sparc64 --vmid 901 --tier fb        # the framebuffer kernel; the shell stays on serial
wsh-lab wisp-vm sparc32 --vmid 902 --doom --start   # Freedoom: Console in the web UI to play
wsh-lab wisp-vm aarch64 --doom --fps                # the next free VMID, the FPS overlay on
wsh-lab wisp-vm x86_64 --doom --game freedoom2 --sound --start          # Phase 2 with sound effects
wsh-lab wisp-vm x86_64 --doom --sound --display dbus --dbus-display-uids 100000   # for Wolf/Moonlight
wsh-lab wisp-vm sparc32 --games --start             # the games disk, starting at the shell
wsh-lab wisp-vm x86_64 --play wshdemo-sound --sound --start             # wshdemo with its music
wsh-lab wisp-vm stop --vmid 902                     # also start, destroy
```

| Architecture | Profile | Games display and keyboard | Data disk | `--sound` |
| --- | --- | --- | --- | --- |
| `x86_64` | pc, 256 MB, KVM when the node has it | `vga: std`, the PS/2 keyboard | `ide0` | `AC97` |
| `sparc32` | SS-5, OpenBIOS, 128 MB | `vga: cg3` (`--display tcx`), the Sun keyboard | `scsi0` | `cs4231` (pve-qemu-kvm 11.1.3-4+wsh12 or later) |
| `sparc64` | sun4u, OpenBIOS, 256 MB | `vga: std`, the PS/2 keyboard and mouse (`-prom-env` in `args`) | `ide0` | refused (no `audio0` on sun4u) |
| `aarch64` | virt, 256 MB, virtio-scsi | `vga: std`, a virtio keyboard (in `args`) | `scsi0` | `AC97` |

On sun4u, Linux can use the machine's PS/2 keyboard and mouse only when OpenBIOS has the option
`ps2-mouse?` set. qemu-server has no setting for OpenBIOS variables, so `wisp-vm` puts
`-prom-env 'ps2-mouse?=true'` into the VM's `args`, next to `-kernel`. The option needs
pve-qemu-kvm 11.1.3-4+wsh15 or later: `wisp-vm` looks for it in the node's
`/usr/share/kvm/openbios-sparc64` and, with older firmware, gives the VM a virtio keyboard instead
and says so. It sets the option only for its own framebuffer and games VMs. OpenBIOS leaves it off
by default because Debian 7's Linux 3.2 panics with it, so don't copy the line into other sun4u VMs.

- **Shell** (the default): the tier-1 kernel from the `wisp-test-kit` release, `vga: serial0`, so the
  web UI's Console is the serial shell (xterm.js), as is `qm terminal <vmid>`. `help` lists the
  commands, `poweroff` stops the VM.
- **`--tier fb`**: `kernel-fb` from the `wisp-fb` release with the framebuffer on the noVNC Console;
  the shell is on serial (`fbtest`, `mandel fb` and `keytest` draw on and read from the Console).
- **`--doom`**: `kernel-fb`, fbdoom and wshdemo from `wisp-fb`, `freedoom1.wad` and `freedoom2.wad`
  from Freedoom's 0.13.0 release, and the games disk for the VM's architecture, laid out by
  `gamesdisk.py` as `e2e/wisp/games.py` builds it (`fbdoom-<arch>`, both WADs, a play, sound and
  timedemo response file per game, `wshdemo-<arch>`, Freedoom's licence, the shell's manifest
  `games.txt` and a `README.txt`), imported to `--storage` (`local`) as the VM's first disk. It needs
  `mksquashfs`: `apt install squashfs-tools`. A `wisp-fb` release from before wshdemo has no
  `wshdemo-<arch>`: the disk is made without it, and `wisp-vm` says so. `--game` picks the game on
  the kernel command line: `freedoom1` (Phase 1, the default) or `freedoom2` (Phase 2). The game
  starts at the title screen: Console, then the keyboard (arrows, Ctrl to fire, space to open).
  `` ` `` toggles the FPS overlay (`--fps` starts with it on). Backspace quits, and wisp's shell
  comes up on the Console (and on serial): `games` lists what is on the disk, `play <name>` starts
  one (`play freedoom2`, `play wshdemo`) and brings the shell back when it ends, `poweroff` stops
  the VM.
- **`--games`**: the same disk, starting at that shell instead of a game.
- **`--play NAME`**: the same disk, starting the entry `NAME` of `games.txt` instead of DOOM:
  `wshdemo` (the 3dfx demo's cube, tunnel and plasma through wisp's software renderer, no music;
  Space for the next part, Esc quits), `wshdemo-sound` (with its music, needs `--sound`),
  `wshdemo-check` (draws and checks each part, then ends), or one of fbDOOM's (`freedoom2-demo`, the
  timedemo). The shell follows when it ends.
- **`--sound`** (with `--tier fb`, `--doom`, `--games` or `--play`): the machine's sound device as `audio0` (`AC97` on pc
  and virt, the SS-5's built-in `cs4231`; qemu-server allows no `audio0` on sun4u, so sparc64 refuses
  it), and fbDOOM starts with the game's sound response file: `-nomusic` instead of `-nosound`, the
  sound effects through OSS (`/dev/dsp`), no music. The noVNC console carries no sound, and
  `driver=spice` needs a SPICE display (QEMU refuses to start: `Cannot use spice audio without
  -spice`), so the driver is `none` unless the VM has the D-Bus display (then `dbus`);
  `--audio-driver` picks another one: `wav` records to `/var/run/qemu-server/<vmid>-audio0.wav`, `pa`,
  `pipewire` or `alsa` play on the node. In the shell (`--tier fb`), `soundtest` plays a tone.
- **`--display dbus`** (with a framebuffer: `--tier fb`, `--doom`, `--games`, `--play`; `--display tcx,dbus` on the SS-5 with the TCX):
  QEMU's D-Bus display next to the VNC console, `vga: <model>,display=dbus`, for a streaming server on
  the node such as Wolf (Moonlight) or qemu-rdp, with the sound on the same bus (`audio0:
  ...,driver=dbus`) when `--sound` is given. `--dbus-display-uids UIDS` (comma separated) sets the VM's
  `dbus-display-uids`, the host uids besides root and `wsh-display` that may use the VM's bus, such as
  the root uid of an unprivileged streaming container (see the
  [display reference](/reference/display/#d-bus-display)).

Every download is checked: the kit against its `.sha256`, the `wisp-fb` files against the release's
`SHA256SUMS`, the Freedoom archive against the SHA-256 pinned in the tool (the same as
`e2e/wisp/doom/fetch.py`). They are kept in `/var/lib/wsh-lab/wisp` (`--dir`) and reused while
their checksums match; each VM boots its own copy of the kernel (`/var/lib/wsh-lab/wisp/vm-<vmid>/`),
so a newer release doesn't change an existing VM. `--kit-from`, `--fb-from` and `--wad` take a local
directory or file instead of a download (for a node without internet access; `--wad` is a local copy
of `freedoom-0.13.0.zip`, checked against the pin, as the games disk needs both WADs and the licence).

`wisp-vm` refuses a VMID that exists already, and `start`, `stop` and `destroy` act only on VMs with
its tag (`wsh-lab-wisp`); `destroy` removes the VM, its data disk and its kernel copy. The files live
on the node that runs it, so `--node` must name that node. The VMs need no network and have no NIC.

## Licence keys

None of the current targets needs one (Windows 3.x Setup asks for none). Later targets that do
(Windows 95 and later) will read keys from a local
file that is never committed, mask them in `result.json` (the lab masks every variable named
`*_KEY`, `*_PASSWORD` or `*SECRET`) and type them only where the installer doesn't echo them, so
they stay out of the logs and recordings.

## How it is tested

The sparc lab's `pve` matrix runs `lab.py install sol26-ss5 --check` every week in a PVE node in a
container with the published packages, and the `install` matrix goes through every automated
target: a target whose stored disk is missing is installed with `--check --export`, the others are
boot-tested from their stored disks, and the workflow's `reinstall` input installs named targets
(or `all`) again. The `sparc lab` workflow runs it weekly (Sunday 07:17 UTC, boot tests plus the
missing installs) and monthly with `reinstall=all` (first Saturday, 07:17 UTC, with the 720-minute
job limit; about 6 h), so every stored disk is rebuilt from its install CD once a month, and by hand
from the workflow. Tribblix and the Debian targets are
installed only when `reinstall` names them. Installing `sol10-sun4u` needs the Solaris 10 DVD in
the lab's media directory. `e2e/sparc/tests/test_targets.py` checks the catalogue: every
target's profile against qemu-server's profile tables, unique names, the disk label. Details:
[`e2e/sparc/README.md`](https://github.com/hwinther/wsh-pve/tree/main/e2e/sparc#install-targets).
On pull requests that change the lab, the `sparc lab NetBSD` workflow downloads the NetBSD CDs
(11.1 from cdn.netbsd.org, 9.3 from archive.netbsd.org, each checked against its pinned sha256 and
the release's sha512) and runs the install, first boot and check of `netbsd111-sparc64`,
`netbsd93-sparc64`, `netbsd93-sparc` and `netbsd93-sparc-ss20` with the lab's own QEMU on
GitHub-hosted runners, one job per target, without PVE (6 to 18 minutes each on the lab host).
The `wsh-lab` package is built and tested on every pull request that changes the lab: lintian, then
in a clean Debian 13 `apt install` of the package, `wsh-lab --help`, `targets`, `media --dir`, the
catalogue's tests against the installed copy, `wsh-lab-mcp --setup` and `apt purge`, which must
leave nothing behind (`packages/wsh-lab/test.sh`).

### Regression sweep, 2026-11-26

Every short target that had no recording in the [recordings gallery](/guides/sparc-recordings/)
was installed afresh with `lab.py install <target> --check` in the PVE test container with the
published packages (pve-qemu-kvm 11.1.3-4+wsh30, qemu-server 9.2.24+wsh3, pve-manager
9.2.41+wsh2), two installs at a time on the lab host, the Web Start targets last. The Debian 4.0
and 13 targets had a route out through the test node (`--gateway`, `--dns`). The passing runs'
recordings are in the gallery and the [Living museum](/guides/living-museum/). Times are the
install, first boot and check phases. One install failed: 33 of 34 passed.

| Target | Result | Install | First boot | Check | Total |
| --- | --- | --- | --- | --- | --- |
| `sol23-ss5` | passed | 324 s | 135 s | 75 s | 9.1 min |
| `sol23-ss20` | passed | 278 s | 136 s | 75 s | 8.4 min |
| `sol24-ss5` | passed | 283 s | 132 s | 70 s | 8.4 min |
| `sol24-ss20` | passed | 270 s | 132 s | 71 s | 8.2 min |
| `sol25-ss5` | passed | 254 s | 159 s | 76 s | 8.4 min |
| `sol25-ss20` | passed | 244 s | 158 s | 77 s | 8.3 min |
| `sol251-ss5` | passed | 2108 s | 177 s | 94 s | 39.9 min |
| `sol251-ss20` | passed | 2012 s | 169 s | 85 s | 38.0 min |
| `sol26-ss10` | passed | 429 s | 224 s | 132 s | 13.4 min |
| `sol7-ss5` | passed | 342 s | 196 s | 88 s | 10.7 min |
| `sol7-ss10` | passed | 334 s | 199 s | 90 s | 10.7 min |
| `sol7-ss20` | passed | 333 s | 198 s | 89 s | 10.6 min |
| `sol251-sun4u` | passed | 3289 s | 313 s | 223 s | 64.0 min |
| `sol26-sun4u` | passed | 771 s | 366 s | 250 s | 23.4 min |
| `sol7-sun4u` | passed | 680 s | 358 s | 244 s | 21.7 min |
| `sunos414-ss5` | passed (CD converted from the BIN first) | 128 s | 157 s | 53 s | 6.0 min |
| `sunos413u1b-ss20` | passed | 234 s | 148 s | 54 s | 7.7 min |
| `netbsd111-sparc-ss20` | passed | 188 s | 116 s | 58 s | 6.3 min |
| `netbsd111-sparc64` | passed | 373 s | 142 s | 99 s | 10.5 min |
| `netbsd93-sparc` | passed | 155 s | 115 s | 52 s | 5.7 min |
| `netbsd93-sparc-ss20` | passed | 147 s | 114 s | 50 s | 5.5 min |
| `netbsd93-sparc64` | passed | 735 s | 137 s | 83 s | 16.2 min |
| `openbsd59-ss20` | passed | 218 s | 282 s | 53 s | 9.6 min |
| `freebsd124-sun4u` | passed (power-off works with the published OpenBIOS) | 586 s | 216 s | 130 s | 15.9 min |
| `redhat62-ss20` | passed | 84 s | 114 s | 43 s | 4.4 min |
| `debian40-ss20` | passed | 821 s | 107 s | 60 s | 16.8 min |
| `debian7-sun4u` | passed | 3799 s | 209 s | 258 s | 71.5 min |
| `debian13-sun4u` | **failed** in the install, see below | 10744 s | | | 179.3 min |
| `sol8-ss5` | passed | 1820 s | 221 s | 96 s | 36.1 min |
| `sol8-ss5-prom` | passed | 1680 s | 224 s | 104 s | 33.8 min |
| `sol8-ss20` | passed | 1545 s | 220 s | 92 s | 31.3 min |
| `sol9-ss5` | passed | 1407 s | 276 s | 75 s | 29.7 min |
| `sol9-ss20` | passed | 1432 s | 293 s | 104 s | 31.0 min |
| `sol8-sun4u` | passed | 2584 s | 379 s | 265 s | 54.2 min |

**`debian13-sun4u`** reached the end of debian-installer: the base system, the SSH server task and
GRUB went in (`Running "grub-install /dev/sda1"...`, `update-grub`, `Updating
/etc/kernel-img.conf...` to 100%), but then the installer came back to its main menu instead of
finishing and rebooting. The scenario took the main menu for a question box and stopped at
10736 s, just under the phase's 10800 s limit (`AssertionError: debian-installer stopped at a
question or an error (the last snapshot)`). The box was main-menu's "Installation step failed":
finish-install had failed in the preseeded late command. That command (since 2026-11-24) wrote a
systemd drop-in with `printf '[Manager]\n...'`, and debian-installer's cdebconf turns a `\n` in an
answer loaded by the early command into a newline, so the command arrived cut at `printf
'[Manager]` (`syntax error: unterminated quoted string` in the installer's syslog). Our bug, not
debian-ports: the late command now has no backslash (wsh-pve `e2e/sparc/README.md`, "Debian 13 on
sun4u"). The target's stored disk was not boot-tested in this sweep. During the Web Start installs the lab host stopped answering
for about 25 minutes (afterwards with 1.9 GB of swap in use); the two installs running then passed
anyway.
