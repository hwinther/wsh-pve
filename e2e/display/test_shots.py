"""Unit tests of the display matrix's picture checks (shots.py), its VNC client (rfb.py, against a
small fake server) and its reading of the guests' phase lines (display_matrix.py).

    python3 -m unittest -v test_shots.py
"""
import os
import socket
import struct
import tempfile
import threading
import unittest

import display_matrix
import rfb
import shots


def bars(w, h, rows=None, colours=shots.CGA):
    """A picture with the 16 bars in `rows` lines (default all) and grey below."""
    px = bytearray()
    for y in range(h):
        for x in range(w):
            if rows is None or y < rows:
                px += bytes(colours[min(15, x // (w // 16))])
            else:
                px += b"\x80\x80\x80"
    return w, h, bytes(px)


class PPM(unittest.TestCase):
    def test_round_trip(self):
        pic = bars(64, 4)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.ppm")
            shots.write_ppm(path, pic)
            self.assertEqual(shots.read_ppm(path), pic)

    def test_comment_and_errors(self):
        self.assertEqual(shots.parse_ppm(b"P6\n# QEMU\n1 1\n255\n\x01\x02\x03"), (1, 1, b"\x01\x02\x03"))
        with self.assertRaises(ValueError):
            shots.parse_ppm(b"P5\n1 1\n255\n\x00")
        with self.assertRaises(ValueError):
            shots.parse_ppm(b"P6\n2 1\n255\n\x00\x00\x00")


class Bars(unittest.TestCase):
    def test_right(self):
        self.assertEqual(shots.check_bars(bars(320, 200)), [])

    def test_dac_and_565_rounding(self):
        # 6-bit DAC (0xAA shown as 0xA8) and 5:6:5 (0xAA shown as 0xAD) are within the tolerance
        dac = [tuple(c - 2 if c == 0xAA else c for c in rgb) for rgb in shots.CGA]
        self.assertEqual(shots.check_bars(bars(640, 8, colours=dac)), [])
        c565 = [tuple(c + 3 if c == 0xAA else c for c in rgb) for rgb in shots.CGA]
        self.assertEqual(shots.check_bars(bars(640, 8, colours=c565)), [])

    def test_wrong_colours(self):
        swapped = [(b, g, r) for r, g, b in shots.CGA]
        self.assertTrue(shots.check_bars(bars(320, 4, colours=swapped)))

    def test_rows(self):
        pic = bars(640, 480, rows=102)
        self.assertEqual(shots.check_bars(pic, rows=(0, 101)), [])
        self.assertTrue(shots.check_bars(pic))
        self.assertTrue(shots.check_bars(pic, rows=(0, 480)))

    def test_compare(self):
        a = bars(32, 2)
        self.assertIsNone(shots.compare(a, a))
        b = (32, 2, b"\xff\xff\xff" + a[2][3:])
        self.assertEqual(shots.compare(a, b), {"pixels": 1, "of": 64})
        self.assertIn("size", shots.compare(a, bars(16, 2)))


class FakeVNC:
    """A VNC server for one client: ServerInit at 4x2, then for each update request a DesktopSize
    to the next size (if any) followed by the whole picture in two Raw rectangles."""

    def __init__(self, path, sizes):
        self.path, self.sizes = path, list(sizes)
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(path)
        self.srv.listen(1)
        self.t = threading.Thread(target=self.serve, daemon=True)
        self.t.start()

    def serve(self):
        c, _ = self.srv.accept()
        f = c.makefile("rwb")
        f.write(b"RFB 003.008\n"); f.flush()
        f.read(12)
        f.write(b"\x01\x01"); f.flush()
        f.read(1)
        f.write(struct.pack(">I", 0)); f.flush()
        f.read(1)
        w, h = 4, 2
        f.write(struct.pack(">HH", w, h) + bytes(16) + struct.pack(">I", 4) + b"fake"); f.flush()
        f.read(20)  # SetPixelFormat
        n = struct.unpack(">BxH", f.read(4))[1]
        f.read(4 * n)
        while True:
            req = f.read(10)
            if len(req) < 10:
                break
            if self.sizes:
                w, h = self.sizes.pop(0)
                f.write(struct.pack(">BxH", 0, 1) + struct.pack(">HHHHi", 0, 0, w, h, rfb.DESKTOP_SIZE)); f.flush()
                f.read(10)  # the client asks again for the new size
            # two rectangles: the top line red, the rest blue (BGRX, little endian)
            top = b"\x00\x00\xff\x00" * w
            rest = b"\xff\x00\x00\x00" * w * (h - 1)
            f.write(struct.pack(">BxH", 0, 2) + struct.pack(">HHHHi", 0, 0, w, 1, 0) + top
                    + struct.pack(">HHHHi", 0, 1, w, h - 1, 0) + rest)
            f.flush()
        c.close()


class VNCAuth(unittest.TestCase):
    def test_des(self):
        # FIPS 81 / the classic DES test vector
        self.assertEqual(rfb.des_encrypt(bytes.fromhex("0123456789ABCDEF"), bytes.fromhex("4E6F772069732074")).hex(),
                         "3fa40e8a984d4815")

    def test_response_uses_eight_characters(self):
        challenge = bytes(range(16))
        self.assertEqual(rfb.vnc_auth_response("abcdefgh:rest-of-ticket", challenge),
                         rfb.vnc_auth_response("abcdefgh", challenge))
        self.assertNotEqual(rfb.vnc_auth_response("abcdefgx", challenge), rfb.vnc_auth_response("abcdefgh", challenge))


class Crop(unittest.TestCase):
    def test_crop(self):
        pic = (3, 2, bytes(range(18)))
        self.assertEqual(shots.crop(pic, 1, 1, 2, 1), (2, 1, bytes(range(12, 18))))


class VNC(unittest.TestCase):
    def test_frames_and_desktop_size(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "vnc.sock")
            FakeVNC(path, [(3, 3)])
            c = rfb.Client(path)
            self.assertEqual(c.name, "fake")
            w, h, px = c.frame()
            self.assertEqual((w, h), (3, 3))
            self.assertEqual(px[:3], b"\xff\x00\x00")
            self.assertEqual(px[3 * 3:3 * 3 + 3], b"\x00\x00\xff")
            self.assertEqual(c.sizes, [(4, 2), (3, 3)])
            c.close()


class Phases(unittest.TestCase):
    def test_dos_lines(self):
        e = display_matrix.expectation("dos", display_matrix.fields("DISPTEST phase=text mode=0003 w=02D0 h=0190 ready"))
        self.assertEqual(e["size"], (720, 400))
        line = ("DISPTEST phase=vbe0101 set=004F info=004F attr=009B win=A000 gran=0040 pitch=0280 w=0280 h=01E0 "
                "bpp=08 rows=0066 ready")
        e = display_matrix.expectation("dos", display_matrix.fields(line))
        self.assertEqual((e["size"], e["rows"]), ((640, 480), (0, 101)))
        damaged = ("DISPTEST phase=vbe0101 set=004F info=004F attr=00BB win=A000 gran=0040 pitch=0228h=01E0 "
                   "bpp=08 rows=0066 ready")
        # a line that disagrees with its mode number fails (no tolerance since wsh/0394 is published)
        e = display_matrix.expectation("dos", display_matrix.fields(damaged))
        self.assertIsNone(e["size"])
        self.assertIn("w=", e["fail"])
        e = display_matrix.expectation("dos", display_matrix.fields(line.replace(" rows=0066", "")))
        self.assertEqual(e["rows"], (0, 101))
        e = display_matrix.expectation("dos", display_matrix.fields("DISPTEST phase=vbe0117 set=014F info=014F ready"))
        self.assertIsNone(e["size"])
        self.assertTrue(e["skip"])

    def test_linux_lines(self):
        e = display_matrix.expectation("linux", display_matrix.fields(
            "DISPLAYTEST phase=kms1 w=640 h=480 refresh=60 set=0 dirty=-38 ready"))
        self.assertEqual(e["size"], (640, 480))
        e = display_matrix.expectation("linux", display_matrix.fields(
            "DISPLAYTEST phase=kms0 w=1024 h=768 refresh=60 set=-22 dirty=-1 ready"))
        self.assertTrue(e["fail"])

    def test_heads_and_fb_lines(self):
        e = display_matrix.expectation("linux", display_matrix.fields(
            "DISPLAYTEST phase=heads2 w=2048 h=768 heads=2 set=0 dirty=0 ready"))
        self.assertEqual((e["size"], e["heads"]), ((2048, 768), 2))
        e = display_matrix.expectation("linux", display_matrix.fields(
            "DISPLAYTEST phase=heads3 w=3072 h=768 heads=1 set=-19 dirty=-1 ready"))
        self.assertTrue(e["fail"])
        e = display_matrix.expectation("linux", display_matrix.fields(
            "DISPLAYTEST phase=fb1 w=800 h=600 bpp=16 pitch=1600 set=0 ready"))
        self.assertEqual(e["size"], (800, 600))
        e = display_matrix.expectation("linux", display_matrix.fields(
            "DISPLAYTEST phase=fb1 w=800 h=600 bpp=16 pitch=0 set=-22 ready"))
        self.assertTrue(e["skip"])
        # vesafb: the boot console is the VBE mode, not VGA text
        e = display_matrix.expectation("linux", display_matrix.fields("DISPLAYTEST phase=text ready"), (1024, 768))
        self.assertEqual((e["size"], e["bars"]), ((1024, 768), False))

    def test_reactos_lines(self):
        f = display_matrix.fields
        e = display_matrix.expectation("reactos", f("DISPLAYTEST phase=win0 want=cur w=800 h=600 bpp=32 set=cur ready"))
        self.assertEqual((e["size"], e["bars"]), ((800, 600), True))
        e = display_matrix.expectation("reactos", f(
            "DISPLAYTEST phase=win3 want=1024x768x24 w=1024 h=768 bpp=24 set=0 ready"))
        self.assertEqual(e["size"], (1024, 768))
        # not listed: a note; listed but refused, or "set" in another mode: a failure
        e = display_matrix.expectation("reactos", f("DISPLAYTEST phase=win2 want=800x600x16 set=absent ready"))
        self.assertIn("not listed", e["skip"])
        e = display_matrix.expectation("reactos", f(
            "DISPLAYTEST phase=win2 want=800x600x16 w=800 h=600 bpp=32 set=-2 ready"))
        self.assertTrue(e["fail"])
        e = display_matrix.expectation("reactos", f(
            "DISPLAYTEST phase=win3 want=1024x768x32 w=800 h=600 bpp=32 set=0 ready"))
        self.assertTrue(e["fail"])

    def test_moved(self):
        a = bars(160, 100)
        self.assertFalse(display_matrix.moved(a, a))
        self.assertTrue(display_matrix.moved(a, bars(160, 50)))
        self.assertTrue(display_matrix.moved(None, a))
        self.assertTrue(display_matrix.moved(a, (160, 100, bytes(160 * 100 * 3))))

    def test_judge_heads(self):
        line = "DISPLAYTEST phase=heads2 w=64 h=4 heads=2 set=0 dirty=0 ready"
        two = bars(32, 4)
        pic = (64, 4, b"".join(two[2][r * 96:(r + 1) * 96] * 2 for r in range(4)))
        self.assertTrue(display_matrix.judge_phase("linux", line, pic, None)["ok"])
        self.assertFalse(display_matrix.judge_phase("linux", line, bars(64, 4), None)["ok"])

    def test_judge(self):
        line = "DISPTEST phase=mode13 mode=0013 w=0140 h=00C8 ready"
        pic = bars(320, 200)
        self.assertTrue(display_matrix.judge_phase("dos", line, pic, pic)["ok"])
        r = display_matrix.judge_phase("dos", line, pic, bars(640, 400))
        self.assertFalse(r["ok"])
        # mode 13h doubled across (as QEMU shows it) is right, any other size is not
        self.assertTrue(display_matrix.judge_phase("dos", line, bars(640, 400), None)["ok"])
        self.assertFalse(display_matrix.judge_phase("dos", line, bars(640, 480), None)["ok"])


if __name__ == "__main__":
    unittest.main()
