"""Solaris 10 on sun4v-ldom reading its disk's label while other processes read the disk: two `dd` readers of
the raw disk and `prtvtoc` in a loop for SECONDS, a checksum of an area of the disk again and again next to
them, then power off.

    lab.py run scenarios/sun4v-vds-stress.py --out /mnt/runs/vds --var DISK=<a copy of sol10-sun4v-ldom-installed.raw>

Without pve-qemu wsh/0558 the virtual disk server ran a label request a second time from inside itself and
used it after it was freed: QEMU ended with a segmentation fault 4 and 5 s after the load had started
(submodules/SPARC.md, "Crash with label requests under load"). The run then ends with "QEMU died".

  SECONDS       how long the load runs                                    (300)
  SKIP, COUNT   the area for the checksum, in 128 KB units                (9896, 240)
  MIN_LABELS    the fewest `prtvtoc` that must have run, or there was no load  (100)
  TIMEOUT       seconds from QEMU start to the login prompt               (2400)
  FAIL          a regex that fails the boot when it shows before the login prompt  (none)

Metrics (result.json): boot_s, load_s, checksums (taken under the load, all right), labels (`prtvtoc` runs),
poweroff_s.
"""
import re
import time

from _sparc64 import DEFAULTS as BASE, guest_defaults, login, power_off, qemu_args as sparc64_args, shell

DEFAULTS = {**BASE, "BOOT": "c", "GUEST": "solaris10", "MACHINE": "sun4v-ldom", "SMP": "4", "MEM": "2048", "PROMPT": "",
            "USER": "", "PASSWORD": "", "FIRSTBOOT": "", "COMMANDS": "", "POWEROFF": "", "FAIL": "", "TIMEOUT": "2400",
            "SECONDS": "300", "SKIP": "9896", "COUNT": "240", "MIN_LABELS": "100"}

# Written into a file a line at a time: the console takes 256 characters a line
LOAD = r"""D=/dev/rdsk/c0d0s2; cd /tmp; rm -f stop n bad
(while [ ! -f stop ]; do dd if=$D of=/dev/null bs=128k count=400; done) 2>/dev/null &
(while [ ! -f stop ]; do dd if=$D of=/dev/null bs=8k count=3000 skip=9000; done) 2>/dev/null &
(i=0; while [ ! -f stop ]; do prtvtoc $D >/dev/null || echo prtvtoc >>bad
i=`expr $i + 1`; echo $i >n; done) 2>/dev/null &""".split("\n")
CHECKSUM = r"\b[0-9a-f]{32}\b"


def qemu_args(v, out):
    guest_defaults(v)
    return sparc64_args(v, out)


def labels(text):
    """(how many prtvtoc ran, whether one failed) from `cat /tmp/n; cat /tmp/bad`."""
    counts = re.findall(r"^\s*(\d+)\s*$", text, re.M)
    return (int(counts[-1]) if counts else 0), bool(re.search(r"^prtvtoc\s*$", text, re.M))


def checksum(m, v):
    out, _ = shell(m, f"dd if=/dev/rdsk/c0d0s2 bs=128k iseek={v['SKIP']} count={v['COUNT']} 2>/dev/null | "
                      "digest -a md5", 900)
    found = re.search(CHECKSUM, out)
    if not found:
        raise AssertionError(f"no checksum of the disk: {out.strip()[-200:]}")
    return found.group(0)


def stress(m, v):
    idle = checksum(m, v)
    shell(m, "rm -f /tmp/load.sh")
    for line in LOAD:
        shell(m, f"echo '{line}' >>/tmp/load.sh")
    m.snap("before the load")
    t0, sums, ran, failed = time.time(), 0, 0, False
    m.log("load started")
    try:
        shell(m, "sh /tmp/load.sh")
        while time.time() - t0 < float(v["SECONDS"]):
            now = checksum(m, v)
            if now != idle:
                raise AssertionError(f"the disk reads {now} under the load, {idle} before")
            sums += 1
            ran, failed = labels(shell(m, "cat /tmp/n; cat /tmp/bad 2>/dev/null")[0])
            if failed:
                raise AssertionError("prtvtoc failed under the load")
    finally:
        m.metrics.update(load_s=round(time.time() - t0, 1), checksums=sums, labels=ran)
        m.log(f"load ended after {m.metrics['load_s']} s: {sums} checksums, {ran} prtvtoc")
    if ran < int(v["MIN_LABELS"]):
        raise AssertionError(f"only {ran} prtvtoc in {m.metrics['load_s']} s, fewer than {v['MIN_LABELS']}: no load")
    shell(m, "touch /tmp/stop; sleep 15")


def run(m, v):
    login(m, v, int(v["TIMEOUT"]))
    m.metrics["boot_s"] = round(time.time() - m.t0, 1)
    try:
        stress(m, v)
    except OSError:  # typing at a QEMU that has just died: say that, with its exit code
        time.sleep(2)
        m._check_alive()
        raise
    m.snap("after the load")
    m.metrics["poweroff_s"] = round(power_off(m, v), 1)
