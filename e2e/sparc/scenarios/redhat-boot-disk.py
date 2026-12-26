"""Boot an installed Red Hat Linux 6.2 (SPARC) disk to its login prompt on ttyS0, log in as root and
record the system state, then power off. `lab.py install` checks the Red Hat targets with it
(ROOT_PASSWORD, COMMANDS with `cat /etc/wsh-lab-target`, CHECK the target's name).

    lab.py run scenarios/redhat-boot-disk.py --pve 9600 --out /root/runs/check --var ROOT_PASSWORD=wshlab

  ROOT_PASSWORD  root's password                                          (none)
  COMMANDS       run at the root prompt and recorded                     (uname, df, ifconfig)
  CHECK          a regex their output must contain, else the run fails   (none)
  COMMANDS_TIMEOUT  seconds COMMANDS may take                            (300)
  SOUND          1 = load SOUND_MODULE, play the 3 s 400 Hz tone with `cat > /dev/audio` and check
                 audio.wav after the power-off (_sound.py)                    (none)
  RECORD         1 = load SOUND_MODULE, record 3 s of the lab's 400 Hz tone with `dd` from
                 /dev/audio and measure it in the guest before the power-off (_sound.py)   (none)
  SOUND_MODULE   the kernel's sound driver: dbri (SS-10, SS-20, LX) | cs4231 (SS-5)  (dbri)
"""
import _redhat
import _sound

DEFAULTS = {**_redhat.DEFAULTS, "NO_CD": "1", "ROOT_PASSWORD": "", "CHECK": "",
            "COMMANDS": "uname -a; df -k; /sbin/ifconfig -a", "COMMANDS_TIMEOUT": "300", "SOUND_MODULE": "dbri"}


def qemu_args(v, out):
    _sound.prepare(v)
    return _redhat.qemu_args(v, out)


def run(m, v):
    _redhat.boot_disk(m, v)
    _redhat.login(m, v["ROOT_PASSWORD"])
    out = _redhat.shell(m, v["COMMANDS"], int(v["COMMANDS_TIMEOUT"]))
    m.snap("system state")
    _redhat.check_output(out, v["CHECK"], v["COMMANDS"])
    played = recorded = None
    if _sound.enabled(v) or _sound.record_enabled(v):
        # Red Hat 6.2 loads no sound driver by itself; the Sun audio API's /dev/audio is root's
        _redhat.shell(m, f"/sbin/modprobe {v['SOUND_MODULE']} && grep -c audio /proc/interrupts")
        m.snap("sound driver")
        m.send("PS1='# '\r")  # the prompt _sound.py waits for
        m.expect(_sound.PROMPT, 60)
    if _sound.enabled(v):
        played = _sound.play(m, v, "linux")
    recorded = _sound.record_after(m, v, "linux")
    _redhat.power_off(m)
    if isinstance(recorded, Exception):
        raise recorded
    if played:
        _sound.check(m, v, played)
