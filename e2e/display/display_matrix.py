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
  DISPLAY_LOGLEVEL the Linux guest's console log level (default 3; 7 shows the DRM drivers' messages)

Guests (built by build-guests.sh, nothing installed). Each draws 16 colour bars (the CGA colours,
shots.CGA) in every mode it sets, says so on its serial port and waits for the harness:
  dos    FreeDOS 1.4's boot floppy running DISPTEST.COM (disptest.asm): text mode 03h, mode 13h,
         the VBE controller information, then VBE modes 101h, 111h, 114h and 117h through window A
  linux  Debian's kernel with an initramfs: the VGA text screen of the boot, then the device's DRM
         driver (DRIVERS) and kmstest (kmstest.c): the preferred mode, 640x480 and 1024x768 through KMS

For each phase the harness takes a QMP screendump (what QEMU shows) and, directly on QEMU, a full
frame from one VNC connection kept open for the whole run (rfb.py: Raw encoding, DesktopSize, as
noVNC asks). A phase passes when the screendump has the size the guest set and the bars in the
right colours, and the VNC frame has the same size and the same pixels. A VBE mode the BIOS doesn't
list, or a KMS mode the connector doesn't offer, is a note, not a failure; a mode the guest sets
that then looks wrong is a failure.

Through PVE each runnable x86 value of `vga:` (std, cirrus, vmware, qxl, virtio) is set and `qm
showcmd` must have the expected arguments (PVE_SHOWCMD), then a real `qm start` runs both guests,
with screendumps through qemu-server's QMP socket. qemu-server's VNC needs a password ticket, so the
VNC frames are taken on the direct path only. The other values (qxl2-4, virtio-gl, none, serial0)
are checked with `qm showcmd` only.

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
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import zipfile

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

# Through qemu-server: what `qm showcmd` must have for each x86 value of vga (regexes); "run": the
# guests run through `qm start` too
DEVICE_RX = r"-device '?(VGA|cirrus-vga|vmware-svga|qxl-vga|qxl|virtio-vga)[,']"
PVE_SHOWCMD = {
    "std": {"run": True, "showcmd": [r"-device '?VGA,id=vga,"]},
    "cirrus": {"run": True, "showcmd": [r"-device '?cirrus-vga,id=vga,"]},
    "vmware": {"run": True, "showcmd": [r"-device '?vmware-svga,id=vga,"]},
    "qxl": {"run": True, "showcmd": [r"-device '?qxl-vga,id=vga,", r"-spice '?tls-port="],
            "absent": [r"-global '?qxl-vga\.ram_size"]},
    # qxl2-4 (two to four monitors): the same single qxl-vga (max_outputs=4) with more memory
    "qxl2": {"showcmd": [r"-device '?qxl-vga,id=vga,", r"-global '?qxl-vga\.ram_size=", r"-spice '?tls-port="]},
    "qxl3": {"showcmd": [r"-device '?qxl-vga,id=vga,", r"-global '?qxl-vga\.ram_size=", r"-spice '?tls-port="]},
    "qxl4": {"showcmd": [r"-device '?qxl-vga,id=vga,", r"-global '?qxl-vga\.ram_size=", r"-spice '?tls-port="]},
    "virtio": {"run": True, "showcmd": [r"-device '?virtio-vga,id=vga,", r"-spice '?tls-port="]},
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
    mods = DRIVERS.get(case["vga"], "")
    return ["-m", "256", *serial_args,
            "-kernel", os.path.join(GUESTS, "vmlinuz"), "-initrd", os.path.join(GUESTS, "initrd.gz"),
            "-append", f"console=ttyS0 panic=-1 loglevel={LOGLEVEL} wsh.mods={mods}"]


def guest_timeout(case, kvm):
    if case["guest"] == "dos":
        return 240
    return 180 if kvm else 480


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
    """The guest's COM1: a unix socket chardev (server, no wait) that the harness writes its answers
    to, and the chardev's logfile, which QEMU writes everything the guest sends to. The lines are
    read from the logfile, not the socket: through PVE the socket was seen to stop delivering the
    guest's last lines (pve-vmware-linux, the guest powering off right after them) while the
    logfile had them."""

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
        self.logpath, self.pos, self.buf = logpath, 0, b""

    def _drain(self):
        try:
            while self.s.recv(65536):
                pass
        except (BlockingIOError, OSError):
            pass

    def _more(self):
        try:
            with open(self.logpath, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except FileNotFoundError:
            data = b""
        self.pos += len(data)
        self.buf += data
        return bool(data)

    def line(self, deadline, alive):
        """The next line (str), or None at the deadline, or when alive() turns false and the log
        has nothing more."""
        checked = time.time()
        while b"\n" not in self.buf:
            self._drain()
            if self._more():
                continue
            if time.time() > deadline:
                return None
            if time.time() - checked > 1:
                checked = time.time()
                if not alive():
                    time.sleep(0.5)
                    if not self._more():
                        return None
                    continue
            time.sleep(0.05)
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("latin-1").rstrip("\r")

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


def expectation(guest, f):
    """What a phase line says the screen should show: {"size": (w, h) or None, "rows": (a, b) or
    None, "bars": bool, "skip": reason or None}."""
    phase = f.get("phase", "")
    if phase == "text":
        if guest == "dos":
            return {"size": (720, 400), "bars": True, "rows": None, "skip": None}
        return {"size": (720, 400), "bars": False, "rows": None, "skip": None}
    if phase == "mode13":
        # QEMU shows mode 13h doubled across, as the VGA sends it (640x400 at 70 Hz): either is right
        return {"size": (320, 200), "sizes": [(320, 200), (640, 400)], "bars": True, "rows": None, "skip": None}
    if phase.startswith("vbe") and len(phase) > 3:
        if f.get("info") != "004F":
            return {"size": None, "skip": f"mode info {f.get('info')}"}
        if f.get("set") != "004F":
            return {"size": None, "skip": f"not set: {f.get('set')}"}
        # The size comes from the VESA mode number, the guest's line only confirms it: in CI the DOS
        # guest's COM1 output now and then lost or doubled a character after a mode change
        # ("pitch=0228h=01E0", "hh=01E0"; QEMU's own chardev logfile shows it too), so a damaged
        # line is a note, not a wrong expectation.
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
    return {"size": None, "skip": "no picture"}


def judge_phase(guest, line, shot, frame):
    """The verdict of one phase: dict with ok, notes."""
    f = fields(line)
    e = expectation(guest, f)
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
        p = shots.check_bars(shot, e.get("rows"))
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
            if d and ("size" in d or d["pixels"] > VNC_DIFF_MAX * d["of"]):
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
            continue
        if not line.endswith(" ready"):
            continue
        f = fields(line)
        name = f.get("phase", f"p{len(phases)}")
        time.sleep(0.3)  # let the display update reach the surface
        shot = frame = None
        e = expectation(case["guest"], f)
        if e.get("size"):
            path = os.path.join(d, f"{name}.ppm")
            try:
                screendump(path)
                shot = shots.read_ppm(path)
            except (OSError, RuntimeError, ValueError) as ex:
                shot = str(ex)[:200]
            if vnc is not None:
                try:
                    frame = vnc.frame()
                    shots.write_ppm(os.path.join(d, f"{name}.vnc.ppm"), frame)
                except (OSError, rfb.RFBError) as ex:
                    frame = str(ex)[:200]
        r = judge_phase(case["guest"], line, shot, frame)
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
    else:
        if "text" not in names:
            ok = False
            notes.append("no phase text")
        kms = [p for p in phases if p["phase"].startswith("kms")]
        info = next((l for l in lines if l.startswith("DISPLAYTEST kms ")), None)
        none = next((l for l in lines if "kms=none" in l), None)
        if case["vga"] in NO_KMS:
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


def spice_start(path, out):
    deadline = time.time() + 20
    while not os.path.exists(path) and time.time() < deadline:
        time.sleep(0.05)
    f = open(out, "w")
    err = open(out.rsplit(".", 1)[0] + ".log", "w")
    p = subprocess.Popen([sys.executable, SPICE_PROBE, path, "900"], stdout=f, stderr=err)
    err.close()
    return p, f, out


def spice_result(spice, phases):
    """What the SPICE client saw: the display channel's primary surface sizes, in order. Every
    size the guest set (the phases' screendump sizes) has to have reached it."""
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
    err = next((e["error"] for e in events if e.get("event") == "error"), None)
    if p.returncode == 2 or (err and err.startswith("no spice-gtk")):
        return {"ok": True, "sizes": None, "note": f"SPICE not checked ({err})"}
    sizes = []
    for e in events:
        if e.get("event") == "primary":
            wh = f"{e['width']}x{e['height']}"
            if not sizes or sizes[-1] != wh:
                sizes.append(wh)
    want = [ph["screendump_size"] for ph in phases if ph.get("screendump_size")]
    missing = [w for w in dict.fromkeys(want) if w not in sizes]
    if err or not sizes:
        return {"ok": False, "sizes": sizes, "note": f"SPICE: {err or 'no display surface'}"}
    if missing:
        return {"ok": False, "sizes": sizes, "note": f"SPICE never showed {', '.join(missing)} (saw {', '.join(sizes)})"}
    return {"ok": True, "sizes": sizes, "note": f"SPICE sizes {' > '.join(sizes)}"}


def run_direct(cases, out):
    kvm = kvm_usable()
    floppy = None
    results = []
    for case in cases:
        d = os.path.join(out, case["id"])
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        if case["guest"] == "dos" and floppy is None:
            floppy = make_dos_floppy(os.path.join(out, "disptest-floppy.img"))
        sock = {k: os.path.join(d, f"{k}.sock") for k in ("qmp", "vnc", "serial")}
        serial_args = ["-chardev", f"socket,id=ser0,path={sock['serial']},server=on,wait=off,logfile={d}/console.log",
                       "-serial", "chardev:ser0"]
        accel = "kvm:tcg" if kvm and case["guest"] == "linux" else "tcg"
        spice_sock = os.path.join(d, "spice.sock")
        argv = [QEMU, "-machine", f"pc,accel={accel}", "-nodefaults", "-no-reboot", "-display", "none",
                "-vnc", f"unix:{sock['vnc']}", "-qmp", f"unix:{sock['qmp']},server=on,wait=off", *case["args"]]
        if SPICE:
            argv += ["-spice", f"unix=on,addr={spice_sock},disable-ticketing=on"]
        if case["guest"] == "dos":
            argv += ["-cpu", "pentium", "-m", "32", *serial_args,
                     "-drive", f"if=floppy,index=0,format=raw,file={floppy},readonly=on", "-boot", "a"]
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
            phases, lines, finished = drive(
                case, d, serial, lambda: p.poll() is None,
                lambda path: qmp(sock["qmp"], "screendump", {"filename": path}), vnc,
                guest_timeout(case, accel != "tcg"))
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
                r["spice"] = spice_result(spice, phases)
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


def pve_prepare():
    if not os.path.exists("/run/pve-e2e-ready"):
        raise RuntimeError("the PVE node isn't up (/run/pve-e2e-ready missing)")
    os.makedirs(PVE_FLOPPY_DIR, exist_ok=True)
    cfg = sh("pvesh", "get", "/storage/local", "--output-format", "json")
    types = set(json.loads(cfg).get("content", "").split(","))
    if "floppy" not in types:
        sh("pvesm", "set", "local", "--content", ",".join(sorted((types - {""}) | {"floppy"})))


def pve_showcmd(vga, vmid, d):
    """Create a VM with vga, check `qm showcmd`: (ok, notes, cmd)."""
    spec = PVE_SHOWCMD[vga]
    qm("create", str(vmid), "--name", f"display-{vga}", "--ostype", "other", "--kvm", "0", "--memory", "64",
       "--vga", vga, "--tablet", "0", "--balloon", "0")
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


def run_pve(values, out):
    pve_prepare()
    kvm = kvm_usable()
    results = []
    floppy = None
    vmid = 9200
    for vga in values:
        spec = PVE_SHOWCMD[vga]
        guests = ("dos", "linux") if spec.get("run") else (None,)
        for guest in guests:
            vmid += 1
            cid = f"pve-{vga}" + (f"-{guest}" if guest else "")
            d = os.path.join(out, cid)
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
            log(f"== {cid} (VM {vmid})")
            r = {"id": cid, "path": "pve", "guest": guest or "-", "vga": vga, "device": f"vga: {vga}",
                 "accel": "-", "notes": [], "phases": []}
            qm("destroy", str(vmid), "--purge", check=False)
            try:
                ok, notes, cmd = pve_showcmd(vga, vmid, d)
                r["showcmd_ok"] = ok
                r["notes"] += notes
                argv = shlex.split(cmd)
                r["display_args"] = [f"{argv[i]} {argv[i + 1]}" for i in range(len(argv) - 1)
                                     if argv[i] in ("-vga", "-spice") or (argv[i] == "-device" and re.match(
                                         r"(VGA|cirrus-vga|vmware-svga|qxl|virtio-vga)", argv[i + 1]))]
                r["ok"] = ok
                if guest:
                    case = {"id": cid, "guest": guest, "vga": vga}
                    use_kvm = kvm and guest == "linux"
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
                    else:
                        g = linux_args(case, serial_args)
                        qm("set", str(vmid), "--memory", "256", "--kvm", "1" if use_kvm else "0",
                           "--args", " ".join(shlex.quote(x) for x in g[2:]))
                    t0 = time.time()
                    qm("start", str(vmid), timeout=180)
                    serial = Serial(sock, os.path.join(d, "console.log"))
                    qmp_path = f"/var/run/qemu-server/{vmid}.qmp"
                    try:
                        phases, lines, finished = drive(
                            case, d, serial,
                            lambda: "status: running" in qm("status", str(vmid), check=False),
                            lambda path: qmp(qmp_path, "screendump", {"filename": path}), None,
                            guest_timeout(case, use_kvm))
                    finally:
                        serial.close()
                    t = time.time()
                    while time.time() - t < 30 and "status: stopped" not in qm("status", str(vmid), check=False):
                        time.sleep(1)
                    run = {"seconds": round(time.time() - t0, 1),
                           "timed_out": "status: stopped" not in qm("status", str(vmid), check=False)}
                    g_ok, g_notes = judge_case(case, phases, lines, finished, run)
                    r.update(phases=phases, run=run, ok=ok and g_ok)
                    r["notes"] += g_notes
            except (RuntimeError, subprocess.TimeoutExpired) as ex:
                r["ok"] = False
                r["notes"].append(str(ex)[:400])
            finally:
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
                  if any(hit(f"pve-{v}" + s) for s in (("-dos", "-linux") if PVE_SHOWCMD[v].get("run") else ("",)))]
        new += run_pve(values, a.out)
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
