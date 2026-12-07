"""SoftGPU for the Windows 98 tests (win98_test.py --softgpu): the media's pin, its files, the
install run and the check that Direct3D and OpenGL went through qemu-3dfx.

The media is ours: retro-drivers/softgpu builds JHRobotics' VMDisp9x, VMHAL9x and Wine9x (WineD3D)
from source into softgpu-qemu3dfx-<n>.iso with only those files, their licences and sources, and
SGINST.EXE, which installs them on the std VGA without SoftGPU's own (GUI) installer. The owner
uploads the ISO to the `media` release by hand; until then the workflow skips the softgpu tests.
Standard library only.
"""
import hashlib
import os
import re
import struct

# The media the tests use: name, sha256 (retro-drivers/softgpu/upstream.env's MEDIA_VERSION and the
# build's SHA256SUMS; a bump moves both)
SOFTGPU_MEDIA = {
    "name": "softgpu-qemu3dfx-1.iso",
    "sha256": "3afc989a446f7d541aeb38892dc3efa2431cfe515e2394463121fdaeaef5551a",
    "url": "https://github.com/hwinther/wsh-pve/releases/download/media/softgpu-qemu3dfx-1.iso",
}

# Where the media's DRIVER directory and the SoftGPU test programs go on C:. The programs run there
# (w3drun runs a program in a subdirectory in that directory), so Windows' own OPENGL32.DLL is the
# one they and WineD3D load, not qemu-3dfx's wrapper in C:\WIN3DFX.
GUEST_DIR = "WIN3DFX/SG"
INSTALL_ARGS = "/Q /MODE:32,640,480"
# The files SGINST.EXE needs in WINDOWS\SYSTEM: qemu-3dfx's ICD and its memory-map VxD, from the
# qemu-3dfx-drivers release of the binary's revision (they must match it)
SYSTEM_FILES = ("qmfxgl32.dll", "fxmemmap.vxd")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def iso_files(img):
    """(path, data) of every file of an ISO 9660 image (bytes), from its primary volume descriptor."""
    pvd = img[16 * 2048:17 * 2048]
    if pvd[0:1] != b"\x01" or pvd[1:6] != b"CD001":
        raise ValueError("no ISO 9660 primary volume descriptor")
    out = []

    def walk(extent, size, prefix, depth=0):
        if depth > 8:
            raise ValueError("ISO 9660 directories nested too deep")
        data = img[extent * 2048:extent * 2048 + size]
        i = 0
        while i < len(data):
            n = data[i]
            if n == 0:
                i = (i // 2048 + 1) * 2048
                continue
            rec = data[i:i + n]
            ext, sz, flags, nlen = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0], rec[25], rec[32]
            ident = rec[33:33 + nlen]
            i += n
            if ident in (b"\0", b"\1"):
                continue
            name = ident.decode("ascii").split(";")[0].rstrip(".")
            if not re.fullmatch(r"[A-Z0-9_]{1,8}(\.[A-Z0-9_]{0,3})?", name):
                raise ValueError(f"unexpected name on the media: {name!r}")
            if flags & 2:
                walk(ext, sz, prefix + name + "/", depth + 1)
            else:
                out.append((prefix + name, img[ext * 2048:ext * 2048 + sz]))

    root = pvd[156:156 + 34]
    walk(struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0], "")
    return sorted(out)


def unpack_media(src, dest, expect_sha256=None):
    """The media's DRIVER directory (from the ISO or an unpacked directory) into dest; returns the
    file names. With expect_sha256 the ISO must have that sha256."""
    os.makedirs(dest, exist_ok=True)
    names = []
    if os.path.isdir(src):
        top = os.path.join(src, "DRIVER") if os.path.isdir(os.path.join(src, "DRIVER")) else src
        for f in sorted(os.listdir(top)):
            with open(os.path.join(top, f), "rb") as s, open(os.path.join(dest, f.upper()), "wb") as d:
                d.write(s.read())
            names.append(f.upper())
    else:
        if expect_sha256 and sha256_file(src) != expect_sha256:
            raise ValueError(f"{src}: sha256 {sha256_file(src)}, not the pinned {expect_sha256}")
        with open(src, "rb") as f:
            img = f.read()
        for path, data in iso_files(img):
            if path.startswith("DRIVER/") and path.count("/") == 1:
                with open(os.path.join(dest, path[7:]), "wb") as d:
                    d.write(data)
                names.append(path[7:])
    for need in ("SGINST.EXE", "INSTALL.TXT", "VMDISP9X.INF"):
        if need not in names:
            raise ValueError(f"the SoftGPU media has no DRIVER\\{need}")
    return names


def install_run_list(delay, timeout):
    """RUN.TXT of the install boot: SGINST.EXE, then Windows powers off (the display driver loads on
    the next boot)."""
    return "\r\n".join([f"delay {delay}", f"run {timeout} SG\\SGINST.EXE {INSTALL_ARGS}", "shutdown"]) + "\r\n"


EXIT_RE = re.compile(r"^EXIT SG\\SGINST\.EXE (\S+) (\d+)")


def install_status(w3drun_lines):
    """SGINST.EXE's exit status from w3drun's lines ("EXIT SG\\SGINST.EXE <status> <ms>"): an int, or
    None when it didn't exit (timeout or no run)."""
    for text in w3drun_lines:
        m = EXIT_RE.match(text)
        if m:
            return int(m.group(1)) if m.group(1).isdigit() else -1
    return None


def passthrough_check(offscreen, tests_run):
    """Whether the SoftGPU tests' frames went through qemu-3dfx's Mesa pass-through: QEMU reports each
    offscreen OpenGL window it closes (mesapt), so a test that drew through Windows' OPENGL32.DLL and
    qmfxgl32.dll leaves one with its swaps; a software renderer in the guest (Windows' GDI Generic, a
    WineD3D without OpenGL) leaves none. Returns (ok, text)."""
    mesa = [o for o in offscreen if o["device"] == "mesapt" and o["swaps"] >= 2]
    ok = len(mesa) >= tests_run
    swaps = sum(o["swaps"] for o in mesa)
    what = "test" if tests_run == 1 else f"{tests_run} SoftGPU tests"
    return ok, (f"{len(mesa)} qemu-3dfx Mesa windows with swaps for {what}, {swaps} swaps in all"
                + ("" if ok else ": drew without swapping through the pass-through"))
