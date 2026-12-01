"""Measure _sound.py's tone on an installed Solaris 8 or 9 (SS-5): play it once or several times in one
boot, with host times that can be compared with a write trace of the codec (submodules/SPARC.md,
"Audio"). It measures and doesn't judge: a late command or a short tone doesn't fail the run.

    lab.py run scenarios/solaris-sound-plays.py --out /mnt/runs/plays \
        --var DISK=/mnt/runs/plays/disk.raw --var ROOT_PASSWORD=... --var PLAYS=2

  ROOT_PASSWORD  root's password, for the login                                (none)
  PLAYS          how often the tone is played                                   (2)
  QEMU_ARGS      more QEMU arguments, separated by spaces, e.g. `-msg timestamp=on`  (none)
                 (UTC times from the host's clock on every TRACE line)

The boot, login, commands and power-off are solaris-boot-disk.py's; the tone, its .au file, the play
command, the half second between typing it and Return and the prompt are _sound.py's. Nothing else is
typed, and no guest setting is changed. Each further play is typed as soon as the prompt of the one
before is there, at m.send()'s normal pace, so its Return comes a fixed time after that prompt.

A timeout saves `info registers` to registers.txt. result.json's metrics have `plays`, one entry per
play: `return_at` and `prompt_at` (Unix time), `host_s` between them, `guest_s` (`time`'s real),
`wav_at_return` and `wav_at_prompt` (bytes).
wav-growth.json has [Unix time, bytes] for each change in audio.wav's size, polled every 10 ms: the
only link between the recording and the host's clock. The wav backend writes through stdio, so the
file grows in blocks, up to a block (and its audio period) late. All plays are in one audio.wav; the
backend writes nothing while the codec is silent, so the tones can touch.
"""
import json
import os
import re
import threading
import time

import _sound
from lab import Timeout
from _sparc32 import DEFAULTS as BASE, login, power_off, prom_boot, qemu_args as sparc32_args

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "ROOT_PASSWORD": "", "PLAYS": "2",
            "QEMU_ARGS": "", "COMMANDS": "uname -a; prtconf | head -3; df -k; ifconfig -a"}
COMMAND = "/usr/bin/time audioplay -v 100 /tmp/tone.au"  # _sound.play()'s


def qemu_args(v, out):
    v["AUDIO"] = "wav"
    return sparc32_args(v, out) + v["QEMU_ARGS"].split()


def size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def watch(path, rows, stop):
    last = None
    while not stop.is_set():
        now = size(path)
        if now != last:
            rows.append([round(time.time(), 4), now])
            last = now
        stop.wait(0.01)


def make_tone(m):
    """_sound.play()'s tone and .au file, with its checks."""
    m.send("echo SOUND-''READY\r")
    m.expect(r"SOUND-READY", 60)
    m.expect(_sound.PROMPT, 60)
    out = _sound.shell(m, _sound.TONE_CMD + "; wc -c < /tmp/tone.u", 300)
    if not re.search(rf"^\s*{_sound.BYTES}\s*$", out, re.M):
        raise RuntimeError(f"the tone file isn't {_sound.BYTES} bytes: {out.strip()[-300:]}")
    if "HAVE-AUDIOPLAY" not in _sound.shell(m, "test -x /usr/bin/audioplay && echo HAVE-''AUDIOPLAY"):
        raise RuntimeError("no /usr/bin/audioplay")
    out = _sound.shell(m, f"echo '{_sound.AU_HEADER}' > /tmp/tone.au; cat /tmp/tone.u >> /tmp/tone.au; "
                          "wc -c < /tmp/tone.au")
    if not re.search(rf"^\s*{_sound.BYTES + 24}\s*$", out, re.M):
        raise RuntimeError(f"the .au file isn't {_sound.BYTES + 24} bytes: {out.strip()[-300:]}")


def play_once(m, wav):
    m.send(COMMAND)
    time.sleep(0.5)  # the echo of the command line, as in _sound.play()
    at_return, t0 = size(wav), time.time()
    m.send("\r")
    printed = m.expect(r"([\s\S]*?)" + _sound.PROMPT, 120).group(1)
    t1 = time.time()
    real = re.search(r"real\s+([\d.:]+)", printed)
    guest = None
    if real:
        parts = [float(x) for x in real.group(1).split(":")]
        guest = parts[-1] + (60 * parts[-2] if len(parts) > 1 else 0)
    return {"return_at": round(t0, 4), "prompt_at": round(t1, 4), "host_s": round(t1 - t0, 3),
            "guest_s": guest, "wav_at_return": at_return, "wav_at_prompt": size(wav)}


def run(m, v):
    try:
        steps(m, v)
    except Timeout:
        with open(os.path.join(m.out, "registers.txt"), "w", encoding="utf-8") as f:
            f.write(str(m.hmp("info registers")))
        raise


def steps(m, v):
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 120)
    m.snap("kernel banner")
    login(m, timeout=300, password=v["ROOT_PASSWORD"])
    m.send(v["COMMANDS"] + "\r")
    m.quiet(5, 120)
    m.snap("system state")
    make_tone(m)
    intr0 = _sound.interrupts(m)
    m.snap("tone made")
    wav = os.path.join(m.out, "audio.wav")
    rows, stop = [], threading.Event()
    watcher = threading.Thread(target=watch, args=(wav, rows, stop), daemon=True)
    watcher.start()
    plays = m.metrics["plays"] = []
    try:
        for _ in range(int(v["PLAYS"])):
            plays.append(play_once(m, wav))
    finally:
        time.sleep(0.5)
        stop.set()
        watcher.join(5)
        with open(os.path.join(m.out, "wav-growth.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f)
    for n, p in enumerate(plays, 1):
        m.log(f"play {n}: {p}")
    m.snap("played")
    intr1 = _sound.interrupts(m)
    m.metrics["interrupts"] = {k: n - intr0.get(k, 0) for k, n in intr1.items() if n - intr0.get(k, 0)}
    power_off(m, "init 5")
