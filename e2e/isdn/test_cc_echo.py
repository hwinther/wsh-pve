# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for cc-echo.py: python3 -m unittest -v test_cc_echo.py

The test plays osmo-cc-misdn-endpoint: it attaches, places a speech call with an SDP offer,
sends RTP and checks that the peer answers, echoes the packets with its own SSRC, keeps the
connection alive and releases the call.
"""

import importlib.util
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ECHO = os.path.join(HERE, "cc-echo.py")

_spec = importlib.util.spec_from_file_location("cc_echo", ECHO)
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)

# A stand-in for pppd: opens the pty raw and sends back whatever comes in.
FAKE_PPPD = """
import os, sys, termios, tty
fd = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY)
tty.setraw(fd)
while True:
    data = os.read(fd, 4096)
    if not data:
        break
    os.write(fd, data)
"""

SETUP_REQ, SETUP_RSP, PROC_REQ, DISC_REQ, REL_REQ = 0x00, 0x02, 0x30, 0x60, 0x70
ATTACH_REQ, ATTACH_RSP, DUMMY_REQ = 0xF8, 0xFA, 0xFC
IE_CALLED, IE_CALLING, IE_CAUSE, IE_BEARER, IE_SDP = 0x11, 0x21, 0x41, 0x51, 0x52


def ie(t, data):
    return struct.pack("!BH", t, len(data)) + data


def cc_msg(t, ies=b""):
    return struct.pack("!BH", t, len(ies)) + ies


class Conn:
    opened = []

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        Conn.opened.append(self.sock)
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


class FramingTest(unittest.TestCase):
    LCP = bytes.fromhex("ff03c021010100040506")     # flags and escapes are in the FCS too

    def test_fcs(self):
        # RFC 1662's check: the FCS over a frame and its FCS is 0xf0b8
        self.assertTrue(cc.fcs_good(cc.with_fcs(b"123456789")))
        self.assertEqual(cc.with_fcs(b"123456789")[-2:], bytes([0x6E, 0x90]))
        self.assertFalse(cc.fcs_good(cc.with_fcs(b"123456789")[:-1] + b"\x00"))

    def test_hdlc_roundtrip(self):
        enc = cc.HdlcEncoder()
        frames = [cc.with_fcs(self.LCP), cc.with_fcs(bytes([0xFF] * 40 + [0x7E, 0x7D] * 10))]
        for f in frames:
            enc.frame(f)
        line = enc.octets(400)
        self.assertEqual(line[0], 0x7E)
        dec = cc.HdlcDecoder()
        # in odd pieces, as RTP packets cut the stream
        got = []
        for i in range(0, len(line), 37):
            got += dec.feed(line[i:i + 37])
        self.assertEqual(got, frames)

    def test_hdlc_abort_and_idle(self):
        enc = cc.HdlcEncoder()
        enc.frame(cc.with_fcs(self.LCP))
        line = bytes([0xFF] * 4) + enc.octets(30)
        cut = bytearray(line)
        cut[8] = 0xFF                               # seven ones in a frame: aborted
        dec = cc.HdlcDecoder()
        self.assertEqual(dec.feed(bytes(cut)), [])
        self.assertEqual(dec.feed(line), [cc.with_fcs(self.LCP)])

    def test_async(self):
        frame = cc.with_fcs(self.LCP + bytes([0x7E, 0x7D, 0x11, 0x20]))
        wire = cc.async_encode(frame)
        self.assertNotIn(0x7E, wire[1:-1])
        self.assertTrue(all(b >= 0x20 for b in wire))
        dec = cc.AsyncDecoder()
        self.assertEqual(dec.feed(wire[:5]) + dec.feed(wire[5:]), [frame])

    def test_describe(self):
        self.assertEqual(cc.describe_ppp(self.LCP), "LCP Configure-Request")
        self.assertEqual(cc.describe_ppp(b"\x80\x21\x02\x01\x00\x04"), "IPCP Configure-Ack")
        self.assertEqual(cc.describe_ppp(b"\x21" + bytes(20)), "IP 20 bytes")


class MultilinkTest(unittest.TestCase):
    # RFC 1990 long sequence number format: B E 000000, then 24 bits of sequence number
    IP = b"\x00\x21" + bytes(84)
    WHOLE = b"\xff\x03\x00\x3d" + b"\xc0\x00\x00\x0c" + IP              # seq 12, B and E
    FIRST = b"\xff\x03\x00\x3d" + b"\x80\x01\x02\x03" + IP[:40]         # seq 0x010203, B
    MIDDLE = b"\x00\x3d" + b"\x00\x01\x02\x04" + bytes(30)              # no address/control
    LAST = b"\x3d" + b"\x40\x01\x02\x05" + bytes(16)                    # compressed protocol

    def test_header(self):
        self.assertEqual(cc.mp_header(self.WHOLE), (True, True, 12, self.IP))
        self.assertEqual(cc.mp_header(self.FIRST)[:3], (True, False, 0x010203))
        self.assertEqual(cc.mp_header(self.MIDDLE)[:3], (False, False, 0x010204))
        self.assertEqual(cc.mp_header(self.LAST)[:3], (False, True, 0x010205))
        self.assertIsNone(cc.mp_header(FramingTest.LCP))
        self.assertIsNone(cc.mp_header(b"\x00\x3d\x80"))                # too short

    def test_short_sequence_numbers(self):
        # B E 00 and 12 bits: 0x8a 0xbc = B, seq 0xabc
        frame = b"\x00\x3d\x8a\xbc" + self.IP
        self.assertEqual(cc.mp_header(frame, short_seq=True), (True, False, 0xABC, self.IP))
        self.assertEqual(cc.describe_ppp(frame, short_seq=True), "MP seq 2748 B: IP 84 bytes")

    def test_describe(self):
        self.assertEqual(cc.describe_ppp(self.WHOLE), "MP seq 12 BE: IP 84 bytes")
        self.assertEqual(cc.describe_ppp(self.FIRST), "MP seq 66051 B: IP 38 bytes")
        self.assertEqual(cc.describe_ppp(self.MIDDLE), "MP seq 66052 -: 30 bytes")
        self.assertEqual(cc.describe_ppp(self.LAST), "MP seq 66053 E: 16 bytes")
        self.assertEqual(cc.describe_ppp(b"\x00\x3d\x80"), "MP 1 bytes")

    def test_count(self):
        n = cc.MpCount()
        self.assertEqual(str(n), "0")
        for frame in (FramingTest.LCP, self.FIRST, self.MIDDLE, self.LAST):
            n.add(frame)
        self.assertEqual(n.fragments, 3)
        self.assertEqual(str(n), "3 (seq 66051..66053)")

    def test_pppd_command(self):
        self.assertEqual(cc.pppd_command("pppd", "nodetach 192.0.2.1:192.0.2.2"),
                         ["pppd", "nodetach", "192.0.2.1:192.0.2.2"])
        self.assertEqual(cc.pppd_command("pppd", "nodetach", multilink=True),
                         ["pppd", "nodetach", "multilink", "mrru", "1600"])
        # options that already ask for multilink are left as they are
        self.assertEqual(cc.pppd_command("pppd", "multilink mrru 1500", multilink=True),
                         ["pppd", "multilink", "mrru", "1500"])


class CcEchoTest(unittest.TestCase):
    extra = ()

    def setUp(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.proc = subprocess.Popen([sys.executable, ECHO, "--listen", f"127.0.0.1:{self.port}",
                                      "--number", "2000", *self.extra],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def tearDown(self):
        while Conn.opened:
            Conn.opened.pop().close()
        if self.proc.returncode is None:        # a test may have stopped it to read its log
            self.proc.kill()
            self.proc.communicate()

    def test_attach(self):
        c = Conn(self.port)
        self.assertEqual(c.version, b"OSMOCCv1")
        c.send(ATTACH_REQ)
        self.assertEqual(c.recv()[0], ATTACH_RSP)

    def call(self, called, data=False):
        c = Conn(self.port)
        rtp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        Conn.opened.append(rtp)
        rtp.bind(("127.0.0.1", 0))
        rtp.settimeout(3)
        media = (f"m=audio {rtp.getsockname()[1]} RTP/AVP 96\r\na=rtpmap:96 CLEARMODE/8000\r\n"
                 if data else f"m=audio {rtp.getsockname()[1]} RTP/AVP 8 0\r\n")
        sdp = ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
               + media).encode()
        bearer = b"\x00\x08\x00" if data else b"\x00\x00\x00"
        c.send(SETUP_REQ, ie(IE_CALLED, b"\x00\x80" + called)
               + ie(IE_CALLING, b"\x00\x80\x00\x00" + b"1001")
               + ie(IE_BEARER, bearer) + ie(IE_SDP, sdp))
        return c, rtp

    def answer(self, c):
        self.assertEqual(c.recv()[0], PROC_REQ)
        t, ies = c.recv()
        self.assertEqual(t, SETUP_RSP)
        return ies[IE_SDP].decode()

    def test_speech_call_is_echoed(self):
        c, rtp = self.call(b"2000")
        answer = self.answer(c)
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



@unittest.skipUnless(sys.platform.startswith("linux"), "the PPP bridge uses a pty")
class CcPppTest(CcEchoTest):
    """Calls to 2001 go to a stand-in pppd that sends every byte back."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        fake = os.path.join(self.dir.name, "fake-pppd.py")
        with open(fake, "w") as f:
            f.write(FAKE_PPPD)
        self.extra = ["--ppp", "2001", "--pppd", sys.executable, "--pppd-options", f"{fake} {{tty}}"]
        super().setUp()

    def tearDown(self):
        super().tearDown()
        self.dir.cleanup()

    def rtp(self, seq, payload):
        return struct.pack("!BBHII", 0x80, 96, seq, seq * 160, 0x12345678) + payload

    def test_ppp_frames_through_pppd(self):
        c, rtp = self.call(b"2001", data=True)
        answer = self.answer(c)
        self.assertIn("CLEARMODE/8000", answer)
        port = int(answer.split("m=audio ")[1].split()[0])
        frames = [cc.with_fcs(FramingTest.LCP), cc.with_fcs(b"\xff\x03\x00\x21" + bytes(range(60)))]
        enc = cc.HdlcEncoder()
        for f in frames:
            enc.frame(f)
        dec = cc.HdlcDecoder()
        got = []
        # the line clocks: every packet in gets one of the same size back
        for seq in range(40):
            rtp.sendto(self.rtp(seq, enc.octets(160)), ("127.0.0.1", port))
            back, _ = rtp.recvfrom(2048)
            self.assertEqual(len(back), 12 + 160)
            got += dec.feed(back[12:])
            if len(got) == len(frames):
                break
            time.sleep(0.02)
        self.assertEqual(got, frames)
        c.send(DISC_REQ, ie(IE_CAUSE, b"\x01\x10\x00\x00\x00"))
        self.assertEqual(c.recv()[0], REL_REQ)

    def test_ppp_needs_a_data_call(self):
        c, _ = self.call(b"2001")
        t, ies = c.recv()
        self.assertEqual(t, 0x10)
        self.assertEqual(ies[IE_CAUSE][1], 65)          # bearer capability not implemented


class CcMultilinkTest(CcPppTest):
    """--ppp-multilink: two calls to 2001 at once (B1 and B2), each to its own pppd with the
    multilink options, MP fragments on both, counted in each call's summary."""

    test_ppp_frames_through_pppd = test_ppp_needs_a_data_call = None    # CcPppTest's own

    def setUp(self):
        super().setUp()
        self.proc.kill()
        self.proc.communicate()
        # the stand-in pppd also notes its options
        self.argv_file = os.path.join(self.dir.name, "argv")
        fake = os.path.join(self.dir.name, "fake-pppd.py")
        with open(fake, "w") as f:
            f.write(f"import sys\nopen({self.argv_file!r}, 'a').write(' '.join(sys.argv[2:]) + '\\n')\n"
                    + FAKE_PPPD)
        self.extra = ["--ppp", "2001", "--pppd", sys.executable, "--pppd-options", f"{fake} {{tty}}",
                      "--ppp-multilink", "-v"]
        CcEchoTest.setUp(self)

    def exchange(self, rtp, port, frames):
        enc = cc.HdlcEncoder()
        for f in frames:
            enc.frame(f)
        dec = cc.HdlcDecoder()
        got = []
        for seq in range(40):
            rtp.sendto(self.rtp(seq, enc.octets(160)), ("127.0.0.1", port))
            back, _ = rtp.recvfrom(2048)
            got += dec.feed(back[12:])
            if len(got) == len(frames):
                break
            time.sleep(0.02)
        return got

    def test_two_calls_in_one_bundle(self):
        calls = []
        for _ in range(2):
            c, rtp = self.call(b"2001", data=True)
            answer = self.answer(c)
            calls.append((c, rtp, int(answer.split("m=audio ")[1].split()[0])))
        # one packet in three fragments: seq 7 (B) on B1, 8 on B2, 9 (E) on B1; then seq 10 (BE)
        mp = lambda flags, seq, data: b"\xff\x03\x00\x3d" + bytes([flags]) + seq.to_bytes(3, "big") + data
        b1 = [cc.with_fcs(mp(0x80, 7, b"\x00\x21" + bytes(40))), cc.with_fcs(mp(0x40, 9, bytes(20)))]
        b2 = [cc.with_fcs(mp(0x00, 8, bytes(40))), cc.with_fcs(mp(0xC0, 10, b"\x00\x21" + bytes(20)))]
        self.assertEqual(self.exchange(calls[0][1], calls[0][2], b1), b1)
        self.assertEqual(self.exchange(calls[1][1], calls[1][2], b2), b2)
        for c, _, _ in calls:
            c.send(DISC_REQ, ie(IE_CAUSE, b"\x01\x10\x00\x00\x00"))
            self.assertEqual(c.recv()[0], REL_REQ)
        while Conn.opened:                      # the endpoint goes: each call's summary
            Conn.opened.pop().close()
        time.sleep(0.5)
        self.proc.kill()
        out = self.proc.communicate()[0].decode()
        self.assertIn("PPP on 2001 (Multilink)", out)
        self.assertIn("MP fragments 2 (seq 7..9) in and 2 (seq 7..9) out", out)
        self.assertIn("MP fragments 2 (seq 8..10) in and 2 (seq 8..10) out", out)
        self.assertIn("line -> far end: MP seq 7 B: IP 40 bytes", out)
        self.assertIn("line -> far end: MP seq 8 -: 40 bytes", out)
        with open(self.argv_file) as f:
            self.assertEqual(f.read().split("\n")[:2], ["multilink mrru 1600"] * 2)

    def test_not_with_the_modem(self):
        out = subprocess.run([sys.executable, ECHO, "--ppp", "2001", "--ppp-multilink",
                              "--ppp-modem", "unix:/nonexistent"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)
        self.assertIn("--ppp-multilink needs pppd here", out.stderr)



@unittest.skipUnless(sys.platform.startswith("linux"), "the test's modem is a UNIX socket")
class CcModemTest(unittest.TestCase):
    """Calls to 2001 dial a stand-in Hayes modem: ATDT, CONNECT, then every byte sent back."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.modem_path = os.path.join(self.dir.name, "modem.sock")
        self.modem = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.modem.bind(self.modem_path)
        self.modem.listen(1)
        self.dialled = []
        self.answer_with = b"CONNECT 64000"
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.proc = subprocess.Popen([sys.executable, ECHO, "--listen", f"127.0.0.1:{self.port}",
                                      "--ppp", "2001", "--ppp-modem", f"unix:{self.modem_path}",
                                      "--ppp-modem-dial", "5555"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def serve(self):
        try:
            conn, _ = self.modem.accept()
        except OSError:
            return
        with conn:
            cmd = b""
            while not cmd.endswith(b"\r"):
                data = conn.recv(64)
                if not data:
                    return
                cmd += data
            self.dialled.append(cmd)
            conn.sendall(b"\r\n" + self.answer_with + b"\r\n")
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)

    def tearDown(self):
        while Conn.opened:
            Conn.opened.pop().close()
        self.proc.kill()
        self.proc.communicate()
        self.modem.close()
        self.dir.cleanup()

    def test_ppp_through_the_modem(self):
        c, rtp = CcEchoTest.call(self, b"2001", data=True)
        self.assertEqual(c.recv()[0], PROC_REQ)
        t, ies = c.recv()
        self.assertEqual(t, SETUP_RSP)
        self.assertEqual(self.dialled, [b"ATDT5555\r"])
        port = int(ies[IE_SDP].decode().split("m=audio ")[1].split()[0])
        frame = cc.with_fcs(FramingTest.LCP)
        enc = cc.HdlcEncoder()
        enc.frame(frame)
        dec = cc.HdlcDecoder()
        got = []
        for seq in range(40):
            rtp.sendto(CcPppTest.rtp(self, seq, enc.octets(160)), ("127.0.0.1", port))
            back, _ = rtp.recvfrom(2048)
            got += dec.feed(back[12:])
            if got:
                break
            time.sleep(0.02)
        self.assertEqual(got, [frame])

    def test_no_carrier_rejects_the_call(self):
        self.answer_with = b"NO CARRIER"
        c, _ = CcEchoTest.call(self, b"2001", data=True)
        self.assertEqual(c.recv()[0], PROC_REQ)
        t, ies = c.recv()
        self.assertEqual(t, 0x10)
        self.assertEqual(ies[IE_CAUSE][1], 34)          # no circuit/channel available


if __name__ == "__main__":
    unittest.main()
