"""SOUND=1 in the sparc32 boot scenarios (sunos-boot-disk.py, solaris-boot-disk.py, and fb-display.py
on its ttya shell with a framebuffer): play a tone through the SS-5's CS4231 (or the DBRI of the
SS-10, SS-20 and LX under their Sun boot PROMs, matrix.py's `sound-dbri`) from the logged-in
guest and check what QEMU's `wav` audiodev recorded (submodules/SPARC.md, "Audio").

The tone is made in the guest, since none of the installed disks has Sun's demo sounds: 3 s of a
400 Hz square wave in 8 kHz u-law, 24,000 bytes, written by `nawk` (20 bytes a period, 0xa0 and 0x20,
+-7932). SunOS 4.1.x plays the raw bytes with `cat > /dev/audio` (8 kHz u-law mono is the device's
default); Solaris 2.x gets a 24-byte `.au` header in front (Solaris's `/bin/sh` echo writes the NUL
bytes) and plays it with `audioplay -v 100`, or with `cat` of the raw bytes to `/dev/audio` when
there is no audioplay. The play command runs under `/usr/bin/time`. Neither cat nor audioplay
returns before the sound has played: the driver drains on the last close (cat) or AUDIO_DRAIN
(audioplay).

Measured while the guest runs: the command's time on the host (from the Return that starts it to the
next prompt) and in the guest (`time`'s `real`), how much sound the wav file held when the prompt
came back, and the guest's interrupt counts per device over the tone (`vmstat -i`). After the guest has powered off, wavcheck.square_wave() measures the file (one
burst of sound, its length, frequency, every half period, gaps, peak). The run fails when
square_check() finds a problem, when the prompt came back before the sound had played or long after,
or when the file held less than the tone at the prompt. The numbers go to result.json's metrics
(sound_*).

Variables:
  SOUND           1 = play and check (sets AUDIO=wav)                               (none)
  SOUND_GUEST     sunos | solaris | linux: how the tone is made and played       (the scenario's)
  SOUND_PLAYER    solaris: audioplay | cat                                       (audioplay, cat without it)
  SOUND_MIN_PEAK  the lowest peak level the tone may have, dBFS                   (sunos -45, solaris -26)
                  SunOS plays at its default play gain (-35 dBFS peak); audioplay -v 100 plays at
                  the samples' own level on 2.5.1-7 (-12.3 dBFS) and through the audio mixer of
                  8 and 9 (16-bit stereo at 48 kHz) at -20.0 dBFS; `cat` on Solaris at its default gain
  SOUND_LATE_S    how long after the tone's end the command may end, s, by the guest's
                  `time`; by the host's 1 s more, or as much without a `time`     (1.5)
  SOUND_ABORT     1 = SunOS only: before the tone, play 12 s of it (four copies) with
                  `cat > /dev/audio` and interrupt that with Ctrl-C after SOUND_ABORT_S;
                  the prompt must come back within 20 s; then 0.5 s of silence plays, and the
                  tone must play and be checked as above (the file from where the tone starts,
                  `audio-tone.wav`). SunOS aborts with the APC paused and its buffers loaded,
                  then unmaps them: a model that kept them froze the guest at the next play
                  (pve-qemu wsh/0211)                                             (none)
  SOUND_ABORT_S   seconds of the long play before Ctrl-C                          (2)
  SOUND_RATE_S    Solaris only: before the tone, play this many seconds of it (a multiple of 3) and
                  compare with the guest's `time`: sound_rate_pct, the rate it played at. The wav
                  file can't show that: the backend leaves out the time in which nothing plays.
                  Then 0.5 s of silence and the tone, as with SOUND_ABORT          (none)
  SOUND_RATE_MIN  the lowest sound_rate_pct that passes                            (90)
  SOUND_HALF_TOL  how many samples a half period may be off (wavcheck's 2.5). A sample
                  lost or repeated at the guest's 8 kHz moves one by 5.5             (none)
  RECORD          1 = record instead (sets AUDIO=dbus; not with SOUND): a 400 Hz square wave
                  from the lab goes into QEMU's audio input (dbus_audio.ToneSource on the
                  D-Bus display, peer to peer), the guest records 3 s of 8 kHz u-law (the
                  device's default format) with `audiorecord -t 3` on Solaris (the .au header
                  cut off in the guest) and NetBSD (the format given, the prompt set to `# `,
                  the first 3 s of the whole 32 KiB blocks it reads), and with
                  `dd if=/dev/audio bs=32 count=750` on SunOS 4.1.x
                  (reads of a whole record buffer at most: dd counts a short read as a
                  record) and measures the file itself (`od -b | nawk`: the span of samples louder
                  than silence, their sign changes); the run fails unless the file is 24,000
                  bytes, the tone fills at least 2.5 s of it and its frequency is 400 Hz
                  (+-2%). Metrics record_*                                      (none)
  RECORD_ENCODING ulaw | alaw | linear (16-bit, big-endian): what Solaris's and NetBSD's
                  audiorecord ask the device for (-e), measured in that encoding in the guest
                  (linear: 48,000 bytes)                                         (ulaw)
  RECORD_VOLUME   Solaris: audiorecord's -v, the record gain 0-100 (the codec's input
                  gain)                                                          (none: the
                                                                                 device's)
  RECORD_PORT     Solaris: audiorecord's -p, the input to record from (mic or line: the
                  codec's input select; the microphone adds 20 dB on the DBRI unless the
                  driver sets MLB, on the CS4231 when it sets MGE)               (none: the
                                                                                 device's)
  RECORD_SILENT   1 = the recording must be silence (an input with nothing plugged in, as
                  `-global sun-DBRI.mic-in=off` in EXTRA makes the DBRI's microphone):
                  24,000 bytes, not one sample louder than silence; instead of the tone's
                  checks                                                         (none)
  RECORD_MIN_PEAK, RECORD_MAX_PEAK  the range the recorded tone's peak must be in, dBFS
                  (u-law and linear; the lab's tone is a quarter of full scale, which
                  Solaris 2.6 records on the DBRI at -5.8 dBFS at gain 0),
                  from 0.5 s into the recording on                              (none)
  SOUND_VOLUME    Solaris: audioplay's -v, the play gain 0-100                    (100)
  SOUND_MAX_PEAK  the highest peak level the tone may have, dBFS (with SOUND_VOLUME: the
                  gain must lower it)                                             (none)
"""
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# wavcheck.py sits next to lab.py in the lab image and the wsh-lab package; in the repository it is
# in e2e/audio
for _d in (os.path.dirname(HERE), os.path.join(HERE, "..", "..", "audio")):
    if os.path.isfile(os.path.join(_d, "wavcheck.py")) and _d not in sys.path:
        sys.path.append(_d)
import wavcheck  # noqa: E402

LAB = os.path.dirname(HERE)  # dbus_audio.py: next to lab.py
if LAB not in sys.path:
    sys.path.append(LAB)

FREQ = 400
SECONDS = 3
RATE = 8000
BYTES = SECONDS * RATE  # u-law, one byte a sample
PROMPT = r"\n#\s*$"
# u-law 0xa0 = +7932, 0x20 (a space) = -7932: 10 of each make a 400 Hz period at 8 kHz
TONE_CMD = ("nawk 'BEGIN{h=sprintf(\"%c\",160);for(i=0;i<10;i++){H=H h;L=L \" \"};"
            f"for(i=0;i<{FREQ * SECONDS};i++)printf \"%s%s\",H,L}}' > /tmp/tone.u")
# the .au header: ".snd", data offset 24, data size 24000, encoding 1 (8-bit u-law), 8000 Hz, 1 channel
AU_HEADER = r".snd\0\0\0\030\0\0\0135\0300\0\0\0\01\0\0\037\0100\0\0\0\01\c"
# the redirection inside `sh -c`: on `time`'s own command line `time` would hold /dev/audio open too,
# and the device drains when its last user closes it, after `time` has printed (SunOS: 0.0 real)
CAT = "/usr/bin/time sh -c 'cat /tmp/tone.u > /dev/audio'"
MIN_PEAK = {"sunos": -45.0, "solaris": -26.0, "solaris-cat": -45.0, "netbsd": -45.0, "linux": -45.0}
# Linux (Red Hat 6.2: kernel 2.2, the Sun audio API's /dev/audio): `cat` with no /usr/bin/time
CAT_LINUX = "sh -c 'cat /tmp/tone.u > /dev/audio'"
WAV_HEADER = 44
HOST_SLACK_S = 1.0  # end_reasons()


def enabled(v):
    return v.get("SOUND") == "1"


def record_enabled(v):
    return v.get("RECORD") == "1"


def prepare(v):
    """In qemu_args(): SOUND=1 records the codec into <out>/audio.wav; RECORD=1 takes the audio
    through the D-Bus display, for the tone source."""
    if enabled(v) and record_enabled(v):
        raise ValueError("SOUND and RECORD: one at a time (the wav backend has no input)")
    if enabled(v):
        v["AUDIO"] = "wav"
    if record_enabled(v):
        v["AUDIO"] = "dbus"


def wav_seconds(path):
    """Seconds of sound in a wav file the backend is still writing (44.1 kHz stereo 16-bit)."""
    try:
        return max(0, os.path.getsize(path) - WAV_HEADER) / (44100 * 4)
    except OSError:
        return 0.0


def shell(m, command, timeout=120):
    """Type a command, wait for the prompt after it and return what it printed. The space in front is
    for NetBSD's sh: it prints the prompt before its line editor has the tty, and the first character
    typed then can get lost ("c -c < /tmp/rec.u" on a busy host)."""
    m.send(" " + command + "\r")
    return m.expect(r"([\s\S]*?)" + PROMPT, timeout).group(1)


def play(m, v, guest, background=None):
    """Make the tone in the guest and play it; returns what the run measured (for check()).
    `background`: a command started with `&` just before the tone and waited for after it (load
    on another device while the codec plays; fb-display.py's X drawing)."""
    guest = v.get("SOUND_GUEST") or guest
    # past any prompt still unread: a marker the echo of its own command line doesn't match
    m.send("echo SOUND-''READY\r")
    m.expect(r"SOUND-READY", 60)
    m.expect(PROMPT, 60)
    out = shell(m, TONE_CMD.replace("nawk", AWK.get(guest, "nawk")) + "; wc -c < /tmp/tone.u", 300)
    size = re.search(r"^\s*(\d+)\s*$", out, re.M)
    if not size or int(size.group(1)) != BYTES:
        raise RuntimeError(f"the tone file is {size and size.group(1)} bytes, not {BYTES}: {out.strip()[-300:]}")
    player = v.get("SOUND_PLAYER") or ""
    if guest == "solaris":
        if not player:
            # the quotes keep the echo of the command line from matching
            have = "HAVE-AUDIOPLAY" in shell(m, "test -x /usr/bin/audioplay && echo HAVE-''AUDIOPLAY")
            player = "audioplay" if have else "cat"
        if player == "audioplay":
            out = shell(m, f"echo '{AU_HEADER}' > /tmp/tone.au; cat /tmp/tone.u >> /tmp/tone.au; wc -c < /tmp/tone.au")
            if not re.search(rf"^\s*{BYTES + 24}\s*$", out, re.M):
                raise RuntimeError(f"the .au file isn't {BYTES + 24} bytes: {out.strip()[-300:]}")
            command = f"/usr/bin/time audioplay -v {v.get('SOUND_VOLUME') or 100} /tmp/tone.au"
        else:
            command = CAT
    else:
        player = "cat"
        command = CAT_LINUX if guest == "linux" else CAT
    if background:
        m.send(f"{background} &\r")
        m.expect(PROMPT, 30)
        bg_t0 = time.time()
        time.sleep(1)  # running before the tone starts
    abort_mode = v.get("SOUND_ABORT") == "1"
    if abort_mode:
        if guest != "sunos":
            raise RuntimeError("SOUND_ABORT is for the SunOS guest")
        abort(m, v)
    rate_mode = bool(v.get("SOUND_RATE_S"))
    if rate_mode:
        if guest != "solaris" or player != "audioplay":
            raise RuntimeError("SOUND_RATE_S is for audioplay in a Solaris guest")
        play_rate(m, v)
    intr0 = interrupts(m, guest)
    wav = os.path.join(m.out, "audio.wav")
    before = wav_seconds(wav)
    skip = 0
    if (abort_mode or rate_mode) and os.path.exists(wav):
        # where the tone starts in the file, in whole frames (4 bytes)
        skip = WAV_HEADER + (max(0, os.path.getsize(wav) - WAV_HEADER) // 4) * 4
    m.snap(f"sound: tone made, playing with {player}")
    m.send(command)
    time.sleep(0.5)  # the echo of the command line, before the clock starts
    t0 = time.time()
    m.send("\r")
    printed = m.expect(r"([\s\S]*?)" + PROMPT, 120).group(1)
    host_s = time.time() - t0
    at_prompt = wav_seconds(wav) - before
    guest_s = real_seconds(printed)
    m.log(f"sound: {command!r} took {host_s:.2f} s on the host, guest time {guest_s}, "
          f"{at_prompt:.3f} s in the wav at the prompt")
    m.snap("sound: played")
    intr1 = interrupts(m, guest)
    intr = {k: n - intr0.get(k, 0) for k, n in intr1.items() if n - intr0.get(k, 0)}
    m.log(f"sound: interrupts while it played (vmstat -i): {intr}")
    m.metrics["sound_interrupts"] = intr
    if background:
        shell(m, "wait", 1800)
        bg_s = round(time.time() - bg_t0, 1)
        m.log(f"sound: the background command ran {bg_s} s (the tone started 1 s after it)")
        m.metrics["sound_background_s"] = bg_s
    played = {"guest": guest, "player": player, "command": command, "host_s": round(host_s, 2),
              "guest_s": guest_s, "wav_at_prompt_s": round(at_prompt, 3), "before_s": round(before, 3),
              "skip_bytes": skip}
    m.metrics.update({"sound_cmd_s": played["host_s"], "sound_guest_s": guest_s,
                      "sound_wav_at_prompt_s": played["wav_at_prompt_s"]})
    return played


# bytes a sample, and the encodings' names for Solaris's and NetBSD's audiorecord -e
ENCODINGS = {"ulaw": (1, "ulaw", "mulaw -P 8"), "alaw": (1, "alaw", "alaw -P 8"),
             "linear": (2, "linear", "slinear_be -P 16")}


def rec_cmd(guest, enc="ulaw", volume=None, port=None):
    """The command that records SECONDS of the device's input in encoding `enc` (and, on Solaris,
    at record gain `volume`, 0-100, from input `port`)."""
    width, sol, nb = ENCODINGS[enc]
    if volume is not None and guest != "solaris":
        raise ValueError(f"RECORD_VOLUME: {guest} records at the device's gain")
    if port is not None and guest != "solaris":
        raise ValueError(f"RECORD_PORT: {guest} records from the device's input")
    if guest in ("sunos", "linux"):
        if enc != "ulaw":
            raise ValueError(f"RECORD_ENCODING {enc}: {guest} records the device's default (ulaw) only")
        # Linux: 2.2's Sun audio API, read like SunOS's (no /usr/bin/time on every disk)
        return ("/usr/bin/time " if guest == "sunos" else "") + \
            f"dd if=/dev/audio of=/tmp/rec.u bs=32 count={BYTES // 32}"
    if guest == "solaris":
        flags = "" if enc == "ulaw" else f" -e {sol} -c 1 -s {RATE}"
        if volume is not None:
            flags += f" -v {int(volume)}"
        if port is not None:
            if port not in ("mic", "line"):
                raise ValueError(f"RECORD_PORT {port}: mic or line")
            flags += f" -p {port}"
        return f"/usr/bin/time audiorecord -t {SECONDS}{flags} /tmp/rec.au"
    # NetBSD's device records what it was last set to: the format is given
    return f"/usr/bin/time audiorecord -t {SECONDS} -e {nb} -s {RATE} -c 1 -F sun /tmp/rec.au"


REC_CMD = {g: rec_cmd(g) for g in ("sunos", "linux", "solaris", "netbsd")}
# guests that record into an .au file (its header cut off in the guest), and NetBSD's awk
AU_GUESTS = ("solaris", "netbsd")
AWK = {"netbsd": "awk", "linux": "awk"}
# NetBSD's audiorecord reads whole 32 KiB blocks: `-t 3` gives 32,768 bytes, the first 24,000 are measured
WHOLE_BLOCKS = ("netbsd",)
# u-law: bit 7 is the sign (set: positive); 0x7e, 0x7f, 0xfe and 0xff are about zero. Over the
# samples louder than that: the first and last offset, the sign changes, how many. od collapses
# repeated lines into `*`, so the offset comes from each line's own (octal) field. The program goes
# into a file a line at a time (the tty takes 256 characters a line).
# A-law: bit 7 is the sign as in u-law, the rest is XORed with 0x55: 0x55 and 0x54 (and 0xd5,
# 0xd4) are about zero. Linear: two bytes a sample, big-endian, signed; louder than +-64 counts, the
# offsets are in samples. The peak (g): u-law's loudest code (the lowest of its low 7 bits),
# linear's largest magnitude; not measured for A-law (-1). It is taken from 0.5 s (4000 samples) on:
# Solaris 2.6 starts capture and then sets audiorecord's -v, so on a busy host the first 10 ms or
# more are recorded at the device's gain.
REC_LOUD = {
    "ulaw": "if(b%128<126){q++;n=o+i-2;if(n>=4000&&(g<0||b%128<g))g=b%128;",
    "alaw": "m=b%128;if(m!=85&&m!=84){q++;n=o+i-2;",
    "linear": "n=o+i-2;if(n%2==0){h=b;continue};v=h*256+b;if(v>=32768)v-=65536;"
              "p=(v>=0);if(v>64||v<-64){q++;n=(n-1)/2;a=v;if(a<0)a=-a;if(n>=4000&&a>g)g=a;",
}


def rec_awk(enc="ulaw"):
    sign = "" if enc == "linear" else "p=(b>=128);"
    return [
        "BEGIN{f=-1;l=-1;c=0;q=0;s=-1;h=0;g=-1}",
        "$1==\"*\"{next}",
        "NF>1{o=0;for(k=1;k<=length($1);k++)o=o*8+substr($1,k,1);",
        "for(i=2;i<=NF;i++){x=$i;b=substr(x,1,1)*64+substr(x,2,1)*8+substr(x,3,1);",
        REC_LOUD[enc],
        f"if(f<0)f=n;l=n;{sign}if(s>=0&&p-s)c++;s=p}}}}}}",
        "END{print \"REC-\" \"RESULT\", f, l, c, q, g}",
    ]


REC_AWK = rec_awk()
REC_ANALYSE = "od -b /tmp/rec.u | nawk -f /tmp/rec.awk"


def peak_dbfs(enc, g):
    """The recorded tone's peak in dBFS from rec_awk's g, or None (A-law, nothing loud)."""
    if g is None or g < 0 or enc == "alaw":
        return None
    if enc == "ulaw":
        u = ~(0x80 | g) & 0xff  # the positive code with these low 7 bits, as G.711 decodes it
        g = (((u & 0x0f) << 3) + 0x84 << (u >> 4 & 7)) - 0x84
    return round(20 * math.log10(max(g, 1) / 32768), 1)


def au_header_size(text):
    """The header size of an .au file from `od -b -N 8` (bytes 4-7, big-endian), or None."""
    octets = []
    for line in text.splitlines():
        octets += [int(x, 8) for x in line.split()[1:] if re.fullmatch(r"[0-7]{3}", x)]
    if len(octets) < 8 or bytes(octets[:4]) != b".snd":
        return None
    return int.from_bytes(bytes(octets[4:8]), "big")


def record(m, v, guest):
    """RECORD=1: the tone into QEMU's input, 3 s recorded and measured in the guest; raises on a
    problem. Returns the measurements (also in m.metrics, record_*)."""
    import dbus_audio

    enc = v.get("RECORD_ENCODING") or "ulaw"
    width = ENCODINGS[enc][0]
    nbytes = BYTES * width
    m.send("echo RECORD-''READY\r")
    m.expect(r"RECORD-READY", 60)
    m.expect(PROMPT, 60)
    src = dbus_audio.ToneSource(m.dbus_display_client(), hz=FREQ).start()
    try:
        m.snap("record: tone source connected")
        t0 = time.time()
        printed = shell(m, rec_cmd(guest, enc, v.get("RECORD_VOLUME") or None,
                                   v.get("RECORD_PORT") or None), 120)
        host_s = time.time() - t0
    finally:
        src.stop()
    header = None
    if guest in AU_GUESTS:
        header = au_header_size(shell(m, "od -b -N 8 /tmp/rec.au"))
        if header is None:
            raise RuntimeError("record: /tmp/rec.au is not an .au file")
        shell(m, f"dd if=/tmp/rec.au of=/tmp/rec.u ibs={header} skip=1 obs=8192")
    if guest in WHOLE_BLOCKS:
        # the first SECONDS of it (dd reads whole blocks from a file)
        shell(m, f"dd if=/tmp/rec.u of=/tmp/rec3.u bs={RATE * width} count={SECONDS}; mv /tmp/rec3.u /tmp/rec.u")
    size = shell(m, "wc -c < /tmp/rec.u")
    shell(m, "rm -f /tmp/rec.awk")
    for line in rec_awk(enc):
        shell(m, f"echo '{line}' >> /tmp/rec.awk")
    out = shell(m, REC_ANALYSE.replace("nawk", AWK.get(guest, "nawk")), 600)
    m.snap("record: recorded and measured")
    real = re.search(r"real\s+([\d.:]+)|([\d.]+)\s+real", printed)
    guest_s = None
    if real:
        val = real.group(1) or real.group(2)
        guest_s = float(val.split(":")[-1]) + (60 * float(val.split(":")[0]) if ":" in val else 0)
    n = re.search(r"^\s*(\d+)\s*$", size, re.M)
    n = int(n.group(1)) if n else None
    res = re.search(r"REC-RESULT (-?\d+) (-?\d+) (\d+) (\d+) (-?\d+)", out)
    first, last, changes, loud, g = (int(x) for x in res.groups()) if res else (-1, -1, 0, 0, -1)
    span = (last - first + 1) / RATE if first >= 0 else 0.0
    hz = round(changes / 2 / span, 2) if span else None
    rec = {"encoding": enc, "bytes": n, "au_header": header, "tone_s": round(span, 3), "hz": hz, "start_s": round(first / RATE, 3) if first >= 0 else None,
           "loud": round(loud / (span * RATE), 3) if span else None, "peak_dbfs": peak_dbfs(enc, g),
           "guest_s": guest_s, "cmd_s": round(host_s, 2),
           "source": {k: src.stats.get(k) for k in ("reads", "bytes", "format", "registered")},
           "source_error": src.error}
    m.log(f"record: {rec}")
    m.metrics.update({f"record_{k}": val for k, val in rec.items()})
    reasons = []
    if src.error:
        reasons.append(f"the tone source: {src.error}")
    if n != nbytes:
        reasons.append(f"{n} bytes recorded, not {nbytes}")
    if v.get("RECORD_SILENT") == "1":
        if not res:
            reasons.append("the recording wasn't measured")
        elif loud:
            reasons.append(f"{loud} samples are louder than silence, over {span:.3f} s")
    else:
        reasons += tone_reasons(v, rec, span, hz)
    if reasons:
        raise RuntimeError("record: " + "; ".join(reasons))
    m.log("record: ok")
    return rec


def tone_reasons(v, rec, span, hz):
    """What is wrong with the recorded tone (record()): its length, frequency and level."""
    reasons = []
    if span < SECONDS - 0.5:
        reasons.append(f"the tone fills {span:.3f} s of the recording, not {SECONDS - 0.5} s or more")
    if hz is None or abs(hz - FREQ) > FREQ * 0.02:
        reasons.append(f"the recorded tone is {hz} Hz, not {FREQ}")
    if rec["loud"] is not None and rec["loud"] < 0.95:
        reasons.append(f"only {rec['loud']:.0%} of the tone's span is louder than silence")
    for key, low in (("RECORD_MIN_PEAK", True), ("RECORD_MAX_PEAK", False)):
        if v.get(key):
            bound, peak = float(v[key]), rec["peak_dbfs"]
            if peak is None or (peak < bound if low else peak > bound):
                reasons.append(f"the recorded tone peaks at {peak} dBFS, {'below' if low else 'above'} {bound}")
    return reasons


def record_after(m, v, guest):
    """RECORD=1 in a boot scenario before its power-off: record()'s result, or its error to raise
    after the power-off; None without RECORD."""
    if not record_enabled(v):
        return None
    try:
        return record(m, v, guest)
    except Exception as e:  # noqa: BLE001 - the run fails on it after the power-off
        return e


def real_seconds(printed):
    """The `real` time of `/usr/bin/time` in what a command printed, in seconds, or None."""
    real = re.search(r"real\s+([\d.:]+)|([\d.]+)\s+real", printed)
    if not real:
        return None
    val = real.group(1) or real.group(2)
    return float(val.split(":")[-1]) + (60 * float(val.split(":")[0]) if ":" in val else 0)


def au_header(size):
    """The .au header for `size` bytes of 8 kHz u-law mono, as an argument for Solaris's `echo`."""
    data = b".snd" + b"".join(n.to_bytes(4, "big") for n in (24, size, 1, RATE, 1))
    return "".join(f"\\0{b:03o}" for b in data) + r"\c"


def play_rate(m, v):
    """SOUND_RATE_S: the tone's file played that long, its length against the guest's `time`; raises
    below SOUND_RATE_MIN. What the driver answers late, and the time to open and drain, count."""
    copies = max(1, round(float(v["SOUND_RATE_S"]) / SECONDS))
    seconds = copies * SECONDS
    shell(m, f"echo '{au_header(copies * BYTES)}' > /tmp/long.au")
    shell(m, f"i=0; while [ $i -lt {copies} ]; do cat /tmp/tone.u; i=`expr $i + 1`; done >> /tmp/long.au")
    out = shell(m, "wc -c < /tmp/long.au")
    if not re.search(rf"^\s*{copies * BYTES + 24}\s*$", out, re.M):
        raise RuntimeError(f"the long .au file isn't {copies * BYTES + 24} bytes: {out.strip()[-300:]}")
    shell(m, "nawk 'BEGIN{for(i=0;i<4000;i++)printf \"%c\",255}' > /tmp/quiet.u")
    m.snap(f"sound: playing {seconds} s for the rate")
    took = real_seconds(shell(m, "/usr/bin/time audioplay -v 100 /tmp/long.au", 4 * seconds + 60))
    if not took:
        raise RuntimeError("the guest's `time` printed no real time")
    pct = round(100 * seconds / took, 1)
    m.log(f"sound: {seconds} s of sound played in {took} s, {pct}% of the rate")
    m.metrics.update(sound_rate_pct=pct, sound_rate_played_s=took)
    if pct < float(v.get("SOUND_RATE_MIN") or 90):
        raise RuntimeError(f"sound: {seconds} s of sound took {took} s, {pct}% of the rate")
    shell(m, "cat /tmp/quiet.u > /dev/audio")
    time.sleep(0.5)


def abort(m, v):
    """SOUND_ABORT=1: a play interrupted with Ctrl-C (SunOS's close drains, a signal aborts), then
    half a second of u-law silence (0xff). The `wav` backend writes through stdio, so the file's size
    lags what was played by up to a buffer (4 KiB, 23 ms); with the silence after the interrupted
    play, the tone's part of the file starts in it, not in the interrupted play's last samples."""
    shell(m, "cat /tmp/tone.u /tmp/tone.u /tmp/tone.u /tmp/tone.u > /tmp/long.u; "
             "nawk 'BEGIN{for(i=0;i<4000;i++)printf \"%c\",255}' > /tmp/quiet.u")
    m.snap("sound: interrupting a long play")
    m.send("cat /tmp/long.u > /dev/audio\r")
    time.sleep(float(v.get("SOUND_ABORT_S") or 2))
    t0 = time.time()
    m.send("\x03")
    m.expect(PROMPT, 20)
    s = round(time.time() - t0, 2)
    m.log(f"sound: the prompt came back {s} s after Ctrl-C")
    m.metrics["sound_abort_prompt_s"] = s
    shell(m, "cat /tmp/quiet.u > /dev/audio")
    time.sleep(0.5)  # the voice plays out what was taken and goes off: nothing more in the wav


def wav_from(path, offset, out):
    """A copy of the wav file `path` with the samples from byte `offset` on (the header's sizes
    are 0 anyway); returns `out`."""
    with open(path, "rb") as f:
        data = f.read()
    with open(out, "wb") as f:
        f.write(data[:WAV_HEADER] + data[offset:])
    return out


def interrupts(m, guest=None):
    """The guest's interrupt counts per device (`vmstat -i`: SunOS 4 and Solaris 2.x), {} without
    (Linux)."""
    if guest == "linux":
        return {}
    out = shell(m, "vmstat -i")
    return {d: int(n) for d, n in re.findall(r"^\s*(\w+)\s+(\d+)\s+\d+\s*$", out, re.M) if d.lower() != "total"}


def end_reasons(played, duration_s, late):
    """What is wrong with when the play command ended, as a list. The host's time also has the
    serial console and the prompt in it, up to 0.6 s on a busy runner, so the guest's own `time`
    decides when there is one; the host's may be HOST_SLACK_S more (a guest clock that stood still,
    or a prompt that never came back in time)."""
    host, guest = played["host_s"], played.get("guest_s")
    if host < duration_s - 0.1:
        return [f"the command ended after {host} s, before the {duration_s} s of sound"]
    if guest is None:
        return [f"the command ended {host - duration_s:.2f} s after the sound"] if host > duration_s + late else []
    if guest > duration_s + late:
        return [f"the command ended {guest - duration_s:.2f} s after the sound (the guest's time)"]
    if host > duration_s + late + HOST_SLACK_S:
        return [f"the command ended {host - duration_s:.2f} s after the sound (the host's time)"]
    return []


def check(m, v, played):
    """After the guest has powered off: measure audio.wav and fail the run on a problem."""
    wav = os.path.join(m.out, "audio.wav")
    if not os.path.exists(wav):
        raise RuntimeError("SOUND=1 but no audio.wav")
    if played.get("skip_bytes"):
        # SOUND_ABORT, SOUND_RATE_S: an earlier play is in the file before the tone
        wav = wav_from(wav, played["skip_bytes"], os.path.join(m.out, "audio-tone.wav"))
    r = wavcheck.square_wave(wav, FREQ)
    key = "solaris-cat" if played["guest"] == "solaris" and played["player"] == "cat" else played["guest"]
    min_peak = float(v.get("SOUND_MIN_PEAK") or MIN_PEAK[key])
    half_tol = float(v.get("SOUND_HALF_TOL") or wavcheck.SQ_HALF_TOL)
    ok, reasons = wavcheck.square_check(r, SECONDS, min_peak, half_tol=half_tol)
    max_peak = v.get("SOUND_MAX_PEAK")
    if max_peak and r.get("wave") and r["wave"]["peak_dbfs"] > float(max_peak):
        reasons.append(f"the tone peaks at {r['wave']['peak_dbfs']} dBFS, above {max_peak}")
    late = float(v.get("SOUND_LATE_S") or 1.5)
    w = r.get("wave") or {}
    if w:
        reasons += end_reasons(played, w["duration_s"], late)
        if played["wav_at_prompt_s"] < w["duration_s"] - 0.1:
            reasons.append(f"only {played['wav_at_prompt_s']} s of sound in the file at the prompt")
    m.metrics.update({"sound_seconds": w.get("duration_s"), "sound_hz": w.get("freq_hz"),
                      "sound_half": f"{w.get('half_min')}-{w.get('half_max')}" if w else None,
                      "sound_gap_ms": w.get("max_gap_ms"), "sound_peak_dbfs": w.get("peak_dbfs"),
                      "sound_low_end_ms": w.get("low_end_ms"),
                      "sound_bursts": len(r["bursts"])})
    m.log(f"sound: {wav}: {r['channels']} channel(s) at {r['rate']} Hz, bursts {r['bursts']}, wave {w}")
    if reasons:
        raise RuntimeError("sound: " + "; ".join(reasons))
    m.log("sound: ok")
