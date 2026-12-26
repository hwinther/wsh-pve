"""Answer media: a small CD image made on the node from a target's answers (never from vendor files),
which the installer reads its answer file from (README.md, "Install methods", unattended). And one
CD that does hold vendor files, OpenBSD 5.9's sets (openbsd_sets: made with `lab.py media --convert`
from the release's files, each checked against its sha256 first). And the ReactOS CD with the
lab's answer file put in place of the release's (iso_replace, reactos_unattend; README.md, "ReactOS").

    iso9660({"KS.CFG": b"..."}, "WSH_LAB_KS")   -> the bytes of a one-directory ISO 9660 image
    kickstart(ip=..., netmask=...)                -> Red Hat 6.2's ks.cfg (README.md, "Red Hat Linux 6.2")
    openbsd_sets({"base59.tgz": b"...", ...})    -> OpenBSD's sets on a CD, names in Rock Ridge
    iso_replace(src, dst, {"/i386/unattend.inf": b"..."})  -> a copy of a CD with small files replaced
    reactos_unattend()                            -> those edits for the ReactOS CD

Standard library only: the node needs no genisoimage, and tests/test_targets.py reads the image back
with dos_tools.Iso.
"""
import hashlib
import os
import re
import struct
import zlib

SECTOR = 2048
# ISO 9660 level 1 file names: 8.3, d-characters only
NAME = re.compile(r"[A-Z0-9_]{1,8}(\.[A-Z0-9_]{0,3})?")
VOLUME = re.compile(r"[A-Z0-9_]{1,32}")


def _both16(n):
    return struct.pack("<H", n) + struct.pack(">H", n)


def _both32(n):
    return struct.pack("<I", n) + struct.pack(">I", n)


# 1970-01-01 00:00:00 UTC: fixed, so the same answers give the same image
_RECORDED = bytes([70, 1, 1, 0, 0, 0, 0])
_VOLUME_DATE = b"1970010100000000\x00"


def _record(name, lba, size, is_dir, system_use=b""):
    rec = (bytes([0]) + _both32(lba) + _both32(size) + _RECORDED + bytes([2 if is_dir else 0, 0, 0])
           + _both16(1) + bytes([len(name)]) + name)
    rec += b"\x00" * (len(rec) % 2 == 0)  # padded to an even length (33 + name length)
    rec += system_use + b"\x00" * (len(system_use) % 2)
    return bytes([len(rec) + 1]) + rec


# Rock Ridge (SUSP / RRIP 1.10), just enough for the names: SP and ER in the root's "." record (the
# ER identifier is what OpenBSD's cd9660 looks for before it reads any RRIP entry), then NM (the
# name) and PX (mode 0444 or 0555, one link, root) in each record
_SUSP_SP = b"SP\x07\x01\xbe\xef\x00"
_RRIP_ID, _RRIP_DES, _RRIP_SRC = b"RRIP_1991A", b"ROCK RIDGE POSIX NAMES", b"WSH-PVE ANSWER_MEDIA"
_RRIP_ER = (b"ER" + bytes([8 + len(_RRIP_ID) + len(_RRIP_DES) + len(_RRIP_SRC), 1,
                           len(_RRIP_ID), len(_RRIP_DES), len(_RRIP_SRC), 1]) + _RRIP_ID + _RRIP_DES + _RRIP_SRC)


def _rrip_px(mode):
    return b"PX\x24\x01" + _both32(mode) + _both32(1) + _both32(0) + _both32(0)


def _rrip_nm(name):
    return b"NM" + bytes([5 + len(name), 1, 0]) + name


def iso9660(files, volume="CDROM", rock_ridge=None):
    """A one-directory ISO 9660 image (level 1, no Joliet) with `files` ({8.3 name in upper case:
    bytes}); Linux shows the names in lower case (`ks.cfg`). `rock_ridge` ({8.3 name: the name it
    shows}) adds Rock Ridge names (any case, longer than 8.3), which Linux and OpenBSD show instead."""
    if not VOLUME.fullmatch(volume):
        raise ValueError(f"volume ID {volume!r}: up to 32 of A-Z 0-9 _")
    for name in files:
        if not NAME.fullmatch(name):
            raise ValueError(f"{name!r}: not an ISO 9660 level 1 name (8.3, A-Z 0-9 _)")
    if rock_ridge is not None:
        if set(rock_ridge) != set(files) or len(set(rock_ridge.values())) != len(files):
            raise ValueError("rock_ridge: one distinct name for each file")
        for posix in rock_ridge.values():
            if not re.fullmatch(r"[A-Za-z0-9._+-]{1,64}", posix) or posix in (".", ".."):
                raise ValueError(f"Rock Ridge name {posix!r}: up to 64 of A-Z a-z 0-9 . _ + -")
    names = sorted(files)
    root_lba, data_lba = 20, 21
    extents, lba = {}, data_lba
    for name in names:
        extents[name] = lba
        lba += max(1, -(-len(files[name]) // SECTOR))
    total = lba
    rr = rock_ridge is not None
    root = (_record(b"\x00", root_lba, SECTOR, True, _SUSP_SP + _rrip_px(0o40555) + _RRIP_ER if rr else b"")
            + _record(b"\x01", root_lba, SECTOR, True, _rrip_px(0o40555) if rr else b""))
    for name in names:
        su = _rrip_px(0o100444) + _rrip_nm(rock_ridge[name].encode()) if rr else b""
        root += _record(f"{name};1".encode(), extents[name], len(files[name]), False, su)
    if len(root) > SECTOR:
        raise ValueError("too many files for one directory sector")
    path_l = bytes([1, 0]) + struct.pack("<I", root_lba) + struct.pack("<H", 1) + b"\x00\x00"
    path_m = bytes([1, 0]) + struct.pack(">I", root_lba) + struct.pack(">H", 1) + b"\x00\x00"
    pvd = (bytes([1]) + b"CD001" + bytes([1, 0]) + b" " * 32 + volume.encode().ljust(32) + b"\x00" * 8
           + _both32(total) + b"\x00" * 32 + _both16(1) + _both16(1) + _both16(SECTOR)
           + _both32(len(path_l))  # one record: 8 bytes, the root's 1-byte name and its padding
           + struct.pack("<I", 18) + struct.pack("<I", 0) + struct.pack(">I", 19) + struct.pack(">I", 0)
           + _record(b"\x00", root_lba, SECTOR, True)
           + b" " * 128 * 4 + b" " * 37 * 3 + _VOLUME_DATE * 2 + b"0" * 16 + b"\x00" + _VOLUME_DATE + bytes([1, 0]))
    terminator = bytes([255]) + b"CD001" + bytes([1])
    image = bytearray(total * SECTOR)
    for at, data in ((16, pvd), (17, terminator), (18, path_l), (19, path_m), (root_lba, root)):
        image[at * SECTOR:at * SECTOR + len(data)] = data
    for name in names:
        image[extents[name] * SECTOR:extents[name] * SECTOR + len(files[name])] = files[name]
    return bytes(image)


def image(fmt, ip, netmask, gateway=None, dns=(), domain=None, hostname=None, proxy=None):
    """The answer CD of a target's install "answers" format, from the network `lab.py install` gives
    the installer (--ip, --netmask; the preseed file also takes --gateway, --dns, --domain, the host
    name and --apt-proxy: Debian's netinst fetches its packages during the install)."""
    if fmt == "kickstart":
        return iso9660({"KS.CFG": kickstart(ip, netmask).encode()}, "WSH_LAB_KS")
    if fmt == "preseed":
        return iso9660({"PRESEED.CFG": preseed(ip, netmask, gateway, dns, domain, hostname, proxy).encode(),
                        "WSHLAB": PRESEED_LOADER.encode()}, "WSH_LAB_PRESEED")
    if fmt == "preseed-ports":
        return iso9660({"PRESEED.CFG": preseed_ports(ip, netmask, gateway, dns, domain, hostname, proxy).encode(),
                        "WSHLAB": PRESEED_PORTS_LOADER.encode()}, "WSH_LAB_PRESEED")
    if fmt == "preseed-wheezy":
        return iso9660({"PRESEED.CFG": preseed_wheezy(ip, netmask, gateway, dns, domain, hostname, proxy).encode(),
                        "WSHLAB": PRESEED_LOADER_WHEEZY.encode()}, "WSH_LAB_PRESEED")
    if fmt == "sysinstall4":
        return sysinstall4()
    raise ValueError(f"answer format {fmt!r}")


FORMATS = ("kickstart", "preseed", "preseed-ports", "preseed-wheezy", "sysinstall4")


# --- FreeBSD 4.11's sysinstall ------------------------------------------------------------------------

def sysinstall4():
    """The answer floppy of FreeBSD 4.11's sysinstall (its scripted mode, sysinstall(8)): install.cfg on a
    FAT floppy, which Load Config asks for (it takes a floppy only). The whole disk da0 for FreeBSD, the
    base, crypto and manual page sets from the CD, a getty on COM1 (ttyd0), no network: the first boot
    writes it. The sizes are in 512-byte blocks."""
    return fat12_image({"INSTALL.CFG": b"""\
debug=yes
nonInteractive=yes
noWarn=yes
releaseName=4.11-RELEASE
mediaSetCDROM
dists=bin manpages crypto
distSetCustom
disk=da0
partition=all
bootManager=standard
diskPartitionEditor
da0s1-1=ufs 524288 /
da0s1-2=swap 524288 none
da0s1-3=ufs 1048576 /var 1
da0s1-4=ufs 0 /usr 1
diskLabelEditor
installCommit
command=/usr/bin/perl -pi -e 's/^(ttyd0\\s+"[^"]+"\\s+)\\S+\\s+off/${1}vt100 on/' /etc/ttys
system
command=/bin/echo 'autoboot_delay="3"' >> /boot/loader.conf
system
shutdown
"""}, "WSHANSWERS")


# --- OpenBSD 5.9 sets CD -----------------------------------------------------------------------------

def iso_name(name):
    """An ISO 9660 level 1 name for `name`: upper case, 8.3, other characters as `_`
    ("INSTALL.sparc" -> "INSTALL.SPA", "SHA256.sig" -> "SHA256.SIG")."""
    base, dot, ext = name.upper().partition(".")
    clean = lambda part, n: re.sub(r"[^A-Z0-9_]", "_", part)[:n]  # noqa: E731
    return clean(base, 8) + ("." + clean(ext.replace(".", "_"), 3) if dot else "")


def openbsd_sets(files, volume="OPENBSD_SETS"):
    """A CD with OpenBSD's install sets in its root ({file name as in the release: bytes}, e.g.
    "base59.tgz", "bsd", "bsd.rd", "SHA256.sig", "INSTALL.sparc"), for the installer's "Location of
    sets? (cd0 cd1 ...)" (README.md, "OpenBSD 5.9 on sun4m"): OpenBSD/sparc 5.9 has no install CD with
    the sets, only cd59.iso.

    Unlike the answer CDs, this one holds vendor files: `lab.py media <target> --convert <directory>`
    makes it on the node from the release's files, each checked against the sha256 in targets.MEDIA
    first, and the result is the same image byte for byte (no dates, sorted names), so it has a tested
    sha256 like any medium. The release's names are Rock Ridge names (OpenBSD 5.9's cd9660 shows the
    ISO 9660 names as they are, upper case, and the installer finds no sets by those), so with
    SHA256.sig on it the installer checks the sets' signature itself."""
    isos = {}
    for name in files:
        iso = iso_name(name)
        if iso in isos:
            raise ValueError(f"{name!r} and {isos[iso]!r} get the same ISO 9660 name {iso}")
        isos[iso] = name
    return iso9660({iso: files[name] for iso, name in isos.items()}, volume, rock_ridge=isos)


# --- Red Hat Linux 6.2 ------------------------------------------------------------------------------

def kickstart(ip, netmask, timezone="MET"):
    """Red Hat 6.2's kickstart file for `lab.py install` (anaconda 6.2 reads it with
    `ks=cdrom:/ks.cfg`, from the first CD-ROM it can mount): the Base group and iputils (ping; Base
    has none) from the install CD onto the first disk, a static address on eth0, SILO's screens left
    to the scenario (6.2's kickstart has no answer for them on SPARC), reboot at the end.

    The disk: /boot (32 MB) first, then / and 128 MB swap. SILO's first stage reads its second stage
    through the PROM, which on sun4m reads only the start of the disk: with / alone on a 3 GiB disk
    /boot/second.b landed past 2 GB and neither OpenBIOS nor the SS-5 PROM got past SILO's `S`.

    Root gets no password here: the first boot sets it at passwd's prompts (redhat-firstboot.py), so
    nothing secret is on the image; %post leaves root without one for that first login (the
    installer already put a getty on the serial console, `co:...:/sbin/getty console`, and `console`
    in /etc/securetty) and turns kudzu off, whose hardware probe asks on the console. The host name
    is the first boot's too (`network --hostname` didn't reach /etc/sysconfig/network)."""
    for what, val in (("ip", ip), ("netmask", netmask), ("timezone", timezone)):
        if not re.fullmatch(r"[A-Za-z0-9._/+-]+", val or ""):
            raise ValueError(f"kickstart {what} {val!r}")
    return f"""\
# lab.py install (wsh-pve e2e/sparc answer_media.kickstart): Red Hat Linux 6.2
lang en_US
keyboard sunkeymap
network --bootproto static --ip {ip} --netmask {netmask}
cdrom
install
zerombr yes
clearpart --all
part /boot --size 32
part / --size 1024 --grow
part swap --size 128
mouse none
timezone --utc {timezone}
rootpw --iscrypted *
auth --useshadow --enablemd5
skipx
reboot
%packages
@ Base
iputils
%post
sed 's/^root:[^:]*:/root::/' /etc/shadow > /etc/shadow.wsh && cat /etc/shadow.wsh > /etc/shadow
rm -f /etc/shadow.wsh
/sbin/chkconfig kudzu off
"""


# --- Red Hat Linux 6.0 and 6.1: kickstart over BOOTP and NFS, or from a floppy ------------------------

def kickstart_old(release, ip, netmask, gateway="10.0.2.2", timezone="MET"):
    """The ks.cfg of scenarios/redhat-old-install.py for Red Hat 6.0 or 6.1 (README.md, "Red Hat Linux
    6.0 and 6.1 installs"). The same system as 6.2's kickstart() where the installers allow it: Base,
    / and 128 MB swap, root's password left empty for the first login, kudzu off.

    6.1 reads it from a FAT floppy with `ks=floppy` (fat12_image; the loader mounts the floppy as
    vfat). It has /boot first, as 6.2 (SILO's second stage near the start of the disk), a static
    address, and no method line: its loader takes no `url` from kickstart (setupKickstart() sets no
    image URL for it, and anaconda's kickstart.py has no handler and would stop on it), so the loader
    asks for the method and the scenario answers HTTP; anaconda gets the file with --kickstart.

    6.0 (the old C installer: the commands in doc/README.ks's order) gets it with `ks`, by BOOTP and
    NFS (kickstart_nfs.py; its kernel has no vfat for the floppy). It installs from the tree ISO on the
    CD drive (`cdrom`), and differs from 6.1 in what its installer refuses or asks:
    - `network --bootproto bootp`: with a static address it has no host name and stops at "Hostname
      Lookup"; the BOOTP reply names the host, and %post writes the static configuration of eth0.
    - no /boot: "The /boot directory must be on the root filesystem" on SPARC.
    - `skipx yes`: Xconfigurator reads skipx itself and stops at "bad argument to skipx command".
    - %post adds a getty on ttyS0 and ttyS0 to /etc/securetty: it installs on the framebuffer, so the
      system has mingetty on tty1-6 alone, and the first boot logs in on the serial console. 6.0's
      util-linux has no agetty: getty_ps's getty (in Base) on a 9600 baud direct line (DT9600)."""
    for what, val in (("ip", ip), ("netmask", netmask), ("gateway", gateway), ("timezone", timezone)):
        if not re.fullmatch(r"[A-Za-z0-9._/+-]+", val or ""):
            raise ValueError(f"kickstart {what} {val!r}")
    if release in ("5.1", "5.2"):
        return _kickstart_5x(release, ip, netmask, gateway, timezone)
    if release not in ("6.0", "6.1"):
        raise ValueError(f"kickstart_old release {release!r}")
    old = release == "6.0"
    source = "cdrom\n" if old else ""
    static = f"network --bootproto static --ip {ip} --netmask {netmask} --gateway {gateway}"
    network = "network --bootproto bootp" if old else static
    boot = "" if old else "part /boot --size 32\n"
    skipx = "skipx yes" if old else "skipx"
    serial = ("grep -q '^ttyS0$' /etc/securetty || echo ttyS0 >> /etc/securetty\n"
              "grep -q '^DT9600#' /etc/gettydefs || "
              "echo 'DT9600# B9600 CS8 CLOCAL # B9600 SANE -ISTRIP CLOCAL #@S login: #DT9600' >> /etc/gettydefs\n"
              "echo 'S0:2345:respawn:/sbin/getty ttyS0 DT9600 vt100' >> /etc/inittab\n"
              "printf 'DEVICE=eth0\\nBOOTPROTO=static\\nIPADDR=%s\\nNETMASK=%s\\nONBOOT=yes\\n' "
              f"{ip} {netmask} > /etc/sysconfig/network-scripts/ifcfg-eth0\n"
              f"grep -q '^GATEWAY=' /etc/sysconfig/network || echo GATEWAY={gateway} >> /etc/sysconfig/network\n"
              ) if old else ""
    return f"""\
# wsh-pve e2e/sparc answer_media.kickstart_old: Red Hat Linux {release}
lang {"en" if old else "en_US"}
{network}
{source}keyboard sunkeymap
zerombr yes
clearpart --all
{boot}part / --size 1024 --grow
part swap --size 128
install
mouse none
timezone --utc {timezone}
{skipx}
rootpw --iscrypted *
auth --useshadow --enablemd5
reboot
%packages
@ Base
%post
sed 's/^root:[^:]*:/root::/' /etc/shadow > /etc/shadow.wsh && cat /etc/shadow.wsh > /etc/shadow
rm -f /etc/shadow.wsh
/sbin/chkconfig kudzu off
{serial}"""


def _kickstart_5x(release, ip, netmask, gateway, timezone):
    """kickstart_old() for Red Hat 5.1 and 5.2: the C installer's first kickstart (the tree's
    doc/README.ks says it isn't available on SPARC, but the SPARC installer has it all). Read with `ks`
    by BOOTP and NFS (kickstart_nfs.py): `ks=floppy` mounts the floppy as msdos, which the installer's
    2.0 kernel refuses ("mount failed: Operation not supported by device"). Only the commands of
    misc/src/install/kickstart.c's table: no auth, skipx or reboot (an unknown command stops at a
    "Kickstart Error" box), so the install ends at "Congratulations", which the scenario answers; SILO
    is installed without a question. The CD method, / and swap on the Sun-labelled disk (clearpart
    --all empties the label's slices; without a label the installer stops at "Corrupt Sun disklabel").
    Swap is 100 MB: libfdisk refuses a swap partition over (4096-10)*8 pages of 4 KiB (127.7 MB; the
    old swap format) with "Not enough free space". Base, the root password "*" emptied by %post, as
    for 6.x. The installer brought eth0 up by BOOTP and writes BOOTPROTO=bootp whatever `network`
    says, so %post writes the static configuration; the serial getty is the installer's own
    (setconsole: getty on cua0, cua0 in /etc/securetty)."""
    import ipaddress
    net = ipaddress.ip_network(f"{ip}/{netmask}", strict=False)
    return f"""\
# wsh-pve e2e/sparc answer_media.kickstart_old: Red Hat Linux {release}
lang en
cdrom
zerombr yes
clearpart --all
part / --size 1024 --grow
part swap --size 100
install
timezone --utc {timezone}
rootpw --iscrypted *
%packages
@ Base
%post
for f in /etc/passwd /etc/shadow; do
  [ -f $f ] && sed 's/^root:[^:]*:/root::/' $f > $f.wsh && cat $f.wsh > $f && rm -f $f.wsh
done
cfg=/etc/sysconfig/network-scripts/ifcfg-eth0
printf 'DEVICE=eth0\\nBOOTPROTO=none\\nONBOOT=yes\\nIPADDR={ip}\\nNETMASK={netmask}\\n' > $cfg
printf 'NETWORK={net.network_address}\\nBROADCAST={net.broadcast_address}\\n' >> $cfg
grep -q '^GATEWAY=' /etc/sysconfig/network || printf 'GATEWAY={gateway}\\nGATEWAYDEV=eth0\\n' >> /etc/sysconfig/network
"""


# --- Debian GNU/Linux 4.0 "etch" ---------------------------------------------------------------------

# What preseed/early_command on SILO's boot line runs (debian-installer reads the kernel command line
# into its database at start-up and runs that command right away, before any question): the answer
# CD's SCSI target is in the command (_debian.boot_line), this script (`wshlab`) is on the CD. It loads the
# preseed file, unmounts the CD and takes it out of the kernel's sight, because Etch's cdrom-detect
# mounts the first CD-ROM that mounts at all as the install CD and gives up when that isn't Debian's
# (the answer CD on target 5 comes before the netinst on 6); and it hides the floppy drive.
PRESEED_LOADER = """# lab.py install (wsh-pve e2e/sparc answer_media.PRESEED_LOADER): run by preseed/early_command
set -e
debconf-set-selections /mnt/preseed.cfg
dev=
while read d m rest; do [ "$m" != /mnt ] || dev=$d; done < /proc/mounts
sys=$(udevinfo -q path -n "$dev")
umount -l /mnt  # busybox's plain umount fails here (ENOSYS); the lazy one works
echo 1 > "/sys$sys/device/delete"
# The floppy drive QEMU's sun4m always has (empty): partman's disk scan opens it, and Linux 2.6.18's
# floppy driver oopses in reset_interrupt (NULL pointer, in keventd), which stops the installer;
# without a device node the scan skips it
echo 'KERNEL=="fd[0-9]*", OPTIONS+="ignore_device"' > /etc/udev/rules.d/00-wsh-lab-nofloppy.rules
rm -rf /dev/fd[0-9]* /dev/floppy
logger -t wsh-lab "preseed loaded from $dev; $sys removed; no floppy device nodes"
"""

ETCH_MIRROR = ("archive.debian.org", "/debian")  # etch's packages since 2012 (sparc: still served)


def preseed(ip, netmask, gateway=None, dns=(), domain=None, hostname=None, proxy=None, timezone="Etc/UTC"):
    """Debian 4.0 (etch) debian-installer's preseed file for `lab.py install` (README.md, "Debian
    GNU/Linux 4.0"): the network static on eth0 (the netinst fetches the base system from
    archive.debian.org, so the router and a name server must reach it), etch from archive.debian.org
    without a signature check, the first (blank) disk with /boot (40-64 MB, ext2) first, then /
    (ext3) and 128-256 MB swap, no tasks (the base system and the kernel), SILO on the disk, reboot at
    the end.

    The disk: SILO's first stage reads its second stage through the PROM, which on sun4m reads only
    the start of the disk (Red Hat 6.2: /boot/second.b past 2 GB never loaded), hence /boot first.
    partman-auto/disk names it (devfs name), or partman asks for the partitioning method; partman
    writes the Sun label itself (on an old one the new label kept its geometry and / didn't fit).

    The archive: every key that signed etch on archive.debian.org has expired (2009-2013);
    debian-installer's own debian-installer/allow_unauthenticated makes debootstrap run without
    --keyring and apt allow unauthenticated packages until the end of the install (base-installer
    writes /etc/apt/apt.conf.d/00AllowUnauthenticated and finish-install removes it). The security
    archive (security.debian.org, apt-setup/security_host) is left out: etch's isn't served there.

    `proxy` (--apt-proxy, e.g. an apt-cacher-ng): mirror/http/proxy, which debootstrap and apt use
    during the install; debian-installer also writes it to the installed system's /etc/apt/apt.conf
    (Acquire::http::Proxy), its documented behaviour, so later apt-get runs use the same cache. A
    proxy by address on the guest's own network (the lab's apt cache pinhole, pve_matrix.py
    --apt-cache) replaces the router and the name server: the proxy gets whole URLs and resolves
    archive.debian.org itself, and the guest has no route anywhere else.

    Root gets the hash `*` here (no password works) and the late command empties it, so nothing secret is
    on the image: the first boot logs in on ttyS0 without one and sets it (debian-firstboot.py).
    The late command also comments out the netinst's `deb cdrom:` line in sources.list (the CD is
    ejected after the install; apt would ask for it), and without a router or name server removes
    the ones etch's netcfg puts in for them (the network's first address).
    No user is made here (passwd/make-user false); the first boot adds the optional one."""
    dns = list(dns or [])
    for what, val in (("ip", ip), ("netmask", netmask), ("gateway", gateway), ("timezone", timezone),
                      *(("dns", d) for d in dns), ("domain", domain), ("hostname", hostname)):
        if val is not None and not re.fullmatch(r"[A-Za-z0-9._/+-]+", val):
            raise ValueError(f"preseed {what} {val!r}")
    if proxy is not None and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?", proxy):
        raise ValueError(f"preseed proxy {proxy!r}: an http(s)://host[:port] URL")
    if (not gateway or not dns) and not (proxy and re.fullmatch(r"https?://\d+\.\d+\.\d+\.\d+(:[0-9]{1,5})?/?", proxy)):
        raise ValueError("preseed: the netinst needs a router (--gateway) and a name server (--dns), or a proxy"
                         " by address (--apt-proxy http://A.B.C.D:PORT)")
    recipe = ("wshlab :: "
              "40 500 64 ext2 $bootable{ } method{ format } format{ } use_filesystem{ } filesystem{ ext2 } mountpoint{ /boot } . "
              "1000 10000 1000000000 ext3 method{ format } format{ } use_filesystem{ } filesystem{ ext3 } mountpoint{ / } . "
              "128 512 256 linux-swap method{ swap } format{ } .")
    host, directory = ETCH_MIRROR
    # etch's netcfg fills an empty router (and name server) with the network's first address, so
    # without --gateway/--dns the late command takes them out of the installed system again
    late = "chroot /target passwd -d root; chroot /target sed -i 's/^deb cdrom:/# deb cdrom:/' /etc/apt/sources.list"
    if not gateway:
        late += "; chroot /target sed -i '/^[[:space:]]*gateway /d' /etc/network/interfaces"
    if not dns:
        late += "; chroot /target sed -i '/^nameserver /d' /etc/resolv.conf"
    return f"""\
# lab.py install (wsh-pve e2e/sparc answer_media.preseed): Debian GNU/Linux 4.0 (etch), sparc
d-i preseed/early_command string
d-i debian-installer/locale string en_US
d-i console-keymaps-sun/keymap select us
d-i netcfg/choose_interface select eth0
d-i netcfg/disable_dhcp boolean true
d-i netcfg/get_ipaddress string {ip}
d-i netcfg/get_netmask string {netmask}
d-i netcfg/get_gateway string {gateway or ""}
d-i netcfg/get_nameservers string {" ".join(dns)}
d-i netcfg/confirm_static boolean true
d-i netcfg/get_hostname string {hostname or "debian"}
d-i netcfg/get_domain string {domain or ""}
d-i mirror/country string enter information manually
d-i mirror/http/hostname string {host}
d-i mirror/http/directory string {directory}
d-i mirror/http/proxy string {proxy or ""}
d-i mirror/suite string etch
d-i debian-installer/allow_unauthenticated string true
d-i apt-setup/security_host string
d-i clock-setup/utc boolean true
d-i time/zone string {timezone}
d-i partman-auto/disk string /dev/discs/disc0/disc
d-i partman-auto/method string regular
d-i partman-auto/expert_recipe string {recipe}
d-i partman/confirm_write_new_label boolean true
d-i partman/choose_partition select Finish partitioning and write changes to disk
d-i partman/confirm boolean true
d-i passwd/root-login boolean true
d-i passwd/root-password-crypted password *
d-i passwd/make-user boolean false
tasksel tasksel/first multiselect
popularity-contest popularity-contest/participate boolean false
d-i finish-install/reboot_in_progress note
d-i preseed/late_command string {late}
"""


# --- Debian 13 (debian-ports sparc64) -----------------------------------------------------------------

# Run by preseed/early_command (_debian13.boot_options mounts the answer CD on /mnt first). It loads the
# preseed file and takes the answer CD out of the kernel's sight, so that cdrom-detect sees only the
# netinst and the installed system has no CD-ROM it never had in the VM.
PRESEED_PORTS_LOADER = """# lab.py install (wsh-pve e2e/sparc answer_media.PRESEED_PORTS_LOADER): run by preseed/early_command
log() { logger -t wsh-lab "$*"; }
if ! debconf-set-selections /mnt/preseed.cfg; then
  log "debconf-set-selections /mnt/preseed.cfg failed"
  exit 1
fi
dev=
while read d m rest; do [ "$m" != /mnt ] || dev=$d; done < /proc/mounts
umount /mnt || umount -l /mnt || log "umount /mnt failed"
if [ -n "$dev" ] && echo 1 > "/sys/block/${dev#/dev/}/device/delete"; then
  log "preseed loaded from $dev; $dev removed"
else
  log "preseed loaded from ${dev:-?}; the drive is still there"
fi
exit 0
"""

PORTS_MIRROR = ("deb.debian.org", "/debian-ports")  # sparc64 is a port: sid ("unstable") only

# systemd's timeouts in the installed system, a drop-in the late command writes (directory, file, its
# lines): 90 s for a device to show up and for a unit to start are too short under TCG. On an idle host
# udev's coldplug alone took about that long; on a busy one /boot's device, ttyS0 and journald timed out
# and the boot stopped in emergency mode without `login:` (README.md, "Debian 13 on sun4u"). The boot
# scenarios pass the same as kernel options for disks installed before (_debian13.SLOW_BOOT_OPTIONS).
# Each line gets an `echo` of its own in the late command: no backslash (preseed_ports())
PORTS_SYSTEMD_TIMEOUTS = ("/etc/systemd/system.conf.d", "wsh-lab-tcg.conf",
                          ("[Manager]", "DefaultTimeoutStartSec=600s", "DefaultDeviceTimeoutSec=600s"))

# /boot by its partition in the installed fstab, not by UUID. partman's Sun label starts /boot (slice 1) at
# sector 0, so its ext2 superblock is also the whole disk's: udev's blkid gives /dev/sda the same ID_FS_UUID
# and a /dev/disk/by-uuid link, and until the partition's event replaces it the link names /dev/sda.
# systemd-fsck then checked /dev/sda ("is in use", ignored) and boot.mount mounted it while / (sda2) held
# the disk: `fsconfig() failed: /dev/sda: Can't open blockdev`, local-fs.target failed and the boot stopped
# in emergency mode, on any QEMU and either firmware when the mount came first (README.md, "Debian 13 on
# sun4u"). The disk is partman-auto/disk's /dev/sda. A sed of the late command (no backslash)
PORTS_BOOT_FSTAB = "in-target sed -i 's|^UUID=[0-9a-f-]* */boot |/dev/sda1 /boot |' /etc/fstab"


def preseed_ports(ip, netmask, gateway=None, dns=(), domain=None, hostname=None, proxy=None, timezone="Etc/UTC"):
    """Debian 13's debian-installer (the debian-ports sparc64 netinst) preseed file for `lab.py install
    debian13-sun4u` (README.md, "Debian 13 on sun4u"): the network static on the first interface (the
    netinst fetches the base system from deb.debian.org/debian-ports, so the router and a name server
    must reach it, or an --apt-proxy by address replaces both, as for etch), unstable from the ports
    mirror (checked against debian-ports-archive-keyring, which the netinst brings), the first (blank)
    disk with partman's "atomic" recipe on a Sun label (partman writes it), the standard system
    utilities left out and the SSH server in (tasksel's ssh-server), GRUB on the disk, reboot at the end.

    Root gets the hash `*` here (no password works; user-setup takes `!` for "not preseeded" and asks)
    and the late command empties it, so nothing secret is
    on the image: the first boot logs in on ttyS0 without one and sets it (debian13-firstboot.py).
    sshd doesn't let an empty password in (PermitEmptyPasswords no). The late command also takes a
    `deb cdrom:` line out of sources.list (the netinst writes none when it has a mirror) and, without a
    router or name server, what netcfg wrote for them, names /boot by its partition in fstab
    (PORTS_BOOT_FSTAB) and writes systemd's longer timeouts (PORTS_SYSTEMD_TIMEOUTS). No user is made (passwd/make-user false).

    No answer may hold a backslash. The early command's debconf-set-selections runs under a cdebconf
    of its own, which saves the answers to questions.dat escaping only newlines (as backslash-n); the
    installer's main cdebconf loads that file and turns every backslash-n into a newline. A late
    command with printf's backslash-n in it reached preseed_command cut at its first newline (a
    debconf reply is one line): `sh -c` failed on the open quote, the rest stayed in the reply stream,
    finish-install failed and debian-installer went back to its main menu instead of rebooting
    (README.md, "Debian 13 on sun4u")."""
    dns = list(dns or [])
    for what, val in (("ip", ip), ("netmask", netmask), ("gateway", gateway), ("timezone", timezone),
                      *(("dns", d) for d in dns), ("domain", domain), ("hostname", hostname)):
        if val is not None and not re.fullmatch(r"[A-Za-z0-9._/+-]+", val):
            raise ValueError(f"preseed {what} {val!r}")
    if proxy is not None and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?", proxy):
        raise ValueError(f"preseed proxy {proxy!r}: an http(s)://host[:port] URL")
    if (not gateway or not dns) and not (proxy and re.fullmatch(r"https?://\d+\.\d+\.\d+\.\d+(:[0-9]{1,5})?/?", proxy)):
        raise ValueError("preseed: the netinst needs a router (--gateway) and a name server (--dns), or a proxy"
                         " by address (--apt-proxy http://A.B.C.D:PORT)")
    host, directory = PORTS_MIRROR
    late = "in-target passwd -d root; in-target sed -i 's/^deb cdrom:/# deb cdrom:/' /etc/apt/sources.list"
    if not gateway:
        late += "; in-target sed -i '/^[[:space:]]*gateway /d' /etc/network/interfaces"
    if not dns:
        late += "; in-target sed -i '/^nameserver /d' /etc/resolv.conf"
    late += "; " + PORTS_BOOT_FSTAB
    confdir, conf, conf_lines = PORTS_SYSTEMD_TIMEOUTS
    late += f"; mkdir -p /target{confdir}"
    for i, line in enumerate(conf_lines):
        late += f"; echo '{line}' {'>>' if i else '>'} /target{confdir}/{conf}"
    if "\\" in late:
        raise ValueError(f"preseed late command with a backslash, which cdebconf can turn into a newline: {late!r}")
    return f"""\
# lab.py install (wsh-pve e2e/sparc answer_media.preseed_ports): Debian 13 (debian-ports), sparc64
d-i debian-installer/locale string en_US.UTF-8
d-i keyboard-configuration/xkb-keymap select us
d-i netcfg/choose_interface select auto
d-i netcfg/disable_autoconfig boolean true
d-i netcfg/get_ipaddress string {ip}
d-i netcfg/get_netmask string {netmask}
d-i netcfg/get_gateway string {gateway or ""}
d-i netcfg/get_nameservers string {" ".join(dns)}
d-i netcfg/confirm_static boolean true
d-i netcfg/get_hostname string {hostname or "debian"}
d-i netcfg/get_domain string {domain or ""}
d-i netcfg/hostname string {hostname or "debian"}
d-i hw-detect/load_firmware boolean false
d-i mirror/country string manual
d-i mirror/http/hostname string {host}
d-i mirror/http/directory string {directory}
d-i mirror/http/proxy string {proxy or ""}
d-i mirror/suite string unstable
d-i mirror/udeb/suite string unstable
d-i apt-setup/services-select multiselect
d-i apt-setup/non-free-firmware boolean false
d-i apt-setup/non-free boolean false
d-i apt-setup/contrib boolean false
d-i apt-setup/cdrom/set-first boolean false
d-i clock-setup/utc boolean true
d-i clock-setup/ntp boolean false
d-i time/zone string {timezone}
d-i partman-auto/disk string /dev/sda
d-i partman-auto/method string regular
d-i partman-auto/choose_recipe select atomic
d-i partman-partitioning/confirm_write_new_label boolean true
d-i partman/choose_partition select finish
d-i partman/confirm boolean true
d-i partman/confirm_nooverwrite boolean true
d-i passwd/root-login boolean true
d-i passwd/root-password-crypted password *
d-i passwd/make-user boolean false
tasksel tasksel/first multiselect ssh-server
d-i pkgsel/upgrade select none
popularity-contest popularity-contest/participate boolean false
d-i grub-installer/only_debian boolean true
d-i grub-installer/bootdev string default
d-i finish-install/reboot_in_progress note
d-i preseed/late_command string {late}
"""


# --- Debian GNU/Linux 7 "wheezy" (sparc, sun4u) ------------------------------------------------------

# What preseed/early_command on SILO's boot line runs on wheezy (_debian7.boot_line): the answer CD is
# the secondary IDE slave (/dev/sr1, the drive after the install CD), mounted by the early command; this
# script loads the preseed file, unmounts the CD and deletes its device, so cdrom-detect and apt-cdrom
# see only Debian's CD.
PRESEED_LOADER_WHEEZY = """# lab.py install (wsh-pve e2e/sparc answer_media.PRESEED_LOADER_WHEEZY): run by preseed/early_command
set -e
debconf-set-selections /mnt/preseed.cfg
dev=
while read d m rest; do [ "$m" != /mnt ] || dev=$d; done < /proc/mounts
umount -l /mnt  # lazy: this script is still open on it ("Device or resource busy")
echo 1 > "/sys/block/${dev#/dev/}/device/delete"
logger -t wsh-lab "preseed loaded from $dev; $dev removed"
"""


def preseed_wheezy(ip, netmask, gateway=None, dns=(), domain=None, hostname=None, proxy=None, timezone="Etc/UTC"):
    """Debian 7 (wheezy) debian-installer's preseed file for `lab.py install debian7-sun4u` (README.md,
    "Debian GNU/Linux 7 on sun4u"): everything from CD 1 (no network mirror, so no router, name server
    or proxy is needed; `proxy` is refused), the network static on eth0 (a router and name servers only
    when given), the first (blank) disk with /boot (ext2) first, then / (ext3) and swap, the base
    system with openssh-server and no other task (tasksel's "SSH server"), SILO on the disk, reboot.

    Root gets the hash `*` and the late command empties it, so nothing secret is on the image: the first
    boot logs in on ttyS0 without one and sets it (debian-firstboot.py, GUEST debian7). The late command
    also comments out the `deb cdrom:` line in sources.list (the CD is ejected after the install)."""
    dns = list(dns or [])
    for what, val in (("ip", ip), ("netmask", netmask), ("gateway", gateway), ("timezone", timezone),
                      *(("dns", d) for d in dns), ("domain", domain), ("hostname", hostname)):
        if val is not None and not re.fullmatch(r"[A-Za-z0-9._/+-]+", val):
            raise ValueError(f"preseed {what} {val!r}")
    if proxy:
        raise ValueError("preseed (wheezy): the install takes everything from CD 1, there is nothing to proxy")
    recipe = ("wshlab :: "
              "64 500 128 ext2 $primary{ } $bootable{ } method{ format } format{ } use_filesystem{ } filesystem{ ext2 } mountpoint{ /boot } . "
              "1500 10000 1000000000 ext3 $primary{ } method{ format } format{ } use_filesystem{ } filesystem{ ext3 } mountpoint{ / } . "
              "256 512 512 linux-swap $primary{ } method{ swap } format{ } .")
    late = ("in-target passwd -d root; in-target sed -i 's/^deb cdrom:/# deb cdrom:/' /etc/apt/sources.list")
    return f"""\
# lab.py install (wsh-pve e2e/sparc answer_media.preseed_wheezy): Debian GNU/Linux 7 (wheezy), sparc
d-i preseed/early_command string
d-i debian-installer/locale string en_US
d-i debian-installer/language string en
d-i debian-installer/country string US
d-i keyboard-configuration/xkb-keymap select us
d-i hw-detect/load_firmware boolean false
d-i netcfg/enable boolean true
d-i netcfg/choose_interface select eth0
d-i netcfg/disable_autoconfig boolean true
d-i netcfg/disable_dhcp boolean true
d-i netcfg/get_ipaddress string {ip}
d-i netcfg/get_netmask string {netmask}
d-i netcfg/get_gateway string {gateway or ""}
d-i netcfg/no_default_route boolean true
d-i netcfg/get_nameservers string {" ".join(dns)}
d-i netcfg/confirm_static boolean true
d-i netcfg/get_hostname string {hostname or "debian"}
d-i netcfg/get_domain string {domain or ""}
d-i netcfg/hostname string {hostname or "debian"}
d-i apt-setup/use_mirror boolean false
d-i apt-setup/no_mirror boolean true
d-i apt-setup/cdrom/set-first boolean false
d-i apt-setup/cdrom/set-next boolean false
d-i apt-setup/cdrom/set-failed boolean false
d-i apt-setup/non-free boolean false
d-i apt-setup/contrib boolean false
d-i apt-setup/services-select multiselect
d-i apt-setup/security_host string
d-i clock-setup/utc boolean true
d-i clock-setup/ntp boolean false
d-i time/zone string {timezone}
d-i partman-auto/disk string /dev/sda
d-i partman-auto/method string regular
d-i partman-auto/expert_recipe string {recipe}
d-i partman-partitioning/confirm_write_new_label boolean true
d-i partman/choose_partition select finish
d-i partman/confirm boolean true
d-i partman/confirm_nooverwrite boolean true
d-i partman-basicfilesystems/no_mount_point boolean false
d-i base-installer/kernel/image string linux-image-sparc64
d-i passwd/root-login boolean true
d-i passwd/root-password-crypted password *
d-i passwd/make-user boolean false
tasksel tasksel/first multiselect ssh-server
d-i pkgsel/include string openssh-server
d-i pkgsel/upgrade select none
popularity-contest popularity-contest/participate boolean false
d-i finish-install/reboot_in_progress note
d-i preseed/late_command string {late}
"""


# --- ReactOS: the release CD with an answer file ------------------------------------------------------

def _dir_records(data):
    """(offset, record) of each directory record in a directory's bytes (records don't cross a
    sector; a zero length byte pads to the next sector)."""
    off = 0
    while off < len(data):
        n = data[off]
        if n == 0:
            off = (off // SECTOR + 1) * SECTOR
            continue
        yield off, data[off:off + n]
        off += n


def _record_name(rec, joliet):
    raw = rec[33:33 + rec[32]]
    name = raw.decode("utf-16-be", "replace") if joliet else raw.decode("latin-1")
    return name.split(";")[0].rstrip(".").lower()


def iso_files(f):
    """{"/dir/name" (lower case, no version): [(offset of the record's extent field, extent LBA,
    size), ...]} for every file of every directory tree on an ISO 9660 image (the primary one and
    each supplementary one: Joliet, ISO 9660:1999), read from the open file `f`."""
    def read(lba, size):
        f.seek(lba * SECTOR)
        return f.read(size)

    files = {}
    for vd in range(16, 64):
        desc = read(vd, SECTOR)
        if desc[1:6] != b"CD001":
            raise ValueError(f"sector {vd}: not an ISO 9660 volume descriptor")
        if desc[0] == 255:
            break
        if desc[0] not in (1, 2):
            continue
        joliet = desc[0] == 2 and desc[88:90] == b"%/"
        root = desc[156:190]
        todo = [("", struct.unpack("<I", root[2:6])[0], struct.unpack("<I", root[10:14])[0])]
        seen = set()
        while todo:
            path, lba, size = todo.pop()
            if lba in seen:
                continue
            seen.add(lba)
            for off, rec in _dir_records(read(lba, size)):
                if rec[33] in (0, 1) and rec[32] == 1:  # "." and ".."
                    continue
                ext, length = struct.unpack("<I", rec[2:6])[0], struct.unpack("<I", rec[10:14])[0]
                name = f"{path}/{_record_name(rec, joliet)}"
                if rec[25] & 2:
                    todo.append((name, ext, length))
                else:
                    files.setdefault(name, []).append((lba * SECTOR + off + 2, ext, length))
    return files


def iso_replace(src, dst, replace):
    """Copy the ISO 9660 image `src` to `dst` with the contents of some files replaced ({path as
    iso_files names it: bytes}), in place: each new content goes into the sectors the file already
    has (it may not need more) and its size into every directory record of it (all trees). Nothing
    else changes: the boot record, the other files and their order stay as they are. Refuses an
    image with UDF (its own file entries would still have the old size). Returns dst's sha256."""
    import hashlib

    with open(src, "rb") as f:
        for vd in range(16, 64):
            f.seek(vd * SECTOR)
            if f.read(6)[1:6] in (b"NSR02", b"NSR03"):
                raise ValueError(f"{src}: has UDF; editing only its ISO 9660 trees would leave UDF stale")
        files = iso_files(f)
    edits = {}  # absolute offset -> bytes
    for path, data in replace.items():
        recs = files.get(path.lower())
        if not recs:
            raise ValueError(f"{path}: not on {src}")
        lbas = {lba for _, lba, _ in recs}
        olds = {size for _, _, size in recs}
        if len(lbas) != 1 or len(olds) != 1:
            raise ValueError(f"{path}: its directory records disagree ({sorted(lbas)}, {sorted(olds)})")
        lba, old = lbas.pop(), olds.pop()
        room = max(1, -(-old // SECTOR)) * SECTOR
        if len(data) > room:
            raise ValueError(f"{path}: {len(data)} bytes don't fit the {room} the file has")
        edits[lba * SECTOR] = data + b"\x00" * (room - len(data))
        for at, _, _ in recs:
            edits[at + 8] = _both32(len(data))
    h = hashlib.sha256()
    tmp = dst + ".part"
    try:
        with open(src, "rb") as f, open(tmp, "wb") as o:
            pos = 0
            for at in sorted(edits) + [None]:
                upto = at if at is not None else None
                while upto is None or pos < upto:
                    block = f.read(min(1 << 20, upto - pos) if upto is not None else 1 << 20)
                    if not block:
                        break
                    o.write(block)
                    h.update(block)
                    pos += len(block)
                if at is None:
                    break
                o.write(edits[at])
                h.update(edits[at])
                f.seek(len(edits[at]), 1)
                pos += len(edits[at])
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return h.hexdigest()


# ReactOS's own answer file (the release CD's i386/unattend.inf has every key, with
# UnattendSetupEnabled = no): with "yes" the text-mode setup partitions, formats and copies without a
# question, and the graphical second stage after the reboot reads the same answers (usetup copies them
# to $winnt$.inf). INF syntax: ";" starts a comment and "," separates fields, so the commands below
# have neither; "%" is left out too (INF string substitution). The three commands (early in the second
# stage, at its end, at the first logon) were meant as progress marks on COM1, but COM1 belongs to the
# kernel debugger then (the unattended setup's boot entry) and nothing of them arrives; the scenario
# follows the debug log instead. They stay because the tested CD (its sha256 in targets_dos.py) has
# them.
REACTOS_UNATTEND = """\
; lab.py install (wsh-pve e2e/sparc answer_media.REACTOS_UNATTEND): ReactOS, unattended
[Unattend]
Signature = "$ReactOS$"
UnattendSetupEnabled = yes
DestinationDiskNumber = 0
DestinationPartitionNumber = 1
InstallationDirectory=ReactOS
BootLoaderLocation=2
FullName="wsh-lab"
OrgName="wsh-pve"
ComputerName="{hostname}"
AdminPassword="{password}"
TimeZoneIndex=85
DisableAutoDaylightTimeSet = 1
FormatPartition=1
AutoPartition = 1
FsType = 0
RappsDownload = no
LocaleID = 409
InstallationType = 1

[GuiUnattended]
DetachedProgram=cmd.exe
Arguments="/C echo WSHLAB-STAGE2>COM1"

[SetupParams]
UserExecute="cmd.exe /C echo WSHLAB-SETUP-DONE>COM1"

[GuiRunOnce]
cmd.exe /C echo WSHLAB-FIRSTLOGON>COM1

[Display]
BitsPerPel = {bpp}
XResolution = {width}
YResolution = {height}
VRefresh = 0

[Shell]
DefaultThemesOff = no
CustomDefaultThemeFile = "%WINDIR%\\Resources\\Themes\\Lautus\\lautus.msstyles"
"""


def reactos_unattend(hostname="REACTOS", password="wshlab", width=1024, height=768, bpp=32):
    """The edits that make the ReactOS release CD install by itself (iso_replace): its
    i386/unattend.inf replaced by REACTOS_UNATTEND, nothing else. CRLF line ends, as the release's."""
    for what, val in (("hostname", hostname), ("password", password)):
        if not re.fullmatch(r"[A-Za-z0-9-]{1,15}", val):
            raise ValueError(f"ReactOS {what} {val!r}: 1-15 of A-Z a-z 0-9 -")
    text = REACTOS_UNATTEND.format(hostname=hostname, password=password, width=width, height=height, bpp=bpp)
    return {"/i386/unattend.inf": text.replace("\n", "\r\n").encode("ascii")}


# --- The CD-ROM driver floppy for MS-DOS, from FreeDOS 1.4's disks ------------------------------------

# What freedos_cdrom() takes out of FreeDOS 1.4's package archive: {name on the floppy: (name in the
# archive, sha256)}. UDVD2 (Jack R. Ellis; "Free w/sources", no warranty), the IDE/SATA CD/DVD driver
# that FreeDOS loads; SHSUCDX (Jason Hood, after John H. McCoy; freeware with sources), the MSCDEX
# replacement; HimemX (GPL, Artistic licence and public domain), the XMS driver UDVD2 needs on MS-DOS
# 3.31, which has no HIMEM.SYS; and the two drivers' documentation, which carries their terms.
FREEDOS_CDROM_FILES = {
    "UDVD2.SYS": ("UDVD2.SYS", "748a22d72e4245eb176ba6f6dd264a2ba571634d320fff19297791d5d1a57b5e"),
    "SHSUCDX.COM": ("SHSUCDX.COM", "9db5ccd8cb731a731b953a5ca4b04537cbc2d772d392de4a7ea173080e6d6488"),
    "HIMEMX.EXE": ("HIMEMX.EXE", "abd7a5f5cae2a3a34e577e20097076062dd9177bb754058b35d754537d32fbbd"),
    "UDVD2.TXT": ("README.TXT", "92807d1c40c83becd073a640dbb3cc32d0704eb88590dab66facfa3ebaaa6c11"),
    "SHSUCDX.TXT": ("SHSUCDX.TXT", "aefa139183185e4d782683e779d0e7e464bbc853b50f0a5606ac99d9944af207"),
}
FREEDOS_CDROM_README = """\
CD-ROM drivers for MS-DOS, taken from the FreeDOS 1.4 Floppy Edition
(FD14-FloppyEdition.zip, disks x86DSK01-06.img) by wsh-lab (lab.py media
--convert): the files are as FreeDOS ships them, each checked by its sha256.

UDVD2.SYS    UDVD2 2022-12-12, CD/DVD driver for IDE, SATA and PIO drives,
             by Jack R. Ellis. Terms: UDVD2.TXT ("offered at no cost, as
             is"); sources: https://gitlab.com/FreeDOS/drivers/udvd2
SHSUCDX.COM  SHSUCDX 3.09, CD-ROM extender (in place of MSCDEX), by Jason
             Hood after John H. McCoy. Freeware: SHSUCDX.TXT; sources:
             https://github.com/adoxa/shsucd
HIMEMX.EXE   HimemX 3.38, XMS driver (GPL, Artistic licence and public
             domain): UDVD2 needs XMS, and MS-DOS 3.31 has no HIMEM.SYS.
             Sources: https://github.com/Baron-von-Riedesel/HimemX

CONFIG.SYS:   DEVICE=C:\\DOS\\UDVD2.SYS /D:CDROM1
              (MS-DOS 3.31: DEVICE=C:\\DOS\\HIMEMX.EXE before it)
AUTOEXEC.BAT: C:\\DOS\\SHSUCDX /D:CDROM1
"""
# 2025-04-02 14:30, the archive's date: every directory entry gets it, so the image is the same each time
_FAT_TIME, _FAT_DATE = (14 << 11) | (30 << 5), ((2025 - 1980) << 9) | (4 << 5) | 2


def fat12_files(img):
    """{name: bytes} of the files in the root directory of a FAT12 floppy image (8.3 names, as
    "NAME.EXT"); enough to read FreeDOS's disks, which keep everything in their root."""
    bps, spc, reserved, nfats, nroot = struct.unpack_from("<HBHBH", img, 11)
    spf = struct.unpack_from("<H", img, 22)[0]
    fat = img[reserved * bps:(reserved + spf) * bps]
    root = (reserved + nfats * spf) * bps
    data = root + nroot * 32
    out = {}
    for i in range(nroot):
        e = img[root + i * 32:root + i * 32 + 32]
        if e[0] == 0:
            break
        if e[0] == 0xE5 or e[11] & 0x18:  # deleted, volume label or directory
            continue
        name = e[:8].decode("ascii").rstrip() + ("." + e[8:11].decode("ascii").rstrip()).rstrip(".")
        cluster, size = struct.unpack_from("<H", e, 26)[0], struct.unpack_from("<I", e, 28)[0]
        chunks = []
        while 2 <= cluster < 0xFF0:
            off = data + (cluster - 2) * spc * bps
            chunks.append(img[off:off + spc * bps])
            pair = struct.unpack_from("<H", fat, cluster * 3 // 2)[0]
            cluster = pair >> 4 if cluster & 1 else pair & 0xFFF
        out[name] = b"".join(chunks)[:size]
    return out


def _fat12_table(entries, size):
    """The bytes of a FAT12 table of `size` bytes holding the 12-bit `entries`."""
    fat = bytearray(size)
    for c, v in enumerate(entries):
        off = c * 3 // 2
        if c & 1:
            fat[off] |= (v & 0xF) << 4
            fat[off + 1] = v >> 4
        else:
            fat[off] = v & 0xFF
            fat[off + 1] |= v >> 8
    return bytes(fat)


def fat12_image(files, label="WSHCDROM", serial=0x57534844, boot=None, attrs=None, date=None):
    """A 1.44 MB FAT12 floppy image with `files` ({8.3 name: bytes}) in its root, the same bytes for
    the same files: fixed serial number, dates and order (as given), each file in consecutive clusters.
    A bootable disk: `boot` is a 512-byte boot sector whose jump, OEM name and code are kept and whose
    BPB is written for the 1.44 MB disk; its files come before the volume label (DOS's boot sector
    wants IO.SYS and MSDOS.SYS as the first two entries, from cluster 2 on). `attrs`: {name: attribute}
    (the others get 0x20, archive; system files 0x07), `date`: (FAT time, FAT date) of every entry."""
    bps, spt, heads, total, spf, nroot = 512, 18, 2, 2880, 9, 224
    ftime, fdate = date or (_FAT_TIME, _FAT_DATE)
    attrs = attrs or {}
    if boot is None:
        sector = bytearray(bps)
        sector[0:3] = b"\xeb\x3c\x90"
        sector[3:11] = b"WSHLAB  "
    elif len(boot) != bps or boot[510:512] != b"\x55\xaa":
        raise ValueError("the boot sector must be 512 bytes ending in 55 AA")
    else:
        sector = bytearray(boot)
    struct.pack_into("<HBHBHHBHHHII", sector, 11, bps, 1, 1, 2, nroot, total, 0xF0, spf, spt, heads, 0, 0)
    struct.pack_into("<BBBI", sector, 36, 0, 0, 0x29, serial)
    sector[43:54] = label.ljust(11).encode("ascii")
    sector[54:62] = b"FAT12   "
    sector[510:512] = b"\x55\xaa"
    entries = [0xFF0, 0xFFF]
    root = bytearray(nroot * 32)
    if len(files) + 1 > nroot:
        raise ValueError("too many files for the root directory")
    at = 0 if boot is None else len(files) * 32  # the volume label's entry
    root[at:at + 11] = label.ljust(11).encode("ascii")
    root[at + 11] = 0x08  # the volume label
    struct.pack_into("<HH", root, at + 22, ftime, fdate)
    data = bytearray()
    for i, (name, body) in enumerate(files.items(), 1 if boot is None else 0):
        base, _, ext = name.partition(".")
        if not re.fullmatch(r"[A-Z0-9_]{1,8}", base) or not re.fullmatch(r"[A-Z0-9_]{0,3}", ext):
            raise ValueError(f"{name!r}: not an 8.3 name in capitals")
        first = 0
        if body:
            n = -(-len(body) // bps)
            first = len(entries)
            entries += list(range(first + 1, first + n)) + [0xFFF]
            data += body.ljust(n * bps, b"\x00")
        e = bytearray(32)
        e[0:11] = (base.ljust(8) + ext.ljust(3)).encode("ascii")
        e[11] = attrs.get(name, 0x20)  # archive
        struct.pack_into("<HHH", e, 14, ftime, fdate, fdate)
        struct.pack_into("<HHHI", e, 22, ftime, fdate, first, len(body))
        root[i * 32:i * 32 + 32] = e
    if len(entries) - 2 > total - 1 - 2 * spf - nroot * 32 // bps:
        raise ValueError("the files don't fit on a 1.44 MB floppy")
    fat = _fat12_table(entries, spf * bps)
    return (bytes(sector) + fat * 2 + bytes(root) + bytes(data)).ljust(total * bps, b"\x00")


def slicer_members(parts, names):
    """{name: [candidate contents]} for the files called `names` in a FreeDOS SLICER archive (parts:
    the archive's files in order, freedos.saf then freedos.001 ...). Each part starts with a small
    header (01 00, then its length as a 16-bit number); each file is stored as its name, a NUL and a
    gzip stream. A name can occur in several packages (README.TXT): the caller picks by checksum."""
    blob = b"".join(p[struct.unpack_from("<H", p, 2)[0]:] if p[:2] == b"\x01\x00" else p for p in parts)
    out = {}
    for name in names:
        out[name] = []
        for m in re.finditer(re.escape(name.encode("ascii")) + rb"\x00\x1f\x8b", blob):
            d = zlib.decompressobj(31)  # gzip
            try:
                body = d.decompress(blob[m.end() - 2:m.end() - 2 + (1 << 20)])
            except zlib.error:
                continue
            if d.eof:
                out[name].append(body)
    return out


def freedos_cdrom(files):
    """The CD-ROM driver floppy for the MS-DOS targets, from {FreeDOS 1.4 disk image name: bytes} (the
    six package disks x86DSK01-06.img): UDVD2.SYS, SHSUCDX.COM, HIMEMX.EXE and the drivers' terms taken
    out of FreeDOS's package archive (slicer_members), each checked against FREEDOS_CDROM_FILES, with a
    README.TXT, on a 1.44 MB FAT12 image (fat12_image). Made on the node with `lab.py media <target>
    --convert <FreeDOS floppy directory>`; FreeDOS is freely redistributable, and none of it is in the
    repository."""
    parts = []
    for disk in sorted(files):
        on_disk = fat12_files(files[disk])
        parts += [on_disk[n] for n in sorted(on_disk, key=lambda n: (not n.endswith(".SAF"), n))
                  if n.startswith("FREEDOS.")]
    found = slicer_members(parts, {src for src, _ in FREEDOS_CDROM_FILES.values()})
    out = {}
    for name, (src, digest) in FREEDOS_CDROM_FILES.items():
        body = next((b for b in found[src] if hashlib.sha256(b).hexdigest() == digest), None)
        if body is None:
            raise ValueError(f"{src} with sha256 {digest} isn't in the FreeDOS archive")
        out[name] = body
    out["README.TXT"] = FREEDOS_CDROM_README.replace("\n", "\r\n").encode("ascii")
    return fat12_image(out)



# --- MS-DOS 4.00 from Microsoft's source ------------------------------------------------------------

def msdos400_build(files):
    """The msdos400 target's install floppy from {the MS-DOS source archive: bytes, FreeDOS 1.4's
    x86BOOT.img and x86DSK01-06.img: bytes}: msdos4.make builds MS-DOS 4.00 in QEMU and writes the
    floppy, the same bytes each time. `lab.py media msdos400 --convert <directory with them>`."""
    import msdos4
    return msdos4.make(files)
