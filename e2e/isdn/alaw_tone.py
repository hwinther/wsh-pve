#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
"""Find a tone in the A-law octets of an ISDN speech call.

A voice call's B channel carries A-law octets (G.711, 8000 a second). This tool decodes them
and measures the tone in them: its frequency (from the zero crossings), its level (dBFS of a
sine with that RMS) and how much of the stream it fills. The lab sends a known tone on a
voice call to cc-echo.py and checks what comes back, so "the echo works" is a number, not
something heard.

Inputs:

- raw A-law octets (`--raw`): cc-echo.py's `--dump-dir` files (the RTP payload of a PCMA call,
  the octets as the guest sent them), or any capture;
- the output of SunISDN's `isdns -s voice -f <file>` (`--isdns`): it sends the file in blocks
  and prints each block it reads back as "[isdns] received: <octets>". printf stops at a NUL
  octet and a newline ends the line, so the tone must have neither (a 1 kHz tone at -6 dBFS
  has neither; the idle line's 0xff is fine).

The idle line (0xff), and any other run of 8 or more equal octets (the exchange's fill when its
jitter buffer runs dry), is not part of the tone. Exit status 1 when --hz or --dbfs is given and
the tone is off by more than --tolerance (percent of the frequency, dB of the level), or when
there is no tone.

    alaw_tone.py --raw call-3.raw --hz 1000
    alaw_tone.py --isdns v.out --hz 1000 --dbfs -6
    alaw_tone.py --make t1k.al --hz 1000 --dbfs -6 --seconds 2     # the tone to send

Only the Python standard library.
"""

import argparse
import math
import sys

RATE = 8000
FLAT = 8            # this many equal octets in a row are not a tone

_SEG_END = (0x1F, 0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF)


def alaw_encode(sample):
    """A 16-bit linear sample to its A-law octet (G.711, as Sun's g711.c)."""
    v = int(sample) >> 3
    if v >= 0:
        mask = 0xD5
    else:
        mask = 0x55
        v = -v - 1
    seg = 0
    while seg < 8 and v > _SEG_END[seg]:
        seg += 1
    if seg >= 8:
        return 0x7F ^ mask
    a = seg << 4
    a |= ((v >> 1) if seg < 2 else (v >> seg)) & 0x0F
    return a ^ mask


def alaw_decode(octet):
    """An A-law octet to a 16-bit linear sample."""
    a = octet ^ 0x55
    t = (a & 0x0F) << 4
    seg = (a & 0x70) >> 4
    if seg == 0:
        t += 8
    elif seg == 1:
        t += 0x108
    else:
        t = (t + 0x108) << (seg - 1)
    return t if a & 0x80 else -t


def make_tone(hz, dbfs, seconds):
    """A sine of `hz` at `dbfs` (peak), as A-law octets."""
    amp = 32768 * 10 ** (dbfs / 20)
    n = int(seconds * RATE)
    return bytes(alaw_encode(amp * math.sin(2 * math.pi * hz * i / RATE)) for i in range(n))


def isdns_received(raw):
    """The octets of each "[isdns] received: " line of isdns's output, in order."""
    blocks = []
    key = b"[isdns] received: "
    pos = raw.find(key)
    while pos >= 0:
        start = pos + len(key)
        end = raw.find(b"\n", start)
        if end < 0:
            end = len(raw)
        block = raw[start:end]
        if block.endswith(b"\r"):
            block = block[:-1]
        blocks.append(block)
        pos = raw.find(key, end)
    return blocks


def measure(octets, flat=FLAT):
    """The tone in the octets, flat stretches left out: a dict, or None if there is none.

    A flat stretch is `flat` or more equal octets in a row: the idle line (0xff) or the
    exchange's fill while its jitter buffer runs dry. A tone of a few hundred Hz and more
    never holds an octet that long.

    frequency: zero crossings of what is left; level: dBFS of a sine with its RMS;
    octets: how many are left; idle: how many were flat; first: the index of the first
    octet that is not."""
    runs, run, first, idle = [], [], None, 0
    i = 0
    while i < len(octets):
        j = i
        while j < len(octets) and octets[j] == octets[i]:
            j += 1
        if j - i >= flat:
            idle += j - i
            if run:
                runs.append(run)
                run = []
        else:
            if first is None:
                first = i
            run.extend(alaw_decode(o) for o in octets[i:j])
        i = j
    if run:
        runs.append(run)
    samples = sum(len(r) for r in runs)
    if samples < RATE // 100:       # less than 10 ms: no tone
        return None
    crossings, power = 0, 0.0
    for r in runs:
        mean = sum(r) / len(r)
        prev = None
        for s in r:
            s -= mean
            power += s * s
            sign = s >= 0
            if prev is not None and sign != prev:
                crossings += 1
            prev = sign
    rms = math.sqrt(power / samples)
    level = 20 * math.log10(rms * math.sqrt(2) / 32768) if rms else -math.inf
    return {
        "frequency": crossings / 2 / (samples / RATE),
        "level": level,
        "octets": samples,
        "idle": idle,
        "first": first,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--raw", help="a file of A-law octets")
    src.add_argument("--isdns", help="the output of isdns -s voice")
    src.add_argument("--make", help="write a tone (--hz, --dbfs, --seconds) to this file")
    ap.add_argument("--hz", type=float, help="the tone's expected frequency")
    ap.add_argument("--dbfs", type=float, help="the tone's expected level (peak dBFS)")
    ap.add_argument("--seconds", type=float, default=2.0, help="--make: length (default 2 s)")
    ap.add_argument("--tolerance", type=float, default=2.0,
                    help="percent of the frequency, and dB of the level (default 2)")
    args = ap.parse_args(argv)

    if args.make:
        if args.hz is None:
            ap.error("--make needs --hz")
        with open(args.make, "wb") as f:
            f.write(make_tone(args.hz, -6.0 if args.dbfs is None else args.dbfs, args.seconds))
        return 0

    with open(args.raw or args.isdns, "rb") as f:
        raw = f.read()
    if args.isdns:
        blocks = isdns_received(raw)
        octets = b"".join(blocks)
        tone_blocks = [i for i, b in enumerate(blocks) if measure(b, FLAT)]
        where = (f"{len(blocks)} blocks read back, the tone in {len(tone_blocks)}"
                 + (f", from block {tone_blocks[0]}" if tone_blocks else ""))
    else:
        octets = raw
        where = f"{len(octets)} octets"
    m = measure(octets)
    if m is None:
        print(f"no tone: {where}, {len(octets)} octets, all idle or flat")
        return 1
    print(f"tone {m['frequency']:.1f} Hz, {m['level']:.1f} dBFS, {m['octets']} octets "
          f"({m['octets'] / RATE:.2f} s) and {m['idle']} idle or flat; {where}")
    ok = True
    if args.hz is not None and abs(m["frequency"] - args.hz) > args.hz * args.tolerance / 100:
        print(f"frequency off: {m['frequency']:.1f} Hz, not {args.hz:g} Hz")
        ok = False
    if args.dbfs is not None and abs(m["level"] - args.dbfs) > args.tolerance:
        print(f"level off: {m['level']:.1f} dBFS, not {args.dbfs:g} dBFS")
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
