"""An installed Solaris moved from the serial console to a framebuffer (`lab.py install --vga
cg3|tcx|cg6|cg14|ati`), in two boots:

STEP=prepare (the VM still on ttya, `vga: serial0`): logs in, adds a temporary root login on ttya for
the next boot (the console moves to the framebuffer, and ttya would otherwise be silent: the same
login as solaris-tcx-packages.py TTYA_LOGIN), touches /reconfigure and shuts down. Then the VM's
display is switched (install.py: `qm set --vga cg3`).

STEP=boot (the VM with the framebuffer, the console on it): the reconfigure boot (a Sun PROM gets
`boot disk` typed on the keyboard, _sparc32.fb_prom_boot), then on the ttya login: /dev/fb must be
a character device that is the framebuffer FB (`ls -l /dev/fb` names its driver: cgthree, tcx,
cgsix, cgfourteen, m64); when the reconfigure boot didn't make it (cgthree not attached), the driver
is loaded and linked by hand (modload, `drvconfig -i <drv>; devlinks`, `ln -s fbs/<drv>0 /dev/fb`)
and dtlogin restarted. Then dtlogin must come up (dtgreet running, its screen on the framebuffer:
not blank, OCR "user name"), the temporary login is removed (/etc/default/login restored) and the
system shut down with `init 5` (the shutdown messages go to the framebuffer).

    lab.py run scenarios/solaris-framebuffer.py --out /mnt/runs/fb1 --var STEP=prepare \
        --var DISK=/mnt/runs/fb/disk.raw --var ROOT_PASSWORD=wshlab
    lab.py run scenarios/solaris-framebuffer.py --out /mnt/runs/fb2 --var STEP=boot \
        --var DISK=/mnt/runs/fb/disk.raw --var ROOT_PASSWORD=wshlab --var VGA=cg3 --var CONSOLE=fb --var FB=cg3

  STEP           prepare | boot                                                       (none)
  ROOT_PASSWORD  root's password                                                      (none)
  FB             cg3 | tcx | cg6 | cg14 | ati: the framebuffer the boot must find (through PVE the
                 VM's vga gives VGA and CONSOLE; in the lab pass VGA=<FB> CONSOLE=fb too;
                 ati is sun4u's and runs through PVE only)                             (cg3)
  RES            the framebuffer's size the screenshots must have        (FB's: SIZE below)
  BOOT_TIMEOUT   s from QEMU's start to the ttya login (a reconfigure boot)           (1800)
Metrics (result.json): fb_link ("reconfigure": the boot made /dev/fb; "by hand"), dev_fb (`ls -l`),
dtlogin_s (QEMU start to dtgreet).
"""
import re
import time

from _sparc32 import (DEFAULTS as BASE, TTYA_LOGIN_INITTAB, TTYA_LOGIN_SCRIPT, fb_prom_boot, login, power_off,
                      prom_boot, qemu_args as sparc32_args)

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "STEP": "", "ROOT_PASSWORD": "", "FB": "cg3",
            "RES": "", "BOOT_TIMEOUT": "1800"}
# Solaris's driver of each framebuffer
DRIVER = {"cg3": "cgthree", "tcx": "tcx", "cg6": "cgsix", "cg14": "cgfourteen", "ati": "m64"}
# the size each one comes up at: QEMU's cg3, TCX, cg6 and cg14 (8 MB of VRAM) without -g; the Rage Pro
# as OpenBIOS sets it (its FCode ROM's 1152x900, which Solaris keeps)
SIZE = {"cg3": "1024x768", "tcx": "1024x768", "cg6": "1152x900", "cg14": "1280x1024", "ati": "1152x900"}
LOGIN_SAVED = "/etc/default/login.wsh-lab"


def qemu_args(v, out):
    if v["STEP"] == "boot" and v["VGA"] == "none":
        raise SystemExit("STEP=boot: set VGA=<FB> CONSOLE=fb (through PVE the VM's vga gives them)")
    return sparc32_args(v, out)


def sh(m, command, timeout=300):
    """One shell command at the root prompt (the tty takes 256 characters a line); returns (exit
    status, output without the echoed command)."""
    m.send(f"{command}; echo DONE-$?\r")
    r = m.expect(r"^((?:.*\n)*?).*DONE-(\d+)\s*\n", timeout)
    out = r.group(1)
    return int(r.group(2)), out.split("\n", 1)[1] if "\n" in out else ""


def prepare(m, v):
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 600)
    m.snap("kernel banner")
    login(m, password=v["ROOT_PASSWORD"])
    sh(m, f"rm -f /etc/ttya-login; test -f {LOGIN_SAVED} || cp -p /etc/default/login {LOGIN_SAVED}")
    for line in TTYA_LOGIN_SCRIPT:
        sh(m, "echo '" + line + "' >> /etc/ttya-login")
    sh(m, f"chmod 755 /etc/ttya-login; grep '^ta:' /etc/inittab >/dev/null || echo '{TTYA_LOGIN_INITTAB}' >> /etc/inittab")
    sh(m, "sed 's/^CONSOLE=/#CONSOLE=/' /etc/default/login > /tmp/login && cp /tmp/login /etc/default/login")
    sh(m, "touch /reconfigure; tail -2 /etc/inittab; grep CONSOLE /etc/default/login")
    m.snap("temporary ttya login, /reconfigure")
    power_off(m, "init 5")


def ttya_login(m, v):
    m.expect(r"ttya login:", int(v["BOOT_TIMEOUT"]))
    m.snap("ttya login (the console is on the framebuffer)")
    m.send("root\r")
    if v["ROOT_PASSWORD"]:
        m.expect(r"[Pp]assword:", 60)
        m.send(v["ROOT_PASSWORD"] + "\r")
    m.expect(r"#\s*$", 120)
    sh(m, "PS1='# '; export PS1")


def dev_fb_ok(m, drv):
    """Whether /dev/fb is a character device and the link names the driver; returns (ok, ls -l)."""
    rc, out = sh(m, "test -c /dev/fb && ls -l /dev/fb")
    line = next((x for x in out.splitlines() if "/dev/fb" in x), out.strip())
    return rc == 0 and re.search(rf"{drv}\d*\b|{drv}@", line) is not None, line


def wait_dtlogin(m, timeout=600):
    end = time.time() + timeout
    while time.time() < end:
        _, out = sh(m, "ps -e | egrep 'Xsun|dtgreet' | sed 's/^/ps: /'")
        if re.search(r"ps: .*dtgreet", out):
            return True
        time.sleep(10)
    return False


def boot(m, v):
    fb = v["FB"]
    size = tuple(int(x) for x in (v["RES"] or SIZE[fb]).split("x")[:2])
    drv = DRIVER[fb]
    if v.get("ARCH") != "sparc64" and not v["BIOS"].startswith("openbios"):
        fb_prom_boot(m)  # a Sun PROM: the network boot stopped, `boot disk` on the keyboard
    ttya_login(m, v)
    _, info = sh(m, f"ls -l /dev/fb /dev/fbs; modinfo | egrep '{drv}'; prtconf -F; grep -i '{drv}' /var/adm/messages | tail -3")
    ok, line = dev_fb_ok(m, drv)
    m.metrics["fb_link"] = "reconfigure" if ok else "by hand"
    if not ok:
        # the reconfigure boot didn't attach the driver or make the link (2.5.1 on the SS-600MP's Sun
        # PROM): load it, make its /devices node and /dev/fbs link, and point /dev/fb at it
        m.log(f"/dev/fb after the reconfigure boot: {line!r}; linking {drv} by hand")
        sh(m, f"modload /kernel/drv/{drv}; drvconfig -i {drv}; devlinks", 300)
        sh(m, f"rm -f /dev/fb; ln -s fbs/{drv}0 /dev/fb")
        ok, line = dev_fb_ok(m, drv)
        if not ok:
            raise AssertionError(f"no /dev/fb for {drv}, also by hand: {line!r}\n{info}")
        sh(m, "/etc/init.d/dtlogin stop; sleep 5; /etc/init.d/dtlogin start", 120)
    m.metrics["dev_fb"] = line
    m.log(f"/dev/fb: {line} ({m.metrics['fb_link']})")
    m.snap(f"/dev/fb is the {fb}")
    if not wait_dtlogin(m):
        _, err = sh(m, "tail -8 /var/dt/Xerrors")
        raise AssertionError(f"dtlogin didn't come up on the {fb}; /var/dt/Xerrors:\n{err}")
    m.metrics["dtlogin_s"] = round(m.elapsed(), 1)
    m.fb_stable(5, 300, 1)
    m.fb_expect(r"user\s*name|Welcome to", 300)
    step = m.snap(f"dtlogin on the {fb}")
    if step.get("fb_png"):
        m.fb_check(step["fb_png"], size)
    # the temporary login goes again: root logs in on the console (the framebuffer) only, as before
    sh(m, f"grep -v '^{TTYA_LOGIN_INITTAB}$' /etc/inittab > /tmp/inittab && cp /tmp/inittab /etc/inittab")
    sh(m, f"cp -p {LOGIN_SAVED} /etc/default/login && rm -f {LOGIN_SAVED} /etc/ttya-login")
    rc, out = sh(m, "grep -c ttya-login /etc/inittab; grep '^CONSOLE=' /etc/default/login")
    if "CONSOLE=/dev/console" not in out:
        raise AssertionError(f"/etc/default/login not restored:\n{out}")
    m.send("sync; init 5\r")  # its messages go to the framebuffer; the login on ttya ends with it
    m.wait_exit(600)


def run(m, v):
    if v["STEP"] == "prepare":
        prepare(m, v)
    elif v["STEP"] == "boot":
        if v["FB"] not in DRIVER:
            raise ValueError(f"FB {v['FB']!r}: cg3, tcx, cg6, cg14 or ati")
        boot(m, v)
    else:
        raise ValueError(f"STEP {v['STEP']!r}: prepare or boot")
