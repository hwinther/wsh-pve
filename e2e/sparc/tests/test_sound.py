"""The sound scenarios' recording commands and their in-guest measurement (scenarios/_sound.py): the
command for each guest and RECORD_ENCODING, and the awk program on a synthetic 400 Hz square wave in
u-law, A-law and 16-bit linear (run through od and awk when both are on the path). Offline:

    cd e2e/sparc && python3 -m unittest -v tests/test_sound.py
"""
# SPDX-License-Identifier: MIT
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import _sound  # noqa: E402

HALF = 10  # samples: 400 Hz at 8000 Hz
LEAD = 800  # silent samples before the tone


def square(enc, seconds=3):
    """LEAD silent samples, then the tone, in `enc` as the device records it."""
    loud = {"ulaw": (0xa0, 0x20), "alaw": (0x80 | (0x20 ^ 0x55), 0x20 ^ 0x55)}
    quiet = {"ulaw": 0xff, "alaw": 0xd5}
    out = bytearray()
    n = seconds * _sound.RATE
    for i in range(LEAD + n):
        if enc == "linear":
            v = 0 if i < LEAD else (8000 if (i - LEAD) // HALF % 2 == 0 else -8000)
            out += (v & 0xffff).to_bytes(2, "big")
        else:
            out.append(quiet[enc] if i < LEAD else loud[enc][(i - LEAD) // HALF % 2])
    return bytes(out)


class RecordCommand(unittest.TestCase):
    def test_solaris_flags_only_for_other_encodings(self):
        self.assertNotIn(" -e ", _sound.rec_cmd("solaris"))
        self.assertIn("-e alaw -c 1 -s 8000", _sound.rec_cmd("solaris", "alaw"))
        self.assertIn("-e linear", _sound.rec_cmd("solaris", "linear"))

    def test_netbsd_names_its_encodings(self):
        self.assertIn("-e mulaw -P 8", _sound.rec_cmd("netbsd"))
        self.assertIn("-e slinear_be -P 16", _sound.rec_cmd("netbsd", "linear"))

    def test_dd_guests_record_ulaw_only(self):
        self.assertTrue(_sound.rec_cmd("sunos").startswith("/usr/bin/time dd "))
        self.assertTrue(_sound.rec_cmd("linux").startswith("dd if=/dev/audio "))
        for guest in ("sunos", "linux"):
            with self.assertRaises(ValueError):
                _sound.rec_cmd(guest, "alaw")

    def test_record_volume_only_on_solaris(self):
        self.assertTrue(_sound.rec_cmd("solaris", volume=0).endswith(" -v 0 /tmp/rec.au"))
        self.assertIn("-e linear -c 1 -s 8000 -v 100", _sound.rec_cmd("solaris", "linear", 100))
        self.assertNotIn(" -v ", _sound.rec_cmd("solaris"))
        for guest in ("sunos", "linux", "netbsd"):
            with self.assertRaises(ValueError):
                _sound.rec_cmd(guest, volume=50)

    def test_record_port_only_on_solaris(self):
        self.assertTrue(_sound.rec_cmd("solaris", volume=0, port="line").endswith(" -v 0 -p line /tmp/rec.au"))
        self.assertIn(" -p mic ", _sound.rec_cmd("solaris", port="mic"))
        self.assertNotIn(" -p ", _sound.rec_cmd("solaris"))
        with self.assertRaises(ValueError):
            _sound.rec_cmd("solaris", port="cd")
        for guest in ("sunos", "linux", "netbsd"):
            with self.assertRaises(ValueError):
                _sound.rec_cmd(guest, port="mic")

    def test_tone_reasons(self):
        rec = {"loud": 0.99, "peak_dbfs": -5.8}
        self.assertEqual(_sound.tone_reasons({}, rec, 3.0, 399.83), [])
        self.assertEqual(len(_sound.tone_reasons({}, rec, 0.0, None)), 2)
        self.assertEqual(_sound.tone_reasons({"RECORD_MIN_PEAK": "-8", "RECORD_MAX_PEAK": "-4"}, rec, 3.0, 400), [])
        self.assertIn("below -1.5", _sound.tone_reasons({"RECORD_MIN_PEAK": "-1.5"}, rec, 3.0, 400)[0])
        self.assertIn("above -4", _sound.tone_reasons({"RECORD_MAX_PEAK": "-4"}, {**rec, "peak_dbfs": -0.2}, 3.0,
                                                      400)[0])

    def test_peak_dbfs(self):
        # u-law 0xa0/0x20 is +-7932 (the lab's tone, -12 dBFS), code 0 the loudest
        self.assertEqual(_sound.peak_dbfs("ulaw", 0x20), -12.3)
        self.assertEqual(_sound.peak_dbfs("ulaw", 0), -0.2)
        self.assertEqual(_sound.peak_dbfs("linear", 8192), -12.0)
        self.assertIsNone(_sound.peak_dbfs("alaw", 3))
        self.assertIsNone(_sound.peak_dbfs("ulaw", -1))

    def test_awk_lines_fit_the_tty(self):
        for enc in _sound.ENCODINGS:
            for line in _sound.rec_awk(enc):
                self.assertLess(len(line), 256, line)


@unittest.skipUnless(shutil.which("od") and shutil.which("awk"), "needs od and awk")
class RecordMeasure(unittest.TestCase):
    def measure(self, enc, head=b""):
        with tempfile.TemporaryDirectory() as d:
            raw, prog = os.path.join(d, "rec.u"), os.path.join(d, "rec.awk")
            with open(raw, "wb") as f:
                f.write(head + square(enc)[len(head):])
            with open(prog, "w") as f:
                f.write("\n".join(_sound.rec_awk(enc)) + "\n")
            od = subprocess.run(["od", "-b", raw], capture_output=True, check=True).stdout
            out = subprocess.run(["awk", "-f", prog], input=od, capture_output=True, check=True).stdout
        return out.decode().split()

    def test_each_encoding_finds_the_tone(self):
        n = 3 * _sound.RATE
        peak = {"ulaw": 0x20, "alaw": -1, "linear": 8000}
        for enc in _sound.ENCODINGS:
            with self.subTest(enc=enc):
                # first and last loud sample, sign changes, loud samples, the peak (rec_awk's g)
                self.assertEqual(self.measure(enc),
                                 ["REC-RESULT", str(LEAD), str(LEAD + n - 1), str(n // HALF - 1), str(n),
                                  str(peak[enc])])

    def test_the_peak_leaves_out_the_start(self):
        """The guest sets the gain after capture has started: its first samples can be louder."""
        for enc, head, peak in (("ulaw", b"\x80" * 160, 0x20), ("linear", b"\x7f\xff" * 160, 8000)):
            with self.subTest(enc=enc):
                self.assertEqual(self.measure(enc, head)[-1], str(peak))


class CommandEnd(unittest.TestCase):
    """end_reasons(): when the play command may end, for a 3 s tone and the default limit."""

    @staticmethod
    def end(host_s, guest_s, late=1.5):
        return _sound.end_reasons({"host_s": host_s, "guest_s": guest_s}, 2.9999, late)

    def test_in_time(self):
        for host_s, guest_s in ((3.49, 3.4), (4.48, 4.1), (3.1, None)):
            self.assertEqual(self.end(host_s, guest_s), [])

    def test_slow_runner(self):
        # Solaris 8 on a busy GitHub runner: the whole tone, the prompt 0.56 s after `time`
        self.assertEqual(self.end(4.76, 4.2), [])

    def test_late(self):
        for host_s, guest_s in ((4.8, 4.6), (6.0, 5.9), (4.76, None), (5.6, 3.2)):
            self.assertRegex(self.end(host_s, guest_s)[0], r"ended [\d.]+ s after the sound")
        self.assertEqual(self.end(6.0, 5.9, 3.5), [])

    def test_too_soon(self):
        self.assertRegex(self.end(2.5, 2.4)[0], "before the 2.9999 s of sound")


class Shell(unittest.TestCase):
    def test_a_lost_first_character_does_no_harm(self):
        """NetBSD's sh can lose the first character typed after its prompt."""
        class Guest:
            def send(self, text):
                self.ran = text[1:].strip()

            def expect(self, pattern, timeout):
                return re.search(pattern, f" {self.ran}\n   24000\n# ")

        m = Guest()
        self.assertIn("24000", _sound.shell(m, "wc -c < /tmp/rec.u"))
        self.assertEqual(m.ran, "wc -c < /tmp/rec.u")


if __name__ == "__main__":
    unittest.main()
