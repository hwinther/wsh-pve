#!/usr/bin/env python3
"""modem.py <tcp:host:port | unix:path> <step>...: talk to the gateway's modem the way a terminal
program would, without PPP. Steps, in order:

  send:TEXT     send TEXT and a carriage return
  expect:TEXT   wait up to 15 s for TEXT in what the modem sent since the last expect
  absent:TEXT:S TEXT must not come within S seconds
  escape        the escape sequence: 1.2 s of silence, "+++", 1.2 s of silence

Prints everything the modem sent (non-printable bytes as dots). Exit code 0 when every step
passed; on the first one that did not, prints "STEP-FAILED <step>" and exits 1. A connection that
is refused or times out prints "REFUSED" or "TIMEOUT" and exits 2."""
import select
import socket
import sys
import time

target, steps = sys.argv[1], sys.argv[2:]
try:
    if target.startswith("unix:"):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(4)
        s.connect(target[5:])
    else:
        host, port = target[4:].rsplit(":", 1)
        s = socket.create_connection((host, int(port)), timeout=4)
except ConnectionRefusedError:
    print("REFUSED")
    sys.exit(2)
except OSError as e:
    print(f"TIMEOUT {e}")
    sys.exit(2)
s.setblocking(False)
buf = b""


def pump(seconds):
    global buf
    end = time.time() + seconds
    while True:
        left = end - time.time()
        if left <= 0:
            return
        r, _, _ = select.select([s], [], [], left)
        if r:
            try:
                chunk = s.recv(4096)
            except BlockingIOError:
                continue
            if not chunk:
                return
            buf += chunk
            sys.stdout.write("".join(c if 32 <= ord(c) < 127 or c == "\n" else "." for c in chunk.decode("latin-1")))
            sys.stdout.flush()


def wait_for(text, seconds):
    global buf
    end = time.time() + seconds
    while time.time() < end:
        i = buf.find(text.encode())
        if i >= 0:
            buf = buf[i + len(text):]
            return True
        pump(0.1)
    return False


for step in steps:
    kind, _, arg = step.partition(":")
    passed = True
    if kind == "send":
        s.sendall(arg.encode() + b"\r")
    elif kind == "expect":
        passed = wait_for(arg, 15)
    elif kind == "absent":
        text, _, secs = arg.rpartition(":")
        passed = not wait_for(text, float(secs))
    elif kind == "escape":
        pump(1.2)
        s.sendall(b"+++")
        pump(1.2)
    else:
        sys.exit(f"unknown step {step}")
    if not passed:
        print(f"\nSTEP-FAILED {step}")
        sys.exit(1)
print()
s.close()
