"""Extra packages from the target's own install CD (`lab.py install --packages PKG[,PKG...]`, after the
first boot): boots the installed disk on ttya, logs in, mounts the install CD (back in its drive for
this phase only), adds each package from PRODUCT with `pkgadd -n` and an admin file that answers
every question, onto the package's own BASEDIR (SUNWaudmo: /, so /usr/demo; SUNWxwoft: /usr),
checks each with `pkginfo -q`, and shuts down with `init 5`. The TCX packages of `--vga tcx` come
this way too.

    lab.py run scenarios/solaris-packages.py --out /mnt/runs/pkgs \
        --var DISK=/mnt/runs/pkgs/disk.raw --var ISO=/mnt/os/iso/solaris_2.6_598_sparc.iso \
        --var ROOT_PASSWORD=wshlab --var PKGS="SUNWaudmo SUNWxwoft"

  ROOT_PASSWORD  root's password                                                     (none)
  PKGS           the packages, space separated, as directories under PRODUCT (a
                 per-platform package by its directory: SUNWtcx.m)                   (none)
  PRODUCT        the package directory on the CD's slice 0  (Solaris 7: Solaris_2.7/Product)
                                                                                     (Solaris_2.6/Product)
  CD             the CD-ROM as Solaris names it (scsi6: c0t6d0)                       (c0t6d0)
  AFTER          commands to run after the packages, one per line, in one shell,
                 each at most 240 characters; one that fails fails the run            (none)
  RECONFIGURE    1: touch /reconfigure before the shutdown (a driver package)         (none)

What it leaves in the guest: /var/sadm/wsh-lab-packages.log (pkgadd's output) and
/var/sadm/wsh-lab-admin (the admin file). A package that isn't on the CD, a pkgadd that fails or a
package pkginfo doesn't know afterwards fails the run. Nothing from the CD goes into the evidence
beyond the console output.
"""
import re

from _sparc32 import DEFAULTS as BASE, PKGADD_ADMIN, login, power_off, prom_boot, qemu_args as sparc32_args

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "ROOT_PASSWORD": "", "PKGS": "", "PRODUCT": "Solaris_2.6/Product",
            "CD": "c0t6d0", "AFTER": "", "RECONFIGURE": ""}
ADMIN = "/var/sadm/wsh-lab-admin"
LOG = "/var/sadm/wsh-lab-packages.log"
# what a package directory may be called (SVR4 abbreviations, per-platform suffixes like .m)
PKG = re.compile(r"[A-Za-z][A-Za-z0-9+-]{0,8}(\.[A-Za-z0-9]{1,4})?")


def qemu_args(v, out):
    if not v["ISO"]:
        raise SystemExit("set ISO=<the install CD>")
    return sparc32_args(v, out)


def sh(m, command, timeout=600):
    """One shell command (the tty takes 256 characters a line); returns its exit status."""
    m.send(f"{command}; echo DONE-$?\r")
    return int(m.expect(r"DONE-(\d+)\s*\n", timeout).group(1))


def base(pkg):
    """The instance pkginfo knows a package directory by (SUNWtcx.m: SUNWtcx)."""
    return pkg.split(".")[0]


def run(m, v):
    pkgs = v["PKGS"].split()
    if not pkgs or not all(PKG.fullmatch(p) for p in pkgs):
        raise ValueError(f"PKGS: package directory names, space separated, not {v['PKGS']!r}")
    if not re.fullmatch(r"[A-Za-z0-9_.]+/Product", v["PRODUCT"]) or not re.fullmatch(r"c\d+t\d+d\d+", v["CD"]):
        raise ValueError(f"PRODUCT {v['PRODUCT']!r} / CD {v['CD']!r}")
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 600)
    m.snap("kernel banner")
    login(m, password=v["ROOT_PASSWORD"])
    # The CD's device nodes (a system whose first boot had an empty drive, or none, has none: mount
    # says "No such device"), then vold stopped, which would take the CD and mount it only after a
    # while, and the CD mounted by hand
    sh(m, "drvconfig; disks", 300)
    sh(m, "/etc/init.d/volmgt stop; sleep 2", 120)
    product = f"/mnt/{v['PRODUCT']}"
    if sh(m, f"mount -F hsfs -o ro /dev/dsk/{v['CD']}s0 /mnt && ls -d {product}", 120):
        raise AssertionError(f"can't mount the install CD ({v['CD']}s0) or it has no {v['PRODUCT']}")
    missing = [p for p in pkgs if sh(m, f"test -f {product}/{p}/pkgmap", 60)]
    if missing:
        raise AssertionError(f"not on the install CD ({v['PRODUCT']}): {' '.join(missing)}")
    m.snap("install CD mounted")
    sh(m, f"rm -f {ADMIN}; : > {LOG}")
    for line in PKGADD_ADMIN:
        sh(m, f"echo '{line}' >> {ADMIN}")
    failed = []
    for p in pkgs:
        # 10 and 20: added, a reboot is wanted (the shutdown below is one)
        rc = sh(m, f"echo '=== {p}' >> {LOG}; pkgadd -n -a {ADMIN} -d {product} {p} >> {LOG} 2>&1", 1800)
        m.log(f"pkgadd {p}: exit {rc}")
        if rc not in (0, 10, 20):
            failed.append(f"{p} (exit {rc})")
    unknown = [p for p in pkgs if sh(m, f"pkginfo -q {base(p)}", 60)]
    sh(m, "pkginfo " + " ".join(dict.fromkeys(base(p) for p in pkgs)), 120)
    m.snap(f"packages: {len(pkgs) - len(failed)} added, {len(failed)} failed")
    m.metrics["packages"] = pkgs
    m.metrics["packages_failed"] = failed + [f"{p} (unknown to pkginfo)" for p in unknown if p not in failed]
    after = [c for c in v["AFTER"].split("\n") if c.strip()] if not failed and not unknown else []
    bad = next((c for c in after if sh(m, c)), None)
    if after:
        m.snap("commands after the packages: " + ("failed" if bad else "done"))
    sh(m, "cd /; umount /mnt; /etc/init.d/volmgt start", 120)
    if v["RECONFIGURE"]:
        sh(m, "touch /reconfigure")
    power_off(m, "init 5")
    if failed or unknown:
        raise AssertionError(f"packages: failed {', '.join(failed) or 'none'}; unknown to pkginfo afterwards"
                             f" {', '.join(unknown) or 'none'} ({LOG} in the guest)")
    if bad:
        raise AssertionError(f"failed after the packages: {bad}")
