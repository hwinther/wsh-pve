"""sparc64-linux-cd.py: what debian-installer's screens say about the CD-ROM, and the kernel's IDE lines, on
made-up console output (no QEMU)."""
import importlib
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "scenarios")]

CD = importlib.import_module("sparc64-linux-cd")

BOOT = """ide1: BM-DMA at 0x1fe02008208-0x1fe0200820f, BIOS settings: hdc:pio, hdd:pio\r
hdc: QEMU DVD-ROM, ATAPI CD/DVD-ROM drive\r
ide1 at 0x1fe02008100-0x1fe02008107,0x1fe02008182 on irq 4,7e0\r
"""


class LinuxCd(unittest.TestCase):
    def test_outcome(self):
        """The network question comes after the components were read from the CD; its title is a question's too."""
        self.assertEqual(CD.outcome("+--| [!!] Configure the network |--+"), "found")
        self.assertEqual(CD.outcome("| Loading additional components |"), "found")
        self.assertEqual(CD.outcome("| [!!] Detect and mount CD-ROM |\n No common CD-ROM drive was detected."), "none")
        self.assertEqual(CD.outcome("| [!] Choose country or region |"), "")
        self.assertRegex("| [!!] Choose language |", CD.QUESTION)

    def test_ide_lines(self):
        text = BOOT.replace("\r\n", "\n")
        self.assertEqual(len(CD.ide_lines(text)), 3)
        self.assertTrue(re.search(CD.HDC, text, re.M))
        self.assertFalse(re.search(CD.HDC, text.splitlines()[0], re.M))


if __name__ == "__main__":
    unittest.main()
