"""The install targets `lab.py install` knows: a tested VM profile, the install media it needs, how the
install is driven, and the login it ends with. Data only (install.py does the work); reviewed like code.

These are lab VMs with publicly documented passwords (DEFAULT_ROOT_PASSWORD, in this public
repository): never reuse a real secret here or with --root-password, and don't expose the VMs to an
untrusted network without changing the password.

MEDIA: the tested media by expected file name, the name they must have on the node's storage
(`<storage>:iso/<name>` or `<storage>:floppy/<name>`). The names are the ones the media have on
the lab host and in the docs (`lab` is the path under the lab host's media directory, for the `pve`
matrix, which links them into the test node's storage). size and sha256 are of the medium that was
tested; `lab.py install` refuses a medium with another checksum unless --allow-untested-media. No medium
is in the repository or downloaded by the tests. A medium with `from` is made by the user from another
medium in MEDIA (`convert`: "bin2352" = the 2048 data bytes of each 2352-byte raw CD sector) with
`lab.py media <target> --convert <source>`, which checks the source's and the result's sha256; with
`from` "files" ({name: (size, sha256)}) it is made from those files in a directory (`--convert <dir>`;
`convert`: "openbsd-sets" = OpenBSD's sets on a CD, answer_media.openbsd_sets; "freedos-cdrom" = the
CD-ROM driver floppy for MS-DOS from FreeDOS 1.4's disks, answer_media.freedos_cdrom; "msdos400-build" =
MS-DOS 4.00 built from Microsoft's source archive and its install floppy, msdos4.py), each checked first.
A `convert` in ISO_EDITS makes it from another CD by replacing a few small files in place
("reactos-unattend": the ReactOS CD with the lab's answer file, answer_media.reactos_unattend).

TARGETS: per target
  title      what it is
  status     "automated" (`lab.py install` does it, tested as `tested` says) or "catalogue" (listed
             with what it needs; `blocked` says why it isn't automated yet)
  profile    the VM: options for `pvesh create /nodes/<node>/qemu` that must fit qemu-server's
             profiles (submodules/SPARC.md, "Supported profiles"; tests/test_targets.py checks them
             against $SPARC32_PROFILES / $SPARC64_PROFILE in submodules/qemu-server.patch). net0 is the
             model; install adds the bridge.
  disk       bus (the profile's first disk), size in GiB, label: "sun" = a Sun (SMI) label with the
             geometry in `geometry` (the Solaris installers list only labelled disks), None = blank.
             A Sun-labelled disk made by sun_disk() also has `sizes`: the DISKS (by name) this target
             was tested with, the first the default. `free` (one of FREE_*): --disk-size also takes any
             whole number of GiB from the default image's size to `max`; `why` is the limit's reason, `blank`
             how the driver lays out a disk that the installer labels itself (sunlabel.installer_mib).
             Without `free`, `lab.py install --disk-size` takes the tested sizes only
  media      [{name, drive, ...}]: the media in MEDIA, each with the drive it goes into at the start
             (`at: "start"`, default) or, for multi-volume installs, `at: <regex>`: inserted into
             `drive` when the installer's console shows that prompt (install.MediaSwapper), or `at: "scenario"`:
             handed to the install scenario in order (SWAPS) for prompts that name no disk, or
             `at: "firstboot"`: handed to the first-boot scenario in order (SWAPS; Windows 3.x on MS-DOS)
             `as_disk: True`: the CD answers as a read-only disk (qemu-server's sparc32-only
             cd_as_disk=1, for the Solaris 2.4/2.5.1 installers); at the start only
  method     "scripted": the installer is answered on the console by `install` (a scenario, with
             `vars`), then `firstboot` (a scenario) sets the root password, writes the marker file
             /etc/wsh-lab-target and optionally adds a user, and powers off; `check` (a scenario,
             with --check) logs in and runs its "commands" (default: Solaris's). "unattended": the
             installer reads its own answer file from a CD made on the node (answer_media.py) that
             is in install "answers" `drive` for the install phase only (`format`: "kickstart",
             "preseed", "sysinstall4": on a floppy); the install scenario answers what that leaves on
             the screen, first boot and check as "scripted" (Red Hat 6.2, Debian 4.0, FreeBSD 4.11).
             DOS targets: targets_dos.py.
             install may have `memory` (MB for the install phase only; the profile's afterwards) and
             `prom_env` (OpenBIOS variables for the install phase only); check may have `commands`
             (what the check boot runs and records; default: Solaris's)
  boot       the boot order after the install (the media are ejected first)
  login      user and console of the finished VM; the password is DEFAULT_ROOT_PASSWORD unless
             --root-password says otherwise
  hostname   set by the installer
  network    how the guest's network is set up (the VM's notes say what one install got)
  nic        the guest's interface name in the notes and the marker (le0 unless given)
  dhcp_note  what the guest takes from a DHCP server, for the notes (Solaris 2.6's unless given)
  net_default  {"ip", "gateway"}: the static address without --ip, instead of install.DEFAULT_IP (the
             retro net's ISP: its place in the gateway's subnet)
  net_modes  the --ip modes tested for an automated target: "static" (an address, with --netmask,
             --gateway, --dns, --domain) and/or "dhcp"; `lab.py install` refuses the others.
             ["none"]: the guest configures no network (DOS); only --bridge/--vlan apply
  dhcp_check {commands, expect}: with --ip dhcp, what the --check boot runs as well and the regexes
             its output must all have (the lease and the network beyond it)
  fixed      {option: why}: install options (root_password, hostname, user) the target can't take
             other than its own value (ReactOS: the answer file on its CD sets them)
  net_refuse {option: why}: network options (dns, domain, gateway, netmask) the guest can't use
  net_require  options a static address needs (["gateway", "dns"]: the installer fetches packages)
  apt_proxy  True: the installer fetches packages and takes --apt-proxy / WSH_LAB_APT_PROXY
  minutes    how long `lab.py install` took on the lab host (TCG, one guest at a time)
  tested     date and packages of the last run that passed
  matrix_skip  why `pve_matrix.py install` doesn't install an automated target by itself (too slow for
             the sparc lab job, or it needs more than the published packages give): only when
             --reinstall names it; once its stored disk exists (install-<target>.raw) the matrix
             boot-tests that. `lab.py install` still runs it
  matrix_needs  "apt_cache": `pve_matrix.py install` installs it only with an apt cache (--apt-cache /
             WSH_LAB_APT_CACHE), which it hands the guest as --apt-proxy through a pinhole on its
             node's vmbr0; without one it skips it as it would a matrix_skip target
  layout     `lab.py install --layout`: {swap: the automatic layout's (MB), min: {file system: MB}, disk (MB for
             slices, where install.disk_mib() can't tell), swap_max, swap_first (the installer makes swap before
             the rest) and swap_min, root_end (MB from the start of the disk / may reach)}; only the
             targets whose install scenario answers the installer's layout menus (disk_layout.py)
  os_packages  {medium, product, tcx, ati, timeout}: `lab.py install --packages` adds packages from
             the target's own install CD (`medium`, back in its drive for one boot after the first boot)
             out of `product` (the package directory on its slice 0: Solaris_2.x/Product, or
             Solaris_8/Product on Solaris 8's Software 1 of 2) with scenarios/solaris-packages.py;
             `tcx`, `ati`: the packages --vga tcx / --vga ati adds that way. Only where it was tested
  vga_after  the framebuffers `lab.py install --vga` was tested with: installed on ttya as always,
             then switched with a reconfigure boot (scenarios/solaris-framebuffer.py): cg3 and tcx on
             sparc32 (cg6 and cg14 with the Sun PROMs qemu-server takes them with), ati (the ATI Rage
             Pro, with qemu-server's Sun keyboard and mouse) on sparc64
"""

import re

DEFAULT_ROOT_PASSWORD = "wshlab"  # public on purpose: these are throwaway lab VMs

# MEDIA "from" conversions (install.convert_medium): name -> (input sector size, offset, output size)
CONVERSIONS = {"bin2352": (2352, 16, 2048)}  # raw CD sectors (Mode 1): sync + header, 2048 data, EDC/ECC
# MEDIA "from" with "files" (install.convert_files): name -> the function of answer_media that makes the
# medium (a CD, the MS-DOS targets' CD-ROM driver floppy from FreeDOS's disks, or MS-DOS 4.00's install
# floppy built from Microsoft's source with FreeDOS: msdos4.py)
FILE_CONVERSIONS = {"openbsd-sets": "openbsd_sets", "freedos-cdrom": "freedos_cdrom",
                    "msdos400-build": "msdos400_build"}
# MEDIA "from" made by editing a few files of a CD in place (install.convert_iso_edit): name -> the
# function of answer_media that returns {path on the CD: new contents} for answer_media.iso_replace
ISO_EDITS = {"reactos-unattend": "reactos_unattend"}

# The packages of the last test run (the PVE test node with the published packages).
PACKAGES_2026_11_16 = {"pve-qemu-kvm": "11.1.3-2+wsh10", "qemu-server": "9.2.15+wsh6",
                       "pve-manager": "9.2.28+wsh4"}
PACKAGES_2026_11_17 = {**PACKAGES_2026_11_16, "pve-qemu-kvm": "11.1.3-2+wsh13"}
PACKAGES_2026_11_17_WSH15 = {**PACKAGES_2026_11_16, "pve-qemu-kvm": "11.1.3-2+wsh15"}
# qemu-server with cd_as_disk (9.2.18 built from the branch that added it; no published package yet)
PACKAGES_2026_11_18_CD_AS_DISK = {"pve-qemu-kvm": "11.1.3-2+wsh16", "qemu-server": "9.2.18 + cd_as_disk",
                                  "pve-manager": "9.2.30+wsh1"}
PACKAGES_2026_11_18 = {"pve-qemu-kvm": "11.1.3-2+wsh16", "qemu-server": "9.2.18+wsh3", "pve-manager": "9.2.30+wsh2"}
PACKAGES_2026_11_19 = {"pve-qemu-kvm": "11.1.3-2+wsh21", "qemu-server": "9.2.19+wsh1", "pve-manager": "9.2.31+wsh1"}
# qemu-system-sparc64 built from pve-qemu wsh/0001-0037 and openbios-sparc64 from openbios 0001-0017 (both
# in pve-qemu-kvm 11.1.3-2+wsh20 and later), in the PVE test container with the packages of that day
PACKAGES_2026_11_18_SUN4U = {"pve-qemu-kvm": "11.1.3-2+wsh16 + wsh/0034-0037 + openbios 0016-0017",
                             "qemu-server": "9.2.18+wsh1", "pve-manager": "9.2.30+wsh1"}
# Solaris 2.3/2.5, SunOS 4.1.3_U1B and Debian 4.0 (the published packages of that day; Debian 4.0's
# Linux 2.6.18 esp driver needs the ESP fix wsh/0038, in pve-qemu-kvm 11.1.3-2+wsh20 and later)
PACKAGES_2026_11_19 ={"pve-qemu-kvm": "11.1.3-2+wsh21", "qemu-server": "9.2.19+wsh1", "pve-manager": "9.2.31+wsh1"}
# Solaris 2.2-2.4 under OpenBIOS (openbios 0019-0022) and OpenBSD 8.0 on sun4u (openbios 0023): in
# pve-qemu-kvm 11.1.3-2+wsh22 and later
PACKAGES_2026_11_19_WSH22 = {**PACKAGES_2026_11_19, "pve-qemu-kvm": "11.1.3-2+wsh22"}
# Solaris 8/9 on sun4u: pve-qemu-kvm 11.1.3-2+wsh23 (openbios 0001-0024) with openbios-sparc64 built
# from 0001-0025 mounted over the package's (0025 wasn't in a package then; it is in +wsh25)
PACKAGES_2026_11_19_WSH23 = {**PACKAGES_2026_11_19, "pve-qemu-kvm": "11.1.3-2+wsh23"}
# Solaris 2.5.1 on the SS-20, 2.6 and 7 on the SS-10: the published packages of the evening (pve-qemu-kvm
# +wsh25 has openbios 0001-0025 and QEMU wsh/0001-0041)
PACKAGES_2026_11_19_WSH25 = {"pve-qemu-kvm": "11.1.3-2+wsh25", "qemu-server": "9.2.19+wsh2",
                             "pve-manager": "9.2.31+wsh4"}
# the NetBSD 9.3 targets (published packages)
PACKAGES_2026_11_19_NB93 = {"pve-qemu-kvm": "11.1.3-2+wsh25", "qemu-server": "9.2.19+wsh2", "pve-manager": "9.2.31+wsh4"}
# Solaris 8 2/02 under ss5.bin and Solaris 7 on sun4u (published packages)
PACKAGES_2026_11_20 = {"pve-qemu-kvm": "11.1.3-2+wsh26", "qemu-server": "9.2.19+wsh2", "pve-manager": "9.2.31+wsh4"}
# Solaris 2.1 on the SS-10 (published packages; pve-qemu-kvm +wsh29 and later have wsh/0047)
PACKAGES_2026_11_20_WSH30 = {"pve-qemu-kvm": "11.1.3-2+wsh30", "qemu-server": "9.2.19+wsh4",
                             "pve-manager": "9.2.32+wsh4"}
# SunOS 4.1.3 on the SS-10 (published packages; pve-qemu-kvm +wsh31 and later have wsh/0049)
PACKAGES_2026_11_21_WSH31 = {"pve-qemu-kvm": "11.1.3-2+wsh31", "qemu-server": "9.2.19+wsh4",
                             "pve-manager": "9.2.32+wsh4"}
# Solaris 2.1 on the SS-10 and OpenBSD 8.0 on sun4u (ntpd on) again on the 11.1.3-3 series
# (published packages; wsh/0045 and wsh/0047 carried over)
PACKAGES_2026_11_21_3_WSH6 = {"pve-qemu-kvm": "11.1.3-3+wsh6", "qemu-server": "9.2.20+wsh3",
                              "pve-manager": "9.2.32+wsh6", "libpve-storage-perl": "9.1.18+wsh2"}
# SunOS 4.1.2 on the SS-600MP: the published pve-qemu-kvm (+wsh13 and later have wsh/0063-0065 and openbios
# 0028) with qemu-server and pve-manager built from the branch that adds the SS-600MP profile
PACKAGES_2026_11_22_SS600MP = {"pve-qemu-kvm": "11.1.3-3+wsh14", "qemu-server": "9.2.20+wsh6 + SS-600MP profile",
                               "pve-manager": "9.2.32+wsh10 + SS-600MP profile", "libpve-storage-perl": "9.1.18+wsh2"}
# SunOS 4.1.2 under Sun's 600MP PROM through PVE: the published packages with qemu-system-sparc built from
# the series to wsh/0189 and qemu-server's SS-600MP profile with ss600mp.bin, both mounted over theirs
PACKAGES_2026_11_26_SS600MP_SOLARIS = {
    "pve-qemu-kvm": "11.1.3-4+wsh30, qemu-system-sparc from the series to wsh/0191 (lab build)",
    "qemu-server": "9.2.24+wsh3 + ss600mp.bin in the SS-600MP profile",
    "pve-manager": "9.2.41+wsh2", "libpve-storage-perl": "9.1.18+wsh2"}
PACKAGES_2026_11_26_SS600MP_PROM = {
    "pve-qemu-kvm": "11.1.3-4+wsh30, qemu-system-sparc from the series to wsh/0189 (lab build)",
    "qemu-server": "9.2.24+wsh3 + ss600mp.bin in the SS-600MP profile",
    "pve-manager": "9.2.41+wsh2", "libpve-storage-perl": "9.1.18+wsh2"}
# Debian 13 on sun4u through PVE: the published packages (pve-qemu-kvm with wsh/0070 Linux idle and openbios 0030)
PACKAGES_2026_11_22_DEB13 = {"pve-qemu-kvm": "11.1.3-4+wsh8", "qemu-server": "9.2.20+wsh7", "pve-manager": "9.2.32+wsh11",
                             "libpve-storage-perl": "9.1.18+wsh2"}
# FreeBSD 12.4 on sun4u: the published packages with the lab's qemu-system-sparc64 (the 11.1.3-4 series with
# wsh/0114-0115) and openbios-sparc64 (0001-0030 with 0032-0033) mounted over the package's
PACKAGES_2026_11_22_FBSD = {"pve-qemu-kvm": "11.1.3-4+wsh4 + wsh/0114-0115, openbios 0032-0033 (lab build)",
                            "qemu-server": "9.2.20+wsh7", "pve-manager": "9.2.32+wsh11",
                            "libpve-storage-perl": "9.1.18+wsh2"}
# Debian 7 on sun4u (published packages; the install needs none of the sparc64 patches after them)
PACKAGES_2026_11_22_DEB7 = {"pve-qemu-kvm": "11.1.3-4+wsh4", "qemu-server": "9.2.20+wsh7",
                            "pve-manager": "9.2.32+wsh11", "libpve-storage-perl": "9.1.18+wsh2"}
PACKAGES_2026_11_22_WSH4 = {"pve-qemu-kvm": "11.1.3-4+wsh4", "qemu-server": "9.2.20+wsh7", "pve-manager": "9.2.32+wsh11"}
# Solaris 2.6 and 2.5.1 on sun4u: the published packages with openbios-sparc64 built from openbios/ with
# 0036-0039 mounted over the package's
PACKAGES_2026_11_24_SOL4U = {"pve-qemu-kvm": "11.1.3-4+wsh12 + openbios 0036-0039 (lab build)",
                             "qemu-server": "9.2.20+wsh7", "pve-manager": "9.2.32+wsh12",
                             "libpve-storage-perl": "9.1.18+wsh2"}
# The same targets' stored disks boot-tested with the published packages (pve-qemu-kvm +wsh15 and later
# have openbios 0036-0039)
PACKAGES_2026_11_24_SOL4U_WSH15 = {"pve-qemu-kvm": "11.1.3-4+wsh15", "qemu-server": "9.2.20+wsh7",
                                   "pve-manager": "9.2.32+wsh12", "libpve-storage-perl": "9.1.18+wsh2"}
# Debian 7 on sun4u (published packages; the install needs none of the sparc64 patches after them)
PACKAGES_2026_11_22_DEB7 = {"pve-qemu-kvm": "11.1.3-4+wsh4", "qemu-server": "9.2.20+wsh7",
                            "pve-manager": "9.2.32+wsh11", "libpve-storage-perl": "9.1.18+wsh2"}
# The Sun Ultra 2 targets: qemu-server and QEMU built from this repository in a one-node container, with the
# published pve-manager
PACKAGES_2026_12_29_ULTRA2 = {"pve-qemu-kvm": "11.1.3 + wsh/0001-0539, 0544-0557 (lab build)",
                              "qemu-server": "9.2.26 + the Ultra 2 profile (lab build)",
                              "pve-manager": "9.3.1", "libpve-storage-perl": "9.1.26 (lab build)"}

MEDIA = {
    "solaris_2.6_598_sparc.iso": {
        "title": "Solaris 2.6 5/98 SPARC, Software CD", "content": "iso", "size": 565862400,
        "sha256": "17351669cb91a89562ed6bb23345879c4d18bd019a85085ad53f777e7b7a6b14",
        "lab": "solaris_2.6_598_sparc.iso"},
    "solaris_2.4_sparc.iso": {
        "title": "Solaris 2.4 Hardware 3/95 SPARC, Software CD", "content": "iso", "size": 455819264,
        "sha256": "c23fe150a9963e5dacbfc988fa700c5f2c7506d36ad0b40910e77444709d1fa4",
        "lab": "solaris_2.4_sparc.iso"},
    "solaris_2.5.1_1197.iso": {
        "title": "Solaris 2.5.1 11/97 SPARC, Software CD", "content": "iso", "size": 452157440,
        "sha256": "18da51043271d0aa69d6fc098b84156673ef4f0728dace4a9e679f79d70d2422",
        "lab": "solaris_2.5.1_1197.iso"},
    "Solaris2.3Edition-II.iso": {
        "title": "Solaris 2.3 Edition II SPARC, Software CD", "content": "iso", "size": 426979328,
        "sha256": "e1c85daa46da28704bf21cb0e5bb71471c78516da6550a8230ed89a1f61d1d8f",
        "lab": "sun_solaris/Solaris/2.3/SPARC/Solaris2.3Edition-II.iso"},
    "Solaris_2.2.img": {
        "title": "Solaris 2.2 SPARC, Software CD (a raw CD image)", "content": "iso", "size": 388608000,
        "sha256": "276af9322e3f311b8bd8e4a567feb47ccc771cf9fd98a02aac61db749cbdafd8",
        "lab": "sun_solaris/Solaris/2.2/SPARC/Solaris_2.2.img"},
    "solaris2_1_sparc.iso": {
        "title": "Solaris 2.1 SPARC, Software CD", "content": "iso", "size": 298168320,
        "sha256": "1a291b278ca84f219c4843c0aeaaf8c1042387ca8b17f26f78048491dde5ec0f",
        "lab": "sun_solaris/Solaris/2.1/SPARC/solaris2_1_sparc.iso"},
    "solaris2.5_sparc.iso": {
        "title": "Solaris 2.5 HW 1/96 SPARC, Software CD", "content": "iso", "size": 378101760,
        "sha256": "33f7b716af2354725c510b54e9e5f1bf7962352302137604e7c3570941b22259",
        "lab": "sun_solaris/Solaris/2.5/SPARC/solaris2.5_sparc.iso"},
    "Sol7.399InstallationSparc.iso": {
        "title": "Solaris 7 3/99 SPARC, Installation CD", "content": "iso", "size": 588800000,
        "sha256": "3fe59c14307b924d40033f0f3a362c4384b4738a5a365a2f319d96883610c35d",
        "lab": "Sol7.399InstallationSparc.iso"},
    "sun-solaris-8-0101-installation-sparc.iso": {
        "title": "Solaris 8 1/01 SPARC, Installation CD", "content": "iso", "size": 584232960,
        "sha256": "d01915baa0503ad21fd9b99e0684e1231200ca3295e84f60a1bf310a956d51d4",
        "lab": "sun-solaris-8-0101-installation-sparc.iso"},
    "sun-solaris-8-0101-software-cd1-sparc.iso": {
        "title": "Solaris 8 1/01 SPARC, Software CD 1 of 2", "content": "iso", "size": 578023424,
        "sha256": "d50e437d82c96a906833fca182f813035d766b1645491eb06b221826ef9f39c8",
        "lab": "sun-solaris-8-0101-software-cd1-sparc.iso"},
    "sun-solaris-8-0101-software-cd2-sparc.iso": {
        "title": "Solaris 8 1/01 SPARC, Software CD 2 of 2", "content": "iso", "size": 214757376,
        "sha256": "1b6fafd007673f924dc40103b3d2c565342b287d6ff8ad53ac07e1b4b73b44d4",
        "lab": "sun-solaris-8-0101-software-cd2-sparc.iso"},
    "SOL_9_SPARC_DVD.iso": {
        "title": "Solaris 9 SPARC, DVD", "content": "iso", "size": 3368878080,
        "sha256": "feb49d1fa21227a1493b5b4a083b2ca12e60577ccd84e4a22b5d3b86fd209911",
        "lab": "SOL_9_SPARC_DVD.iso"},
    "Sol8.0202.Sparc.iso": {
        "title": "Solaris 8 2/02 SPARC, Installation CD", "content": "iso", "size": 584232960,
        "sha256": "82256fd48d4913332ecdfb5214965f869e7b2df3c8714d11815fc2d30c4fb8d9",
        "lab": "Solaris_8_0202_Bonus/Sol8.0202.Sparc.iso"},
    "Sol8.0202.Sparc-Software_1of2.iso": {
        "title": "Solaris 8 2/02 SPARC, Software CD 1 of 2", "content": "iso", "size": 655011840,
        "sha256": "79b9a265fc13d6fd3c6f9acb0bf48371372ba562d2cf8f4f3ed79a6363d4e5fe",
        "lab": "Solaris_8_0202_Bonus/Sol8.0202.Sparc-Software_1of2.iso"},
    "Sol8.0202.Sparc-Software_2of2.iso": {
        "title": "Solaris 8 2/02 SPARC, Software CD 2 of 2", "content": "iso", "size": 217231360,
        "sha256": "3d22d0782314d13d4fa6af5f47e7c7ff6723e49e316fb0f121499d4aa890f74f",
        "lab": "Solaris_8_0202_Bonus/Sol8.0202.Sparc-Software_2of2.iso"},
    "solaris-2.9-sparc.iso": {
        "title": "Solaris 9 9/05 SPARC, DVD", "content": "iso", "size": 3104112640,
        "sha256": "a7c3c20a95afc7124e5b7f0837ba9fb5c4167a7a4c76199390325062c983095d",
        "lab": "solaris-2.9-sparc/solaris-2.9-sparc.iso"},
    "sol-10-u11-ga-sparc-dvd.iso": {
        "title": "Solaris 10 1/13 (u11) SPARC, DVD", "content": "iso", "size": 2314731520,
        "sha256": "b1df86b976282145fd317d9def4efc27d7d64589f5542184a3e781c0787cf02b",
        "lab": "sol-10-u11-ga-sparc-dvd.iso"},
    "sunos_4.1.4_install.iso": {
        "title": "SunOS 4.1.4 (Solaris 1.1.2) install CD, raw BIN (2352-byte sectors)", "content": "iso",
        "size": 378178080, "sha256": "6088d836cf582128cdd69661c4b62399fbd6f4db9b817188b2d1509cebbb5f48",
        "lab": "sunos_4.1.4_install.iso"},
    # The same CD as a plain image: the 2048 data bytes of each 2352-byte Mode 1 sector of the BIN above
    # (`lab.py media sunos414-ss5 --convert <the BIN>` writes it; install.convert_medium).
    "sunos414-cd.iso": {
        "title": "SunOS 4.1.4 install CD, 2048-byte sectors (from sunos_4.1.4_install.iso)", "content": "iso",
        "size": 329297920, "sha256": "7b9b092a63bf5dde9f09eea25614c6da58e5c065758a8c24b96be1574bcaa0c8",
        "lab": "sunos414-cd.iso", "from": {"name": "sunos_4.1.4_install.iso", "convert": "bin2352"}},
    # SunOS 4.1.3_U1B (Solaris 1.1.1B): a plain image with 2048-byte sectors (no conversion), from the
    # lab host's .gz (gunzip -k)
    "sunos_4.1.3U1B.iso": {
        "title": "SunOS 4.1.3_U1B (Solaris 1.1.1B) install CD", "content": "iso", "size": 335851520,
        "sha256": "37bbb203e0e4267bb0977aa9237e777bdda840b03cb5a6044cf777bfe8ebb202",
        "lab": "sunos_202004/SunOS/SPARC/4.1.3U1B/sunos_4.1.3U1B.iso"},
    # SunOS 4.1.3 (Solaris 1.1): a plain image with 2048-byte sectors (no conversion)
    "Solaris_1.1.img": {
        "title": "SunOS 4.1.3 (Solaris 1.1) install CD", "content": "iso", "size": 325693440,
        "sha256": "66e076811d8a72554363f3a8831bbd648e0853272f9baab04912d0c30f41c5f1",
        "lab": "sunos_202004/SunOS/SPARC/4.1.3/Solaris_1.1.img"},
    # SunOS 4.1.2 (Solaris 1.0.1): a plain image with 2048-byte sectors (no conversion)
    "sunos_4.1.2.iso": {
        "title": "SunOS 4.1.2 (Solaris 1.0.1) install CD", "content": "iso", "size": 281128960,
        "sha256": "8190a3b937151b3ee244189082feff068563d122d152ce8ff33dfccb4ca34b2d",
        "lab": "sunos_202004/SunOS/SPARC/4.1.2/sunos_4.1.2.iso"},
    "NetBSD-11.1-sparc64.iso": {
        "title": "NetBSD 11.1 sparc64 install CD (cdn.netbsd.org)", "content": "iso", "size": 694026240,
        "sha256": "a782b26be57325c8419fdb02030ea4e686a6ccf097baad2dae0a1a0c39e96f4e",
        "lab": "other-os/NetBSD-11.1-sparc64.iso",
        # freely redistributable: tests/test_netbsd.py downloads it in CI and checks the size, the
        # sha256 and the sha512, which is the release's own (images/SHA512)
        "sha512": "d9be94e0148c75b17e6eccf7477ef4d6edfe3dbdabda74fdb180519ce7fe5d9ce"
                  "7cce46fb2b7680822fb8ff554546b9f1e38731593c0cde2dc011bd0279b695e",
        "url": "https://cdn.netbsd.org/pub/NetBSD/NetBSD-11.1/images/NetBSD-11.1-sparc64.iso"},
    "NetBSD-11.1-sparc.iso": {
        "title": "NetBSD 11.1 sparc install CD (cdn.netbsd.org)", "content": "iso", "size": 367329280,
        "sha256": "4a8985ecf7d21dad66c34c184d1535a9f901ee4ccc4d962c37558545b63b4636",
        "lab": "other-os/NetBSD-11.1-sparc.iso",
        "sha512": "14412ae66e29682e59b693ecc6bfcf1637ecec0c27f9d2e04ff0031c43ffb38d"
                  "d5c3ff76553408e92e6813ca3af2e7e37a258eeeb2bb3f28007b12dc188d3cc8",
        "url": "https://cdn.netbsd.org/pub/NetBSD/NetBSD-11.1/images/NetBSD-11.1-sparc.iso"},
    # NetBSD 9.3: the release moved to archive.netbsd.org (both SHA512s match its images/SHA512)
    "NetBSD-9.3-sparc64.iso": {
        "title": "NetBSD 9.3 sparc64 install CD (archive.netbsd.org)", "content": "iso", "size": 366673920,
        "sha256": "0db1b0bcde6c718d3f97fcade7d7dc31c030ab696d989ca45b431b8ac4d78a29",
        "lab": "other-os/NetBSD-9.3-sparc64.iso",
        "sha512": "3eae3c099d12f911a1dbf148b82784880e73467d461fb282a8b48051803a8099"
                  "5e9069ded72230fc51ea7fa86c24675ae9e1be99e8dfda64d15884c4268d5734",
        "url": "https://archive.netbsd.org/pub/NetBSD-archive/NetBSD-9.3/images/NetBSD-9.3-sparc64.iso"},
    "NetBSD-9.3-sparc.iso": {
        "title": "NetBSD 9.3 sparc install CD (archive.netbsd.org)", "content": "iso", "size": 270991360,
        "sha256": "cc60918c249c7382b418c7a7da8040298ccef201d65087de12f0ed49629fa91e",
        "lab": "other-os/NetBSD-9.3-sparc.iso",
        "sha512": "d6b024e97910ed670c771ddc81b969a406a38f1df17b024901ca51400a3e3eb7"
                  "514b62960c596d952b38f48d2f1df986eda9a1a6bc8889281a92fe07b41d3b4b",
        "url": "https://archive.netbsd.org/pub/NetBSD-archive/NetBSD-9.3/images/NetBSD-9.3-sparc.iso"},
    "install80.iso": {
        "title": "OpenBSD 8.0 sparc64 install CD (cdn.openbsd.org)", "content": "iso", "size": 467599360,
        "sha256": "b8a80e5a10424ef32863d28dac7ae343666adfcfe0bbdfb4fc0230c130a560cb",
        "lab": "other-os/openbsd8.0/install80.iso",
        # freely redistributable; the sha256 is the one in the release's SHA256 file
        "url": "https://cdn.openbsd.org/pub/OpenBSD/8.0/sparc64/install80.iso"},
    # FreeBSD 12.4, the last release with sparc64 (the branch is end of life); size and sha256 as in the
    # release's CHECKSUM.SHA256-FreeBSD-12.4-RELEASE-sparc64, the sha512 its CHECKSUM.SHA512. The
    # bootonly CD (263782400 bytes, sha256 0adb1cccd0ccde4438886dcfd8bddbc4cfc12c6a961ab1a8af08d449628fe0cb)
    # boots to bsdinstall too but has no sets (it would fetch them)
    "FreeBSD-12.4-RELEASE-sparc64-disc1.iso": {
        "title": "FreeBSD 12.4-RELEASE sparc64 disc1 (ftp-archive.freebsd.org)", "content": "iso",
        "size": 640942080, "sha256": "72abeb51bae9680b8354a623fcddadf98c67ae706c15f7e80054e1ba7764aaa9",
        "lab": "other-os/freebsd12.4/FreeBSD-12.4-RELEASE-sparc64-disc1.iso",
        "sha512": "8d5cd28684e04dc58de357238a87b509a7bcb3d939476a195835bc8b8cdd76ad"
                  "65642638a20f887199eb97277965db73a1093e58673940cbc416d328c7c067f9",
        "url": "http://ftp-archive.freebsd.org/pub/FreeBSD-Archive/old-releases/ISO-IMAGES/12.4/"
               "FreeBSD-12.4-RELEASE-sparc64-disc1.iso"},
    # OpenBSD 5.9, the last release with the sparc (sun4m) port: its CD boots bsd.rd only (the release
    # has no install CD with the sets for sparc), so the sets come from a second CD made on the node from
    # the release's files (`lab.py media openbsd59-ss5 --convert <the release's directory>`). Sizes and
    # sha256 as in the release's signed SHA256 (the official EU mirror keeps the old releases)
    "cd59.iso": {
        "title": "OpenBSD 5.9 sparc boot CD (bsd.rd; ftp.eu.openbsd.org)", "content": "iso", "size": 4048896,
        "sha256": "34fb9b618b8d36bd7425e4505f1604f1bd23e1795b41bb19dc2cb9958fccc330",
        "lab": "other-os/openbsd5.9/cd59.iso",
        "url": "https://ftp.eu.openbsd.org/pub/OpenBSD/5.9/sparc/cd59.iso"},
    "openbsd59-sparc-sets.iso": {
        "title": "OpenBSD 5.9 sparc sets CD (bsd, bsd.rd, base, comp, man, game, SHA256.sig; made from the"
                 " release's files)",
        "content": "iso", "size": 116387840,
        "sha256": "d1bd7d02404299396b57c3ed39e4c1fc928d9c1743e6702e10c11dcd05d8c6af",
        "lab": "openbsd59-sparc-sets.iso",  # not on the lab host: pve_matrix.py makes it from "dir"
        "from": {"convert": "openbsd-sets", "dir": "other-os/openbsd5.9",
                 "url": "https://ftp.eu.openbsd.org/pub/OpenBSD/5.9/sparc/",
                 "files": {
                     "bsd": (3561739, "b9ac44a58d8e6fbb2dfc34ab46e52d56169162da4f0974113426cc58f34f38ae"),
                     "bsd.rd": (3504248, "6cb41aecf52926f2e1b9ab55eaeff2e5fff59c2cd8c2699b6875bb5af9b1ff5f"),
                     "base59.tgz": (50438928, "751a6531b1e9d34508288013bf329ee4c3b0038bc5ac919234c598a9c69bf4fd"),
                     "comp59.tgz": (46930332, "0bde8eab2e4d1ae01f61de3a4c0487106a114c2438755d0fea60f4fd52fe2469"),
                     "man59.tgz": (8994056, "5b2b14c5f83733c75eda3eb652f722765b20685f1da617be83d941fe318ab98b"),
                     "game59.tgz": (2838173, "c6217de3f64975077de376cff32dfc0002276b306b404abd67abfcca9ca5e517"),
                     # the signed list the installer checks the sets with, and the install notes (it
                     # asks before using a directory without them)
                     "SHA256.sig": (1802, "ddd3e98d4e8b74f1ddcba839e89eeddd8669b3cf97d8054b312a82a456bf4839"),
                     "INSTALL.sparc": (65874, "69113f6dab24e4ac79db8a3a80c4b341da312939f3cc75850803ce3c696bc3cf")}}},
    "redhat-6.2-sparc.iso": {
        "title": "Red Hat Linux 6.2 for SPARC, install CD", "content": "iso", "size": 623771648,
        "sha256": "74bdc6de56d3120f05372232cd4dae313d015e62be4b359672d9f8edca300987",
        "lab": "other-os/redhat-6.2-sparc.iso"},
    # The owner's own collection of SVR4 packages for Solaris 2.6 (GNU and other free tools, all with
    # BASEDIR /usr/local) on a CD image of his: a local-only medium for `lab.py install --post-install
    # sun26gnu` (POST_INSTALL). No URL, never in CI or a published recording; only its gnu/pkgs
    # directory is used (the image also has Sun patches and third-party apps, left alone).
    "sun26gnu.iso": {
        "title": "Solaris 2.6 GNU package collection (the owner's local CD image)", "content": "iso",
        "size": 287309824, "sha256": "7630cbd8866bdf644c931c599b64b467ed88b58836073d84ca13a16d5b80c366",
        "lab": "sun26gnu.iso", "local_only": True},
    # A larger CD of the same kind, made in the lab from Sunfreeware's Solaris 2.6 datastreams (112
    # packages) and the lab's own GCC 7.5.0 (toolchain/README.md, one package per release), free
    # software only: `lab.py install --post-install wsh-sol-apps`. Local only as well. ORDER (dependency
    # order; UltraSPARC-only and one-release packages marked), README.TXT, MANIFEST.TXT (each
    # package's source and sha256) and install.sh, for use by hand, are next to its pkgs directory.
    "wsh-sol-apps.iso": {
        "title": "Free software packages for Solaris 2.6 and 7 (a CD made in the lab, local only)", "content": "iso",
        "size": 1302458368, "sha256": "bbda41578a7ed74b575019412412733fee187c600d2eae292bd0d3e764e9d4c4",
        "lab": "wsh-sol-apps.iso", "local_only": True},
    "debian-40r9-sparc-netinst.iso": {
        "title": "Debian GNU/Linux 4.0r9 (etch) sparc netinst CD", "content": "iso", "size": 146124800,
        "sha256": "91aeb8639d53252215c99b69fa07ef1ae0e2bafec1c3c77fdfb9094327dd3afd",
        "lab": "other-os/debian-40r9-sparc-netinst.iso",
        "url": "https://cdimage.debian.org/mirror/cdimage/archive/4.0_r9/sparc/iso-cd/debian-40r9-sparc-netinst.iso"},
    # The debian-ports sparc64 netinst snapshot of 2026-06-11 (Linux 7.0.12, GRUB 2.14), saved under its date;
    # the sha256 is the one in the snapshot's SHA256SUMS (debian-13.0.0-sparc64-NETINST-1.iso there)
    "debian-13.0.0-sparc64-NETINST-1-2026-06-11.iso": {
        "title": "Debian 13 (debian-ports, sid) sparc64 netinst CD, snapshot of 2026-06-11", "content": "iso",
        "size": 344315904,
        "sha256": "b75e1b64544b534453c2442f57649579641d8db9eea464f5dcc9174cf3697fb6",
        "lab": "other-os/debian-13.0.0-sparc64-NETINST-1-2026-06-11.iso",
        "url": "https://cdimage.debian.org/cdimage/ports/snapshots/2026-06-11/debian-13.0.0-sparc64-NETINST-1.iso"},
    # the release's SHA256SUMS and SHA512SUMS, both signed by the Debian CD signing key (checked with gpgv
    # against debian-keyring's role keys)
    "debian-7.11.0-sparc-CD-1.iso": {
        "title": "Debian GNU/Linux 7.11.0 (wheezy) sparc CD 1", "content": "iso", "size": 679512064,
        "sha256": "1a895390dd946ac11060ee057c785f8d37bb6293bc60405782de8a782d40db8e",
        "lab": "other-os/debian-7.11.0-sparc-CD-1.iso",
        "url": "https://cdimage.debian.org/cdimage/archive/7.11.0/sparc/iso-cd/debian-7.11.0-sparc-CD-1.iso"},
    "tribblix-sparc-0m34.iso": {
        "title": "Tribblix m34 SPARC live/install CD (iso.tribblix.org)", "content": "iso", "size": 710717440,
        "sha256": "afc1b115633c5a3c63bb683c0608fd22c41568eb5909f09556e045caa04aa323",
        "lab": "other-os/tribblix-sparc-0m34.iso",
        # open source (illumos, CDDL); the download page publishes its SHA-1 (f76238cf...5ca9)
        "url": "https://iso.tribblix.org/iso/tribblix-sparc-0m34.iso"},
    # NeXT's CDs carry a Sun label (OBP and OpenBIOS boot them) and a NeXT 4.3BSD file system with
    # 2048-byte sectors. Commercial media: no URL.
    "nextstep33_risc.iso": {
        "title": "NeXTSTEP 3.3 User CD for SPARC and PA-RISC", "content": "iso", "size": 369573888,
        "sha256": "19dae66e6623a034508097117036371f22b4a3d220a44baead904c343a1f09ea",
        "lab": "other-os/nextstep33_risc.iso"},
    # despite its name, the User CD also carries the SPARC and m68k versions (a three-way kernel)
    "Openstep-4.2-Intel-User.iso": {
        "title": "OPENSTEP 4.2 for Mach User CD (Intel, SPARC and m68k)", "content": "iso", "size": 512180224,
        "sha256": "b2b38021a6e169a1a614e5e7700655e1b77d35e3f7d1062aa3f760242a6b7d3d",
        "lab": "other-os/Openstep-4.2-Intel-User.iso"},
    # The Plan 9 Foundation's history archive (https://9p.io/plan9/download/history/, plan9-2e.iso.bz2,
    # whose sha256 is in that directory's sha256sum.txt); this is the decompressed CD. MIT licence.
    "plan9-2e.iso": {
        "title": "Plan 9 from Bell Labs, 2nd Edition (1995)", "content": "iso", "size": 393494528,
        "sha256": "a6ce8327ef878c4cc60502453213851ef887c4a958ed439035cf92eac1979c60",
        "lab": "other-os/plan9-2e.iso"},
}

# `lab.py install --post-install <bundle>`: SVR4 packages from a CD added to an installed Solaris
# target after its first boot (install.PostInstall, scenarios/solaris-post-install.py): the CD is in
# `drive` for that phase only, every datastream in `dir` goes through `pkgadd -n -a <admin file>`
# onto `basedir`, which must be the data disk (--data-disk, mounted there; /usr has ~70 MB free on
# the 3G and 9G layouts). `targets`: where it was tested; `shell`: what --local-env makes the user's
# login shell; `check`: (command, regex) pairs the --check boot runs and expects. Optional: `order`, a
# file on the CD with one `<datastream> <package> any|ultra|5.N` line per package, in dependency order
# (without it: every file of `dir`, by name), whose "ultra" packages are left out unless the machine
# is sun4u, those with a SunOS release (5.6) unless the guest runs that one, and whose datastreams pkgadd unpacks on `basedir`; `ide_drive`: the CD's drive on the
# targets with IDE disks (sun4u), for a bundle that is offered there; `compile`: the `packages` of the
# target's own install CD (--packages) that the bundle's compiler needs; when all of them are asked for,
# the packages boot also runs the `after` commands of the CD's product directory (one console line
# each, in one shell; each must exit 0) and --check adds the `check` pairs.
# The CD's GCC 7.5.0 (toolchain/README.md, "Packages for the CD"): one package per release, both here
GCC75 = "/usr/local/gcc-7.5.0"
# its include-fixed made from the guest's own headers. An older image of the CD (only with
# --allow-untested-media) has no 7.5.0: the scenario's error then shows this command
GCC75_AFTER = [f"test -x {GCC75}/bin/gcc || (echo 'no GCC 7.5.0: an older wsh-sol-apps.iso'; exit 1)",
               f"{GCC75}/libexec/gcc/*/7.5.0/install-tools/mkheaders {GCC75} > /var/sadm/wsh-lab-mkheaders75.log 2>&1"]

POST_INSTALL = {
    "sun26gnu": {
        "title": "GNU and other free tools for Solaris 2.6 (bash, coreutils, vim, wget, ...) under /usr/local",
        "medium": "sun26gnu.iso", "drive": "scsi5", "dir": "gnu/pkgs", "basedir": "/usr/local",
        "min_data_disk": 1, "timeout": 5400, "shell": "/usr/local/bin/bash",
        "targets": ["sol26-ss5", "sol26-ss20", "sol7-ss5", "sol7-ss20"],  # 2026-11-18, with --check
        "check": [("/usr/local/bin/bash --version | head -1", r"GNU bash, version \d"),
                  ("/usr/local/bin/vim --version | head -1", r"VIM - Vi IMproved \d"),
                  ("/usr/local/bin/wget --version | head -1", r"GNU Wget \d")],
    },
    "wsh-sol-apps": {
        "title": "Free software for Solaris 2.6 and 7 (shells, GNU tools, gcc, perl, python, openssh, ...) under /usr/local",
        "medium": "wsh-sol-apps.iso", "drive": "scsi5", "ide_drive": "ide3", "dir": "pkgs", "order": "ORDER",
        "basedir": "/usr/local", "min_data_disk": 2, "timeout": 14400, "shell": "/usr/local/bin/bash",
        "targets": ["sol26-ss5", "sol26-ss20", "sol7-sun4u"],  # 2026-12-26 (README.md, "wsh-sol-apps")
        "check": [("/usr/local/bin/bash --version | head -1", r"GNU bash, version \d"),
                  ("/usr/local/bin/gcc --version | head -1", r"gcc \(GCC\) \d"),
                  ("/usr/local/bin/perl -v | head -2", r"This is perl, v\d"),
                  ("/usr/local/bin/python -V 2>&1", r"Python \d"),
                  # openssl's own RPATH lacks /usr/local/lib (libgcc_s)
                  ("LD_LIBRARY_PATH=/usr/local/lib /usr/local/ssl/bin/openssl version", r"OpenSSL \d"),
                  ("/usr/local/bin/ssh -V 2>&1", r"OpenSSH_\d"),
                  ("/usr/local/bin/irc -v", r"ircII version \d"),
                  ("/usr/local/bin/links -version", r"Links \d"),
                  ("/usr/local/bin/hexedit --help 2>&1", r"usage: hexedit \[")],
        "compile": {
            # headers; values-Xa.o (every link needs it) and the static libraries; math.h's floatingpoint.h.
            # as: the bundle's GNU as (SUNWsprot has Sun's, which gcc then takes); ld is Sun's (SUNWtoo)
            "packages": ["SUNWhea", "SUNWarc", "SUNWlibm"],
            # The gcc package's "fixed" headers and libstdc++ are 2.6's. On 7: mkheaders makes the headers
            # again from /usr/include (it drops f77's g2c.h); 7's wchar.h has an mbstate_t (2.6's has
            # none), which must be the one, by name, that libstdc++ was built with
            "after": {"Solaris_2.6/Product": GCC75_AFTER, "Solaris_2.7/Product": [
                "V=sparc-sun-solaris2.6/3.4.6; I=/usr/local/lib/gcc/$V/include; C=/usr/local/include/c++/3.4.6",
                "cp $I/g2c.h /tmp/g2c.h",
                "SHELL=/sbin/sh /sbin/sh /usr/local/libexec/gcc/$V/install-tools/mkheaders > /var/sadm/wsh-lab-mkheaders.log 2>&1",
                "mv /tmp/g2c.h $I/g2c.h",
                "(echo '#ifdef __cplusplus'; echo '#define __mbstate_t mbstate_t'; echo '#endif'; cat $I/wchar.h) > /tmp/wchar.h",
                "mv /tmp/wchar.h $I/wchar.h",
                "echo '#define _GLIBCXX_HAVE_MBSTATE_T 1' >> $C/sparc-sun-solaris2.6/bits/c++config.h", *GCC75_AFTER]},
            # sh's echo expands \n, so none in the sources; 6*7 keeps the result out of the echoed command
            "check": [("""cd /tmp; (echo '#include <stdio.h>'; echo 'int main(){printf("cc-%d",6*7);puts("");return 0;}') > cc.c;"""
                       " /usr/local/bin/gcc -o cc.x cc.c && ./cc.x; rm -f cc.*", r"cc-42"),
                      ("""cd /tmp; (echo '#include <iostream>'; echo 'int main(){std::cout<<"cxx-"<<6*7<<std::endl;}') > cc.cc;"""
                       " /usr/local/bin/g++ -Wl,-R/usr/local/lib -o cc.x cc.cc && ./cc.x; rm -f cc.*", r"cxx-42"),
                      # GCC 7.5.0. C++11: std::cout (needs libstdc++'s static constructors run), a thread, a lambda;
                      # C++17: optional, class template deduction, structured bindings. Each source in a line of its own
                      ("cd /tmp; (echo '#include <stdio.h>'; echo 'int main(){printf(\"c75-%d\",6*7);puts(\"\");return 0;}') > cc.c;"
                       f" {GCC75}/bin/gcc -o cc.x cc.c && ./cc.x", r"c75-42"),
                      ("(echo '#include <iostream>'; echo '#include <thread>'; echo 'int main(){int x=6;std::thread t([&]{x*=7;});"
                       "t.join();std::cout<<\"cxx11-\"<<x<<std::endl;}') > cc.cc; echo source-$?", r"source-0"),
                      (f"G={GCC75}; $G/bin/g++ -std=c++11 -pthreads -Wl,-R$G/lib -o cc.x cc.cc && ./cc.x", r"cxx11-42"),
                      ("(echo '#include <optional>'; echo '#include <cstdio>'; echo 'int main(){std::optional<int> o{42};"
                       "if(auto [a,b]=std::pair{*o,1};b)std::printf(\"cxx17-%d%c\",a,10);}') > cc.cc; echo source-$?", r"source-0"),
                      ("$G/bin/g++ -std=c++17 -Wl,-R$G/lib -o cc.x cc.cc && ./cc.x; rm -f cc.*; cd /", r"cxx17-42")]},
    },
}


def bundle_drive(bundle, target):
    """The drive of a POST_INSTALL bundle's CD on a target: `ide_drive` where the disks are IDE (sun4u),
    None when the bundle has none."""
    return bundle.get("ide_drive") if target["disk"]["bus"].startswith("ide") else bundle.get("drive")


# The geometry of the lab's SUN2.9G disk template (sparc-SUN2.9G.raw.template.xz, the sparc guide's
# "Disks"): `sunlabel.label(**SUN29G)` writes the same label sector. Slices as the template has them;
# the installer's auto-layout replaces them.
SUN29G = {"name": "SUN2.9G", "ncyl": 2734, "acyl": 2, "pcyl": 3500, "heads": 21, "sectors": 99, "rpm": 5400,
          "parts": [(2, 0, 0, 195426), (3, 1, 94, 390852), (5, 1, 0, 5683986), (0, 0, 0, 0), (0, 0, 0, 0),
                    (0, 0, 0, 0), (4, 0, 282, 5097708), (0, 0, 0, 0)]}  # (tag, flag, start cyl, blocks)

# The lab's ~9 GB template (sparc-Qemu9G.raw.template.xz, an 8 GiB image; the owner set its
# geometry up with a sector calculator): `sunlabel.label(**QEMU8G)` writes the same label sector.
# 16202 data + 2 alternate cylinders of 16 heads x 60 sectors = 15556800 sectors (7.42 GiB); pcyl in
# the label is 16204 (the sparc guide's "custom type" lists 16200/2/16202, two fewer: the template
# is what was tested). Slices as the template has them; the installer's auto-layout replaces them.
QEMU8G = {"name": "QEmu8G", "ncyl": 16202, "acyl": 2, "pcyl": 16204, "heads": 16, "sectors": 60, "rpm": 3600,
          "parts": [(2, 0, 0, 263040), (3, 1, 274, 263040), (5, 1, 0, 15553920), (0, 0, 0, 0), (0, 0, 0, 0),
                    (0, 0, 0, 0), (4, 0, 548, 15027840), (0, 0, 0, 0)]}

# The disk sizes `lab.py install --disk-size` offers, by the names of the templates they come from:
# the image size (GiB), the label sunlabel.write_disk() writes (the template's, byte for byte,
# including the backup labels in the last track) and the template it matches.
DISKS = {
    "3G": {"size": 3, "geometry": SUN29G, "template": "sparc-SUN2.9G.raw.template.xz"},
    "9G": {"size": 8, "geometry": QEMU8G, "template": "sparc-Qemu9G.raw.template.xz"},
}

# How far --disk-size goes where any size is taken (README.md, "Free disk sizes", has the sources). A
# target's own "tested" in it: the sizes that were installed in a guest; others get a note in the log.
FREE_SCSI = {"max": 1023, "why": "a Sun label and ufs end at 1 TB"}
FREE_VDISK = {**FREE_SCSI, "blank": "vdisk"}
FREE_IDE = {"max": 127, "why": "Solaris's IDE driver has 28-bit block numbers, 128 GiB", "blank": "ide"}
FREE_IDE_SOL7 = {"max": 31, "why": "Solaris 7 takes IDE disks up to 32 GB"}

# SUN2.9G with slice g cut to 1000 cylinders (1015 MiB): SunOS 4 file systems stop at 2 GB, and
# suninstall's Quick install with "preserve the data partitions" newfs's a and g as the label has them
# (a: / 95 MB, b: swap 190 MB, g: /usr). The rest of the disk is left unused.
SUN29G_SUNOS4 = {**SUN29G, "parts": SUN29G["parts"][:6] + [(4, 0, 282, 1000 * 21 * 99)] + SUN29G["parts"][7:]}


def sun_disk(*sizes, bus="scsi3", free=None):
    """A Sun-labelled first disk tested with these DISKS (the first is the default); `free`: other sizes too."""
    return {"bus": bus, "label": "sun", "size": DISKS[sizes[0]]["size"], "geometry": DISKS[sizes[0]]["geometry"],
            "sizes": list(sizes), **({"free": free} if free else {})}


SPARC32 = {"arch": "sparc", "bios": "openbios-sparc32", "ostype": "solaris", "net0": "lance",
           "serial0": "socket", "vga": "serial0"}  # the text installer runs on ttya (no framebuffer)
# The sparc64 profile for Solaris on sun4u (sol10-sun4u's): 1 GB, sunhme, the console on ttya
SUN4U_SOLARIS = {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 1024,
                 "ostype": "solaris", "net0": "sunhme", "serial0": "socket", "vga": "serial0"}
# The Sun Ultra 2: one CPU, its own NIC, the console on ttya; bios is Sun's OpenBoot 3.25, the only one it takes
ULTRA2 = {"arch": "sparc64", "machine": "ultra2", "bios": "ultra2-obp-3.25.bin", "memory": 1024,
          "net0": "sunhme", "serial0": "socket", "vga": "serial0"}

# --packages from the install CD (os_packages): the product directory of each release's Software CD
# and its TCX packages (SUNWtcx is per platform, SUNWtcx.m: solaris-tcx-packages.py)
SOL26_PACKAGES = {"medium": "solaris_2.6_598_sparc.iso", "product": "Solaris_2.6/Product",
                  "tcx": ["SUNWtcx.m", "SUNWtcxow", "SUNWtcxu"], "timeout": 2400}
SOL7_PACKAGES = {**SOL26_PACKAGES, "medium": "Sol7.399InstallationSparc.iso", "product": "Solaris_2.7/Product"}
SOL7_SUN4U_PACKAGES = {k: v for k, v in SOL7_PACKAGES.items() if k != "tcx"}  # sun4u has no TCX
# Solaris 8 on sun4u: Software 1 of 2 (the End User install's second medium) has the packages; the
# End User install has the m64's kernel driver (SUNWm64, SUNWm64x) but not its X module, which
# --vga ati adds (without it Xsun stops: "The loadable module for the display device SUNWm64 is not
# installed"; submodules/SPARC.md, "The ATI Rage Pro in qemu-server")
SOL8_SUN4U_PACKAGES = {"medium": "Sol8.0202.Sparc-Software_1of2.iso", "product": "Solaris_8/Product",
                       "ati": ["SUNWm64w", "SUNWm64cf"], "timeout": 2400}

# --layout: what the installer wants per file system (`min`, MB, for the target's software group; / as it is
# with the others in slices of their own: Web Start's "Minimum Size", read in its layout menu on
# 2026-12-30), and the swap of its automatic layout. Together they are the automatic layout's /.
# A target with an older release or a smaller software group has the same values: more than it needs.
# 2.6 and 7: the "Customize Disk" screen's Minimum. Their own swap follows the memory (148 MB with 256).
# Of a 2500 MB swap slice Solaris 7 and 8 on sun4m used 2048 (`swap -l`); the same limit for 2.6, 7 on sun4u and
# Solaris 9 on sun4m.
# Solaris 8 makes the swap slice before the rest and takes no less than `swap_min` (352 on the SS-20).
# On sun4m Solaris 9's installation refuses a / that ends beyond 4 GB ("exceeds allowable cylinder for this
# system"). 2.6, 7 and 8 say nothing; the same limit for them.
SOL7_LAYOUT = {"swap": 256, "swap_max": 2048, "min": {"/": 21, "/usr": 222, "/var": 6, "/opt": 8}}  # End User
SOL8_LAYOUT = {"swap": 512, "swap_first": True, "swap_min": 384,
               "min": {"/": 82, "/usr": 1118, "/var": 32, "/opt": 17}}  # 2/02, Entire
SOL9_LAYOUT = {"swap": 512, "min": {"/": 113, "/usr": 973, "/var": 36, "/opt": 15}}  # 9/05, End User
SUN4M = {"root_end": 4096, "swap_max": 2048}
SOL10_LAYOUT = {"swap": 1024, "min": {"/": 602, "/usr": 4392, "/var": 158, "/opt": 158}}  # 1/13, Entire

SOLARIS_SCRIPTED = {
    "method": "scripted",
    # solaris-install-serial.py's defaults: End User System Support, auto-layout, Networked with a
    # static address, no name service, time zone MET, manual reboot (it halts at the end)
    # retry_on: a boot of the CD that hangs before the installer's first prompt (QEMU's ESP deadlock,
    # SPARC.md "The ESP deadlock"; sol23-ss20 in install matrix run 44533778163) fails within
    # FIRST_PROMPT_TIMEOUT and gets one more boot: nothing is on the disk yet
    "install": {"scenario": "solaris-install-serial.py", "vars": {}, "timeout": 3600,
                "retry_on": "before the installer"},
    "firstboot": {"scenario": "solaris-firstboot.py", "vars": {}, "timeout": 1800},
    "check": {"scenario": "solaris-boot-disk.py", "vars": {}, "timeout": 1200},
    "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
    # The installer sets the static address (it has no DHCP choice); the first boot writes /etc/netmasks,
    # /etc/defaultrouter, /etc/resolv.conf and nsswitch.conf, or /etc/dhcp.le0 (solaris-firstboot.py)
    "network": "le0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
    "net_modes": ["static", "dhcp"],
}

NETBSD_SCRIPTED = {
    "method": "scripted",
    # the install scenario per target (netbsd-install-sparc64.py, netbsd-install-sparc.py); the first
    # boot sets root's password, the marker, /etc/myname and the network, then `halt -p`
    "firstboot": {"scenario": "netbsd-firstboot.py", "vars": {}, "timeout": 1200},
    "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
    "network": "le0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
    "net_modes": ["static", "dhcp"],
    # dhcpcd sends no host name by default and keeps /etc/myname
    "dhcp_note": "router and name servers from the DHCP server; the host name stays as installed (/etc/myname)",
}


# Red Hat Linux 6.2: anaconda reads a kickstart file from the answer CD (`answers`: made on the node,
# answer_media.py, in that drive for the install phase only); the first boot sets root's password,
# the marker, the router and DNS, the optional user (redhat-firstboot.py)
REDHAT_UNATTENDED = {
    "method": "unattended",
    "install": {"scenario": "redhat-install-sparc.py", "vars": {}, "timeout": 3600,
                "answers": {"format": "kickstart", "drive": "scsi5"}},
    "firstboot": {"scenario": "redhat-firstboot.py", "vars": {}, "timeout": 1200},
    "check": {"scenario": "redhat-boot-disk.py", "vars": {}, "timeout": 900,
              "commands": "uname -a; hostname; cat /etc/wsh-lab-target; df -k; /sbin/fdisk -l /dev/sda;"
                          " /sbin/ifconfig -a; /sbin/route -n; cat /etc/resolv.conf 2>/dev/null"},
    "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
    "nic": "eth0",
    # the kickstart file sets the address and netmask (ifcfg-eth0); the first boot the host name
    # (/etc/sysconfig/network, /etc/hosts), GATEWAY= and /etc/resolv.conf
    "network": "eth0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
    "net_modes": ["static"],
}


# Debian 4.0 (etch): debian-installer reads a preseed file from the answer CD (`answers`: made on the
# node, answer_media.py, in that drive for the install phase only) and fetches the base system from
# archive.debian.org (or through --apt-proxy); the first boot sets root's password, the marker and
# the optional user (debian-firstboot.py)
DEBIAN_UNATTENDED = {
    "method": "unattended",
    "install": {"scenario": "debian-install-sparc.py", "vars": {}, "timeout": 5400,
                "answers": {"format": "preseed", "drive": "scsi5"}},
    "firstboot": {"scenario": "debian-firstboot.py", "vars": {}, "timeout": 1200},
    "check": {"scenario": "debian-boot-disk.py", "vars": {}, "timeout": 900,
              "commands": "uname -a; hostname; cat /etc/wsh-lab-target; cat /etc/debian_version; df -k;"
                          " /sbin/fdisk -l /dev/sda; /sbin/ifconfig -a; /sbin/route -n; cat /etc/resolv.conf;"
                          " grep -v '^#' /etc/apt/sources.list; netstat -ltn"},
    "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
    "nic": "eth0",
    # the preseed file sets all of it (/etc/network/interfaces, /etc/resolv.conf, /etc/hostname)
    "network": "eth0: a static address (10.0.2.15/24 unless --ip/--netmask) with --gateway and --dns,"
               " which must reach archive.debian.org (or --apt-proxy), or only --apt-proxy at an address on"
               " the guest's network (no router, no name server); --domain",
    "net_modes": ["static"],
    "net_require": ["gateway", "dns"],  # unless --apt-proxy is an address on the guest's network
    "apt_proxy": True,
    # pve_matrix.py install gives them the apt cache through a pinhole on its node's vmbr0 (10.0.2.2:3142,
    # --apt-cache / WSH_LAB_APT_CACHE) and nothing else; without one it skips them
    "matrix_needs": "apt_cache",
}


# Debian 7 (wheezy) on sun4u: the same unattended install from CD 1, nothing fetched (no net_require, no
# apt proxy, no apt cache in the matrix); the answer CD on ide3 (README.md, "Debian GNU/Linux 7 on sun4u")
DEBIAN7_UNATTENDED = {
    **DEBIAN_UNATTENDED,
    # 84 min from the boot line to the reset in the lab's own QEMU on a quiet host
    "install": {"scenario": "debian-install-sparc.py", "vars": {"TIMEOUT": "9000"}, "timeout": 9600,
                "answers": {"format": "preseed-wheezy", "drive": "ide3"}},
    "check": {"scenario": "debian-boot-disk.py", "vars": {}, "timeout": 900,
              "commands": "uname -a; hostname; cat /etc/wsh-lab-target; cat /etc/debian_version; df -k;"
                          " cat /proc/partitions; /sbin/ifconfig -a; /sbin/route -n; cat /etc/resolv.conf;"
                          " grep -v '^#' /etc/apt/sources.list; netstat -ltn; pgrep -l sshd"},
    "network": "eth0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain);"
               " the install needs none (everything from CD 1)",
    "net_require": [],
    "apt_proxy": False,
    "matrix_needs": None,
}


OPENBSD59_SCRIPTED = {
    "method": "scripted",
    # the installer writes its disklabel. 8 GiB: the auto layout then has a 1 GB /usr/src, where the
    # installer copies the sets to check them against SHA256.sig (on 3 GiB it finds no room and
    # installs them unchecked)
    "disk": {"bus": "scsi3", "size": 8, "label": None},
    # the sets CD on target 5 is the installer's cd0 (scanned before the boot CD on 6)
    "media": [{"name": "cd59.iso", "drive": "scsi6"}, {"name": "openbsd59-sparc-sets.iso", "drive": "scsi5"}],
    "install": {"scenario": "openbsd-install-sparc.py", "vars": {"SETS_CD": "cd0", "VERIFY": "1"}, "timeout": 2400,
                "root_password": True},
    "firstboot": {"scenario": "openbsd-firstboot.py", "vars": {}, "timeout": 1800},
    "check": {"scenario": "openbsd-boot-disk.py", "vars": {}, "timeout": 1200,
              # one console line: OpenBSD's tty takes 255 characters (with --user's grep and the end marker)
              "commands": "uname -a; cat /etc/wsh-lab-target; df -k; disklabel sd0 | sed -n '/partitions:/,$p';"
                          " ifconfig le0; netstat -rn -f inet; cat /etc/resolv.conf; rcctl get ntpd flags;"
                          " pgrep -lx ntpd"},
    "boot": "scsi3",
    "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
    "nic": "le0",
    "network": "le0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
    "net_modes": ["static"],
}


def netbsd_check(disk):
    """The check boot of a NetBSD target: netbsd-boot-disk.py with NetBSD's commands (`disk`: the
    first disk's name in the guest)."""
    return {"scenario": "netbsd-boot-disk.py", "vars": {}, "timeout": 1200,
            "commands": f"uname -a; hostname; cat /etc/wsh-lab-target; df -k; disklabel {disk} | sed -n '/partitions:/,$p';"
                        " ifconfig -a; netstat -rn -f inet; cat /etc/resolv.conf 2>/dev/null"}


TARGETS = {
    "sol26-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.6 5/98 End User on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("3G", "9G"),  # 9G: tested 2026-11-17 (README.md, "Disk sizes")
        "layout": {**SOL7_LAYOUT, **SUN4M},
        "media": [{"name": "solaris_2.6_598_sparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol26-ss5",
        "minutes": 12,  # install 7, first boot 3, --check 2
        "tested": {"date": "2026-11-16", "packages": PACKAGES_2026_11_16, "with": "--check"},
        # --packages SUNWaudmo,SUNWxwoft and --vga cg3: 2026-11-30, --vga tcx: 2026-12-01, the lab's
        # QEMU (README.md, "Packages from the install CD", "A framebuffer after the install")
        "os_packages": SOL26_PACKAGES,
        "vga_after": ["cg3", "tcx"],
    },
    # An SS-5 install doesn't boot on SS-10/SS-20 (SPARC.md, "SS-10 and SS-20"): its own install.
    "sol26-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.6 5/98 End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("3G", "9G"),
        "layout": {**SOL7_LAYOUT, **SUN4M},
        "media": [{"name": "solaris_2.6_598_sparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol26-ss20",
        "minutes": 12,  # install 7, first boot 3, --check 2
        "tested": {"date": "2026-11-16", "packages": PACKAGES_2026_11_16, "with": "--check --user lab --template"},
        # --packages SUNWaudmo,SUNWxwoft, --vga cg3 and tcx: 2026-12-01, the lab's QEMU (1 and 2 CPUs)
        "os_packages": SOL26_PACKAGES,
        "vga_after": ["cg3", "tcx"],
    },
    # The SS-10 (OpenBIOS) runs the same install as the SS-20; its disk boots only on an SS-10
    "sol26-ss10": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.6 5/98 End User on a SPARCstation 10 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-10", "memory": 512},
        "disk": sun_disk("3G"),
        "layout": {**SOL7_LAYOUT, **SUN4M},
        "media": [{"name": "solaris_2.6_598_sparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol26-ss10",
        "net_modes": ["static"],  # DHCP tested on SS-5 and SS-20 only
        # 15.6 min with four other guests on the host: install 9.4, first boot 3.8, --check 2
        "minutes": 16,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH25, "with": "--check --export; boot-test"},
        # --packages SUNWaudmo,SUNWxwoft, --vga cg3 and tcx: 2026-12-01, the lab's QEMU (1 and 2 CPUs)
        "os_packages": SOL26_PACKAGES,
        "vga_after": ["cg3", "tcx"],
    },
    # Its installer boots only from a CD that answers as a disk (scsi-hd): the CD-ROM gets qemu-server's
    # sparc32-only cd_as_disk=1 ("as_disk"). 2.5.1 boots under the Sun PROM (ss5.bin); its install
    # copies the packages, then the Maintenance Update.
    "sol251-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.5.1 11/97 End User on a SPARCstation 5 (ss5.bin)",
        "status": "automated",
        # the Maintenance Update keeps the installer busy for most of an hour
        "install": {**SOLARIS_SCRIPTED["install"], "vars": {"FINISH_TIMEOUT": "6000"}, "timeout": 7200},
        "profile": {**SPARC32, "machine": "SS-5", "bios": "ss5.bin", "memory": 256},
        "disk": sun_disk("3G"),
        "media": [{"name": "solaris_2.5.1_1197.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol251-ss5",
        "net_modes": ["static"],  # 2.5.1 has no DHCP client (dhcpagent came with 2.6)
        "minutes": 44,  # install 39 (most of it the Maintenance Update), first boot 3, --check 1.6
        "tested": {"date": "2026-11-18", "packages": PACKAGES_2026_11_18_CD_AS_DISK, "with": "--check"},
    },
    # On the SS-20 OpenBIOS boots the 2.5.1 CD (as a disk) and the installed disk; no Sun PROM needed
    "sol251-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.5.1 11/97 End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "install": {**SOLARIS_SCRIPTED["install"], "vars": {"FINISH_TIMEOUT": "6000"}, "timeout": 7200},
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("3G"),
        "media": [{"name": "solaris_2.5.1_1197.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol251-ss20",
        "net_modes": ["static"],  # no DHCP client before 2.6
        # 46.6 min with up to four other guests on the host: install 42 (most of it the Maintenance
        # Update), first boot 2.9, --check 1.5; boot-test of the stored disk 1.5 min
        "minutes": 47,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH25, "with": "--check --export; boot-test"},
    },
    # Solaris 2.2-2.4 boot under OpenBIOS with openbios 0019-0022 (pve-qemu-kvm 11.1.3-2+wsh22 and later;
    # SPARC.md, "Older Sun releases on sun4m"); before, only under a Sun PROM (ss5.bin, ss20_v2.25_rom).
    # Like 2.5.1, their installers need a CD that answers as a disk (from a scsi-cd the kernel can't
    # mount root). Solaris 2.4: 2.6's screens
    "sol24-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.4 HW 3/95 End User on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "install": {**SOLARIS_SCRIPTED["install"], "timeout": 7200},
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("3G"),
        "media": [{"name": "solaris_2.4_sparc.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol24-ss5",
        "net_modes": ["static"],  # no DHCP client before 2.6
        "minutes": 8,  # 8.2-8.3 min: install 4.5-4.7, first boot 2.2, --check 1.2
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    "sol24-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.4 HW 3/95 End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "install": {**SOLARIS_SCRIPTED["install"], "timeout": 7200},
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("3G"),
        "media": [{"name": "solaris_2.4_sparc.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol24-ss20",
        "net_modes": ["static"],
        "minutes": 8,  # 7.9 min (twice): install 4.3, first boot 2.2, --check 1.2
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    # Solaris 2.3 Edition II (the first release for the SS-5; the SS-20 needs 2.3 or later): sysidtool's
    # older one-question screens and Quick Install (solaris-install-serial.py's 2.3 path); the installer
    # reboots by itself at the end (OpenBIOS's banner instead of the Sun PROM's `ok`)
    "sol23-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.3 Edition II End User on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("3G"),
        "media": [{"name": "Solaris2.3Edition-II.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol23-ss5",
        "net_modes": ["static"],  # no DHCP client before 2.6
        "minutes": 10,  # 9.8 min: install 5.9-6, first boot 2.3, --check 1.3
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    "sol23-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.3 Edition II End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("3G"),
        "media": [{"name": "Solaris2.3Edition-II.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol23-ss20",
        "net_modes": ["static"],
        "minutes": 9,  # 9.0-9.2 min: install 5.1-5.4, first boot 2.3, --check 1.3
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    # Solaris 2.2 runs on the SS-10 only of QEMU's sun4m machines (Sun supports it on the SS-10, not on
    # the later SS-5 and SS-20; under the SS-20 PROM its kernel panics). The 2.3 path of
    # solaris-install-serial.py (Quick Install); the CD as a disk
    "sol22-ss10": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.2 End User on a SPARCstation 10 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-10", "memory": 256},
        "disk": sun_disk("3G"),
        "media": [{"name": "Solaris_2.2.img", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol22-ss10",
        "net_modes": ["static"],
        "minutes": 9,  # 8.8-9.1 min: install 4.9-5.3, first boot 2.3, --check 1.3
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    # Solaris 2.5 (HW 1/96): OpenBIOS boots it, but like 2.5.1 its installer needs a CD that answers
    # as a disk (from a scsi-cd it hangs after the kernel banner). 2.6's screens; no Maintenance Update.
    "sol25-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.5 HW 1/96 End User on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("3G"),
        "media": [{"name": "solaris2.5_sparc.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol25-ss5",
        "net_modes": ["static"],  # no DHCP client before 2.6
        "minutes": 9,  # install 4.3, first boot 2.7, --check 1.3
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19, "with": "--check"},
    },
    "sol25-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.5 HW 1/96 End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("3G"),
        "media": [{"name": "solaris2.5_sparc.iso", "drive": "scsi6", "as_disk": True}],
        "boot": "scsi3",
        "hostname": "sol25-ss20",
        "net_modes": ["static"],
        "minutes": 9,  # install 4.4, first boot 2.7, --check 1.3
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19, "with": "--check"},
    },
    # Solaris 7 asks 2.6's questions plus Subnets (default yes) and Select 64 Bit (default no):
    # solaris-install-serial.py unchanged
    "sol7-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 7 3/99 End User on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("3G", "9G", free=FREE_SCSI),  # 9G: tested 2026-11-18 (README.md, "Disk sizes")
        "layout": {**SOL7_LAYOUT, **SUN4M},
        "media": [{"name": "Sol7.399InstallationSparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol7-ss5",
        "net_modes": ["static"],  # DHCP not tried yet (the first boot writes the same files as for 2.6)
        "minutes": 11,  # install 6, first boot 3, --check 1.5
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17, "with": "--check"},
        # --packages SUNWaudmo,SUNWxwoft and --vga cg3: 2026-11-30, --vga tcx: 2026-12-01, the lab's QEMU
        "os_packages": SOL7_PACKAGES,
        "vga_after": ["cg3", "tcx"],
    },
    "sol7-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 7 3/99 End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("3G", "9G", free=FREE_SCSI),  # 9G: tested 2026-11-18 (README.md, "Disk sizes")
        "layout": {**SOL7_LAYOUT, **SUN4M},
        "media": [{"name": "Sol7.399InstallationSparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol7-ss20",
        "net_modes": ["static"],  # DHCP not tried yet (the first boot writes the same files as for 2.6)
        "minutes": 10,  # install 6, first boot 3, --check 1.5
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17, "with": "--check"},
        # --packages SUNWaudmo,SUNWxwoft, --vga cg3 and tcx: 2026-12-01, the lab's QEMU (1 and 2 CPUs)
        "os_packages": SOL7_PACKAGES,
        "vga_after": ["cg3", "tcx"],
    },
    "sol7-ss10": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 7 3/99 End User on a SPARCstation 10 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-10", "memory": 512},
        "disk": sun_disk("3G", free=FREE_SCSI),
        "layout": {**SOL7_LAYOUT, **SUN4M},
        "media": [{"name": "Sol7.399InstallationSparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol7-ss10",
        "net_modes": ["static"],
        # 12.3 min with four other guests on the host: install 6.7, first boot 3.6, --check 1.6;
        # boot-test of the stored disk 1.9 min
        "minutes": 12,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH25, "with": "--check --export; boot-test"},
        # --packages SUNWaudmo,SUNWxwoft, --vga cg3 and tcx: 2026-12-01, the lab's QEMU (1 and 2 CPUs)
        "os_packages": SOL7_PACKAGES,
        "vga_after": ["cg3", "tcx"],
    },
    # Web Start in command line mode (solaris-webstart-serial.py): the Installation CD copies a
    # mini-root to a swap slice and reboots into it; the two Software CDs go in when it asks
    # ("at": "scenario", in this order). Entire Group (1.6 GB with swap): the 9G disk.
    "sol8-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 8 1/01 Entire Group on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py", "vars": {"TIMEZONE": "MET", "SOFTWARE": "2"},
                    "timeout": 7200,
                    # Web Start asks for the root password itself (the first boot doesn't)
                    "root_password": True,
                    # its reboot into the mini-root names the slice in a boot string that OpenBIOS
                    # drops: stop at the prompt instead and boot it by path (install.set_prom_env)
                    "prom_env": {"auto-boot?": "false"}},
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("9G", free=FREE_SCSI),
        "layout": {**SOL8_LAYOUT, **SUN4M},
        "media": [{"name": "sun-solaris-8-0101-installation-sparc.iso", "drive": "scsi6"},
                  {"name": "sun-solaris-8-0101-software-cd1-sparc.iso", "drive": "scsi6", "at": "scenario"},
                  {"name": "sun-solaris-8-0101-software-cd2-sparc.iso", "drive": "scsi6", "at": "scenario"}],
        "boot": "scsi3",
        "hostname": "sol8-ss20",
        "net_modes": ["static"],  # DHCP not tried yet (the first boot writes the same files as for 2.6)
        "minutes": 30,  # install 24, first boot 3.5, --check 1.5
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17, "with": "--check"},
    },
    # Solaris 9 dropped sun4m from its supported platforms, but the DVD's install and the installed
    # 32-bit kernel run on an SS-20 under OpenBIOS. Web Start from the DVD (no mini-root copy),
    # the End User Group.
    "sol9-ss20": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 9 End User on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py", "vars": {"TIMEZONE": "MET", "SOFTWARE": "4"},
                    "timeout": 7200, "root_password": True, "prom_env": {"auto-boot?": "false"}},
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512},
        "disk": sun_disk("9G", free=FREE_SCSI),
        "layout": {**SOL9_LAYOUT, **SUN4M},
        "media": [{"name": "SOL_9_SPARC_DVD.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol9-ss20",
        "net_modes": ["static"],  # DHCP not tried yet (the first boot writes the same files as for 2.6)
        "minutes": 27,  # install 20, first boot 5, --check 1.5
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17, "with": "--check"},
    },
    # Solaris 8 and 9 on the SS-5 (256 MB): the same Web Start installs as on the SS-20, from the
    # later updates (8 2/02, 9 9/05). 8 2/02's Installation CD asks for the first Software CD in its
    # own words, 9 9/05 adds a license question (solaris-webstart-serial.py).
    "sol8-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 8 2/02 Entire Group on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py", "vars": {"TIMEZONE": "MET", "SOFTWARE": "2"},
                    "timeout": 7200, "root_password": True, "prom_env": {"auto-boot?": "false"}},
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("9G", free=FREE_SCSI),
        "layout": {**SOL8_LAYOUT, **SUN4M},
        "media": [{"name": "Sol8.0202.Sparc.iso", "drive": "scsi6"},
                  {"name": "Sol8.0202.Sparc-Software_1of2.iso", "drive": "scsi6", "at": "scenario"},
                  {"name": "Sol8.0202.Sparc-Software_2of2.iso", "drive": "scsi6", "at": "scenario"}],
        "boot": "scsi3",
        "hostname": "sol8-ss5",
        "net_modes": ["static"],  # DHCP not tried yet (the first boot writes the same files as for 2.6)
        "minutes": 37,  # install 31.6, first boot 3.6, --check 1.6
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    # The same install under the Sun PROM (ss5.bin): the PROM takes the boot string of the reboot into
    # the mini-root and boots its slice by itself (no prom_env), and the reboot at the end stops at
    # `ok`, where the VM is stopped (solaris-webstart-serial.py, sun_prom())
    "sol8-ss5-prom": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 8 2/02 Entire Group on a SPARCstation 5 (ss5.bin)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py", "vars": {"TIMEZONE": "MET", "SOFTWARE": "2"},
                    "timeout": 7200, "root_password": True},
        "profile": {**SPARC32, "machine": "SS-5", "bios": "ss5.bin", "memory": 256},
        "disk": sun_disk("9G", free=FREE_SCSI),
        "layout": {**SOL8_LAYOUT, **SUN4M},
        "media": [{"name": "Sol8.0202.Sparc.iso", "drive": "scsi6"},
                  {"name": "Sol8.0202.Sparc-Software_1of2.iso", "drive": "scsi6", "at": "scenario"},
                  {"name": "Sol8.0202.Sparc-Software_2of2.iso", "drive": "scsi6", "at": "scenario"}],
        "boot": "scsi3",
        "hostname": "sol8-ss5-prom",
        "net_modes": ["static"],
        # the cg6 (2026-12-18): solaris-framebuffer.py STEP=prepare and STEP=boot on the stored disk in the
        # lab's own QEMU (pve-qemu-kvm +wsh64), cgsix attached by the reconfigure boot, dtlogin; not yet
        # through `lab.py install --vga cg6` on PVE
        "vga_after": ["cg6"],
        # 47.2 min with up to three other guests on the host: install 40.7, first boot 4, --check 1.9
        "minutes": 47,
        "tested": {"date": "2026-11-20", "packages": PACKAGES_2026_11_20, "with": "--check --export; boot-test"},
    },
    "sol9-ss5": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 9 9/05 End User on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py", "vars": {"TIMEZONE": "MET", "SOFTWARE": "4"},
                    "timeout": 7200, "root_password": True, "prom_env": {"auto-boot?": "false"}},
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256},
        "disk": sun_disk("9G", free=FREE_SCSI),
        "layout": {**SOL9_LAYOUT, **SUN4M},
        "media": [{"name": "solaris-2.9-sparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "sol9-ss5",
        "net_modes": ["static"],  # DHCP not tried yet (the first boot writes the same files as for 2.6)
        "minutes": 30,  # install 23.7, first boot 4.5, --check 1.2
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check"},
    },
    # The CD's miniroot copied to swap (slice b), suninstall's Quick install from it, then the first
    # boot's sys-config (host name, time zone GMT, address, root password, the optional user). The CD
    # is the BIN converted to 2048-byte sectors (MEDIA "from"). README.md, "SunOS 4.1.4".
    "sunos414-ss5": {
        "title": "SunOS 4.1.4 Programmer install on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "method": "scripted",
        "install": {"scenario": "sunos-install-serial.py", "vars": {"SOFTWARE": "Programmer"}, "timeout": 1800,
                    # the CD's install kernel stops QEMU with 256 MB ("Trap 0x29"): 64 MB for the
                    # install phase only, the profile's memory afterwards (Job.finish)
                    "memory": 64,
                    # OpenBIOS drops the miniroot's boot string: stop at `0 >` and boot by path
                    "prom_env": {"auto-boot?": "false"}},
        "firstboot": {"scenario": "sunos-firstboot.py", "vars": {}, "timeout": 1200},
        "check": {"scenario": "sunos-boot-disk.py", "vars": {}, "timeout": 900,
                  "commands": "uname -a; hostname; cat /etc/wsh-lab-target; df; dkinfo sd0; ifconfig -a; netstat -rn"},
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256, "ostype": "other"},
        "disk": {"bus": "scsi3", "label": "sun", "size": 3, "geometry": SUN29G_SUNOS4},
        "media": [{"name": "sunos414-cd.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
        "hostname": "sunos414",
        # sys-config takes the address (class netmask); the first boot adds /etc/netmasks and
        # /etc/defaultrouter, which 4.1.4's rc.boot and rc.local read
        "network": "le0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway)",
        "net_modes": ["static"],
        # 4.1.4's libc resolves host names through /etc/hosts or NIS only (DNS needs NIS or a rebuilt
        # libc), and it has no DHCP client
        "net_refuse": {"dns": "SunOS 4.1.4 resolves host names through /etc/hosts or NIS, not DNS",
                       "domain": "SunOS 4.1.4 resolves host names through /etc/hosts or NIS, not DNS"},
        "minutes": 6,  # install 2.2, first boot 2.5, --check 1
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17_WSH15, "with": "--check"},
    },
    # sysinst on the serial console leaves root without a password; netbsd-firstboot.py sets it, the
    # marker, the host name and the network (README.md, "NetBSD install targets")
    "netbsd111-sparc64": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 11.1 sparc64 without X11 (sun4u, OpenBIOS)",
        "status": "automated",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 512,
                    "ostype": "other", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},
        "media": [{"name": "NetBSD-11.1-sparc64.iso", "drive": "ide2"}],
        "install": {"scenario": "netbsd-install-sparc64.py", "vars": {"SETS": "b"}, "timeout": 2400},
        "check": netbsd_check("wd0"),
        "boot": "ide0",
        "nic": "hme0",
        "hostname": "netbsd111-sparc64",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
        "minutes": 11,  # 10.1-11.2 min: install 6-7, first boot 2.5, --check 1.7
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17_WSH15, "with": "--check"},
    },
    # The installer (bsd.rd) answered on ttya by what it asks (_openbsd.installer): hme0 static, root's
    # password, the auto layout on wd0, the sets without X11, ntpd left on; the first boot writes the
    # marker and the network files and checks that ntpd runs. The installed GENERIC kernel needs
    # openbios 0023 (pve-qemu-kvm 11.1.3-2+wsh22 and later); ntpd on needs pve-qemu wsh/0045 (+wsh30 and
    # later, last tested on 11.1.3-3+wsh6: before, a NIC interrupt could cost the IDE disk its
    # interrupts). README.md, "The OpenBSD 8.0 install target"
    "openbsd80-sun4u": {
        "title": "OpenBSD 8.0 sparc64 without X11 (sun4u, OpenBIOS, IDE disk)",
        "status": "automated",
        "method": "scripted",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 512,
                    "ostype": "other", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},  # the installer writes its disklabel
        "media": [{"name": "install80.iso", "drive": "ide2"}],
        # an IDE timeout followed by 5 minutes of silence fails the install (_openbsd.installer(): the
        # sabre's lost interrupt before wsh/0045); no retry, so a regression shows
        "install": {"scenario": "openbsd-install-sparc64.py", "vars": {"SETS": "-x*"}, "timeout": 5400,
                    "root_password": True},
        "firstboot": {"scenario": "openbsd-firstboot.py", "vars": {}, "timeout": 2400},
        "check": {"scenario": "openbsd-boot-disk.py", "vars": {}, "timeout": 1800,
                  # one console line: OpenBSD's tty takes 255 characters (with --user's grep and the
                  # end marker the scenario adds)
                  "commands": "uname -a; cat /etc/wsh-lab-target; df -k; disklabel wd0 | sed -n '/partitions:/,$p';"
                              " ifconfig hme0; netstat -rn -f inet; cat /etc/resolv.conf; rcctl get ntpd flags;"
                              " pgrep -lx ntpd"},
        "boot": "ide0",
        "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
        "hostname": "openbsd80-sun4u",
        "nic": "hme0",
        # The installer sets the address (hostname.hme0); the first boot writes it again with the
        # netmask, /etc/mygate and /etc/resolv.conf (openbsd-firstboot.py)
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],
        # 16.0-17.9 min (5 runs at a host load average of 1-5): install 7.5-8.4 (the sets, the kernel
        # relink), first boot 4.8-5.6, --check 3.3-4.0; ~25 min at a load average of 8-20
        "minutes": 17,
        # ntpd on, wsh/0045 (+wsh30 and later); on 11.1.3-3+wsh6: 3 of 3 installs, one with a way out
        # through vmbr0 (ntpd synced to its servers), and a boot-test of the stored disk
        "tested": {"date": "2026-11-21", "packages": PACKAGES_2026_11_21_3_WSH6,
                   "with": "--check; --check --export; --check --ip --gateway --dns --domain; boot-test"},
    },
    # FreeBSD 12.4, the last release with sparc64: disc1 boots bsdinstall on ttya; the install takes the
    # welcome screen's Shell and runs `bsdinstall script` (_freebsd.install: the auto layout, VTOC8, on
    # ada0, kernel and base from the CD), then halt -p; the first boot sets root's password, the marker,
    # the host name and the network (rc.conf), the check boots it again. The reboot and the power-off
    # need openbios 0032-0033 (before, FreeBSD panics on reboot and the power-off spins in the
    # firmware); idle needs pve-qemu wsh/0114. README.md, "The FreeBSD 12.4 install target"
    "freebsd124-sun4u": {
        "title": "FreeBSD 12.4 sparc64, kernel and base (sun4u, OpenBIOS, IDE disk)",
        "status": "automated",
        "method": "scripted",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 512,
                    "ostype": "other", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},  # bsdinstall writes its VTOC8 label
        "media": [{"name": "FreeBSD-12.4-RELEASE-sparc64-disc1.iso", "drive": "ide2"}],
        "install": {"scenario": "freebsd-install-sparc64.py", "vars": {}, "timeout": 3600},
        "firstboot": {"scenario": "freebsd-firstboot.py", "vars": {}, "timeout": 1800},
        "check": {"scenario": "freebsd-boot-disk.py", "vars": {}, "timeout": 1800,
                  "commands": "uname -a; cat /etc/wsh-lab-target; df -k; gpart show ada0; ifconfig hme0;"
                              " netstat -rn -f inet; cat /etc/resolv.conf; vmstat -i"},
        "boot": "ide0",
        "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
        "hostname": "freebsd124-sun4u",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
        "net_modes": ["static", "dhcp"],
        "dhcp_note": "dhclient takes the address, router and name servers; the host name stays as installed (rc.conf)",
        "minutes": 15,  # 14.9 min through PVE: install 9.6, first boot 3.3, --check 1.8
        "tested": {"date": "2026-11-22", "packages": PACKAGES_2026_11_22_FBSD, "with": "--check --export"},
    },
    # OpenBSD 5.9, the last release of the sparc port, on sun4m: cd59.iso boots bsd.rd (by path at
    # OpenBIOS's `0 >`), the sets come from the sets CD made on the node (`lab.py media <target>
    # --convert <the release's directory>`, MEDIA "from") on scsi5, the installer's cd0; answered on
    # ttya by what it asks (_openbsd.installer, 5.9's wording): le0 static, root's password, the auto
    # layout on sd0, all the sets on the CD (no X11), ntpd off; the first boot writes the marker and
    # the network files. The VM's -nographic (vga: serial0) matters: with the keyboard ESCC that QEMU
    # adds with a display, 5.9's kernel panics ("crazy interrupts"). README.md, "OpenBSD 5.9 on sun4m"
    "openbsd59-ss5": {
        **OPENBSD59_SCRIPTED,
        "title": "OpenBSD 5.9 sparc without X11 on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256, "ostype": "other"},
        "hostname": "openbsd59-ss5",
        "minutes": 11,  # 10.2-12.2 min (3 runs, 8 GiB): install 3.2-4, first boot 5-7.6, --check ~1
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22,
                   "with": "--check; --check --export; --check --ip --gateway --dns --domain --user; boot-test"},
    },
    # The same on an SS-20 (one CPU: OpenBSD/sparc has no multiprocessor kernel)
    "openbsd59-ss20": {
        **OPENBSD59_SCRIPTED,
        "title": "OpenBSD 5.9 sparc without X11 on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512, "ostype": "other"},
        "hostname": "openbsd59-ss20",
        "minutes": 10,  # 10.0-10.2 min (2 runs, 8 GiB): install 3-3.7, first boot 5-6, --check ~1
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH22, "with": "--check; --check --ip --user"},
    },
    "sol10-sun4u": {
        "title": "Solaris 10 1/13 default software group on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        "method": "scripted",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 1024,
                    "ostype": "solaris", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        # a blank image: the installer labels it (a plain image, not one of DISKS)
        "disk": {"bus": "ide0", "size": 16, "label": None, "free": FREE_IDE},
        "device": "c0t0d0",  # the IDE disk as Solaris names it (the check's prtvtoc)
        "layout": SOL10_LAYOUT,
        "media": [{"name": "sol-10-u11-ga-sparc-dvd.iso", "drive": "ide2"}],
        # The text installer on ttya with a static address (DHCP=no; `install` sets DHCP=yes for
        # --ip dhcp), root's password asked by the installer (root_password); at its reboot at the
        # end the scenario stops the VM (at the firmware's banner with openbios 0030, or where
        # Solaris says the reboot call returned without it) and `install` boots the disk.
        "install": {"scenario": "solaris10-install-sparc64.py", "vars": {"BOOT": "", "DHCP": "no"},
                    "root_password": True, "retry_on": "before the installer", "timeout": 10800},
        "firstboot": {"scenario": "solaris10-firstboot.py", "vars": {}, "timeout": 3600},
        "check": {"scenario": "solaris10-boot-disk.py", "vars": {}, "timeout": 1800},
        "boot": "ide0",
        "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
        "hostname": "sol10-sun4u",
        "nic": "hme0",
        # The installer sets the host name, address and netmask; the first boot writes /etc/defaultrouter
        # and DNS (solaris10-firstboot.py). With --ip dhcp the installer's DHCP screen says yes
        # (/etc/dhcp.hme0) and the first boot keeps the host name in /etc/nodename and asks the
        # server for it. hme0 uses the IDPROM's MAC, which is net0's with pve-qemu wsh/0034
        # (52:54:00:12:34:56 for every guest before it).
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
        "net_modes": ["static", "dhcp"],
        "dhcp_note": "router and name servers from the DHCP server; the host name from the server, else as installed (/etc/nodename)",
        # --check with --ip dhcp: the lease on hme0 and a ping of the router the server gave
        # (ifconfig -a is in the check's commands already; the console line takes 256 characters)
        "dhcp_check": {"commands": "r=`/sbin/dhcpinfo -i hme0 Router`; echo router=$r; ping $r 30",
                       "expect": [r"<[A-Z0-9,]*\bDHCP\b", r"(?m)^router=\d+\.\d+\.\d+\.\d+", r"is alive"]},
        "minutes": 110,  # 108.5-110.7 min static: install ~81, first boot ~19, --check ~9; 119.8 with --ip dhcp
        "tested": {"date": "2026-11-22", "packages": PACKAGES_2026_11_22_WSH4,
                   "with": "--check; --check --bridge --ip --gateway --dns --domain --user (2026-11-17);"
                           " --check --ip dhcp"},
    },
    # Solaris 10 1/13 on sun4v-ldom (pve-qemu wsh/0325, Tiago Costa's logical domain machine from LEMU;
    # submodules/SPARC.md, "sun4v-ldom"): the same DVD and text installer as sol10-sun4u, but the disk
    # and the DVD are virtual disks (scsi0, scsi1: c0d0 and the CD), the NIC a virtual network device
    # (vnet0), and the console the hypervisor console on serial0. Several CPUs (up to 4 measured;
    # 4096 MB at most, more stops Solaris early): the sparc64 machine for Solaris with more than one
    # CPU. The firmware finds nothing on
    # the blank disk and stops at `0 >`, where the scenario types `boot cdrom` (MACHINE=sun4v-ldom);
    # once installed it boots `disk` by itself. Needs a pve-qemu-kvm with wsh/0325 and openbios-sun4v.
    "sol10-sun4v-ldom": {
        "title": "Solaris 10 1/13 default software group on sun4v-ldom (2 CPUs, virtual disk and NIC)",
        "status": "automated",
        "method": "scripted",
        "profile": {"arch": "sparc64", "machine": "sun4v-ldom", "memory": 2048, "cores": 2,
                    "ostype": "solaris", "net0": "vnet", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "scsi0", "size": 16, "label": None, "free": {**FREE_VDISK, "tested": ["100G"]}},  # a blank image: the installer labels it
        "device": "c0d0",  # the virtual disk as Solaris names it (vdc0)
        "layout": {**SOL10_LAYOUT, "disk": 16308},  # its label: 453 cylinders of 36 MB
        "media": [{"name": "sol-10-u11-ga-sparc-dvd.iso", "drive": "scsi1"}],
        "install": {"scenario": "solaris10-install-sparc64.py",
                    "vars": {"MACHINE": "sun4v-ldom", "BOOT": "", "DHCP": "no"},
                    "root_password": True, "retry_on": "before the installer", "timeout": 10800},
        "firstboot": {"scenario": "solaris10-firstboot.py", "vars": {}, "timeout": 3600},
        "check": {"scenario": "solaris10-boot-disk.py", "vars": {}, "timeout": 1800},
        "boot": "scsi0",
        "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
        "hostname": "sol10-ldom",
        "nic": "vnet0",
        "network": "vnet0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
        "net_modes": ["static", "dhcp"],
        "dhcp_note": "router and name servers from the DHCP server; the host name from the server, else as installed (/etc/nodename)",
        "dhcp_check": {"commands": "r=`/sbin/dhcpinfo -i vnet0 Router`; echo router=$r; ping $r 30",
                       "expect": [r"<[A-Z0-9,]*\bDHCP\b", r"(?m)^router=\d+\.\d+\.\d+\.\d+", r"is alive"]},
        # 49.9 min through PVE (install 38.2, the first boot 8.3, --check 2.8), one guest at a time
        "minutes": 50,
        "tested": {"date": "2026-12-22",
                   "packages": {"pve-qemu-kvm": "11.1.3-4+wsh89",
                                "qemu-server": "9.2.26+wsh6 + the empty sun4v-ldom CD-ROM fix (wsh-pve#798)",
                                "wsh-lab": "0.170"},
                   "with": "--check, static address; afterwards vnet0 pinged its default router"},
    },
    # Solaris 9 9/05 and 8 2/02 on sun4u: the Web Start installs of sol9-ss5/sol8-ss5
    # (solaris-webstart-serial.py) with the IDE disk (c0t0d0) and its sun4u answers (64-bit and 32-bit
    # support), End User. Both need openbios-sparc64 with patch 0024 (pp is NULL or free; pve-qemu-kvm
    # 11.1.3-2+wsh23 and later), 9 also 0025 (no ebus floppy node: its first, reconfiguring boot
    # panicked in the fd driver; 8 only warns; pve-qemu-kvm 11.1.3-2+wsh25 and later). The reboot at
    # the end: the scenario stops the VM at the firmware's banner (openbios 0030 resets the machine;
    # before it, at `0 >` after the panic on the returned reboot call), as sol10-sun4u. 8's reboot
    # into the mini-root: a firmware reset with 0030, a power cycle through PVE before it
    # (lab.PveMachine.power_cycle()).
    "sol9-sun4u": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 9 9/05 End User on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py",
                    "vars": {"TIMEZONE": "MET", "SOFTWARE": "4", "DISK": "c0t0d0", "PROMPT_TIMEOUT": "5400"},
                    "timeout": 9000, "root_password": True},
        "firstboot": {**SOLARIS_SCRIPTED["firstboot"], "timeout": 3600},
        "check": {**SOLARIS_SCRIPTED["check"], "timeout": 2400},
        "profile": {**SUN4U_SOLARIS},
        "disk": {"bus": "ide0", "size": 8, "label": None, "free": {**FREE_IDE, "tested": ["127G"]}},  # a blank image: Web Start labels it
        "device": "c0t0d0",
        "layout": SOL9_LAYOUT,
        "media": [{"name": "solaris-2.9-sparc.iso", "drive": "ide2"}],
        "boot": "ide0",
        "hostname": "sol9-sun4u",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],
        # 70.0 min (install 59, first boot 6.7, --check 3.6) with openbios 0025 mounted; 74.2 min (63, 6.8,
        # 3.9) with the published +wsh25 (0025 in the package) and up to four other guests on the host
        "minutes": 70,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH25,
                   "with": "--check (openbios 0025 mounted on +wsh23); --check (+wsh25); boot-test of the stored disk (+wsh25)"},
    },
    # The Installation CD copies a mini-root to the swap slice (b) and reboots into it with that
    # slice as the boot string: the firmware resets (openbios 0030) and boots the boot string by itself
    # (openbios 0041, pve-qemu-kvm 11.1.3-4+wsh38 and later: `Rebooting with command: boot ...:b`), so
    # the install needs no prom_env (before 0041: auto-boot? false, and slice b booted at `0 >`); Web
    # Start from the mini-root asks for Software 1 of 2 (End User needs no Software 2 of 2)
    "sol8-sun4u": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 8 2/02 End User on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py",
                    "vars": {"TIMEZONE": "MET", "SOFTWARE": "4", "DISK": "c0t0d0", "PROMPT_TIMEOUT": "5400"},
                    "timeout": 9000, "root_password": True},
        "firstboot": {**SOLARIS_SCRIPTED["firstboot"], "timeout": 3600},
        "check": {**SOLARIS_SCRIPTED["check"], "timeout": 2400},
        "profile": {**SUN4U_SOLARIS},
        "disk": {"bus": "ide0", "size": 8, "label": None, "free": FREE_IDE},  # the Installation CD labels it
        "device": "c0t0d0",
        "layout": SOL8_LAYOUT,
        "media": [{"name": "Sol8.0202.Sparc.iso", "drive": "ide2"},
                  {"name": "Sol8.0202.Sparc-Software_1of2.iso", "drive": "ide2", "at": "scenario"}],
        # --vga ati: the m64 X packages from Software 1 of 2 (back in ide2 for one boot), then the
        # reconfigure boot to dtlogin on the Rage Pro (README.md, "A framebuffer after the install")
        "os_packages": SOL8_SUN4U_PACKAGES,
        "vga_after": ["ati"],
        "boot": "ide0",
        "hostname": "sol8-sun4u",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],
        # 53.4-56.9 min (2 runs): install 42-46 (mini-root copy, power cycle, Web Start), first boot 6.3-6.4,
        # --check 4.4-4.5; one run with openbios 0025 mounted, one with the package's firmware. Without
        # prom_env (2026-12-22, 11.1.3-4+wsh91, the firmware boots the mini-root): 36.6 min (30.0, 4.0, 2.2)
        "minutes": 55,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_WSH23,
                   "with": "--check (the published firmware); --check (openbios 0025)"},
    },
    # Solaris 7 3/99 on sun4u: suninstall (solaris-install-serial.py) as on sun4m, which lists only
    # labelled disks: the SUN2.9G label on the IDE disk (c0t0d0, DISK). Its boot to the first prompt
    # is slower than sun4m's (IDE timeouts on the way: FIRST_PROMPT_TIMEOUT); at the end `halt`
    # returns to `0 >` and the VM is stopped there (halt_sun4u)
    "sol7-sun4u": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 7 3/99 End User on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        "install": {**SOLARIS_SCRIPTED["install"], "vars": {"DISK": "c0t0d0", "FIRST_PROMPT_TIMEOUT": "1200",
                                                             "KEY_RETRY": "180"},
                    "timeout": 7200},
        "firstboot": {**SOLARIS_SCRIPTED["firstboot"], "timeout": 3600},
        "check": {**SOLARIS_SCRIPTED["check"], "timeout": 2400},
        # 2048 MB: with 1024 the kernel panicked twice in two installs as the package copy began
        # (`segkp_badop`; a BAD TRAP type 0x31 in pkginstall)
        "profile": {**SUN4U_SOLARIS, "memory": 2048},
        "disk": sun_disk("3G", bus="ide0", free=FREE_IDE_SOL7),
        "device": "c0t0d0",
        "layout": SOL7_LAYOUT,
        "media": [{"name": "Sol7.399InstallationSparc.iso", "drive": "ide2"}],
        "os_packages": SOL7_SUN4U_PACKAGES,
        "boot": "ide0",
        "hostname": "sol7-sun4u",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],
        # 24.5 min with up to two other guests on the host: install 13.6, first boot 6.3, --check 4.2
        "minutes": 25,
        "tested": {"date": "2026-11-20", "packages": PACKAGES_2026_11_20, "with": "--check --export; boot-test"},
    },
    # Solaris 2.6 5/98 and 2.5.1 11/97 on sun4u: suninstall as for sol7-sun4u. Their kernels need
    # openbios 0036 (2.6's pci driver wants four sabre ranges), 0037 (2.5.1's boot program aligns the
    # kernel to 4 MB only with /openprom aligned-allocator), 0038 (2.5.1 panics on a locked firmware
    # translation) and 0039 (the root named SUNW,Ultra-5_10, or the installer leaves out the platform
    # packages), in pve-qemu-kvm 11.1.3-4+wsh15 and later. README.md, "Solaris 2.6 and 2.5.1 on sun4u"
    "sol26-sun4u": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.6 5/98 End User on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        "install": {**SOLARIS_SCRIPTED["install"], "vars": {"DISK": "c0t0d0", "FIRST_PROMPT_TIMEOUT": "1200",
                                                             "KEY_RETRY": "180"},
                    "timeout": 7200},
        "firstboot": {**SOLARIS_SCRIPTED["firstboot"], "timeout": 3600},
        "check": {**SOLARIS_SCRIPTED["check"], "timeout": 2400},
        "profile": {**SUN4U_SOLARIS},
        "disk": sun_disk("3G", bus="ide0"),
        "device": "c0t0d0",
        "layout": SOL7_LAYOUT,
        "media": [{"name": "solaris_2.6_598_sparc.iso", "drive": "ide2"}],
        "boot": "ide0",
        "hostname": "sol26-sun4u",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],
        # 28.0 min through PVE with other guests on the host: install 17.1, first boot 6.3, --check 4.3
        "minutes": 28,
        "tested": {"date": "2026-11-24", "packages": PACKAGES_2026_11_24_SOL4U_WSH15,
                   "with": "--check --export (openbios 0036-0039 mounted on +wsh12); boot-test of the stored disk (+wsh15)"},
    },
    "sol251-sun4u": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 2.5.1 11/97 End User on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        # the Maintenance Update keeps the installer busy for most of an hour (sol251-ss5)
        "install": {**SOLARIS_SCRIPTED["install"], "vars": {"DISK": "c0t0d0", "FIRST_PROMPT_TIMEOUT": "1200",
                                                             "KEY_RETRY": "180", "FINISH_TIMEOUT": "6000"},
                    "timeout": 9000},
        "firstboot": {**SOLARIS_SCRIPTED["firstboot"], "timeout": 3600},
        "check": {**SOLARIS_SCRIPTED["check"], "timeout": 2400},
        "profile": {**SUN4U_SOLARIS},
        "disk": sun_disk("3G", bus="ide0"),
        "device": "c0t0d0",
        "media": [{"name": "solaris_2.5.1_1197.iso", "drive": "ide2"}],
        "boot": "ide0",
        "hostname": "sol251-sun4u",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],  # no DHCP client before 2.6
        # 66.8 min through PVE: install 57.6 (47 of them the Maintenance Update), first boot 5.2, --check 3.7
        "minutes": 67,
        "tested": {"date": "2026-11-24", "packages": PACKAGES_2026_11_24_SOL4U_WSH15,
                   "with": "--check --export (openbios 0036-0039 mounted on +wsh12); boot-test of the stored disk (+wsh15)"},
    },
    # The live CD's own installer (live_install.sh -G: SMI label, ZFS root pool rpool, base overlay;
    # ROOT_FS=ufs in the install scenario uses ufs_install.sh) from a root shell on ttya; the first
    # boot sets root's password (the live CD's `tribblix` before), locks `jack`, writes the marker and
    # the network with ipadm. Needs openbios-sparc64 with patches 0016 and 0017. README.md, "The
    # Tribblix install target".
    "tribblix-m34-sun4u": {
        "title": "Tribblix m34 SPARC (illumos) base install on sun4u (OpenBIOS, IDE disk, ZFS root)",
        "status": "automated",
        "matrix_skip": "takes 3.5-4.3 h, too much on top of the weekly install matrix: installed on request"
                       " (--reinstall), its stored disk boot-tested otherwise (~7 min)",
        "method": "scripted",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 2048,
                    "ostype": "solaris", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},  # live_install.sh labels it
        "device": "c1t0d0",  # the IDE disk as Tribblix names it
        "media": [{"name": "tribblix-sparc-0m34.iso", "drive": "ide2"}],
        "install": {"scenario": "tribblix-install-sparc64.py", "vars": {}, "timeout": 10800},
        "firstboot": {"scenario": "tribblix-firstboot.py", "vars": {}, "timeout": 7200},
        "check": {"scenario": "tribblix-boot-disk.py", "vars": {}, "timeout": 3600,
                  "commands": "uname -a; hostname; cat /etc/wsh-lab-target; df -k /; zpool status rpool;"
                              " ipadm show-addr; netstat -rn -f inet; cat /etc/resolv.conf 2>/dev/null"},
        "boot": "ide0",
        "login": {"user": "root", "console": "serial0 (qm terminal <vmid>)"},
        "hostname": "tribblix-m34",
        "nic": "hme0",
        # hme0 uses the IDPROM's MAC: net0's with pve-qemu wsh/0034, 52:54:00:12:34:56 before it
        "network": "hme0: a static address with ipadm (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns,"
                   " --domain)",
        "net_modes": ["static"],  # tribblix-firstboot.py has NET_MODE=dhcp (ipadm -T dhcp), not tried yet
        # Needs pve-qemu-kvm 11.1.3-2+wsh20 or later (OpenBIOS 0016-0017, QEMU wsh/0036). The live CD and the
        # installed system's first boot import the SMF manifests (~70 min each); later boots ~12-14 min
        # 2026-11-19 with the published packages: 207 (install 111, first boot 71, --check 25); 2026-11-18
        # with a local build: 257. A boot test of the stored disk: 26 (login 14, init 5 11); with `poweroff`
        # (2026-12-22, 11.1.3-4+wsh91): 6.6 (login 5.6, poweroff 0.6)
        "minutes": 207,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19, "with": "--check --export; boot-test"},
    },
    # The CD's microroot loads the install tools from the CD, then the same sysinst answers
    # (netbsd-install-sparc.py); a blank disk: no Sun label needed (sysinst writes a disklabel)
    "netbsd111-sparc": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 11.1 sparc Minimal on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256, "ostype": "other"},
        "disk": {"bus": "scsi3", "size": 3, "label": None},
        "media": [{"name": "NetBSD-11.1-sparc.iso", "drive": "scsi6"}],
        "install": {"scenario": "netbsd-install-sparc.py", "vars": {"SETS": "c"}, "timeout": 2400},
        "check": netbsd_check("sd0"),
        "boot": "scsi3",
        "nic": "le0",
        "hostname": "netbsd111-sparc",
        "minutes": 7,  # 6.6-6.8 min: install 3.5, first boot 2, --check 1
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17_WSH15, "with": "--check"},
    },
    "netbsd111-sparc-ss20": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 11.1 sparc Minimal on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512, "ostype": "other"},
        "disk": {"bus": "scsi3", "size": 3, "label": None},
        "media": [{"name": "NetBSD-11.1-sparc.iso", "drive": "scsi6"}],
        "install": {"scenario": "netbsd-install-sparc.py", "vars": {"SETS": "c"}, "timeout": 2400},
        "check": netbsd_check("sd0"),
        "boot": "scsi3",
        "nic": "le0",
        "hostname": "netbsd111-ss20",
        "minutes": 7,  # 6.7-7.3 min: install 3.5, first boot 2, --check 1
        "tested": {"date": "2026-11-17", "packages": PACKAGES_2026_11_17_WSH15, "with": "--check"},
    },
    # NetBSD 9.3: the 11.1 targets' profiles, scenarios and answers; 9.3's sysinst has no root password
    # prompt and no entropy question after the sets (_netbsd.AFTER_SETS)
    "netbsd93-sparc64": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 9.3 sparc64 without X11 (sun4u, OpenBIOS)",
        "status": "automated",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 512,
                    "ostype": "other", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},
        "media": [{"name": "NetBSD-9.3-sparc64.iso", "drive": "ide2"}],
        "install": {"scenario": "netbsd-install-sparc64.py", "vars": {"SETS": "b"}, "timeout": 2400},
        "check": netbsd_check("wd0"),
        "boot": "ide0",
        "nic": "hme0",
        "hostname": "netbsd93-sparc64",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
        "minutes": 18,  # 18.4 min: install 13.9 (11.1's: 6-7), first boot 2.4, --check 1.7; boot-test 1.5
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_NB93, "with": "--check --export; boot-test"},
    },
    "netbsd93-sparc": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 9.3 sparc Minimal on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256, "ostype": "other"},
        "disk": {"bus": "scsi3", "size": 3, "label": None},
        "media": [{"name": "NetBSD-9.3-sparc.iso", "drive": "scsi6"}],
        "install": {"scenario": "netbsd-install-sparc.py", "vars": {"SETS": "c"}, "timeout": 2400},
        "check": netbsd_check("sd0"),
        "boot": "scsi3",
        "nic": "le0",
        "hostname": "netbsd93-sparc",
        "minutes": 7,  # 6.8 min: install 3.2, first boot 2, --check 1.2; boot-test of the stored disk 1.3
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_NB93, "with": "--check --export; boot-test"},
    },
    "netbsd93-sparc-ss20": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 9.3 sparc Minimal on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512, "ostype": "other"},
        "disk": {"bus": "scsi3", "size": 3, "label": None},
        "media": [{"name": "NetBSD-9.3-sparc.iso", "drive": "scsi6"}],
        "install": {"scenario": "netbsd-install-sparc.py", "vars": {"SETS": "c"}, "timeout": 2400},
        "check": netbsd_check("sd0"),
        "boot": "scsi3",
        "nic": "le0",
        "hostname": "netbsd93-ss20",
        "minutes": 6,  # 6.1 min: install 2.8, first boot 2, --check 0.9
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19_NB93, "with": "--check --export; boot-test"},
    },
    # Kickstart from an answer CD made on the node (answer_media.py) on scsi5, the first CD-ROM Linux
    # finds; SILO's three screens, which 6.2's kickstart doesn't skip on SPARC, answered by the
    # scenario; a Sun-labelled disk (on a blank one anaconda asks to initialize it). ostype l26: the
    # create wizard's "Linux" on sparc. README.md, "Red Hat Linux 6.2"
    "redhat62-ss5": {
        **REDHAT_UNATTENDED,
        "title": "Red Hat Linux 6.2 Base on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256, "ostype": "l26"},
        "disk": sun_disk("3G"),
        "media": [{"name": "redhat-6.2-sparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "redhat62-ss5",
        "minutes": 6,  # 5.3-5.9 min: install 1.8-2.2, first boot 2.2-2.4, --check 1
        "tested": {"date": "2026-11-18", "packages": PACKAGES_2026_11_18,
                   "with": "--check --gateway --dns --domain"},
    },
    "redhat62-ss20": {
        **REDHAT_UNATTENDED,
        "title": "Red Hat Linux 6.2 Base on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512, "ostype": "l26"},
        "disk": sun_disk("3G"),
        "media": [{"name": "redhat-6.2-sparc.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "redhat62-ss20",
        "minutes": 5,  # 4.3 min: install 1.4, first boot 1.9, --check 0.7 (6.6 before the sendmail fix)
        "tested": {"date": "2026-11-18", "packages": PACKAGES_2026_11_18, "with": "--check; --check --user lab"},
    },
    # A preseed file from an answer CD made on the node (answer_media.py) on scsi5, loaded by
    # preseed/early_command on SILO's boot line; the netinst on scsi6 fetches the rest from
    # archive.debian.org (or --apt-proxy). A blank disk: on the lab's Sun-labelled one partman's new
    # label kept the old geometry and the recipe didn't fit. Linux 2.6.18's esp driver needs QEMU's
    # ESP fix for a multi-byte message out (sync negotiation; wsh/0038, pve-qemu-kvm 11.1.3-2+wsh20 and
    # later). README.md, "Debian GNU/Linux 4.0"
    "debian40-ss5": {
        **DEBIAN_UNATTENDED,
        "title": "Debian GNU/Linux 4.0 (etch) base system on a SPARCstation 5 (OpenBIOS)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-5", "memory": 256, "ostype": "l26"},
        "disk": {"bus": "scsi3", "size": 3, "label": None},  # partman writes its own Sun label
        "media": [{"name": "debian-40r9-sparc-netinst.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "debian40-ss5",
        # two installs at once on a shared host: 21.6 min with --apt-proxy (install 17.8, first boot 2.2,
        # check 1.2), 26 straight to the archive (22.1, 2.2, 1.5)
        "minutes": 24,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19,
                   "with": "--check --user lab --gateway --dns --apt-proxy; --check --gateway --dns"},
    },
    # Debian 13 (debian-ports sparc64, sid) on sun4u: the netinst's GRUB gets the kernel options at its
    # command line (_debian13.boot_options), preseed/early_command loads the preseed file from the
    # answer CD on ide3 (Linux's sr1) and removes that drive; the rest comes from
    # deb.debian.org/debian-ports (or --apt-proxy). partman's "atomic" recipe on a Sun label it writes
    # (/boot ext2, / ext4, swap), the SSH server, GRUB (sparc64-ieee1275) on the disk, which OpenBIOS
    # boots. README.md, "Debian 13 on sun4u"
    # The three installs on the Sun Ultra 2 (pve-qemu wsh/0553-0557, submodules/SPARC.md, "The Sun Ultra 2"):
    # the same media and answers as on sun4u with the disk at SCSI ID 0 and the CD at ID 6. They need Sun's
    # OpenBoot 3.25 on the node (pve-qemu-kvm has it, or wsh-sun-proms installs it): qemu-server
    # refuses to start the VM without it. The guests are shut down from inside (none of the three
    # answers the machine's power button).
    "sol9-ultra2": {
        **SOLARIS_SCRIPTED,
        "title": "Solaris 9 9/05 End User on a Sun Ultra 2 (OpenBoot 3.25)",
        "status": "automated",
        "install": {"scenario": "solaris-webstart-serial.py",
                    "vars": {"TIMEZONE": "MET", "SOFTWARE": "4", "DISK": "c0t0d0", "PROMPT_TIMEOUT": "5400"},
                    "timeout": 9000, "root_password": True},
        "firstboot": {**SOLARIS_SCRIPTED["firstboot"], "timeout": 3600},
        "check": {**SOLARIS_SCRIPTED["check"], "timeout": 2400},
        "profile": {**ULTRA2, "ostype": "solaris"},
        # Sun-labelled, as on sun4m: Web Start says "No Disks found." to a blank SCSI disk (a blank IDE
        # disk, as sol9-sun4u's, it labels itself)
        "disk": sun_disk("9G", bus="scsi0", free={**FREE_SCSI, "tested": ["100G"]}),
        "device": "c0t0d0",
        "layout": SOL9_LAYOUT,
        "media": [{"name": "solaris-2.9-sparc.iso", "drive": "scsi6"}],
        "boot": "scsi0",
        "minutes": 38,
        "tested": {"date": "2026-12-29", "packages": PACKAGES_2026_12_29_ULTRA2, "with": "--check"},
        "hostname": "sol9-ultra2",
        "nic": "hme0",
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain)",
        "net_modes": ["static"],
    },
    "netbsd111-ultra2": {
        **NETBSD_SCRIPTED,
        "title": "NetBSD 11.1 sparc64 without X11 on a Sun Ultra 2 (OpenBoot 3.25)",
        "status": "automated",
        "profile": {**ULTRA2, "memory": 512, "ostype": "other"},
        "disk": {"bus": "scsi0", "size": 8, "label": None},
        "media": [{"name": "NetBSD-11.1-sparc64.iso", "drive": "scsi6"}],
        "install": {"scenario": "netbsd-install-sparc64.py", "vars": {"SETS": "b"}, "timeout": 2400},
        "check": netbsd_check("sd0"),
        "boot": "scsi0",
        "nic": "hme0",
        "hostname": "netbsd111-ultra2",
        "minutes": 10,
        "tested": {"date": "2026-12-29", "packages": PACKAGES_2026_12_29_ULTRA2, "with": "--check"},
        "network": "hme0: a static address (10.0.2.15/24 unless --ip/--netmask; --gateway, --dns, --domain) or DHCP",
    },
    "debian13-sun4u": {
        **DEBIAN_UNATTENDED,
        "title": "Debian 13 (debian-ports sparc64, sid) with the SSH server on sun4u (OpenBIOS, IDE disk)",
        "status": "automated",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 1024,
                    "ostype": "l26", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},  # partman writes its own Sun label
        "media": [{"name": "debian-13.0.0-sparc64-NETINST-1-2026-06-11.iso", "drive": "ide2"}],
        "install": {"scenario": "debian13-install-sparc64.py", "vars": {}, "timeout": 14400,
                    "answers": {"format": "preseed-ports", "drive": "ide3"}},
        # an hour: the boot alone took 23 min through PVE on a busy host (_debian13.SLOW_BOOT_OPTIONS)
        "firstboot": {"scenario": "debian13-firstboot.py", "vars": {}, "timeout": 3600},
        "check": {"scenario": "debian13-boot-disk.py", "vars": {}, "timeout": 3600,
                  "commands": "uname -a; hostname; cat /etc/wsh-lab-target; cat /etc/debian_version; df -k;"
                              " lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT; ip -br addr; ip route; cat /etc/resolv.conf;"
                              " cat /etc/apt/sources.list; systemctl is-active ssh"},
        "boot": "ide0",
        "hostname": "debian13-sun4u",
        "nic": "enp2s0",
        "network": "enp2s0 (sunhme): a static address (10.0.2.15/24 unless --ip/--netmask) with --gateway and"
                   " --dns, which must reach deb.debian.org (or --apt-proxy), or only --apt-proxy at an address"
                   " on the guest's network (no router, no name server); --domain",
        # 177 min through PVE (install 166, first boot 6.4, --check 4.7), 154 min for the install with the
        # lab's own QEMU; the base system over the network is most of it
        "minutes": 177,
        "matrix_skip": "takes 2.5-3 h (the base system over the network under TCG), too much on top of the"
                       " weekly install matrix and left out of the monthly reinstall: installed on request (--reinstall),"
                       " its stored disk boot-tested otherwise (~5 min)",
        "tested": {"date": "2026-11-22", "packages": PACKAGES_2026_11_22_DEB13,
                   "with": "--check --gateway --dns --export; boot-test of the stored disk"},
    },
    # sr0 is the netinst at ID 6, sr1 the answer CD at ID 8 (Linux scans the IDs in order)
    "debian13-ultra2": {
        **DEBIAN_UNATTENDED,
        "title": "Debian 13 (debian-ports sparc64, sid) with the SSH server on a Sun Ultra 2 (OpenBoot 3.25)",
        "status": "automated",
        "profile": {**ULTRA2, "ostype": "l26"},
        "disk": {"bus": "scsi0", "size": 8, "label": None},  # partman writes its own Sun label
        "media": [{"name": "debian-13.0.0-sparc64-NETINST-1-2026-06-11.iso", "drive": "scsi6"}],
        "install": {"scenario": "debian13-install-sparc64.py", "vars": {}, "timeout": 14400,
                    "answers": {"format": "preseed-ports", "drive": "scsi8"}},
        "firstboot": {"scenario": "debian13-firstboot.py", "vars": {}, "timeout": 3600},
        "check": {"scenario": "debian13-boot-disk.py", "vars": {}, "timeout": 3600,
                  "commands": "uname -a; hostname; cat /etc/wsh-lab-target; cat /etc/debian_version; df -k;"
                              " lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT; ip -br addr; ip route; cat /etc/resolv.conf;"
                              " cat /etc/apt/sources.list; systemctl is-active ssh"},
        "boot": "scsi0",
        "hostname": "debian13-ultra2",
        "nic": "eth0",
        "network": "eth0 (sunhme): a static address (10.0.2.15/24 unless --ip/--netmask) with --gateway and"
                   " --dns, which must reach deb.debian.org (or --apt-proxy), or only --apt-proxy at an address"
                   " on the guest's network (no router, no name server); --domain",
        "minutes": 52,
        "matrix_skip": "installs the base system over the network under TCG: installed on request (--reinstall),"
                       " its stored disk boot-tested otherwise",
        "tested": {"date": "2026-12-29", "packages": PACKAGES_2026_12_29_ULTRA2,
                   "with": "--gateway --dns; first boot and check run after it on their own"},
    },
    "debian40-ss20": {
        **DEBIAN_UNATTENDED,
        "title": "Debian GNU/Linux 4.0 (etch) base system on a SPARCstation 20 (OpenBIOS, one CPU)",
        "status": "automated",
        "profile": {**SPARC32, "machine": "SS-20", "memory": 512, "ostype": "l26"},
        "disk": {"bus": "scsi3", "size": 3, "label": None},  # partman writes its own Sun label
        "media": [{"name": "debian-40r9-sparc-netinst.iso", "drive": "scsi6"}],
        "boot": "scsi3",
        "hostname": "debian40-ss20",
        # two installs at once on a shared host: 17.4 min straight to the archive (install 14.2, first
        # boot 1.8, check 1.1), 20.7 with --apt-proxy (17, 2.2, 1.1)
        "minutes": 19,
        "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19,
                   "with": "--check --gateway --dns; --check --user lab --gateway --dns --apt-proxy"},
    },
    # Debian 7 (wheezy), the last Debian release for sparc (32-bit userland, the sparc64 kernel Linux 3.2,
    # SILO), on sun4u: everything from CD 1, nothing fetched, so no router, name server or apt cache. A
    # preseed file from an answer CD made on the node on ide3 (the secondary slave, sr1 after CD 1 on
    # ide2), loaded by preseed/early_command on SILO's boot line (_debian.boot_line64); the standard
    # system with openssh-server; SILO on the disk. README.md, "Debian GNU/Linux 7 on sun4u"
    "debian7-sun4u": {
        **DEBIAN7_UNATTENDED,
        "title": "Debian GNU/Linux 7 (wheezy) base system with SSH (sun4u, OpenBIOS, IDE disk)",
        "status": "automated",
        "profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 512,
                    "ostype": "l26", "net0": "sunhme", "serial0": "socket", "vga": "serial0"},
        "disk": {"bus": "ide0", "size": 8, "label": None},  # partman writes its own Sun label
        "media": [{"name": "debian-7.11.0-sparc-CD-1.iso", "drive": "ide2"}],
        "boot": "ide0",
        "hostname": "debian7-sun4u",
        # 68.5 min through PVE (install 61.6, first boot 3.7, check 2.9) at a host load of 2-4; the boot-test
        # of the stored disk 2.9 min. 84 min to the reset in the lab's own QEMU (1024 MB, load 4-17)
        "minutes": 69,
        "tested": {"date": "2026-11-22", "packages": PACKAGES_2026_11_22_DEB7, "with": "--check --export; boot-test"},
    },
}

# SunOS 4.1.3_U1B (Solaris 1.1.1B): the first SunOS 4 for the SS-5 and SS-20 (Sun lists the kernel patch
# 101508 for the SS-5's microSPARC-II; the CD's kernel and the installed one run without it). The 4.1.4
# install unchanged: the same miniroot on slice d, suninstall and sys-config screens.
_SUNOS4 = {k: v for k, v in TARGETS["sunos414-ss5"].items() if k not in ("title", "tested", "minutes")}
_SUNOS4["net_refuse"] = {k: v.replace("4.1.4", "4.1.3_U1B") for k, v in _SUNOS4["net_refuse"].items()}
TARGETS["sunos413u1b-ss5"] = {
    **_SUNOS4,
    "title": "SunOS 4.1.3_U1B Programmer install on a SPARCstation 5 (OpenBIOS)",
    "media": [{"name": "sunos_4.1.3U1B.iso", "drive": "scsi6"}],
    "hostname": "sunos413",
    "minutes": 6,  # install 2.5, first boot 2.6, --check 0.9
    "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19, "with": "--check"},
}
TARGETS["sunos413u1b-ss20"] = {
    **_SUNOS4,
    "title": "SunOS 4.1.3_U1B Programmer install on a SPARCstation 20 (OpenBIOS, one CPU)",
    "profile": {**SPARC32, "machine": "SS-20", "memory": 512, "ostype": "other"},
    "media": [{"name": "sunos_4.1.3U1B.iso", "drive": "scsi6"}],
    "hostname": "sunos413",
    "minutes": 6,  # install 2.5, first boot 2.6, --check 1
    "tested": {"date": "2026-11-19", "packages": PACKAGES_2026_11_19, "with": "--check"},
}

# SunOS 4.1.3 (Solaris 1.1), the first SunOS 4 for the SS-10, the only one of QEMU's machines it runs on:
# the 4.1.4 install unchanged, from its own CD (2048-byte sectors already). Its generic sun4m kernel
# probes for VME controllers, which the SS-10 doesn't have (a read of physical 0xd.0108_0000 with its
# fault catcher armed), and 4.1.3's trap() takes only trap 0x09 there; QEMU raised trap 0x29 for that
# bus error and the kernel panicked ("BAD TRAP: cpu=0 type=29") after SUNW,fdtwo0. The SuperSPARC
# takes a bus error on a load as trap 0x09 (submodules/SPARC.md, "Older Sun releases on sun4m"):
# pve-qemu patch wsh/0049, in pve-qemu-kvm 11.1.3-2+wsh31 and later.
TARGETS["sunos413-ss10"] = {
    **_SUNOS4,
    "title": "SunOS 4.1.3 Programmer install on a SPARCstation 10 (OpenBIOS, one CPU)",
    "status": "automated",
    "profile": {**SPARC32, "machine": "SS-10", "memory": 256, "ostype": "other"},
    "media": [{"name": "Solaris_1.1.img", "drive": "scsi6"}],
    "net_refuse": {k: v.replace("4.1.4", "4.1.3") for k, v in TARGETS["sunos414-ss5"]["net_refuse"].items()},
    "hostname": "sunos413",
    "minutes": 6,  # 5.9-6.1 min: install 2.2-2.4, first boot 2.5, --check 0.9 (10.5 min on a loaded host)
    "tested": {"date": "2026-11-21", "packages": PACKAGES_2026_11_21_WSH31, "with": "--check"},
}

# SunOS 4.1.2 (Solaris 1.0.1), the first SunOS for the SPARCserver 600MP, the first sun4m machine: the
# 4.1.4 install unchanged, from its own CD, with the ESP under "dma" (the scenarios' esp()). It needs
# pve-qemu wsh/0063-0065 (the 600MP's VMEbus interface registers, which its kernel sets up before the
# banner, and the lance's own buffer memory, the "lebuffer") and openbios 0028 (the "dma" and
# "lebuffer" nodes it knows), and SERIAL_7BIT: its getty sends even parity in bit 7 on the console.
# One CPU only: its multiprocessor start checks the module ID in the MMU control register of the
# 600MP's Ross modules, which QEMU doesn't model (submodules/SPARC.md, "Older Sun releases on sun4m").
# qemu-server's SS-600MP profile (OpenBIOS only, one CPU, up to 1024 MB) takes it through PVE.
_SUNOS412_VARS = {"SERIAL_7BIT": "1"}
TARGETS["sunos412-ss600mp"] = {
    **_SUNOS4,
    "title": "SunOS 4.1.2 Programmer install on a SPARCserver 600MP (OpenBIOS, one CPU)",
    "status": "automated",
    "install": {**_SUNOS4["install"], "vars": {**_SUNOS4["install"]["vars"], **_SUNOS412_VARS}},
    "firstboot": {**_SUNOS4["firstboot"], "vars": {**_SUNOS4["firstboot"]["vars"], **_SUNOS412_VARS}},
    "check": {**_SUNOS4["check"], "vars": {**_SUNOS4["check"]["vars"], **_SUNOS412_VARS}},
    "profile": {**SPARC32, "machine": "SS-600MP", "memory": 256, "ostype": "other"},
    "media": [{"name": "sunos_4.1.2.iso", "drive": "scsi6"}],
    "net_refuse": {k: v.replace("4.1.4", "4.1.2") for k, v in TARGETS["sunos414-ss5"]["net_refuse"].items()},
    "hostname": "sunos412",
    # through PVE (two passes): 6.5-6.7 min, install 2.3-2.5, first boot 2.8, check 1.0-1.1
    "minutes": 7,
    "tested": {"date": "2026-11-22", "packages": PACKAGES_2026_11_22_SS600MP, "with": "--check"},
}

# The same install under Sun's own 600MP PROM (ss600mp.bin, ROM Rev. 2.14; in pve-qemu-kvm;
# wsh-sun-proms knows its hash). It needs pve-qemu wsh/0120-0188: the PROM's self test, the
# monitor's probing and an NVRAM configuration it accepts (wsh/0188: QEMU's blank NVRAM had made it boot
# from the network forever; now it stops at `ok` on ttya without a keyboard), and qemu-server with
# ss600mp.bin in the SS-600MP profile. sunos-install-serial.py's Sun PROM path: `boot cdrom`, the PROM
# boots the miniroot from its reboot string, `boot disk` for the first boot and the check. 256 MB in
# every phase: with 64 or 128 MB the PROM loops in its self test, and the CD's MUNIX runs with 256 MB
# under it (no install "memory", no prom_env: -prom-env is OpenBIOS's).
TARGETS["sunos412-ss600mp-prom"] = {
    **TARGETS["sunos412-ss600mp"],
    "title": "SunOS 4.1.2 Programmer install on a SPARCserver 600MP (the Sun 600MP PROM ss600mp.bin, one CPU)",
    "install": {k: v for k, v in TARGETS["sunos412-ss600mp"]["install"].items() if k not in ("memory", "prom_env")},
    "profile": {**TARGETS["sunos412-ss600mp"]["profile"], "bios": "ss600mp.bin"},
    "minutes": 7,
    "tested": {"date": "2026-11-26", "packages": PACKAGES_2026_11_26_SS600MP_PROM, "with": "--check"},
}

# Solaris 2.1 (SunOS 5.1), the first sun4m release (SS-10 only of QEMU's machines): the 2.2 path of
# solaris-install-serial.py up to sysidtool, then 2.1's own suninstall menus (Standalone Quick Install).
# Its kernel switches into a context whose level 1 table it hasn't filled yet (srmmu_l1setup writes
# the context table entry before it copies the kernel's entries) and QEMU stops with "Trap 0x21
# (Instruction Access Error) while interrupts disabled" unless it keeps fetching from the current page
# with the old translation, as the SuperSPARC does (submodules/SPARC.md, "Older Sun releases on sun4m"):
# pve-qemu patch wsh/0047, in pve-qemu-kvm 11.1.3-2+wsh29 and later. /opt and /export/home are not
# mounted at boot (by hand they mount), and 2.1 has no `hostname` command (the check prints "not found").
TARGETS["sol21-ss10"] = {
    **SOLARIS_SCRIPTED,
    "title": "Solaris 2.1 End User on a SPARCstation 10 (OpenBIOS, one CPU)",
    "status": "automated",
    "profile": {**SPARC32, "machine": "SS-10", "memory": 256},
    "disk": sun_disk("3G"),
    "media": [{"name": "solaris2_1_sparc.iso", "drive": "scsi6", "as_disk": True}],
    "boot": "scsi3",
    "hostname": "sol21-ss10",
    "net_modes": ["static"],
    # 9.7-10.1 min (three at once on 11.1.3-2+wsh30); 11.2-11.7 min (two at once on 11.1.3-3+wsh6, a busy
    # host): install 6.4, first boot 2.9-3.4, --check 1.5
    "minutes": 11,
    "tested": {"date": "2026-11-21", "packages": PACKAGES_2026_11_21_3_WSH6, "with": "--check"},
}

# Solaris 2.1-2.5.1 on the SPARCserver 600MP under Sun's own 600MP PROM (ss600mp.bin, as
# sunos412-ss600mp-prom): the install of the SS-5/SS-10 target of the same release, unchanged (the CD as
# a disk, Quick Install or 2.4-2.5.1's screens), at 256 MB, one CPU. It needs pve-qemu wsh/0120-0188
# (the PROM) and wsh/0190: the PROM's root node has bcopy?, so the kernel zeroes and copies pages with
# the MXCC's stream registers and polls them for RDY, which QEMU never answered (the boot hung after
# "clock gained ... days"). Under OpenBIOS 2.1-2.5.1 weren't tried on the SS-600MP; Solaris 2.6 and later
# halt at their banner on it ("This hardware platform is not supported by this release of Solaris": the
# kernel refuses the root node name SUNW,SPARCsystem-600, under any firmware), so these are the releases
# it runs (submodules/SPARC.md, "Sun's own SS-600MP boot PROM", item 13).
def _ss600mp_prom(base, name, title, minutes):
    t = TARGETS[base]
    return {**t, "title": title,
            "profile": {**t["profile"], "machine": "SS-600MP", "bios": "ss600mp.bin", "memory": 256},
            "hostname": name, "minutes": minutes,
            "tested": {"date": "2026-11-26", "packages": PACKAGES_2026_11_26_SS600MP_SOLARIS, "with": "--check"}}


# Through PVE, two passes each (install, first boot, check): 2.1 9.8/10.4 min, 2.2 8.7/8.8, 2.3 9.1/9.0,
# 2.4 8.8/9.3, 2.5 8.9/9.3, 2.5.1 36.3/36.8 (most of it 2.5.1's Maintenance Update)
_SS600MP_PROM_SOLARIS = [
    ("sol21-ss10", "sol21-ss600mp-prom", "Solaris 2.1 End User", 11),
    ("sol22-ss10", "sol22-ss600mp-prom", "Solaris 2.2 End User", 9),
    ("sol23-ss5", "sol23-ss600mp-prom", "Solaris 2.3 Edition II End User", 9),
    ("sol24-ss5", "sol24-ss600mp-prom", "Solaris 2.4 HW 3/95 End User", 9),
    ("sol25-ss5", "sol25-ss600mp-prom", "Solaris 2.5 HW 1/96 End User", 9),
    ("sol251-ss5", "sol251-ss600mp-prom", "Solaris 2.5.1 11/97 End User", 37),
]
for _base, _name, _what, _minutes in _SS600MP_PROM_SOLARIS:
    TARGETS[_name] = _ss600mp_prom(
        _base, _name, f"{_what} on a SPARCserver 600MP (the Sun 600MP PROM ss600mp.bin, one CPU)", _minutes)

# NeXTSTEP 3.3 and OPENSTEP 4.2 (Mach) for SPARC: the CD's text stage (language, disk, copy the base
# system) and, after a reboot into the disk, Configure and the graphical Installer, all on the TCX
# framebuffer with the Sun keyboard and mouse (not on ttya). The installed disk boots only under the
# Sun PROM ss5.bin (OpenBIOS stops in NeXT's boot program) and only with `-v` typed at its `boot:`
# prompt (its boot graphics end in "Data Access Error" on QEMU's 8-bit TCX). README.md and
# submodules/SPARC.md, "NeXTSTEP 3.3 and OPENSTEP 4.2".
_NEXT_BLOCKED = ("Without a delayed ESP interrupt the guest's SCSI driver deadlocks (it spins at PIL 4 on a lock"
                 " that the code it interrupted holds) because QEMU's ESP raises its interrupt in the same"
                 " instruction that starts a command: each of 6 installs with the published packages (11.1.3-2+wsh21 and +wsh22) stopped that way"
                 " (while mounting root, preparing the disk or copying). pve-qemu patch wsh/0040 and the VM option"
                 " machine: SS-5,esp-irq-latency=500 (qemu-server, set in the profile; published in pve-qemu-kvm"
                 " 11.1.3-2+wsh24 and qemu-server 9.2.19+wsh2) fix it; the targets wait for framebuffer scenarios"
                 " (TCX, keyboard and mouse) and a Sun PROM boot with -v after the CD stage.")
_NEXT = {
    "status": "catalogue",
    "blocked": _NEXT_BLOCKED,
    "method": "scripted",
    # ss5.bin for the whole install: the CD boots under it, the installed disk only under it
    # esp-irq-latency: the ESP's interrupt 500 us after the event, or NeXT's SCSI driver deadlocks
    "profile": {**SPARC32, "machine": "SS-5,esp-irq-latency=500", "bios": "ss5.bin", "memory": 256, "ostype": "other",
                "vga": "tcx"},
    "disk": {"bus": "scsi3", "size": 2, "label": None},  # the installer writes its own (NeXT) label
    "boot": "scsi3",
    # the setup ends logged in as `me` (no password; root has none either)
    "login": {"user": "me", "console": "the TCX framebuffer (VNC console)"},
}
TARGETS["nextstep33-ss5"] = {
    **_NEXT,
    "title": "NeXTSTEP 3.3 on a SPARCstation 5 (ss5.bin, TCX)",
    "media": [{"name": "nextstep33_risc.iso", "drive": "scsi6"}],
    "hostname": "nextstep33",
}
TARGETS["openstep42-ss5"] = {
    **_NEXT,
    "title": "OPENSTEP 4.2 for Mach on a SPARCstation 5 (ss5.bin, TCX)",
    "media": [{"name": "Openstep-4.2-Intel-User.iso", "drive": "scsi6"}],
    "hostname": "openstep42",
}

# Plan 9 2nd Edition (1995), the only edition with a sun4m kernel (sys/src/9/ss10, the SPARCstation 10
# and 20). Its terminal loads the kernel by `boot net` (RARP, TFTP) and takes its root from the CD or a
# kfs disk; the lab does both (scenarios/plan9-boot.py, matrix `plan9`; README.md and
# submodules/SPARC.md, "Plan 9").
TARGETS["plan9-2e-ss20"] = {
    "title": "Plan 9 2nd Edition on a SPARCstation 20 (ss20_v2.25_rom, ttya)",
    "status": "catalogue",
    "blocked": ("The kernel comes by `boot net`, and PVE has no RARP and TFTP server for a VM (the lab runs"
                " netboot.py on its tap); qemu-server has no option for the IOMMU bypass the kernel needs"
                " (pve-qemu wsh/0181, -global sun4m-iommu.enable-bit=on) and refuses ss10_v2.25_rom on SS-10;"
                " 8 1/2 needs a framebuffer the kernel finds (it looks for \"cgthree\" in"
                " the SBus card's first bytes, QEMU's cg3 FCode starts otherwise). The install is by hand:"
                " disk/prep, disk/kfs, mkfs | mkext from the CD, a kernel built with kfs.root (its awk needs"
                " pve-qemu wsh/0283: one-operand FPops with rs1 set)."),
    "method": "scripted",
    "profile": {**SPARC32, "machine": "SS-20", "bios": "ss20_v2.25_rom", "memory": 448, "ostype": "other"},
    "disk": {"bus": "scsi3", "size": 1, "label": None},  # disk/prep writes Plan 9's own partition table
    "media": [{"name": "plan9-2e.iso", "drive": "scsi6"}],
    "boot": "scsi3",  # the PROM's `boot net` loads the kernel; its root is the kfs on target 3
    "login": {"user": "tor", "console": "ttya (9600 baud, no password)"},
    "hostname": "plan9",
}


def automated():
    return [name for name, t in TARGETS.items() if t["status"] == "automated"]


def problems():
    """What is wrong with the catalogue's own structure (tests/test_targets.py checks the profiles
    against qemu-server's tables); [] when nothing."""
    out = []
    for name, t in TARGETS.items():
        for key in ("title", "status", "profile", "disk", "media", "method", "boot", "login", "hostname"):
            if key not in t:
                out.append(f"{name}: no {key}")
        if t.get("status") not in ("automated", "catalogue"):
            out.append(f"{name}: status {t.get('status')!r}")
        if t.get("status") == "catalogue" and not t.get("blocked"):
            out.append(f"{name}: a catalogue entry says what blocks it")
        if t.get("status") == "automated":
            for key in ("install", "firstboot", "check", "network", "net_modes"):
                if key not in t:
                    out.append(f"{name}: automated without {key}")
        drives = set()
        for med in t.get("media", []):
            if med["name"] not in MEDIA:
                out.append(f"{name}: medium {med['name']} isn't in MEDIA")
            # qemu-server's cd_as_disk: sparc32 SCSI CD-ROMs only, and no live medium change (a scsi-hd
            # has no removable medium, so a swap would wait for the next start)
            if med.get("as_disk") and (t.get("profile", {}).get("arch") != "sparc" or not med["drive"].startswith("scsi")
                                       or med.get("at", "start") != "start"):
                out.append(f"{name}: as_disk is for a sparc32 SCSI CD-ROM at the start only ({med['name']})")
            if med.get("at", "start") == "start":
                if med["drive"] in drives:
                    out.append(f"{name}: two media in {med['drive']} at the start")
                drives.add(med["drive"])
        if t.get("method") not in ("scripted", "unattended"):
            out.append(f"{name}: method {t.get('method')!r}")
        if t.get("method") == "unattended":
            ans = t.get("install", {}).get("answers") or {}
            if not ans.get("format") or not re.fullmatch(r"(scsi|ide|sata|floppy)\d+", ans.get("drive", "")):
                out.append(f"{name}: unattended without install answers (format, drive)")
            elif ans["drive"] in drives | {t.get("disk", {}).get("bus")}:
                out.append(f"{name}: the answer CD's drive {ans['drive']} is taken")
        # the marker is typed with echo '...' (solaris-firstboot.py, netbsd-firstboot.py)
        if any("'" in str(t.get(k, "")) for k in ("title", "hostname", "dhcp_note")):
            out.append(f"{name}: a single quote in what the marker file gets")
        disk = t.get("disk", {})
        if disk.get("label") == "sun" and disk.get("geometry"):
            g = disk["geometry"]
            if (g["ncyl"] + g["acyl"]) * g["heads"] * g["sectors"] * 512 > disk["size"] << 30:
                out.append(f"{name}: the label is bigger than the disk")
        if "sizes" in disk:
            if not disk["sizes"] or any(s not in DISKS for s in disk["sizes"]):
                out.append(f"{name}: disk sizes {disk['sizes']} aren't all in DISKS")
            elif (disk["size"], disk["geometry"]) != (DISKS[disk["sizes"][0]]["size"], DISKS[disk["sizes"][0]]["geometry"]):
                out.append(f"{name}: the disk isn't its default size {disk['sizes'][0]}")
        if "free" in disk and (not disk["size"] < disk["free"]["max"] <= 1023 or not disk["free"].get("why")
                               or (disk.get("label") != "sun") != ("blank" in disk["free"])):
            out.append(f"{name}: free disk sizes: max (GiB), why, and blank for a disk without a label")
    for dname, d in DISKS.items():
        g = d["geometry"]
        if (g["ncyl"] + g["acyl"]) * g["heads"] * g["sectors"] * 512 > d["size"] << 30:
            out.append(f"disk {dname}: the label is bigger than the image")
    for fname, med in MEDIA.items():
        if med["content"] not in ("iso", "floppy"):
            out.append(f"{fname}: content {med['content']!r}")
        if len(med["sha256"]) != 64 or not med["size"]:
            out.append(f"{fname}: size and sha256 of the tested medium")
        if med.get("lab_dir") not in (None, "floppy"):
            out.append(f"{fname}: lab_dir is 'floppy' (the lab's floppy directory) or absent")
        if "from" in med and "files" in med["from"]:
            f = med["from"]
            if f.get("convert") not in FILE_CONVERSIONS or not f.get("dir") or not f["files"] or any(
                    not isinstance(size, int) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                    for size, digest in f["files"].values()):
                out.append(f"{fname}: made from files: a known conversion, the lab directory, (size, sha256) each")
        elif "from" in med and (med["from"].get("name") not in MEDIA or med["from"].get("convert") not in {**CONVERSIONS, **ISO_EDITS}):
            out.append(f"{fname}: made from {med['from']}: a medium in MEDIA and a known conversion")
    for bname, b in POST_INSTALL.items():
        if b.get("medium") not in MEDIA:
            out.append(f"post-install {bname}: medium {b.get('medium')} isn't in MEDIA")
        for tname in b.get("targets", []):
            if tname not in TARGETS or TARGETS[tname].get("firstboot", {}).get("scenario") != "solaris-firstboot.py":
                out.append(f"post-install {bname}: {tname} isn't a Solaris target with solaris-firstboot.py")
                continue
            drive = bundle_drive(b, TARGETS[tname])
            if not drive:
                out.append(f"post-install {bname}: no ide_drive for {tname}")
            # scsi4, ide1: --data-disk (install.data_disk_bus)
            elif drive in {m["drive"] for m in TARGETS[tname]["media"]} | {TARGETS[tname]["disk"]["bus"], "scsi4", "ide1"}:
                out.append(f"post-install {bname}: drive {drive} is taken on {tname}")
    for fname, med in MEDIA.items():
        if med.get("local_only") and med.get("url"):
            out.append(f"{fname}: a local-only medium has no URL")
    for name, t in TARGETS.items():
        op = t.get("os_packages")
        solaris = t.get("firstboot", {}).get("scenario") == "solaris-firstboot.py"
        if op and (not solaris or op.get("medium") not in {m["name"] for m in t.get("media", [])}
                   or not re.fullmatch(r"Solaris_(2\.\d|[89])/Product", op.get("product", ""))):
            out.append(f"{name}: os_packages: a Solaris target's own medium and its Solaris_2.x/Product"
                       " (Solaris_8/Product, Solaris_9/Product)")
        arch = t.get("profile", {}).get("arch")
        for fb in t.get("vga_after", []):
            if not solaris or (arch, fb) not in {("sparc", "cg3"), ("sparc", "tcx"), ("sparc", "cg6"), ("sparc", "cg14"),
                                                 ("sparc64", "ati")}:
                out.append(f"{name}: vga_after {fb!r}: cg3, tcx, cg6 or cg14 on a sparc32 Solaris target, ati on a"
                           " sparc64 one")
            elif fb == "tcx" and not (op and op.get("tcx")):
                out.append(f"{name}: vga_after tcx needs os_packages with its tcx packages")
        for fb in ("tcx", "ati"):
            if op and op.get(fb) and fb not in t.get("vga_after", []):
                out.append(f"{name}: os_packages {fb}: packages for a --vga {fb} the target has no vga_after for")
        for opt in t.get("net_refuse", {}):
            if opt not in ("dns", "domain", "gateway", "netmask"):
                out.append(f"{name}: net_refuse {opt!r}")
    return out


# The x86 retro targets (DOS from floppies) live in targets_dos.py.
import targets_dos  # noqa: E402

MEDIA.update(targets_dos.MEDIA)
TARGETS.update(targets_dos.TARGETS)
