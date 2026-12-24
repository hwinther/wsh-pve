"""Sun OpenGL for Solaris on the Creator3D (VGA=ffb, Sun's OpenBoot 3.31 on the Ultra 5/10): boots an
installed Solaris disk with its DVD as the CD-ROM, adds the FFB driver and Sun OpenGL packages,
starts Xsun on /dev/fbs/ffb0, runs
ogl_install_check (a Gouraud-shaded, lit, depth-tested, double-buffered torus drawn as the card's
triangles) and checks the window pixel by pixel, optionally runs glaze_notexture from a directory of
OpenGL demos, and powers off. pve-qemu wsh/0349 (submodules/SPARC.md, "The Creator3D's 3D pipeline").

    lab.py run scenarios/solaris-ffb-gl.py --out /mnt/runs/ffbgl \\
        --var DISK=/mnt/runs/ffbgl/disk.raw --var ISO=/mnt/os/iso/SOL_9_SPARC_DVD.iso \\
        [--var DEMOS=/path/to/OGLDemos]

The disk is changed (packages are added): give it a copy of install-sol9-sun4u.raw.

  GL_PRODUCT  Sun OpenGL's package directory on the DVD's slice 0  (SW_Supp_CD/OpenGL_1.2.2/Product)
  GL_PKGS     the OpenGL packages: headers, the 32- and 64-bit libraries and X server extension,
              the software pipeline and the Creator (FFB) pipeline
                  (SUNWglh SUNWglrt SUNWglrtu SUNWglrtx SUNWglsr SUNWglsrz SUNWglsrx SUNWffbgl SUNWffbgx)
  OIC_SECONDS seconds ogl_install_check runs (it draws 5 frames to calibrate, prints the frame rate,
              then waits for a key in its window, which this ends with pkill)  (90)
  DEMOS       a directory holding Glaze/glaze_notexture (Sun's OpenGL demos, as on the Ultra Pack
              CD's OGLDemos): put on a CD of its own and run for DEMO_SECONDS; "" skips it  ("")
  DEMO_CANDLE run Candle/candle from the same OGLDemos directory as well  (0)
  DEMO_SECONDS  seconds glaze_notexture runs before the screenshot  (60)
  OIC_BUFFERS   expected OpenGL buffer path, hardware or software  (trace check skipped)
  GLX_PROBES    space-separated stencil and/or gears, or demo for Tidal Lock with AUDIO=wav
                in place of ogl_install_check, compiled in the guest  ("")
  CC_PKGS      DVD compiler and development packages to add if missing  ("")

and those of solaris-ffb-x.py (PRODUCT, PKGS, CD_DEV, and X=cde to check CDE after the GL clients).

The checks: ogl_install_check reports a direct context with OpenGL rendering, double buffering and a
28-bit depth buffer. GLX reports those capabilities with either hardware or software buffers. The
ogl_install_check window (640x426 at the top left, no window manager) and the glaze_notexture window
both hold a shaded image. Metrics include oic_renderer and oic_fps from ogl_install_check's report.
"""
import importlib
import os
import re
import subprocess
import time
from pathlib import Path

import _ffb_demo
from _sparc64 import login, power_off, shell

ffbx = importlib.import_module("solaris-ffb-x")

DEFAULTS = {**ffbx.DEFAULTS, "X": "", "GL_PRODUCT": "SW_Supp_CD/OpenGL_1.2.2/Product",
            "GL_PKGS": "SUNWglh SUNWglrt SUNWglrtu SUNWglrtx SUNWglsr SUNWglsrz SUNWglsrx SUNWffbgl SUNWffbgx",
            "OIC_SECONDS": "90", "OIC_BUFFERS": "", "DEMOS": "", "DEMO_SECONDS": "60", "DEMO_CANDLE": "0",
            "GLX_PROBES": "", "CC_PKGS": ""}
OIC = (640, 426)     # ogl_install_check's window at 0,0
GLAZE = (500, 500)   # glaze_notexture's window at 0,0 (-geometry)
PROBE_SIZE = (320, 240)


def qemu_args(v, out):
    args = ffbx.qemu_args(v, out)
    if (v["OIC_BUFFERS"] or "stencil" in v["GLX_PROBES"].split()) and not v.get("TRACE"):
        args += ["-trace", "ffb_exp_read", "-D", os.path.join(out, "trace.log")]
    return args


def add_gl(m, v):
    packages = v["GL_PKGS"]
    product = f"/dvd/{v['GL_PRODUCT']}"
    ffbx.check(m, f"ls -d {product}/{packages.split()[0]} && echo found",
               r"^found$", "Sun OpenGL on the DVD")
    t0 = time.time()
    shell(m, f"pkgadd -n -a /tmp/admin -d {product} {packages}", 1800)
    m.metrics["gl_pkgadd_s"] = round(time.time() - t0, 1)
    n = len(packages.split())
    ffbx.check(m, f"pkginfo {packages} | wc -l", rf"^\s*{n}\s*$", "pkginfo of the OpenGL packages")
    m.snap("OpenGL added")


def shaded(m, png, size, what, least=64):
    """The window at 0,0 of `size` holds a shaded image: at least `least` colours."""
    from PIL import Image

    img = Image.open(png).convert("RGB").crop((0, 0, *size))
    colours = len(set(img.getdata()))
    m.metrics[f"{what}_colours"] = colours
    if colours < least:
        raise AssertionError(f"{what}: {colours} colours in its window, not a shaded image")
    m.log(f"{what}: {colours} colours")


def install_check(m, v):
    secs = int(v["OIC_SECONDS"])
    out = ffbx.check(m, f"cd /usr/openwin/demo/GL; (sleep {secs}; pkill ogl_install) & ./ogl_install_check; cd /",
                     r"FPS", "ogl_install_check's frame rate", secs + 300)
    depth = re.search(r"Depth Buffer \(GLX_DEPTH_SIZE\) = (\d+) bits", out)
    renderer = re.search(r"OpenGL Renderer:\s+([^\n]+)", out)
    version = re.search(r"OpenGL Version:\s+([^\n]+)", out)
    m.metrics["oic_double"] = bool(re.search(r"Double Buffering in use", out))
    m.metrics["oic_depth_bits"] = int(depth.group(1)) if depth else 0
    m.metrics["oic_direct"] = bool(re.search(r"Context is direct", out))
    m.metrics["oic_renderer"] = renderer.group(1).strip() if renderer else ""
    m.metrics["oic_version"] = version.group(1).strip() if version else ""
    if not m.metrics["oic_direct"] or "OpenGL Rendering in use" not in out:
        raise AssertionError("ogl_install_check: no direct OpenGL rendering")
    if not m.metrics["oic_double"] or m.metrics["oic_depth_bits"] != 28:
        raise AssertionError("ogl_install_check: expected double buffering and 28-bit depth")
    fps = re.findall(r"frames in [\d.]+ seconds -- ([\d.]+) FPS", out)
    if fps:
        m.metrics["oic_fps"] = float(fps[-1])


def check_oic_buffers(m, expected):
    """Sample a separate run so MMIO tracing does not affect the measured frame rate."""
    path = os.path.join(m.out, "trace.log")
    events = ["ffb_triangle", "ffb_dac_write", "ffb_view_write"]
    sample = [ev for ev in events
              if m.qmp.cmd("trace-event-get-state", name=ev)[0]["state"] == "disabled"]
    start = os.path.getsize(path) if os.path.exists(path) else 0
    for event in sample:
        m.qmp.cmd("trace-event-set-state", name=event, enable=True)
    try:
        time.sleep(0.4)
    finally:
        for event in sample:
            m.qmp.cmd("trace-event-set-state", name=event, enable=False)

    depth_banks = set()
    windows = {}
    writes = 0
    transfers = 0
    with open(path, "rb") as trace:
        trace.seek(start)
        for line in trace.read(os.path.getsize(path) - start).splitlines():
            triangle = re.search(rb"ffb_triangle .* fbc (0x[0-9a-f]+) cmp (0x[0-9a-f]+)", line)
            if triangle:
                fbc, cmp = (int(value, 16) for value in triangle.groups())
                if fbc & 0x80000000 and (cmp & 0x870000) == 0x870000:
                    depth_banks.add(fbc & 0x60000000)
            lookup = re.search(rb"ffb_dac_write (0x32[0-3][0-9a-f]) <- (0x[0-9a-f]+)", line)
            if lookup:
                addr, value = (int(item, 16) for item in lookup.groups())
                windows.setdefault(addr, set()).add(bool(value & 0x8000))
            if b"ffb_dac_write 0x3150 <- 0x00000002" in line:
                transfers += 1
            if b"ffb_view_write" in line:
                writes += 1

    swapped = any(len(banks) == 2 for banks in windows.values()) and transfers > 0
    m.metrics["oic_hw_swap"] = swapped
    m.metrics["oic_hw_depth_banks"] = len(depth_banks)
    m.metrics["oic_fb_writes"] = writes
    if expected == "hardware" and swapped and {0x20000000, 0x40000000} <= depth_banks:
        return
    if expected == "software" and writes and not swapped and not depth_banks:
        return
    raise AssertionError(f"ogl_install_check expected {expected} buffers, observed "
                         f"{len(depth_banks)} depth-tested colour banks, swap={swapped}, "
                         f"{writes} framebuffer writes")


def install_check_shot(m, v):
    """Again in the background, for a screenshot while its window is up (its output to a file
    is lost to pkill: stdio buffers it)."""
    secs = int(v["OIC_SECONDS"])
    shell(m, f"cd /usr/openwin/demo/GL; (sleep {secs}; pkill ogl_install) & "
             f"(./ogl_install_check > /tmp/oic.out 2>&1 &); cd /")
    draw_start = time.monotonic()
    if v["OIC_BUFFERS"]:
        time.sleep(3)
        check_oic_buffers(m, v["OIC_BUFFERS"])
    time.sleep(max(0, min(secs - 10, 60) - (time.monotonic() - draw_start)))
    png = m.snap("ogl_install_check")["fb_png"]
    shaded(m, png, OIC, "oic")
    time.sleep(max(secs - 60, 10) + 5)


def demo_cd(m, v, probes):
    """Put the selected sources and Ultra Pack demo on the same CD."""
    grafts = []
    if v["DEMOS"]:
        executables = [("Glaze", "glaze_notexture")]
        if v["DEMO_CANDLE"] == "1":
            executables.append(("Candle", "candle"))
        for directory, executable in executables:
            source = Path(v["DEMOS"]) / directory
            if not (source / executable).is_file():
                raise AssertionError(f"DEMOS: missing {directory}/{executable}")
            grafts.append(f"{directory}={source}")
    if probes:
        sources = Path(__file__).resolve().parent.parent / "ffb"
        grafts.append(f"probes={sources}")
    cd = os.path.join(m.out, "demos.iso")
    subprocess.run(["genisoimage", "-quiet", "-R", "-V", "OGLDEMOS", "-o", cd, "-graft-points", *grafts], check=True)
    return cd


def mount_demo_cd(m, v, probes):
    cd = demo_cd(m, v, probes)
    shell(m, "umount /dvd")
    m.change_medium("drive-cd", cd)
    time.sleep(5)
    shell(m, "mkdir -p /demo")
    # Solaris 10 can report "no such device" on the first open after a media change.
    ffbx.check(m, f"for i in 1 2 3; do mount -F hsfs -o ro {v['CD_DEV']} /demo && "
                  "echo demo-mounted && break; sleep 5; done",
               r"^demo-mounted$", "the demo CD")


def glaze(m, v):
    # it links /usr/lib/libdga.so.1, which is in /usr/openwin/lib on Solaris 9
    shell(m, "cd /demo/Glaze; (LD_LIBRARY_PATH=/usr/openwin/lib ./glaze_notexture "
             f"-geometry {GLAZE[0]}x{GLAZE[1]}+0+0 < /dev/null > /tmp/glaze.out 2>&1 &); cd /")
    time.sleep(int(v["DEMO_SECONDS"]))
    png = m.snap("glaze_notexture")["fb_png"]
    try:
        shaded(m, png, GLAZE, "glaze")
    finally:
        shell(m, "cat /tmp/glaze.out; pkill glaze_notexture; sleep 3")


def candle(m, v):
    shell(m, "cd /demo/Candle; (./candle -fs < /dev/null > /tmp/candle.out 2>&1 &); cd /")
    time.sleep(int(v["DEMO_SECONDS"]))
    try:
        ffbx.check(m, "pgrep -x candle && echo candle-up", r"^candle-up$", "the Candle demo")
        png = m.snap("Candle")["fb_png"]
        shaded(m, png, ffbx.x_size(v), "candle")
    finally:
        shell(m, "cat /tmp/candle.out; pkill -x candle; sleep 3")


def probe_compiler(m, v):
    if v["CC_PKGS"]:
        shell(m, f'pkgs=; for p in {v["CC_PKGS"]}; do pkginfo -q "$p" || pkgs="$pkgs $p"; done')
        shell(m, f'test -z "$pkgs" || pkgadd -n -a /tmp/admin -d /dvd/{v["PRODUCT"]} $pkgs', 1800)
    find = ("for c in /usr/sfw/bin/gcc /opt/sfw/bin/gcc /usr/ccs/bin/cc /opt/SUNWspro/bin/cc /usr/bin/cc; "
            'do test -x "$c" && echo "CC=$c" && break; done')
    out, _ = shell(m, find)
    cc = re.search(r"^CC=(/\S+)$", out, re.M)
    if not cc:
        raise AssertionError("GLX_PROBES requires a Solaris C compiler")
    return cc.group(1)


def stencil_probe(m):
    path = os.path.join(m.out, "trace.log")
    start = os.path.getsize(path) if os.path.exists(path) else 0
    event = "ffb_fbc_write"
    enable = m.qmp.cmd("trace-event-get-state", name=event)[0]["state"] == "disabled"
    if enable:
        m.qmp.cmd("trace-event-set-state", name=event, enable=True)
    try:
        out, _ = shell(m, "/tmp/stencil; echo stencil-exit=$?", 120)
    finally:
        if enable:
            m.qmp.cmd("trace-event-set-state", name=event, enable=False)
    regs = {b"0338": "mask", b"033c": "control", b"02cc": "raw_control"}
    for name in regs.values():
        m.metrics[f"stencil_{name}_writes"] = 0
    with open(path, "rb") as trace:
        trace.seek(start)
        for line in trace:
            match = re.search(rb"ffb_fbc_write 0x(0338|033c|02cc) <-", line)
            if match:
                m.metrics[f"stencil_{regs[match.group(1)]}_writes"] += 1
    bits = re.search(r"^STENCIL_BITS=(\d+)$", out, re.M)
    if bits:
        m.metrics["stencil_bits"] = int(bits.group(1))
    if not re.search(r"^STENCIL_PASS$", out, re.M):
        raise AssertionError(f"GLX stencil probe failed\n{out}")


def gears_probe(m):
    from PIL import Image

    shell(m, "/tmp/gears > /tmp/gears.out 2>&1 & true")
    fps_pattern = r"^GEARS_FPS ([\d.]+) \((\d+) frames in ([\d.]+) s\)$"
    out = ffbx.check(m, "for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18; do "
                     "grep -q '^GEARS_FPS' /tmp/gears.out && break; sleep 4; done; cat /tmp/gears.out",
                     fps_pattern, "gears frame rate", 120)
    fps = re.search(fps_pattern, out, re.M)
    m.metrics["gears_fps"] = float(fps.group(1))
    m.metrics["gears_frames"] = int(fps.group(2))
    m.metrics["gears_seconds"] = float(fps.group(3))
    png = m.snap("GLX gears")["fb_png"]
    shaded(m, png, PROBE_SIZE, "gears", least=24)
    pixels = list(Image.open(png).convert("RGB").crop((0, 0, *PROBE_SIZE)).getdata())
    for channel, name in enumerate(("red", "green", "blue")):
        count = sum(p[channel] > 32 and p[channel] > 1.5 * max(p[:channel] + p[channel + 1:]) for p in pixels)
        m.metrics[f"gears_{name}_pixels"] = count
        if count < 300:
            raise AssertionError(f"gears: only {count} {name} pixels")
    shell(m, "pkill -x gears; cat /tmp/gears.out")


def run_probes(m, probes, cc):
    if probes == ["demo"]:
        shell(m, "devfsadm -i audiocs", 300)
        ffbx.check(m, f"CC={cc} sh /demo/probes/demo/build.sh /tmp/tidal && echo compiled",
                   r"^compiled$", "compile Tidal Lock", 600)
        _ffb_demo.play(m)
        return
    for probe in probes:
        ffbx.check(m, f"{cc} -O2 -I/usr/openwin/include -I/usr/openwin/share/include "
                   f"-L/usr/openwin/lib -o /tmp/{probe} /demo/probes/{probe}.c -lGL -lX11 -lm && echo compiled",
                   r"^compiled$", f"compile {probe}", 600)
        if probe == "stencil":
            stencil_probe(m)
        else:
            gears_probe(m)


def run(m, v):
    probes = v["GLX_PROBES"].split()
    if probes == ["demo"]:
        if v.get("AUDIO") != "wav":
            raise ValueError("GLX_PROBES=demo requires AUDIO=wav")
    elif set(probes) - {"stencil", "gears"}:
        raise ValueError("GLX_PROBES accepts stencil and gears, or demo alone")
    if v["DEMO_CANDLE"] == "1" and not v["DEMOS"]:
        raise ValueError("DEMO_CANDLE requires DEMOS")
    login(m, v, int(v["TIMEOUT"]))
    ffbx.add_packages(m, v)
    add_gl(m, v)
    ffbx.attach(m, v)
    ffbx.start_x(m, v)
    if probes != ["demo"]:
        install_check(m, v)
        install_check_shot(m, v)
    if v["DEMOS"] or probes:
        cc = probe_compiler(m, v) if probes else None
        mount_demo_cd(m, v, probes)
        if v["DEMOS"]:
            glaze(m, v)
        if v["DEMO_CANDLE"] == "1":
            candle(m, v)
        if probes:
            run_probes(m, probes, cc)
        shell(m, "umount /demo")
    if v["X"] == "cde":
        ffbx.cde(m, v)
    shell(m, "pkill Xsun; sleep 5")
    power_off(m, v)
    if probes == ["demo"]:
        _ffb_demo.check_sound(m)
