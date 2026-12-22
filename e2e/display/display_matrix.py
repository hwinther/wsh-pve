"""The x86 display matrix: which display devices of the published pve-qemu-kvm show what a guest
draws, in which modes, what a VNC client (noVNC's protocol) sees of it, and whether qemu-server's
`vga:` sets the devices up.

Runs inside the image of e2e/display/Dockerfile (the e2e PVE node plus the guests):

    python3 display_matrix.py inventory --out /runs/display   # devices, qemu-server's enum
    python3 display_matrix.py qemu --out /runs/display        # every case on QEMU directly
    python3 display_matrix.py pve --out /runs/display         # through qemu-server (needs the PVE node up)
    python3 display_matrix.py all --out /runs/display         # the three, then summary.md

  --only ID[,ID]   run only these cases; an ID may be a shell pattern ('dos-*': every direct DOS case)
  FREEDOS_ZIP      the FreeDOS 1.4 Floppy Edition zip (CI: from the Actions cache), checked against its pin
  FREEDOS_CACHE    otherwise where the pinned zip is downloaded to (default /var/cache/display-freedos)
  REACTOS_ZIP      the ReactOS 0.4.16 release zip (CI: from the Actions cache), checked against its pin
  REACTOS_CACHE    otherwise where it is downloaded to; the CD is unpacked there (default /var/cache/display-reactos)
  DISPLAY_LOGLEVEL the Linux guest's console log level (default 3; 7 shows the DRM drivers' messages)

Guests (built by build-guests.sh, nothing installed). Each draws 16 colour bars (the CGA colours,
shots.CGA) in every mode it sets, says so on its serial port and waits for the harness:
  dos    FreeDOS 1.4's boot floppy running DISPTEST.COM (disptest.asm): text mode 03h, mode 13h,
         the VBE controller information, then VBE modes 101h, 111h, 114h and 117h through window A
  linux  Debian's kernel with an initramfs: the VGA text screen of the boot, then the device's DRM
         driver (DRIVERS) and kmstest (kmstest.c): the preferred mode, 640x480 and 1024x768 through
         KMS; on qxl2-4 then 2-4 heads at once (`kmstest heads N`); or instead of DRM an older fbdev
         driver (FB_CASES: cirrusfb, uvesafb, vesafb, vga16fb) and fbtest (fbtest.c)
  reactos ReactOS 0.4.16's release CD (its live environment, nothing installed) and wintest.exe
         (wintest.c) from a floppy, started through the Run dialog with keys (QMP send-key): the
         mode the live system starts in, then 640x480, 800x600x16, 1024x768 and 1280x1024 through
         ChangeDisplaySettings where the driver lists them (REACTOS_ADAPTER: which driver ReactOS
         takes for each device)

For each phase the harness takes a QMP screendump (what QEMU shows) and, directly on QEMU, a full
frame from one VNC connection kept open for the whole run (rfb.py: Raw encoding, DesktopSize, as
noVNC asks). A phase passes when the screendump has the size the guest set and the bars in the
right colours, and the VNC frame has the same size and the same pixels. A VBE mode the BIOS doesn't
list, or a KMS mode the connector doesn't offer, is a note, not a failure; a mode the guest sets
that then looks wrong is a failure.

Through PVE each x86 value of `vga:` is set and `qm showcmd` must have the expected arguments
(PVE_SHOWCMD); std, cirrus, vmware, qxl and virtio then run both guests with a real `qm start`
(std and qxl also ReactOS),
qxl2-4 the Linux guest with its heads, with screendumps through qemu-server's QMP socket and the
console as the web UI opens it (pveconsole.py): a VNC client through vncproxy and pveproxy's
vncwebsocket with the ticket as VNC password, and on qxl* and virtio a SPICE client through
spiceproxy. The other values (virtio-gl, none, serial0, qxl3 with a Windows ostype) are checked with
`qm showcmd` only.

Results: <out>/results.json and <out>/summary.md (Markdown for the job summary); each case's
screendumps (PPM), VNC frames, the guest's console (console.log) and QEMU's log in <out>/<case>/. Exit status 1 when a case
fails.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import select
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import zipfile

import pveconsole
import rfb
import shots

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "sparc"))
import fetch_media  # noqa: E402
import targets_dos  # noqa: E402

GUESTS = os.environ.get("DISPLAY_GUESTS", os.path.join(HERE, "guests"))
QEMU = "qemu-system-x86_64"
FREEDOS_BOOT = targets_dos.MEDIA["freedos14-boot.img"]

# The display devices: qemu-server's `vga:` value, the device QEMU gets for it (as `qm showcmd`
# shows: PVE_SHOWCMD) and the guest's DRM driver for it
DRIVERS = {"std": "bochs", "cirrus": "cirrus-qemu", "vmware": "vmwgfx", "qxl": "qxl", "virtio": "virtio-gpu"}
# Known: Linux's vmwgfx refuses QEMU's vmware-svga ("Hardware has no pitchlock", probe -38: QEMU's
# SVGA II has no SVGA_CAP_PITCHLOCK), so the Linux guest stays on the VGA text screen. The case
# passes while that holds and fails (to be updated) once the driver binds.
NO_KMS = {"vmware": "vmwgfx refuses QEMU's vmware-svga (no pitchlock capability)"}
DEVICES = [
    {"vga": "std", "args": ["-device", "VGA,id=vga"]},
    {"vga": "cirrus", "args": ["-device", "cirrus-vga,id=vga"]},
    {"vga": "vmware", "args": ["-device", "vmware-svga,id=vga"]},
    {"vga": "qxl", "args": ["-device", "qxl-vga,id=vga"]},
    {"vga": "virtio", "args": ["-device", "virtio-vga,id=vga"]},
]
CASES = [{"id": f"{g}-{d['vga']}", "guest": g, **d} for g in ("dos", "linux") for d in DEVICES]
# qxl2-qxl4 as qemu-server makes them for a Linux guest (one qxl-vga with max_outputs=4 and more
# memory): the guest forces N connectors on and shows a picture on each (`kmstest heads N`), which
# the SPICE client has to see as N monitors of its display channel
QXL_MEMORY = ["-global", "qxl-vga.ram_size=134217728", "-global", "qxl-vga.vram_size=67108864"]
CASES += [{"id": f"linux-qxl{n}", "guest": "linux", "vga": "qxl", "heads": n,
           "args": ["-device", "qxl-vga,id=vga,max_outputs=4", *QXL_MEMORY]} for n in (2, 3, 4)]
# The older fbdev drivers of Debian's kernel instead of DRM (fbtest.c): cirrusfb on the Cirrus,
# vga16fb (planar, 640x480x4) and uvesafb (the video BIOS through v86d) on the standard VGA, and
# vesafb, built in, in the VBE mode the kernel's boot set (vga=0x317: 1024x768x16) on every device.
# "drv": the platform/PCI driver /dev/fb0 must belong to.
FB_CASES = [
    {"id": "linux-fb-cirrusfb", "vga": "cirrus", "fb": "cirrusfb", "drv": "cirrusfb",
     "args": ["-device", "cirrus-vga,id=vga"]},
    # vga16fb takes the card only in a 16-colour graphics mode the boot set: BIOS mode 12h (vga=0x112).
    # Known: Debian 13's 6.12 loads it, the boot sets mode 12h (screen_info: mode 0x12, isVGA 1) and
    # sysfb makes vga-framebuffer.0, but vga16fb doesn't take it (no /dev/fb0, nothing logged). The
    # case passes while that holds and fails (to be updated) once it binds: with trixie-backports'
    # 7.3.4 it does (fb0 "VGA16 VGA", 640x480x4, the bars right in the screendump and VNC; checked
    # by hand, 2026-12-22), so this is Debian 13's 6.12 kernel, not QEMU's VGA.
    {"id": "linux-fb-vga16fb", "vga": "std", "fb": "vga16fb", "drv": "vga", "boot_vga": "0x112",
     "boot_size": (640, 480), "args": ["-device", "VGA,id=vga"],
     "known_no_fb": "vga16fb doesn't bind to vga-framebuffer.0 on Debian 13's 6.12 (mode 12h set by the boot)"},
    {"id": "linux-fb-uvesafb", "vga": "std", "fb": "uvesafb", "drv": "uvesafb", "args": ["-device", "VGA,id=vga"]},
] + [{"id": f"linux-fb-vesafb-{d['vga']}", "vga": d["vga"], "fb": "vesafb", "drv": "vesa",
      "boot_vga": "0x317", "boot_size": (1024, 768), "args": d["args"]} for d in DEVICES]
CASES += [{"guest": "linux", **c} for c in FB_CASES]

# ReactOS 0.4.16 (the live environment of its release CD) on each device. REACTOS_ADAPTER: the
# adapter ReactOS reports (EnumDisplayDevices, spaces as _): its Bochs driver (bochsmp, PCI 1234:1111)
# on the standard VGA, its VESA driver (vga.sys through the VBE BIOS) on the others, since it has no
# Cirrus, VMware, QXL or virtio driver. The case fails, to be updated, when that changes.
REACTOS_ADAPTER = {"std": "Bochs_Graphics_Adapter", "cirrus": "Generic_VESA_Adapter",
                   "vmware": "Generic_VESA_Adapter", "qxl": "Generic_VESA_Adapter",
                   "virtio": "Generic_VESA_Adapter"}
CASES += [{"id": f"reactos-{d['vga']}", "guest": "reactos", **d} for d in DEVICES]
REACTOS_ISO = "ReactOS-0.4.16-i386.iso"
REACTOS_ISO_PIN = targets_dos.MEDIA[REACTOS_ISO]

# Through qemu-server: what `qm showcmd` must have for each x86 value of vga (regexes); "run": the
# guests that run through `qm start` too, with the console as the web UI opens it (VNC through
# vncproxy/vncwebsocket with the ticket as password; SPICE through spiceproxy where qemu-server
# starts a SPICE server: qxl* and virtio); "heads": the Linux guest turns that many monitors on
DEVICE_RX = r"-device '?(VGA|cirrus-vga|vmware-svga|qxl-vga|qxl|virtio-vga)[,']"
VNC_RX = r"-vnc '?unix:/var/run/qemu-server/\d+\.vnc,password=on'?"
SPICE_RX = r"-spice '?tls-port=\d+,addr=127\.0\.0\.1,"
QXL_RX = r"-device '?qxl-vga,id=vga,max_outputs=4,"
PVE_SHOWCMD = {
    "std": {"run": ("dos", "linux", "reactos"), "showcmd": [r"-device '?VGA,id=vga,", VNC_RX], "absent": [r"-spice "]},
    "cirrus": {"run": ("dos", "linux"), "showcmd": [r"-device '?cirrus-vga,id=vga,", VNC_RX], "absent": [r"-spice "]},
    "vmware": {"run": ("dos", "linux"), "showcmd": [r"-device '?vmware-svga,id=vga,", VNC_RX], "absent": [r"-spice "]},
    "qxl": {"run": ("dos", "linux", "reactos"), "showcmd": [QXL_RX, SPICE_RX, VNC_RX],
            "absent": [r"-global '?qxl-vga\.ram_size"]},
    # qxl2-4 (two to four monitors): for a Linux (or "other") guest the same single qxl-vga
    # (max_outputs=4) with more memory; the guest turns 2-4 heads on
    "qxl2": {"run": ("linux",), "heads": 2,
             "showcmd": [QXL_RX, r"-global '?qxl-vga\.ram_size=134217728", r"-global '?qxl-vga\.vram_size=67108864",
                         SPICE_RX, VNC_RX]},
    "qxl3": {"run": ("linux",), "heads": 3, "showcmd": [QXL_RX, r"-global '?qxl-vga\.ram_size=", SPICE_RX, VNC_RX]},
    "qxl4": {"run": ("linux",), "heads": 4, "showcmd": [QXL_RX, r"-global '?qxl-vga\.ram_size=", SPICE_RX, VNC_RX]},
    # a Windows guest gets one qxl device per monitor instead (checked with showcmd only: Microsoft media)
    "qxl3-win": {"vga": "qxl3", "ostype": "win10",
                 "showcmd": [r"-device '?qxl-vga,id=vga,bus=", r"-device '?qxl,id=vga1,", r"-device '?qxl,id=vga2,",
                             SPICE_RX], "absent": [r"max_outputs", r"-global '?qxl-vga\.ram_size"]},
    "virtio": {"run": ("dos", "linux"), "showcmd": [r"-device '?virtio-vga,id=vga,", SPICE_RX, VNC_RX]},
    # needs a render node on the host: without one (CI, the lab) qemu-server refuses it
    "virtio-gl": {"showcmd": [r"-device '?virtio-vga-gl,id=vga,"], "refused": r"no DRM render node"},
    "none": {"showcmd": [r"-vga none", r"-nographic"], "absent": [DEVICE_RX]},
    "serial0": {"showcmd": [r"-nographic"], "absent": [DEVICE_RX]},
}

FDCONFIG = "SWITCHES=/N /F\r\nLASTDRIVE=Z\r\nFILES=20\r\nSHELL=\\FREEDOS\\BIN\\COMMAND.COM \\FREEDOS\\BIN /E:1024 /P=\\DISPLAY.BAT\r\n"
DISPLAY_BAT = "@ECHO OFF\r\nDISPTEST\r\n"

# The Linux guest's kernel log level on the console (DISPLAY_LOGLEVEL=7: the DRM drivers' messages)
LOGLEVEL = os.environ.get("DISPLAY_LOGLEVEL", "3")

# VNC frame and screendump: how many pixels may differ (a text cursor blinking between the two)
VNC_DIFF_MAX = 0.002


def log(*a):
    print(*a, flush=True)


def sh(*cmd, check=True, timeout=120):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: exit {r.returncode}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def kvm_usable():
    return os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)


# ---------------------------------------------------------------------------------------------
# inventory

def inventory():
    inv = {"packages": {}, "qemu_display_devices": [], "qemu_server": {}}
    for p in ("pve-qemu-kvm", "qemu-server", "pve-manager"):
        inv["packages"][p] = sh("dpkg-query", "-W", "-f", "${Version}", p, check=False).strip() or None
    out = sh(QEMU, "-device", "help")
    section = re.search(r"Display devices:\n(.*?)(?:\n\n|\Z)", out, re.S)
    for line in (section.group(1).splitlines() if section else []):
        m = re.match(r'name "([^"]+)", bus ([^,]+)(?:, alias "([^"]+)")?(?:, desc "([^"]*)")?', line.strip())
        if m:
            inv["qemu_display_devices"].append({"name": m[1], "bus": m[2], "alias": m[3], "desc": m[4]})
    inv["vgabios"] = sorted(f for f in os.listdir("/usr/share/kvm") if f.startswith("vgabios")) \
        if os.path.isdir("/usr/share/kvm") else []
    for root, _, files in os.walk("/usr/share/perl5/PVE"):
        for f in files:
            if not f.endswith(".pm"):
                continue
            src = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
            m = re.search(r"my \$vga_fmt = \{(.*?)\n\};", src, re.S)
            if m:
                t = re.search(r"type\s*=>\s*\{.*?enum\s*=>\s*\[\s*qw\(([^)]*)\)", m[1], re.S)
                inv["qemu_server"] = {"file": os.path.join(root, f), "types": t[1].split() if t else []}
    return inv


# ---------------------------------------------------------------------------------------------
# guests

def freedos_boot_floppy():
    cache = os.environ.get("FREEDOS_CACHE", "/var/cache/display-freedos")
    os.makedirs(cache, exist_ok=True)
    boot = os.path.join(cache, "freedos14-boot.img")
    if os.path.exists(boot) and sha256(boot) == FREEDOS_BOOT["sha256"]:
        return boot
    if os.environ.get("FREEDOS_ZIP"):
        zpath = fetch_media.checked(os.environ["FREEDOS_ZIP"], fetch_media.FREEDOS_ZIP_NAME)
    else:
        log(f"FreeDOS zip in {cache} (downloaded when it isn't the pinned one)")
        zpath = fetch_media.fetch(fetch_media.FREEDOS_ZIP_NAME, cache)
    with zipfile.ZipFile(zpath) as zf, zf.open(FREEDOS_BOOT["zip"]) as src, open(boot, "wb") as dst:
        shutil.copyfileobj(src, dst)
    if sha256(boot) != FREEDOS_BOOT["sha256"]:
        raise RuntimeError(f"{FREEDOS_BOOT['zip']}: sha256 isn't {FREEDOS_BOOT['sha256']}")
    return boot


def make_dos_floppy(path):
    """The FreeDOS boot floppy that runs DISPTEST instead of the installer."""
    shutil.copyfile(freedos_boot_floppy(), path)
    env = dict(os.environ, MTOOLS_SKIP_CHECK="1")
    tmp = os.path.dirname(path)
    for name, text in (("FDCONFIG.SYS", FDCONFIG), ("DISPLAY.BAT", DISPLAY_BAT)):
        with open(os.path.join(tmp, name), "w", newline="") as f:
            f.write(text)
    for name, src in (("FDCONFIG.SYS", os.path.join(tmp, "FDCONFIG.SYS")),
                      ("DISPLAY.BAT", os.path.join(tmp, "DISPLAY.BAT")),
                      ("DISPTEST.COM", os.path.join(GUESTS, "DISPTEST.COM"))):
        subprocess.run(["mcopy", "-o", "-i", path, src, f"::/{name}"], check=True, env=env)
    return path


def linux_args(case, serial_args):
    """The Linux guest's arguments: the DRM driver of the device (DRIVERS), or with "fb" an fbdev
    driver instead (and "boot_vga": the VBE mode the kernel's boot sets, QEMU passes vga= on), and
    with "heads" the extra monitors."""
    mods = "" if case.get("fb") else DRIVERS.get(case["vga"], "")
    append = f"console=ttyS0 panic=-1 loglevel={LOGLEVEL} wsh.mods={mods}"
    if case.get("fb"):
        append += f" wsh.fb={case['fb']}"
    if case.get("boot_vga"):
        append += f" vga={case['boot_vga']}"
    if case.get("heads"):
        append += f" wsh.heads={case['heads']}"
    return ["-m", "256", *serial_args,
            "-kernel", os.path.join(GUESTS, "vmlinuz"), "-initrd", os.path.join(GUESTS, "initrd.gz"),
            "-append", append]


def reactos_cd():
    """The ReactOS 0.4.16 release CD, unpacked from the pinned release zip (REACTOS_ZIP, or
    downloaded into REACTOS_CACHE) and checked against the CD's own pin (targets_dos.MEDIA)."""
    cache = os.environ.get("REACTOS_CACHE", "/var/cache/display-reactos")
    os.makedirs(cache, exist_ok=True)
    iso = os.path.join(cache, REACTOS_ISO)
    if fetch_media.tested(iso, REACTOS_ISO_PIN):
        return iso
    if os.environ.get("REACTOS_ZIP"):
        zpath = fetch_media.checked(os.environ["REACTOS_ZIP"], fetch_media.REACTOS_ZIP_NAME)
    else:
        log(f"ReactOS zip in {cache} (downloaded when it isn't the pinned one)")
        zpath = fetch_media.fetch(fetch_media.REACTOS_ZIP_NAME, cache)
    with zipfile.ZipFile(zpath) as zf, zf.open(REACTOS_ISO) as src, open(iso + ".part", "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    os.replace(iso + ".part", iso)
    if not fetch_media.tested(iso, REACTOS_ISO_PIN):
        raise fetch_media.mismatch(iso, REACTOS_ISO, REACTOS_ISO_PIN)
    return iso


def make_wintest_floppy(path):
    """A 1.44 MB FAT floppy with WINTEST.EXE (wintest.c), A: in the ReactOS guest."""
    env = dict(os.environ, MTOOLS_SKIP_CHECK="1")
    if os.path.exists(path):
        os.unlink(path)
    subprocess.run(["mformat", "-C", "-f", "1440", "-v", "WINTEST", "-i", path, "::"], check=True, env=env)
    subprocess.run(["mcopy", "-i", path, os.path.join(GUESTS, "WINTEST.EXE"), "::/WINTEST.EXE"], check=True, env=env)
    return path


def reactos_args(serial_args, iso, floppy):
    """The ReactOS guest's arguments: 1 GB, its CD first (the boot loader's default after 3 s is
    the live environment), the floppy with wintest."""
    return ["-m", "1024", *serial_args,
            "-drive", f"if=ide,index=2,media=cdrom,readonly=on,file={iso}",
            "-drive", f"if=floppy,index=0,format=raw,readonly=on,file={floppy}", "-boot", "d"]


def guest_timeout(case, kvm):
    if case["guest"] == "dos":
        return 240
    if case["guest"] == "reactos":
        return 300 if kvm else 1200
    return 180 if kvm else 480


# ---------------------------------------------------------------------------------------------
# ReactOS: from the boot to wintest by keys

# US keyboard: the characters of WINTEST_RUN that aren't a qcode of their own
QCODE_CHARS = {":": ["shift", "semicolon"], "\\": ["backslash"], ".": ["dot"]}
WINTEST_RUN = "a:\\wintest.exe"


def send_keys(qmp_path, *combos):
    for c in combos:
        qmp(qmp_path, "send-key", {"keys": [{"type": "qcode", "data": k} for k in c.split("+")]})
        time.sleep(0.15)


def type_text(qmp_path, text):
    for ch in text:
        send_keys(qmp_path, "+".join(QCODE_CHARS.get(ch, [ch])))


def moved(a, b):
    """Whether two screendumps differ in more than a few pixels (a caret), by a sample of them."""
    if a is None or b is None or a[:2] != b[:2]:
        return True
    if a[2] == b[2]:
        return False
    pa, pb = a[2], b[2]
    step = 3 * 7
    diff = sum(1 for i in range(0, len(pa), step) if pa[i:i + 3] != pb[i:i + 3])
    return diff > len(pa) // step // 1000


def settled(qmp_path, path, serial, deadline, still=3.0):
    """Wait until the screen holds still for `still` seconds in a graphics mode (not the boot
    loader's 720x400 text): True; False at the deadline or when the guest speaks on COM1."""
    last, since = None, time.time()
    while time.time() < deadline:
        if serial.pending():
            return False
        try:
            qmp(qmp_path, "screendump", {"filename": path})
            pic = shots.read_ppm(path)
        except (OSError, RuntimeError, ValueError):
            pic = None
        if pic is None or pic[:2] == (720, 400) or moved(last, pic):
            since = time.time()
        elif time.time() - since >= still:
            return True
        last = pic
        time.sleep(0.5)
    return False


def start_wintest(qmp_path, d, serial, deadline):
    """Bring the live CD from its boot to wintest. On the welcome dialog Enter twice (the language
    page's Next, then the focused "Run ReactOS Live CD"), then on the desktop Win+R and
    A:\\WINTEST.EXE. Enter is the only key sent before the desktop: Alt+N on the second page would be
    "Install ReactOS". The Run dialog is tried three times before the welcome keys are sent again,
    as long as the guest stays silent on COM1. Returns the number of Run tries; RuntimeError when
    wintest never spoke (the last screen is start.ppm)."""
    shot = os.path.join(d, "start.ppm")
    tries = 0
    while time.time() < deadline and not serial.pending():
        # the welcome dialog: the first screen that holds still for 5 s after the boot's
        if not settled(qmp_path, shot, serial, deadline, still=5.0):
            break
        send_keys(qmp_path, "ret")
        time.sleep(3)
        send_keys(qmp_path, "ret")
        for _ in range(3):
            if not settled(qmp_path, shot, serial, min(deadline, time.time() + 60), still=4.0):
                break
            tries += 1
            send_keys(qmp_path, "meta_l+r")
            time.sleep(2)
            send_keys(qmp_path, "home", "shift+end")
            type_text(qmp_path, WINTEST_RUN)
            send_keys(qmp_path, "ret")
            t = time.time()
            while time.time() - t < 20 and time.time() < deadline and not serial.pending():
                time.sleep(0.2)
            if serial.pending():
                break
    if not serial.pending():
        raise RuntimeError(f"wintest never spoke on COM1 ({tries} tries; last screen start.ppm)")
    return tries


# ---------------------------------------------------------------------------------------------
# QMP, serial

def qmp(path, command, arguments=None, timeout=30):
    """One QMP command on a unix socket; returns its "return" (raises on "error")."""
    deadline = time.time() + timeout
    while True:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(path)
            break
        except OSError:
            s.close()
            if time.time() > deadline:
                raise
            time.sleep(0.2)
    f = s.makefile("rwb")
    try:
        f.readline()  # greeting
        for cmd in ({"execute": "qmp_capabilities"},
                    {"execute": command, **({"arguments": arguments} if arguments else {})}):
            f.write(json.dumps(cmd).encode() + b"\n")
            f.flush()
            while True:
                reply = json.loads(f.readline() or b"{}")
                if "return" in reply:
                    break
                if "error" in reply:
                    raise RuntimeError(f"QMP {cmd['execute']}: {reply['error'].get('desc')}")
                if not reply:
                    raise RuntimeError(f"QMP {cmd['execute']}: connection closed")
        return reply["return"]
    finally:
        f.close()
        s.close()


class Serial:
    """The guest's COM1: a unix socket chardev (server, no wait) that the harness reads the guest's
    lines from and writes its answers to, and the chardev's logfile.

    The socket is read as soon as data comes (select), not every 50 ms: the 16550 sends one byte
    per write, each a socket buffer of its own, so a peer that reads late fills QEMU's send buffer
    after about 280 bytes. QEMU then keeps the byte and sends it again from a watch, and its
    logfile, which the harness read in stage 1, had that byte twice (QEMU logged it on EAGAIN as
    well; pve-qemu's wsh/0394). The logfile is only the fallback for the end of a run: when the guest
    is gone and the socket has nothing more, the lines the logfile has after the last line the
    socket gave are taken from it (through PVE the socket was seen to lose the Linux guest's last
    lines when it powered off right after them)."""

    def __init__(self, path, logpath, timeout=30):
        deadline = time.time() + timeout
        while True:
            self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                self.s.connect(path)
                break
            except OSError:
                self.s.close()
                if time.time() > deadline:
                    raise RuntimeError(f"no serial socket {path}")
                time.sleep(0.02)
        self.s.setblocking(False)
        self.logpath, self.buf, self.got, self.tail, self.eof = logpath, b"", [], None, False
        self.from_log = 0

    def _recv(self, wait):
        """Read what the socket has, waiting up to `wait` seconds for something: True if it gave data."""
        if self.eof:
            time.sleep(wait)
            return False
        r, _, _ = select.select([self.s], [], [], wait)
        if not r:
            return False
        try:
            data = self.s.recv(65536)
        except (BlockingIOError, InterruptedError):
            return False
        except OSError:
            data = b""
        if not data:
            self.eof = True
            return False
        self.buf += data
        return True

    def _log_tail(self):
        """The logfile's lines after the last line the socket gave (or all, if it gave none)."""
        try:
            with open(self.logpath, "rb") as f:
                lines = [l.decode("latin-1").rstrip("\r") for l in f.read().split(b"\n")]
        except FileNotFoundError:
            return []
        lines = lines[:-1]  # an unfinished last line
        if not self.got:
            return lines
        for k in range(len(lines) - 1, -1, -1):
            if lines[k] == self.got[-1]:
                return lines[k + 1:]
        return []

    def line(self, deadline, alive):
        """The next line (str), or None at the deadline, or when alive() turns false and neither
        the socket nor the logfile has anything more."""
        checked = time.time()
        while b"\n" not in self.buf:
            if self.tail is not None:
                if not self.tail:
                    return None
                self.from_log += 1
                line = self.tail.pop(0)
                self.got.append(line)
                return line
            if self._recv(0.05):
                continue
            if time.time() > deadline:
                return None
            if time.time() - checked > 1:
                checked = time.time()
                if not alive():
                    while self._recv(0.5):
                        pass
                    if b"\n" not in self.buf:
                        self.tail = self._log_tail()
        line, self.buf = self.buf.split(b"\n", 1)
        line = line.decode("latin-1").rstrip("\r")
        self.got.append(line)
        return line

    def pending(self):
        """Whether the guest has sent anything not read as a line yet."""
        return bool(self.buf) or self._recv(0)

    def go_on(self):
        self.s.setblocking(True)
        self.s.sendall(b"\n")
        self.s.setblocking(False)

    def close(self):
        self.s.close()


# ---------------------------------------------------------------------------------------------
# phases

def fields(line):
    return dict(m.groups() for m in re.finditer(r"(\w+)=(\S+)", line))


def hexint(v):
    try:
        return int(v, 16)
    except (TypeError, ValueError):
        return None


# The VBE modes DISPTEST.COM sets: width, height, bytes per pixel
VBE_MODES = {0x101: (640, 480, 1), 0x111: (640, 480, 2), 0x114: (800, 600, 2), 0x117: (1024, 768, 2)}


def expectation(guest, f, boot_size=None):
    """What a phase line says the screen should show: {"size": (w, h) or None, "rows": (a, b) or
    None, "bars": bool, "heads": N (the bars on each of N heads side by side), "skip": reason or
    None}. boot_size: the Linux guest's boot console is a VBE mode of that size (vesafb), not text."""
    phase = f.get("phase", "")
    if phase == "text":
        if guest == "dos":
            return {"size": (720, 400), "bars": True, "rows": None, "skip": None}
        return {"size": boot_size or (720, 400), "bars": False, "rows": None, "skip": None}
    if phase == "mode13":
        # QEMU shows mode 13h doubled across, as the VGA sends it (640x400 at 70 Hz): either is right
        return {"size": (320, 200), "sizes": [(320, 200), (640, 400)], "bars": True, "rows": None, "skip": None}
    if phase.startswith("vbe") and len(phase) > 3:
        if f.get("info") != "004F":
            return {"size": None, "skip": f"mode info {f.get('info')}"}
        if f.get("set") != "004F":
            return {"size": None, "skip": f"not set: {f.get('set')}"}
        # The size comes from the VESA mode number, the guest's line only confirms it: QEMU's
        # chardev logfile, which the harness reads, doubled a byte the socket refused with EAGAIN
        # (the 16550 sends it again; fixed by pve-qemu's wsh/0394, not yet in the published
        # package), and DISPTEST.COM up to its tick-based wait gave up on a byte when THRE came
        # late ("pitch=0228h=01E0", "hh=01E0"), so a damaged line is a note, not a wrong expectation.
        w, h, bpp = VBE_MODES.get(hexint(phase[3:]), (None, None, None))
        rw, rh, rows = hexint(f.get("w")), hexint(f.get("h")), hexint(f.get("rows"))
        note = None
        if w is None:
            w, h = rw, rh
        elif (rw, rh) != (w, h):
            note = f"damaged COM1 line (w={f.get('w')} h={f.get('h')}), size from the mode number"
        if w and h and (rows is None or rows > h):
            pitch = hexint(f.get("pitch"))
            pitch = pitch if pitch and pitch >= w * bpp else w * bpp
            rows = min(0xFFFF // pitch, h)
        return {"size": (w, h) if w and h else None, "bars": bool(rows), "rows": (0, rows - 1) if rows else None,
                "skip": None, "note": note}
    if phase.startswith("kms"):
        if f.get("set") != "0":
            return {"size": None, "fail": f"SETCRTC {f.get('set')}"}
        return {"size": (int(f["w"]), int(f["h"])), "bars": True, "rows": None, "skip": None}
    if phase.startswith("heads"):
        if f.get("set") != "0":
            return {"size": None, "fail": f"{f.get('heads')} heads, SETCRTC {f.get('set')}"}
        return {"size": (int(f["w"]), int(f["h"])), "bars": True, "heads": int(f["heads"]), "rows": None,
                "skip": None}
    if phase.startswith("win"):
        # wintest.c: set=cur (the mode the system started in), absent (not listed), or
        # ChangeDisplaySettings's result for want=WxHxBPP
        st, want = f.get("set"), f.get("want", "")
        if st == "absent":
            return {"size": None, "skip": f"{want} not listed"}
        if st not in ("cur", "0"):
            return {"size": None, "fail": f"{want} listed, but ChangeDisplaySettings {st}"}
        got = f"{f.get('w')}x{f.get('h')}x{f.get('bpp')}"
        if st == "0" and got != want:
            return {"size": None, "fail": f"{want} set (0), but the mode is {got}"}
        return {"size": (int(f["w"]), int(f["h"])), "bars": True, "rows": None, "skip": None}
    if phase.startswith("fb"):
        if f.get("set") != "0":
            why = "kept its mode" if f.get("set") == "kept" else f"refused ({f.get('set')})"
            return {"size": None, "skip": f"{f.get('w')}x{f.get('h')}x{f.get('bpp')} {why}"}
        return {"size": (int(f["w"]), int(f["h"])), "bars": True, "rows": None, "skip": None}
    return {"size": None, "skip": "no picture"}


def vnc_differs(shot, frame):
    d = shots.compare(shot, frame)
    return bool(d) and ("size" in d or d["pixels"] > VNC_DIFF_MAX * d["of"])


def judge_phase(guest, line, shot, frame, boot_size=None):
    """The verdict of one phase: dict with ok, notes."""
    f = fields(line)
    e = expectation(guest, f, boot_size)
    r = {"phase": f.get("phase"), "line": line, "notes": []}
    if e.get("fail"):
        r.update(ok=False)
        r["notes"].append(e["fail"])
        return r
    if e.get("skip"):
        r.update(ok=True, skipped=e["skip"])
        return r
    ok = True
    if e.get("note"):
        r["notes"].append(e["note"])
    if isinstance(shot, str):
        r["notes"].append(f"screendump: {shot}")
        return dict(r, ok=False)
    r["screendump_size"] = f"{shot[0]}x{shot[1]}"
    if (shot[0], shot[1]) not in e.get("sizes", [e["size"]]):
        ok = False
        r["notes"].append(f"screendump {shot[0]}x{shot[1]}, not {e['size'][0]}x{e['size'][1]}")
    elif e.get("bars"):
        n = e.get("heads") or 1
        p = []
        for i in range(n):
            head = shots.crop(shot, i * shot[0] // n, 0, shot[0] // n, shot[1]) if n > 1 else shot
            p += [f"head {i}: {x}" if n > 1 else x for x in shots.check_bars(head, e.get("rows"))]
        if p:
            ok = False
            r["notes"] += p
    if frame is not None:
        if isinstance(frame, str):
            ok = False
            r["notes"].append(f"VNC: {frame}")
        else:
            r["vnc_size"] = f"{frame[0]}x{frame[1]}"
            d = shots.compare(shot, frame)
            if vnc_differs(shot, frame):
                ok = False
                r["notes"].append(f"VNC frame differs from the screendump: {d}")
            elif d:
                r["notes"].append(f"VNC frame: {d['pixels']} of {d['of']} pixels differ")
    r["ok"] = ok
    return r


def drive(case, d, serial, alive, screendump, vnc, timeout):
    """Answer the guest's phases until it is done: (phases, lines, finished)."""
    phases, lines, finished = [], [], False
    deadline = time.time() + timeout
    while True:
        line = serial.line(deadline, alive)
        if line is None:
            break
        lines.append(line)
        if line.startswith(("DISPTEST: done", "DISPLAYTEST done")):
            finished = True
            if case["guest"] == "reactos":
                break  # wintest doesn't power off; the harness stops the VM
            continue
        if not line.endswith(" ready"):
            continue
        f = fields(line)
        name = f.get("phase", f"p{len(phases)}")
        time.sleep(0.3)  # let the display update reach the surface
        shot = frame = None
        e = expectation(case["guest"], f, case.get("boot_size"))
        if e.get("size"):
            path = os.path.join(d, f"{name}.ppm")
            try:
                screendump(path)
                shot = shots.read_ppm(path)
            except (OSError, RuntimeError, ValueError) as ex:
                shot = str(ex)[:200]
            if vnc is not None:
                try:
                    # QEMU's VNC server takes a new picture (size or pixels) at its next display
                    # refresh, which slows down to once in 3 s while nothing changes, and the
                    # screendump may have it first: ask again for a while when the frame differs
                    t = time.time()
                    frame = vnc.frame()
                    while not isinstance(shot, str) and vnc_differs(shot, frame) and time.time() - t < 8:
                        time.sleep(0.3)
                        frame = vnc.frame()
                    shots.write_ppm(os.path.join(d, f"{name}.vnc.ppm"), frame)
                except (OSError, rfb.RFBError) as ex:
                    frame = str(ex)[:200]
        r = judge_phase(case["guest"], line, shot, frame, case.get("boot_size"))
        log(f"   {name}: {'ok ' if r['ok'] else 'FAIL'} {r.get('skipped') or ''} {'; '.join(r['notes'])}")
        phases.append(r)
        serial.go_on()
    return phases, lines, finished


def judge_case(case, phases, lines, finished, run):
    notes, ok = [], True
    names = [p["phase"] for p in phases]
    if case["guest"] == "dos":
        for want in ("text", "mode13"):
            if want not in names:
                ok = False
                notes.append(f"no phase {want}")
        vbe = next((l for l in lines if l.startswith("DISPTEST phase=vbe rc=")), None)
        if vbe:
            fv = fields(vbe)
            listed = set(m.upper() for m in fv.get("modes", "").strip(",").split(",") if m)
            notes.append(f"VBE {fv.get('ver', '?')}, {hexint(fv.get('mem64k')) or 0} x 64K, {len(listed)} modes")
            for p in phases:
                if p["phase"].startswith("vbe") and p.get("skipped"):
                    m = p["phase"][3:].upper()
                    if m in listed:
                        ok = False
                        notes.append(f"{p['phase']}: listed but {p['skipped']}")
                    else:
                        notes.append(f"{p['phase']} not offered")
        else:
            notes.append("no VBE information line")
    elif case["guest"] == "reactos":
        info = next((l for l in lines if l.startswith("DISPLAYTEST win ")), None)
        win = [p for p in phases if p["phase"].startswith("win")]
        if "win0" not in names:
            ok = False
            notes.append("no phase win0")
        if info:
            fi = fields(info)
            adapter, want = fi.get("device", "?"), REACTOS_ADAPTER.get(case["vga"])
            modes = [m for m in fi.get("modes", "").split(",") if m]
            notes.append(f"{adapter}: {len(modes)} modes, "
                         + ", ".join(f"{fields(p['line']).get('w')}x{fields(p['line']).get('h')}x"
                                     f"{fields(p['line']).get('bpp')}" for p in win if not p.get("skipped"))
                         + "".join(f"; {p['skipped']}" for p in win if p.get("skipped")))
            if want and adapter != want:
                ok = False
                notes.append(f"expected the adapter {want}: update REACTOS_ADAPTER")
        else:
            ok = False
            notes.append("no adapter line from wintest")
    else:
        if "text" not in names:
            ok = False
            notes.append("no phase text")
        kms = [p for p in phases if p["phase"].startswith("kms")]
        info = next((l for l in lines if l.startswith("DISPLAYTEST kms ")), None)
        none = next((l for l in lines if "kms=none" in l), None)
        if case.get("fb"):
            fb = [p for p in phases if p["phase"].startswith("fb")]
            drv = next((l.split(None, 2)[2] for l in lines if l.startswith("DISPLAYTEST fbdrv ")), "")
            shown = [p for p in fb if not p.get("skipped")]
            if case.get("known_no_fb"):
                if shown:
                    ok = False
                    notes.append(f"expected no /dev/fb0 ({case['known_no_fb']}), but {drv} works: update the case")
                else:
                    notes.append(f"known: {case['known_no_fb']}")
            elif not shown:
                ok = False
                notes.append(next((l for l in lines if "fb=none" in l), "no fbdev picture"))
                notes += [l.split("DISPLAYTEST ", 1)[1] for l in lines if "no /dev/fb0" in l]
            if not case.get("known_no_fb") and case["drv"] not in drv.split(" name=")[0]:
                ok = False
                notes.append(f"/dev/fb0 is not {case['drv']}'s: {drv or 'no fb0'}")
            if shown:
                notes.append(f"fb0 {drv}: "
                             + ", ".join(p.get("screendump_size", "?") for p in shown)
                             + "".join(f"; {p['phase']} {p['skipped']}" for p in fb if p.get("skipped")))
        elif case["vga"] in NO_KMS:
            if kms or not none:
                ok = False
                notes.append(f"expected no DRM device ({NO_KMS[case['vga']]}), but: {none or 'KMS works'}")
            else:
                notes.append(f"known: {NO_KMS[case['vga']]}")
        elif DRIVERS.get(case["vga"]):
            if not kms:
                ok = False
                notes.append(none or "no KMS phase")
            if info:
                fi = fields(info)
                notes.append(f"{fi.get('driver')}: {len(fi.get('modes', '').split(','))} modes, "
                             f"{', '.join(p['screendump_size'] for p in kms if p.get('screendump_size'))}")
            if case.get("heads"):
                hp = [p for p in phases if p["phase"].startswith("heads")]
                hl = next((l for l in lines if l.startswith("DISPLAYTEST heads ")), "")
                if not hp:
                    ok = False
                    notes.append(f"no heads phase ({hl or 'kmstest heads not run'})")
                else:
                    notes.append(f"{case['heads']} heads: {hp[0].get('screendump_size', '?')}; {hl[12:]}")
        notes += [l.split("DISPLAYTEST ", 1)[1] for l in lines if "insmod failed" in l or "no module list" in l]
    if not all(p["ok"] for p in phases):
        ok = False
    if not finished:
        ok = False
        notes.append("guest not done" + (f" within {run['seconds']} s" if run.get("timed_out") else ""))
    return ok, notes


# ---------------------------------------------------------------------------------------------
# direct QEMU

def vnc_connect(path, r, timeout=20):
    """The VNC connection of a run (QEMU makes the socket a moment after it starts), or None."""
    deadline = time.time() + timeout
    while True:
        try:
            return rfb.Client(path)
        except (OSError, rfb.RFBError) as ex:
            if time.time() > deadline:
                r.setdefault("notes", []).append(f"VNC connect: {ex}")
                return None
            time.sleep(0.1)


# SPICE on the direct path: a SPICE server on a unix socket (no ticket) next to VNC, and
# spice_probe.py (spice-gtk) connected to it for the whole run. DISPLAY_SPICE=0 turns it off.
SPICE = os.environ.get("DISPLAY_SPICE", "1") != "0"
SPICE_PROBE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spice_probe.py")


def spice_start(path, out, config=None):
    """spice_probe.py on the server's unix socket (path), or with config: PVE's remote-viewer
    settings (spiceproxy's answer, a dict) through spiceproxy."""
    target = [path]
    if config is not None:
        cfg = out.rsplit(".", 1)[0] + ".vv.json"
        with open(cfg, "w") as fh:
            json.dump(config, fh)
        os.chmod(cfg, 0o600)
        target = ["--config", cfg]
    else:
        deadline = time.time() + 20
        while not os.path.exists(path) and time.time() < deadline:
            time.sleep(0.05)
    f = open(out, "w")
    err = open(out.rsplit(".", 1)[0] + ".log", "w")
    p = subprocess.Popen([sys.executable, SPICE_PROBE, *target, "900"], stdout=f, stderr=err)
    err.close()
    return p, f, out


def spice_result(spice, phases, heads=None):
    """What the SPICE client saw: the display channel's primary surface sizes, in order. Every
    size the guest set (the phases' screendump sizes) has to have reached it. With heads (the
    guest turned N QXL heads on): the channel's monitors configuration has to have had N enabled
    1024x768 heads side by side."""
    p, f, path = spice
    time.sleep(0.5)
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
    f.close()
    events = []
    with open(path) as fh:
        for line in fh:
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
    first_err = next((e["error"] for e in events if e.get("event") == "error"), None)
    if p.returncode == 2 or (first_err and first_err.startswith("no spice-gtk")):
        return {"ok": True, "sizes": None, "note": f"SPICE not checked ({first_err})"}
    want = [ph["screendump_size"] for ph in phases if ph.get("screendump_size")]
    sizes, err, late = [], None, None
    for e in events:
        if e.get("event") == "primary":
            wh = f"{e['width']}x{e['height']}"
            if not sizes or sizes[-1] != wh:
                sizes.append(wh)
        elif e.get("event") == "error":
            # an error after every size has come is the end of the run (through spiceproxy the
            # connection breaks when the VM powers off), not a failure
            if all(w in sizes for w in want):
                late = late or e["error"]
            else:
                err = err or e["error"]
    missing = [w for w in dict.fromkeys(want) if w not in sizes]
    if err or not sizes:
        return {"ok": False, "sizes": sizes, "note": f"SPICE: {err or 'no display surface'}"}
    if missing:
        return {"ok": False, "sizes": sizes, "note": f"SPICE never showed {', '.join(missing)} (saw {', '.join(sizes)})"}
    note = f"SPICE sizes {' > '.join(sizes)}" + (f" (then {late})" if late else "")
    if heads:
        mons = [e for e in events if e.get("event") == "monitors"]
        want = [(i * 1024, 0, 1024, 768) for i in range(heads)]
        seen = [[(m["x"], m["y"], m["width"], m["height"]) for m in e["heads"] if m["width"]] for e in mons]
        best = max(seen, key=len, default=[])
        desc = " + ".join(f"{w}x{h}@{x},{y}" for x, y, w, h in best) or "none"
        maxes = sorted({e.get("max") for e in mons if e.get("max") is not None})
        if not any(s[:heads] == want for s in seen):
            return {"ok": False, "sizes": sizes, "monitors": best,
                    "note": f"{note}; SPICE monitors never {heads} x 1024x768 side by side (most: {desc}, max {maxes})"}
        note += f"; SPICE monitors {desc} (max {maxes[-1] if maxes else '?'})"
    return {"ok": True, "sizes": sizes, "note": note}


def run_direct(cases, out):
    kvm = kvm_usable()
    floppy = None
    reactos = None  # (cd, wintest floppy)
    results = []
    for case in cases:
        d = os.path.join(out, case["id"])
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        if case["guest"] == "dos" and floppy is None:
            floppy = make_dos_floppy(os.path.join(out, "disptest-floppy.img"))
        if case["guest"] == "reactos" and reactos is None:
            reactos = (reactos_cd(), make_wintest_floppy(os.path.join(out, "wintest-floppy.img")))
        sock = {k: os.path.join(d, f"{k}.sock") for k in ("qmp", "vnc", "serial")}
        serial_args = ["-chardev", f"socket,id=ser0,path={sock['serial']},server=on,wait=off,logfile={d}/console.log",
                       "-serial", "chardev:ser0"]
        accel = "kvm:tcg" if kvm and case["guest"] in ("linux", "reactos") else "tcg"
        spice_sock = os.path.join(d, "spice.sock")
        argv = [QEMU, "-machine", f"pc,accel={accel}", "-nodefaults", "-no-reboot", "-display", "none",
                "-vnc", f"unix:{sock['vnc']}", "-qmp", f"unix:{sock['qmp']},server=on,wait=off", *case["args"]]
        if SPICE:
            argv += ["-spice", f"unix=on,addr={spice_sock},disable-ticketing=on"]
        if case["guest"] == "dos":
            argv += ["-cpu", "pentium", "-m", "32", *serial_args,
                     "-drive", f"if=floppy,index=0,format=raw,file={floppy},readonly=on", "-boot", "a"]
        elif case["guest"] == "reactos":
            argv += reactos_args(serial_args, *reactos)
        else:
            argv += linux_args(case, serial_args)
        log(f"== {case['id']}")
        r = {"id": case["id"], "path": "qemu", "guest": case["guest"], "vga": case["vga"],
             "device": case["args"][1].split(",")[0], "accel": accel}
        t0 = time.time()
        with open(os.path.join(d, "qemu.log"), "w") as lf:
            lf.write(" ".join(shlex.quote(a) for a in argv) + "\n\n")
            lf.flush()
            p = subprocess.Popen(argv, stdout=lf, stderr=subprocess.STDOUT)
        serial = vnc = spice = None
        try:
            serial = Serial(sock["serial"], os.path.join(d, "console.log"))
            vnc = vnc_connect(sock["vnc"], r)
            if SPICE:
                spice = spice_start(spice_sock, os.path.join(d, "spice.jsonl"))
            timeout = guest_timeout(case, accel != "tcg")
            if case["guest"] == "reactos":
                r["start_tries"] = start_wintest(sock["qmp"], d, serial, t0 + timeout)
                r["started_s"] = round(time.time() - t0, 1)
                r.setdefault("notes", []).append(f"wintest after {r['started_s']} s ({r['start_tries']} tries)")
            phases, lines, finished = drive(
                case, d, serial, lambda: p.poll() is None,
                lambda path: qmp(sock["qmp"], "screendump", {"filename": path}), vnc,
                max(30, t0 + timeout - time.time()))
            if case["guest"] == "reactos" and p.poll() is None:
                try:
                    qmp(sock["qmp"], "quit")
                except (OSError, RuntimeError):
                    pass
            try:
                p.wait(timeout=30)
                timed_out = False
            except subprocess.TimeoutExpired:
                timed_out = True
            run = {"seconds": round(time.time() - t0, 1), "timed_out": timed_out}
            ok, notes = judge_case(case, phases, lines, finished, run)
            if vnc is None:
                ok = False
            if spice:
                r["spice"] = spice_result(spice, phases, case.get("heads"))
                if not r["spice"]["ok"]:
                    ok = False
                notes.append(r["spice"]["note"])
            r.update(ok=ok, phases=phases, run=run, vnc_sizes=vnc.sizes if vnc else None)
            r["notes"] = r.get("notes", []) + notes
        except RuntimeError as ex:
            r.update(ok=False, notes=r.get("notes", []) + [str(ex)[:300]], phases=[])
        finally:
            for c in (vnc, serial):
                if c:
                    c.close()
            if spice and spice[0].poll() is None:
                spice[0].kill()
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
                try:
                    p.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    p.kill()
        log(f"   {'ok ' if r['ok'] else 'FAIL'} {'; '.join(r['notes'])}")
        results.append(r)
    return results


# ---------------------------------------------------------------------------------------------
# through qemu-server

def qm(*a, check=True, timeout=120):
    return sh("qm", *a, check=check, timeout=timeout)


PVE_FLOPPY_DIR = "/var/lib/vz/template/floppy"
PVE_ISO_DIR = "/var/lib/vz/template/iso"


def pve_prepare():
    if not os.path.exists("/run/pve-e2e-ready"):
        raise RuntimeError("the PVE node isn't up (/run/pve-e2e-ready missing)")
    os.makedirs(PVE_FLOPPY_DIR, exist_ok=True)
    os.makedirs(PVE_ISO_DIR, exist_ok=True)
    cfg = sh("pvesh", "get", "/storage/local", "--output-format", "json")
    types = set(json.loads(cfg).get("content", "").split(","))
    if not {"floppy", "iso"} <= types:
        sh("pvesm", "set", "local", "--content", ",".join(sorted((types - {""}) | {"floppy", "iso"})))


def pve_showcmd(value, vmid, d):
    """Create a VM with vga, check `qm showcmd`: (ok, notes, cmd)."""
    spec = PVE_SHOWCMD[value]
    vga = spec.get("vga", value)
    qm("create", str(vmid), "--name", f"display-{value}", "--ostype", spec.get("ostype", "other"), "--kvm", "0",
       "--memory", "64", "--vga", vga, "--tablet", "0", "--balloon", "0")
    r = subprocess.run(["qm", "showcmd", str(vmid)], capture_output=True, text=True, timeout=60)
    cmd = r.stdout.strip()
    with open(os.path.join(d, "showcmd.txt"), "w") as f:
        f.write((cmd or r.stderr.strip()) + "\n")
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        if spec.get("refused") and re.search(spec["refused"], err):
            return True, [f"refused as expected: {err.splitlines()[-1]}"], ""
        return False, [f"qm showcmd: exit {r.returncode}: {err[-200:]}"], ""
    missing = [rx for rx in spec["showcmd"] if not re.search(rx, cmd)]
    present = [rx for rx in spec.get("absent", []) if re.search(rx, cmd)]
    notes = [f"showcmd lacks {missing}"] if missing else []
    notes += [f"showcmd has {present}"] if present else []
    return not missing and not present, notes, cmd


# The API as the web UI uses it (pveconsole.py): root@pam with the e2e node's password
PVE_API = os.environ.get("PVE_API", "https://localhost:8006")
PVE_PASSWORD = os.environ.get("PVE_ROOT_PASSWORD", "e2e-password")
PVE_NODE = os.environ.get("PVE_NODE", socket.gethostname().split(".")[0])


def pve_console(api, vmid, vga, d, r):
    """The VM's console as the web UI opens it: a VNC client through vncproxy and pveproxy's
    vncwebsocket, answering the VNC authentication with the ticket (after checking that a wrong
    password is refused), and, where qemu-server starts a SPICE server, spice_probe.py with
    spiceproxy's remote-viewer settings. Returns (vnc client or None, spice or None)."""
    vnc = spice = None
    try:
        bad = pveconsole.vnc_websocket(api, PVE_NODE, vmid)
        try:
            rfb.Client(sock=bad["socket"], password="wrong-pw").close()
            r["notes"].append("VNC: a wrong password was accepted")
            r["ok"] = False
        except (OSError, rfb.RFBError) as ex:
            r["vnc_wrong_password"] = str(ex)[:80]
        v = pveconsole.vnc_websocket(api, PVE_NODE, vmid)
        vnc = rfb.Client(sock=v["socket"], password=v["password"], timeout=30)
        r["vnc_security"] = vnc.security
    except (OSError, rfb.RFBError, pveconsole.ApiError) as ex:
        r["notes"].append(f"VNC through vncproxy: {str(ex)[:200]}")
        r["ok"] = False
    if SPICE and re.match(r"(qxl|virtio)", vga):
        try:
            cfg = api.post(f"/nodes/{PVE_NODE}/qemu/{vmid}/spiceproxy")
            spice = spice_start(None, os.path.join(d, "spice.jsonl"), config=cfg)
        except (OSError, pveconsole.ApiError) as ex:
            r["notes"].append(f"spiceproxy: {str(ex)[:200]}")
            r["ok"] = False
    return vnc, spice


def run_pve(values, out, hit=lambda cid: True):
    pve_prepare()
    kvm = kvm_usable()
    api = pveconsole.Api(PVE_API, "root@pam", PVE_PASSWORD)
    results = []
    floppy = wintest = None
    vmid = 9200
    for value in values:
        spec = PVE_SHOWCMD[value]
        guests = spec.get("run") or (None,)
        for guest in guests:
            vmid += 1
            cid = f"pve-{value}" + (f"-{guest}" if guest else "")
            if not hit(cid):
                continue
            d = os.path.join(out, cid)
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
            log(f"== {cid} (VM {vmid})")
            r = {"id": cid, "path": "pve", "guest": guest or "-", "vga": value, "device": f"vga: {spec.get('vga', value)}",
                 "accel": "-", "notes": [], "phases": []}
            qm("destroy", str(vmid), "--purge", check=False)
            vnc = spice = None
            try:
                ok, notes, cmd = pve_showcmd(value, vmid, d)
                r["showcmd_ok"] = ok
                r["notes"] += notes
                argv = shlex.split(cmd)
                r["display_args"] = [f"{argv[i]} {argv[i + 1]}" for i in range(len(argv) - 1)
                                     if argv[i] in ("-vga", "-spice", "-vnc") or (argv[i] == "-device" and re.match(
                                         r"(VGA|cirrus-vga|vmware-svga|qxl|virtio-vga)", argv[i + 1]))]
                r["ok"] = ok
                if guest:
                    case = {"id": cid, "guest": guest, "vga": value.rstrip("234") if spec.get("heads") else value,
                            "heads": spec.get("heads")}
                    use_kvm = kvm and guest in ("linux", "reactos")
                    r["accel"] = "kvm" if use_kvm else "tcg"
                    sock = os.path.join(d, "serial.sock")
                    serial_args = ["-chardev", f"socket,id=wshser0,path={sock},server=on,wait=off,logfile={d}/console.log",
                                   "-serial", "chardev:wshser0"]
                    if guest == "dos":
                        if floppy is None:
                            floppy = make_dos_floppy(os.path.join(PVE_FLOPPY_DIR, "disptest.img"))
                        qm("set", str(vmid), "--memory", "32", "--cpu", "pentium", "--floppy0",
                           "local:floppy/disptest.img", "--boot", "order=floppy0",
                           "--args", " ".join(shlex.quote(x) for x in serial_args))
                    elif guest == "reactos":
                        if wintest is None:
                            iso = reactos_cd()
                            if not os.path.exists(os.path.join(PVE_ISO_DIR, REACTOS_ISO)):
                                os.symlink(iso, os.path.join(PVE_ISO_DIR, REACTOS_ISO))
                            wintest = make_wintest_floppy(os.path.join(PVE_FLOPPY_DIR, "wintest.img"))
                        qm("set", str(vmid), "--memory", "1024", "--kvm", "1" if use_kvm else "0",
                           "--ide2", f"local:iso/{REACTOS_ISO},media=cdrom", "--floppy0", "local:floppy/wintest.img",
                           "--boot", "order=ide2", "--args", " ".join(shlex.quote(x) for x in serial_args))
                    else:
                        g = linux_args(case, serial_args)
                        qm("set", str(vmid), "--memory", "256", "--kvm", "1" if use_kvm else "0",
                           "--args", " ".join(shlex.quote(x) for x in g[2:]))
                    t0 = time.time()
                    qm("start", str(vmid), timeout=180)
                    serial = Serial(sock, os.path.join(d, "console.log"))
                    vnc, spice = pve_console(api, vmid, value, d, r)
                    qmp_path = f"/var/run/qemu-server/{vmid}.qmp"
                    timeout = guest_timeout(case, use_kvm)
                    try:
                        if guest == "reactos":
                            tries = start_wintest(qmp_path, d, serial, t0 + timeout)
                            r["notes"].append(f"wintest after {round(time.time() - t0, 1)} s ({tries} tries)")
                        phases, lines, finished = drive(
                            case, d, serial,
                            lambda: "status: running" in qm("status", str(vmid), check=False),
                            lambda path: qmp(qmp_path, "screendump", {"filename": path}), vnc,
                            max(30, t0 + timeout - time.time()))
                    finally:
                        serial.close()
                    if guest == "reactos":
                        qm("stop", str(vmid), check=False)
                    t = time.time()
                    while time.time() - t < 30 and "status: stopped" not in qm("status", str(vmid), check=False):
                        time.sleep(1)
                    run = {"seconds": round(time.time() - t0, 1),
                           "timed_out": "status: stopped" not in qm("status", str(vmid), check=False)}
                    g_ok, g_notes = judge_case(case, phases, lines, finished, run)
                    r.update(phases=phases, run=run, ok=r["ok"] and g_ok, vnc_sizes=vnc.sizes if vnc else None)
                    r["notes"] += g_notes
                    if vnc:
                        r["notes"].append(f"VNC via vncwebsocket ({vnc.security} auth; wrong password refused)"
                                          if r.get("vnc_wrong_password") else f"VNC via vncwebsocket ({vnc.security})")
                    if spice:
                        r["spice"] = spice_result(spice, phases, case.get("heads"))
                        if not r["spice"]["ok"]:
                            r["ok"] = False
                        r["notes"].append(r["spice"]["note"].replace("SPICE", "SPICE via spiceproxy", 1))
            except (RuntimeError, subprocess.TimeoutExpired, OSError, pveconsole.ApiError) as ex:
                r["ok"] = False
                r["notes"].append(str(ex)[:400])
            finally:
                if vnc:
                    vnc.close()
                if spice and spice[0].poll() is None:
                    spice[0].kill()
                qm("stop", str(vmid), check=False)
                qm("destroy", str(vmid), "--purge", check=False)
            log(f"   {'ok ' if r['ok'] else 'FAIL'} {'; '.join(r['notes'])}")
            results.append(r)
    return results


# ---------------------------------------------------------------------------------------------
# summary

def phase_cell(r):
    out = []
    for p in r.get("phases") or []:
        if p.get("skipped"):
            continue
        size = p.get("screendump_size", "?")
        mark = "" if p["ok"] else " FAIL"
        vnc = "" if "vnc_size" not in p or p["vnc_size"] == size else f" (VNC {p['vnc_size']})"
        out.append(f"{p['phase']} {size}{vnc}{mark}")
    return ", ".join(out) or "-"


def summary(inv, results):
    lines = ["## x86 display matrix", ""]
    if inv:
        p = inv["packages"]
        types = inv["qemu_server"].get("types", [])
        lines += [f"Packages: pve-qemu-kvm {p.get('pve-qemu-kvm')}, qemu-server {p.get('qemu-server')}, "
                  f"pve-manager {p.get('pve-manager')}. qemu-server's `vga:` types: {', '.join(types)}.", "",
                  "| QEMU display device | bus | description |", "|---|---|---|"]
        for dv in inv["qemu_display_devices"]:
            lines.append(f"| `{dv['name']}` | {dv['bus']} | {dv['desc'] or ''} |")
        lines.append("")
    if results:
        lines += ["| case | path | guest | device | phases (screendump size) | s | result | notes |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in results:
            note = "; ".join(r.get("notes") or [])
            if "showcmd_ok" in r:
                note = f"showcmd {'ok' if r['showcmd_ok'] else 'FAIL'}" + (f"; {note}" if note else "")
            if r.get("vnc_sizes"):
                note += ("; " if note else "") + "VNC sizes " + " > ".join(f"{w}x{h}" for w, h in r["vnc_sizes"])
            secs = (r.get("run") or {}).get("seconds")
            lines.append(f"| {r['id']} | {r['path']} ({r['accel']}) | {r['guest']} | {r['device']} | "
                         f"{phase_cell(r)} | {'-' if secs is None else secs} | {'pass' if r['ok'] else 'FAIL'} | "
                         f"{note.replace('|', '/')} |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=["inventory", "qemu", "pve", "all"])
    p.add_argument("--out", default="/tmp/display-runs")
    p.add_argument("--only", default="", help="comma-separated case ids or patterns")
    a = p.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    only = set(filter(None, a.only.split(",")))
    hit = (lambda cid: not only or any(fnmatch.fnmatchcase(cid, o) for o in only))
    path = os.path.join(a.out, "results.json")
    data = {"inventory": None, "results": []}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    if a.what in ("inventory", "all"):
        data["inventory"] = inventory()
        log(json.dumps(data["inventory"], indent=2))
    new = []
    if a.what in ("qemu", "all"):
        new += run_direct([c for c in CASES if hit(c["id"])], a.out)
    if a.what in ("pve", "all"):
        values = [v for v in PVE_SHOWCMD
                  if any(hit(f"pve-{v}" + (f"-{g}" if g else "")) for g in (PVE_SHOWCMD[v].get("run") or (None,)))]
        new += run_pve(values, a.out, hit)
    ids = {r["id"] for r in new}
    data["results"] = [r for r in data["results"] if r["id"] not in ids] + new
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    md = summary(data["inventory"], data["results"])
    with open(os.path.join(a.out, "summary.md"), "w") as f:
        f.write(md + "\n")
    log(md)
    return 0 if all(r["ok"] for r in new) else 1


if __name__ == "__main__":
    sys.exit(main())
