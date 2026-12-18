# SPDX-License-Identifier: GPL-3.0-only
"""redhat-old-installer.py without a VM: the ramdisk cut out of a made-up tftpboot.img, the release
defaults and the redhat matrix.

    cd e2e/sparc && python3 -m unittest -v tests/test_redhat_old_installer.py
"""
import gzip
import os
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402
import matrix  # noqa: E402

sys.modules.setdefault("lab", lab)
SC = lab.load_scenario(os.path.join(HERE, "scenarios", "redhat-old-installer.py"))


def tftpboot(ramdisk, at=0x2000, hdrs=0x40):
    """An a.out header, a text segment with HdrS at `hdrs` naming the ramdisk at file offset `at`."""
    text = bytearray(at - 32)
    image = SC.KERNEL_BASE + at - 32
    text[hdrs:hdrs + 24] = SC.HDRS + struct.pack(">IHHHH", 0x2000, 0x0201, 1, 0, 0) + struct.pack(">II", image, len(ramdisk))
    return struct.pack(">8I", 0x01030107, len(text), 0, 0, 0, SC.KERNEL_BASE, 0, 0) + bytes(text) + ramdisk


class Piggyback(unittest.TestCase):
    def test_cut(self):
        rd = gzip.compress(b"ramdisk" * 100)
        got, off = SC.piggyback_ramdisk(tftpboot(rd) + b"\0" * 64)
        self.assertEqual((got, off), (rd, 0x2000))

    def test_no_header(self):
        with self.assertRaises(SystemExit):
            SC.piggyback_ramdisk(b"\0" * 0x3000)

    def test_not_in_file(self):
        rd = gzip.compress(b"x")
        with self.assertRaises(SystemExit):
            SC.piggyback_ramdisk(tftpboot(rd)[:-4])  # the image ends before the ramdisk does

    def test_not_gzip(self):
        with self.assertRaises(SystemExit):
            SC.piggyback_ramdisk(tftpboot(b"no gzip here"))


class Releases(unittest.TestCase):
    def test_defaults(self):
        v = {**SC.DEFAULTS, "RELEASE": "5.1"}
        SC.settings(v)
        self.assertEqual((v["INITRD"], v["TX_PACE_NS"], v["NOGRAPHIC"]), ("piggyback", "100000", "1"))
        v = {**SC.DEFAULTS, "RELEASE": "6.0"}
        SC.settings(v)
        self.assertEqual((v["VGA"], v["CONSOLE"], v["TX_PACE_NS"]), ("cg3", "fb", ""))

    def test_override(self):
        v = {**SC.DEFAULTS, "RELEASE": "5.2", "TX_PACE_NS": "0", "EXPECT": "Installation Class"}
        SC.settings(v)
        self.assertEqual((v["TX_PACE_NS"], v["EXPECT"]), ("0", "Installation Class"))

    def test_unknown(self):
        with self.assertRaises(SystemExit):
            SC.settings({**SC.DEFAULTS, "RELEASE": "4.2"})

    def test_matrix(self):
        cases = [c for c in matrix.MATRICES["redhat"] if c[1] != "redhat-old-install.py"]
        self.assertEqual({c[4]["RELEASE"] for c in cases}, set(SC.RELEASES))
        for _name, scenario, _disk, iso, variables in cases:
            self.assertEqual(scenario, "redhat-old-installer.py")
            self.assertEqual(iso, f"other-os/redhat-{variables['RELEASE']}-sparc-tree.iso")


if __name__ == "__main__":
    unittest.main()
