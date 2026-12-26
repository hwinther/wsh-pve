"""NetBSD's ddb on ttya under Sun's OpenBoot, with whole lines written to the serial port at once.

    lab.py run scenarios/netbsd-ddb-paste.py --out /mnt/runs/ddb-paste \
        --var TEMPLATE=/mnt/os/disks/install-netbsd111-sparc64.raw

ddb polls the console (sabtty_cngetc()): it takes one character and frees everything else that the
SAB 82532's receive FIFO holds. A line pasted there reached it whole only since the receiver takes one
character per character time (pve-qemu wsh/0468); before, all but the first character was lost.

After the login a BREAK enters ddb. Each of LINES is sent in one write and must come back whole in
ddb's echo; `c`, sent the same way, resumes the guest. Then a line of PASTE characters is sent in one
write to the shell, whose console is interrupt-driven, and must come back whole too.

  LINES     ddb commands, separated by ' ;; '                  (print 1234 ;; print 5a5a+1 ;; show uvmexp)
  PASTE     the length of the line for the shell               (200)

Metrics (result.json): boot_s, paste_s (the shell's line, first to last character back).
"""
import re
import time

from _sparc64 import DEFAULTS as BASE, guest_defaults, login, power_off, qemu_args as sparc64_args

DEFAULTS = {**BASE, "BIOS": "ultra5-obp-3.31.bin", "MEM": "1024", "BOOT": "c", "GUEST": "netbsd", "PROMPT": "",
            "USER": "", "PASSWORD": "wshlab", "POWEROFF": "", "COMMANDS": "", "TIMEOUT": "600",
            "LINES": "print 1234 ;; print 5a5a+1 ;; show uvmexp", "PASTE": "200"}
DDB = r"db(?:\{\d+\})?> $"


def qemu_args(v, out):
    guest_defaults(v)
    return sparc64_args(v, out)


def paste(m, text):
    m.ser.sendall(text.encode("latin-1"))


def run(m, v):
    login(m, v, int(v["TIMEOUT"]))
    m.metrics["boot_s"] = round(time.time() - m.t0, 1)
    m.qmp.cmd("chardev-send-break", id="ttya")
    m.expect(DDB, 60)
    for line in (x.strip() for x in v["LINES"].split(";;")):
        paste(m, line + "\r")
        m.expect(rf"{re.escape(line)}\r*\n((?:.*\n)*?){DDB}", 30)
        m.snap(f"ddb: {line}")
    paste(m, "c\r")
    time.sleep(2)
    m.send("\r")
    m.expect(r"[#$] ?$", 60)
    text = ("0123456789" * (int(v["PASTE"]) // 10 + 1))[:int(v["PASTE"])]
    t0 = time.time()
    paste(m, f"echo {text}\r")
    m.expect(rf"^{text}\r*$", 60)
    m.metrics["paste_s"] = round(time.time() - t0, 2)
    m.snap("the shell's line")
    power_off(m, v)
