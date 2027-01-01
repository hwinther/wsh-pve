"""Solaris 9's own `ffb` driver and X on the Creator3D (VGA=ffb, Sun's OpenBoot 3.31 on the Ultra 5/10,
or OpenBIOS with its patch 0054: BIOS=openbios-sparc64, MACHINE=sun4u,sun-keyboard=on as qemu-server
gives it):
boots an installed Solaris 9 disk with the console on ttya and the Solaris 9 DVD as the CD-ROM, adds
the FFB packages from the DVD (`pkgadd`), attaches the driver (`devfsadm -i ffb`) and checks it
(modinfo, prtconf -D, /dev/fbs/ffb0), then starts Xsun on /dev/fbs/ffb0 with a few clients and checks
the screen pixel by pixel, optionally starts a CDE session, and powers off. pve-qemu wsh/0347
(submodules/SPARC.md, "The Creator3D (FFB) on sun4u").

    lab.py run scenarios/solaris-ffb-x.py --out /mnt/runs/ffbx \\
        --var DISK=/mnt/runs/ffbx/disk.raw --var ISO=/mnt/os/iso/SOL_9_SPARC_DVD.iso

The stored disk (install-sol9-sun4u.raw, End User cluster: CDE and Xsun) has no FFB packages: the
installer adds them only when it finds an FFB. The disk is changed: give it a copy.

  PRODUCT   the package directory on the DVD's slice 0           (Solaris_9/Product)
  PKGS      packages to add: the 32- and 64-bit driver, its configuration, the X server's
            ddxSUNWffb module                                    (SUNWffb.u SUNWffbx.u SUNWffbcf SUNWffbw)
  CD_DEV    the DVD's slice 0 (IDE secondary master, the same under both firmware) (/dev/dsk/c0t2d0s0)
  X         x: Xsun with xsetroot, xlogo and an xterm, checked by pixels and OCR; cde: that, then
            a CDE session (Xsession: dtwm, the front panel) checked for not being blank  (x)
  X_WAIT    seconds to wait for each X client to draw            (60)
  FFBCONFIG arguments for ffbconfig after the driver attached, e.g. "-res 1600x1200x75 now noconfirm" (the
            mode then; ffbconfig -prconf is logged either way)  (none)
  X_SIZE    the screen's size X then has, WIDTHxHEIGHT          (FFB_RES's, or 1152x900)
  XTESTS    space-separated checks with ffb/xcheck.c, compiled in the guest (Solaris 10 has a compiler;
            Solaris 9 and older need CC_PKGS or one installed):  ("")
              poly  314 polygons at depths 8 and 24, drawn by the card in a window and by the X server
                    in a pixmap; none may differ. Zero-width lines are counted too, but never fail
                    the run: X11 leaves their pixels to the server, and 46 of 314 differ
              move  a 24-bit window moved over the CDE desktop (needs X=cde) for 8 s, 25 screendumps a
                    second; at most MOVE_BAD of them may have a colour that the still screen lacks
  MOVE_BAD  see XTESTS: the card holds a moved window back for 100 ms at most, so a busy host may show one  (2)
  CC_PKGS   DVD compiler and development packages to add if missing  ("")

The checks on the screenshot (X_SIZE, the X server's 8-bit PseudoColor root window): the root window
xsetroot painted (FFB fast fill, the DAC's colour table through the window lookup), xlogo's
X (POLYGON: some black, some white in its window), the xterm's text (the FONT register; OCR).
XTESTS fail the run only after the power-off ("the rest passed"). Solaris 7 and older have no devfsadm:
drvconfig and devlinks attach the driver there.
Metrics (result.json): pkgadd_s, x_s (Xsun start to the server answering), cde_s, poly_differ_8 and _24,
lines_differ_8 and _24, move_frames, move_bad.
"""
import hashlib
import os
import re
import subprocess
import tempfile
import time

from _sparc64 import DEFAULTS as BASE, ffb_size, guest_defaults, login, power_off, qemu_args as sparc64_args, shell

DEFAULTS = {**BASE, "BIOS": "ultra5-obp-3.31.bin", "MEM": "1024", "VGA": "ffb", "CONSOLE": "serial",
            "BOOT": "c", "GUEST": "solaris", "PROMPT": "", "USER": "", "PASSWORD": "wshlab", "POWEROFF": "",
            "COMMANDS": "", "TIMEOUT": "1800", "PRODUCT": "Solaris_9/Product",
            "PKGS": "SUNWffb.u SUNWffbx.u SUNWffbcf SUNWffbw", "CD_DEV": "/dev/dsk/c0t2d0s0", "X": "x",
            "X_WAIT": "60", "FFBCONFIG": "", "X_SIZE": "", "XTESTS": "", "MOVE_BAD": "2", "CC_PKGS": ""}

# pkgadd without questions (as _sparc32.PKGADD_ADMIN); written a line at a time: the tty takes 256
# characters a line
ADMIN = ["mail=", "instance=overwrite", "partial=nocheck", "runlevel=nocheck", "idepend=nocheck",
         "rdepend=nocheck", "space=nocheck", "setuid=nocheck", "conflict=nocheck", "action=nocheck",
         "basedir=default"]
OW = "/usr/openwin/bin"
ROOT_RGB = (0xff, 0x80, 0x00)  # xsetroot's colour, far from black, white and the default weave
LOGO = (100, 100, 200, 200)    # xlogo's window: x, y, width, height
TERM = (500, 100)              # the xterm's top left corner
TERM_TEXT = "FFBTEXT"
SHAPES = 300                   # xcheck's random shapes; it adds 14 diamonds
MOVE_S, MOVE_MS = 8, 300       # how long a window is moved, and the time between two moves


def qemu_args(v, out):
    guest_defaults(v)
    return sparc64_args(v, out)


def check(m, command, pattern, what, timeout=600):
    out, _ = shell(m, command, timeout)
    if not re.search(pattern, out, re.M):
        m.snap(f"check failed: {what}")
        raise AssertionError(f"{what}: no {pattern!r} in the output of {command!r}:\n{out}")
    return out


def add_packages(m, v):
    # vold holds the CD-ROM: unmount its mounts, stop it and mount the DVD's slice 0 by hand (Solaris
    # 8's vold may still hold the mount after volmgt stop)
    shell(m, "for d in `mount | awk '$1 ~ /^[/]cdrom[/]/ {print $1}'`; do umount $d; done; "
             "/etc/init.d/volmgt stop; sleep 3; pkill -9 vold; sleep 2; umount /vol 2>/dev/null; mkdir -p /dvd")
    check(m, f"mount -F hsfs -o ro {v['CD_DEV']} /dvd && ls /dvd/{v['PRODUCT']} | grep -c SUNWffb",
          r"^\s*[1-9]", "the DVD's FFB packages")
    shell(m, "rm -f /tmp/admin")
    for line in ADMIN:
        shell(m, f"echo {line} >> /tmp/admin")
    t0 = time.time()
    shell(m, f"pkgadd -n -a /tmp/admin -d /dvd/{v['PRODUCT']} {v['PKGS']}", 1800)
    m.metrics["pkgadd_s"] = round(time.time() - t0, 1)
    names = " ".join(p.split(".")[0] for p in v["PKGS"].split())
    check(m, f"pkginfo {names} | wc -l", rf"^\s*{len(v['PKGS'].split())}\s*$", "pkginfo of the packages")
    m.snap("packages added")


def mount_cd(m, v, cd):
    """Put the ISO `cd` in the DVD's drive and mount it on /demo."""
    shell(m, "umount /dvd")
    m.change_medium("drive-cd", cd)
    time.sleep(5)
    shell(m, "mkdir -p /demo")
    # Solaris 10 can report "no such device" on the first open after a media change.
    check(m, f"for i in 1 2 3; do mount -F hsfs -o ro {v['CD_DEV']} /demo && "
             "echo demo-mounted && break; sleep 5; done", r"^demo-mounted$", "the demo CD")


def probe_compiler(m, v):
    if v["CC_PKGS"]:
        shell(m, f'pkgs=; for p in {v["CC_PKGS"]}; do pkginfo -q "$p" || pkgs="$pkgs $p"; done')
        shell(m, f'test -z "$pkgs" || pkgadd -n -a /tmp/admin -d /dvd/{v["PRODUCT"]} $pkgs', 1800)
    find = ("for c in /usr/sfw/bin/gcc /opt/sfw/bin/gcc /usr/ccs/bin/cc /opt/SUNWspro/bin/cc /usr/bin/cc; "
            'do test -x "$c" && echo "CC=$c" && break; done')
    out, _ = shell(m, find)
    cc = re.search(r"^CC=(/\S+)$", out, re.M)
    if not cc:
        raise AssertionError("GLX_PROBES and XTESTS need a Solaris C compiler")
    return cc.group(1)


def attach(m, v=None):
    shell(m, "if test -x /usr/sbin/devfsadm; then devfsadm -i ffb; else drvconfig -i ffb; devlinks; fi", 300)
    check(m, "modinfo | grep ffb", r"ffb \((Creator graphics|ffb\.c)", "the driver loaded")
    check(m, "prtconf -D | grep ffb", r"SUNW,ffb, instance #0 \(driver name: ffb\)", "the driver attached")
    check(m, "ls -l /dev/fbs/ffb0", r"SUNW,ffb@1e,0:ffb0", "/dev/fbs/ffb0")
    if v and v.get("FFBCONFIG"):
        shell(m, f"/usr/sbin/ffbconfig -dev /dev/fbs/ffb0 {v['FFBCONFIG']}", 300)
    shell(m, "/usr/sbin/ffbconfig -dev /dev/fbs/ffb0 -prconf", 300)
    m.snap("ffb attached")


def x_size(v):
    """The size of X's screen: X_SIZE, or the card's start mode"""
    if v.get("X_SIZE"):
        w, h = v["X_SIZE"].split("x")[:2]
        return int(w), int(h)
    return ffb_size(v)


def start_x(m, v):
    # (a command ending in & would end in "&;" before shell()'s marker: & true)
    shell(m, f"{OW}/Xsun :0 -dev /dev/fbs/ffb0 -nobanner > /tmp/x.log 2>&1 & true")
    t0 = time.time()
    # Xsun may refuse the next connection while resetting after its last client.
    check(m, f"for i in 1 2 3 4 5 6 7 8 9 10 11 12; do {OW}/xdpyinfo -display :0 >/tmp/ffb.info 2>&1 && break; "
             "sleep 10; done; grep 'depth of root' /tmp/ffb.info", r"depth of root window:\s+8",
          "Xsun on /dev/fbs/ffb0 (8-bit root window)", 300)
    m.metrics["x_s"] = round(time.time() - t0, 1)
    w, h = x_size(v)
    check(m, "grep dimensions /tmp/ffb.info", rf"dimensions:\s+{w}x{h} pixels",
          f"Xsun's screen of {w}x{h}")
    shell(m, "DISPLAY=:0; export DISPLAY")


def x_clients(m, v):
    """xsetroot, xlogo and an xterm; returns the screenshot."""
    wait = int(v["X_WAIT"])
    shell(m, f"{OW}/xsetroot -solid '#%02x%02x%02x'" % ROOT_RGB)
    x, y, w, h = LOGO
    shell(m, f"{OW}/xlogo -fg black -bg white -geometry {w}x{h}+{x}+{y} & true")
    shell(m, f"{OW}/xterm -fn 10x20 -fg black -bg white -geometry 30x4+{TERM[0]}+{TERM[1]} "
             f"-e sh -c 'echo {TERM_TEXT}; sleep 9999' & true")
    time.sleep(wait)
    m.fb_stable(10, 300)
    return m.snap("X clients")["fb_png"]


def check_pixels(m, v, png):
    from PIL import Image

    img = Image.open(png).convert("RGB")
    w, h = x_size(v)
    if img.size != (w, h):
        raise AssertionError(f"screenshot is {img.size}, not {w}x{h}")
    # the root window: xsetroot's colour, away from the windows
    for p in ((20, 20), (w - 52, h - 50), (600, 700)):
        if img.getpixel(p) != ROOT_RGB:
            raise AssertionError(f"root window at {p} is {img.getpixel(p)}, not {ROOT_RGB} (xsetroot)")
    # xlogo: black and white, both plenty, inside its window
    x, y, w, h = LOGO
    px = [img.getpixel((i, j)) for j in range(y + 10, y + h - 10) for i in range(x + 10, x + w - 10)]
    black = sum(1 for p in px if p == (0, 0, 0)) / len(px)
    white = sum(1 for p in px if p == (255, 255, 255)) / len(px)
    m.metrics["xlogo_black"] = round(black, 3)
    if not (0.1 < black < 0.6 and 0.3 < white < 0.9):
        raise AssertionError(f"xlogo's window: {black:.0%} black, {white:.0%} white")
    # the xterm's text: OCR of its first line, twice the size (tesseract reads nothing on the whole
    # screen with the flat root window around it)
    crop = os.path.join(m.out, "xterm-text.png")
    img.crop((TERM[0], TERM[1], TERM[0] + 300, TERM[1] + 30)).resize((600, 60)).save(crop)
    text = m.fb_text(crop)
    if m.ocr and TERM_TEXT not in text.replace(" ", ""):
        raise AssertionError(f"no {TERM_TEXT} on the screen (OCR):\n{text}")
    m.log(f"pixels: root {ROOT_RGB}, xlogo {black:.0%} black, {TERM_TEXT} read")


def cde(m, v):
    shell(m, "HOME=/; export HOME")
    t0 = time.time()
    shell(m, "/usr/dt/bin/Xsession > /tmp/xs.log 2>&1 & true")
    # Solaris 10 first says in a dialog that CDE is going away
    check(m, "for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18; do pkill dtobsolete; "
             "pgrep -x dtwm >/dev/null && break; sleep 10; done; pgrep -x dtwm >/dev/null && echo dtwm-up", r"dtwm-up", "CDE's dtwm", 600)
    time.sleep(int(v["X_WAIT"]) * 2)
    # without the front panel: its CPU meter moves for minutes on a busy host
    m.fb_stable(15, 600, skip_bottom=90)
    m.metrics["cde_s"] = round(time.time() - t0, 1)
    png = m.snap("CDE desktop")["fb_png"]
    w, h = x_size(v)
    m.fb_check(png, (w, h))
    from PIL import Image

    # the front panel along the bottom: many colours where the root window has a few
    panel = Image.open(png).convert("RGB").crop((100, h - 90, w - 100, h))
    colours = len(set(panel.getdata()))
    m.metrics["cde_panel_colours"] = colours
    if colours < 8:
        raise AssertionError(f"no front panel: {colours} colours along the bottom of the screen")


def build_xcheck(m, v):
    """ffb/xcheck.c on a CD of its own, compiled to /tmp/xcheck."""
    cc = probe_compiler(m, v)
    source = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ffb", "xcheck.c")
    cd = os.path.join(m.out, "xcheck.iso")
    subprocess.run(["genisoimage", "-quiet", "-R", "-V", "XCHECK", "-o", cd, source], check=True)
    mount_cd(m, v, cd)
    check(m, f"{cc} -O2 -I/usr/openwin/include -I/usr/openwin/share/include -L/usr/openwin/lib "
             "-R/usr/openwin/lib -o /tmp/xcheck /demo/xcheck.c -lX11 && echo compiled",
          r"^compiled$", "compile xcheck", 600)
    shell(m, "umount /demo")


def polygons(m):
    """Polygons, then lines, by the card and by the X server; returns what is wrong with the polygons."""
    faults = []
    for what, seed in (("poly", 7), ("lines", 9)):
        out = check(m, f"/tmp/xcheck {what} {SHAPES} {seed}", rf"^XCHECK {what} depth 24: ", f"xcheck {what}", 900)
        for depth, shapes, differ in re.findall(rf"^XCHECK {what} depth (\d+): (\d+) shapes, (\d+) differ", out, re.M):
            m.metrics[f"{what}_differ_{depth}"] = int(differ)
            m.log(f"{what}, depth {depth}: {differ} of {shapes} differ from the X server's own")
            if what == "poly" and int(differ):
                faults.append(f"{differ} of {shapes} polygons differ at depth {depth}")
    return faults


def ppm_colours(path):
    """The set of colours in a screendump (P6, 8 bits), as (r, g, b)."""
    with open(path, "rb") as f:
        size = f.read().split(b"\n", 3)
    rgb = size[3]
    return set(zip(rgb[0::3], rgb[1::3], rgb[2::3]))


def moving(m, v):
    """Move a 24-bit window over the desktop and look at the screen meanwhile. Its window IDs and its
    colours are drawn one after the other; a picture between the two shows colours through the wrong
    lookup, which the screen has neither before nor after. Returns what is wrong."""
    shell(m, "/tmp/xcheck window XCHECKW & true")
    time.sleep(5)
    m.fb_stable(5, 300)
    m.snap("24-bit window")
    with tempfile.TemporaryDirectory(dir=m.out) as tmp:
        def dump(name):
            path = os.path.join(tmp, name)
            m.qmp.cmd("screendump", filename=path)
            return path

        known = ppm_colours(dump("before.ppm"))
        shell(m, f"/tmp/xcheck move XCHECKW {MOVE_S * 1000 // MOVE_MS} {MOVE_MS} > /tmp/move.out 2>&1 & true")
        t0, frames = time.time(), []
        while time.time() - t0 < MOVE_S:
            frames.append(dump(f"{len(frames):04d}.ppm"))
            time.sleep(max(0, t0 + len(frames) * 0.04 - time.time()))  # 25 a second, a viewer's rate
        check(m, "sleep 3; cat /tmp/move.out", r"^XCHECK moved \d+ times$", "the window's moves")
        m.fb_stable(5, 300)
        known |= ppm_colours(dump("after.ppm"))
        m.snap("24-bit window moved")
        bad, seen = [], {}
        for path in frames:
            with open(path, "rb") as f:
                key = hashlib.md5(f.read()).digest()
            if key not in seen:
                seen[key] = bool(ppm_colours(path) - known)
            if seen[key]:
                bad.append(path)
        if bad:
            os.replace(bad[0], os.path.join(m.out, "move-wrong-colours.ppm"))
    m.metrics.update(move_frames=len(frames), move_pictures=len(seen), move_bad=len(bad))
    m.log(f"window moved: {len(frames)} screendumps, {len(seen)} different, {len(bad)} with wrong colours")
    shell(m, "pkill xcheck")
    if len(seen) < 5:
        return [f"the moved window gave only {len(seen)} different pictures"]
    if len(bad) > int(v["MOVE_BAD"]):
        return [f"wrong colours in {len(bad)} of {len(frames)} pictures of a moved window"]
    return []


def run(m, v):
    tests = v["XTESTS"].split()
    if set(tests) - {"poly", "move"} or tests and not v["X"] or "move" in tests and v["X"] != "cde":
        raise ValueError("XTESTS accepts poly (needs X) and move (needs X=cde)")
    login(m, v, int(v["TIMEOUT"]))
    add_packages(m, v)
    attach(m, v)
    if tests:
        build_xcheck(m, v)
    faults = []
    if v["X"]:
        start_x(m, v)
        check_pixels(m, v, x_clients(m, v))
        if "poly" in tests:
            faults += polygons(m)
        if v["X"] == "cde":
            cde(m, v)
        if "move" in tests:
            faults += moving(m, v)
        shell(m, "pkill Xsun; sleep 5")
    power_off(m, v)
    if faults:
        raise AssertionError("; ".join(faults) + "; the rest passed")
