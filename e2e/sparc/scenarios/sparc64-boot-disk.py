"""Boot an installed sparc64 disk on sun4u to its login prompt, log in, run COMMANDS (each output must
match its CHECK regex, if given), then power off and check that QEMU ended, BOOTS times.

    lab.py run scenarios/sparc64-boot-disk.py --out /mnt/sparc/runs/nb-disk \
        --var DISK=/mnt/sparc/runs/nb-disk/disk.raw --var GUEST=netbsd

The guest changes the disk (logs, first-boot setup): give it a copy.

  GUEST     netbsd | openbsd | debian | solaris10: login prompt, account and power-off command
            (_sparc64.GUESTS)
  PROMPT, USER, PASSWORD, POWEROFF, FIRSTBOOT  override GUEST's (FIRSTBOOT: a first-boot screen
            before the login prompt, answered with F2)
  COMMANDS  shell commands run one after another, separated by ' ;; '   (GUEST's system state)
  CHECK     regexes their outputs must match, separated by ' ;; ' in the same order (empty: none)
  BOOTS     how many times to start QEMU, log in and power off (each boot after the first is a new
            QEMU process on the same disk, as PVE starts a VM; its console goes to serial-bootN.raw)  (1)
  TIMEOUT   seconds from QEMU start to the login prompt          (900)
  FAIL      a regex that fails the boot at once when it shows before the login prompt (a panic,
            the firmware giving up)                               (none: wait TIMEOUT)
  SOUND     1 = Solaris and Debian: after the commands of the first boot, play the 3 s 400 Hz tone
            through the Ultra 5/10's CS4231 (audioplay; Debian: `cat` to the OSS emulation's
            /dev/audio, LINUX_SOUND first) and check audio.wav after the power-off (_sound.py; SOUND_RATE_S there
            also measures the rate a longer play keeps)  (none)
  RECORD    1 = Solaris and Debian: instead, record 3 s of the lab's 400 Hz tone (audiorecord;
            Debian: `dd` from /dev/audio) and measure it in the guest (_sound.py)  (none)

Metrics (result.json): boot_s (QEMU start to the login prompt, per boot), poweroff_s (power-off
command to QEMU's exit, per boot).
"""
import os
import re
import time

import _sound
import lab
from _sparc64 import DEFAULTS as BASE, guest_defaults, login, power_off, qemu_args as sparc64_args, shell

# Debian loads no sound driver by itself and has no alsa-utils: the CS4231's ALSA driver, the OSS
# emulation (/dev/audio, /dev/mixer), and the PCM volume, which the driver starts muted, set through
# SOUND_MIXER_WRITE_PCM from perl (which also unmutes it). The ioctl's argument is a variable: Debian
# 13's perl refuses to let ioctl write back into a constant. The marker is printed in two parts, so
# the echo of the command line doesn't match it
LINUX_SOUND = ("modprobe snd-sun-cs4231 && modprobe snd-pcm-oss && udevadm settle && cat /proc/asound/cards && "
               "perl -e 'open(M, \"+<\", \"/dev/mixer\") or die \"mixer: $!\"; $v = pack(\"i\", 0x5050); "
               "ioctl(M, 0xc0044d04, $v) or die \"PCM: $!\"; print \"PCM-\", \"SET\\n\"'")

DEFAULTS = {**BASE, "BOOT": "c", "GUEST": "", "PROMPT": "", "USER": "", "PASSWORD": "", "FIRSTBOOT": "", "COMMANDS": "",
            "CHECK": "", "POWEROFF": "", "BOOTS": "1", "TIMEOUT": "900"}


def qemu_args(v, out):
    guest_defaults(v)
    _sound.prepare(v)
    return sparc64_args(v, out)


def boot_once(m, v, n):
    login(m, v, int(v["TIMEOUT"]))
    m.metrics.setdefault("boot_s", []).append(round(time.time() - m.t0, 1))
    commands = [c.strip() for c in v["COMMANDS"].split(";;") if c.strip()]
    checks = [c.strip() for c in v["CHECK"].split(";;")] if v["CHECK"] else []
    for i, command in enumerate(commands):
        out, _ = shell(m, command)
        if i < len(checks) and checks[i] and not re.search(checks[i], out):
            m.snap(f"check failed: {command}")
            raise AssertionError(f"no {checks[i]!r} in the output of {command!r}:\n{out}")
    m.snap(f"boot {n}: system state")
    played = recorded = None
    if n == 1 and (_sound.enabled(v) or _sound.record_enabled(v)):
        guest = "linux" if v["GUEST"] == "debian" else "solaris"
        if not v["GUEST"].startswith("solaris") and guest != "linux":
            raise ValueError("SOUND and RECORD: Solaris and Debian guests here (NetBSD: netbsd-boot-disk.py)")
        if guest == "linux":
            out, _ = shell(m, LINUX_SOUND, 300)
            m.snap("sound driver")
            if "PCM-SET" not in out:
                raise AssertionError(f"the sound driver or its mixer: {out.strip()[-500:]}")
            m.send("PS1='# '\r")  # the prompt _sound.py waits for
            m.expect(_sound.PROMPT, 60)
        if _sound.enabled(v):
            played = _sound.play(m, v, guest)
        recorded = _sound.record_after(m, v, guest)
    m.metrics.setdefault("poweroff_s", []).append(round(power_off(m, v), 1))
    if isinstance(recorded, Exception):
        raise recorded
    if played:
        _sound.check(m, v, played)


def run(m, v):
    qemu = m.args[:-8]  # without the serial, QMP and display arguments Machine adds
    boot_once(m, v, 1)
    for n in range(2, int(v["BOOTS"]) + 1):
        # a new QEMU process on the same disk; the steps and metrics stay in m, which lab.py reports
        m.raw.close()
        os.replace(os.path.join(m.out, "serial.raw"), os.path.join(m.out, f"serial-boot{n - 1}.raw"))
        nm = lab.Machine(m.out, qemu, ocr=m.ocr)
        nm.steps, nm.metrics = m.steps, m.metrics
        nm.log(f"boot {n}")
        try:
            boot_once(nm, v, n)
        finally:
            if nm.proc.poll() is None:
                nm.stop()
