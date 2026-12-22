# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for alaw_tone.py: python3 -m unittest -v test_alaw_tone.py"""

import importlib.util
import math
import os
import tempfile
import unittest

_spec = importlib.util.spec_from_file_location(
    "alaw_tone", os.path.join(os.path.dirname(os.path.abspath(__file__)), "alaw_tone.py"))
alaw_tone = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(alaw_tone)


class AlawTest(unittest.TestCase):
    def test_codec(self):
        # G.711 A-law: silence is 0xd5, full scale 0xaa/0x2a
        self.assertEqual(alaw_tone.alaw_encode(0), 0xD5)
        self.assertEqual(alaw_tone.alaw_encode(32767), 0xAA)
        self.assertEqual(alaw_tone.alaw_encode(-32768), 0x2A)
        for octet in range(256):
            self.assertEqual(alaw_tone.alaw_encode(alaw_tone.alaw_decode(octet)), octet)

    def test_the_guests_tone(self):
        # the first period of the lab's tone.c (1 kHz, amplitude 16384)
        tone = [alaw_tone.alaw_encode(16384 * math.sin(2 * math.pi * i / 8)) for i in range(8)]
        self.assertEqual(bytes(tone), bytes([0xD5, 0xB3, 0xA5, 0xB3, 0xD5, 0x33, 0x3A, 0x33]))

    def test_measure(self):
        m = alaw_tone.measure(alaw_tone.make_tone(1000, -6, 1.0))
        self.assertAlmostEqual(m["frequency"], 1000, delta=2)
        self.assertAlmostEqual(m["level"], -6, delta=0.2)
        self.assertEqual(m["octets"], 8000)
        self.assertEqual(m["first"], 0)

        m = alaw_tone.measure(alaw_tone.make_tone(400, -20, 0.5))
        self.assertAlmostEqual(m["frequency"], 400, delta=2)
        self.assertAlmostEqual(m["level"], -20, delta=0.3)

    def test_idle_is_left_out(self):
        octets = b"\xff" * 800 + alaw_tone.make_tone(1000, -6, 0.5) + b"\xff" * 400
        m = alaw_tone.measure(octets)
        self.assertEqual(m["first"], 800)
        self.assertEqual(m["idle"], 1200)
        self.assertAlmostEqual(m["frequency"], 1000, delta=2)
        self.assertIsNone(alaw_tone.measure(b"\xff" * 8000))

    def test_isdns_output(self):
        tone = alaw_tone.make_tone(1000, -6, 0.03)
        out = (b"20:38:28   [isdns] File transfer in progress ...\r\n"
               + b"".join(b"20:38:30   [isdns] sending 80 bytes\r\n"
                          b"20:38:30   [isdns] received: " + block + b"\r\n"
                          for block in (b"\xff" * 80, tone[:80], tone[80:160]))
               + b"20:38:31   [isdns] Done.\r\n")
        blocks = alaw_tone.isdns_received(out)
        self.assertEqual(blocks, [b"\xff" * 80, tone[:80], tone[80:160]])

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "v.out")
            with open(path, "wb") as f:
                f.write(out.replace(b"\x00", b""))
            self.assertEqual(alaw_tone.main(["--isdns", path, "--hz", "1000", "--dbfs", "-6",
                                             "--tolerance", "5"]), 0)
            self.assertEqual(alaw_tone.main(["--isdns", path, "--hz", "1200"]), 1)

    def test_make(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.al")
            self.assertEqual(alaw_tone.main(["--make", path, "--hz", "1000", "--seconds", "0.5"]), 0)
            with open(path, "rb") as f:
                data = f.read()
            self.assertEqual(len(data), 4000)
            self.assertEqual(alaw_tone.main(["--raw", path, "--hz", "1000", "--dbfs", "-6"]), 0)


if __name__ == "__main__":
    unittest.main()
