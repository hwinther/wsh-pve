"""Check the retro net's dial-in ISP (FreeBSD 4.11 after freebsd4-firstboot.py with ISP=yes) without a
gateway: log in as root on the VGA console, the marker, `isp-setup check` (the ISP's own check of each
service), then a call on COM1 with the scenario as the modem: mgetty's init strings, RING, ATA,
CONNECT, the banner, a user's login and shell, the logout. Then `shutdown -p now`.

    lab.py run scenarios/freebsd4-isp-check.py --out /work/check --var DISK=/work/disk.raw --var ROOT_PASSWORD=wshlab

  ROOT_PASSWORD  root's password                                          (none)
  COMMANDS       run at the root prompt on the VGA console                (none)
  CHECK          a regex on the screen after them                          (none)
  CALL           no: without the call (a gateway's modem is on COM1)      (yes)
  CALL_USER, CALL_PASSWORD  the caller's account                          (alice, alice-isp)
  IDLE_BELOW     percent of a core QEMU may use after the checks         (none)

The scenario boots whatever the disk holds and changes it: give it a copy outside PVE.
"""
import re
import time

import _dos
import _freebsd4

DEFAULTS = {**_freebsd4.DEFAULTS, "SERIAL1": "yes", "ROOT_PASSWORD": "", "COMMANDS": "", "CHECK": "", "CALL": "yes",
            "CALL_USER": "alice", "CALL_PASSWORD": "alice-isp", "IDLE_BELOW": ""}


def qemu_args(v, out):
    return _freebsd4.qemu_args(v, out)


def run(m, v):
    t0 = time.time()
    if v["CALL"] == "yes":  # mgetty initializes the modem as soon as init starts it
        m.expect(r"ATZ", 300)
        m.send("\r\nOK\r\n", delay=0)
        m.expect(r"ATE0", 30)
        m.send("\r\nOK\r\n", delay=0)
    _freebsd4.vga_login(m, v["ROOT_PASSWORD"])
    m.metrics["login_s"] = round(time.time() - t0, 1)
    if v["COMMANDS"]:
        out = _freebsd4.vga_shell(m, v["COMMANDS"])
        m.vga_snap("system state")
        if v["CHECK"] and not re.search(v["CHECK"], out):
            raise AssertionError(f"no {v['CHECK']!r} on the screen after {v['COMMANDS']!r}:\n{out}")
    out = _freebsd4.vga_shell(m, "isp-setup check")
    m.vga_snap("isp-setup check")
    m.metrics["services_ok"] = len(re.findall(r"^ok ", out, re.M))
    if "FAIL" in out or not m.metrics["services_ok"]:
        raise AssertionError(f"isp-setup check:\n{out}")
    if v["CALL"] == "yes":
        call(m, v)
    if v["IDLE_BELOW"]:
        time.sleep(3)
        m.cpu_use(10, below=float(v["IDLE_BELOW"]))
    _freebsd4.power_off(m, vga=True)


def call(m, v):
    """A terminal call on COM1, the lab being the modem and the caller."""
    m.send("\r\nRING\r\n", delay=0)
    m.expect(r"ATA", 30)
    m.send("\r\nCONNECT 115200\r\n", delay=0)
    m.expect(r"dial-in", 60)
    m.expect(r"login: ?$", 30)
    m.send(v["CALL_USER"] + "\r")
    m.expect(r"[Pp]assword: ?$", 30)
    time.sleep(1)
    m.send(v["CALL_PASSWORD"] + "\r")
    m.expect(r"^\$ ?$", 60)
    m.send("echo SHELL-$((6*7)); tty\r")
    m.expect(r"^SHELL-42\n/dev/cuaa0", 30)
    m.snap("a caller's shell on COM1")
    m.send("exit\r")
    m.expect(r"ATZ", 60)  # the line is back: init started mgetty again
    m.log("the call ended and mgetty initialized the modem again")
