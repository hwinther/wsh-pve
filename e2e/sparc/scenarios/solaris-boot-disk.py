"""Boot an installed Solaris disk to the login prompt, log in as root and record the system state, then
shut down. Answers the first-boot questions (root password: ROOT_PASSWORD, none by default) when they
come up.

    lab.py run scenarios/solaris-boot-disk.py --out /mnt/runs/boot \
        --var DISK=/mnt/runs/boot/disk.raw

  ROOT_PASSWORD  root's password, for the login and the first-boot questions  (none)
  COMMANDS       run at the root prompt and recorded                         (uname, prtconf, df, ifconfig)
  CHECK          a regex their output must contain, else the run fails       (none)
  COMMANDS_TIMEOUT  seconds CHECK may take to show up                        (120)
  MORE_COMMANDS  more commands, one per line, each typed on its own line     (none)
                 after COMMANDS (the tty takes 256 characters a line)
  MORE_EXPECT    a regex per MORE_COMMANDS line, in the same order, that      (none)
                 its output must contain (an empty line: nothing)
  LOGIN_TIMEOUT  seconds from the kernel banner to the login prompt          (1800)
  SOUND          1 = after the commands, play a 3 s 400 Hz tone with audioplay  (none)
                 and check audio.wav after the power-off (_sound.py; the SS-5's
                 CS4231, or the DBRI under the SS-10, SS-20 and LX boot PROMs)
  RECORD         1 = instead, record 3 s of a 400 Hz tone the lab feeds in and  (none)
                 measure it in the guest (_sound.py)
  SERIAL_FAIL    a regex: the run fails when the console of this boot has it  (none)
                 by the end of the commands (and the tone); checked before the
                 power-off, which still runs. The matched line (or "" when none)
                 goes to result.json's metrics as `serial_fail`. The LEMU audio
                 suite uses it for Solaris 8/9's `audiocs0:Couldn't set value`
                 at the first open of /dev/audio (matrix.py lemu-sun4m-audio)

The scenario boots whatever DISK holds and changes it (first-boot setup, logs): give it a copy.
`lab.py install` checks a VM it installed with this scenario (ROOT_PASSWORD, COMMANDS `cat
/etc/wsh-lab-target`, CHECK the target's name).

Boot device: stock OpenBIOS since QEMU 9.2 has no `disk` alias ("No valid state has been set by load
or init-program"), so prom_boot() types the full device path at the `0 >` prompt; the packaged
OpenBIOS boots the disk by itself. The Sun PROMs boot target 3 with `boot disk`.
"""
import re

import _sound
from _sparc32 import DEFAULTS as BASE, login, power_off, prom_boot, qemu_args as sparc32_args

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "ROOT_PASSWORD": "", "CHECK": "",
            "COMMANDS": "uname -a; prtconf | head -3; df -k; ifconfig -a", "COMMANDS_TIMEOUT": "120",
            "MORE_COMMANDS": "", "MORE_EXPECT": "", "LOGIN_TIMEOUT": "1800", "SERIAL_FAIL": ""}


def qemu_args(v, out):
    _sound.prepare(v)
    return sparc32_args(v, out)


def serial_fail(m, v):
    """SERIAL_FAIL: the first console line of this boot that has the regex (metrics `serial_fail`, ""
    when none), or None when the variable is empty (nothing recorded)."""
    if not v.get("SERIAL_FAIL"):
        return None
    m.quiet(2, 60)  # a message the last command set off reaches the console
    hit = re.search(v["SERIAL_FAIL"], m.text)
    line = ""
    if hit:
        start = m.text.rfind("\n", 0, hit.start()) + 1
        end = m.text.find("\n", hit.end())
        line = m.text[start:end if end >= 0 else len(m.text)].strip()[:200]
    m.metrics["serial_fail"] = line
    return line


def run(m, v):
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 600)
    m.snap("kernel banner")
    login(m, password=v["ROOT_PASSWORD"], timeout=int(v["LOGIN_TIMEOUT"]))
    m.send(v["COMMANDS"] + "\r")
    if v["CHECK"]:
        m.expect(v["CHECK"], int(v["COMMANDS_TIMEOUT"]))
    m.quiet(5, 120)
    m.snap("system state")
    more = [c for c in v["MORE_COMMANDS"].split("\n") if c.strip()]
    expect = v["MORE_EXPECT"].split("\n") if v["MORE_EXPECT"] else []
    if expect and len(expect) != len(more):
        raise ValueError("MORE_EXPECT needs one line per MORE_COMMANDS line")
    if more:
        m.send("\r")  # an empty line: from the prompt after it on, past COMMANDS' output
        m.expect(r"\n#\s*$", 60)
    for i, command in enumerate(more):
        m.send(command + "\r")
        if i < len(expect) and expect[i]:
            m.expect(expect[i], 300)
        m.expect(r"\n#\s*$", 300)
    if more:
        m.snap("more checks")
    played = _sound.play(m, v, "solaris") if _sound.enabled(v) else None
    recorded = _sound.record_after(m, v, "solaris")
    failed = serial_fail(m, v)
    power_off(m, "init 5")
    if isinstance(recorded, Exception):
        raise recorded
    if failed:
        # from the match on (the summaries keep 100 characters; the whole line is in the metrics)
        hit = re.search(v["SERIAL_FAIL"], failed)
        raise RuntimeError(f"on the console: {failed[hit.start() if hit else 0:]}")
    if played:
        _sound.check(m, v, played)
