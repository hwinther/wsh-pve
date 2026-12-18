# SPDX-License-Identifier: GPL-3.0-only
"""netboot.py (the RARP reply and the TFTP blocks a Sun PROM's `boot net` gets), the Plan 9 kernel
fix-ups of scenarios/plan9-boot.py (the sysparam bank count, the a.out read from the disk's boot
partition) and _sparc32.py's NETBOOT and IOMMU_BYPASS options. No QEMU, no network.

    cd e2e/sparc && python3 -m unittest -v tests/test_netboot.py
"""
import importlib.util
import os
import socket
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402

sys.modules.setdefault("lab", lab)

import _sparc32  # noqa: E402
import netboot  # noqa: E402

spec = importlib.util.spec_from_file_location("plan9_boot", os.path.join(HERE, "scenarios", "plan9-boot.py"))
plan9_boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan9_boot)

GUEST = bytes.fromhex("525400123456")
SERVER = bytes.fromhex("020000000002")


def rarp_request(mac=GUEST, op=3):
    body = struct.pack(">HHBBH", 1, 0x0800, 6, 4, op) + mac + b"\0" * 4 + mac + b"\0" * 4
    return b"\xff" * 6 + mac + struct.pack(">H", 0x8035) + body


class Rarp(unittest.TestCase):
    def test_reply(self):
        r = netboot.rarp_reply(rarp_request(), SERVER, "10.0.2.2", "10.0.2.15")
        self.assertEqual(r[:6], GUEST)  # to the guest
        self.assertEqual(r[6:12], SERVER)
        self.assertEqual(struct.unpack(">H", r[12:14])[0], 0x8035)
        self.assertEqual(struct.unpack(">H", r[20:22])[0], 4)  # reply
        self.assertEqual(r[22:28], SERVER)
        self.assertEqual(socket.inet_ntoa(r[28:32]), "10.0.2.2")
        self.assertEqual(r[32:38], GUEST)
        self.assertEqual(socket.inet_ntoa(r[38:42]), "10.0.2.15")

    def test_ignores_others(self):
        self.assertIsNone(netboot.rarp_reply(rarp_request(op=4), SERVER, "10.0.2.2", "10.0.2.15"))
        self.assertIsNone(netboot.rarp_reply(b"\0" * 60, SERVER, "10.0.2.2", "10.0.2.15"))
        self.assertIsNone(netboot.rarp_reply(b"\0" * 10, SERVER, "10.0.2.2", "10.0.2.15"))


class Tftp(unittest.TestCase):
    def test_blocks(self):
        blocks = netboot.tftp_blocks(b"x" * 1100)
        self.assertEqual([len(b) - 4 for b in blocks], [512, 512, 76])
        self.assertEqual([struct.unpack(">HH", b[:4]) for b in blocks], [(3, 1), (3, 2), (3, 3)])

    def test_multiple_of_512_ends_empty(self):
        blocks = netboot.tftp_blocks(b"x" * 1024)
        self.assertEqual([len(b) - 4 for b in blocks], [512, 512, 0])


def sysparam(nbank=8):
    # {0x72, name pointer, 128, 0x10000, nbank, 64, 1}, then the Galaxy entry and the terminator
    return (struct.pack(">IIIIIII", 0x72, 0xE0050000, 128, 0x10000, nbank, 64, 1)
            + struct.pack(">IIIIIII", 0x71, 0xE0050010, 128, 0x10000, 2, 256, 0) + b"\0" * 28)


class Plan9Kernel(unittest.TestCase):
    def test_patch_nbank(self):
        data = b"text" * 100 + sysparam() + b"data" * 10
        out = plan9_boot.patch_nbank(data)
        self.assertEqual(len(out), len(data))
        self.assertEqual(out, b"text" * 100 + sysparam(7) + b"data" * 10)

    def test_patch_nbank_wants_one_entry(self):
        with self.assertRaises(SystemExit):
            plan9_boot.patch_nbank(b"no table here")
        with self.assertRaises(SystemExit):
            plan9_boot.patch_nbank(sysparam() + sysparam())

    def test_aout_from_disk(self):
        text, data, syms, sp, pc = b"T" * 64, b"D" * 32, b"S" * 16, b"s" * 8, b"p" * 12
        head = struct.pack(">8I", 0x01030107, len(text), len(data), 4096, len(syms), 0xE0004000, len(sp), len(pc))
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(head + text + data + syms + sp + pc + b"\0" * 1000)  # the rest of the boot partition
        try:
            self.assertEqual(plan9_boot.aout_from_disk(f.name), head + text + data + syms + sp + pc)
        finally:
            os.unlink(f.name)

    def test_aout_from_blank_disk(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"\0" * 512)
        try:
            with self.assertRaises(SystemExit):
                plan9_boot.aout_from_disk(f.name)
        finally:
            os.unlink(f.name)


class Sparc32Options(unittest.TestCase):
    def args(self, **extra):
        v = {**_sparc32.DEFAULTS, "ISO": "/cd.iso", **extra}
        with tempfile.TemporaryDirectory() as out, mock.patch.object(_sparc32, "tap_up"), \
                mock.patch.object(_sparc32, "start_netboot") as start:
            return _sparc32.qemu_args(v, out), start

    def test_iommu_bypass(self):
        args, _ = self.args(IOMMU_BYPASS="1")
        self.assertIn("sun4m-iommu.enable-bit=on", args)
        args, _ = self.args()
        self.assertNotIn("sun4m-iommu.enable-bit=on", args)

    def test_netboot_takes_the_tap(self):
        args, start = self.args(NETBOOT="/k/9ss10cd", NET="user")
        self.assertIn(f"tap,id=net0,ifname={_sparc32.TAP},script=no,downscript=no", args)
        self.assertNotIn("user", args)
        self.assertEqual(start.call_args[0][0], "/k/9ss10cd")


if __name__ == "__main__":
    unittest.main()
