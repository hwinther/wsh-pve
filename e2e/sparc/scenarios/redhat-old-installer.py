# Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
# SPDX-License-Identifier: GPL-3.0-only
"""Start the installer of Red Hat Linux 5.1, 5.2, 6.0 or 6.1 for SPARC on sun4m and walk it to a screen
well into the install (EXPECT), without installing anything. submodules/SPARC.md, "Red Hat Linux 5.1,
5.2, 6.0 and 6.1 on sun4m"; README.md, "Red Hat Linux 5.1-6.1 installers".

    lab.py run scenarios/redhat-old-installer.py --var RELEASE=5.2 \\
        --var ISO=/mnt/os/iso/other-os/redhat-5.2-sparc-tree.iso --out /mnt/runs/rh52

Red Hat published these releases for SPARC as FTP trees only; the lab's ISOs are plain data CDs of
the trees (other-os/redhat-<release>-sparc-tree.iso), with no boot block. So the installer's kernel
and ramdisk come out of the tree ISO (isoinfo) and QEMU loads them with -kernel/-initrd; the ISO is
the CD on SCSI target 6, as on a PVE VM. SS-5, OpenBIOS, 256 MB.

  RELEASE     5.1 | 5.2 | 6.0 | 6.1: the defaults below                            (required)
  KERNEL      the kernel's path in the ISO                                          (by RELEASE)
  INITRD      the ramdisk's path in the ISO, or `piggyback`: the ramdisk appended to KERNEL (a
              tftpboot.img), cut out by its HdrS header                             (by RELEASE)
  METHOD      cd | http: the install source. http serves the ISO's tree at http://10.0.2.2/ from
              the lab process (QEMU user networking forwards 10.0.2.2:80 to it; DHCP from QEMU)
  TX_PACE_NS  -global escc.tx-pace-ns=<n> (pve-qemu wsh/0279): 100000 for 5.1 and 5.2 on ttya, whose
              zs driver otherwise nests one Tx interrupt per character until QEMU dies with
              Trap 0x29                                                             (by RELEASE)
  EXPECT      the newt screen to stop at (a regex on the screen's text)            (by RELEASE)

Console: 5.1, 5.2 and 6.1 on ttya with -nographic (NOGRAPHIC=1, what qemu-server passes for
`vga: serial0`): with the keyboard's ESCC there and the console on ttya, Linux 2.0's keyboard
interrupt dereferences the VT that a serial console never allocates. 6.0's ramdisk has
/dev/console as the VT (4,0), so its installer only shows on a framebuffer: cg3, keys on the Sun
keyboard, the screens matched by OCR and recorded as fb.webm.

Where each stops (each run is under half a minute on the lab host): 5.1 at "Partition Disks" and 5.2
at "Disk Setup" (Disk Druid or fdisk), the first screens of "Setup filesystems", with the blank disk
on target 3 found; 6.0 at "Installation Class" with stage 2 from the CD; 6.1 at anaconda's
"Installation Type" with stage 2 (RedHat/base/stage2.img) by HTTP. 5.1 and 5.2 draw their boxes for
the Linux console (code page 437 line drawing after `ESC [11m`, whatever TERM says), so on ttya the
frames show as Latin-1 letters (`ÚÄÄ´`, `³`), as they would on a real serial terminal; CAST_ENCODING
cp437 makes serial.cast show them as the Linux console drew them (the step screens stay Latin-1).
"""
import functools
import http.server
import os
import re
import struct
import subprocess
import threading
import time

import _sparc32
import lab

RELEASES = {
    # 5.1 has no images/ramdisk.img: its ramdisk is only the one appended to tftpboot.img
    # 5.1 and 5.2 stop at the first screen of "Setup filesystems", with the blank disk found on target 3
    "5.1": {"KERNEL": "/images/tftpboot.img", "INITRD": "piggyback", "METHOD": "cd", "TX_PACE_NS": "100000",
            "NOGRAPHIC": "1", "VGA": "none", "CAST_ENCODING": "cp437", "EXPECT": r"Partition Disks"},
    "5.2": {"KERNEL": "/images/tftpboot.img", "INITRD": "/images/ramdisk.img", "METHOD": "cd",
            "TX_PACE_NS": "100000", "NOGRAPHIC": "1", "VGA": "none", "CAST_ENCODING": "cp437",
            "EXPECT": r"Disk Setup"},
    "6.0": {"KERNEL": "/kernels/vmlinux32", "INITRD": "/images/ramdisk.img", "METHOD": "cd", "TX_PACE_NS": "",
            "VGA": "cg3", "CONSOLE": "fb", "EXPECT": r"Installation Class",
            # half a minute in all: the video in real time, a frame every half second
            "FB_VIDEO": "0.5", "FB_VIDEO_SPEED": "1"},
    # The tree has no RedHat/instimage/usr/bin, which 6.1's CD method looks for ("I could not find a
    # Red Hat Linux CDROM"); the HTTP method loads RedHat/base/stage2.img instead
    "6.1": {"KERNEL": "/kernels/vmlinux32", "INITRD": "/boot/initrd32.img", "METHOD": "http", "TX_PACE_NS": "",
            "NOGRAPHIC": "1", "VGA": "none", "NET": "user", "EXPECT": r"Installation Type"},
}
DEFAULTS = {**_sparc32.DEFAULTS, "RELEASE": "", "KERNEL": "", "INITRD": "", "METHOD": "", "TX_PACE_NS": "",
            "EXPECT": "", "TIMEOUT": "900"}

KERNEL_BASE = 0xf0004000  # sparc32 Linux's text, after the 32-byte a.out header in the file
HDRS = b"HdrS"


def iso_file(iso, path):
    """A file of the tree ISO by its Joliet name (the trees are written with -r -J)."""
    return subprocess.run(["isoinfo", "-J", "-x", path, "-i", iso], check=True, capture_output=True).stdout


def piggyback_ramdisk(kernel):
    """The ramdisk appended to an a.out tftpboot.img: its address and size are the two words 16 bytes
    after HdrS (sparc_ramdisk_image, sparc_ramdisk_size), the address a kernel virtual one, the file
    offset that less KERNEL_BASE plus the a.out header. QEMU's a.out loader loads only text and data,
    so with the image as -kernel the ramdisk never reaches memory; as -initrd it does (QEMU puts its
    own address into HdrS)."""
    i = kernel.find(HDRS, 0, 0x10000)
    if i < 0:
        raise SystemExit("redhat-old-installer.py: no HdrS header in the kernel's first 64 KiB")
    image, size = struct.unpack(">II", kernel[i + 16:i + 24])
    off = image - KERNEL_BASE + 32
    if not image or not 0 < off < len(kernel) or off + size > len(kernel):
        raise SystemExit(f"redhat-old-installer.py: HdrS ramdisk {image:#x}+{size:#x} isn't in the "
                         f"{len(kernel)}-byte image")
    ramdisk = kernel[off:off + size]
    if ramdisk[:2] != b"\x1f\x8b":
        raise SystemExit(f"redhat-old-installer.py: no gzip data at the HdrS ramdisk (file offset {off:#x})")
    return ramdisk, off


class IsoTree(http.server.SimpleHTTPRequestHandler):
    """GET of any file in the ISO's tree, read with isoinfo when asked for (cached)."""
    iso = ""
    log_file = None

    @staticmethod
    @functools.lru_cache(maxsize=16)
    def read(iso, path):
        return iso_file(iso, path)

    def do_GET(self):
        path = re.sub(r"/+", "/", self.path.split("?")[0])
        try:
            data = self.read(self.iso, path) if not path.endswith("/") else b""
        except subprocess.CalledProcessError:
            data = b""
        if not data:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        if self.log_file:
            self.log_file.write(time.strftime("%H:%M:%S ") + (fmt % args) + "\n")


def serve_tree(iso, out, port=80):
    """METHOD=http: the tree on port 80 of the lab container, for the rest of the run."""
    IsoTree.iso = iso
    IsoTree.log_file = open(os.path.join(out, "http.log"), "a", buffering=1)
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), IsoTree)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def settings(v):
    rel = RELEASES.get(v["RELEASE"])
    if not rel:
        raise SystemExit(f"set RELEASE to one of {', '.join(RELEASES)}")
    for k, val in rel.items():
        if not v.get(k) or v[k] == DEFAULTS.get(k):
            v[k] = val


def qemu_args(v, out):
    settings(v)
    kernel = iso_file(v["ISO"], v["KERNEL"])
    kpath = os.path.join(out, "redhat-kernel")
    with open(kpath, "wb") as f:
        f.write(kernel)
    if v["INITRD"] == "piggyback":
        ramdisk, off = piggyback_ramdisk(kernel)
        print(f"ramdisk cut from {v['KERNEL']} at {off:#x}, {len(ramdisk)} bytes", flush=True)
    else:
        ramdisk = iso_file(v["ISO"], v["INITRD"])
    rpath = os.path.join(out, "redhat-initrd")
    with open(rpath, "wb") as f:
        f.write(ramdisk)
    args = _sparc32.qemu_args(v, out) + ["-kernel", kpath, "-initrd", rpath]
    if v["TX_PACE_NS"] not in ("", "0"):
        args += ["-global", f"escc.tx-pace-ns={v['TX_PACE_NS']}"]
    if v["METHOD"] == "http":
        serve_tree(v["ISO"], out)
    return args


# The installers' screens before EXPECT and how each is answered, once each, in whatever order they
# come (the releases differ: 6.0 asks for the keyboard on the framebuffer, the CD method shows a
# "Note" first). Keys by name (SERIAL_KEYS / QMP qcodes), "t:<text>" typed.
SCREENS = [
    (r"Choose a Language", ["ret"]),  # English, the default
    (r"Keyboard Type", ["ret"]),  # sunkeymap (US), the default
    (r"Official Red Hat Linux Installation", ["ret"]),  # the welcome text (step "Welcome")
    (r"Insert your Red Hat CD", ["ret"]),  # the CD method: it is there already (target 6)
    (r"Installation Path", ["ret"]),  # Install, not Upgrade
    (r"Installation Class", ["ret"]),  # 5.2: Custom, the default (6.0 stops here)
    (r"Configure TCP/IP", ["spc", "f12"]),  # DHCP from QEMU's user networking
    (r"HTTP Setup", ["t:10.0.2.2", "tab", "t:/", "f12"]),  # the tree served by serve_tree()
]
# Installation Method: Local CDROM is first; HTTP is the fourth in 6.1's list (CDROM, NFS, FTP, HTTP,
# Hard drive)
METHOD_KEYS = {"cd": ["ret"], "http": ["down", "down", "down", "ret"]}
SERIAL = {"ret": "\r", "tab": "\t", "spc": " ", "down": "\x1b[B", "f12": "\x1b[24~"}
QCODE = {"ret": "ret", "tab": "tab", "spc": "spc", "down": "down", "f12": "f12"}


def fb_screen(m):
    """The OCR text of the newt dialog on the framebuffer. tesseract reads the whole screen's blue
    background and misses the grey dialog in it, so the middle of the screen is cut out, made black
    and white (grey -> white, blue, red and black -> black) and scaled up first."""
    from PIL import Image

    png = m.screendump("_fb_poll")
    img = Image.open(png).convert("L")
    w, h = img.size
    img = img.crop((w // 8, h // 8, w - w // 8, h - h // 12)).point(lambda p: 255 if p > 120 else 0)
    img = img.resize((img.width * 2, img.height * 2))
    path = os.path.join(m.out, "_fb_ocr.png")
    img.save(path)
    return subprocess.run(["tesseract", path, "-", "--psm", "6"], capture_output=True, text=True).stdout


def wait_screen(m, v, patterns, timeout):
    """(index, text) of the first of `patterns` on the console: the serial terminal's screen, or on the
    framebuffer (CONSOLE=fb) the dialog's OCR text."""
    if v["CONSOLE"] != "fb":
        i = m.expect_any(patterns, timeout, screen=True)
        return i, re.search(patterns[i], m.screen_text(), re.M).group(0)
    rxs = [re.compile(p, re.I) for p in patterns]
    end = time.time() + timeout
    while True:
        m._check_alive()
        text = fb_screen(m)
        for i, rx in enumerate(rxs):
            hit = rx.search(text)
            if hit:
                m.log(f"framebuffer matched {patterns[i]!r}")
                return i, hit.group(0)
        if time.time() > end:
            raise lab.Timeout(f"none of {patterns!r} on the framebuffer within {timeout}s; OCR:\n{text}")
        time.sleep(3)


def press(m, v, keys):
    for k in keys:
        if k.startswith("t:"):
            (m.fb_type if v["CONSOLE"] == "fb" else m.send)(k[2:])
        elif v["CONSOLE"] == "fb":
            m.fb_key(QCODE[k])
        else:
            m.ser.sendall(SERIAL[k].encode("latin-1"))  # an escape sequence in one piece
        time.sleep(0.5)


def run(m, v):
    timeout = int(v["TIMEOUT"])
    if v["CONSOLE"] != "fb":
        m.expect(r"Linux version 2\.[02]\.\d+", 300)
        m.snap("kernel banner")
    screens = [*SCREENS, (r"Installation Method", METHOD_KEYS[v["METHOD"]])]
    while True:
        i, text = wait_screen(m, v, [v["EXPECT"], *(p for p, _ in screens)], timeout)
        if i == 0:
            break
        pattern, keys = screens.pop(i - 1)
        time.sleep(1)  # newt draws the dialog in pieces
        m.snap("Welcome" if pattern.startswith("Official") else text)
        press(m, v, keys)
    time.sleep(3)  # the last screen stays a moment in the recording
    m.snap(text)
    m.metrics["reached"] = text
    m.stop()
