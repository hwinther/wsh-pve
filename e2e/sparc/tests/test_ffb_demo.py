# SPDX-License-Identifier: GPL-3.0-only
"""Offline tests for Tidal Lock's WAV checks and timed screen captures."""
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scenarios"))
import _ffb_demo  # noqa: E402
import lab  # noqa: E402


class Capture(unittest.TestCase):
    def test_timed_capture_encodes_locally(self):
        def dump(command, filename):
            self.assertEqual(command, "screendump")
            Path(filename).write_bytes(b"P6\n1 1\n255\n\x34\x56\x78")

        with tempfile.TemporaryDirectory() as out:
            m = SimpleNamespace(out=out, qmp=SimpleNamespace(cmd=dump))
            with Image.open(lab.Machine.screendump(m, "scene", fast=True)) as png:
                self.assertEqual(png.format, "PNG")
                self.assertEqual(png.getpixel((0, 0)), (0x34, 0x56, 0x78))
            self.assertFalse((Path(out) / "scene.ppm").exists())

    def test_default_requests_png(self):
        m = SimpleNamespace(out="out", qmp=Mock())
        png = lab.Machine.screendump(m, "scene")
        m.qmp.cmd.assert_called_once_with("screendump", filename=png, format="png")


class Gaps(unittest.TestCase):
    def setUp(self):
        self.m = SimpleNamespace(metrics={})
        self.rate = 44100
        rng = random.Random(1)
        self.pcm = [rng.randrange(32, 4096) / 32768 for _ in range(2 * self.rate)]

    def test_quiet_across_seconds(self):
        n = self.rate // 20
        start = self.rate - n // 2
        self.pcm[start:start + n] = [1 / 32768] * n
        _ffb_demo.check_gaps(self.m, self.rate, self.pcm)
        self.assertEqual(self.m.metrics["demo_longest_silence_ms"], 50)
        self.pcm[start + n] = 0
        with self.assertRaisesRegex(AssertionError, "silence"):
            _ffb_demo.check_gaps(self.m, self.rate, self.pcm)

    def test_padding(self):
        pad = [0] * (self.rate // 8)
        _ffb_demo.check_gaps(self.m, self.rate, pad + self.pcm + pad)
        self.assertEqual(self.m.metrics["demo_longest_silence_ms"], 0)

    def test_repeated_buffer(self):
        for size in (512, 4096):
            with self.subTest(size=size):
                block = self.pcm[217:217 + size]
                replay = block * (1 + (self.rate // 20 + size - 1) // size)
                with self.assertRaisesRegex(AssertionError, "repeated audio"):
                    _ffb_demo.check_gaps(self.m, self.rate, self.pcm[:217] + replay + self.pcm)
