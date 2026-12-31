"""Start a Sun PROM STARTS times, each in a new QEMU, on a busy host: its banner must list SMP CPUs every time.

    lab.py run scenarios/sun-prom-cpus.py --out /mnt/runs/cpus --var MACHINE=SS-20 --var BIOS=ss20_v2.25_rom \
        --var CPU=TI-SuperSparc-50 --var SMP=4

  STARTS     how often                                                            (6)
  LOAD       busy loops beside QEMU, 0 = none                                      (8)
  HOST_CPUS  QEMU, the loops and this script share this many host CPUs, at nice 10, so that the vCPUs have to
             wait for their turn and the rest of the host stays free                (4)
  BANNER_S   seconds to wait for a banner                                          (180)

Metrics: starts (the CPUs each start listed, None without a banner). No system is booted; the disk is blank.
The first start's evidence is in --out, the others' in --out/start-<n>.
"""
import os
import subprocess

import lab
from _sparc32 import DEFAULTS as BASE, SUN_PROM_CPUS, qemu_args as sparc32_args

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "STARTS": "6", "LOAD": "8", "HOST_CPUS": "4",
            "BANNER_S": "180"}


def qemu_args(v, out):
    if int(v["LOAD"]):  # inherited by QEMU and the loops
        os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:int(v["HOST_CPUS"])])
        os.nice(10 - os.nice(0))
    return sparc32_args(v, out)


def run(m, v):
    starts, m.metrics["starts"] = int(v["STARTS"]), []
    limit = str(starts * (int(v["BANNER_S"]) + 30))  # the loops end by themselves if this script is killed
    loops = [subprocess.Popen(["timeout", limit, "sh", "-c", "while :; do :; done"]) for _ in range(int(v["LOAD"]))]
    qemu = m
    try:
        for n in range(1, starts + 1):
            if n > 1:
                qemu = lab.Machine(os.path.join(m.out, f"start-{n}"), qemu_args(v, m.out), ocr=m.ocr)
            try:
                cpus = int(qemu.expect(SUN_PROM_CPUS, int(v["BANNER_S"])).group(1))
            except lab.Timeout:
                cpus = None
            m.metrics["starts"].append(cpus)
            m.log(f"start {n}: {cpus} CPUs after {qemu.elapsed():.0f} s")
            qemu.stop()
    finally:
        qemu.stop()
        for loop in loops:
            loop.terminate()
    good = m.metrics["starts"].count(int(v["SMP"]))
    if good != starts:
        raise AssertionError(f"{good} of {starts} starts listed {v['SMP']} CPUs: {m.metrics['starts']}")
