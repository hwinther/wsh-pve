#!/usr/bin/env python3
"""Make an SVR4 package datastream (what `pkgadd -d FILE` takes) from a directory, without Solaris's
pkgmk and pkgtrans: for the native GCC on the wsh-sol-apps CD (README.md, "Packages for the CD").

  mkpkg.py --pkg WSHg75s7 --name "GCC 7.5.0 ..." --version 7.5.0 [--basedir /usr/local]
           ROOT OUT

ROOT is what goes to BASEDIR: ROOT/gcc-7.5.0/bin/gcc becomes /usr/local/gcc-7.5.0/bin/gcc. Everything
is owned by bin:bin. Hard links become relative symbolic links. The same ROOT (contents, modes and
times) gives the same bytes.

The format, as pkgtrans -s of Solaris 2.6 writes it: a text header, then for the package one cpio archive (SVR4 ASCII
header, `cpio -c`) with <pkg>/pkginfo and <pkg>/pkgmap, then one with pkginfo, pkgmap and
reloc/..., each padded to 512 bytes. Symbolic links are in pkgmap only.
"""
import argparse
import os
import re
import stat

BLOCK = 512


def pad(data, n):
    return data + b"\0" * (-len(data) % n)


def checksum(data):
    """pkgmap's checksum: System V `sum` (the sum of the bytes, its carries folded into 16 bits)."""
    s = sum(data)
    s = (s & 0xFFFF) + ((s & 0xFFFFFFFF) >> 16)
    return (s & 0xFFFF) + (s >> 16)


def cpio_entry(ino, name, mode, mtime, data=b""):
    raw = name.encode("ascii") + b"\0"
    head = b"070701" + b"".join(b"%08x" % n for n in (
        ino, mode, 0, 0, 1, mtime, len(data), 0, 0, 0, 0, len(raw), 0))
    return pad(head + raw, 4) + pad(data, 4)


def cpio(entries):
    """An archive of (name, mode, mtime, data) entries, padded to a block."""
    out = [cpio_entry(i, *e) for i, e in enumerate(entries, 1)]
    out.append(cpio_entry(0, "TRAILER!!!", 0, 0))
    return pad(b"".join(out), BLOCK)


def scan(root):
    """(path, kind, stat, link target or None) of everything below root, sorted; kind d, f or s. A second
    name of a file already seen is a symbolic link to the first."""
    rows, seen = [], {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            full = os.path.join(d, n)
            rows.append((os.path.relpath(full, root), full, os.lstat(full)))
    out = []
    for rel, full, st in sorted(rows):
        if not re.fullmatch(r"[!-<>-~]+", rel):  # pkgmap: fields apart by blanks, path=target
            raise ValueError(f"a name pkgmap can't hold: {rel!r}")
        if stat.S_ISLNK(st.st_mode):
            out.append((rel, "s", st, os.readlink(full)))
        elif stat.S_ISDIR(st.st_mode):
            out.append((rel, "d", st, None))
        elif not stat.S_ISREG(st.st_mode):
            raise ValueError(f"not a file, directory or link: {rel}")
        elif st.st_nlink > 1 and (st.st_dev, st.st_ino) in seen:
            out.append((rel, "s", st, os.path.relpath(seen[st.st_dev, st.st_ino], os.path.dirname(rel) or ".")))
        else:
            seen[st.st_dev, st.st_ino] = rel
            out.append((rel, "f", st, None))
    return out


def datastream(root, pkg, name, version, basedir="/usr/local", category="application",
               vendor="GNU (built in the wsh-pve lab)"):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9+-]{0,8}", pkg):
        raise ValueError(f"{pkg}: a package abbreviation is a letter and up to 8 letters, digits, + or -")
    rows = scan(root)
    when = max((int(st.st_mtime) for _, _, st, _ in rows), default=0)
    info = "".join(f"{k}={v}\n" for k, v in (
        ("PKG", pkg), ("NAME", name), ("ARCH", "sparc"), ("VERSION", version), ("CATEGORY", category), ("VENDOR", vendor),
        ("PSTAMP", f"{pkg}-{version}"), ("BASEDIR", basedir), ("CLASSES", "none"))).encode("ascii")
    lines, content = [], [("reloc", stat.S_IFDIR | 0o755, when, b"")]
    for rel, kind, st, target in rows:
        if kind == "s":
            lines.append(f"1 s none {rel}={target}")
            continue
        mode, mtime = stat.S_IMODE(st.st_mode), int(st.st_mtime)
        if kind == "d":
            lines.append(f"1 d none {rel} {mode:04o} bin bin")
            content.append((f"reloc/{rel}", stat.S_IFDIR | 0o755, mtime, b""))
            continue
        with open(os.path.join(root, rel), "rb") as f:
            data = f.read()
        lines.append(f"1 f none {rel} {mode:04o} bin bin {len(data)} {checksum(data)} {mtime}")
        content.append((f"reloc/{rel}", stat.S_IFREG | 0o644, mtime, data))
    lines.append(f"1 i pkginfo {len(info)} {checksum(info)} {when}")
    blocks = sum((len(data) + BLOCK - 1) // BLOCK for *_, data in content) + len(content)
    pkgmap = "\n".join([f": 1 {blocks}", *lines, ""]).encode("ascii")
    meta = [("pkginfo", stat.S_IFREG | 0o644, when, info), ("pkgmap", stat.S_IFREG | 0o644, when, pkgmap)]
    header = f"# PaCkAgE DaTaStReAm\n{pkg} 1 {blocks}\n# end of header\n".encode("ascii")
    return pad(header, BLOCK) + cpio([(f"{pkg}/{n}", *rest) for n, *rest in meta]) + cpio(meta + content)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--pkg", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--basedir", default="/usr/local")
    p.add_argument("root")
    p.add_argument("out")
    a = p.parse_args()
    data = datastream(a.root, a.pkg, a.name, a.version, a.basedir)
    with open(a.out, "wb") as f:
        f.write(data)
    print(f"{a.out}: {a.pkg}, {len(data)} bytes")


if __name__ == "__main__":
    main()
