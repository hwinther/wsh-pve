#!/usr/bin/env python3
"""Check SoftGPU's staged media before the ISO is written, and list the written ISO.

    check_media.py --built <work dir> <media dir>
    check_media.py --list <iso>

The first form fails (exit 1) unless:
  - the media's files are exactly those build.sh put there (<media dir>.list): nothing else came along;
  - every name is 8.3 in capitals (Windows 98 reads the disc's ISO 9660 names);
  - no file has the name of a Microsoft redistributable that SoftGPU's own installer bundles or needs
    (DirectX setup and runtime DLLs, the VC6 runtime, OpenGL95, DCOM95, Winsock 2, Internet Explorer
    setup, Windows' DDRAW.DLL, D3D8.DLL, D3D9.DLL, OPENGL32.DLL, GLU32.DLL, MSVCRT.DLL);
  - no Windows program or driver on the media (PE, NE, LE: by its header, whatever its name) is
    anything but a file this build made: its bytes are those of a build output in the work dir
    (outside the media), and its version resource, if any, names no Microsoft company or product
    (Windows' own files carry "Microsoft Corporation"), except where the Wine source it was built
    from says so itself (WineD3D's Direct3D 8 and 9 front ends, for programs that check the version);
  - no cabinet (MSCF) or other archive than the source tarball is on it.

The second form prints every file on the ISO (read with this script's own ISO 9660 reader, no
tools needed) with its size and sha256: CONTENTS.txt. Standard library only.
"""
import fnmatch
import hashlib
import os
import struct
import sys

FORBIDDEN = ["DXSETUP.EXE", "DSETUP*.DLL", "DXDLLREG*", "*.CAB", "DDRAW.DLL", "DDRAW16.DLL", "DDHELP.EXE",
             "D3D8.DLL", "D3D8THK.DLL", "D3D9.DLL", "D3DIM*.DLL", "D3DRM.DLL", "D3DX*.DLL", "DSOUND*.DLL",
             "DINPUT*.DLL", "DPLAY*.DLL", "DMUSIC*.DLL", "OPENGL32.DLL", "GLU32.DLL", "MSVCRT*.DLL",
             "MSVCP*.DLL", "MFC*.DLL", "VC6RED*.EXE", "VCREDIST*", "DCOM95*", "WS2SETUP*", "IE*SETUP*",
             "SIMD95*", "DXDIAG*", "DXMEDIA*", "DXREDIST*", "REDIST"]
MS_MARKS = [s.encode("utf-16-le") for s in ("Microsoft Corporation", "Microsoft(R) Windows", "Microsoft®")]
# Built here, but from Wine sources whose version resource copies Microsoft's company name, so that a
# program checking D3D8.DLL's or D3D9.DLL's version finds what it expects: name -> the resource script
# in the Wine9x source that says so (checked to say it)
WINE_COMPAT_VERSION = {"WINED8.DLL": "wine9x/d3d8/d3d8.rc", "WINED9.DLL": "wine9x/d3d9/d3d9.rc"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def tree(root):
    out = []
    for d, _, files in os.walk(root):
        out += [os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for f in files]
    return sorted(out)


def exe_kind(data):
    """'PE', 'NE', 'LE' for a Windows (or DOS-extended) executable, None otherwise."""
    if data[:2] != b"MZ" or len(data) < 0x40:
        return None
    off = struct.unpack_from("<I", data, 0x3C)[0]
    sig = data[off:off + 2]
    if sig == b"PE" and data[off:off + 4] == b"PE\0\0":
        return "PE"
    if sig in (b"NE", b"LE", b"LX"):
        return sig.decode()
    return "MZ"


def version_info(data):
    """The UTF-16 strings of the version resource (from VS_VERSION_INFO on), or b'' when there is none."""
    key = "VS_VERSION_INFO".encode("utf-16-le")
    at = data.find(key)
    if at < 0:
        key = b"VS_VERSION_INFO"
        at = data.find(key)
    return data[at:at + 4096] if at >= 0 else b""


def built_outputs(work, media):
    """sha256 of every file under work that is not under media or the sources: what this build made."""
    out = set()
    skip = (os.path.abspath(media), os.path.join(os.path.abspath(work), "src"))
    for d, dirs, files in os.walk(work):
        if os.path.abspath(d).startswith(skip):
            dirs[:] = []
            continue
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in files:
            if f.lower().endswith((".exe", ".dll", ".drv", ".vxd")):
                out.add(sha256(os.path.join(d, f)))
    return out


def check(work, media):
    problems = []
    with open(media + ".list", encoding="ascii") as f:
        listed = sorted(line.strip() for line in f if line.strip())
    got = tree(media)
    if len(set(listed)) != len(listed):
        problems.append("a file was staged twice")
    for extra in sorted(set(got) - set(listed)):
        problems.append(f"{extra}: not staged by build.sh")
    for missing in sorted(set(listed) - set(got)):
        problems.append(f"{missing}: staged but gone")
    built = built_outputs(work, media)
    for rel in got:
        path = os.path.join(media, rel)
        name = os.path.basename(rel)
        if any(fnmatch.fnmatchcase(name.upper(), pat) for pat in FORBIDDEN) or \
                any(fnmatch.fnmatchcase(part.upper(), pat) for part in rel.split("/")[:-1] for pat in FORBIDDEN):
            problems.append(f"{rel}: the name of a Microsoft redistributable")
        if not all(part == part.upper() and part and len(part.split(".")[0]) <= 8
                   and len(part.partition(".")[2]) <= 3 and part.count(".") <= 1 for part in rel.split("/")):
            problems.append(f"{rel}: not an 8.3 name in capitals")
        with open(path, "rb") as f:
            data = f.read()
        kind = exe_kind(data)
        if kind:
            if sha256(path) not in built:
                problems.append(f"{rel}: a {kind} executable that this build didn't make")
            vi = version_info(data)
            for mark in MS_MARKS:
                if mark not in vi:
                    continue
                rc = os.path.join(work, WINE_COMPAT_VERSION.get(name, "-"))
                if not (os.path.isfile(rc) and mark.decode("utf-16-le").encode() in open(rc, "rb").read()):
                    problems.append(f"{rel}: its version resource names {mark.decode('utf-16-le')}")
        if data[:4] == b"MSCF":
            problems.append(f"{rel}: a cabinet")
        if data[:2] == b"\x1f\x8b" and not rel.startswith("SOURCE/"):
            problems.append(f"{rel}: an archive outside SOURCE/")
        if data[:4] == b"PK\x03\x04" or data[:6] == b"7z\xbc\xaf\x27\x1c" or data[:4] == b"Rar!":
            problems.append(f"{rel}: an archive")
    exes = sum(1 for rel in got if exe_kind(open(os.path.join(media, rel), "rb").read(4096)))
    return problems, len(got), exes


# --- a minimal ISO 9660 reader (primary volume descriptor, no Rock Ridge needed for 8.3 names) ---------

def iso_files(path):
    """(path, data) of every file on an ISO 9660 image, from the primary volume descriptor."""
    with open(path, "rb") as f:
        img = f.read()
    pvd = img[16 * 2048:17 * 2048]
    if pvd[0:1] != b"\x01" or pvd[1:6] != b"CD001":
        raise ValueError(f"{path}: no ISO 9660 primary volume descriptor")
    root = pvd[156:156 + 34]
    out = []

    def walk(extent, size, prefix):
        data = img[extent * 2048:extent * 2048 + size]
        i = 0
        while i < len(data):
            n = data[i]
            if n == 0:  # records don't cross a sector: go to the next one
                i = (i // 2048 + 1) * 2048
                continue
            rec = data[i:i + n]
            ext, sz, flags, nlen = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0], rec[25], rec[32]
            ident = rec[33:33 + nlen]
            i += n
            if ident in (b"\0", b"\1"):
                continue
            name = ident.decode("ascii").split(";")[0].rstrip(".")
            if flags & 2:
                walk(ext, sz, prefix + name + "/")
            else:
                out.append((prefix + name, img[ext * 2048:ext * 2048 + sz]))

    walk(struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0], "")
    return sorted(out)


def list_iso(iso):
    print(f"{os.path.basename(iso)} ({os.path.getsize(iso)} bytes, sha256 {sha256(iso)})")
    files = iso_files(iso)
    for rel, data in files:
        print(f"  {rel.replace('/', chr(92)):<26} {len(data):>9}  {hashlib.sha256(data).hexdigest()}")
    print(f"  {len(files)} files, {sum(len(d) for _, d in files)} bytes")


def main(argv):
    if len(argv) == 2 and argv[0] == "--list":
        list_iso(argv[1])
        return 0
    if len(argv) != 3 or argv[0] != "--built":
        print(__doc__.strip(), file=sys.stderr)
        return 2
    problems, files, exes = check(argv[1], argv[2])
    for p in problems:
        print(f"check_media: {p}", file=sys.stderr)
    if problems:
        return 1
    print(f"check_media: {files} files, only staged ones; {exes} executables, each one this build made, none "
          "naming Microsoft in its version resource; no Microsoft redistributable by name, no cabinet")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
