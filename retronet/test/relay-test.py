#!/usr/bin/env python3
"""relay-test.py MODEM: the node's modem relay (wsh-retronet's modem-relay) between a stand-in for
QEMU's serial socket with modemctl=on,modemctl-wait=on and the gateway's modem (a socat address,
e.g. UNIX-CONNECT:/run/wsh-retro/modem/modem.sock). The stand-in listens as QEMU does for
"serialN: socket,modemctl=1"; while "DTR is low" it keeps the relay's connection and sends nothing,
as QEMU does with modemctl-wait; "hang up" closes the connection as QEMU does when the guest drops
DTR. Steps:

  1. DTR low for 2 s: the relay connects once and waits; the modem sees no call (checked with a
     stand-in modem that counts connections).
  2. DTR up: the guest's ATZ, on the connection that waited, gets OK from the gateway's modem.
  3. ATDT<number> reaches the BBS (its banner); prints BBS-UP and waits HOLD seconds, so the caller
     can look at the gateway's connections.
  4. The guest drops DTR: the stand-in closes the connection; prints HUNG-UP and waits HOLD seconds.
  5. The relay is back within 2 s and the modem answers AT in command mode.
  6. With the modem's carrier (CARRIER=1, QEMU's modemctl-carrier): the stand-in reads the relay's
     status bytes (0xff 0x01 DCD on, 0xff 0x00 off). No carrier in command mode; ATDT<FAR_NUMBER>
     (a BBS that hangs up by itself) gives CONNECT and DCD on, then NO CARRIER and DCD off, with the
     relay still connected and the modem in command mode.

Prints TAP-style lines; exit 1 when a step fails. RELAY is the relay's path (default modem-relay
on PATH); BBS_NUMBER and BBS_BANNER the whitelisted BBS (5553, RETRONET-TEST-BBS)."""
import os
import socket
import subprocess
import sys
import tempfile
import time

MODEM = sys.argv[1]
RELAY = os.environ.get("RELAY", "modem-relay")
NUMBER = os.environ.get("BBS_NUMBER", "5553")
BANNER = os.environ.get("BBS_BANNER", "RETRONET-TEST-BBS").encode()
FAR_NUMBER = os.environ.get("FAR_NUMBER", "5554")
FAR_BANNER = os.environ.get("FAR_BANNER", "BYEBBS").encode()
HOLD = float(os.environ.get("HOLD", "3"))
n = failed = 0


def check(desc, ok):
    global n, failed
    n += 1
    if not ok:
        failed += 1
    print(f"{'ok' if ok else 'not ok'} {n} - {desc}", flush=True)
    return ok


def listener(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(path)
    s.listen(4)
    s.settimeout(0.2)
    return s


def accept(s, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            c, _ = s.accept()
            return c
        except socket.timeout:
            pass
    return None


def expect(c, text, seconds=10):
    buf = b""
    c.settimeout(0.2)
    end = time.time() + seconds
    while time.time() < end:
        try:
            chunk = c.recv(4096)
        except socket.timeout:
            continue
        if not chunk:
            break
        buf += chunk
        if text in buf:
            return True, buf
    return False, buf


def relay(serial, modem, carrier="0"):
    env = dict(os.environ, POLL="0.25", CARRIER=carrier)
    return subprocess.Popen([RELAY, serial, modem], env=env, stdout=sys.stderr, stderr=sys.stderr)


tmp = tempfile.mkdtemp()
serial = os.path.join(tmp, "vm.serial0")

# 1. DTR low: the relay's connection waits; a stand-in modem counts what reaches it
fake_modem_path = os.path.join(tmp, "fake-modem.sock")
fake_modem = listener(fake_modem_path)
qemu = listener(serial)
r = relay(serial, f"UNIX-CONNECT:{fake_modem_path}")
c = accept(qemu, 3)
check("DTR low: the relay connects to the VM's port", c is not None)
time.sleep(2)
again = accept(qemu, 0.5)
calls = 0
while accept(fake_modem, 0.3):
    calls += 1
check("DTR low: the relay waits on that connection (no second one)", again is None)
check(f"DTR low: nothing reaches the modem ({calls} connections)", calls == 0)
r.terminate()
r.wait()
for x in (c, again):
    if x:
        x.close()
qemu.close()
os.unlink(serial)

# 2. the same with the real modem; DTR goes up and the guest speaks on the waiting connection
qemu = listener(serial)
r = relay(serial, MODEM)
c = accept(qemu, 3)
if not check("the relay connects and waits", c is not None):
    r.terminate()
    sys.exit(1)
time.sleep(1)
c.sendall(b"ATZ\r")
ok, buf = expect(c, b"OK")
check(f"DTR up: the guest's first command, ATZ, gets OK ({buf!r})", ok)

# 3. a terminal call to the BBS
c.sendall(f"ATDT{NUMBER}\r".encode())
ok, buf = expect(c, BANNER)
check(f"ATDT{NUMBER} reaches the BBS ({buf[-60:]!r})", ok)
print("BBS-UP", flush=True)
time.sleep(HOLD)

# 4. the guest drops DTR: QEMU closes the connection
c.close()
print("HUNG-UP", flush=True)
time.sleep(HOLD)

# 5. DTR up again
c = accept(qemu, 2)
if check("the relay is back after the hang-up", c is not None):
    c.sendall(b"AT\r")
    ok, buf = expect(c, b"OK")
    check(f"... and the modem is in command mode (AT gives OK: {buf!r})", ok)
    c.close()
r.terminate()
r.wait()


# 6. the modem's carrier: decode what QEMU with modemctl-carrier would
class Line:
    def __init__(self, conn):
        self.c = conn
        self.dcd = False
        self.esc = False
        self.data = b""

    def feed(self, chunk):
        for b in chunk:
            if self.esc:
                self.esc = False
                if b == 0xFF:
                    self.data += b"\xff"
                elif b <= 3:
                    self.dcd = bool(b & 1)
                    self.data += b"<DCD %s>" % (b"on" if self.dcd else b"off")
            elif b == 0xFF:
                self.esc = True
            else:
                self.data += bytes([b])

    def until(self, text, seconds=15, start=0):
        self.c.settimeout(0.2)
        end = time.time() + seconds
        while time.time() < end:
            if text in self.data[start:]:
                return True
            try:
                chunk = self.c.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            self.feed(chunk)
        return text in self.data[start:]


os.unlink(serial)
qemu = listener(serial)
r = relay(serial, MODEM, carrier="1")
c = accept(qemu, 3)
if check("carrier: the relay connects and waits", c is not None):
    line = Line(c)
    c.sendall(b"ATZ\r")
    ok = line.until(b"OK") and not line.dcd
    check(f"carrier: ATZ gets OK, no carrier in command mode ({line.data!r})", ok)
    c.sendall(f"ATDT{FAR_NUMBER}\r".encode())
    ok = line.until(FAR_BANNER)
    check(f"carrier: ATDT{FAR_NUMBER} connects: DCD on after CONNECT ({line.data[-60:]!r})",
          ok and b"CONNECT" in line.data and line.dcd)
    ok = line.until(b"<DCD off>")
    check(f"carrier: the BBS hangs up: NO CARRIER, then DCD off ({line.data[-60:]!r})",
          ok and line.data.find(b"NO CARRIER") < line.data.rfind(b"<DCD off>") and not line.dcd)
    mark = len(line.data)
    c.sendall(b"AT\r")
    ok = line.until(b"OK", 5, mark)
    check(f"carrier: still connected, the modem in command mode (AT gives OK: {line.data[mark:]!r})", ok)
    c.close()
r.terminate()
r.wait()

print(f"1..{n}")
sys.exit(1 if failed else 0)
