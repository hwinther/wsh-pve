"""What solaris-fb-attach.py and solaris-stop.py share: a root login on ttya while Solaris's console is on
a framebuffer, the framebuffer console as text, the PROM's `ok` typed on the Sun keyboard, and the state
of an image's UFS file systems read from the image itself."""
import os
import re
import struct
import threading
import time

from _sparc32 import login, prom_boot

# Like _sparc32.TTYA_LOGIN_SCRIPT, but it looks for the framebuffer in the PROM's device tree: `prtconf
# -F` asks the kernel about the console framebuffer, which must not be what loads its driver here.
TTYA_LOGIN = ["#!/bin/sh", '/usr/sbin/prtconf -vp | egrep "cgthree|tcx" >/dev/null || exec sleep 99999999',
              'exec /usr/lib/saf/ttymon -g -h -p "ttya login: " -d /dev/term/a -l 9600']
INITTAB = "ta:234:respawn:/etc/ttya-login"

MAINTENANCE = r"[Rr]oot password for system maintenance"


def sh(m, command, timeout=300):
    """One command at the root prompt on ttya (256 characters a line); (exit status, output)."""
    m.send(f"{command}; echo DONE-$?\r")
    r = m.expect(r"^((?:.*\n)*?)(.*)DONE-(\d+)\s*\n", timeout)
    out = r.group(1) + r.group(2)
    return int(r.group(3)), out.split("\n", 1)[1] if "\n" in out else out


def record(m, name, text):
    with open(os.path.join(m.out, name), "a", encoding="utf-8") as f:
        f.write(text.rstrip("\n") + "\n\n")


def ask(m, log, commands, timeout=300):
    """Run each command and append it with its output to <out>/<log>; returns all the output."""
    all_out = ""
    for c in commands:
        rc, out = sh(m, c, timeout)
        record(m, log, f"# {c}\n{out.rstrip()}\n[exit {rc}]")
        all_out += out
    return all_out


def add_ttya_login(m):
    """The changes to the disk: /etc/ttya-login (new), one line at the end of /etc/inittab, and
    CONSOLE= commented out in /etc/default/login (root may then log in on ttya)."""
    sh(m, "rm -f /etc/ttya-login")
    for line in TTYA_LOGIN:
        sh(m, f"echo '{line}' >> /etc/ttya-login")
    sh(m, f"chmod 755 /etc/ttya-login; grep '^ta:' /etc/inittab >/dev/null || echo '{INITTAB}' >> /etc/inittab")
    sh(m, "sed 's/^CONSOLE=/#CONSOLE=/' /etc/default/login > /tmp/login && cp /tmp/login /etc/default/login")


def ttya_login(m, v, timeout=1800):
    m.expect(r"ttya login:", timeout)
    m.send("root\r")
    if v["ROOT_PASSWORD"]:
        m.expect(r"[Pp]assword:", 60)
        m.send(v["ROOT_PASSWORD"] + "\r")
    m.expect(r"#\s*$", 120)
    sh(m, "PS1='# '; export PS1")


def serial_login(m, v):
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 600)
    login(m, password=v["ROOT_PASSWORD"])
    sh(m, "PS1='# '; export PS1")


def prom_type(m, line, timeout=300):
    """Type `line` at the PROM's `ok` on the framebuffer, checked by OCR before Return."""
    m.fb_expect_any([r"^\s*ok\b"], timeout, 2, tail=3)
    m.fb_stable(3, 120, 1)
    m.fb_type(line, hold=100, delay=0.3)
    m.fb_expect(r"ok\s+" + r"\s*".join(re.escape(w) for w in line.split()), 30, 2)
    m.snap(f"PROM: {line}")
    m.fb_type("\r")


class Frames:
    """Every framebuffer image that differs from the one before (polled each `every` seconds), kept as
    <out>/frames/NNNN-<seconds>.png; text() is their OCR, one block per frame. Fast output can scroll
    past between two polls."""

    def __init__(self, m, every=1.0, limit=900):
        self.m, self.every, self.limit = m, every, limit
        self.dir = os.path.join(m.out, "frames")
        os.makedirs(self.dir, exist_ok=True)
        self.files, self.stopped = [], False
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        from PIL import Image, ImageChops

        last = None
        while not self.stopped and len(self.files) < self.limit:
            try:
                img = Image.open(self.m.screendump("_frames")).convert("RGB")
            except Exception:
                return  # QEMU has gone
            if last is None or ImageChops.difference(img, last).getbbox():
                path = os.path.join(self.dir, f"{len(self.files):04d}-{self.m.elapsed():.0f}s.png")
                img.save(path)
                self.files.append(path)
                last = img
            time.sleep(self.every)

    def stop(self):
        self.stopped = True
        self.thread.join(10)

    def save_now(self, tag):
        """One more frame after stop(), changed or not, as NNNN-<seconds>s-<tag>.png (past the limit)."""
        from PIL import Image

        path = os.path.join(self.dir, f"{len(self.files):04d}-{self.m.elapsed():.0f}s-{tag}.png")
        Image.open(self.m.screendump("_frames")).convert("RGB").save(path)
        self.files.append(path)
        return path

    def text(self, name="fb-console.txt"):
        self.stop()
        blocks = [f"=== {os.path.basename(p)}\n{self.m.fb_text(p)}" for p in self.files]
        record(self.m, name, "\n".join(blocks))
        return "\n".join(blocks)


CLEAN = {0x00: "active", 0x01: "clean", 0x02: "stable", 0xFD: "logging", 0xFE: "suspended", 0xFF: "bad"}
FSOKAY = 0x7C269D38


def ufs_states(image):
    """{slice: "clean", "stable", "active (not clean)", ...} from the superblocks (fs_clean, and
    fs_state + fs_time, which must be FSOKAY for fs_clean to count) of a Sun-labelled image."""
    states = {}
    with open(image, "rb") as f:
        lab = f.read(512)
        heads, sectors = struct.unpack_from(">2H", lab, 420 + 16)
        for i in range(8):
            cyl, blocks = struct.unpack_from(">II", lab, 444 + 8 * i)
            if not blocks or i == 2:
                continue
            f.seek(cyl * heads * sectors * 512 + 8192)
            sb = f.read(1376)
            if struct.unpack_from(">I", sb, 1372)[0] != 0x00011954:
                continue
            fs_time, = struct.unpack_from(">I", sb, 32)
            fs_state, = struct.unpack_from(">I", sb, 1336)
            ok = (fs_state + fs_time) & 0xFFFFFFFF == FSOKAY
            states[f"s{i}"] = (f"{CLEAN.get(sb[209], hex(sb[209]))}, "
                               f"fs_state {'matches' if ok else 'does not match'} fs_time, "
                               f"mounted on {sb[212:724].split(bytes(1))[0].decode('latin-1')}")
    return states
