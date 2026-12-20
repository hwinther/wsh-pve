# SPDX-License-Identifier: GPL-3.0-only
"""_sparc64.py's FFB_RES: the Creator3D's start mode as -global sun-ffb properties, `max` as
qemu-server's res=max (1920x1200x75), and the screen size the scenarios check. No QEMU.

    cd e2e/sparc && python3 -m unittest -v tests/test_sparc64_ffb.py
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402

sys.modules.setdefault("lab", lab)

import _sparc64  # noqa: E402


def ffb_globals(args):
    return [args[i + 1] for i, a in enumerate(args) if a == "-global" and args[i + 1].startswith("sun-ffb.")]


class FfbRes(unittest.TestCase):
    def v(self, **kw):
        return {**_sparc64.DEFAULTS, "VGA": "ffb", "DISK_BUS": "none", "NIC": "none", **kw}

    def args(self, **kw):
        return _sparc64.qemu_args(self.v(**kw), tempfile.gettempdir())

    def test_default_mode(self):
        self.assertEqual(_sparc64.ffb_size(self.v()), (1152, 900))
        self.assertEqual(ffb_globals(self.args()), [])

    def test_mode_with_rate(self):
        self.assertEqual(_sparc64.ffb_size(self.v(FFB_RES="1280x1024x76")), (1280, 1024))
        self.assertEqual(ffb_globals(self.args(FFB_RES="1280x1024x76")),
                         ["sun-ffb.width=1280", "sun-ffb.height=1024", "sun-ffb.refresh=76"])

    def test_size_alone(self):
        # no refresh: QEMU takes the size's highest rate, as qemu-server does
        self.assertEqual(ffb_globals(self.args(FFB_RES="1600x1200")), ["sun-ffb.width=1600", "sun-ffb.height=1200"])

    def test_max(self):
        self.assertEqual(_sparc64.ffb_size(self.v(FFB_RES="max")), (1920, 1200))
        self.assertEqual(ffb_globals(self.args(FFB_RES="max")),
                         ["sun-ffb.width=1920", "sun-ffb.height=1200", "sun-ffb.refresh=75"])

    def test_not_ffb(self):
        # FFB_RES is the Creator3D's: another display gets no sun-ffb properties
        self.assertEqual(ffb_globals(self.args(VGA="ati", FFB_RES="max")), [])


if __name__ == "__main__":
    unittest.main()
