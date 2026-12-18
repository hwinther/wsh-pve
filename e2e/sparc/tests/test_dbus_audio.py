# SPDX-License-Identifier: GPL-3.0-only
"""dbus_audio.py: the D-Bus wire format, the PCM-to-wav conversion, finding the bus in a QEMU command line,
and a whole capture against a fake bus and QEMU on Unix sockets (no QEMU, no dbus-daemon; Linux only):
the handshakes, RegisterOutListener with the fd, QEMU's Properties.GetAll on the listener, Init, SetVolume
and the PCM of a 400 Hz square wave measured by wavcheck, a refused registration, a silent guest. And the
input side (ToneSource, audio_feed): the waves and formats it answers QEMU's reads with, a wav resampled,
and a whole feed against a fake QEMU that records, on a bus and peer to peer, and a refusal.

    cd e2e/sparc && python3 -m unittest -v tests/test_dbus_audio.py
"""
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import dbus_audio as d  # noqa: E402

UNIX = hasattr(socket, "AF_UNIX") and hasattr(socket, "send_fds") and hasattr(socket, "SCM_CREDENTIALS")


class Wire(unittest.TestCase):
    def test_signatures(self):
        self.assertEqual(d.split_signature("a{sv}ia(ii)yv"), ["a{sv}", "i", "a(ii)", "y", "v"])
        with self.assertRaises(ValueError):
            d.split_signature("a(ii")

    def test_message_round_trip(self):
        m = d.Message(d.METHOD_CALL, d.NO_REPLY_EXPECTED, 7,
                      {"path": "/org/qemu/Display1/AudioOutListener", "member": "Init", "destination": ":1.4"},
                      [2 ** 40, 16, True, False, 48000, 2, 4, 192000, False], "tybbuyuub")
        for little in (True, False):
            m.little = little
            data = m.encode()
            self.assertEqual(d.message_size(data[:16]), len(data))
            back = d.Message.decode(data)
            self.assertEqual((back.type, back.flags, back.serial, back.member, back.path, back.destination),
                             (d.METHOD_CALL, d.NO_REPLY_EXPECTED, 7, "Init", m.path, ":1.4"))
            self.assertEqual(back.body, m.body)

    def test_containers(self):
        body = [{"Interfaces": ("as", ["a", "bc"]), "n": ("u", 5)}, b"\x00\x01\xff", [(1, ("s", "x"))], ("t", 3)]
        data = d.Message(d.METHOD_RETURN, fields={"reply_serial": 3}, body=body, signature="a{sv}aya(yv)v").encode()
        back = d.Message.decode(data)
        self.assertEqual(back.reply_serial, 3)
        self.assertEqual(back.body, body[:2] + [[(1, ("s", "x"))], ("t", 3)])

    def test_unix_address(self):
        self.assertEqual(d.unix_address("unix:path=/run/wsh-dbus-display/9001.sock"), "/run/wsh-dbus-display/9001.sock")
        self.assertEqual(d.unix_address("unix:guid=ab,path=/x.sock"), "/x.sock")
        with self.assertRaises(d.DBusError):
            d.unix_address("tcp:host=localhost,port=1")

    def test_bus_from_args(self):
        args = ["/usr/bin/kvm", "-id", "9001", "-display",
                "dbus,addr=unix:path=/run/wsh-dbus-display/9001.sock,audiodev=dbus-backend0",
                "-audiodev", "dbus,id=dbus-backend0,out.frequency=48000"]
        self.assertEqual(d.audio_bus_from_args(args), ("unix:path=/run/wsh-dbus-display/9001.sock", True))
        self.assertEqual(d.audio_bus_from_args(args[:5]), ("unix:path=/run/wsh-dbus-display/9001.sock", False))
        self.assertEqual(d.audio_bus_from_args(["kvm", "-vnc", "unix:/x"]), (None, False))


def square(freq=400, seconds=1.0, rate=48000, amp=8000):
    """16-bit stereo PCM of a square wave."""
    half = rate / (2 * freq)
    out = bytearray()
    for i in range(int(seconds * rate)):
        v = amp if int(i / half) % 2 == 0 else -amp
        out += struct.pack("<hh", v, v)
    return bytes(out)


class Wav(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        for f in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def stream(self, data, **fmt):
        st = d.Stream(1)
        st.fmt = {"bits": 16, "signed": True, "float": False, "freq": 8000, "channels": 1,
                  "bytes_per_frame": 2, "bytes_per_second": 16000, "big_endian": False, **fmt}
        st.chunks, st.bytes = [data], len(data)
        return st

    def samples(self, st):
        import wavcheck

        path = d.pcm_to_wav(st, os.path.join(self.dir, "x.wav"))
        return wavcheck.read_interleaved(path)

    def test_formats(self):
        rate, ch, s = self.samples(self.stream(struct.pack("<3h", 0, 16384, -32768)))
        self.assertEqual((rate, ch), (8000, 1))
        self.assertEqual(s, [0.0, 0.5, -1.0])
        _, _, s = self.samples(self.stream(struct.pack(">2h", 16384, -16384), big_endian=True))
        self.assertEqual(s, [0.5, -0.5])
        _, _, s = self.samples(self.stream(struct.pack("<2H", 32768, 0), signed=False))
        self.assertEqual(s, [0.0, -1.0])
        _, _, s = self.samples(self.stream(bytes([0, 64, 192]), bits=8, signed=True))
        self.assertEqual(s, [0.0, 0.5, -0.5])
        _, _, s = self.samples(self.stream(struct.pack("<2f", 0.5, -1.0), bits=32, float=True))
        self.assertAlmostEqual(s[0], 0.5, 3)
        self.assertAlmostEqual(s[1], -1.0, 3)

    def test_analyse_tone_and_no_audio(self):
        cap = d.Capture()
        cap.start, cap.end = 0.0, 2.0
        st = cap.stream(5)
        st.fmt = {"bits": 16, "signed": True, "float": False, "freq": 48000, "channels": 2,
                  "bytes_per_frame": 4, "bytes_per_second": 192000, "big_endian": False}
        pcm = square(400, 1.0)
        st.chunks = [pcm[i:i + 1920] for i in range(0, len(pcm), 1920)]
        st.times = [0.1 + 0.01 * i for i in range(len(st.chunks))]
        st.bytes, st.enabled = len(pcm), True
        r = d.analyse(cap, 400, 1.0, -20)
        self.assertTrue(r["sound"], r)
        self.assertEqual(r["tones"][0]["freq_hz"], 400.0)
        self.assertEqual(r["check"], {"ok": True, "reasons": []})
        self.assertEqual(r["streams"][0]["format"], "16-bit signed 48000 Hz 2 ch")
        self.assertEqual(r["streams"][0]["pcm_s"], 1.0)
        self.assertNotIn("half_hist", r["longest_burst"])
        self.assertTrue(r["same_channels"])
        empty = d.Capture()
        empty.start, empty.end = 0.0, 1.0
        empty.stream(5).enabled = False
        r = d.analyse(empty, 400)
        self.assertFalse(r["sound"])
        self.assertIn("no audio", r["verdict"])
        self.assertFalse(r["check"]["ok"])


class Samples(unittest.TestCase):
    """ToneSource.samples(): the waves, levels and formats QEMU may ask for, and a wav resampled."""

    def src(self, **kw):
        s = d.ToneSource(None, **kw)
        return s

    def fmt(self, s, sid=1, **f):
        s.streams[sid] = {"bits": 16, "signed": True, "float": False, "freq": 44100, "channels": 2,
                          "big_endian": sys.byteorder == "big", "frame": 0, **f}

    def test_square_as_the_lab_feeds_it(self):
        s = self.src(hz=400)
        self.fmt(s)
        data = struct.unpack("=" + "h" * 882, s.samples(1, 1764))  # 10 ms
        self.assertEqual(set(data), {8191, -8191})  # a quarter of full scale, -12 dBFS
        self.assertEqual(data[0], data[1])  # both channels
        half = 44100 / 800  # 55.125 frames
        self.assertEqual(data[2 * 55], 8191)
        self.assertEqual(data[2 * 56], -8191)
        more = struct.unpack("=" + "h" * 882, s.samples(1, 1764))  # the phase goes on
        self.assertEqual(more[0], 8191 if int(441 / half) % 2 == 0 else -8191)

    def test_sine_silence_and_formats(self):
        s = self.src(hz=1000, level=1.0, wave="sine")
        self.fmt(s, channels=1, freq=8000)
        data = struct.unpack("=8h", s.samples(1, 16))
        self.assertEqual(data[0], 0)
        self.assertEqual(data[2], 32767)  # a quarter period: the peak
        self.assertEqual(data[6], -32767)
        s = self.src(wave="silence")
        self.fmt(s, bits=8, signed=False, channels=1)
        self.assertEqual(s.samples(1, 4), bytes([128] * 4))
        s = self.src(level=0.5)
        self.fmt(s, bits=32, float=True, channels=1)
        self.assertEqual(struct.unpack("=2f", s.samples(1, 8)), (0.5, 0.5))
        s = self.src(level=0.5)
        self.fmt(s, big_endian=sys.byteorder != "big", channels=1)
        self.assertEqual(s.samples(1, 2), struct.pack(">h" if sys.byteorder == "little" else "<h", 16383))
        with self.assertRaises(ValueError):
            self.src(wave="triangle")

    def test_wav_resampled_and_padded(self):
        s = self.src(pcm=(8000, 2, [0.5, -0.5, 0.25, -0.25]))  # two stereo frames at 8 kHz
        self.fmt(s, freq=16000)
        data = struct.unpack("=12h", s.samples(1, 24))  # six frames at 16 kHz
        self.assertEqual(data[:8], (16383, -16383, 16383, -16383, 8191, -8191, 8191, -8191))
        self.assertEqual(data[8:], (0, 0, 0, 0))  # after its end: silence, counted
        self.assertEqual(s.stats["padded_frames"], 2)
        m = self.src(pcm=(8000, 1, [1.0]))  # mono into both channels, clipped to full scale
        self.fmt(m, freq=8000)
        self.assertEqual(struct.unpack("=2h", m.samples(1, 4)), (32767, 32767))


# --- a fake bus with a fake QEMU on it ----------------------------------------------------------------

class FdConnection(d.Connection):
    """The server's side: takes fds with the bytes."""

    def __init__(self, sock):
        super().__init__(sock)
        self.fds = []

    def _recv(self, deadline):
        self.sock.settimeout(max(0.01, deadline - time.monotonic()))
        data, fds, _, _ = socket.recv_fds(self.sock, 1 << 16, 8)
        if not data:
            raise ConnectionError("closed")
        self.fds += fds
        self.buf += data

    def serve_auth(self, unix_fds=False):
        deadline = time.monotonic() + 5
        while not self.buf:
            self._recv(deadline)
        assert self.buf[0] == 0, self.buf
        del self.buf[0]
        line = self._line(deadline)
        assert line.startswith("AUTH EXTERNAL "), line
        self.sock.sendall(b"OK 0123456789abcdef0123456789abcdef\r\n")
        while True:
            line = self._line(deadline)
            if line == "BEGIN":
                return
            assert line == "NEGOTIATE_UNIX_FD" and unix_fds, line
            self.sock.sendall(b"AGREE_UNIX_FD\r\n")


class FakeQemu(threading.Thread):
    """`mode`: play (a 1 s 400 Hz square wave), silent (registers, sends no PCM), refuse."""

    def __init__(self, path, mode):
        super().__init__(daemon=True)
        self.mode, self.error, self.getall = mode, None, None
        self.srv = socket.socket(socket.AF_UNIX)
        self.srv.bind(path)
        self.srv.listen(1)

    def run(self):
        self.socks = [self.srv]
        try:
            self.serve()
        except Exception as e:  # reported by the test
            self.error = e
        finally:
            for s in self.socks:
                s.close()

    def serve(self):
        s, _ = self.srv.accept()
        self.socks.append(s)
        bus = FdConnection(s)
        bus.serve_auth(unix_fds=True)
        while True:
            m = bus.receive(time.monotonic() + 5)
            if m.member == "Hello":
                bus.send(d.Message(d.METHOD_RETURN, fields={"reply_serial": m.serial}, body=[":1.9"], signature="s"))
                bus.send(d.Message(d.SIGNAL, fields={"path": "/org/freedesktop/DBus", "member": "NameAcquired",
                                                     "interface": "org.freedesktop.DBus"},
                                   body=[":1.9"], signature="s"))
            elif m.member == "RegisterOutListener":
                break
        assert m.unix_fds == 1 and m.body == [0] and len(bus.fds) == 1, (m.fields, bus.fds)
        fd = bus.fds.pop()
        if self.mode == "refuse":
            os.close(fd)
            bus.send(d.Message(d.ERROR, body=["`:1.9` is already registered!"], signature="s",
                               fields={"reply_serial": m.serial, "error_name": "org.qemu.Display1.Error.Invalid"}))
            time.sleep(1)
            return
        bus.send(d.Message(d.METHOD_RETURN, fields={"reply_serial": m.serial}))
        peer = d.Connection(socket.socket(fileno=fd))
        self.socks.append(peer.sock)
        FdConnection.serve_auth(peer)
        # as GDBusProxy's init in QEMU's main loop: GetAll, waiting for the answer
        serial = peer.call(None, d.LISTENER_PATH, "org.freedesktop.DBus.Properties", "GetAll", "s", [d.LISTENER_IFACE])
        self.getall = peer.wait_reply(serial, time.monotonic() + 5).body
        nr = d.NO_REPLY_EXPECTED
        peer.call(None, d.LISTENER_PATH, d.LISTENER_IFACE, "Init", "tybbuyuub",
                  [77, 16, True, False, 48000, 2, 4, 192000, False], flags=nr)
        peer.call(None, d.LISTENER_PATH, d.LISTENER_IFACE, "SetEnabled", "tb", [77, True], flags=nr)
        peer.call(None, d.LISTENER_PATH, d.LISTENER_IFACE, "SetVolume", "tbay", [77, False, b"\xff\xc0"], flags=nr)
        if self.mode == "play":
            pcm = square(400, 1.0)
            for i in range(0, len(pcm), 1920):  # 10 ms blocks, a little faster than real time
                peer.call(None, d.LISTENER_PATH, d.LISTENER_IFACE, "Write", "tay", [77, pcm[i:i + 1920]], flags=nr)
                time.sleep(0.002)
        # until the listener goes, as QEMU's "closed" callback
        try:
            while True:
                peer.receive(time.monotonic() + 10)
        except (ConnectionError, OSError):
            pass


@unittest.skipUnless(UNIX, "Unix sockets with fd and credential passing (Linux)")
class FakeCapture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "bus.sock")

    def tearDown(self):
        if os.path.exists(self.path):
            os.unlink(self.path)
        os.rmdir(self.dir)

    def fake(self, mode):
        q = FakeQemu(self.path, mode)
        q.start()
        return q

    def test_capture_a_tone(self):
        q = self.fake("play")
        cap = d.capture("unix:path=" + self.path, 1.5)
        q.join(5)
        self.assertIsNone(q.error)
        self.assertEqual(q.getall, [{"Interfaces": ("as", [])}])
        r = d.analyse(cap, 400, 1.0)
        self.assertEqual(r["check"], {"ok": True, "reasons": []}, r)
        st = r["streams"][0]
        self.assertEqual((st["id"], st["enabled"], st["guest_mute"], st["guest_volume"], st["pcm_s"]),
                         (77, True, False, [255, 192], 1.0))
        self.assertEqual(st["writes"], 100)
        self.assertLess(st["max_write_gap_ms"], 500)
        self.assertNotIn("notes", r)

    def test_silent_guest(self):
        q = self.fake("silent")
        cap = d.capture("unix:path=" + self.path, 0.5)
        q.join(5)
        self.assertIsNone(q.error)
        r = d.analyse(cap)
        self.assertFalse(r["sound"])
        self.assertEqual(r["streams"][0]["writes"], 0)
        self.assertIn("no voice played", r["verdict"])

    def test_refused(self):
        q = self.fake("refuse")
        t0 = time.monotonic()
        with self.assertRaisesRegex(d.DBusError, "already registered"):
            d.capture("unix:path=" + self.path, 5)
        self.assertLess(time.monotonic() - t0, 4)
        q.join(5)
        self.assertIsNone(q.error)


class FakeQemuIn(threading.Thread):
    """QEMU's side of an input listener, on a bus (`path`: Hello, then RegisterInListener to org.qemu)
    or peer to peer (`sock`: the display connection itself). `mode`: read (Init, SetEnabled, then
    `reads` synchronous Reads of 10 ms each, waiting for every answer, as dbus_read()), refuse."""

    def __init__(self, mode, path=None, sock=None, reads=40, size=1764):
        super().__init__(daemon=True)
        self.mode, self.reads, self.size = mode, reads, size
        self.error, self.dest, self.got = None, "unset", []
        self.srv, self.sock = None, sock
        if path:
            self.srv = socket.socket(socket.AF_UNIX)
            self.srv.bind(path)
            self.srv.listen(1)

    def run(self):
        self.socks = [s for s in (self.srv, self.sock) if s]
        try:
            self.serve()
        except Exception as e:  # reported by the test
            self.error = e
        finally:
            for s in self.socks:
                s.close()

    def serve(self):
        if self.srv:
            s, _ = self.srv.accept()
            self.socks.append(s)
        else:
            s = self.sock
        bus = FdConnection(s)
        bus.serve_auth(unix_fds=True)
        while True:
            m = bus.receive(time.monotonic() + 5)
            if m.member == "Hello":
                bus.send(d.Message(d.METHOD_RETURN, fields={"reply_serial": m.serial}, body=[":1.9"], signature="s"))
            elif m.member == "RegisterInListener":
                break
        self.dest = m.destination
        assert (m.path, m.interface, m.unix_fds) == (d.AUDIO_PATH, d.AUDIO_IFACE, 1), m.fields
        fd = bus.fds.pop()
        if self.mode == "refuse":
            os.close(fd)
            bus.send(d.Message(d.ERROR, body=["`p2p` is already registered!"], signature="s",
                               fields={"reply_serial": m.serial, "error_name": "org.qemu.Display1.Error.Invalid"}))
            time.sleep(1)
            return
        peer = d.Connection(socket.socket(fileno=fd))
        self.socks.append(peer.sock)
        FdConnection.serve_auth(peer)
        serial = peer.call(None, d.IN_LISTENER_PATH, "org.freedesktop.DBus.Properties", "GetAll", "s",
                           [d.IN_LISTENER_IFACE])
        self.getall = peer.wait_reply(serial, time.monotonic() + 5).body
        bus.send(d.Message(d.METHOD_RETURN, fields={"reply_serial": m.serial}))
        nr = d.NO_REPLY_EXPECTED
        peer.call(None, d.IN_LISTENER_PATH, d.IN_LISTENER_IFACE, "Init", "tybbuyuub",
                  [55, 16, True, False, 44100, 2, 4, 176400, False], flags=nr)
        peer.call(None, d.IN_LISTENER_PATH, d.IN_LISTENER_IFACE, "SetEnabled", "tb", [55, True], flags=nr)
        for _ in range(self.reads):
            serial = peer.call(None, d.IN_LISTENER_PATH, d.IN_LISTENER_IFACE, "Read", "tt", [55, self.size])
            self.got.append(peer.wait_reply(serial, time.monotonic() + 5).body[0])
            time.sleep(0.01)
        try:
            while True:
                peer.receive(time.monotonic() + 10)
        except (ConnectionError, OSError):
            pass


@unittest.skipUnless(UNIX, "Unix sockets with fd and credential passing (Linux)")
class FakeFeed(unittest.TestCase):
    """ToneSource against a fake QEMU that records: on a bus (a PVE VM) and peer to peer (a lab VM)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "bus.sock")

    def tearDown(self):
        if os.path.exists(self.path):
            os.unlink(self.path)
        os.rmdir(self.dir)

    def check_tone(self, q, src):
        pcm = b"".join(q.got)
        self.assertEqual(len(pcm), 40 * 1764)
        left = struct.unpack("<" + "h" * (len(pcm) // 2), pcm)[::2]
        changes = sum(1 for a, b in zip(left, left[1:]) if (a < 0) != (b < 0))
        self.assertAlmostEqual(changes / 2 / (len(left) / 44100), 400, delta=15)
        r = src.summary()
        self.assertEqual((r["reads"], r["bytes"], r["format"], r["input_opened"], r["input_enabled"], r["sent_s"]),
                         (40, 40 * 1764, "16-bit signed 44100 Hz 2 ch", True, True, 0.4))
        self.assertTrue(r["registered"])
        self.assertLess(r["first_read_at_s"], r["last_read_at_s"])
        self.assertNotIn("error", r)

    def test_feed_on_a_bus(self):
        q = FakeQemuIn("read", path=self.path)
        q.start()
        src = d.ToneSource.on_bus("unix:path=" + self.path, hz=400).start()
        for _ in range(100):
            if len(q.got) == 40 and src.stats.get("registered"):
                break
            time.sleep(0.05)
        src.stop()
        q.join(5)
        self.assertIsNone(q.error)
        self.assertEqual(q.dest, "org.qemu")
        self.assertEqual(q.getall, [{"Interfaces": ("as", [])}])
        self.check_tone(q, src)

    def test_feed_peer_to_peer(self):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        q = FakeQemuIn("read", sock=theirs)
        q.start()
        src = d.ToneSource(ours, hz=400).start()
        for _ in range(100):
            if len(q.got) == 40:
                break
            time.sleep(0.05)
        time.sleep(0.1)
        src.stop()
        q.join(5)
        self.assertIsNone(q.error)
        self.assertIsNone(q.dest)
        self.check_tone(q, src)

    def test_refused(self):
        q = FakeQemuIn("refuse", path=self.path)
        q.start()
        t0 = time.monotonic()
        with self.assertRaisesRegex(d.DBusError, "already registered"):
            d.ToneSource.on_bus("unix:path=" + self.path).start()
        self.assertLess(time.monotonic() - t0, 4)
        q.join(5)
        self.assertIsNone(q.error)


if __name__ == "__main__":
    unittest.main()
