#!/usr/bin/env python3
"""Relay a PH-socket between osmo-cc-misdn-endpoint and a QEMU chardev.

osmo-cc-misdn-endpoint's PH-socket (-s/--socket NAME) is a Linux abstract
UNIX socket, and the endpoint is its client: it connects to "\\0NAME" padded
with NULs to the full sun_path, retrying every 2 s. Abstract sockets belong to
a network namespace, so a QEMU on the host cannot meet an endpoint in a
container directly. This relay runs next to the endpoint and serves both ends:

  - a path socket (--path) for QEMU, which connects to it as a client
    (-chardev socket,path=...,server=off,reconnect-ms=...);
  - the abstract name (--name) for the endpoint, bound once QEMU connects,
    so the endpoint sees no line before there is hardware.

Messages pass through unchanged (one PH-socket message: uint8 channel, uint8
primitive, uint16 length in host order, then the data). When the endpoint goes
away the relay closes QEMU too; QEMU's DBRI then takes the line down. With -v
the relay logs every message, and decodes LAPD frames on the D channel.

When QEMU goes away (the VM stops, crashes or restarts), the relay keeps the
endpoint: the terminal is unplugged, the exchange's port is still there. It
tells the endpoint that each channel that was up went down (DACT_IND, the B
channels first), and from then on answers every ACT_REQ with DACT_IND after
1 s, as an NT does when no terminal answers before its timer T1 runs out, and
every DACT_REQ at once; it drops the endpoint's frames. The endpoint clears a
call on the line as it would on a real one. When QEMU comes back, the line
is QEMU's again, after a TEI audit (below). Closing the endpoint instead, as
the relay used to, hangs osmo-cc-misdn-endpoint (a021ee4) when a call is up:
its PH-socket driver answers the ACT_REQs of a closed socket with
DEACTIVATE_IND from within the same call, layer 2 asks again at once, and
the loop fills the endpoint's own wake-up pipe until write() blocks for good.

The TEI audit. A terminal keeps the TEI the network assigned it (Q.921
automatic TEI, 64-126) across deactivations of the line, but an endpoint that
restarts has forgotten every TEI, and it ignores frames for a TEI it doesn't
know. The terminal's first call after a restart then fails: its SABME goes
unanswered until T200 x N200 runs out, it removes its TEI, and only the next
call asks for a new one. So each time an endpoint connects, and each time
QEMU comes back to an endpoint that stayed, before the endpoint sees
anything of the line, the relay does what a network does after losing its TEI
state: it activates the line (ACT_REQ on the D channel), sends TEI management's
Identity remove for all TEIs (Ai 127) twice, and deactivates it again, with
0.2 s between the steps for the terminal's driver to keep up. The
indications this brings from QEMU stay in the relay, and what the endpoint
sends meanwhile waits until the audit is over. A terminal without a TEI
ignores the remove; a line that doesn't come up (no stack in the guest) ends
the audit after 2 s. --no-tei-audit turns it off.

Python standard library only. Usage:

  phsock-relay.py --name <abstract name> --path <socket path> [-v]
                  [--no-tei-audit]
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


PH_DATA_REQ, PH_DATA_IND, PH_ACT_REQ, PH_ACT_IND = 0x00, 0x01, 0x08, 0x09
PH_DACT_REQ, PH_DACT_IND = 0x0c, 0x0d
CHAN_D = 3
NT_T1 = 1.0     # an unplugged line: ACT_REQ gets DACT_IND this much later
PH_MODE_HDLC = 1

# TEI management's Identity remove for every TEI (Ai 127), as the network
# sends it: SAPI 63 with C/R 1 (a command from the network), TEI 127, UI;
# management entity 0x0f, Ri 0, message type 6, Ai 127 with the E bit.
TEI_REMOVE_ALL = bytes([0xfe, 0xff, 0x03, 0x0f, 0x00, 0x00, 0x06, 0xff])


def ph_msg(chan, prim, body=b""):
    return struct.pack("=BBH", chan, prim, len(body)) + body


class Splitter:
    """Cuts one direction's byte stream into whole PH-socket messages."""

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        out = []
        while len(self.buf) >= 4:
            chan, prim, n = struct.unpack("=BBH", self.buf[:4])
            if len(self.buf) < 4 + n:
                break
            out.append((chan, prim, self.buf[4:4 + n], self.buf[:4 + n]))
            self.buf = self.buf[4 + n:]
        return out


def describe(label, chan, prim, body):
    text = f"{label} {PRIMS.get(prim, hex(prim))} channel {chan}"
    if prim in (PH_DATA_REQ, PH_DATA_IND) and chan == CHAN_D:
        text += f": {lapd(body)}"
    elif body:
        text += f" [{body.hex()}]"
    return text


class TeiAudit:
    """The network's TEI removal when an endpoint (re)connects; see above.

    activating: ACT_REQ sent, waiting for ACT_IND (at most TIMEOUT);
    removing: the line is up; the removes go out SETTLE later, so the
        terminal's driver has its receive descriptors back;
    deactivating: DACT_REQ sent SETTLE after the removes, waiting for
        DACT_IND (at most TIMEOUT);
    done."""

    TIMEOUT = 2.0
    SETTLE = 0.2

    def __init__(self, send_line, now):
        self.send_line = send_line
        self.state = "activating"
        self.deadline = now + self.TIMEOUT
        self.sent = 0
        log("TEI audit: activating the line")
        send_line(ph_msg(CHAN_D, PH_ACT_REQ, bytes([PH_MODE_HDLC])))

    @property
    def done(self):
        return self.state == "done"

    def from_line(self, chan, prim, now):
        """A message from QEMU during the audit: True if it is the audit's."""
        if chan != CHAN_D:
            return False
        if prim == PH_ACT_IND and self.state == "activating":
            log("TEI audit: the line is up")
            self.state = "removing"
            self.deadline = now + self.SETTLE
            return True
        if prim == PH_DACT_IND and self.state == "deactivating":
            log("TEI audit: done")
            self.state = "done"
            return True
        # frames the terminal sends meanwhile: the endpoint's line is down
        return prim in (PH_ACT_IND, PH_DATA_IND)

    def tick(self, now):
        if self.state == "done" or now < self.deadline:
            return
        if self.state == "activating":
            log("TEI audit: the line didn't come up")
            self._deactivate(now)
        elif self.state == "removing":
            # Q.921 5.3.2: the network sends Identity remove twice
            log("TEI audit: Identity remove for all TEIs (Ai 127), twice")
            for _ in range(2):
                self.send_line(ph_msg(CHAN_D, PH_DATA_REQ, TEI_REMOVE_ALL))
            self.state = "removed"
            self.deadline = now + self.SETTLE
        elif self.state == "removed":
            self._deactivate(now)
        else:
            log("TEI audit: no deactivation indication; done")
            self.state = "done"

    def _deactivate(self, now):
        self.state = "deactivating"
        self.deadline = now + self.TIMEOUT
        self.send_line(ph_msg(CHAN_D, PH_DACT_REQ))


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
    ap.add_argument("--no-tei-audit", dest="tei_audit", action="store_false",
                    help="don't remove the terminal's TEIs when an endpoint "
                         "connects")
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
    qemu = osmo = olisten = audit = None
    split = {}
    held = []           # the endpoint's messages while the audit runs
    active = set()      # channels QEMU reported up to the endpoint
    pending = []        # (deadline, channel): DACT_IND owed to the endpoint, unplugged

    def drop(why):
        nonlocal qemu, osmo, olisten, audit
        for s in (qemu, osmo, olisten):
            if s is not None:
                sel.unregister(s)
                s.close()
        qemu = osmo = olisten = audit = None
        held.clear()
        active.clear()
        pending.clear()
        log(f"{why}; waiting for QEMU")

    def unplug(why):
        """QEMU is gone, the endpoint stays: the channels that were up go down."""
        nonlocal qemu, audit
        if osmo is None:
            drop(why)
            return
        if qemu is not None:
            sel.unregister(qemu)
            qemu.close()
        qemu = audit = None
        waiting = [struct.unpack("=BBH", raw[:4])[:2] for raw in held]
        held.clear()
        gone = sorted(active, key=lambda c: (c == CHAN_D, c))
        active.clear()
        log(f"{why}: the line is unplugged, the endpoint stays"
            + (f"; DACT_IND on channel {', '.join(map(str, gone))}" if gone else ""))
        for chan in gone:
            if not send(osmo, ph_msg(chan, PH_DACT_IND)):
                return
        for chan, prim in waiting:      # held back by an audit QEMU didn't finish
            unplugged(chan, prim, time.monotonic())

    def unplugged(chan, prim, now):
        """The endpoint's message while no QEMU is there: what an NT does with no TE."""
        if prim == PH_ACT_REQ:
            pending.append((now + NT_T1, chan))
        elif prim == PH_DACT_REQ:
            send(osmo, ph_msg(chan, PH_DACT_IND))

    def owed(now, flush=False):
        """The DACT_INDs whose time has come (all of them with flush)."""
        due = [p for p in pending if flush or p[0] <= now]
        for p in due:
            pending.remove(p)
            if args.verbose:
                log(describe("relay -> exchange", p[1], PH_DACT_IND, b""))
            if not send(osmo, ph_msg(p[1], PH_DACT_IND)):
                return

    def send(dst, data):
        if dst is None:
            return False
        try:
            dst.sendall(data)
            return True
        except OSError:
            if dst is qemu:
                unplug("send to QEMU failed")
            else:
                drop("send to the endpoint failed")
            return False

    def end_audit():
        """The audit is over: the endpoint's held messages go to QEMU."""
        nonlocal audit
        audit = None
        data = b"".join(held)
        held.clear()
        return not data or send(qemu, data)

    while True:
        events = sel.select(timeout=0.2)
        now = time.monotonic()
        if pending:
            owed(now)
        if audit is not None:
            audit.tick(now)
            if audit.done and not end_audit():
                continue
        for key, _ in events:
            what = key.data
            if what == "qlisten":
                conn, _ = qlisten.accept()
                if qemu is not None:
                    conn.close()        # one line, one QEMU
                    continue
                qemu = conn
                sel.register(qemu, selectors.EVENT_READ, "qemu")
                split["qemu"] = Splitter()
                if osmo is not None:
                    # plugged in again: the endpoint stayed
                    owed(now, flush=True)
                    log("QEMU connected again; the endpoint is still there")
                    if args.tei_audit and qemu is not None:
                        audit = TeiAudit(lambda m: send(qemu, m), now)  # noqa: B023
                    continue
                if olisten is None:
                    olisten = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    olisten.bind(abstract_addr(args.name))
                    olisten.listen(1)
                    sel.register(olisten, selectors.EVENT_READ, "olisten")
                split["osmo"] = Splitter()
                log(f"QEMU connected; waiting for the endpoint on @{args.name}")
            elif what == "olisten":
                conn, _ = olisten.accept()
                if osmo is not None:
                    conn.close()
                    continue
                osmo = conn
                sel.register(osmo, selectors.EVENT_READ, "osmo")
                split["osmo"] = Splitter()
                log("endpoint connected: the line is up")
                if args.tei_audit:
                    # qemu is read when the audit sends: None once the line is gone
                    audit = TeiAudit(lambda m: send(qemu, m), now)  # noqa: B023
            elif what in ("qemu", "osmo"):
                src = qemu if what == "qemu" else osmo
                if src is None:
                    continue            # closed by an earlier event of this round
                try:
                    data = src.recv(65536)
                except OSError:
                    data = b""
                if not data:
                    if what == "qemu":
                        unplug("QEMU disconnected")
                    else:
                        drop("the endpoint disconnected")
                    break
                dst = osmo if what == "qemu" else qemu
                label = "line -> exchange" if what == "qemu" else "exchange -> line"
                out = []
                for chan, prim, body, raw in split[what].feed(data):
                    if what == "osmo" and qemu is None:
                        if args.verbose:
                            log(describe("exchange -> unplugged line", chan, prim, body))
                        unplugged(chan, prim, now)
                        continue
                    if dst is None:
                        continue        # QEMU talks before the endpoint is there
                    if audit is not None and what == "qemu" and \
                            audit.from_line(chan, prim, now):
                        if args.verbose:
                            log(describe("line -> relay", chan, prim, body))
                        if audit.done and not end_audit():
                            break       # the rest of this read is the endpoint's
                        continue
                    if args.verbose:
                        log(describe(label, chan, prim, body))
                    if audit is not None and what == "osmo":
                        held.append(raw)
                        continue
                    if what == "qemu":
                        if prim == PH_ACT_IND:
                            active.add(chan)
                        elif prim == PH_DACT_IND:
                            active.discard(chan)
                    out.append(raw)
                if audit is not None and audit.done and not end_audit():
                    break
                if out and dst is not None and not send(dst, b"".join(out)):
                    break

if __name__ == "__main__":
    main()
