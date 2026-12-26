"""Boot an installed NetBSD disk (sparc64 or sparc) to its login prompt, log in as root and record the
system state, then power off with `halt -p`. `lab.py install` checks the NetBSD targets with it
(ROOT_PASSWORD, COMMANDS with `cat /etc/wsh-lab-target`, CHECK the target's name).

    lab.py run scenarios/netbsd-boot-disk.py --pve 130 --out /root/runs/check --var ROOT_PASSWORD=wshlab

  ARCH           sparc64 | sparc (from the VM's config with --pve)        (sparc64)
  ROOT_PASSWORD  root's password                                          (none)
  COMMANDS       run at the root prompt and recorded                     (uname, df, ifconfig)
  CHECK          a regex their output must contain, else the run fails   (none)
  COMMANDS_TIMEOUT  seconds COMMANDS may take                            (300)
  RECORD         1 = record the lab's tone through the CS4231 (sparc: the SS-5's; sparc64: the
                 Ultra 5/10's, pve-qemu's sun4u with an audiodev) and measure it in the
                 guest before the power-off (_sound.py)                       (none)
  SOUND          1 = play the 3 s 400 Hz tone with `cat > /dev/audio` and check audio.wav
                 after the power-off (_sound.py)                              (none)

The scenario boots whatever the disk holds and changes it (logs): give it a copy outside PVE.
"""
import re

import _netbsd
import _sound

DEFAULTS = {**_netbsd.defaults("sparc64"), "BOOT": "c", "NO_CD": "1", "ROOT_PASSWORD": "", "CHECK": "",
            "COMMANDS": "uname -a; df -k; ifconfig -a", "COMMANDS_TIMEOUT": "300"}


def qemu_args(v, out):
    _sound.prepare(v)
    return _netbsd.qemu_args(v, out)


def run(m, v):
    _netbsd.boot_disk(m, v)
    m.expect(r"NetBSD [\d.]+ \(GENERIC", 600)
    m.snap("kernel banner")
    _netbsd.login(m, v["ROOT_PASSWORD"])
    out = _netbsd.shell(m, v["COMMANDS"], int(v["COMMANDS_TIMEOUT"]))
    m.snap("system state")
    if v["CHECK"] and not re.search(v["CHECK"], out):
        raise AssertionError(f"no {v['CHECK']!r} in the output of {v['COMMANDS']!r}")
    recorded = played = None
    if _sound.record_enabled(v) or _sound.enabled(v):
        _netbsd.shell(m, "PS1='# '")  # the prompt _sound.py waits for
    if _sound.enabled(v):
        played = _sound.play(m, v, "netbsd")
    recorded = _sound.record_after(m, v, "netbsd")
    _netbsd.power_off(m, v)
    if isinstance(recorded, Exception):
        raise recorded
    if played:
        _sound.check(m, v, played)
