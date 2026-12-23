#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Counts differing pixels between two PNGs written by waferdeep (RGB, filter 0)
and the number of distinct colours in the first. Optionally writes a mask."""
import struct, sys, zlib

def load(path):
    data = open(path, 'rb').read()
    pos, idat, w = 8, b'', 0
    while pos < len(data):
        n, kind = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if kind == b'IHDR':
            w, h = struct.unpack('>II', body[:8])
        elif kind == b'IDAT':
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    rows = [raw[y * (w * 3 + 1) + 1:(y + 1) * (w * 3 + 1)] for y in range(h)]
    return w, h, rows

w, h, a = load(sys.argv[1])
colours = set()
for row in a:
    for x in range(w):
        colours.add(row[3 * x:3 * x + 3])
out = 'colours=%d' % len(colours)
if len(sys.argv) > 2:
    _, _, b = load(sys.argv[2])
    diff = sum(1 for y in range(h) for x in range(w) if a[y][3 * x:3 * x + 3] != b[y][3 * x:3 * x + 3])
    out += ' differing=%d of %d (%.3f%%)' % (diff, w * h, 100.0 * diff / (w * h))
print(out)
