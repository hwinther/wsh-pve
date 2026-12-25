#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
"""An Osmo-CC peer that answers every call and echoes its B channel.

osmo-cc-misdn-endpoint hands each call it gets from the ISDN line to an Osmo-CC peer over TCP
(its local port 4200, the peer at 4201 unless `--cc "remote ..."` says otherwise). This peer
answers the SETUP (CALL PROCEEDING, then CONNECT) with an SDP answer that picks the first codec
the endpoint offered, and sends every RTP packet it receives back to the endpoint. A voice call
hears itself; a data call (CLEARMODE: the B channel's octets unchanged) gets its own bits back,
so an HDLC frame the terminal sends comes back as the same frame.

The Osmo-CC socket protocol (libosmo-cc socket.c): one TCP connection per call; each side first
sends the version string "OSMOCCv1"; then messages of a type octet and a 16-bit length (network
order), followed by information elements of a type octet, a 16-bit length and the data. On the
socket every message travels as its _REQ/_RSP form; the receiving endpoint turns it into the
_IND/_CNF. Each side sends a DUMMY message every 10 s and drops a connection that is silent for
20 s.

Only the Python standard library. Run it next to the endpoint (same network namespace):

    cc-echo.py [--listen 127.0.0.1:4201] [--number <called number>] [-v]
               [--ppp <number> [--pppd-options "..."] [--ppp-multilink]
                               | --ppp-modem unix:<path>|tcp:<host>:<port>]]

With --number, calls to other numbers are rejected (cause 1, unassigned number).

PPP (stage 4): with --ppp <number>, a data call to that number is not echoed but given to pppd.
The B channel carries synchronous PPP in HDLC frames (RFC 1662 section 4: flags, bit stuffing,
the 16-bit FCS). The peer takes the frames out of the RTP octets, checks their FCS and writes them
to a pty in PPP's asynchronous framing (section 4 of the same RFC: octet stuffing), where pppd
runs; pppd's frames go the other way, as HDLC frames between flags. Each RTP packet from the
endpoint is answered with as many octets, so the line clocks both ways. pppd runs with
--pppd-options (the addresses, noauth and so on) for as long as the call lasts. With
--ppp-modem the far end is a Hayes modem instead, the retro net gateway's atduck: the peer dials
its PPP number for each call and the gateway's own pppd takes the call, as for a dial-up guest.

PPP Multilink: with --ppp-multilink, pppd offers MP (RFC 1990) on each call. A terminal that
dials the PPP number on both B channels with MP (SunISDN's `lcp_encapsulation MP`) gets one
bundle in pppd: the first call's pppd makes it, the second call's pppd joins it, and the kernel
spreads the packets over both calls in MP fragments. Each call is still bridged on its own; the
peer only counts the MP fragments each way (in the call's summary, and in -v's frame log with
their sequence numbers).
"""

import argparse
import asyncio
import os
import random
import socket
import struct
import subprocess
import sys
import time

VERSION = b"OSMOCCv1"

# Message types (osmocom/cc/message.h), as they travel on the socket
SETUP_REQ = 0x00
SETUP_RSP = 0x02
REJ_REQ = 0x10
SETUP_ACK_REQ = 0x20
PROC_REQ = 0x30
ALERT_REQ = 0x40
SETUP_COMP_REQ = 0x50
DISC_REQ = 0x60
REL_REQ = 0x70
REL_CNF_ON_SOCKET = 0x72  # REL_CNF (0x73) with the indication bit cleared
PROGRESS_REQ = 0x80
INFO_REQ = 0x88
ATTACH_REQ = 0xF8
ATTACH_RSP = 0xFA
DUMMY_REQ = 0xFC

MSG_NAMES = {
    0x00: "SETUP", 0x02: "SETUP-RSP", 0x10: "REJ", 0x20: "SETUP-ACK", 0x30: "PROC", 0x40: "ALERT",
    0x50: "SETUP-COMP", 0x60: "DISC", 0x70: "REL", 0x72: "REL-CNF", 0x80: "PROGRESS",
    0x84: "NOTIFY", 0x88: "INFO", 0x90: "MODIFY", 0xF8: "ATTACH", 0xFA: "ATTACH-RSP",
    0xFC: "DUMMY",
}

# Information elements
IE_CALLED = 0x11
IE_CALLING = 0x21
IE_CAUSE = 0x41
IE_BEARER = 0x51
IE_SDP = 0x52

CAUSE_UNASSIGNED_NR = 1
CAUSE_NORM_CALL_CLEAR = 16
CAUSE_NO_CIRCUIT = 34
CAUSE_BEARER_NOT_IMPL = 65
LOCATION_PRIVATE_LOCAL = 1  # "private network serving the local user", the endpoint's default

# Q.931 information transfer capability (bearer IE)
CAPABILITIES = {0x00: "speech", 0x08: "unrestricted digital", 0x09: "restricted digital",
                0x10: "3.1 kHz audio", 0x11: "unrestricted digital with tones"}

VERBOSE = False


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


def debug(*args):
    if VERBOSE:
        log(*args)


def pack_ie(ie_type, data):
    return struct.pack("!BH", ie_type, len(data)) + data


def pack_msg(msg_type, ies=b""):
    return struct.pack("!BH", msg_type, len(ies)) + ies


def parse_ies(data):
    ies = []
    pos = 0
    while pos + 3 <= len(data):
        ie_type, length = struct.unpack_from("!BH", data, pos)
        pos += 3
        ies.append((ie_type, data[pos:pos + length]))
        pos += length
    return ies


def ie_value(ies, ie_type):
    for t, v in ies:
        if t == ie_type:
            return v
    return None


def cause_ie(isdn_cause):
    return pack_ie(IE_CAUSE, struct.pack("!BBHB", LOCATION_PRIVATE_LOCAL, isdn_cause, 0, 0))


def describe_number(value):
    """A called number IE: type, plan, then the digits."""
    if value is None or len(value) < 2:
        return "-"
    return value[2:].decode("ascii", "replace") or "-"


def describe_calling(value):
    """A calling number IE: type, plan, presentation, screening, then the digits."""
    if value is None or len(value) < 4:
        return "-"
    return value[4:].decode("ascii", "replace") or "-"


def parse_sdp(text):
    """The offer's address, port and codecs [(payload type, name/rate)]."""
    address, port, payload_types, rtpmap = None, None, [], {}
    for line in text.replace("\r", "").split("\n"):
        if line.startswith("c=") and address is None:
            address = line.split()[-1]
        elif line.startswith("m=audio"):
            parts = line.split()
            port = int(parts[1])
            payload_types = [int(p) for p in parts[3:]]
        elif line.startswith("a=rtpmap:"):
            pt, name = line[len("a=rtpmap:"):].split(" ", 1)
            rtpmap[int(pt)] = name.strip()
    static = {0: "PCMU/8000", 8: "PCMA/8000"}
    codecs = [(pt, rtpmap.get(pt, static.get(pt, "?"))) for pt in payload_types]
    return address, port, codecs


def sdp_answer(address, port, payload_type, name):
    session = random.randint(1, 2**31)
    return ("v=0\r\n"
            f"o=cc-echo {session} {session} IN IP4 {address}\r\n"
            "s=-\r\n"
            f"c=IN IP4 {address}\r\n"
            "t=0 0\r\n"
            f"m=audio {port} RTP/AVP {payload_type}\r\n"
            f"a=rtpmap:{payload_type} {name}\r\n"
            "a=maxptime:20\r\n"
            "a=ptime:20\r\n")


class RtpEcho(asyncio.DatagramProtocol):
    """Sends every RTP packet back to where the SDP offer said, with our own SSRC."""

    def __init__(self, call, remote):
        self.call = call
        self.remote = remote
        self.ssrc = random.getrandbits(32)
        self.transport = None
        self.packets = 0
        self.octets = 0
        self.flags = 0      # 0x7e octets: an HDLC line idles with flags
        self.ones = 0       # 0xff octets: an idle transparent line
        self.dump = None

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if len(data) < 12:
            return
        payload = data[12 + 4 * (data[0] & 0x0F):]
        self.packets += 1
        self.octets += len(payload)
        self.flags += payload.count(0x7E)
        self.ones += payload.count(0xFF)
        if self.dump:
            self.dump.write(payload)
        if self.packets == 1:
            log(f"call {self.call}: first RTP packet from {addr[0]}:{addr[1]}, {len(payload)} octets")
        elif self.packets % 250 == 0:
            debug(f"call {self.call}: {self.packets} RTP packets, {self.octets} octets")
        echo = bytearray(data)
        struct.pack_into("!I", echo, 8, self.ssrc)
        self.transport.sendto(bytes(echo), self.remote or addr)

    def summary(self):
        return (f"{self.packets} RTP packets, {self.octets} octets echoed "
                f"({self.flags} 0x7e, {self.ones} 0xff)")


# HDLC and PPP framing (RFC 1662)

FLAG = 0x7E
ESCAPE = 0x7D


def _fcs_table():
    table = []
    for b in range(256):
        v = b
        for _ in range(8):
            v = (v >> 1) ^ 0x8408 if v & 1 else v >> 1
        table.append(v)
    return table


FCS_TABLE = _fcs_table()
FCS_GOOD = 0xF0B8


def fcs16(data, fcs=0xFFFF):
    for b in data:
        fcs = (fcs >> 8) ^ FCS_TABLE[(fcs ^ b) & 0xFF]
    return fcs


def with_fcs(frame):
    fcs = fcs16(frame) ^ 0xFFFF
    return frame + bytes([fcs & 0xFF, fcs >> 8])


def fcs_good(frame_and_fcs):
    return len(frame_and_fcs) >= 3 and fcs16(frame_and_fcs) == FCS_GOOD


class HdlcDecoder:
    """Bit-synchronous HDLC: frames (with their FCS) out of a bit stream.

    The octets carry the first bit in bit 7, as CLEARMODE RTP does; flags end frames, a zero
    after five ones is removed, seven ones abort a frame."""

    def __init__(self):
        self.ones = 0
        self.bits = 0
        self.nbits = 0
        self.frame = bytearray()
        self.hunting = True

    def feed(self, octets):
        frames = []
        for octet in octets:
            for i in range(7, -1, -1):
                bit = (octet >> i) & 1
                if bit:
                    self.ones += 1
                    if self.ones >= 7:
                        self.hunting = True       # abort, or the idle line
                        continue
                    self._bit(1)
                    continue
                if self.ones == 6:              # a flag
                    if not self.hunting and self.nbits == 7 and self.frame:
                        frames.append(bytes(self.frame))
                    self.hunting = False
                    self.frame = bytearray()
                    self.bits = self.nbits = 0
                elif self.ones == 5:            # a stuffed zero
                    pass
                else:
                    self._bit(0)
                self.ones = 0
        return frames

    def _bit(self, bit):
        if self.hunting:
            return
        # a flag's six ones went in as data bits: they are taken back when the flag ends
        self.bits |= bit << self.nbits
        self.nbits += 1
        if self.nbits == 8:
            self.frame.append(self.bits)
            self.bits = self.nbits = 0
            if len(self.frame) > 4096:
                self.hunting = True


class HdlcEncoder:
    """Frames into a bit stream of flags, stuffed frames and flags, first bit in bit 7."""

    def __init__(self):
        self.bits = []

    def frame(self, frame_and_fcs):
        out = self.bits
        out.extend((FLAG >> i) & 1 for i in range(8))
        ones = 0
        for b in frame_and_fcs:
            for i in range(8):
                bit = (b >> i) & 1
                out.append(bit)
                if bit:
                    ones += 1
                    if ones == 5:
                        out.append(0)
                        ones = 0
                else:
                    ones = 0
        out.extend((FLAG >> i) & 1 for i in range(8))

    def octets(self, n):
        """n octets of the stream, topped up with flags."""
        while len(self.bits) < 8 * n:
            self.bits.extend((FLAG >> i) & 1 for i in range(8))
        out = bytearray()
        for k in range(n):
            v = 0
            for bit in self.bits[8 * k:8 * k + 8]:
                v = (v << 1) | bit
            out.append(v)
        del self.bits[:8 * n]
        return bytes(out)


def async_encode(frame_and_fcs):
    """PPP in asynchronous framing: every control character escaped, as with the default ACCM."""
    out = bytearray([FLAG])
    for b in frame_and_fcs:
        if b < 0x20 or b in (FLAG, ESCAPE):
            out += bytes([ESCAPE, b ^ 0x20])
        else:
            out.append(b)
    out.append(FLAG)
    return bytes(out)


class AsyncDecoder:
    """PPP's asynchronous framing: frames (with their FCS) out of a byte stream."""

    def __init__(self):
        self.frame = bytearray()
        self.escape = False

    def feed(self, data):
        frames = []
        for b in data:
            if b == FLAG:
                if self.frame:
                    frames.append(bytes(self.frame))
                self.frame = bytearray()
                self.escape = False
            elif b == ESCAPE:
                self.escape = True
            else:
                self.frame.append(b ^ 0x20 if self.escape else b)
                self.escape = False
        return frames


PPP_MP = 0x003D     # PPP Multilink (RFC 1990, formerly RFC 1717)


def ppp_protocol(frame):
    """(protocol, information) of a PPP frame without its FCS; the address and control field
    and a compressed (one-octet) protocol field are allowed. (None, b"") for an empty frame."""
    if frame[:2] == b"\xff\x03":
        frame = frame[2:]
    if not frame:
        return None, b""
    if frame[0] & 1:
        return frame[0], frame[1:]
    if len(frame) < 2:
        return frame[0], b""
    return frame[0] << 8 | frame[1], frame[2:]


def mp_header(frame, short_seq=False):
    """The Multilink header of an MP fragment: (begin, end, sequence number, the fragment's data),
    or None when the frame is not MP. RFC 1990 section 3: the long format has B, E and six
    reserved bits, then a 24-bit sequence number; the short format (when SSNHF was negotiated)
    has B, E, two reserved bits and a 12-bit number."""
    proto, info = ppp_protocol(frame)
    if proto != PPP_MP:
        return None
    if short_seq:
        if len(info) < 2:
            return None
        return bool(info[0] & 0x80), bool(info[0] & 0x40), (info[0] & 0x0F) << 8 | info[1], info[2:]
    if len(info) < 4:
        return None
    return bool(info[0] & 0x80), bool(info[0] & 0x40), int.from_bytes(info[1:4], "big"), info[4:]


def describe_ppp(frame, short_seq=False):
    """A frame's protocol and, for the control protocols, the code: 'LCP Configure-Request'. An MP
    fragment shows its sequence number and B/E flags, and the first fragment of a packet (B) the
    packet's protocol too: 'MP seq 12 BE: IP 84 bytes', 'MP seq 13 B: IP 700 bytes',
    'MP seq 14 E: 600 bytes'."""
    mp = mp_header(frame, short_seq)
    if mp:
        begin, end, seq, data = mp
        flags = ("B" if begin else "") + ("E" if end else "") or "-"
        if begin:
            return f"MP seq {seq} {flags}: {describe_ppp(data)}"
        return f"MP seq {seq} {flags}: {len(data)} bytes"
    proto, frame = ppp_protocol(frame)
    if proto is None:
        return "empty"
    names = {0xC021: "LCP", 0x8021: "IPCP", 0xC023: "PAP", 0xC223: "CHAP", 0x80FD: "CCP",
             0x0021: "IP", 0x8057: "IPV6CP", 0x0057: "IPv6", PPP_MP: "MP"}
    codes = {1: "Configure-Request", 2: "Configure-Ack", 3: "Configure-Nak", 4: "Configure-Reject",
             5: "Terminate-Request", 6: "Terminate-Ack", 7: "Code-Reject", 8: "Protocol-Reject",
             9: "Echo-Request", 10: "Echo-Reply", 11: "Discard-Request"}
    name = names.get(proto, f"0x{proto:04x}")
    if proto & 0x8000 and frame:
        return f"{name} {codes.get(frame[0], frame[0])}"
    return f"{name} {len(frame)} bytes"


class MpCount:
    """Counts the MP fragments one way of a call and the range of their sequence numbers, so the
    end of a call shows that the link was a member of a bundle and how much of it it carried."""

    def __init__(self):
        self.fragments = 0
        self.first = self.last = None

    def add(self, frame):
        mp = mp_header(frame)
        if mp is None:
            return
        self.fragments += 1
        if self.first is None:
            self.first = mp[2]
        self.last = mp[2]

    def __str__(self):
        if not self.fragments:
            return "0"
        return f"{self.fragments} (seq {self.first}..{self.last})"


class PppdOnPty:
    """The far end of a PPP call: pppd on a pty of its own."""

    def __init__(self, call, command):
        self.call = call
        self.fd, self.slave = os.openpty()
        os.set_blocking(self.fd, False)
        tty = os.ttyname(self.slave)
        argv = [a.replace("{tty}", tty) for a in command]
        if "{tty}" not in " ".join(command):
            argv.insert(1, tty)
        log(f"call {call}: PPP on {tty}: {' '.join(argv)}")
        self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        log(f"call {self.call}: pppd exited with {self.proc.returncode}")
        os.close(self.fd)
        os.close(self.slave)


class ModemCall:
    """The far end of a PPP call: a Hayes modem (the retro net's atduck) that dials a PPP number.

    `where` is unix:<path> or tcp:<host>:<port>. dial() blocks (run it in a thread): it sends
    ATDT<number> and waits for CONNECT; after that the connection carries PPP in async framing,
    as a modem line does. Closing the connection hangs up."""

    def __init__(self, call, where, number):
        self.call = call
        self.where = where
        self.number = number
        self.sock = None
        self.fd = None

    def dial(self, timeout=30):
        kind, _, rest = self.where.partition(":")
        if kind == "unix":
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            address = rest
        elif kind == "tcp":
            host, port = rest.rsplit(":", 1)
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            address = (host, int(port))
        else:
            raise ValueError(f"modem {self.where!r}: unix:<path> or tcp:<host>:<port>")
        sock.settimeout(timeout)
        sock.connect(address)
        self.sock = sock
        sock.sendall(f"ATDT{self.number}\r".encode())
        seen = b""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            data = sock.recv(256)
            if not data:
                break
            seen += data
            lines = seen.replace(b"\r", b"\n").split(b"\n")
            for line in lines[:-1]:
                text = line.decode("ascii", "replace").strip()
                if text.startswith("CONNECT"):
                    log(f"call {self.call}: modem {self.where}: {text}")
                    sock.setblocking(False)
                    self.fd = sock.fileno()
                    return True
                if text in ("NO CARRIER", "BUSY", "NO DIALTONE", "NO ANSWER", "ERROR"):
                    log(f"call {self.call}: modem {self.where}: {text}")
                    return False
        log(f"call {self.call}: modem {self.where}: no CONNECT within {timeout} s")
        return False

    def close(self):
        if self.sock:
            self.sock.close()
            log(f"call {self.call}: modem hung up")


class RtpPpp(asyncio.DatagramProtocol):
    """A data call carrying PPP: HDLC frames in the RTP octets, async PPP to the far end (pppd
    on a pty, or a modem call), each frame checked and re-framed on the way."""

    def __init__(self, call, remote, far):
        self.call = call
        self.remote = remote
        self.far = far
        self.ssrc = random.getrandbits(32)
        self.transport = None
        self.packets = 0
        self.octets = 0
        self.frames_in = self.frames_out = self.bad = 0
        self.mp_in, self.mp_out = MpCount(), MpCount()
        self.hdlc_in = HdlcDecoder()
        self.hdlc_out = HdlcEncoder()
        self.async_in = AsyncDecoder()
        self.dump = None
        asyncio.get_running_loop().add_reader(far.fd, self.from_far)

    def connection_made(self, transport):
        self.transport = transport

    def from_far(self):
        try:
            data = os.read(self.far.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            asyncio.get_running_loop().remove_reader(self.far.fd)
            log(f"call {self.call}: the far end closed")
            return
        for frame in self.async_in.feed(data):
            if not fcs_good(frame):
                self.bad += 1
                debug(f"call {self.call}: far end sent a frame with a bad FCS, dropped")
                continue
            self.frames_out += 1
            self.mp_out.add(frame[:-2])
            debug(f"call {self.call}: far end -> line: {describe_ppp(frame[:-2])}")
            self.hdlc_out.frame(frame)

    def datagram_received(self, data, addr):
        if len(data) < 12:
            return
        payload = data[12 + 4 * (data[0] & 0x0F):]
        self.packets += 1
        self.octets += len(payload)
        if self.dump:
            self.dump.write(payload)
        if self.packets == 1:
            log(f"call {self.call}: first RTP packet from {addr[0]}:{addr[1]}, {len(payload)} octets")
        for frame in self.hdlc_in.feed(payload):
            if not fcs_good(frame):
                self.bad += 1
                debug(f"call {self.call}: line sent a frame of {len(frame)} bytes with a bad FCS")
                continue
            self.frames_in += 1
            self.mp_in.add(frame[:-2])
            debug(f"call {self.call}: line -> far end: {describe_ppp(frame[:-2])}")
            try:
                os.write(self.far.fd, async_encode(frame))
            except OSError as e:
                debug(f"call {self.call}: far end: {e}")
        out = bytearray(data[:12])
        struct.pack_into("!I", out, 8, self.ssrc)
        self.transport.sendto(bytes(out) + self.hdlc_out.octets(len(payload)), self.remote or addr)

    def summary(self):
        text = (f"{self.packets} RTP packets, {self.octets} octets, PPP frames {self.frames_in} "
                f"in and {self.frames_out} out, {self.bad} with a bad FCS")
        if self.mp_in.fragments or self.mp_out.fragments:
            text += f", MP fragments {self.mp_in} in and {self.mp_out} out"
        return text

    def stop(self):
        asyncio.get_running_loop().remove_reader(self.far.fd)
        self.far.close()


class Call:
    counter = 0

    def __init__(self, server, reader, writer):
        Call.counter += 1
        self.id = Call.counter
        self.server = server
        self.reader = reader
        self.writer = writer
        self.rtp = None
        self.rtp_transport = None
        self.started = None

    def send(self, msg_type, ies=b""):
        debug(f"call {self.id}: -> {MSG_NAMES.get(msg_type, hex(msg_type))}")
        self.writer.write(pack_msg(msg_type, ies))

    async def run(self):
        peer = self.writer.get_extra_info("peername")
        debug(f"call {self.id}: connection from {peer}")
        self.writer.write(VERSION)
        keepalive = asyncio.create_task(self.keepalive())
        try:
            version = await self.reader.readexactly(len(VERSION))
            if version != VERSION:
                log(f"call {self.id}: version {version!r}, not {VERSION!r}")
                return
            while True:
                header = await self.reader.readexactly(3)
                msg_type, length = struct.unpack("!BH", header)
                ies = parse_ies(await self.reader.readexactly(length))
                if not await self.handle(msg_type, ies):
                    break
                await self.writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            keepalive.cancel()
            self.close()

    async def keepalive(self):
        """libosmo-cc drops a connection that sent nothing for 20 s; it sends DUMMY every 10 s."""
        while True:
            await asyncio.sleep(10)
            self.writer.write(pack_msg(DUMMY_REQ))
            await self.writer.drain()

    async def handle(self, msg_type, ies):
        name = MSG_NAMES.get(msg_type, hex(msg_type))
        if msg_type != DUMMY_REQ:
            debug(f"call {self.id}: <- {name} {[hex(t) for t, _ in ies]}")
        if msg_type == SETUP_REQ:
            return await self.setup(ies)
        if msg_type == ATTACH_REQ:
            self.send(ATTACH_RSP)
            return True
        if msg_type == DISC_REQ:
            cause = ie_value(ies, IE_CAUSE)
            log(f"call {self.id}: disconnect (cause {cause[1] if cause else '-'})")
            self.send(REL_REQ, cause_ie(CAUSE_NORM_CALL_CLEAR))
            return True
        if msg_type in (REL_REQ, REJ_REQ):
            cause = ie_value(ies, IE_CAUSE)
            log(f"call {self.id}: release (cause {cause[1] if cause else '-'})")
            if msg_type == REL_REQ:
                self.send(REL_CNF_ON_SOCKET, cause_ie(CAUSE_NORM_CALL_CLEAR))
                await self.writer.drain()
            return False
        if msg_type == DUMMY_REQ:
            return True
        if msg_type == SETUP_COMP_REQ:
            log(f"call {self.id}: connected")
        return True

    async def setup(self, ies):
        called = describe_number(ie_value(ies, IE_CALLED))
        calling = describe_calling(ie_value(ies, IE_CALLING))
        bearer = ie_value(ies, IE_BEARER)
        capability = CAPABILITIES.get(bearer[1], hex(bearer[1])) if bearer and len(bearer) >= 2 else "-"
        sdp = ie_value(ies, IE_SDP)
        log(f"call {self.id}: SETUP from {calling} to {called}, bearer {capability}")
        if self.server.number and called not in (self.server.number, self.server.ppp):
            log(f"call {self.id}: rejected, {called} is not {self.server.number}")
            self.send(REJ_REQ, cause_ie(CAUSE_UNASSIGNED_NR))
            await self.writer.drain()
            return False
        if sdp is None:
            log(f"call {self.id}: no SDP offer, rejected")
            self.send(REJ_REQ, cause_ie(CAUSE_NORM_CALL_CLEAR))
            await self.writer.drain()
            return False
        address, port, codecs = parse_sdp(sdp.decode("ascii", "replace"))
        debug(f"call {self.id}: offer {address}:{port} {codecs}")
        if not codecs:
            log(f"call {self.id}: no codec offered, rejected")
            self.send(REJ_REQ, cause_ie(CAUSE_NORM_CALL_CLEAR))
            await self.writer.drain()
            return False
        payload_type, codec = codecs[0]
        proceeding = False
        local = self.writer.get_extra_info("sockname")[0]
        loop = asyncio.get_running_loop()
        remote = (address, port) if address and port else None
        ppp = self.server.ppp and called == self.server.ppp
        if ppp and not codec.upper().startswith("CLEARMODE"):
            log(f"call {self.id}: PPP needs a data call, not {codec}; rejected")
            self.send(REJ_REQ, cause_ie(CAUSE_BEARER_NOT_IMPL))
            await self.writer.drain()
            return False
        if ppp:
            if self.server.modem:
                self.send(PROC_REQ)         # the modem takes a few seconds to connect
                await self.writer.drain()
                proceeding = True
                far = ModemCall(self.id, self.server.modem, self.server.modem_dial)
                try:
                    up = await loop.run_in_executor(None, far.dial)
                except OSError as e:
                    log(f"call {self.id}: modem {self.server.modem}: {e}")
                    up = False
                if not up:
                    far.close()
                    self.send(REJ_REQ, cause_ie(CAUSE_NO_CIRCUIT))
                    await self.writer.drain()
                    return False
            else:
                far = PppdOnPty(self.id, self.server.pppd)
            factory = lambda: RtpPpp(self.id, remote, far)
        else:
            factory = lambda: RtpEcho(self.id, remote)
        self.rtp_transport, self.rtp = await loop.create_datagram_endpoint(
            factory, local_addr=(local, 0), family=socket.AF_INET)
        if self.server.dump_dir:
            path = os.path.join(self.server.dump_dir, f"call-{self.id}.raw")
            self.rtp.dump = open(path, "wb")
            log(f"call {self.id}: B-channel octets to {path}")
        rtp_port = self.rtp_transport.get_extra_info("sockname")[1]
        log(f"call {self.id}: answering with {codec} (payload type {payload_type}), RTP {local}:{rtp_port}")
        if not proceeding:
            self.send(PROC_REQ)
        self.send(SETUP_RSP, pack_ie(IE_SDP, sdp_answer(local, rtp_port, payload_type, codec).encode()))
        self.started = time.monotonic()
        return True

    def close(self):
        if self.rtp:
            took = time.monotonic() - self.started if self.started else 0
            log(f"call {self.id}: ended after {took:.1f} s, {self.rtp.summary()}")
            if self.rtp.dump:
                self.rtp.dump.close()
            if isinstance(self.rtp, RtpPpp):
                self.rtp.stop()
        if self.rtp_transport:
            self.rtp_transport.close()
        self.writer.close()


class Server:
    def __init__(self, number, dump_dir, ppp=None, pppd=None, modem=None, modem_dial=None):
        self.number = number
        self.dump_dir = dump_dir
        self.ppp = ppp
        self.pppd = pppd
        self.modem = modem
        self.modem_dial = modem_dial

    async def connection(self, reader, writer):
        await Call(self, reader, writer).run()


# pppd on the call's pty: no modem lines, no authentication (the line is the lab's), the
# addresses of the documentation network; noccp and no VJ keep the frames plain.
DEFAULT_PPPD_OPTIONS = ("nodetach local noauth nocrtscts noccp novj nodeflate nobsdcomp "
                        "lcp-echo-interval 0 192.0.2.1:192.0.2.2")


# What --ppp-multilink adds to pppd's options: offer MP (RFC 1990) with an MRRU of 1600 on each
# call. pppd then puts every call from the same peer (the same endpoint discriminator, or the
# same authenticated name) into one bundle, ppp0, and spreads the bundle's packets over the
# calls in MP fragments; the second call's pppd only adds its link ("Link attached to ppp0").
MULTILINK_OPTIONS = "multilink mrru 1600"


def pppd_command(pppd, options, multilink=False):
    """pppd's argv for a call: the program and its options ({tty} is filled in per call)."""
    argv = [pppd] + options.split()
    if multilink and "multilink" not in argv:
        argv += MULTILINK_OPTIONS.split()
    return argv


async def main():
    global VERBOSE
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--listen", default="127.0.0.1:4201",
                        help="address:port to listen on (default: the endpoint's default peer)")
    parser.add_argument("--number", help="only answer calls to this number")
    parser.add_argument("--dump-dir", help="write each call's received B-channel octets here")
    parser.add_argument("--ppp", metavar="NUMBER",
                        help="give data calls to this number to pppd instead of echoing them")
    parser.add_argument("--pppd", default="pppd",
                        help="the pppd program (default: pppd from PATH)")
    parser.add_argument("--pppd-options",
                        default=os.environ.get("CC_ECHO_PPPD_OPTIONS", DEFAULT_PPPD_OPTIONS),
                        help="pppd's options after the pty; {tty} stands for the pty, and "
                        "without it the pty comes first (default: $CC_ECHO_PPPD_OPTIONS, else "
                        f"{DEFAULT_PPPD_OPTIONS!r})")
    parser.add_argument("--ppp-multilink", action="store_true",
                        default=os.environ.get("CC_ECHO_PPP_MULTILINK") == "1",
                        help=f"offer PPP Multilink: add {MULTILINK_OPTIONS!r} to pppd's options, "
                        "so the calls of one peer form one bundle (default: on if "
                        "$CC_ECHO_PPP_MULTILINK is 1)")
    parser.add_argument("--ppp-modem", metavar="unix:PATH|tcp:HOST:PORT",
                        help="instead of pppd here, call a PPP number on this Hayes modem "
                        "(the retro net gateway's)")
    parser.add_argument("--ppp-modem-dial", default="5555",
                        help="the number --ppp-modem dials (default 5555, the retro net's PPP)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    if args.ppp_multilink and args.ppp_modem:
        parser.error("--ppp-multilink needs pppd here: the modem carries one call to one pppd")
    VERBOSE = args.verbose
    host, port = args.listen.rsplit(":", 1)
    server = Server(args.number, args.dump_dir, args.ppp,
                    pppd_command(args.pppd, args.pppd_options, args.ppp_multilink),
                    args.ppp_modem, args.ppp_modem_dial)
    srv = await asyncio.start_server(server.connection, host, int(port))
    log(f"listening on {host}:{port}"
        + (f", answering {args.number}" if args.number else ", answering every number")
        + (f", PPP on {args.ppp}" if args.ppp else "")
        + (" (Multilink)" if args.ppp and args.ppp_multilink else "")
        + (f" through the modem {args.ppp_modem}, {args.ppp_modem_dial}" if args.ppp and args.ppp_modem else ""))
    async with srv:
        await srv.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
