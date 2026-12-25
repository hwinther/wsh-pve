# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for cc-call.py: python3 -m unittest -v test_cc_call.py

The test plays osmo-cc-misdn-endpoint on its Osmo-CC port: it takes the caller's SETUP, answers
for the terminal (PROC, ALERT, then SETUP-RSP with an SDP answer), clocks the B channel with RTP
packets of 160 octets as the endpoint does, and plays the terminal's side of the call: SunISDN's
isdnr acknowledging a file, a voice call, an echo, and PPP through a stand-in pppd.
"""

import importlib.util
import os
import select
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CALL = os.path.join(HERE, "cc-call.py")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cc = load("cc_echo", os.path.join(HERE, "cc-echo.py"))
call = load("cc_call", CALL)

# A stand-in for pppd: opens the pty raw and sends back whatever comes in.
FAKE_PPPD = """
import os, sys, tty
fd = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY)
tty.setraw(fd)
while True:
    data = os.read(fd, 4096)
    if not data:
        break
    os.write(fd, data)
"""

SETUP_REQ, REJ_REQ, PROC_REQ, ALERT_REQ = 0x00, 0x10, 0x30, 0x40
SETUP_RSP, SETUP_COMP_REQ, DISC_REQ, REL_REQ, REL_CNF = 0x02, 0x50, 0x60, 0x70, 0x72
DUMMY_REQ = 0xFC
IE_CALLED, IE_COMPLETE, IE_CALLING, IE_CAUSE, IE_BEARER, IE_SDP = 0x11, 0x1F, 0x21, 0x41, 0x51, 0x52


def ie(t, data):
    return struct.pack("!BH", t, len(data)) + data


def cc_msg(t, ies=b""):
    return struct.pack("!BH", t, len(ies)) + ies


class Endpoint:
    """One call on the endpoint's side of the Osmo-CC socket, and its RTP."""

    def __init__(self, test):
        self.test = test
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.rtp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rtp.bind(("127.0.0.1", 0))
        self.rtp.settimeout(3)
        self.conn = None
        self.buf = b""
        self.seq = 0

    def close(self):
        for s in (self.conn, self.server, self.rtp):
            if s:
                s.close()

    def _read(self, n, timeout=5):
        end = time.monotonic() + timeout
        while len(self.buf) < n:
            r, _, _ = select.select([self.conn], [], [], max(0, end - time.monotonic()))
            if not r:
                raise TimeoutError("nothing from the caller")
            data = self.conn.recv(4096)
            if not data:
                raise ConnectionError("closed")
            self.buf += data
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self, timeout=5):
        while True:
            t, n = struct.unpack("!BH", self._read(3, timeout))
            body = self._read(n, timeout)
            ies, pos = {}, 0
            while pos + 3 <= len(body):
                it, il = struct.unpack_from("!BH", body, pos)
                ies[it] = body[pos + 3:pos + 3 + il]
                pos += 3 + il
            if t != DUMMY_REQ:
                return t, ies

    def send(self, t, ies=b""):
        self.conn.sendall(cc_msg(t, ies))

    def take_setup(self):
        self.server.settimeout(10)
        self.conn, _ = self.server.accept()
        self.conn.sendall(b"OSMOCCv1")
        self.test.assertEqual(self._read(8), b"OSMOCCv1")
        t, ies = self.recv()
        self.test.assertEqual(t, SETUP_REQ)
        _, port, codecs = cc.parse_sdp(ies[IE_SDP].decode())
        self.caller_rtp = ("127.0.0.1", port)
        return ies, codecs

    def answer(self, codec="96 CLEARMODE/8000/1"):
        pt, name = codec.split()
        self.pt = int(pt)
        self.send(PROC_REQ)
        self.send(ALERT_REQ)
        sdp = ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
               f"m=audio {self.rtp.getsockname()[1]} RTP/AVP {pt}\r\na=rtpmap:{pt} {name}\r\n")
        self.send(SETUP_RSP, ie(IE_SDP, sdp.encode()))
        self.test.assertEqual(self.recv()[0], SETUP_COMP_REQ)

    def clock(self, payload=None):
        """One RTP packet of 160 octets to the caller; the octets it answers with."""
        self.seq += 1
        payload = payload if payload is not None else b"\x7e" * 160
        self.rtp.sendto(struct.pack("!BBHII", 0x80, self.pt, self.seq, self.seq * 160, 0x1234)
                        + payload, self.caller_rtp)
        data, _ = self.rtp.recvfrom(2048)
        self.test.assertEqual(len(data), 12 + len(payload))
        self.test.assertNotEqual(data[8:12], struct.pack("!I", 0x1234))   # its own SSRC
        return data[12:]

    def hang_up_expected(self, timeout=10):
        """Clock the line until the caller disconnects; answer with REL and expect REL-CNF."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r, _, _ = select.select([self.conn], [], [], 0.005)
            if r or self.buf:
                t, _ = self.recv()
                self.test.assertEqual(t, DISC_REQ)
                self.send(REL_REQ, ie(IE_CAUSE, b"\x01\x10\x00\x00\x00"))
                self.test.assertEqual(self.recv()[0], REL_CNF)
                return
            self.clock()
        self.test.fail("the caller did not hang up")


class HelperTest(unittest.TestCase):
    def test_frames_of(self):
        self.assertEqual(call.frames_of(b"abcdefg", 3), [b"abc", b"def", b"g"])
        self.assertEqual(call.frames_of(b"", 3), [])

    def test_setup_ies(self):
        ies = dict(cc.parse_ies(call.setup_ies("1001", "2000", False, "127.0.0.1", 4000)))
        self.assertEqual(ies[IE_CALLED], b"\x00\x011001")
        self.assertEqual(ies[IE_CALLING], b"\x00\x01\x00\x002000")
        self.assertEqual(ies[IE_BEARER], b"\x00\x08\x00")      # unrestricted digital, circuit
        self.assertEqual(ies[IE_COMPLETE], b"")
        address, port, codecs = cc.parse_sdp(ies[IE_SDP].decode())
        self.assertEqual((address, port, codecs), ("127.0.0.1", 4000, [(96, "CLEARMODE/8000")]))
        voice = dict(cc.parse_ies(call.setup_ies("1001", "", True, "127.0.0.1", 4000)))
        self.assertNotIn(IE_CALLING, voice)
        self.assertEqual(voice[IE_BEARER], b"\x00\x00\x00")    # speech
        self.assertEqual([c for _, c in cc.parse_sdp(voice[IE_SDP].decode())[2]],
                         ["PCMA/8000", "PCMU/8000"])

    def test_preview(self):
        self.assertEqual(call.preview(b"ACK"), "ACK")
        self.assertEqual(call.preview(b"\x00\x01"), "0001")
        self.assertEqual(call.preview(b"a\n" * 20, 4), "a\\na\\n...")


class CallTestBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.ep = Endpoint(self)
        self.proc = None

    def tearDown(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        if self.proc:
            self.proc.communicate()
        self.ep.close()
        self.dir.cleanup()

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def start(self, *args):
        self.proc = subprocess.Popen([sys.executable, CALL, "--endpoint", f"127.0.0.1:{self.ep.port}",
                                      "--to", "1001", "--hold", "0.3", "--timeout", "20", "-v", *args],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def finish(self):
        out, _ = self.proc.communicate(timeout=10)
        return self.proc.returncode, out.decode()


class CcCallTest(CallTestBase):
    def test_data_call_sends_the_file_and_keeps_the_reply(self):
        data = bytes(range(256)) * 2 + b"the end\n"
        with open(self.path("f"), "wb") as f:
            f.write(data)
        self.start("--send", self.path("f"), "--save", self.path("in"))
        ies, codecs = self.ep.take_setup()
        self.assertEqual(ies[IE_CALLED][2:], b"1001")
        self.assertEqual(ies[IE_CALLING][4:], b"2000")
        self.assertEqual(ies[IE_BEARER][1], 8)
        self.assertEqual(codecs, [(96, "CLEARMODE/8000")])
        self.ep.answer()
        # the terminal (isdnr) gets the file in frames of 256 and acknowledges each one
        dec, enc, got = cc.HdlcDecoder(), cc.HdlcEncoder(), []
        for _ in range(40):
            for frame in dec.feed(self.ep.clock(enc.octets(160))):
                self.assertTrue(cc.fcs_good(frame))
                got.append(frame[:-2])
                enc.frame(cc.with_fcs(b"ACK"))
            if len(got) == 3:
                break
        self.assertEqual([len(g) for g in got], [256, 256, 8])
        self.assertEqual(b"".join(got), data)
        for _ in range(5):
            self.ep.clock(enc.octets(160))
        self.ep.hang_up_expected()
        rc, out = self.finish()
        self.assertEqual(rc, 0, out)
        with open(self.path("in"), "rb") as f:
            self.assertEqual(f.read(), b"ACK" * 3)
        self.assertIn("frames 3 out and 3 in", out)

    def test_bad_fcs_exits_2(self):
        self.start()
        self.ep.take_setup()
        self.ep.answer()
        enc = cc.HdlcEncoder()
        enc.frame(b"broken\x00\x00")
        self.ep.clock(enc.octets(160))
        self.ep.hang_up_expected()
        rc, out = self.finish()
        self.assertEqual(rc, 2, out)

    def test_echo(self):
        self.start("--echo", "--hold", "2")
        self.ep.take_setup()
        self.ep.answer()
        enc, dec = cc.HdlcEncoder(), cc.HdlcDecoder()
        enc.frame(cc.with_fcs(b"ping over B1"))
        back = []
        for _ in range(20):
            back += dec.feed(self.ep.clock(enc.octets(160)))
            if back:
                break
        self.assertEqual(back, [cc.with_fcs(b"ping over B1")])
        self.ep.hang_up_expected()
        self.assertEqual(self.finish()[0], 0)

    def test_voice_call(self):
        tone = bytes([0xD5, 0xB3, 0xA5, 0xB3, 0xD5, 0x33, 0x3A, 0x33]) * 30     # 240 octets
        with open(self.path("t.al"), "wb") as f:
            f.write(tone)
        self.start("--voice", "--send", self.path("t.al"), "--save", self.path("in.al"))
        ies, codecs = self.ep.take_setup()
        self.assertEqual(ies[IE_BEARER][1], 0)
        self.assertEqual(codecs[0], (8, "PCMA/8000"))
        self.ep.answer("8 PCMA/8000")
        heard = self.ep.clock(b"\x55" * 160) + self.ep.clock(b"\x54" * 160)
        self.assertEqual(heard, tone + b"\xff" * 80)       # the file, then A-law idle
        self.ep.hang_up_expected()
        rc, out = self.finish()
        self.assertEqual(rc, 0, out)
        with open(self.path("in.al"), "rb") as f:
            kept = f.read()
        self.assertTrue(kept.startswith(b"\x55" * 160 + b"\x54" * 160))

    def test_rejected(self):
        self.start()
        self.ep.take_setup()
        self.ep.send(REJ_REQ, ie(IE_CAUSE, b"\x01\x15\x00\x00\x00"))   # call rejected
        rc, out = self.finish()
        self.assertEqual(rc, 1, out)
        self.assertIn("rejected from the line (cause 21)", out)

    def test_terminal_hangs_up(self):
        self.start("--hold", "30")
        self.ep.take_setup()
        self.ep.answer()
        self.ep.clock()
        self.ep.send(DISC_REQ, ie(IE_CAUSE, b"\x01\x10\x00\x00\x00"))
        self.assertEqual(self.ep.recv()[0], REL_REQ)
        self.ep.send(REL_CNF)
        rc, out = self.finish()
        self.assertEqual(rc, 0, out)
        self.assertIn("disconnect from the line (cause 16)", out)

    def test_options(self):
        for bad in (["--ppp", "--voice"], ["--ppp", "--send", "x"], ["--frame-size", "0"]):
            p = subprocess.run([sys.executable, CALL, "--to", "1", *bad], capture_output=True)
            self.assertEqual(p.returncode, 2, bad)


@unittest.skipUnless(sys.platform.startswith("linux"), "the PPP bridge uses a pty")
class CcCallPppTest(CallTestBase):
    """--ppp: the call carries PPP between the line and pppd on a pty here."""

    def pppd(self, script):
        fake = self.path("fake-pppd.py")
        with open(fake, "w") as f:
            f.write(script)
        return ["--ppp", "--pppd", sys.executable, "--pppd-options", f"{fake} {{tty}}"]

    def test_ppp_frames_through_pppd(self):
        self.start(*self.pppd(FAKE_PPPD))
        self.ep.take_setup()
        self.ep.answer()
        lcp = bytes.fromhex("ff03c021010100040506")
        enc, dec = cc.HdlcEncoder(), cc.HdlcDecoder()
        enc.frame(cc.with_fcs(lcp))
        back = []
        for _ in range(100):
            back += dec.feed(self.ep.clock(enc.octets(160)))
            if back:
                break
        self.assertEqual(back, [cc.with_fcs(lcp)])
        self.ep.send(DISC_REQ, ie(IE_CAUSE, b"\x01\x10\x00\x00\x00"))
        self.assertEqual(self.ep.recv()[0], REL_REQ)
        self.ep.send(REL_CNF)
        rc, out = self.finish()
        self.assertEqual(rc, 0, out)
        self.assertIn("PPP frames 1 in and 1 out", out)

    def test_pppd_exit_hangs_up(self):
        self.start(*self.pppd("import sys\nsys.exit(3)\n"))
        self.ep.take_setup()
        self.ep.answer()
        self.ep.hang_up_expected()
        rc, out = self.finish()
        self.assertEqual(rc, 0, out)
        self.assertIn("pppd exited with 3, hanging up", out)


if __name__ == "__main__":
    unittest.main()
