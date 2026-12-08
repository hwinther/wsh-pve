"""solaris-boot-disk.py's SERIAL_FAIL check on a made-up console (no VM, no QEMU):

    cd e2e/sparc && python3 -m unittest -v tests/test_solaris_boot_disk.py
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402
import matrix  # noqa: E402

sys.modules.setdefault("lab", lab)
SC = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris-boot-disk.py"))

MSG = ("Dec  9 00:07:49 sol8-ss5 audiosup: NOTICE: audiocs0:Couldn't set value "
       "(../../sun/io/audio/sada/drv/audiocs/audio_4231.c, Line #1738 0x00 0x88)")


class Console:
    def __init__(self, text):
        self.text = text
        self.metrics = {}
        self.quiet_calls = 0

    def quiet(self, seconds, timeout=600):
        self.quiet_calls += 1


class SerialFail(unittest.TestCase):
    def test_off_by_default(self):
        m = Console(f"# cat /dev/null > /dev/audio\r\n{MSG}\r\n# ")
        self.assertEqual(SC.DEFAULTS["SERIAL_FAIL"], "")
        self.assertIsNone(SC.serial_fail(m, dict(SC.DEFAULTS)))
        self.assertEqual((m.metrics, m.quiet_calls), ({}, 0))  # nothing recorded, no wait

    def test_logged(self):
        m = Console(f"sol8-ss5 console login: root\r\n# cat /dev/null > /dev/audio; sleep 2; echo AUDIO-''OPENED\r\n"
                    f"{MSG}\r\naudiocs0:audio may not work correctly\r\nAUDIO-OPENED\r\n# ")
        v = {**SC.DEFAULTS, **matrix.LEMU_AUDIO_OPEN}
        self.assertEqual(SC.serial_fail(m, v), MSG)
        self.assertEqual(m.metrics, {"serial_fail": MSG})
        self.assertEqual(m.quiet_calls, 1)

    def test_clean(self):
        m = Console("# cat /dev/null > /dev/audio; sleep 2; echo AUDIO-''OPENED\r\nAUDIO-OPENED\r\n# ")
        v = {**SC.DEFAULTS, **matrix.LEMU_AUDIO_OPEN}
        self.assertEqual(SC.serial_fail(m, v), "")
        self.assertEqual(m.metrics, {"serial_fail": ""})

    def test_last_line(self):
        m = Console(f"# \r\n{MSG}")  # no newline after it yet
        self.assertEqual(SC.serial_fail(m, {"SERIAL_FAIL": "Couldn't set value"}), MSG)


if __name__ == "__main__":
    unittest.main()
