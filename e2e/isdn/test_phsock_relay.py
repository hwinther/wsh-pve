# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for phsock-relay.py (Linux: abstract sockets).

    python3 -m unittest -v test_phsock_relay.py

The test plays both ends: QEMU's DBRI on the path socket and osmo-cc-misdn-endpoint on the
abstract one, and checks what the relay passes on, holds back and adds (the TEI audit, and the
unplugged line while QEMU is gone).
"""

import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RELAY = os.path.join(HERE, "phsock-relay.py")

DATA_REQ, DATA_IND, ACT_REQ, ACT_IND, DACT_REQ, DACT_IND = 0x00, 0x01, 0x08, 0x09, 0x0C, 0x0D
REMOVE_ALL = bytes([0xFE, 0xFF, 0x03, 0x0F, 0x00, 0x00, 0x06, 0xFF])


def msg(chan, prim, body=b""):
    return struct.pack("=BBH", chan, prim, len(body)) + body


class Peer:
    """One end of the relay: whole PH-socket messages in, with a timeout."""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b""
        self.eof = False

    def send(self, chan, prim, body=b""):
        self.sock.sendall(msg(chan, prim, body))

    def recv(self, timeout=3.0):
        end = time.monotonic() + timeout
        while True:
            if len(self.buf) >= 4:
                n = struct.unpack("=H", self.buf[2:4])[0]
                if len(self.buf) >= 4 + n:
                    m = (self.buf[0], self.buf[1], self.buf[4:4 + n])
                    self.buf = self.buf[4 + n:]
                    return m
            left = end - time.monotonic()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                data = self.sock.recv(4096)
            except TimeoutError:
                return None
            if not data:
                self.eof = True
                return None
            self.buf += data

    def close(self):
        self.sock.close()


@unittest.skipUnless(sys.platform.startswith("linux"), "abstract UNIX sockets are Linux-only")
class RelayTest(unittest.TestCase):
    def start(self, *extra):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "line-te.sock")
        self.name = f"wsh-isdn-test-{os.getpid()}-{time.monotonic_ns()}"
        self.relay = subprocess.Popen([sys.executable, RELAY, "--name", self.name, "--path",
                                       self.path, "-v", *extra],
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(100):
            if os.path.exists(self.path):
                break
            time.sleep(0.05)
        q = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        q.connect(self.path)
        self.qemu = Peer(q)
        addr = b"\0" + self.name.encode() + b"\0" * (107 - len(self.name))
        for _ in range(100):
            o = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                o.connect(addr)
                break
            except OSError:
                o.close()
                time.sleep(0.05)
        else:
            self.fail("the relay never bound the abstract name")
        self.osmo = Peer(o)

    def tearDown(self):
        for p in ("qemu", "osmo"):
            if hasattr(self, p):
                getattr(self, p).close()
        if hasattr(self, "relay"):
            self.relay.kill()
            self.relay.communicate()
            self.dir.cleanup()

    def audit(self):
        """QEMU's side of the TEI audit: the line comes up, two removes, down again."""
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b"\x01"))
        self.qemu.send(3, ACT_IND, b"\x01")
        t0 = time.monotonic()
        self.assertEqual(self.qemu.recv(), (3, DATA_REQ, REMOVE_ALL))
        self.assertGreaterEqual(time.monotonic() - t0, 0.15)   # the driver's time
        self.assertEqual(self.qemu.recv(), (3, DATA_REQ, REMOVE_ALL))
        self.assertEqual(self.qemu.recv(), (3, DACT_REQ, b""))
        self.qemu.send(3, DACT_IND)

    def test_tei_audit_then_relay(self):
        self.start()
        self.audit()
        # the endpoint saw none of it
        self.assertIsNone(self.osmo.recv(timeout=0.5))
        # then messages pass both ways, unchanged
        self.qemu.send(3, ACT_IND, b"\x01")
        self.assertEqual(self.osmo.recv(), (3, ACT_IND, b"\x01"))
        self.qemu.send(3, DATA_IND, b"\xfc\xff\x03\x0f\x12\x34\x01\xff")
        self.assertEqual(self.osmo.recv(), (3, DATA_IND, b"\xfc\xff\x03\x0f\x12\x34\x01\xff"))
        self.osmo.send(1, ACT_REQ, b"\x00")
        self.assertEqual(self.qemu.recv(), (1, ACT_REQ, b"\x00"))
        self.qemu.send(1, DATA_IND, bytes(range(80)))
        self.assertEqual(self.osmo.recv(), (1, DATA_IND, bytes(range(80))))

    def test_endpoint_waits_for_the_audit(self):
        self.start()
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b"\x01"))
        # the endpoint's request during the audit is held back...
        self.osmo.send(3, ACT_REQ)
        self.qemu.send(3, ACT_IND, b"\x01")
        self.assertEqual(self.qemu.recv(), (3, DATA_REQ, REMOVE_ALL))
        self.assertEqual(self.qemu.recv(), (3, DATA_REQ, REMOVE_ALL))
        self.assertEqual(self.qemu.recv(), (3, DACT_REQ, b""))
        # ...and comes after it
        self.qemu.send(3, DACT_IND)
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b""))
        self.assertIsNone(self.osmo.recv(timeout=0.3))

    def test_line_that_does_not_come_up(self):
        # no stack in the guest: the TE doesn't answer, the audit gives up after 2 s
        self.start()
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b"\x01"))
        self.assertEqual(self.qemu.recv(timeout=4), (3, DACT_REQ, b""))
        self.qemu.send(3, DACT_IND)
        self.assertIsNone(self.osmo.recv(timeout=0.3))
        self.qemu.send(3, ACT_IND, b"\x01")
        self.assertEqual(self.osmo.recv(), (3, ACT_IND, b"\x01"))

    def test_no_tei_audit(self):
        self.start("--no-tei-audit")
        self.assertIsNone(self.qemu.recv(timeout=0.5))
        self.osmo.send(3, ACT_REQ)
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b""))

    def test_a_new_endpoint_gets_a_new_audit(self):
        self.start()
        self.audit()
        # the endpoint restarts: the relay drops QEMU too, which reconnects
        self.osmo.close()
        self.assertIsNone(self.qemu.recv(timeout=5))
        self.assertTrue(self.qemu.eof)      # else the relay still holds the old QEMU
        self.qemu.close()
        q = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        for _ in range(50):
            try:
                q.connect(self.path)
                break
            except OSError:
                time.sleep(0.05)
        self.qemu = Peer(q)
        addr = b"\0" + self.name.encode() + b"\0" * (107 - len(self.name))
        for _ in range(100):
            o = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                o.connect(addr)
                break
            except OSError:
                o.close()
                time.sleep(0.05)
        self.osmo = Peer(o)
        self.audit()

    def connect_qemu(self):
        q = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        for _ in range(50):
            try:
                q.connect(self.path)
                break
            except OSError:
                time.sleep(0.05)
        self.qemu = Peer(q)

    def call_up(self):
        """The line and B1 come up, as for a call."""
        self.qemu.send(3, ACT_IND, b"\x01")
        self.assertEqual(self.osmo.recv(), (3, ACT_IND, b"\x01"))
        self.osmo.send(1, ACT_REQ, b"\x00")
        self.assertEqual(self.qemu.recv(), (1, ACT_REQ, b"\x00"))
        self.qemu.send(1, ACT_IND, b"\x00")
        self.assertEqual(self.osmo.recv(), (1, ACT_IND, b"\x00"))

    def test_qemu_gone_the_endpoint_stays(self):
        # the VM stops during a call: the endpoint hears the channels go down, B1 first
        self.start()
        self.audit()
        self.call_up()
        self.qemu.close()
        self.assertEqual(self.osmo.recv(), (1, DACT_IND, b""))
        self.assertEqual(self.osmo.recv(), (3, DACT_IND, b""))
        self.assertIsNone(self.osmo.recv(timeout=0.3))
        self.assertFalse(self.osmo.eof)
        # an unplugged line: ACT_REQ fails after the NT's T1 (1 s), DACT_REQ at once,
        # frames go nowhere
        t0 = time.monotonic()
        self.osmo.send(3, ACT_REQ)
        self.osmo.send(3, DATA_REQ, b"\x02\xff\x03\x08\x01\x01\x05")
        self.assertEqual(self.osmo.recv(), (3, DACT_IND, b""))
        self.assertGreaterEqual(time.monotonic() - t0, 0.8)
        self.osmo.send(1, DACT_REQ, b"\x00")
        self.assertEqual(self.osmo.recv(timeout=0.5), (1, DACT_IND, b""))
        self.assertIsNone(self.osmo.recv(timeout=0.3))

    def test_qemu_comes_back(self):
        # the VM restarts: same endpoint, a TEI audit, then the line is QEMU's again
        self.start()
        self.audit()
        self.call_up()
        self.qemu.close()
        self.assertEqual(self.osmo.recv(), (1, DACT_IND, b""))
        self.assertEqual(self.osmo.recv(), (3, DACT_IND, b""))
        self.osmo.send(3, ACT_REQ)         # owed a DACT_IND when QEMU comes back
        self.connect_qemu()
        self.assertEqual(self.osmo.recv(), (3, DACT_IND, b""))
        self.audit()
        self.assertIsNone(self.osmo.recv(timeout=0.3))
        self.osmo.send(3, ACT_REQ)
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b""))
        self.qemu.send(3, ACT_IND, b"\x01")
        self.assertEqual(self.osmo.recv(), (3, ACT_IND, b"\x01"))

    def test_qemu_gone_during_the_audit(self):
        # the endpoint's held request gets the unplugged line's answer
        self.start()
        self.assertEqual(self.qemu.recv(), (3, ACT_REQ, b"\x01"))
        self.osmo.send(3, ACT_REQ)
        self.qemu.close()
        self.assertEqual(self.osmo.recv(), (3, DACT_IND, b""))
        self.assertFalse(self.osmo.eof)

    def test_endpoint_gone_while_unplugged(self):
        # with no QEMU and no endpoint, the abstract name goes until QEMU is back
        self.start()
        self.audit()
        self.qemu.close()
        time.sleep(0.3)
        self.osmo.close()
        addr = b"\0" + self.name.encode() + b"\0" * (107 - len(self.name))
        for _ in range(40):
            o = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                o.connect(addr)
            except OSError:
                o.close()
                break
            o.close()
            time.sleep(0.05)
        else:
            self.fail("the abstract name is still bound")
        self.connect_qemu()
        for _ in range(100):
            o = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                o.connect(addr)
                break
            except OSError:
                o.close()
                time.sleep(0.05)
        else:
            self.fail("the relay never bound the abstract name again")
        self.osmo = Peer(o)
        self.audit()


if __name__ == "__main__":
    unittest.main()
