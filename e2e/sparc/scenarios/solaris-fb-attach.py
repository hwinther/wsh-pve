"""Whether an installed Solaris attaches a framebuffer (cgthree, tcx), step by step: the driver is
loaded (`modinfo`), attached (`prtconf`, the kernel's messages), its node in /devices, the links
/dev/fbs/* and /dev/fb, and the X server on it are separate questions and are recorded separately. One
VM start per run, so each case is a fresh disk copy and a chain of runs:

    # on ttya: the file systems are clean, the driver files, a root login on ttya for the next boots
    lab.py run scenarios/solaris-fb-attach.py --out <out1> --var STEP=serial --var LOGIN=1 \
        --var MACHINE=SS-600MP --var BIOS=ss600mp.bin --var DISK=<disk copy> ...
    # on the framebuffer: one boot, the state, optionally X; ends at the PROM's `ok`
    lab.py run scenarios/solaris-fb-attach.py --out <out2> --var STEP=fb --var VGA=cg3 ...

  STEP           serial | fb                                                          (none)
  ROOT_PASSWORD  root's password                                                      (none)
  LOGIN          serial: 1 = add the root login on ttya (_solaris_fb.add_ttya_login
                 lists its changes to the disk)                                       (none)
  RECONFIGURE    serial: 1 = touch /reconfigure before the shutdown                   (none)
  PROMENV        serial: 1 = record `printenv` and `show-devs` at the PROM first      (none)
  BOOT_R         fb: 1 = `boot disk -r`, else `boot disk`                             (none)
  OPEN           fb: 1 = when the driver isn't attached, open its nodes in /devices
                 (and /dev/fb) and look again                                         (none)
  HAND           fb: steps to make /dev/fb by hand, comma separated, with the state
                 recorded after each: modload, drvconfig, devlinks, ln                (none)
  X              fb: 1 = with a /dev/fb, start openwin, record its processes,
                 xdpyinfo and the screen                                              (none)
Evidence: state.txt (every command and its output), boot.txt (serial: the console), x.txt, frames/ and
fb-console.txt (fb: the changed framebuffer images and their OCR), result.json (metrics: `states`, the
file systems' state in the image before and after).
"""
import re
import time

from _sparc32 import DEFAULTS as BASE, power_off, qemu_args as sparc32_args
from _solaris_fb import (Frames, add_ttya_login, ask, prom_type, record, serial_login, sh, ttya_login,
                         ufs_states)

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "STEP": "", "ROOT_PASSWORD": "", "LOGIN": "",
            "RECONFIGURE": "", "PROMENV": "", "BOOT_R": "", "OPEN": "", "HAND": "", "X": ""}
DRIVER = {"cg3": "cgthree", "tcx": "tcx"}
DEVICE_STATE = [
    "prtconf | egrep 'cgthree|tcx|framebuffer'",
    "modinfo | egrep 'cgthree|tcx'",
    "ls -l /dev/fb /dev/fbs; ls -lL /dev/fb",
    "find /devices \\( -name 'cgthree*' -o -name '*tcx*' \\) -print",
    "egrep 'cgthree|tcx' /etc/path_to_inst",
    "egrep 'cgthree|tcx|framebuffer' /var/adm/messages | tail -6",
]
FILES = [
    "egrep 'cgthree|tcx' /etc/name_to_major /etc/driver_aliases /etc/minor_perm",
    "ls -l /kernel/drv/cgthree /kernel/drv/tcx",
    "ls -l /platform/sun4m/kernel/drv/cgthree /platform/sun4m/kernel/drv/tcx",
    "grep display /etc/devlink.tab",
    "pkginfo | egrep 'tcx|cg3|xwplt'; ls -ld /usr/openwin/bin/openwin /usr/dt/bin/dtlogin",
]


def qemu_args(v, out):
    v["CONSOLE"] = "fb" if v["STEP"] == "fb" else "serial"
    if v["STEP"] not in ("serial", "fb"):
        raise SystemExit("set STEP=serial or STEP=fb")
    if v["STEP"] == "fb" and v["VGA"] not in DRIVER:
        raise SystemExit("STEP=fb: set VGA=cg3 or VGA=tcx")
    return sparc32_args(v, out)


def prom_settings(m):
    """`printenv` and `show-devs` at the PROM's `ok` on ttya (a Sun PROM that reads ttya)."""
    m.expect(r"\nok ", 600)
    for c in ("printenv", "show-devs"):
        start = m.pos
        m.send(c + "\r")
        while m.expect_any([r"More \[.*\] \?", r"\nok $"], 60) == 0:  # the PROM's pager
            m.send(" ")
        record(m, "prom.txt", m.text[start:m.pos])
    m.pos = 0  # prom_boot() looks for the banner and `ok` again


def serial(m, v):
    if v["PROMENV"]:
        prom_settings(m)
    serial_login(m, v)
    record(m, "boot.txt", m.text)
    slices = [s[1:] for s in m.metrics["ufs_before"]]
    ask(m, "state.txt", DEVICE_STATE + FILES + ["df -k", "mount", "cat /etc/vfstab"])
    ask(m, "state.txt", [f"fsck -m -F ufs /dev/rdsk/c0t3d0s{n}" for n in slices])
    if v["LOGIN"]:
        add_ttya_login(m)
        ask(m, "state.txt", ["cat /etc/ttya-login; tail -3 /etc/inittab; grep CONSOLE /etc/default/login"])
    if v["RECONFIGURE"]:
        ask(m, "state.txt", ["touch /reconfigure; ls -l /reconfigure"])
    m.snap("state recorded")
    power_off(m, "init 0")


def start_x(m, v):
    """openwin from the ttya shell; True when Xsun runs and xdpyinfo answers."""
    sh(m, "HOME=/ OPENWINHOME=/usr/openwin PATH=/usr/openwin/bin:$PATH; export HOME OPENWINHOME PATH")
    sh(m, "(nohup /usr/openwin/bin/openwin < /dev/null > /tmp/openwin.log 2>&1 &)")
    end, ok = time.time() + 300, False
    while time.time() < end and not ok:
        time.sleep(10)
        _, out = sh(m, "ps -e | egrep 'Xsun|xinit|olwm' | sed 's/^/ps: /'")
        if re.search(r"ps: .*Xsun", out):
            _, info = sh(m, "DISPLAY=:0 xdpyinfo | egrep 'dimensions|depth of root'", 120)
            ok = "dimensions" in info
    m.metrics["x"] = ok
    ask(m, "x.txt", ["ps -ef | egrep 'Xsun|xinit|olwm|openwin' | grep -v egrep",
                     "DISPLAY=:0 xdpyinfo | egrep 'dimensions|depth of root|vendor|version'",
                     "cat /tmp/openwin.log"])
    if ok:
        m.fb_stable(5, 300, 1)
    step = m.snap("openwin")
    if step.get("fb_png"):
        from PIL import Image

        m.metrics["x_screen"] = list(Image.open(step["fb_png"]).size)
    return ok


def summary(m, v, label):
    """The device state at one point of the run, each fact on its own, in state.txt and the metrics."""
    drv = DRIVER[v["VGA"]]
    out = ask(m, "state.txt", [f"echo == {label}"] + DEVICE_STATE)
    fact = {"loaded": bool(re.search(rf"^\s*\d+\s+[0-9a-f]+\s.*\b{drv}\b", out, re.M)),
            "attached": bool(re.search(rf"{drv}, instance #\d+\s*$", out, re.M)),
            "node": bool(re.search(rf"^/devices/.*{drv}@[^\n]*:{drv}\d", out, re.M)),
            "fbs_link": bool(re.search(rf"{drv}0 ->", out)),
            "dev_fb": bool(re.search(r"^c[rwx-]{9}.*/dev/fb\s*$", out, re.M))}
    m.metrics.setdefault("states", []).append({"at": label, **fact})
    m.log(f"{label}: {fact}")
    return fact


def fb(m, v):
    drv = DRIVER[v["VGA"]]
    frames = Frames(m)
    m.fb_expect(r"ROM Rev|SPARCsystem|^\s*ok\b", 300, 2)
    m.snap("PROM banner")
    prom_type(m, "boot disk -r" if v["BOOT_R"] else "boot disk")
    ttya_login(m, v)
    m.snap("after the boot")
    ask(m, "state.txt", ["prtconf -vp | egrep 'bootargs|bootpath|stdout'; ls -l /reconfigure",
                         "prtconf -vp | egrep -i 'cgthree|tcx'"])
    fact = summary(m, v, "after the boot")
    if v["OPEN"] and not fact["attached"]:
        ask(m, "state.txt", [f"for d in `find /devices -name '*{drv}*' -type c -print`; do echo open $d; "
                             "( : < $d ); done"])
        fact = summary(m, v, "after opening the node")
    hand = {"modload": f"modload /platform/sun4m/kernel/drv/{drv}", "drvconfig": f"drvconfig -i {drv}",
            "devlinks": "devlinks", "ln": f"ln -s fbs/{drv}0 /dev/fb"}
    for step in filter(None, v["HAND"].split(",")):
        ask(m, "state.txt", [hand[step]])
        fact = summary(m, v, f"after {step}")
    if v["OPEN"] and fact["dev_fb"] and not fact["attached"]:
        ask(m, "state.txt", ["( : < /dev/fb )"])
        fact = summary(m, v, "after opening /dev/fb")
    if v["X"] and fact["dev_fb"]:
        start_x(m, v)
        summary(m, v, "with X")
    m.send("sync; init 0\r")
    m.fb_expect(r"Program\s+terminated", 600, 5)
    m.snap("init 0: the PROM prompt")
    frames.text()
    m.stop()


def run(m, v):
    m.metrics["ufs_before"] = ufs_states(v["DISK"])
    {"serial": serial, "fb": fb}[v["STEP"]](m, v)
    m.metrics["ufs_after"] = ufs_states(v["DISK"])
