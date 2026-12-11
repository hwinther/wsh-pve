# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wshdemo import (BENCH, CHECK, EXIT, LAYOUT, RSP, TOLERANCE, build_disk, check_frame, check_music, check_probes,
                     frame_pixels, parse_ppm, parse_probe, probe_colour, probe_tolerance, response)


def ppm(width, height, pixel):
    """A P6 screendump whose pixel (x, y) is pixel(x, y), an RGB triple."""
    body = b"".join(bytes(pixel(x, y)) for y in range(height) for x in range(width))
    return b"P6\n%d %d\n255\n" % (width, height) + body


def frame(w, h, pixel):
    return [[bytes(pixel(x, y)) for x in range(w)] for y in range(h)]


class Frame(unittest.TestCase):
    def test_parse_ppm(self):
        self.assertEqual(parse_ppm(ppm(3, 2, lambda x, y: (x, y, 7)))[:2], (3, 2))
        with self.assertRaisesRegex(ValueError, "invalid"):
            parse_ppm(b"P6\n3 2\n255\n" + bytes(5))

    def test_scaled_and_centred(self):
        # a 4x3 frame at 2x in the middle of 12x10, a grey margin around it
        def pixel(x, y):
            fx, fy = x - 2, y - 2
            if 0 <= fx < 8 and 0 <= fy < 6:
                return (fx // 2 * 40, fy // 2 * 60, 9)
            return (50, 50, 50)
        rows = frame_pixels(ppm(12, 10, pixel), 4, 3, 2)
        self.assertEqual(rows, frame(4, 3, lambda x, y: (x * 40, y * 60, 9)))

    def test_bad_scaling(self):
        # every screen pixel different: not a frame shown at 2x
        data = ppm(8, 6, lambda x, y: (x, y, 0))
        with self.assertRaisesRegex(ValueError, "scaling"):
            frame_pixels(data, 4, 3, 2)
        with self.assertRaisesRegex(ValueError, "doesn't fit"):
            frame_pixels(data, 4, 3, 3)

    def test_colours(self):
        self.assertEqual(check_frame(frame(8, 4, lambda x, y: (x, y, 0)), minimum=32), 32)
        with self.assertRaisesRegex(ValueError, "only 1 colours"):
            check_frame(frame(8, 4, lambda x, y: (0, 0, 0)))


class Probes(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_probe(b"WSHDEMO: PROBE 12 200 ff8000"), (12, 200, (255, 128, 0)))
        self.assertIsNone(parse_probe(b"WSHDEMO: FRAME"))

    def test_truecolour(self):
        rows = frame(8, 8, lambda x, y: (100, 150, 200))
        self.assertEqual(probe_colour(rows, 3, 3, 32), (100, 150, 200))
        result = check_probes(rows, [(3, 3, (100 + TOLERANCE, 150, 200)), (4, 4, (100 + TOLERANCE + 1, 150, 200))], 32)
        self.assertEqual([ok for *_, ok in result], [True, False])
        # 16 bpp loses the low bits: 8 more
        self.assertTrue(check_probes(rows, [(3, 3, (100 + TOLERANCE + 8, 150, 200))], 16)[0][4])

    def test_dithered_cell(self):
        # an ordered dither of 102 and 153 (two steps of the 6-level red), half and half in the cell
        rows = frame(8, 8, lambda x, y: (102 if (x + y) % 2 else 153, 0, 0))
        self.assertEqual(probe_colour(rows, 5, 5, 8), (128, 0, 0))
        # at the frame's edge the cell moves inside it
        self.assertEqual(probe_colour(rows, 0, 7, 8), (128, 0, 0))
        self.assertTrue(check_probes(rows, [(5, 5, (128 + probe_tolerance(8), 0, 0))], 8)[0][4])
        self.assertFalse(check_probes(rows, [(5, 5, (128 + probe_tolerance(8) + 1, 0, 0))], 8)[0][4])


class Lines(unittest.TestCase):
    def test_patterns(self):
        layout = LAYOUT.search(b"WSHDEMO: INFO fb 1024x768 8 bpp, line 1024 bytes, frame 320x240 at 3x (960x720), "
                               b"6x7x6 cube, ordered dither")
        self.assertEqual(layout.groups(), (b"1024", b"768", b"8", b"320", b"240", b"3"))
        bench = BENCH.search(b"WSHDEMO: BENCH part=tunnel frames=200 secs=9.10 fps=22.0")
        self.assertEqual((bench[1], bench[4]), (b"tunnel", b"22.0"))
        self.assertEqual(CHECK.search(b"WSHDEMO: CHECK part=cube PASS 6 probes").groups(), (b"cube", b"PASS"))
        self.assertEqual(EXIT.search(b"WISP-RUN v=1 exit=0 signal=0 ms=5120").groups(), (b"0", b"0"))

    def test_response(self):
        self.assertEqual(response(["-check", "-hold", "3"]), "-check -hold 3\n")


class Music(unittest.TestCase):
    def capture(self, runs, rate=1000):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "music.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((2, 2, rate, 0, "NONE", ""))
            for level, frames in runs:
                wav.writeframes(struct.pack("<hh", level, -level) * frames)
        return path

    def test_loud_enough(self):
        path = self.capture([(0, 1000), (2000, 4000), (0, 500)])
        self.assertEqual(check_music(path, 3), (4.0, 5.5))
        with self.assertRaisesRegex(ValueError, "only 4.0 s of music"):
            check_music(path, 5)

    def test_silence(self):
        with self.assertRaisesRegex(ValueError, "only 0.0 s"):
            check_music(self.capture([(100, 6000)]), 1)


@unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"), "squashfs-tools")
class Disk(unittest.TestCase):
    def test_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "wshdemo-x86_64"
            binary.write_bytes(b"ELF")
            work = Path(tmp) / "disk"
            work.mkdir()
            disk = build_disk(work, binary, ["-check"])
            listing = subprocess.run(["unsquashfs", "-lls", str(disk)], capture_output=True, text=True,
                                     check=True).stdout
            self.assertRegex(listing, r"-rwxr-xr-x root/root\s+3 .* squashfs-root/wshdemo")
            self.assertIn(f"squashfs-root/{RSP}", listing)


if __name__ == "__main__":
    unittest.main()
