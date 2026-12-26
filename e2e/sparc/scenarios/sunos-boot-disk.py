"""Boot an installed SunOS 4.1.4 disk to the login prompt, log in as root, record the system state and
power off with `halt`. `lab.py install sunos414-ss5 --check` runs it (ROOT_PASSWORD, COMMANDS with
`cat /etc/wsh-lab-target`, CHECK the target's name).

    lab.py run scenarios/sunos-boot-disk.py --pve 400 --out /root/runs/check --var ROOT_PASSWORD=wshlab

  ROOT_PASSWORD  root's password                                             (required)
  COMMANDS       run at /bin/sh's root prompt and recorded                   (uname, df, ifconfig)
  CHECK          a regex their output must contain, else the run fails       (none)
  COMMANDS_TIMEOUT  seconds CHECK may take to show up                        (120)
  LOGIN_TIMEOUT  seconds from the kernel banner to the login prompt          (900)
  SOUND          1 = then play a 3 s 400 Hz tone to /dev/audio and check      (none)
                 audio.wav after the power-off (_sound.py; the SS-5's CS4231, or the
                 DBRI under the SS-10 and SS-20 boot PROMs)
  RECORD         1 = instead, record 3 s of a 400 Hz tone the lab feeds in and  (none)
                 measure it in the guest (_sound.py)
  SOUND_ABORT    1 = with SOUND, interrupt a long play with Ctrl-C before the  (none)
                 tone (_sound.py)

A disk whose first boot hasn't run (sys-config's questions) fails here: that is sunos-firstboot.py.
"""
import _sound
from _sparc32 import DEFAULTS as BASE, power_off, prom_boot, qemu_args as sparc32_args
from _sunos4 import login

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "ROOT_PASSWORD": "", "CHECK": "",
            "COMMANDS": "uname -a; df; ifconfig -a", "COMMANDS_TIMEOUT": "120", "LOGIN_TIMEOUT": "900"}


def qemu_args(v, out):
    _sound.prepare(v)
    return sparc32_args(v, out)


def run(m, v):
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release 4\.1", 600)
    m.snap("kernel banner")
    login(m, v["ROOT_PASSWORD"], timeout=int(v["LOGIN_TIMEOUT"]))
    m.send(v["COMMANDS"] + "\r")
    if v["CHECK"]:
        m.expect(v["CHECK"], int(v["COMMANDS_TIMEOUT"]))
    m.quiet(5, 120)
    m.snap("system state")
    played = _sound.play(m, v, "sunos") if _sound.enabled(v) else None
    recorded = _sound.record_after(m, v, "sunos")
    power_off(m, "halt")
    if isinstance(recorded, Exception):
        raise recorded
    if played:
        _sound.check(m, v, played)
