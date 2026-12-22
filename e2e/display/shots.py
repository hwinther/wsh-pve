"""Pictures of the x86 display matrix (display_matrix.py): QEMU's screendump files (PPM), the bars
the guests draw, and the comparison of a screendump with a VNC frame.

A picture is (width, height, pixels): pixels are bytes, 3 per pixel (R, G, B), row by row.
"""

# What both guests draw (disptest.asm, kmstest.c): 16 vertical bars of equal width, left to right
# in the 16 CGA colours (the default palette's first 16 entries)
CGA = [
    (0x00, 0x00, 0x00), (0x00, 0x00, 0xAA), (0x00, 0xAA, 0x00), (0x00, 0xAA, 0xAA),
    (0xAA, 0x00, 0x00), (0xAA, 0x00, 0xAA), (0xAA, 0x55, 0x00), (0xAA, 0xAA, 0xAA),
    (0x55, 0x55, 0x55), (0x55, 0x55, 0xFF), (0x55, 0xFF, 0x55), (0x55, 0xFF, 0xFF),
    (0xFF, 0x55, 0x55), (0xFF, 0x55, 0xFF), (0xFF, 0xFF, 0x55), (0xFF, 0xFF, 0xFF),
]
# How far a colour may be off per channel: the VGA DAC has 6 bits (0xAA is 42, shown as 0xA8 or 0xAA),
# 5:6:5 has 5 bits for red and blue (0xAA is 21, shown as 0xAD)
TOLERANCE = 12


def read_ppm(path):
    """A binary PPM (P6, maxval 255), as QEMU's screendump writes it."""
    with open(path, "rb") as f:
        data = f.read()
    return parse_ppm(data)


def parse_ppm(data):
    fields, pos = [], 0
    while len(fields) < 4:
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        fields.append(data[start:pos])
    if fields[0] != b"P6":
        raise ValueError(f"not a binary PPM: {fields[0]!r}")
    w, h, maxval = int(fields[1]), int(fields[2]), int(fields[3])
    if maxval != 255:
        raise ValueError(f"PPM maxval {maxval}, not 255")
    pos += 1  # the one whitespace after maxval
    pixels = data[pos:pos + w * h * 3]
    if len(pixels) != w * h * 3:
        raise ValueError(f"PPM {w}x{h}: {len(pixels)} bytes of pixels, not {w * h * 3}")
    return w, h, pixels


def pixel(pic, x, y):
    w, _, px = pic
    i = (y * w + x) * 3
    return tuple(px[i:i + 3])


def close(a, b, tol=TOLERANCE):
    return all(abs(p - q) <= tol for p, q in zip(a, b))


def check_bars(pic, rows=None, width=None):
    """Problems (a list of strings, empty when right) with the 16 bars in `pic`: each bar's colour
    is sampled in the middle of the bar, in the middle of `rows` (a (first, last) range of lines that
    hold the bars; default all of them). `width` is the width the bars span (default the picture's:
    a guest that draws in bars of width / 16 leaves the rest of a width not divisible by 16 alone)."""
    w, h, _ = pic
    first, last = rows if rows else (0, h - 1)
    if last >= h or first > last:
        return [f"bars in lines {first}-{last} of a {w}x{h} picture"]
    y = (first + last) // 2
    bw = (width or w) // 16
    problems = []
    for i, want in enumerate(CGA):
        got = pixel(pic, i * bw + bw // 2, y)
        if not close(got, want):
            problems.append(f"bar {i} at ({i * bw + bw // 2},{y}) is #{bytes(got).hex()}, not #{bytes(want).hex()}")
    if len(problems) > 4:
        problems = problems[:4] + [f"... {len(problems) - 4} more bars"]
    return problems


def compare(a, b, tol=0):
    """How two pictures differ: None when they are the same size and every pixel is within tol,
    else a dict with the sizes and the number of pixels that differ."""
    (aw, ah, ap), (bw, bh, bp) = a, b
    if (aw, ah) != (bw, bh):
        return {"size": f"{aw}x{ah} vs {bw}x{bh}"}
    diff = 0
    if ap != bp:
        for i in range(0, len(ap), 3):
            if any(abs(ap[i + k] - bp[i + k]) > tol for k in range(3)):
                diff += 1
    return None if diff == 0 else {"pixels": diff, "of": aw * ah}


def write_ppm(path, pic):
    w, h, px = pic
    with open(path, "wb") as f:
        f.write(b"P6\n%d %d\n255\n" % (w, h))
        f.write(px)


def crop(pic, x, y, w, h):
    """The part of `pic` at (x, y), w x h."""
    pw, _, px = pic
    return w, h, b"".join(px[((y + r) * pw + x) * 3:((y + r) * pw + x + w) * 3] for r in range(h))
