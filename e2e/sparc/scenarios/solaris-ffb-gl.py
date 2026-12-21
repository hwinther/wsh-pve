"""Sun OpenGL for Solaris on the Creator3D (VGA=ffb, Sun's OpenBoot 3.31 on the Ultra 5/10): boots an
installed Solaris 9 disk with the Solaris 9 DVD as the CD-ROM, adds the FFB driver packages and Sun
OpenGL 1.2.2 from the DVD (its Creator pipeline, SUNWffbgl), starts Xsun on /dev/fbs/ffb0, runs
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
  DEMO_SECONDS  seconds glaze_notexture runs before the screenshot  (60)
  OIC_BUFFERS   expected OpenGL buffer path, hardware or software  (trace check skipped)

and those of solaris-ffb-x.py (PRODUCT, PKGS, CD_DEV).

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

from _sparc64 import login, power_off, shell

ffbx = importlib.import_module("solaris-ffb-x")

DEFAULTS = {**ffbx.DEFAULTS, "X": "", "GL_PRODUCT": "SW_Supp_CD/OpenGL_1.2.2/Product",
            "GL_PKGS": "SUNWglh SUNWglrt SUNWglrtu SUNWglrtx SUNWglsr SUNWglsrz SUNWglsrx SUNWffbgl SUNWffbgx",
            "OIC_SECONDS": "90", "OIC_BUFFERS": "", "DEMOS": "", "DEMO_SECONDS": "60"}
OIC = (640, 426)     # ogl_install_check's window at 0,0
GLAZE = (500, 500)   # glaze_notexture's window at 0,0 (-geometry)


def qemu_args(v, out):
    args = ffbx.qemu_args(v, out)
    if v["OIC_BUFFERS"] and not v.get("TRACE"):
        args += ["-trace", "ffb_exp_read", "-D", os.path.join(out, "trace.log")]
    return args


def add_gl(m, v):
    ffbx.check(m, f"ls /dvd/{v['GL_PRODUCT']} | grep -c SUNWffbgl", r"^\s*[1-9]", "Sun OpenGL on the DVD")
    t0 = time.time()
    shell(m, f"pkgadd -n -a /tmp/admin -d /dvd/{v['GL_PRODUCT']} {v['GL_PKGS']}", 1800)
    m.metrics["gl_pkgadd_s"] = round(time.time() - t0, 1)
    n = len(v["GL_PKGS"].split())
    ffbx.check(m, f"pkginfo {v['GL_PKGS']} | wc -l", rf"^\s*{n}\s*$", "pkginfo of the OpenGL packages")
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
    m.metrics["oic_double"] = bool(re.search(r"Double Buffering in use", out))
    m.metrics["oic_depth_bits"] = int(depth.group(1)) if depth else 0
    m.metrics["oic_direct"] = bool(re.search(r"Context is direct", out))
    m.metrics["oic_renderer"] = renderer.group(1).strip() if renderer else ""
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


def demo_cd(m, v):
    """The demos on a CD of their own: Glaze/ at its root."""
    tree = os.path.join(m.out, "demos-cd")
    glaze = os.path.join(v["DEMOS"], "Glaze")
    if not os.path.isfile(os.path.join(glaze, "glaze_notexture")):
        raise AssertionError(f"DEMOS: no Glaze/glaze_notexture in {v['DEMOS']}")
    cd = os.path.join(m.out, "demos.iso")
    subprocess.run(["genisoimage", "-quiet", "-R", "-V", "OGLDEMOS", "-o", cd, "-graft-points",
                    f"Glaze={glaze}"], check=True)
    return cd


def glaze(m, v):
    cd = demo_cd(m, v)
    shell(m, "umount /dvd")
    m.change_medium("drive-cd", cd)
    time.sleep(5)
    shell(m, "mkdir -p /demo")
    ffbx.check(m, f"mount -F hsfs -o ro {v['CD_DEV']} /demo && ls /demo/Glaze | grep -c glaze_notexture",
               r"^\s*1", "the demo CD")
    # it links /usr/lib/libdga.so.1, which is in /usr/openwin/lib on Solaris 9
    shell(m, "cd /demo/Glaze; (LD_LIBRARY_PATH=/usr/openwin/lib ./glaze_notexture "
             f"-geometry {GLAZE[0]}x{GLAZE[1]}+0+0 < /dev/null > /tmp/glaze.out 2>&1 &); cd /")
    time.sleep(int(v["DEMO_SECONDS"]))
    png = m.snap("glaze_notexture")["fb_png"]
    shaded(m, png, GLAZE, "glaze")
    shell(m, "pkill glaze_notexture; sleep 3; umount /demo")


def run(m, v):
    login(m, v, int(v["TIMEOUT"]))
    ffbx.add_packages(m, v)
    add_gl(m, v)
    ffbx.attach(m, v)
    ffbx.start_x(m, v)
    install_check(m, v)
    install_check_shot(m, v)
    if v["DEMOS"]:
        glaze(m, v)
    shell(m, "pkill Xsun; sleep 5")
    power_off(m, v)
