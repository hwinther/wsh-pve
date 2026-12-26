"""Boot an installed FreeBSD 4.11 disk to its login prompt on COM1, log in as root and record the system
state, then `shutdown -p now`. `lab.py install freebsd411 --check` and `boot-test` run it.

    lab.py run scenarios/freebsd4-boot-disk.py --out /work/check --var DISK=/work/disk.raw --var ROOT_PASSWORD=wshlab

  ROOT_PASSWORD  root's password                                          (none)
  COMMANDS       run at the root prompt (csh) and recorded               (uname, df, ifconfig)
  CHECK          a regex their output must contain, else the run fails   (none)
  COMMANDS_TIMEOUT  seconds COMMANDS may take                            (600)
  IDLE_BELOW     percent of a core QEMU may use at the prompt            (none)

The scenario boots whatever the disk holds and changes it (logs): give it a copy outside PVE.
"""
import re
import time

import _freebsd4

DEFAULTS = {**_freebsd4.DEFAULTS, "ROOT_PASSWORD": "", "CHECK": "", "COMMANDS": "uname -a; df -k; ifconfig -a",
            "COMMANDS_TIMEOUT": "600", "IDLE_BELOW": ""}


def qemu_args(v, out):
    return _freebsd4.qemu_args(v, out)


def run(m, v):
    t0 = time.time()
    m.expect(_freebsd4.KERNEL, 300)
    _freebsd4.login(m, v["ROOT_PASSWORD"])
    m.metrics["login_s"] = round(time.time() - t0, 1)
    out = _freebsd4.shell(m, v["COMMANDS"], int(v["COMMANDS_TIMEOUT"]))
    m.snap("system state")
    if v["CHECK"] and not re.search(v["CHECK"], out):
        raise AssertionError(f"no {v['CHECK']!r} in the output of {v['COMMANDS']!r}")
    if v["IDLE_BELOW"]:
        time.sleep(3)
        m.cpu_use(10, below=float(v["IDLE_BELOW"]))
    _freebsd4.power_off(m)
