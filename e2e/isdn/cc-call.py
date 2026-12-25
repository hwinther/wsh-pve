#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
"""An Osmo-CC caller: the exchange calls a terminal on its ISDN line.

cc-echo.py answers the calls a terminal makes; this tool makes a call the other way. It connects
to osmo-cc-misdn-endpoint's own Osmo-CC port (127.0.0.1:4200 by default, the first port the
endpoint takes), sends a SETUP with an SDP offer and waits for the terminal to answer. The
endpoint sends the SETUP down the line (in NT point-to-multipoint mode as a broadcast to every
terminal), and a terminal that accepts it gets a B channel. Then the tool carries the call:

    cc-call.py --to <number> [--from <number>] [--endpoint 127.0.0.1:4200] [-v]
               [--send FILE] [--frame-size N] [--save FILE] [--echo] [--hold S] [--timeout S]
               [--voice] [--ppp [--pppd-options "..."]]

- A data call (the default, bearer unrestricted digital, codec CLEARMODE): the file given with
  --send goes out as HDLC frames of --frame-size octets (the way SunISDN's isdns sends its file),
  and every frame the terminal sends is logged and, with --save, written to a file; --echo sends
  each good frame back. This is what SunISDN's `isdnr -f <file>` expects.
- --voice: a speech call (A-law): the file is sent as octets as they are, and --save keeps what
  comes back, for alaw_tone.py.
- --ppp: the call carries PPP (as cc-echo.py --ppp does for calls the other way): pppd runs on a
  pty here with --pppd-options, and the terminal's PPP daemon (SunISDN's ispppd) answers.

The call ends when the terminal hangs up, after --hold seconds once the file is sent (or with
nothing to send), or at --timeout. The exit status is 0 when the call was answered, 1 when it
was not, 2 when frames came in with a bad FCS. The endpoint clocks the line: each RTP packet it
sends is answered with as many octets.

Only the Python standard library, and cc-echo.py from the same directory.
"""

import argparse
import asyncio
import importlib.util
import os
import random
import socket
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("cc_echo", os.path.join(HERE, "cc-echo.py"))
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)

IE_COMPLETE = 0x1F
SETUP_CNF_ON_SOCKET = 0x02   # SETUP_CNF (0x03) as it travels: the terminal answered
REL_CNF_ON_SOCKET = 0x72

CLEARMODE_PT = 96
TYPE_UNKNOWN, PLAN_TELEPHONY = 0, 1
CAPABILITY_SPEECH, CAPABILITY_DATA, MODE_CIRCUIT, CODING_ITU_T = 0, 8, 0, 0

log = cc.log
debug = cc.debug


def setup_ies(called, calling, voice, rtp_address, rtp_port):
    """The SETUP's information elements: numbers, bearer, sending complete and the SDP offer."""
    ies = cc.pack_ie(cc.IE_CALLED, bytes([TYPE_UNKNOWN, PLAN_TELEPHONY]) + called.encode())
    if calling:
        ies += cc.pack_ie(cc.IE_CALLING, bytes([TYPE_UNKNOWN, PLAN_TELEPHONY, 0, 0]) + calling.encode())
    ies += cc.pack_ie(cc.IE_BEARER, bytes([CODING_ITU_T, CAPABILITY_SPEECH if voice else CAPABILITY_DATA,
                                           MODE_CIRCUIT]))
    ies += cc.pack_ie(IE_COMPLETE, b"")
    ies += cc.pack_ie(cc.IE_SDP, sdp_offer(rtp_address, rtp_port, voice).encode())
    return ies


def sdp_offer(address, port, voice):
    session = random.randint(1, 2**31)
    codecs = [(8, "PCMA/8000"), (0, "PCMU/8000")] if voice else [(CLEARMODE_PT, "CLEARMODE/8000")]
    return ("v=0\r\n"
            f"o=cc-call {session} {session} IN IP4 {address}\r\n"
            "s=-\r\n"
            f"c=IN IP4 {address}\r\n"
            "t=0 0\r\n"
            f"m=audio {port} RTP/AVP {' '.join(str(pt) for pt, _ in codecs)}\r\n"
            + "".join(f"a=rtpmap:{pt} {name}\r\n" for pt, name in codecs)
            + "a=ptime:20\r\n")


def frames_of(data, size):
    """A file in frames of at most `size` octets (an empty file: no frames)."""
    return [data[i:i + size] for i in range(0, len(data), size)]


class RtpCall(asyncio.DatagramProtocol):
    """The B channel of a call this tool made: frames (data) or octets (voice) out, and in."""

    def __init__(self, call, voice, outgoing, save=None, echo=False):
        self.call = call
        self.voice = voice
        self.remote = None
        self.ssrc = random.getrandbits(32)
        self.transport = None
        self.packets = 0
        self.octets = 0
        self.frames_in = self.frames_out = self.bad = 0
        self.received = bytearray()
        self.save = save
        self.echo = echo
        self.hdlc_in = cc.HdlcDecoder()
        self.hdlc_out = cc.HdlcEncoder()
        self.pending = bytearray(outgoing) if voice else None
        self.sent_all = asyncio.get_running_loop().create_future()
        self.started = False    # set once the call is answered and the file is queued

    def queue_frames(self, frames):
        for frame in frames:
            self.hdlc_out.frame(cc.with_fcs(frame))
            self.frames_out += 1
            debug(f"call {self.call}: -> line: frame of {len(frame)} octets")

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if len(data) < 12:
            return
        payload = data[12 + 4 * (data[0] & 0x0F):]
        self.packets += 1
        self.octets += len(payload)
        if self.packets == 1:
            log(f"call {self.call}: first RTP packet from {addr[0]}:{addr[1]}, {len(payload)} octets")
        if self.voice:
            self.received += payload
            out = bytes(self.pending[:len(payload)])
            del self.pending[:len(payload)]
            out += b"\xff" * (len(payload) - len(out))      # A-law idle after the file
            if self.started and not self.pending and not self.sent_all.done():
                self.sent_all.set_result(True)
        else:
            for frame in self.hdlc_in.feed(payload):
                if not cc.fcs_good(frame):
                    self.bad += 1
                    debug(f"call {self.call}: line sent a frame of {len(frame)} octets with a bad FCS")
                    continue
                body = frame[:-2]
                self.frames_in += 1
                self.received += body
                log(f"call {self.call}: <- line: frame of {len(body)} octets: {preview(body)}")
                if self.echo:
                    self.queue_frames([body])
            out = self.hdlc_out.octets(len(payload))
            if self.started and len(self.hdlc_out.bits) < 8 and not self.sent_all.done():
                self.sent_all.set_result(True)
        header = bytearray(data[:12])
        struct.pack_into("!I", header, 8, self.ssrc)
        self.transport.sendto(bytes(header) + out, self.remote or addr)

    def summary(self):
        if self.voice:
            return f"{self.packets} RTP packets, {self.octets} octets in, {len(self.received)} kept"
        return (f"{self.packets} RTP packets, {self.octets} octets, frames {self.frames_out} out "
                f"and {self.frames_in} in ({len(self.received)} octets), {self.bad} with a bad FCS")


def preview(data, n=32):
    text = bytes(data[:n])
    if all(32 <= b < 127 or b in (9, 10, 13) for b in text):
        shown = text.decode("ascii").replace("\n", "\\n").replace("\r", "\\r")
    else:
        shown = text.hex()
    return shown + ("..." if len(data) > n else "")


class Caller:
    def __init__(self, args):
        self.args = args
        self.answered = False
        self.rtp = None
        self.rtp_transport = None
        self.cause = None
        self.reader = self.writer = None
        self.inbox = asyncio.Queue()

    def send(self, msg_type, ies=b""):
        debug(f"-> {cc.MSG_NAMES.get(msg_type, hex(msg_type))}")
        self.writer.write(cc.pack_msg(msg_type, ies))

    async def read_messages(self):
        """Every message from the endpoint into the inbox; None when the connection ends."""
        try:
            while True:
                header = await self.reader.readexactly(3)
                msg_type, length = struct.unpack("!BH", header)
                ies = cc.parse_ies(await self.reader.readexactly(length))
                if msg_type == cc.DUMMY_REQ:
                    continue
                debug(f"<- {cc.MSG_NAMES.get(msg_type, hex(msg_type))} {[hex(t) for t, _ in ies]}")
                self.inbox.put_nowait((msg_type, ies))
        except (asyncio.IncompleteReadError, ConnectionError):
            self.inbox.put_nowait(None)

    async def recv(self):
        msg = await self.inbox.get()
        if msg is None:
            raise ConnectionError("the endpoint closed the connection")
        return msg

    async def keepalive(self):
        while True:
            await asyncio.sleep(10)
            self.send(cc.DUMMY_REQ)
            await self.writer.drain()

    async def run(self):
        a = self.args
        host, port = a.endpoint.rsplit(":", 1)
        self.reader, self.writer = await asyncio.open_connection(host, int(port))
        self.writer.write(cc.VERSION)
        version = await self.reader.readexactly(len(cc.VERSION))
        if version != cc.VERSION:
            log(f"endpoint speaks {version!r}, not {cc.VERSION!r}")
            return 1
        local = self.writer.get_extra_info("sockname")[0]
        loop = asyncio.get_running_loop()
        data = open(a.send, "rb").read() if a.send else b""
        far = None
        if a.ppp:
            far = cc.PppdOnPty(1, [a.pppd] + a.pppd_options.split())
            factory = lambda: cc.RtpPpp(1, None, far)
        else:
            factory = lambda: RtpCall(1, a.voice, data, echo=a.echo)
        self.rtp_transport, self.rtp = await loop.create_datagram_endpoint(
            factory, local_addr=(local, 0), family=socket.AF_INET)
        rtp_port = self.rtp_transport.get_extra_info("sockname")[1]
        kind = "PPP" if a.ppp else "speech" if a.voice else "data"
        log(f"calling {a.to} from {a.calling or '-'} ({kind}), RTP {local}:{rtp_port}")
        self.send(cc.SETUP_REQ, setup_ies(a.to, a.calling, a.voice, local, rtp_port))
        await self.writer.drain()
        keepalive = asyncio.create_task(self.keepalive())
        reading = asyncio.create_task(self.read_messages())
        try:
            return await asyncio.wait_for(self.call(data, far), a.timeout)
        except asyncio.TimeoutError:
            log(f"no end within {a.timeout:g} s, hanging up")
            await self.hang_up()
            return 0 if self.answered else 1
        except (asyncio.IncompleteReadError, ConnectionError):
            log("the endpoint closed the connection")
            return 0 if self.answered else 1
        finally:
            keepalive.cancel()
            reading.cancel()
            self.close(far)

    async def call(self, data, far):
        a = self.args
        end = None      # the call's own end: the file sent and held, or pppd gone
        while True:
            wait = [asyncio.ensure_future(self.recv())]
            if end:
                wait.append(end)
            done, _ = await asyncio.wait(wait, return_when=asyncio.FIRST_COMPLETED)
            if end in done:
                wait[0].cancel()
                await asyncio.gather(wait[0], return_exceptions=True)
                log(f"{end.result()}, hanging up")
                await self.hang_up()
                return self.status()
            msg_type, ies = wait[0].result()
            if msg_type == cc.PROC_REQ:
                log("call proceeding")
            elif msg_type == cc.ALERT_REQ:
                log("alerting")
            elif msg_type == SETUP_CNF_ON_SOCKET:
                if not self.answer(ies):
                    await self.hang_up()
                    return 1
                if a.ppp:
                    end = asyncio.ensure_future(self.pppd_ended(far))
                else:
                    if not a.voice:
                        self.rtp.queue_frames(frames_of(data, a.frame_size))
                    self.rtp.started = True
                    end = asyncio.ensure_future(self.hold_after_sent())
            elif msg_type in (cc.DISC_REQ, cc.REL_REQ, cc.REJ_REQ):
                cause = cc.ie_value(ies, cc.IE_CAUSE)
                self.cause = cause[1] if cause and len(cause) > 1 else None
                what = {cc.DISC_REQ: "disconnect", cc.REL_REQ: "release", cc.REJ_REQ: "rejected"}[msg_type]
                log(f"{what} from the line (cause {self.cause if self.cause is not None else '-'})")
                if msg_type == cc.DISC_REQ:
                    self.send(cc.REL_REQ, cc.cause_ie(cc.CAUSE_NORM_CALL_CLEAR))
                    await self.writer.drain()
                    continue
                if msg_type == cc.REL_REQ:
                    self.send(REL_CNF_ON_SOCKET, cc.cause_ie(cc.CAUSE_NORM_CALL_CLEAR))
                    await self.writer.drain()
                if end:
                    end.cancel()
                return self.status()
            elif msg_type == REL_CNF_ON_SOCKET:
                if end:
                    end.cancel()
                return self.status()

    def answer(self, ies):
        sdp = cc.ie_value(ies, cc.IE_SDP)
        if sdp is None:
            log("answered without an SDP answer")
            return False
        address, port, codecs = cc.parse_sdp(sdp.decode("ascii", "replace"))
        self.rtp.remote = (address, port) if address and port else None
        self.answered = True
        log(f"answered: {codecs[0][1] if codecs else '?'}, RTP to {address}:{port}")
        self.send(cc.SETUP_COMP_REQ)
        return True

    async def hold_after_sent(self):
        await self.rtp.sent_all
        await asyncio.sleep(self.args.hold)
        return f"call held {self.args.hold:g} s after the file"

    @staticmethod
    async def pppd_ended(far):
        while far.proc.poll() is None:
            await asyncio.sleep(0.2)
        return f"pppd exited with {far.proc.returncode}"

    async def hang_up(self):
        self.send(cc.DISC_REQ, cc.cause_ie(cc.CAUSE_NORM_CALL_CLEAR))
        await self.writer.drain()
        try:
            while True:
                msg_type, _ = await asyncio.wait_for(self.recv(), 5)
                if msg_type == cc.REL_REQ:
                    self.send(REL_CNF_ON_SOCKET, cc.cause_ie(cc.CAUSE_NORM_CALL_CLEAR))
                    await self.writer.drain()
                    return
                if msg_type == REL_CNF_ON_SOCKET:
                    return
        except (asyncio.TimeoutError, ConnectionError):
            return

    def status(self):
        if not self.answered:
            return 1
        return 2 if self.rtp and self.rtp.bad else 0

    def close(self, far):
        if self.rtp:
            log(f"call ended: {self.rtp.summary()}")
            if isinstance(self.rtp, RtpCall) and self.args.save:
                with open(self.args.save, "wb") as f:
                    f.write(self.rtp.received)
                log(f"{len(self.rtp.received)} octets from the line to {self.args.save}")
        if isinstance(self.rtp, cc.RtpPpp):
            self.rtp.stop()         # closes far as well
        elif far:
            far.close()
        if self.rtp_transport:
            self.rtp_transport.close()
        if self.writer:
            self.writer.close()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--endpoint", default="127.0.0.1:4200",
                        help="the endpoint's Osmo-CC address:port (default 127.0.0.1:4200)")
    parser.add_argument("--to", required=True, help="the number to call (the terminal's MSN)")
    parser.add_argument("--from", dest="calling", default="2000",
                        help="the calling number shown to the terminal (default 2000)")
    parser.add_argument("--voice", action="store_true", help="a speech call (A-law), not data")
    parser.add_argument("--send", metavar="FILE", help="send this file once the call is answered")
    parser.add_argument("--frame-size", type=int, default=256,
                        help="data calls: octets per HDLC frame (default 256)")
    parser.add_argument("--save", metavar="FILE", help="write what the terminal sends to FILE")
    parser.add_argument("--echo", action="store_true", help="data calls: send each frame back")
    parser.add_argument("--hold", type=float, default=5.0,
                        help="seconds to keep the call after the file is sent (default 5)")
    parser.add_argument("--timeout", type=float, default=60.0,
                        help="hang up after this many seconds in all (default 60)")
    parser.add_argument("--ppp", action="store_true",
                        help="a data call carrying PPP to pppd on a pty here")
    parser.add_argument("--pppd", default="pppd", help="the pppd program (default: pppd from PATH)")
    parser.add_argument("--pppd-options", default=os.environ.get("CC_CALL_PPPD_OPTIONS",
                                                                cc.DEFAULT_PPPD_OPTIONS),
                        help="pppd's options after the pty (default: $CC_CALL_PPPD_OPTIONS, "
                        "else cc-echo.py's)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    if args.ppp and (args.voice or args.send):
        parser.error("--ppp is a data call of its own: no --voice or --send")
    if args.frame_size < 1:
        parser.error("--frame-size must be at least 1")
    return args


def main(argv=None):
    args = parse_args(argv)
    cc.VERBOSE = args.verbose
    return asyncio.run(Caller(args).run())


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
