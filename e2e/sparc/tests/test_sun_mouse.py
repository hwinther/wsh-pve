"""sparc64-mouse-pairs.py: the kernel's mouse events out of a dump, and what passes, on made-up console output
(no QEMU)."""
import importlib
import os
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "scenarios")]

PAIRS = importlib.import_module("sparc64-mouse-pairs")

DEVICES = """I: Bus=0011 Vendor=0002 Product=0001 Version=0000
N: Name="Sun Type 5 keyboard"
P: Phys=su/serio0/input0
H: Handlers=sysrq kbd event0

I: Bus=0013 Vendor=0002 Product=0001 Version=0100
N: Name="Sun Mouse"
P: Phys=su/serio1/input0
H: Handlers=mouse0 event1
"""


def dump(events, long_bits):
    """What `od -An -v -tx1` prints of these (type, code, value)."""
    longs = ">qq" if long_bits == 64 else ">ii"
    data = b"".join(struct.pack(longs, 1, 2) + struct.pack(">HHi", *e) for e in events)
    return "".join(" " + " ".join(f"{b:02x}" for b in data[i:i + 16]) + "\n" for i in range(0, len(data), 16))


class MousePairs(unittest.TestCase):
    def test_event_device(self):
        self.assertEqual(PAIRS.mouse_event(DEVICES), "event1")
        self.assertEqual(PAIRS.mouse_event(DEVICES.replace("\n", "\r\n")), "event1")
        self.assertIsNone(PAIRS.mouse_event(DEVICES.split("\n\n")[0]))

    def test_rel_y(self):
        events = [(2, 1, 20), (0, 0, 0), (2, 0, 7), (2, 1, -15), (1, 272, 1)]
        for bits in (32, 64):
            self.assertEqual(PAIRS.rel_y(dump(events, bits), bits), [20, -15])
        noise = "root@ab-7:~# od -An -v -tx1; echo 00 01 END\r\n"  # the echo of the command
        end = "[1]+  Terminated              cat /dev/input/event1 > /tmp/events\r\n"
        self.assertEqual(PAIRS.rel_y(noise + dump(events, 32).replace("\n", "\r\n") + end, 32), [20, -15])

    def test_judge(self):
        PAIRS.judge([20, 10] + [5, 15, 10] * 4, 5, 30)  # as Debian 7 had them
        with self.assertRaisesRegex(AssertionError, "went back 5 times"):
            PAIRS.judge([30, 15, -15] * 5, 5, 30)
        with self.assertRaisesRegex(AssertionError, "came as 30"):
            PAIRS.judge([20, 10], 5, 30)
        with self.assertRaisesRegex(AssertionError, "came as 0"):
            PAIRS.judge([], 5, 30)


if __name__ == "__main__":
    unittest.main()
