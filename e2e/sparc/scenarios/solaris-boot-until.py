"""Boot an installed Solaris disk until a line shows up on the console, then stop QEMU: many short,
equal boots to count an early crash (submodules/SPARC.md, "Trap 0x29 early in a Solaris 8 boot").
Nothing is typed into the guest after the PROM's boot command.

    lab.py run scenarios/solaris-boot-until.py --out /mnt/runs/until \
        --var DISK=/mnt/runs/until/disk.raw --var AUDIO=wav [--var BIOS=ss5.bin]

  UNTIL          a regex on the console output after the kernel banner       (console login:)
  UNTIL_TIMEOUT  seconds to wait for it                                       (300)
  QEMU_ARGS      more QEMU arguments, separated by spaces; {out} is --out     (none)
  BANNER_HMP     a human monitor command to run right after the banner, e.g. `log int` to start
                 a -d log there                                                (none)

The result is `passed` at UNTIL, `QEMU died` (the fatal error and registers are in qemu.stderr and
result.json), or `timed out`, after registers.txt has got `info registers`. A run that is stopped
leaves the disk unclean: give every run its own copy.
"""
import os

from lab import Timeout
from _sparc32 import DEFAULTS as BASE, prom_boot, qemu_args as sparc32_args

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "UNTIL": "console login:",
            "UNTIL_TIMEOUT": "300", "QEMU_ARGS": "", "BANNER_HMP": ""}


def qemu_args(v, out):
    return sparc32_args(v, out) + [a.replace("{out}", out) for a in v["QEMU_ARGS"].split()]


def run(m, v):
    try:
        prom_boot(m, v, "disk")
        m.expect(r"SunOS Release", 60)
        if v["BANNER_HMP"]:
            out = str(m.hmp(v["BANNER_HMP"])).strip()
            m.log(f"monitor: {v['BANNER_HMP']}{': ' + out if out else ''}")
        m.snap("kernel banner")
        m.expect(v["UNTIL"], float(v["UNTIL_TIMEOUT"]))
    except Timeout:
        with open(os.path.join(m.out, "registers.txt"), "w", encoding="utf-8") as f:
            f.write(str(m.hmp("info registers")))
        raise
