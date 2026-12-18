# Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
# SPDX-License-Identifier: GPL-3.0-only
"""Install Red Hat Linux 5.1, 5.2, 6.0 or 6.1 for SPARC on sun4m from the lab's tree ISO with kickstart,
then boot the installed disk to `login:`, log in as root, set the password and run commands.
submodules/SPARC.md, "Red Hat Linux 5.1, 5.2, 6.0 and 6.1 on sun4m"; README.md, "Red Hat Linux 6.0 and
6.1 installs" and "Red Hat Linux 5.1 and 5.2 installs".

    lab.py run scenarios/redhat-old-install.py --var RELEASE=6.1 \\
        --var ISO=/mnt/os/iso/other-os/redhat-6.1-sparc-tree.iso --out /mnt/runs/rh61

The tree ISOs aren't bootable (redhat-old-installer.py), so the installer's kernel and ramdisk come
out of the ISO and QEMU loads them with -kernel/-initrd, the kickstart file answer_media.kickstart_old
(written to <out>/ks.cfg). -no-reboot: kickstart's `reboot` at the end of the install ends QEMU (exit
0). OpenBIOS boots a loaded -kernel whatever `boot` is given ("Kernel already loaded"), so the first
boot is a second QEMU of the same machine and disk without -kernel, its evidence in <out>/firstboot/:
OpenBIOS boots the disk by itself (`-boot c`), Return at SILO's `boot:`, root logs in on ttyS0
(-nographic) without a password (the kickstart's %post leaves it empty), sets ROOT_PASSWORD, runs
COMMANDS, measures the idle guest (QEMU's CPU use over IDLE_SECONDS; with IDLE_BELOW it must stay
below that and the trace must show the machine's linux-idle matching the idle loop, as the idle
matrix's redhat62-idle-ss5; 6.0's 2.2.5 is matched since pve-qemu wsh/0315, before it
sparc_linux_idle_unknown and about 100%) and powers off. SS-5, 256 MB,
the disk Sun-labelled (sunlabel.py, the install targets' 3 GiB disk) unless DISK exists.

  RELEASE        5.1 | 5.2 | 6.0 | 6.1                                             (required)
  IP, NETMASK    the address the kickstart file gives eth0                (10.0.2.15, 255.255.255.0)
  ROOT_PASSWORD  root's password, set at the first login                           (wshlab)
  COMMANDS       run as root after the login and recorded            (uname, df, fdisk, silo.conf)
  CHECK          a regex their output must contain                  (Linux 2.0.33/2.0.35/2.2.x)
  IDLE_SECONDS   seconds of the idle measurement, 0 = none                         (30)
  IDLE_BELOW     % of a core QEMU must stay below meanwhile, empty = only measure  (10)
  KS_FLOPPY      6.1: a kickstart floppy to use instead of the one written here
  TIMEOUT        seconds for the install                                           (3600)
  BOOT_ONLY      1 = skip the install and only boot DISK (installed and first-booted here:
                 root logs in with ROOT_PASSWORD)
  TX_PACE_NS     -global escc.tx-pace-ns (pve-qemu wsh/0279): 100000 for 5.1 and 5.2 (by RELEASE),
                 installer and first boot; the 2.2 releases don't need it
  LABEL          linux: the new disk's label gets / and swap slices (5.1, by RELEASE)
  POWER_OFF      0: end with `halt` and quit QEMU (5.1, by RELEASE: no poweroff(8), no power-off)
  BIOS           ss5.bin: Sun's PROM. The install boots the tree's TFTP image (TFTP, by RELEASE) with
                 `boot net <APPEND>` from netboot.py on the tap, no -no-reboot (the PROM resets once at
                 power-on; QEMU is stopped at the install's reboot); the first boot has a keyboard for
                 Stop-A and `ttya io`. README.md, "Red Hat Linux 5.1 and 5.2 installs": only 6.0's and
                 6.1's first boots pass (2.0.3x oopses in sunkbd_inchar)

6.0 (kernel 2.2.5, the C installer of 5.x): the installer shows only on the framebuffer (its ramdisk's
/dev/console is the VT; with `serial` on the command line init switches to ttyS0, but nothing of the
installer appeared there and QEMU spun in user mode: not investigated), so it runs on the cg3 and the scenario watches it by OCR (STUCK: a dialog
kickstart should have answered fails the run). It reads a kickstart file only from a vfat floppy,
which neither its kernel nor its ramdisk's modules can mount, or with `ks` alone by BOOTP and NFS:
the scenario puts the guest on the lab's tap (NET=tap: the container needs NET_ADMIN and
/dev/net/tun) and kickstart_nfs.py answers BOOTP and serves ks.cfg over NFS (QEMU's user networking
doesn't answer the installer's BOOTP request). It installs from the tree ISO in the CD drive (`cdrom`)
and needs no screen answered. The first boot logs in on the serial console through the getty that
%post adds (README.md, "Red Hat Linux 6.0 and 6.1 installs").
6.1 (2.2.12, anaconda) on ttya: `ks=floppy`, the file on a FAT floppy (answer_media.fat12_image) in
the drive QEMU's sun4m always has. Its loader takes no install method from kickstart, so the scenario
answers the loader's screens (English, HTTP, DHCP, 10.0.2.2 and `/`: the ISO's tree served from the
lab process, redhat-old-installer.py's serve_tree; the CD method wants RedHat/instimage/usr/bin,
which the published tree doesn't have) and anaconda does the rest from the file (--kickstart), up to
SILO's three screens, which kickstart doesn't skip on SPARC (as 6.2's): F12 takes their defaults.
5.1 and 5.2 (2.0.33/2.0.35, the C installer's first kickstart) on ttya, paced: the file by BOOTP and
NFS as 6.0's (`ks=floppy` mounts msdos, which their kernels refuse), the packages from the CD; the
install ends at "Congratulations" (no `reboot` command in 5.x), answered with Return. 5.2's kickstart
partitions the labelled disk; 5.1's doesn't on SPARC, so its disk gets Linux slices in the label
(LABEL=linux) and the scenario answers its Partition Disks and Disk Druid screens (/ on sda1).
kickstart_nfs.py also answers 5.1's NIS and DNS calls to its own 127.0.0.1 (lo is down in its installer).
Their 2.0 idle loop is matched by linux-idle since pve-qemu wsh/0320, as 2.2's.
"""
import importlib.util
import os
import re
import time

import _redhat
import _sparc32
import answer_media
import kickstart_nfs
import lab
import sunlabel
import targets

_spec = importlib.util.spec_from_file_location(
    "redhat_old_installer", os.path.join(os.path.dirname(os.path.abspath(__file__)), "redhat-old-installer.py"))
OLD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(OLD)

RELEASES = {
    # 5.1 and 5.2 (kernel 2.0.3x, the first C installer with kickstart) on ttya: tftpboot.img as the
    # kernel (5.1's ramdisk only appended to it), the zs driver paced (pve-qemu wsh/0279), the file by
    # BOOTP and NFS (`ks`: their kernels can't mount the `ks=floppy` floppy as msdos, "mount failed:
    # Operation not supported by device"), the packages from the tree ISO on the CD drive
    "5.1": {"KERNEL": "/images/tftpboot.img", "INITRD": "piggyback", "METHOD": "cd", "APPEND": "ks",
            "KS_FROM": "nfs", "NET": "tap", "VGA": "none", "CONSOLE": "serial", "NOGRAPHIC": "1",
            "TX_PACE_NS": "100000", "CHECK": r"Linux \S+ 2\.0\.33", "LABEL": "linux", "POWER_OFF": "0",
            "TFTP": "/images/tftpboot.img"},
    "5.2": {"KERNEL": "/images/tftpboot.img", "INITRD": "/images/ramdisk.img", "METHOD": "cd",
            "APPEND": "ks", "KS_FROM": "nfs", "NET": "tap", "VGA": "none", "CONSOLE": "serial",
            "NOGRAPHIC": "1", "TX_PACE_NS": "100000", "CHECK": r"Linux \S+ 2\.0\.35",
            "TFTP": "/images/tftpboot.img"},
    # 6.0's installer only runs on the framebuffer: matched by OCR, keys on the Sun keyboard; it gets
    # its kickstart file by BOOTP and NFS on the tap (`ks`; kickstart_nfs.py): it mounts a ks floppy
    # only as vfat, which neither its kernel nor its ramdisk's modules have
    "6.0": {"KERNEL": "/kernels/vmlinux32", "INITRD": "/images/ramdisk.img", "METHOD": "cd",
            "APPEND": "ks", "KS_FROM": "nfs", "NET": "tap", "VGA": "cg3", "CONSOLE": "fb", "NOGRAPHIC": "0",
            "TFTP": "/images/tftp32.img"},
    "6.1": {"KERNEL": "/kernels/vmlinux32", "INITRD": "/boot/initrd32.img", "METHOD": "http",
            "APPEND": "ks=floppy", "KS_FROM": "floppy", "NET": "user", "VGA": "none", "CONSOLE": "serial", "NOGRAPHIC": "1",
            "TFTP": "/images/tftp32.img"},
}
DEFAULTS = {**_sparc32.DEFAULTS, "RELEASE": "", "KERNEL": "", "INITRD": "", "METHOD": "", "APPEND": "", "KS_FROM": "",
            "VGA": "", "CONSOLE": "", "NOGRAPHIC": "", "NET": "", "BOOT": "c",
            "IP": "10.0.2.15", "NETMASK": "255.255.255.0", "KS_FLOPPY": "", "ROOT_PASSWORD": "wshlab",
            "COMMANDS": "uname -a; cat /etc/redhat-release; df -k; /sbin/fdisk -l /dev/sda; cat /etc/silo.conf;"
                        " grep BOOTPROTO /etc/sysconfig/network-scripts/ifcfg-eth0;"
                        " /sbin/ifconfig eth0; /sbin/route -n",
            "CHECK": "", "TIMEOUT": "3600", "BOOT_ONLY": "", "TX_PACE_NS": "", "TFTP": "",
            "IDLE_SECONDS": "30", "IDLE_BELOW": "10", "LABEL": "", "POWER_OFF": ""}


def settings(v):
    rel = RELEASES.get(v["RELEASE"])
    if not rel:
        raise SystemExit(f"set RELEASE to one of {', '.join(RELEASES)}")
    for k, val in rel.items():
        if not v.get(k):
            v[k] = val
    if not v["CHECK"]:
        v["CHECK"] = r"Linux \S+ 2\.2\.\d+"


def machine_args(v, out):
    args = _sparc32.qemu_args(v, out)
    if v["TX_PACE_NS"] not in ("", "0"):
        args += ["-global", f"escc.tx-pace-ns={v['TX_PACE_NS']}"]
    return args


def disk_args(v, out):
    """The machine without the installer for the first boot: _sparc32's, booting the disk, the console
    on ttya (-nographic, as qemu-server's `vga: serial0`). OpenBIOS only: a Sun PROM (ss5.bin) boots
    the network first and needs a keyboard for Stop-A (_sparc32.sun_prom_ok), which -nographic has
    none of."""
    trace = "sparc_linux_idle_*" if int(v["IDLE_SECONDS"]) else ""
    # a Sun PROM: no -nographic, so the PROM has a keyboard for Stop-A and gets `ttya io` (prom_boot)
    return machine_args({**v, "BOOT": "c", "VGA": "none", "CONSOLE": "serial",
                         "NOGRAPHIC": "" if sun_prom(v) else "1", "REFRESH": "0", "NET": "user",
                         "TRACE": trace}, out)


def sun_prom(v):
    return not v["BIOS"].startswith("openbios")


def qemu_args(v, out):
    settings(v)
    if not v["DISK"]:
        v["DISK"] = os.path.join(out, "disk.raw")
    if v["BOOT_ONLY"] == "1":
        if not os.path.exists(v["DISK"]):
            raise SystemExit(f"BOOT_ONLY=1: DISK={v['DISK']} doesn't exist")
        return disk_args(v, out)
    if not os.path.exists(v["DISK"]):
        d = targets.DISKS["3G"]
        geometry = d["geometry"]
        if v["LABEL"] == "linux":  # 5.1: the slices kickstart can't make on SPARC, swap 100 MB
            geometry = sunlabel.linux_slices(geometry, 100)
        sunlabel.write_disk(v["DISK"], d["size"], geometry)
    paths = {}
    kernel = OLD.iso_file(v["ISO"], v["KERNEL"])
    # 5.1's ramdisk is only the one appended to tftpboot.img (redhat-old-installer.py)
    data = {"KERNEL": kernel, "INITRD": OLD.piggyback_ramdisk(kernel)[0] if v["INITRD"] == "piggyback"
            else OLD.iso_file(v["ISO"], v["INITRD"])}
    for what in ("KERNEL", "INITRD"):
        paths[what] = os.path.join(out, f"redhat-{what.lower()}")
        with open(paths[what], "wb") as f:
            f.write(data[what])
    ks = answer_media.kickstart_old(v["RELEASE"], v["IP"], v["NETMASK"])
    with open(os.path.join(out, "ks.cfg"), "w", encoding="utf-8") as f:
        f.write(ks)
    if v["METHOD"] == "http":
        OLD.serve_tree(v["ISO"], out)
    if sun_prom(v):
        # a Sun PROM loads no -kernel: `boot net <APPEND>` from the tree's TFTP image (its ramdisk
        # appended), served by netboot.py on the tap once the PROM is at `ok` (install())
        v["TFTP_PATH"] = os.path.join(out, "redhat-tftp")
        with open(v["TFTP_PATH"], "wb") as f:
            f.write(OLD.iso_file(v["ISO"], v["TFTP"]))
        v = {**v, "NET": "tap", "NOGRAPHIC": ""}
    args = machine_args(v, out)
    if v["KS_FROM"] == "nfs":
        # the BOOTP reply names the file; the installer mounts 10.0.2.2:/ks and reads ks.cfg
        log = open(os.path.join(out, "nfs.log"), "a", buffering=1)
        kickstart_nfs.KickstartNfs({"ks.cfg": ks.encode()}, f"{KS_NFS_PATH}/ks.cfg", client=v["IP"],
                                   netmask=v["NETMASK"],
                                   log=lambda msg: log.write(time.strftime("%H:%M:%S ") + msg + "\n")).start()
    else:
        floppy = v["KS_FLOPPY"]
        if not floppy:
            floppy = os.path.join(out, "ks-floppy.img")
            with open(floppy, "wb") as f:
                f.write(answer_media.fat12_image({"KS.CFG": ks.encode()}, label="WSHLAB_KS"))
        args += ["-drive", f"file={floppy},if=floppy,index=0,format=raw"]
    # -no-reboot: the install's reboot ends QEMU (with -kernel OpenBIOS would start the installer again)
    if sun_prom(v):
        return args  # ss5.bin resets once at power-on: no -no-reboot; install() stops QEMU at the reboot
    return args + ["-no-reboot", "-kernel", paths["KERNEL"], "-initrd", paths["INITRD"], "-append", v["APPEND"]]


KS_NFS_PATH = "/ks"
DOWN = "\x1b[B"
# What kickstart leaves on the screen, each answered once in the order they come (keys in one write)
SCREENS = [
    # 6.1's loader: English, HTTP (the fourth method), DHCP, the tree served by serve_tree()
    (r"Choose a Language", "Choose a Language", _redhat.F12),
    (r"Installation Method", "Installation Method", DOWN * 3 + _redhat.F12),
    (r"Configure TCP/IP", "Configure TCP/IP", " " + _redhat.F12),
    (r"HTTP Setup", "HTTP Setup", "10.0.2.2\t/" + _redhat.F12),
    # SILO's screens: no kernel options, SILO in the boot block, the image list as it is
    (r"\|\s+Skip\s+\|", "SILO: kernel options", _redhat.F12),
    (r"Where do you want to install the bootloader", "SILO: where", _redhat.F12),
    (r"Device\s+Partition type\s+Default\s+Boot label", "SILO: boot images", _redhat.F12),
    # 5.1: kickstart doesn't partition on SPARC (install2.c: i386 and alpha only), so its fdisk and
    # Disk Druid screens come: Done on the disk list (the slices are on the disk already, LABEL),
    # then / on sda1 in Disk Druid (swap on sda2 it takes itself) and Ok
    (r"Partition Disks", "Partition Disks", "\t\r"),
    (r"Current Disk Partitions", "Disk Druid", "\r"),
    (r"Edit Partition: /dev/sda1", "Disk Druid: / on sda1", "/" + _redhat.F12),
    (r"\s/\s+sda1\s+\d+M", "Disk Druid: Ok", _redhat.F12),
    # 5.1 and 5.2: kickstart has no `reboot`; Return at the last box reboots (-no-reboot ends QEMU)
    (r"Congratulations, installation is complete", "Done", "\r"),
]


# a dialog the kickstart file should have answered: the run fails here rather than at TIMEOUT
# The install's end with a Sun PROM (no -no-reboot): init's last line, or the PROM's banner after it
REBOOTED = r"rebooting system|Keyboard Present|No Keyboard"
STUCK = [r"Bad Mount Point", r"bad argument to \w+", r"Kickstart Error", r"Hostname Lookup",
         r"No BOOTP reply", r"mount failed"]


def press(m, v, keys):
    """The keys of a screen: on ttya in one write; on the framebuffer as Sun keyboard keys."""
    if v["CONSOLE"] != "fb":
        _redhat.fkey(m, keys)
        return
    for part in re.findall(r"\x1b\[24~|\x1b\[B|.", keys, re.S):
        qcode = {_redhat.F12: "f12", DOWN: "down", " ": "spc", "\t": "tab", "\r": "ret"}.get(part)
        if qcode:
            m.fb_key(qcode)
        else:
            m.fb_type(part)
        time.sleep(0.3)


def install(m, v):
    """Kernel to the install's reboot, which ends QEMU (-no-reboot)."""
    t0 = time.time()
    if sun_prom(v):
        # its power-on network boot (RARP unanswered) to `ok` by Stop-A, then the TFTP image
        if v["CONSOLE"] == "fb":
            _sparc32.fb_prom_ok(m)
            m.snap("PROM prompt")
            _sparc32.start_netboot(v["TFTP_PATH"], m.out)
            m.fb_type(f"boot net {v['APPEND']}\r")
        else:
            keyboard, _ = _sparc32.sun_prom_ok(m)
            m.snap("PROM prompt")
            if keyboard:
                m.fb_type("ttya io\r")
                m.expect(r"ok ", 30)
            _sparc32.start_netboot(v["TFTP_PATH"], m.out)
            m.send(f"boot net {v['APPEND']}\r")
    if v["CONSOLE"] != "fb":
        m.expect(r"Linux version 2\.[02]\.\d+", 300)
        m.snap("kernel banner")
        m.expect(r"Red Hat install init version \d+\.\d+", 600)
        m.snap("installer")
    screens = list(SCREENS)
    if sun_prom(v):
        # on the tap (netboot) nothing answers 6.1's DHCP: the address by hand, the lab as gateway
        static = f"\t{v['IP']}\t{v['NETMASK']}\t10.0.2.2\t10.0.2.2" + _redhat.F12
        screens = [(p, t, static if t == "Configure TCP/IP" else k) for p, t, k in screens]
    end = t0 + int(v["TIMEOUT"])
    # (on the framebuffer only init's line: the PROM's banner stays there until the kernel clears it)
    rebooted = [REBOOTED if v["CONSOLE"] != "fb" else r"rebooting system"] if sun_prom(v) else []
    try:
        while True:
            pats = [p for p, _, _ in screens] + STUCK + rebooted
            i, text = OLD.wait_screen(m, v, pats, max(10, end - time.time()))
            if rebooted and i == len(pats) - 1:
                m.snap("rebooting")
                m.stop()
                break
            if i >= len(screens):
                m.snap("stuck")
                raise RuntimeError(f"the installer stopped at a dialog: {text!r}")
            _pattern, title, keys = screens.pop(i)
            m.quiet(2, 120) if v["CONSOLE"] != "fb" else time.sleep(3)
            m.snap(title)
            press(m, v, keys)
    except lab.QemuDied:
        if m.proc.returncode != 0:
            raise
    m.metrics["install_s"] = round(time.time() - t0, 1)
    m.log("the install rebooted (QEMU ended by -no-reboot, or stopped at the reboot)")


def first_boot(m, v, metrics):
    t0 = time.time()
    _redhat.boot_disk(m, {**v, "CONSOLE": "serial"})  # disk_args' console (6.0 installs on the cg3)
    # BOOT_ONLY: a disk this scenario installed, whose first boot set the password
    boot_only = v["BOOT_ONLY"] == "1"
    _redhat.login(m, v["ROOT_PASSWORD"] if boot_only else "")
    metrics["login_s"] = round(time.time() - t0, 1)
    if v["ROOT_PASSWORD"] and not boot_only:
        _redhat.passwd(m, "root", v["ROOT_PASSWORD"])
        m.snap("root password set")
    out = _redhat.shell(m, v["COMMANDS"], 300)
    m.snap("system state")
    _redhat.check_output(out, v["CHECK"], v["COMMANDS"])
    hit = re.search(r"Linux \S+ (2\.[02]\.\S+)", out)
    if hit:
        metrics["kernel"] = hit.group(1)
    if int(v["IDLE_SECONDS"]):
        # the idle guest, as the idle matrix's redhat62-idle-ss5: halted in the 2.0 or 2.2 idle loop by the
        # machine's linux-idle (sparc_linux_idle_* traced), QEMU below IDLE_BELOW % of a core
        time.sleep(10)
        metrics["cpu_pct"] = round(m.cpu_use(int(v["IDLE_SECONDS"]), v["IDLE_BELOW"] or None), 1)
        trace = open(os.path.join(m.out, "trace.log"), encoding="utf-8", errors="replace").read()
        # sparc_linux_idle_unknown's line says "Linux 2.2 idle loop" too: only the match counts
        if v["IDLE_BELOW"] and "sparc_linux_idle_match" not in trace:
            raise AssertionError("no sparc_linux_idle_match in trace.log: linux-idle didn't match the idle loop")
    if v["POWER_OFF"] == "0":
        # 5.1: no poweroff(8) in its SysVinit, and 2.0.33 has no machine_power_off (2.0.35 added
        # it): `halt` stops the kernel and QEMU is stopped from here
        m.send("sync; halt\r")
        m.expect(r"System halted", 300)
        m.log("halted (no power-off in 2.0.33): QEMU stopped")
        m.stop()
        return
    _redhat.power_off(m)


def run(m, v):
    if v["BOOT_ONLY"] == "1":
        first_boot(m, v, m.metrics)
        return
    install(m, v)
    out = os.path.join(m.out, "firstboot")
    m.log(f"first boot: a second QEMU without the installer, evidence in {out}")
    fb = lab.Machine(out, disk_args(v, out), ocr=m.ocr)
    status = "passed"
    try:
        first_boot(fb, v, m.metrics)
    except Exception as e:
        status = f"failed: {type(e).__name__}: {e}"
        try:
            fb.snap(f"FAILED: {status.splitlines()[0]}")
        except Exception:
            pass
        raise
    finally:
        fb.log(f"result: {status}")
        fb.stop()
        fb.finish_recordings(v)
        fb.write_report(status)
