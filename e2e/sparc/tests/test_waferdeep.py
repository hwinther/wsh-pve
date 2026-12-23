# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-3.0-only
"""Offline tests for the Wafer Deep lab case's picture and stats checks (solaris-ffb-waferdeep.py)."""
import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scenarios"))
wd = importlib.import_module("solaris-ffb-waferdeep")


def play_view(hud=True, pillar=True):
    """A drawing like the spawn view: sky, olive land, the grey pillar, the gold SPIRE line, the hotbar."""
    image = Image.new("RGB", wd.WINDOW, (158, 199, 214))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 180, 639, 479), fill=(84, 86, 40))
    for i in range(2000):  # shading, as the patchwork tint and depth gradient give
        draw.point((i * 7 % 640, 190 + i % 280), fill=(60 + i % 40, 70 + i // 40 % 30, 40 + i % 7))
    if pillar:
        draw.rectangle((250, 0, 389, 360), fill=(72, 78, 83))
    if hud:
        draw.rectangle((514, 6, 630, 20), fill=(255, 204, 72))
        for i in range(12):
            draw.rectangle((164 + i * 26, 448, 186 + i * 26, 470), fill=(40 + i * 15, 90, 200 - i * 10))
    return image


class Pictures(unittest.TestCase):
    def setUp(self):
        self.m = SimpleNamespace(metrics={}, log=lambda *a: None)

    def test_play_view(self):
        wd.check_play(self.m, play_view())
        self.assertGreater(self.m.metrics["wd_hud_gold"], 40)

    def test_no_hud(self):
        with self.assertRaisesRegex(AssertionError, "no HUD"):
            wd.check_play(self.m, play_view(hud=False))

    def test_no_pillar(self):
        with self.assertRaisesRegex(AssertionError, "pillar"):
            wd.check_play(self.m, play_view(pillar=False))

    def test_black(self):
        with self.assertRaisesRegex(AssertionError, "black"):
            wd.check_picture(self.m, "x", Image.new("RGB", wd.WINDOW))

    def test_changed_share(self):
        a = play_view()
        b = a.copy()
        ImageDraw.Draw(b).rectangle((0, 0, 319, 479), fill=(0, 0, 0))
        self.assertEqual(wd.changed_share(a, a), 0)
        self.assertAlmostEqual(wd.changed_share(a, b), 0.5, places=2)


class Stats(unittest.TestCase):
    def test_median_of_last_lines(self):
        lines = [f"WD_STATS fps={f} tris={t} chunks=12 vd={v} load=90 mesh_ms=40.50 builds=30"
                 for f, t, v in ((2, 9000, 3), (4, 6000, 2), (5, 5000, 2), (6, 4000, 2))]
        text = "WD_BUILD chunks=19 total_ms=900.0\n" + "\n".join(lines) + "\nWD_MSG SAVED\n"
        stats = wd.parse_stats(text, last=3)
        self.assertEqual(stats["fps"], 5)
        self.assertEqual(stats["tris"], 5000)
        self.assertEqual(stats["vd"], 2)
        self.assertEqual(stats["mesh_ms"], 40.5)

    def test_none(self):
        self.assertIsNone(wd.parse_stats("WD_START platform=x11-glx\n"))


if __name__ == "__main__":
    unittest.main()
