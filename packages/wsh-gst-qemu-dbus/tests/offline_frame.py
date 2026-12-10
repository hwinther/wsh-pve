#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Whether a raw RGB frame (video/x-raw,format=RGB from qemudbussrc, as test.sh's reconnect
pipeline writes them with multifilesink) is qemudbussrc's offline picture. test.sh runs it.

usage: offline_frame.py dark FRAME SIZE      the dark offline picture of SIZE bytes (before any
                                             picture): red text, everything else black or the
                                             band's near black
       offline_frame.py dimmed FRAME BEFORE  the offline picture made from BEFORE, the frame
                                             before it: the same size, red text, and most pixels
                                             BEFORE's dimmed to 90/256
       offline_frame.py not FRAME            not an offline picture (no red text)

Prints what it found; exit 0 when FRAME is what was asked, 1 when not.
"""
import sys

# qemudbusoffline.c: the text's colour, and how much the picture is dimmed
TEXT = (0xFF, 0x20, 0x20)
DIM = 90


def pixels(path):
    with open(path, "rb") as f:
        data = f.read()
    return data


def red_count(data):
    r, g, b = TEXT
    return sum(1 for i in range(0, len(data) - 2, 3)
               if data[i] == r and data[i + 1] == g and data[i + 2] == b)


def main(argv):
    if len(argv) < 3 or argv[1] not in ("dark", "dimmed", "not"):
        print(__doc__, file=sys.stderr)
        return 2
    mode, frame = argv[1], pixels(argv[2])
    red = red_count(frame)
    if mode == "not":
        print(f"{argv[2]}: {len(frame)} bytes, {red} text-red pixels")
        return 0 if red == 0 else 1
    if mode == "dark":
        size = int(argv[3])
        bright = sum(1 for i in range(0, len(frame) - 2, 3)
                     if max(frame[i:i + 3]) > 8 and tuple(frame[i:i + 3]) != TEXT)
        print(f"{argv[2]}: {len(frame)} bytes (want {size}), {red} text-red pixels, {bright} others"
              " not dark")
        return 0 if len(frame) == size and red >= 100 and bright == 0 else 1
    before = pixels(argv[3])
    if len(before) != len(frame):
        print(f"{argv[2]}: {len(frame)} bytes, the frame before it {len(before)}")
        return 1
    n = len(frame) // 3
    dimmed = sum(1 for i in range(0, n * 3, 3)
                 if all(abs(frame[i + c] - (before[i + c] * DIM >> 8)) <= 1 for c in range(3)))
    print(f"{argv[2]}: {len(frame)} bytes, {red} text-red pixels, {dimmed}/{n} pixels the frame"
          " before dimmed")
    # the band behind the text is darker still: most of the picture, not all
    return 0 if red >= 100 and dimmed >= n * 6 // 10 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
