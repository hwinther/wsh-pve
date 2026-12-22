#!/usr/bin/env python3
"""Relay a PH-socket between osmo-cc-misdn-endpoint and a QEMU chardev.

osmo-cc-misdn-endpoint's PH-socket (-s/--socket NAME) is a Linux abstract
UNIX socket, and the endpoint is its client: it connects to "\\0NAME" padded
with NULs to the full sun_path, retrying every 2 s. Abstract sockets belong to
a network namespace, so a QEMU on the host cannot meet an endpoint in a
container directly. This relay runs next to the endpoint and serves both ends:

  - a path socket (--path) for QEMU, which connects to it as a client
    (-chardev socket,path=...,server=off,reconnect-ms=...);
  - the abstract name (--name) for the endpoint, bound only while QEMU is
    connected, so the endpoint sees the line only when there is hardware.

Bytes pass through unchanged (one PH-socket message: uint8 channel, uint8
primitive, uint16 length in host order, then the data). When either side
goes away the relay closes the other; QEMU's DBRI then takes the line down and
the endpoint treats it as a deactivation. With -v the relay logs every
message, and decodes LAPD frames on the D channel.

Python standard library only. Usage:

  phsock-relay.py --name <abstract name> --path <socket path> [-v]
"""
import argparse
import os
import selectors
import socket
import struct
import sys
import time

PRIMS = {0x00: "DATA_REQ", 0x01: "DATA_IND", 0x02: "DATA_CNF", 0x04: "CTRL_REQ",
         0x05: "CTRL_IND", 0x08: "ACT_REQ", 0x09: "ACT_IND", 0x0c: "DACT_REQ",
         0x0d: "DACT_IND"}
TEI_MSG = {1: "Identity Request", 2: "Identity Assigned", 3: "Identity Denied",
           4: "Identity Check Request", 5: "Identity Check Response",
           6: "Identity Remove", 7: "Identity Verify"}
U_FRAMES = {0x6f: "SABME", 0x0f: "DM", 0x03: "UI", 0x43: "DISC", 0x63: "UA",
            0x87: "FRMR", 0xaf: "XID"}
S_FRAMES = {0x01: "RR", 0x05: "RNR", 0x09: "REJ"}


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def lapd(f):
    """A short decoding of a LAPD frame (Q.921), for the log."""
    if len(f) < 3:
        return f.hex()
    sapi, cr, tei = f[0] >> 2, (f[0] >> 1) & 1, f[1] >> 1
    head = f"SAPI {sapi} TEI {tei} C/R {cr}"
    c = f[2]
    if c & 1 == 0:
        if len(f) < 4:
            return f"{head} I (short)"
        return (f"{head} I N(S) {c >> 1} N(R) {f[3] >> 1} P {f[3] & 1}, "
                f"{len(f) - 4} bytes: {f[4:20].hex()}")
    if c & 3 == 1:
        name = S_FRAMES.get(c, f"S {c:#04x}")
        if len(f) < 4:
            return f"{head} {name} (short)"
        return f"{head} {name} N(R) {f[3] >> 1} P/F {f[3] & 1}"
    name = U_FRAMES.get(c & ~0x10, f"U {c:#04x}")
    pf = (c >> 4) & 1
    if name == "UI" and sapi == 63 and len(f) >= 8 and f[3] == 0x0f:
        ri = (f[4] << 8) | f[5]
        return (f"{head} UI: TEI management {TEI_MSG.get(f[6], f[6])}, "
                f"Ri {ri}, Ai {f[7] >> 1}")
    return f"{head} {name} P/F {pf}" + (f", {f[3:20].hex()}" if len(f) > 3 else "")


class Tap:
    """Cuts one direction's byte stream into messages for the log."""

    def __init__(self, label):
        self.label = label
        self.buf = b""

    def feed(self, data):
        self.buf += data
        while len(self.buf) >= 4:
            chan, prim, n = struct.unpack("=BBH", self.buf[:4])
            if len(self.buf) < 4 + n:
                break
            body, self.buf = self.buf[4:4 + n], self.buf[4 + n:]
            text = f"{self.label} {PRIMS.get(prim, hex(prim))} channel {chan}"
            if prim in (0x00, 0x01) and chan == 3:
                text += f": {lapd(body)}"
            elif body:
                text += f" [{body.hex()}]"
            log(text)


def abstract_addr(name):
    """The endpoint's address: NUL, the name, NULs to the full sun_path."""
    raw = name.encode()
    if len(raw) > 106:
        sys.exit("name too long")
    return b"\0" + raw + b"\0" * (107 - len(raw))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True, help="the endpoint's -s name")
    ap.add_argument("--path", required=True, help="socket path for QEMU")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="log every message and decode LAPD")
    args = ap.parse_args()

    if os.path.exists(args.path):
        os.unlink(args.path)
    qlisten = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    qlisten.bind(args.path)
    os.chmod(args.path, 0o600)
    qlisten.listen(1)
    log(f"waiting for QEMU on {args.path}")

    sel = selectors.DefaultSelector()
    sel.register(qlisten, selectors.EVENT_READ, "qlisten")
    qemu = osmo = olisten = None
    taps = {}

    def drop(why):
        nonlocal qemu, osmo, olisten
        for s in (qemu, osmo, olisten):
            if s is not None:
                sel.unregister(s)
                s.close()
        qemu = osmo = olisten = None
        log(f"{why}; waiting for QEMU")

    while True:
        for key, _ in sel.select():
            what = key.data
            if what == "qlisten":
                conn, _ = qlisten.accept()
                if qemu is not None:
                    conn.close()        # one line, one QEMU
                    continue
                qemu = conn
                sel.register(qemu, selectors.EVENT_READ, "qemu")
                olisten = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                olisten.bind(abstract_addr(args.name))
                olisten.listen(1)
                sel.register(olisten, selectors.EVENT_READ, "olisten")
                log(f"QEMU connected; waiting for the endpoint on @{args.name}")
            elif what == "olisten":
                conn, _ = olisten.accept()
                if osmo is not None:
                    conn.close()
                    continue
                osmo = conn
                sel.register(osmo, selectors.EVENT_READ, "osmo")
                taps = {"qemu": Tap("line -> exchange"),
                        "osmo": Tap("exchange -> line")}
                log("endpoint connected: the line is up")
            elif what in ("qemu", "osmo"):
                src = qemu if what == "qemu" else osmo
                try:
                    data = src.recv(65536)
                except OSError:
                    data = b""
                if not data:
                    drop(f"{what} disconnected")
                    break
                dst = osmo if what == "qemu" else qemu
                if dst is None:
                    continue            # QEMU talks before the endpoint is there
                if args.verbose:
                    taps[what].feed(data)
                try:
                    dst.sendall(data)
                except OSError:
                    drop("send failed")
                    break


if __name__ == "__main__":
    main()
