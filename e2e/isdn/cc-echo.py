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

With --number, calls to other numbers are rejected (cause 1, unassigned number).
"""

import argparse
import asyncio
import os
import random
import socket
import struct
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
        if self.server.number and called != self.server.number:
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
        local = self.writer.get_extra_info("sockname")[0]
        loop = asyncio.get_running_loop()
        self.rtp_transport, self.rtp = await loop.create_datagram_endpoint(
            lambda: RtpEcho(self.id, (address, port) if address and port else None),
            local_addr=(local, 0), family=socket.AF_INET)
        if self.server.dump_dir:
            path = os.path.join(self.server.dump_dir, f"call-{self.id}.raw")
            self.rtp.dump = open(path, "wb")
            log(f"call {self.id}: B-channel octets to {path}")
        rtp_port = self.rtp_transport.get_extra_info("sockname")[1]
        log(f"call {self.id}: answering with {codec} (payload type {payload_type}), RTP {local}:{rtp_port}")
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
        if self.rtp_transport:
            self.rtp_transport.close()
        self.writer.close()


class Server:
    def __init__(self, number, dump_dir):
        self.number = number
        self.dump_dir = dump_dir

    async def connection(self, reader, writer):
        await Call(self, reader, writer).run()


async def main():
    global VERBOSE
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--listen", default="127.0.0.1:4201",
                        help="address:port to listen on (default: the endpoint's default peer)")
    parser.add_argument("--number", help="only answer calls to this number")
    parser.add_argument("--dump-dir", help="write each call's received B-channel octets here")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    VERBOSE = args.verbose
    host, port = args.listen.rsplit(":", 1)
    server = Server(args.number, args.dump_dir)
    srv = await asyncio.start_server(server.connection, host, int(port))
    log(f"listening on {host}:{port}" + (f", answering {args.number}" if args.number else ", answering every number"))
    async with srv:
        await srv.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
