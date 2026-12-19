"""The SPARC FPU under real numeric software: boot an installed NetBSD sparc (sun4m) or sparc64 (sun4u)
disk and, from a CD the scenario makes, build GMP and MPFR and run their `make check`, then Kahan's
paranoia (double and single) and fpq (fpu/fpq.c: the four rounding modes, the five exception flags,
subnormals, sqrt, and the quad operations the kernel emulates). The weekly `fpu` matrix
(matrix.py; .github/workflows/sparc-lab.yml).

    lab.py run scenarios/fpu.py --out /mnt/runs/fpu --var DISK=<copy of an installed disk> \
        --var ISO=/mnt/os/iso/other-os/NetBSD-11.1-sparc.iso --var MACHINE=SS-20 --var MEM=512 \
        --var ROOT_PASSWORD=wshlab

ISO is the NetBSD release CD of the disk's architecture: the scenario takes its compiler set
(<arch>/binary/sets/comp.tgz, checked against the CD's own SHA512 file; the stored disks are Minimal
installs) and makes <out>/fpu.iso with it, the GMP and MPFR tarballs and paranoia.c from SRC (checked
against their pins in fpu_sources.py; put there once with fetch_media.py), and fpu/fpu.sh and fpu/fpq.c
from the repository. That CD replaces ISO on the guest's CD-ROM drive. In the guest fpu.sh does one
phase per call, each logged on the disk and timed from the host.

  ARCH          sparc (sun4m, _sparc32.py) | sparc64 (sun4u, _sparc64.py); the machine's variables
                default by ARCH                                             (sparc)
  ROOT_PASSWORD root's password (the stored install disks: wshlab)          (none)
  SRC           the directory with the pinned sources (fpu_sources.SOURCE_DIR under the media
                directory)                                     (src in ISO's directory)
  HOST          the GNU triplet for --build and --host (sparc64: without it GMP picks
                -mcpu=ultrasparc3 for the host's CPU)     (sparc-unknown-netbsd / sparc64-unknown-netbsd)
  PHASES        what to run: full (GMP and MPFR with their checks, paranoia, fpq) | quick
                (paranoia and fpq)                                          (full)
  PHASE_TIMEOUT the longest a phase may take, seconds                       (7200)
  GMP_TESTS     fail unless GMP's check ran at least this many tests (PASS + SKIP)   (177)
  MPFR_TESTS    the same for MPFR                                           (190)

Fails on any FAIL, XPASS or ERROR in either check, on fewer tests than expected, on paranoia without
"appears to be Excellent!" in either precision (any failure, defect or flaw), and on any fpq error.

Metrics: boot_s, <phase>_s for each phase (setup, gmp-make, gmp-check, mpfr-make, mpfr-check,
paranoia, fpq), gmp/mpfr (the check's counts by result), paranoia (Excellent in d and s), fpq_checks,
fpq_errors, total_s.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

import _netbsd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import fetch_media  # noqa: E402
import fpu_sources  # noqa: E402

DEFAULTS = {"ARCH": "sparc", "ROOT_PASSWORD": "", "SRC": "", "HOST": "", "PHASES": "full",
            "PHASE_TIMEOUT": "7200", "GMP_TESTS": "177", "MPFR_TESTS": "190"}
FULL = ("setup", "gmp-make", "gmp-check", "mpfr-make", "mpfr-check", "paranoia", "fpq")
QUICK = ("setup", "paranoia", "fpq")
ARCH_MACHINE = {"sparc": {"MACHINE": "SS-20", "MEM": "512"}, "sparc64": {}}


def isoinfo(iso, path):
    """A file from the CD by its Rock Ridge path."""
    return subprocess.run(["isoinfo", "-R", "-i", iso, "-x", path], check=True, capture_output=True).stdout


def make_cd(v, out):
    """<out>/fpu.iso: the CD's comp.tgz (checked against its SHA512), the pinned sources, fpu.sh, fpq.c."""
    arch, iso = v["ARCH"], v["ISO"]
    tree = os.path.join(out, "fpu-cd")
    shutil.rmtree(tree, ignore_errors=True)
    os.makedirs(tree)
    sets = f"/{arch}/binary/sets"
    sums = isoinfo(iso, f"{sets}/SHA512").decode()
    want = re.search(r"^SHA512 \(comp\.tgz\) = ([0-9a-f]{128})$", sums, re.M)
    comp = isoinfo(iso, f"{sets}/comp.tgz")
    if not want or hashlib.sha512(comp).hexdigest() != want.group(1):
        raise SystemExit(f"{iso}: comp.tgz doesn't match the CD's {sets}/SHA512")
    with open(os.path.join(tree, "comp.tgz"), "wb") as f:
        f.write(comp)
    src = v["SRC"] or os.path.join(os.path.dirname(iso), "src")
    for name in fpu_sources.SOURCES:
        path = os.path.join(src, name)
        if not os.path.isfile(path):
            raise SystemExit(f"{path} is missing: python3 fetch_media.py {src} {name}")
        fetch_media.checked(path, name)  # size and sha256 against the pin, or RuntimeError
        shutil.copy(path, tree)
    for name in ("fpu.sh", "fpq.c"):
        shutil.copy(os.path.join(os.path.dirname(HERE), "fpu", name), tree)
    cd = os.path.join(out, "fpu.iso")
    subprocess.run(["genisoimage", "-quiet", "-R", "-V", "FPU", "-o", cd, tree], check=True)
    shutil.rmtree(tree)
    return cd


def qemu_args(v, out):
    if not v.get("ISO"):
        raise SystemExit("set ISO=<the NetBSD CD of ARCH> (its compiler set goes onto the disk)")
    for k, val in {**_netbsd.defaults(v["ARCH"]), **ARCH_MACHINE[v["ARCH"]], "BOOT": "c"}.items():
        v.setdefault(k, val)
    v["HOST"] = v["HOST"] or f"{v['ARCH']}-unknown-netbsd"
    v["ISO"] = make_cd(v, out)
    return _netbsd.qemu_args(v, out)


def phase(m, v, name):
    """Run one fpu.sh phase; its output (from the command's echo on) and the host seconds it took."""
    t0 = time.time()
    out = _netbsd.shell(m, f"sh /mnt/fpu.sh {name} {v['HOST']}", int(v["PHASE_TIMEOUT"]))
    took = round(time.time() - t0, 1)
    m.metrics[f"{name}_s"] = took
    rc = re.search(rf"^FPU-PHASE {re.escape(name)} rc=(\d+)", out, re.M)
    m.log(f"phase {name}: {took} s\n{out}")
    m.snap(f"after {name}")
    return out, int(rc.group(1)) if rc else None


def check_counts(m, v, which, out, rc):
    found = re.search(rf"^FPU-COUNT {which} (.*)$", out, re.M)
    counts = {k: int(n) for k, n in re.findall(r"(\w+)=(\d+)", found.group(1))} if found else {}
    m.metrics[which] = counts
    bad = counts.get("FAIL", 0) + counts.get("XPASS", 0) + counts.get("ERROR", 0)
    ran = counts.get("PASS", 0) + counts.get("SKIP", 0)
    want = int(v[f"{which.upper()}_TESTS"])
    if rc != 0 or not found or bad or ran < want:
        names = "\n".join(re.findall(r"^FPU-BAD .*$", out, re.M))
        raise AssertionError(f"{which} make check: rc {rc}, {counts or 'no counts'} "
                             f"(expected at least {want} PASS + SKIP)\n{names}")


def run(m, v):
    phases = FULL if v["PHASES"] == "full" else QUICK
    _netbsd.boot_disk(m, v)
    _netbsd.login(m, v["ROOT_PASSWORD"])
    m.metrics["boot_s"] = round(m.elapsed(), 1)
    _netbsd.shell(m, "pkill makemandb; true")
    out = _netbsd.shell(m, "mount -t cd9660 -o ro /dev/cd0a /mnt && ls /mnt && uname -a && sysctl hw.model "
                           "machdep.cpu_brand 2>/dev/null; df -k /var/tmp")
    m.log(out)
    t0 = time.time()
    for name in phases:
        out, rc = phase(m, v, name)
        if name in ("gmp-check", "mpfr-check"):
            check_counts(m, v, name.split("-")[0], out, rc)
        elif name == "paranoia":
            ok = dict(re.findall(r"^FPU-PARANOIA ([ds]) (\d+)", out, re.M))
            m.metrics["paranoia"] = {p: ok.get(p) == "1" for p in "ds"}
            if rc != 0 or not all(m.metrics["paranoia"].values()):
                found = "\n".join(re.findall(r"^FPU-PARANOIA-.*$", out, re.M))
                raise AssertionError(f"paranoia: not Excellent in both precisions (rc {rc}): "
                                     f"{m.metrics['paranoia']}\n{found}")
        elif name == "fpq":
            found = re.search(r"^fpq: (\d+) checks, (\d+) errors", out, re.M)
            if found:
                m.metrics["fpq_checks"], m.metrics["fpq_errors"] = int(found.group(1)), int(found.group(2))
            if rc != 0 or not found or m.metrics["fpq_errors"]:
                raise AssertionError("fpq: " + "\n".join(re.findall(r"^(?:FAIL |fpq: ).*$", out, re.M))
                                     + f"\n(rc {rc})")
        elif rc != 0:
            raise AssertionError(f"phase {name} failed (rc {rc}):\n{out[-3000:]}")
    m.metrics["total_s"] = round(time.time() - t0, 1)
    m.log(f"metrics: {m.metrics}")
    _netbsd.shell(m, "cd /; umount /mnt")
    _netbsd.power_off(m, v)
