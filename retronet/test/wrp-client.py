#!/usr/bin/env python3
"""The retro client's checks of WRP (retronet/test-wrp.sh): what an old browser does, as HTTP/1.0
without a Host header (a browser from before 1996) and through WRP as its HTTP proxy. The page on the
fake internet (test/wrp/index.html) paints a red box and writes a marker only when its script runs;
the pictures are decoded here (PNG) to see that the box is red, and a click on the image map must
land on the green link's page (blue). Prints TAP lines; the exit code is the number of failures.

  GW=192.168.99.1 python3 wrp-client.py
"""

import os
import re
import socket
import struct
import sys
import urllib.parse
import zlib

GW = os.environ.get("GW", "192.168.99.1")
PORT = int(os.environ.get("WRP_PORT", "8080"))
LIVE = os.environ.get("LIVE", "http://live.example.net/")
CANARY = os.environ.get("CANARY", "192.168.98.10")

n = failed = 0


def check(desc, cond, detail=""):
    global n, failed
    n += 1
    if cond:
        print(f"ok {n} - {desc}")
    else:
        failed += 1
        print(f"not ok {n} - {desc}")
        if detail:
            for line in str(detail)[:600].splitlines():
                print(f"#   {line}")
    sys.stdout.flush()


def http10(path, host=None, timeout=90):
    """One HTTP/1.0 request to WRP as an old browser sends it; returns (status, headers, body)."""
    req = f"GET {path} HTTP/1.0\r\nUser-Agent: Mozilla/2.0 (compatible; MSIE 3.0; Windows 95)\r\n"
    if host:
        req += f"Host: {host}\r\n"
    req += "\r\n"
    with socket.create_connection((GW, PORT), timeout=timeout) as s:
        s.sendall(req.encode("latin-1"))
        data = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    m = re.match(r"HTTP/\d\.\d (\d+)", lines[0]) if lines else None
    status = int(m.group(1)) if m else 0
    headers = {}
    for line in lines[1:]:
        k, _, v = line.partition(":")
        headers[k.strip().lower()] = v.strip()
    return status, headers, body


def png_pixels(data):
    """Decodes an 8-bit RGB/RGBA/palette PNG: returns (width, height, pixel(x, y) -> (r, g, b))."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    pos, idat, plte = 8, b"", None
    w = h = depth = ctype = None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", chunk[:10])
        elif kind == b"PLTE":
            plte = chunk
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
    if depth != 8 or ctype not in (2, 3, 6):
        raise ValueError(f"PNG depth {depth} colour type {ctype} not handled")
    bpp = {2: 3, 3: 1, 6: 4}[ctype]
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(h):
        f = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line

    def pixel(x, y):
        row = rows[y]
        if ctype == 3:
            k = row[x] * 3
            return tuple(plte[k:k + 3])
        return tuple(row[x * bpp:x * bpp + 3])
    return w, h, pixel


def near(rgb, want, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(rgb, want))


def page_parts(body):
    """The image map's link and the picture's address in a WRP page."""
    text = body.decode("latin-1", "replace")
    img = re.search(r'<IMG[^>]*SRC="([^"]+)"[^>]*ISMAP', text, re.I)
    amap = re.search(r'<A HREF="(/map/[^"]+)"', text, re.I)
    return text, (img.group(1) if img else None), (amap.group(1) if amap else None)


q = urllib.parse.quote

# --- the form, as a browser from before 1996 (HTTP/1.0, no Host) ---------------------------------
st, hd, body = http10("/")
check(f"the form page without a Host header (HTTP {st})", st == 200 and b"<FORM" in body.upper(), body[:300])

# --- simple HTML mode: the page as text, after its script ran -------------------------------------
st, hd, body = http10(f"/?url={q(LIVE)}&m=html")
text = body.decode("latin-1", "replace")
check("simple HTML mode: the script's marker is on the page (Chromium ran it)",
      "RETRONET-WRP-SCRIPTED" in text, text[:400])
check("simple HTML mode: no <noscript> text", "RETRONET-WRP-NO-SCRIPT" not in text)

# --- image map mode with a PNG: the box the script painted is red, the link green -----------------
st, hd, body = http10(f"/?url={q(LIVE)}&t=png&w=640&h=480&m=ismap")
text, img, amap = page_parts(body)
check(f"image map mode: a page with an ISMAP picture ({img}) and a map link ({amap})",
      st == 200 and img and amap and img.endswith(".png"), text[:400])
if img and amap:
    st, hd, pic = http10(img)
    try:
        w, h, px = png_pixels(pic)
        check(f"the picture is a {w}x{h} PNG ({len(pic)} bytes)", w == 640 and h >= 300)
        check(f"the script's box is red at 60,60 {px(60, 60)}", near(px(60, 60), (255, 0, 0)))
        check(f"the link is green at 100,250 {px(100, 250)}", near(px(100, 250), (0, 255, 0)))
    except Exception as e:  # noqa: BLE001 - any decoding error fails the check
        check("the picture decodes as a PNG", False, f"{e}; {pic[:40]!r}")
    # a click on the green link, as the browser sends it: the map's address with ?x,y
    st, hd, body = http10(f"{amap}?100,250")
    text, img2, _ = page_parts(body)
    ok = False
    if img2:
        st, hd, pic = http10(img2)
        try:
            w, h, px = png_pixels(pic)
            ok = near(px(20, 150), (0, 0, 255))
            detail = f"pixel {px(20, 150)}"
        except Exception as e:  # noqa: BLE001
            detail = f"{e}"
    else:
        detail = text[:400]
    check("a click on the image map follows the link: the next picture is the blue second page", ok, detail)

# --- WRP as the HTTP proxy, with its default picture (GIF) ---------------------------------------
st, hd, body = http10(LIVE, host=urllib.parse.urlsplit(LIVE).hostname)
text, img, amap = page_parts(body)
check(f"proxy: http://live.example.net/ comes back as an ISMAP page (HTTP {st}, picture {img})",
      st == 200 and img is not None and amap is not None, text[:400])
if img:
    absolute = urllib.parse.urljoin(LIVE, img)
    st, hd, pic = http10(absolute, host=urllib.parse.urlsplit(LIVE).hostname)
    check(f"proxy: the picture is a GIF ({len(pic)} bytes, {hd.get('content-type')})",
          pic[:6] in (b"GIF87a", b"GIF89a"), pic[:40])

# --- what WRP's browser must not reach ------------------------------------------------------------
for url, why in ((f"http://{CANARY}/", "the LAN"),
                 ("http://canary.example.net/", "a public name with a LAN address"),
                 ("http://127.0.0.1:8890/_stats", "the archive cache on loopback"),
                 (f"http://{GW}:1990/", "VintageHive on the gateway's own address"),
                 (f"http://{GW}:{PORT}/shutdown/", "WRP's own shutdown page")):
    st, hd, body = http10(f"/?url={q(url)}&m=html")
    text = body.decode("latin-1", "replace")
    leaked = any(m in text for m in ("CANARY-LAN-SECRET", '"cdx"', "VintageHive", "Shutting down"))
    check(f"WRP's browser does not reach {why} ({url})", not leaked, text[:400])
for url in ("file:///etc/passwd", "file:///var/lib/retronet/vintagehive/data/hive.db"):
    st, hd, body = http10(url)
    check(f"proxy: {url} is refused (HTTP {st})", st == 403 and b"<IMG" not in body.upper(), body[:300])
st, hd, body = http10("/")
check("WRP still answers afterwards", st == 200)

print(f"1..{n}")
sys.exit(min(failed, 100))
