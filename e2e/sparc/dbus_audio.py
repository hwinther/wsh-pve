# Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
# SPDX-License-Identifier: GPL-3.0-only
"""Record what a running QEMU plays through its D-Bus audio backend (`-audiodev dbus`, tied to
`-display dbus`; qemu-server's `audio0: ...,driver=dbus` with `vga: ...,display=dbus`), and measure it
with wavcheck.py. Standard library only: a minimal D-Bus client for the few calls this needs.

QEMU exports org.qemu.Display1.Audio on the VM's own bus (wsh-dbus-display@<vmid>.service,
`unix:path=/run/wsh-dbus-display/<vmid>.sock`). A client calls RegisterOutListener with one end of a
socket pair; QEMU runs a peer-to-peer D-Bus connection on it (QEMU is the server and authenticates
the client) and calls the client's /org/qemu/Display1/AudioOutListener there: Init (the stream's
format), SetEnabled, SetVolume (the guest mixer's volume and mute, passed separately from the
samples) and Write (PCM, only while a voice plays). See QEMU's ui/dbus-display1.xml and
audio/dbusaudio.c.

QEMU keeps one listener per bus connection (keyed by the sender's unique name) and sends every Write
to all of them without waiting, so a capture listens next to a streaming client (Wolf's
qemudbusaudiosrc, qemu-rdp) without taking anything from it, and goes away when its connection
closes. QEMU sets up its end of the peer connection synchronously in its main loop (the handshake
and a Properties.GetAll on the listener): this client answers both at once, and closing the socket
(on any error, or when the process dies) ends QEMU's wait at once.

    capture(address, seconds)       -> a Capture (the streams, their PCM, arrival times)
    ToneSource(sock, hz).start()    -> a square wave into the guest's recording (peer to peer)
    ToneSource.on_bus(address, ...) -> the same on a VM's display bus (a tone, silence or a wav)
    analyse(capture, ...)           -> a small dict: format, volume, level, tones, the square wave
"""
import array
import math
import os
import re
import select
import socket
import struct
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# wavcheck.py sits next to this file in the lab image and the wsh-lab package; in the repository it
# is in e2e/audio (as for scenarios/_sound.py)
for _d in (HERE, os.path.join(HERE, "..", "audio")):
    if os.path.isfile(os.path.join(_d, "wavcheck.py")) and _d not in sys.path:
        sys.path.append(_d)

AUDIO_PATH = "/org/qemu/Display1/Audio"
AUDIO_IFACE = "org.qemu.Display1.Audio"
LISTENER_PATH = "/org/qemu/Display1/AudioOutListener"
LISTENER_IFACE = "org.qemu.Display1.AudioOutListener"
SETUP_TIMEOUT = 5.0  # seconds for the bus, the registration and QEMU's side of the peer connection
MAX_MESSAGE = 128 << 20  # the D-Bus limit
LISTENER_XML = f"""<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
  <interface name="{LISTENER_IFACE}">
    <method name="Init">
{"".join(f'      <arg type="{t}" direction="in"/>{chr(10)}' for t in "tybbuyuub")}    </method>
    <method name="Fini"><arg type="t" direction="in"/></method>
    <method name="SetEnabled"><arg type="t" direction="in"/><arg type="b" direction="in"/></method>
    <method name="SetVolume">
      <arg type="t" direction="in"/><arg type="b" direction="in"/><arg type="ay" direction="in"/>
    </method>
    <method name="Write"><arg type="t" direction="in"/><arg type="ay" direction="in"/></method>
    <property name="Interfaces" type="as" access="read"/>
  </interface>
</node>
"""


class DBusError(RuntimeError):
    pass


# --- the wire format -------------------------------------------------------------------------------

ALIGN = {"y": 1, "b": 4, "n": 2, "q": 2, "i": 4, "u": 4, "x": 8, "t": 8, "d": 8, "h": 4, "s": 4, "o": 4,
         "g": 1, "a": 4, "(": 8, "{": 8, "v": 1}
FIXED = {"y": "B", "b": "I", "n": "h", "q": "H", "i": "i", "u": "I", "x": "q", "t": "Q", "d": "d", "h": "I"}
METHOD_CALL, METHOD_RETURN, ERROR, SIGNAL = 1, 2, 3, 4
NO_REPLY_EXPECTED = 0x1
FIELD_CODES = {"path": (1, "o"), "interface": (2, "s"), "member": (3, "s"), "error_name": (4, "s"),
               "reply_serial": (5, "u"), "destination": (6, "s"), "sender": (7, "s"), "signature": (8, "g"),
               "unix_fds": (9, "u")}
FIELD_NAMES = {code: name for name, (code, _) in FIELD_CODES.items()}


def split_signature(sig):
    """'a{sv}ia(ii)' -> ['a{sv}', 'i', 'a(ii)']: the complete types in a signature."""
    out, i = [], 0
    while i < len(sig):
        j = _type_end(sig, i)
        out.append(sig[i:j])
        i = j
    return out


def _type_end(sig, i):
    c = sig[i]
    if c == "a":
        return _type_end(sig, i + 1)
    if c in "({":
        depth, j = 0, i
        while j < len(sig):
            if sig[j] in "({":
                depth += 1
            elif sig[j] in ")}":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        raise ValueError(f"unbalanced signature {sig!r}")
    if c not in ALIGN:
        raise ValueError(f"unknown type {c!r} in {sig!r}")
    return i + 1


class Writer:
    def __init__(self, little=True):
        self.buf, self.e = bytearray(), "<" if little else ">"

    def pad(self, n):
        self.buf += b"\0" * (-len(self.buf) % n)

    def put(self, t, v):
        c = t[0]
        self.pad(ALIGN[c])
        if c in FIXED:
            self.buf += struct.pack(self.e + FIXED[c], int(v) if c != "d" else float(v))
        elif c in "so":
            b = v.encode()
            self.buf += struct.pack(self.e + "I", len(b)) + b + b"\0"
        elif c == "g":
            b = v.encode()
            self.buf += bytes([len(b)]) + b + b"\0"
        elif c == "v":
            sig, val = v
            self.put("g", sig)
            self.put(sig, val)
        elif c == "(":
            for st, sv in zip(split_signature(t[1:-1]), v):
                self.put(st, sv)
        elif c == "a":
            et = t[1:]
            at = len(self.buf)
            self.buf += b"\0\0\0\0"
            self.pad(ALIGN[et[0]])
            start = len(self.buf)
            if et == "y":
                self.buf += bytes(v)
            elif et[0] == "{":
                kt, vt = split_signature(et[1:-1])
                for k, val in (v.items() if isinstance(v, dict) else v):
                    self.pad(8)
                    self.put(kt, k)
                    self.put(vt, val)
            else:
                for x in v:
                    self.put(et, x)
            struct.pack_into(self.e + "I", self.buf, at, len(self.buf) - start)
        else:
            raise ValueError(f"can't marshal {t!r}")

    def put_all(self, sig, values):
        for t, v in zip(split_signature(sig), values):
            self.put(t, v)
        return self


class Reader:
    """Values of a message, aligned to the start of `data` (a message starts 8-aligned, so does its body)."""

    def __init__(self, data, pos, little):
        self.d, self.p, self.e = data, pos, "<" if little else ">"

    def align(self, n):
        self.p += -self.p % n

    def get(self, t):
        c = t[0]
        self.align(ALIGN[c])
        if c in FIXED:
            f = self.e + FIXED[c]
            v = struct.unpack_from(f, self.d, self.p)[0]
            self.p += struct.calcsize(f)
            return bool(v) if c == "b" else v
        if c in "so":
            n = struct.unpack_from(self.e + "I", self.d, self.p)[0]
            v = bytes(self.d[self.p + 4:self.p + 4 + n]).decode()
            self.p += 5 + n
            return v
        if c == "g":
            n = self.d[self.p]
            v = bytes(self.d[self.p + 1:self.p + 1 + n]).decode()
            self.p += 2 + n
            return v
        if c == "v":
            sig = self.get("g")
            return sig, self.get(sig)
        if c == "(":
            return tuple(self.get(st) for st in split_signature(t[1:-1]))
        if c == "a":
            n = struct.unpack_from(self.e + "I", self.d, self.p)[0]
            self.p += 4
            et = t[1:]
            self.align(ALIGN[et[0]])
            end = self.p + n
            if end > len(self.d):
                raise DBusError("array runs past the message")
            if et == "y":
                v = bytes(self.d[self.p:end])
                self.p = end
                return v
            if et[0] == "{":
                kt, vt = split_signature(et[1:-1])
                out = {}
                while self.p < end:
                    self.align(8)
                    k = self.get(kt)
                    out[k] = self.get(vt)
                return out
            out = []
            while self.p < end:
                out.append(self.get(et))
            return out
        raise DBusError(f"can't unmarshal {t!r}")

    def get_all(self, sig):
        return [self.get(t) for t in split_signature(sig)]


class Message:
    def __init__(self, mtype, flags=0, serial=0, fields=None, body=(), signature="", little=True):
        self.type, self.flags, self.serial = mtype, flags, serial
        self.fields = dict(fields or {})
        self.body, self.signature, self.little = list(body), signature, little

    def __getattr__(self, name):
        if name in FIELD_CODES:
            return self.fields.get(name)
        raise AttributeError(name)

    def encode(self):
        body = Writer(self.little).put_all(self.signature, self.body).buf if self.signature else b""
        fields = dict(self.fields)
        if self.signature:
            fields["signature"] = self.signature
        w = Writer(self.little)
        w.buf += b"l" if self.little else b"B"
        w.buf += bytes([self.type, self.flags, 1])
        w.put("u", len(body))
        w.put("u", self.serial)
        w.put("a(yv)", [(FIELD_CODES[k][0], (FIELD_CODES[k][1], v)) for k, v in fields.items()])
        w.pad(8)
        return bytes(w.buf) + bytes(body)

    @classmethod
    def decode(cls, data):
        little = data[0:1] == b"l"
        if data[0:1] not in (b"l", b"B"):
            raise DBusError(f"bad endianness byte {data[0:1]!r}")
        r = Reader(data, 4, little)
        r.get("u")  # the body's length: the caller has cut the message to size
        serial = r.get("u")
        fields = {FIELD_NAMES.get(code, code): val for code, (_, val) in r.get("a(yv)")}
        r.align(8)
        m = cls(data[1], data[2], serial, fields, little=little)
        m.signature = fields.get("signature") or ""
        if m.signature:
            m.body = r.get_all(m.signature)
        return m


def message_size(head):
    """The whole message's length from its first 16 bytes."""
    e = "<" if head[0:1] == b"l" else ">"
    body_len, _, fields_len = struct.unpack_from(e + "III", head, 4)
    return 16 + fields_len + (-(16 + fields_len) % 8) + body_len


# --- connections -----------------------------------------------------------------------------------

def unix_address(address):
    """'unix:path=/run/x.sock' -> '/run/x.sock' (the only kind of address this client takes)."""
    m = re.match(r"^unix:(?:.*,)?path=([^,]+)", address or "")
    if not m:
        raise DBusError(f"unsupported D-Bus address {address!r} (only unix:path=...)")
    return m.group(1)


class Connection:
    """One D-Bus connection on a stream socket: the client side of the EXTERNAL handshake, then
    messages. `sock` is an already connected socket (one end of a socket pair)."""

    def __init__(self, sock):
        self.sock, self.buf, self.serial, self.pending = sock, bytearray(), 0, []

    @classmethod
    def open(cls, address, timeout=SETUP_TIMEOUT):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(unix_address(address))
        return cls(s)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv(self, deadline):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("D-Bus: timed out")
        self.sock.settimeout(left)
        data = self.sock.recv(1 << 16)
        if not data:
            raise ConnectionError("D-Bus: the other end closed the connection")
        self.buf += data

    def _line(self, deadline):
        while b"\r\n" not in self.buf:
            if len(self.buf) > 4096:
                raise DBusError("D-Bus: handshake line too long")
            self._recv(deadline)
        line, _, rest = bytes(self.buf).partition(b"\r\n")
        self.buf = bytearray(rest)
        return line.decode("ascii", "replace")

    def authenticate(self, unix_fds=False, timeout=SETUP_TIMEOUT):
        """The credentials byte (with SCM_CREDENTIALS where the platform has it), AUTH EXTERNAL with our
        uid, optionally NEGOTIATE_UNIX_FD, BEGIN. Returns the server's guid."""
        deadline = time.monotonic() + timeout
        creds = getattr(socket, "SCM_CREDENTIALS", None)
        if creds is not None:
            self.sock.sendmsg([b"\0"], [(socket.SOL_SOCKET, creds,
                                         struct.pack("3i", os.getpid(), os.getuid(), os.getgid()))])
        else:
            self.sock.sendall(b"\0")
        self.sock.sendall(b"AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
        line = self._line(deadline)
        if not line.startswith("OK "):
            raise DBusError(f"D-Bus: authentication refused ({line.strip()[:200]})")
        guid = line[3:].strip()
        if unix_fds:
            self.sock.sendall(b"NEGOTIATE_UNIX_FD\r\n")
            line = self._line(deadline)
            if not line.startswith("AGREE_UNIX_FD"):
                raise DBusError(f"D-Bus: no fd passing ({line.strip()[:200]})")
        self.sock.sendall(b"BEGIN\r\n")
        return guid

    def send(self, msg, fds=()):
        if not msg.serial:
            self.serial += 1
            msg.serial = self.serial
        data = msg.encode()
        self.sock.settimeout(SETUP_TIMEOUT)
        if fds:
            socket.send_fds(self.sock, [data], list(fds))
        else:
            self.sock.sendall(data)
        return msg.serial

    def call(self, destination, path, interface, member, signature="", body=(), fds=(), flags=0):
        fields = {"path": path, "interface": interface, "member": member}
        if destination:
            fields["destination"] = destination
        if fds:
            fields["unix_fds"] = len(fds)
        return self.send(Message(METHOD_CALL, flags, fields=fields, body=body, signature=signature), fds)

    def reply(self, call, signature="", body=()):
        if call.flags & NO_REPLY_EXPECTED:
            return
        fields = {"reply_serial": call.serial}
        if call.sender:
            fields["destination"] = call.sender
        self.send(Message(METHOD_RETURN, fields=fields, body=body, signature=signature))

    def error(self, call, name, text):
        if call.flags & NO_REPLY_EXPECTED:
            return
        fields = {"reply_serial": call.serial, "error_name": name}
        if call.sender:
            fields["destination"] = call.sender
        self.send(Message(ERROR, fields=fields, body=[text], signature="s"))

    def receive(self, deadline):
        """The next message, waiting until `deadline` (time.monotonic()); TimeoutError after it."""
        while True:
            if len(self.buf) >= 16:
                n = message_size(self.buf)
                if n > MAX_MESSAGE:
                    raise DBusError(f"D-Bus: a message of {n} bytes")
                if len(self.buf) >= n:
                    data = bytes(self.buf[:n])
                    del self.buf[:n]
                    return Message.decode(data)
            self._recv(deadline)

    def buffered(self):
        """Whether a whole message is already buffered (select() wouldn't see it)."""
        return len(self.buf) >= 16 and len(self.buf) >= message_size(self.buf)

    def wait_reply(self, serial, deadline):
        """The reply to `serial`; other messages are kept in self.pending. An error reply raises."""
        while True:
            m = self.receive(deadline)
            if m.type in (METHOD_RETURN, ERROR) and m.reply_serial == serial:
                if m.type == ERROR:
                    raise DBusError(f"{m.error_name}: {m.body[0] if m.body else ''}")
                return m
            self.pending.append(m)


# --- the capture -----------------------------------------------------------------------------------

class Stream:
    """One of QEMU's output voices (the id is its HWVoiceOut): format, state and what it wrote."""

    def __init__(self, sid):
        self.id, self.fmt, self.enabled, self.mute, self.volume = sid, None, None, None, None
        self.chunks, self.times, self.bytes, self.dropped = [], [], 0, 0

    @property
    def bytes_per_second(self):
        return (self.fmt or {}).get("bytes_per_second") or 0


class Capture:
    def __init__(self):
        self.streams, self.calls, self.start, self.end, self.notes = {}, {}, None, None, []

    def stream(self, sid):
        if sid not in self.streams:
            self.streams[sid] = Stream(sid)
        return self.streams[sid]


def handle(conn, cap, m, max_bytes):
    """One call from QEMU on the peer connection."""
    if m.type != METHOD_CALL:
        return
    member, iface = m.member, m.interface
    cap.calls[member] = cap.calls.get(member, 0) + 1
    if iface == "org.freedesktop.DBus.Properties":
        if member == "GetAll":
            conn.reply(m, "a{sv}", [{"Interfaces": ("as", [])} if m.body and m.body[0] == LISTENER_IFACE else {}])
        elif member == "Get" and len(m.body) == 2 and m.body[1] == "Interfaces":
            conn.reply(m, "v", [("as", [])])
        else:
            conn.error(m, "org.freedesktop.DBus.Error.UnknownProperty", "no such property")
        return
    if iface == "org.freedesktop.DBus.Introspectable" and member == "Introspect":
        conn.reply(m, "s", [LISTENER_XML])
        return
    if iface == "org.freedesktop.DBus.Peer":
        if member == "GetMachineId":
            conn.reply(m, "s", ["0" * 32])
        else:
            conn.reply(m)
        return
    if m.path != LISTENER_PATH or (iface and iface != LISTENER_IFACE):
        conn.error(m, "org.freedesktop.DBus.Error.UnknownMethod", f"no {iface}.{member} at {m.path}")
        return
    b = m.body
    if member == "Write" and len(b) == 2:
        st = cap.stream(b[0])
        if st.bytes + len(b[1]) <= max_bytes:
            st.chunks.append(b[1])
            st.times.append(time.monotonic())
            st.bytes += len(b[1])
        else:
            st.dropped += len(b[1])
    elif member == "Init" and len(b) == 9:
        st = cap.stream(b[0])
        st.fmt = dict(zip(("bits", "signed", "float", "freq", "channels", "bytes_per_frame",
                           "bytes_per_second", "big_endian"), b[1:]))
    elif member == "SetEnabled" and len(b) == 2:
        cap.stream(b[0]).enabled = b[1]
    elif member == "SetVolume" and len(b) == 3:
        st = cap.stream(b[0])
        st.mute, st.volume = b[1], list(b[2])
    elif member == "Fini" and len(b) == 1:
        cap.stream(b[0]).enabled = False
    conn.reply(m)


def capture(address, seconds, max_bytes=None):
    """Listen to QEMU's audio on the bus at `address` for `seconds` and return a Capture. Raises
    DBusError when QEMU refuses the listener (no audio backend on the bus, the bus refuses us)."""
    bus = Connection.open(address)
    peer = None
    ours = theirs = None
    try:
        bus.authenticate(unix_fds=True)
        deadline = time.monotonic() + SETUP_TIMEOUT
        bus.wait_reply(bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                "Hello"), deadline)
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        serial = bus.call("org.qemu", AUDIO_PATH, AUDIO_IFACE, "RegisterOutListener", "h", [0],
                          fds=[theirs.fileno()])
        theirs.close()
        theirs = None
        peer = Connection(ours)
        ours = None
        try:
            # QEMU waits for this in its main loop: no delay between the call and the handshake
            peer.authenticate(timeout=SETUP_TIMEOUT)
        except (OSError, DBusError) as e:
            # QEMU drops the fd when it refuses the call: its error says why
            try:
                bus.wait_reply(serial, time.monotonic() + 2)
            except DBusError as err:
                raise DBusError(f"RegisterOutListener: {err}") from None
            except (OSError, TimeoutError):
                pass
            raise DBusError(f"QEMU's end of the audio listener: {e}") from None
        cap = Capture()
        cap.start = time.monotonic()
        end = cap.start + seconds
        if max_bytes is None:
            max_bytes = int(seconds * 48000 * 8) + (1 << 20)  # 48 kHz 32-bit stereo, and a margin
        registered = False
        while True:
            now = time.monotonic()
            if now >= end:
                break
            ready = []
            if not (peer.buffered() or bus.buffered()):
                ready, _, _ = select.select([peer.sock, bus.sock], [], [], end - now)
            if peer.buffered() or peer.sock in ready:
                try:
                    m = peer.receive(time.monotonic() + SETUP_TIMEOUT)
                except ConnectionError:
                    cap.notes.append("QEMU closed the listener's connection (the VM stopped?)")
                    break
                handle(peer, cap, m, max_bytes)
            if bus.buffered() or bus.sock in ready:
                m = bus.receive(time.monotonic() + SETUP_TIMEOUT)
                if m.type == ERROR and m.reply_serial == serial:
                    raise DBusError(f"RegisterOutListener: {m.error_name}: {m.body[0] if m.body else ''}")
                if m.type == METHOD_RETURN and m.reply_serial == serial:
                    registered = True
        cap.end = time.monotonic()
        if not registered:
            cap.notes.append("no reply to RegisterOutListener (QEMU answers late; the listener worked)"
                             if cap.calls else "no reply to RegisterOutListener and no call from QEMU")
        return cap
    finally:
        for s in (ours, theirs):
            if s is not None:
                s.close()
        if peer is not None:
            peer.close()
        bus.close()


# --- sound into the guest's recording ----------------------------------------------------------------

IN_LISTENER_PATH = "/org/qemu/Display1/AudioInListener"
IN_LISTENER_IFACE = "org.qemu.Display1.AudioInListener"
WAVES = ("square", "sine", "silence")


class ToneSource:
    """Feed QEMU's audio input, for a guest that records (`-audiodev dbus` with a D-Bus display): a
    square wave (the default), a sine, silence, or PCM from a wav file. `sock` is a connection to the
    D-Bus display: the lab's end of a peer-to-peer connection that QEMU took with QMP add_client
    (`-display dbus,p2p=yes`), or, with `bus=True` (on_bus()), a connection to the VM's display bus
    (qemu-server's `-display dbus,addr=...`; QEMU is `org.qemu` there). On it this registers an
    AudioInListener (RegisterInListener with one end of a socket pair, the listener runs on the
    other) and answers QEMU's Read calls in the stream's format (Init), the phase carried from one
    Read to the next. QEMU calls Read synchronously from its main loop and waits for the answer, so
    the answers come at once, from a thread of their own: the source can't underrun.

    QEMU keeps one input listener per connection (per bus name; one in all on a peer-to-peer
    display) and asks them in turn for each read, taking the first answer: with two input listeners
    on a bus, only one is heard (audio/dbusaudio.c, dbus_read()).

        src = ToneSource(sock, hz=400).start()   ...   src.stop(); src.stats; src.summary()
    """

    def __init__(self, sock, hz=400, level=0.25, wave="square", pcm=None, bus=False):
        if wave not in WAVES:
            raise ValueError(f"wave {wave!r}: one of {', '.join(WAVES)}")
        self.sock, self.hz, self.level, self.wave, self.bus = sock, float(hz), level, wave, bus
        self.pcm = pcm  # (rate, channels, interleaved floats in -1..1), e.g. wavcheck.read_interleaved()
        self.streams, self.error = {}, None
        self.stats = {"reads": 0, "bytes": 0, "asked_bytes": 0, "padded_frames": 0, "calls": {}}
        self.read_times = []
        self.main = self.peer = self.thread = None
        self.stopping = False
        self.t0 = self.t_end = None

    @classmethod
    def on_bus(cls, address, **kw):
        """A source on the D-Bus display bus at `address` (`unix:path=...`)."""
        return cls(Connection.open(address).sock, bus=True, **kw)

    def start(self):
        import threading
        self.main = Connection(self.sock)
        ours = theirs = None
        try:
            self.main.authenticate(unix_fds=True)
            dest = None
            if self.bus:
                self.main.wait_reply(self.main.call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                    "org.freedesktop.DBus", "Hello"),
                                     time.monotonic() + SETUP_TIMEOUT)
                dest = "org.qemu"
            ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
            serial = self.main.call(dest, AUDIO_PATH, AUDIO_IFACE, "RegisterInListener", "h", [0],
                                    fds=[theirs.fileno()])
            theirs.close()
            theirs = None
            self.peer = Connection(ours)
            ours = None
            try:
                # QEMU sets up its end at once, in its main loop: no delay before the handshake
                self.peer.authenticate(timeout=SETUP_TIMEOUT)
            except (OSError, DBusError) as e:
                # QEMU drops the fd when it refuses the call: its error says why
                try:
                    self.main.wait_reply(serial, time.monotonic() + 2)
                except DBusError as err:
                    raise DBusError(f"RegisterInListener: {err}") from None
                except (OSError, TimeoutError):
                    pass
                raise DBusError(f"QEMU's end of the audio input listener: {e}") from None
        except BaseException:
            for c in (self.peer, self.main):
                if c is not None:
                    c.close()
            raise
        finally:
            for s in (ours, theirs):
                if s is not None:
                    s.close()
        self.serial = serial
        self.t0 = time.monotonic()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.stopping = True
        if self.t_end is None and self.t0 is not None:
            self.t_end = time.monotonic()
        for c in (self.peer, self.main):
            if c is not None:
                c.close()
        if self.thread is not None:
            self.thread.join(5)

    def value(self, k, rate, c):
        """Sample `k` (frames since the stream began) of channel `c` at `rate`, in -1..1."""
        if self.pcm is not None:
            src_rate, src_ch, data = self.pcm
            j = int(k * src_rate / rate)  # nearest earlier sample: no filter, the guest's rate is lower anyway
            if j * src_ch >= len(data):
                return None
            return data[j * src_ch + min(c, src_ch - 1)]
        if self.wave == "silence":
            return 0.0
        if self.wave == "sine":
            return self.level * math.sin(2 * math.pi * self.hz * k / rate)
        half_period = rate / (2 * self.hz)
        return self.level if int(k / half_period) % 2 == 0 else -self.level

    def samples(self, sid, size):
        """`size` bytes of the source in stream `sid`'s format (16-bit signed if Init hasn't come)."""
        f = self.streams.setdefault(sid, {"bits": 16, "signed": True, "float": False, "channels": 2,
                                          "freq": 44100, "big_endian": False, "frame": 0})
        bits, ch = f["bits"], max(1, f["channels"])
        width = bits // 8
        frames = size // (width * ch)
        code = {8: "b", 16: "h", 32: "i"}.get(bits, "h")
        if f["float"]:
            code = "f"
        elif not f["signed"]:
            code = code.upper()
        full = (1 << (bits - 1)) - 1
        rate = f["freq"] or 44100
        out = array.array(code)
        n = f["frame"]
        padded = 0
        for i in range(frames):
            row = [self.value(n + i, rate, c) for c in range(ch)] if self.pcm is not None else \
                [self.value(n + i, rate, 0)] * ch
            if row[0] is None:
                padded += 1
                row = [0.0] * ch
            for x in row:
                if f["float"]:
                    out.append(x)
                else:
                    v = max(-full - 1, min(full, int(full * x)))
                    out.append(v + full + 1 if not f["signed"] else v)
        f["frame"] = n + frames
        self.stats["padded_frames"] += padded
        if (sys.byteorder == "big") != bool(f["big_endian"]) and width > 1:
            out.byteswap()
        return out.tobytes()

    def _handle(self, m):
        if m.type != METHOD_CALL:
            return
        member, iface, b = m.member, m.interface, m.body
        calls = self.stats["calls"]
        calls[member] = calls.get(member, 0) + 1
        if iface == "org.freedesktop.DBus.Properties":
            if member == "GetAll":
                self.peer.reply(m, "a{sv}", [{"Interfaces": ("as", [])}
                                             if b and b[0] == IN_LISTENER_IFACE else {}])
            elif member == "Get" and len(b) == 2 and b[1] == "Interfaces":
                self.peer.reply(m, "v", [("as", [])])
            else:
                self.peer.error(m, "org.freedesktop.DBus.Error.UnknownProperty", "no such property")
            return
        if iface == "org.freedesktop.DBus.Peer":
            self.peer.reply(m, "s", ["0" * 32]) if member == "GetMachineId" else self.peer.reply(m)
            return
        if m.path != IN_LISTENER_PATH or (iface and iface != IN_LISTENER_IFACE):
            self.peer.error(m, "org.freedesktop.DBus.Error.UnknownMethod", f"no {iface}.{member} at {m.path}")
            return
        if member == "Read" and len(b) == 2:
            data = self.samples(b[0], int(b[1]))
            self.stats["reads"] += 1
            self.stats["bytes"] += len(data)
            self.stats["asked_bytes"] += int(b[1])
            self.read_times.append(time.monotonic())
            self.peer.reply(m, "ay", [data])
            return
        if member == "Init" and len(b) == 9:
            f = self.streams.setdefault(b[0], {"frame": 0})
            f.update(zip(("bits", "signed", "float", "freq", "channels", "bytes_per_frame",
                          "bytes_per_second", "big_endian"), b[1:]))
            self.stats["format"] = {k: v for k, v in f.items() if k != "frame"}
        elif member == "SetEnabled" and len(b) == 2:
            self.stats["enabled"] = bool(b[1])
            self.stats["opened"] = self.stats.get("opened", False) or bool(b[1])
        elif member == "SetVolume" and len(b) == 3:
            self.stats["mute"], self.stats["volume"] = bool(b[1]), list(b[2])
        self.peer.reply(m)

    def _run(self):
        try:
            while not self.stopping:
                ready = []
                if not (self.peer.buffered() or self.main.buffered()):
                    ready, _, _ = select.select([self.peer.sock, self.main.sock], [], [], 0.5)
                if self.peer.buffered() or self.peer.sock in ready:
                    self._handle(self.peer.receive(time.monotonic() + SETUP_TIMEOUT))
                if self.main.buffered() or self.main.sock in ready:
                    m = self.main.receive(time.monotonic() + SETUP_TIMEOUT)
                    if m.type == ERROR and m.reply_serial == self.serial:
                        self.error = f"RegisterInListener: {m.error_name}: {m.body[0] if m.body else ''}"
                        return
                    if m.type == METHOD_RETURN and m.reply_serial == self.serial:
                        self.stats["registered"] = True
        except (OSError, ConnectionError, TimeoutError, DBusError, ValueError) as e:
            if not self.stopping:
                self.error = f"{type(e).__name__}: {e}"

    def summary(self):
        """What the source sent, small: the format QEMU asked for, reads, seconds of sound, when QEMU
        read, the largest gap between reads, frames padded with silence after a wav ended."""
        st = self.stats
        end = self.t_end or time.monotonic()
        out = {"fed_for_s": round(end - self.t0, 3) if self.t0 else 0.0,
               "registered": bool(st.get("registered")), "reads": st["reads"], "bytes": st["bytes"]}
        f = st.get("format")
        if f:
            out["format"] = (f"{f['bits']}-bit {'float' if f['float'] else 'signed' if f['signed'] else 'unsigned'}"
                             f"{' BE' if f['big_endian'] else ''} {f['freq']} Hz {f['channels']} ch")
            if f.get("bytes_per_second"):
                out["sent_s"] = round(st["bytes"] / f["bytes_per_second"], 3)
        if "enabled" in st:
            # the guest's input voice: open at some point during the feed, and open now
            out["input_opened"], out["input_enabled"] = st["opened"], st["enabled"]
        if "mute" in st:
            out["guest_mute"], out["guest_volume"] = st["mute"], st["volume"]
        times = list(self.read_times)
        if times and self.t0:
            out["first_read_at_s"] = round(times[0] - self.t0, 3)
            out["last_read_at_s"] = round(times[-1] - self.t0, 3)
            gaps = [b - a for a, b in zip(times, times[1:])]
            out["max_read_gap_ms"] = round(1000 * max(gaps), 1) if gaps else 0.0
        if st["asked_bytes"] != st["bytes"]:
            out["short_bytes"] = st["asked_bytes"] - st["bytes"]  # QEMU asked for a part frame
        if self.pcm is not None and f and f.get("freq"):
            out["padded_s"] = round(st["padded_frames"] / f["freq"], 3)
        if self.error:
            out["error"] = self.error
        return out


# --- PCM to wav, and the analysis -----------------------------------------------------------------

def pcm_to_wav(st, path):
    """The stream's PCM as a wav file wavcheck reads (8, 16 or 32-bit integer; float becomes 16-bit)."""
    f = st.fmt or {}
    bits, ch, rate = f.get("bits", 16), f.get("channels", 2), f.get("freq", 48000)
    data = b"".join(st.chunks)
    width = bits // 8
    data = data[:len(data) - len(data) % max(1, width * ch)]
    if f.get("float") and bits == 32:
        a = array.array("f", data)
        if f.get("big_endian") != (sys.byteorder == "big"):
            a.byteswap()
        data = array.array("h", (max(-32768, min(32767, int(x * 32767))) for x in a))
        if sys.byteorder == "big":
            data.byteswap()
        data, bits, width = data.tobytes(), 16, 2
    elif bits in (16, 32):
        a = array.array("h" if bits == 16 else "i", data)
        if f.get("big_endian") != (sys.byteorder == "big"):
            a.byteswap()
        if not f.get("signed", True):
            off = 1 << (bits - 1)
            a = array.array(a.typecode, (x % (1 << bits) - off for x in a))  # flip the top bit
        if sys.byteorder == "big":
            a.byteswap()
        data = a.tobytes()
    elif bits == 8:
        if f.get("signed"):
            data = bytes((b ^ 0x80) for b in data)  # wav's 8-bit samples are unsigned
    else:
        raise ValueError(f"unsupported sample size {bits}")
    with open(path, "wb") as out:
        out.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE")
        out.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, ch, rate, rate * ch * width, ch * width, bits))
        out.write(b"data" + struct.pack("<I", len(data)) + data)
    return path


def analyse(cap, expect_hz=None, expect_s=None, min_peak=None, wav_path=None, max_tones=8):
    """A small summary of a Capture: the streams (format, enabled, guest volume and mute), how much PCM
    came and when, and for the stream with the most PCM wavcheck's view: level, loud seconds, tones,
    and the longest burst measured as a square wave (at expect_hz, else at the strongest tone).
    With expect_hz, also wavcheck.square_check() against expect_s and min_peak (dBFS). `wav_path`
    keeps the analysed wav there (else it is deleted)."""
    import wavcheck

    listened = round((cap.end or time.monotonic()) - cap.start, 3)
    out = {"listened_s": listened, "streams": [], "sound": False}
    if cap.notes:
        out["notes"] = list(cap.notes)
    main = None
    for st in cap.streams.values():
        f = st.fmt or {}
        bps = st.bytes_per_second
        s = {"id": st.id, "enabled": st.enabled, "writes": len(st.chunks),
             "pcm_s": round(st.bytes / bps, 3) if bps else None}
        if f:
            s["format"] = (f"{f['bits']}-bit {'float' if f['float'] else 'signed' if f['signed'] else 'unsigned'}"
                           f"{' BE' if f['big_endian'] else ''} {f['freq']} Hz {f['channels']} ch")
        if st.mute is not None:
            s["guest_mute"], s["guest_volume"] = st.mute, st.volume
        if st.times:
            s["first_write_at_s"] = round(st.times[0] - cap.start, 3)
            s["last_write_at_s"] = round(st.times[-1] - cap.start, 3)
            gaps = [b - a for a, b in zip(st.times, st.times[1:])]
            s["max_write_gap_ms"] = round(1000 * max(gaps), 1) if gaps else 0.0
        if st.dropped:
            s["dropped_bytes"] = st.dropped
        out["streams"].append(s)
        if st.bytes and (main is None or st.bytes > main.bytes):
            main = st
    if main is None:
        out["verdict"] = ("QEMU sent no audio: no voice played during the capture" if cap.streams else
                          "QEMU sent no audio and announced no stream")
        if expect_hz:
            out["check"] = {"ok": False, "reasons": ["silent: no audio from QEMU"]}
        return out
    out["analysed_stream"] = main.id
    fd, tmp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        pcm_to_wav(main, tmp)
        a = wavcheck.analyse(tmp)
        out.update({"pcm_s": a["seconds"], "rms_dbfs": a["rms_dbfs"], "loud_s": a["loud_s"],
                    "tones": sorted(a["tones"], key=lambda t: -t["duration_s"])[:max_tones]})
        freq = expect_hz or (out["tones"][0]["freq_hz"] if out["tones"] else None)
        sq = wavcheck.square_wave(tmp, freq or 1000.0)
        out["peak_dbfs"] = sq.get("peak_dbfs")
        out["sound"] = a["loud_s"] > 0
        if sq.get("same_channels") is not None:
            out["same_channels"] = sq["same_channels"]
        if sq.get("wave") and freq:
            w = {k: v for k, v in sq["wave"].items() if k != "half_hist"}
            out["longest_burst"] = w
            out["bursts"] = len(sq["bursts"])
        if expect_hz:
            ok, reasons = wavcheck.square_check(sq, expect_s, min_peak)
            out["check"] = {"ok": ok, "reasons": reasons}
        out["verdict"] = (f"sound: {out['loud_s']} s above {wavcheck.LOUD_DBFS:g} dBFS" if out["sound"]
                          else "silence: QEMU sent PCM, all of it below "
                               f"{wavcheck.LOUD_DBFS:g} dBFS")
        if wav_path:
            os.replace(tmp, wav_path)
            out["wav"] = wav_path
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return out


# --- finding a PVE VM's bus -----------------------------------------------------------------------

def qemu_audio_bus(pid):
    """(D-Bus address, whether an audiodev is tied to it) from a running QEMU's command line:
    `-display dbus,addr=...,audiodev=ID` and `-audiodev dbus,id=ID`. (None, False) without a D-Bus
    display."""
    with open(f"/proc/{pid}/cmdline", "rb") as f:
        return audio_bus_from_args(f.read().decode("utf-8", "replace").split("\0"))


def audio_bus_from_args(args):
    """qemu_audio_bus() of a command line as a list."""
    addr, audiodev, backends = None, None, set()
    for opt, val in zip(args, args[1:]):
        parts = val.split(",")
        if opt == "-display" and parts[0] == "dbus":
            kv = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
            addr, audiodev = kv.get("addr"), kv.get("audiodev")
        elif opt == "-audiodev" and parts[0] == "dbus":
            kv = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
            backends.add(kv.get("id"))
    return addr, bool(audiodev and audiodev in backends)
