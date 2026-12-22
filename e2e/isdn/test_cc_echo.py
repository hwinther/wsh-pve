# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for cc-echo.py: python3 -m unittest -v test_cc_echo.py

The test plays osmo-cc-misdn-endpoint: it attaches, places a speech call with an SDP offer,
sends RTP and checks that the peer answers, echoes the packets with its own SSRC, keeps the
connection alive and releases the call.
"""

import os
import socket
import struct
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ECHO = os.path.join(HERE, "cc-echo.py")

SETUP_REQ, SETUP_RSP, PROC_REQ, DISC_REQ, REL_REQ = 0x00, 0x02, 0x30, 0x60, 0x70
ATTACH_REQ, ATTACH_RSP, DUMMY_REQ = 0xF8, 0xFA, 0xFC
IE_CALLED, IE_CALLING, IE_CAUSE, IE_BEARER, IE_SDP = 0x11, 0x21, 0x41, 0x51, 0x52


def ie(t, data):
    return struct.pack("!BH", t, len(data)) + data


def cc_msg(t, ies=b""):
    return struct.pack("!BH", t, len(ies)) + ies


class Conn:
    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.sock.sendall(b"OSMOCCv1")
        self.buf = b""
        self.version = self._read(8)

    def _read(self, n):
        while len(self.buf) < n:
            data = self.sock.recv(4096)
            if not data:
                raise ConnectionError("closed")
            self.buf += data
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, t, ies=b""):
        self.sock.sendall(cc_msg(t, ies))

    def recv(self, skip_dummy=True):
        while True:
            t, n = struct.unpack("!BH", self._read(3))
            body = self._read(n)
            ies, pos = {}, 0
            while pos + 3 <= len(body):
                it, il = struct.unpack_from("!BH", body, pos)
                ies[it] = body[pos + 3:pos + 3 + il]
                pos += 3 + il
            if t == DUMMY_REQ and skip_dummy:
                continue
            return t, ies


class CcEchoTest(unittest.TestCase):
    def setUp(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.proc = subprocess.Popen([sys.executable, ECHO, "--listen", f"127.0.0.1:{self.port}",
                                      "--number", "2000"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def tearDown(self):
        self.proc.kill()
        self.proc.communicate()

    def test_attach(self):
        c = Conn(self.port)
        self.assertEqual(c.version, b"OSMOCCv1")
        c.send(ATTACH_REQ)
        self.assertEqual(c.recv()[0], ATTACH_RSP)

    def call(self, called):
        c = Conn(self.port)
        rtp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rtp.bind(("127.0.0.1", 0))
        rtp.settimeout(3)
        sdp = ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
               f"m=audio {rtp.getsockname()[1]} RTP/AVP 8 0\r\n").encode()
        c.send(SETUP_REQ, ie(IE_CALLED, b"\x00\x80" + called)
               + ie(IE_CALLING, b"\x00\x80\x00\x00" + b"1001")
               + ie(IE_BEARER, b"\x00\x00\x00") + ie(IE_SDP, sdp))
        return c, rtp

    def test_speech_call_is_echoed(self):
        c, rtp = self.call(b"2000")
        self.assertEqual(c.recv()[0], PROC_REQ)
        t, ies = c.recv()
        self.assertEqual(t, SETUP_RSP)
        answer = ies[IE_SDP].decode()
        self.assertIn("m=audio ", answer)
        self.assertIn("a=rtpmap:8 PCMA/8000", answer)
        port = int(answer.split("m=audio ")[1].split()[0])
        # an RTP packet of A-law octets comes back unchanged, with the peer's SSRC
        payload = bytes([0xD5, 0xB3, 0xA5, 0xB3, 0xD5, 0x33, 0x3A, 0x33] * 20)
        pkt = struct.pack("!BBHII", 0x80, 8, 1, 160, 0x12345678) + payload
        rtp.sendto(pkt, ("127.0.0.1", port))
        echo, _ = rtp.recvfrom(2048)
        self.assertEqual(echo[12:], payload)
        self.assertEqual(echo[:8], pkt[:8])
        self.assertNotEqual(echo[8:12], pkt[8:12])
        # the guest hangs up
        c.send(DISC_REQ, ie(IE_CAUSE, b"\x01\x10\x00\x00\x00"))
        self.assertEqual(c.recv()[0], REL_REQ)

    def test_other_number_rejected(self):
        c, _ = self.call(b"3000")
        t, ies = c.recv()
        self.assertEqual(t, 0x10)      # REJ
        self.assertEqual(ies[IE_CAUSE][1], 1)     # unassigned number

    def test_keepalive(self):
        # libosmo-cc drops a connection silent for 20 s; the peer sends DUMMY every 10 s
        c = Conn(self.port)
        c.send(ATTACH_REQ)
        self.assertEqual(c.recv()[0], ATTACH_RSP)
        c.sock.settimeout(12)
        self.assertEqual(c.recv(skip_dummy=False)[0], DUMMY_REQ)


if __name__ == "__main__":
    unittest.main()
