#!/usr/bin/env python3
"""MS-DOS 4.00 built from Microsoft's open-source release (github.com/microsoft/MS-DOS, MIT licence),
and the install floppy of the `msdos400` target made from what the build produces.

    msdos4.py build --source MS-DOS-2d04cacc.tar.gz --freedos FD14-FloppyEdition/144m --out DIR
    msdos4.py floppy --binaries DIR --out msdos400-disk1.img
    msdos4.py tree --source MS-DOS-2d04cacc.tar.gz --out DIR      (the repaired source, to read)

The source is the archive of one commit (SOURCE: its URL, size and sha256), the only one that
Microsoft published with the 4.0 tree. Its v4.0/src tree went through a conversion to UTF-8 before it
was published: 23 files had their CP437 bytes (box drawing, mostly in comments) decoded as UTF-8, and
every byte that wasn't valid UTF-8 became U+FFFD. `source_tree` undoes that: characters that did
decode are encoded back (their bytes are the original ones), the lost bytes in strings that the
programs use are put back from their context (REPAIRS: box frames whose width the panel equates
check, the frame characters of SELECT's panels, two character ranges, SELECT's pointer), and the
remaining lost bytes, which are all in comments, become "?". It also turns the archive's LF line ends
back into DOS's CRLF (git stored the text files with LF).

`build` puts the tree on a FAT16 disk (mtools) and boots FreeDOS 1.4's boot floppy (x86BOOT.img
from the Floppy Edition, free software) in QEMU with an FDAUTO.BAT that runs Microsoft's build
(`NMAKE` in SRC with the environment of SETENV.BAT, the include and library directories where the
release keeps them), copies the results with the release's CPY.BAT, reports on COM1 and powers off.
The guest's clock is fixed (`-rtc base=`), so two builds give the same bytes. `floppy` writes the
bootable 1.44 MB install disk: MS-DOS 4.00's boot sector from the build (MSBOOT.BIN with a 1.44 MB
BPB), IO.SYS and MSDOS.SYS first, COMMAND.COM and the programs FLOPPY_FILES lists, Microsoft's
LICENSE and a README; fixed dates, serial and order, so the same binaries give the same image.

Status (work in progress): the repair and the floppy writer are done and tested; the build does not
finish yet. MESSAGES, MAPPER, BOOT, BIOS and DOS (IO.SYS, MSDOS.SYS) build, but the release's MASM fails
on some sources when NMAKE starts it ("End of file encountered on input file", a null pointer
assignment, a hang: DOS\\MACRO2.ASM, DOS\\MKNODE.ASM, CMD\\DISKCOPY\\DCOPYSM.ASM), under FreeDOS and MS-DOS
6.22 alike, while the same files assemble when COMMAND.COM starts MASM with 500-552K free (485K: errors,
573K: a hang). BUILD_STEP's `NMAKE -n` batch files avoid it where NMAKE can list a directory's commands
in advance, which the directories with generated message includes (*.CL?) don't allow. The roadmap has
the next steps; there is no `msdos400` target until the build passes.

Runs where QEMU (qemu-system-i386, TCG) and mtools are: the lab image (e2e/sparc/Dockerfile) or a
PVE node with wsh-lab. Nothing of Microsoft's is in this repository: the source is downloaded by the
user (or CI) and checked by its sha256; the MIT licence allows publishing the floppy, with the
licence on it.
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time

# The commit (2024-04-25, "MZ is back!", the HEAD of main since then) and its archive from GitHub.
COMMIT = "2d04cacc5322951f187bb17e017c12920ac8ebe2"
SOURCE = {"name": f"MS-DOS-{COMMIT[:8]}.tar.gz",
          "url": f"https://codeload.github.com/microsoft/MS-DOS/tar.gz/{COMMIT}",
          "size": 123130683, "sha256": "a366c2528f1e3d33c85218bf02fb48cd8dd461ec36f36ca0917571c9e4231f96"}
PREFIX = f"MS-DOS-{COMMIT}/v4.0/"

# The files that went through the UTF-8 conversion (U+FFFD in place of the bytes that weren't UTF-8),
# relative to v4.0/src, with the sha256 of each as published: source_tree refuses another file.
DAMAGED = {
    "DEV/DISPLAY/INT10COM.INC", "MAPPER/GETMSG.ASM", "SELECT/COLORS.ASM", "SELECT/DATA.MAC", "SELECT/INPUT.ASM",
    "SELECT/PANELS.ASM", "SELECT/ROUTINES.ASM", "SELECT/SCROLL.ASM", "SELECT/SELECT0.ASM", "SELECT/SELECT1.ASM",
    "SELECT/SELECT2.ASM", "SELECT/SELECT2A.ASM", "SELECT/SELECT3.ASM", "SELECT/SELECT4.ASM", "SELECT/SELECT5.ASM",
    "SELECT/SELECT5A.ASM", "SELECT/SELECT6.ASM", "SELECT/SELECT7.ASM", "SELECT/SELECT9.ASM", "SELECT/USA.INF",
}
L = "\ufffd"  # a lost byte
# CP437 frame characters
TL, TR, BL, BR, H, V, LT, RT = b"\xda", b"\xbf", b"\xc0", b"\xd9", b"\xc4", b"\xb3", b"\xc3", b"\xb4"

# REPAIRS: (file, regex on the decoded line, function(match) -> bytes for the match, how many lines).
# A frame in USA.INF: the top line's last two bytes (C4 BF, "─┐") and the divider's (C4 B4, "─┤") were
# valid UTF-8 and came through as U+013F and U+0134; every other byte of the frame is one U+FFFD, and the
# widths agree with the side lines' (PANELnn_L divides by the width, so a wrong count fails to assemble).
REPAIRS = [
    # SELECT's eight "logical border characters" (CASTRUC.INC PCB_BORDER): top left, top, top right
    # came through as U+FFFD U+013F; the other five in the frame's order around (right, bottom right,
    # bottom, bottom left, left)
    ("SELECT/PANELS.ASM", f"'{L}\u013f{L}{L}{L}{L}{L}'", lambda m: b"'" + TL + H + TR + V + BR + H + BL + V + b"'", 103),
    ("SELECT/DATA.MAC", f"'{L}\u013f{L}{L}{L}{L}{L}'", lambda m: b"'" + TL + H + TR + V + BR + H + BL + V + b"'", 1),
    ("SELECT/DATA.MAC", f"\\({L}\u013f{L}{L}{L}{L}{L}\\)", lambda m: b"(" + TL + H + TR + V + BR + H + BL + V + b")", 2),
    ("SELECT/USA.INF", f"'{L}({L}+)\u013f'", lambda m: b"'" + TL + H * len(m[1]) + H + TR + b"'", 2),
    ("SELECT/USA.INF", f"'{L}({L}+)\u0134'", lambda m: b"'" + LT + H * len(m[1]) + H + RT + b"'", 2),
    ("SELECT/USA.INF", f"'{L}( +){L}'", lambda m: b"'" + V + m[1].encode() + V + b"'", 16),
    ("SELECT/USA.INF", f"DB   '{L}({L}+){L}'", lambda m: b"DB   '" + BL + H * len(m[1]) + BR + b"'", 2),
    # PANEL37: a line across the screen (80 bytes, "DO NOT TRANSLATE OR CHANGE")
    ("SELECT/USA.INF", f"DB '({L}{{80}})'", lambda m: b"DB '" + H * 80 + b"'", 1),
    # PANEL38: "Press Enter (◄─┘)": 11 (kept), then C4 D9
    ("SELECT/USA.INF", f"\\(\x11{L}{L}\\)", lambda m: b"(\x11" + H + BR + b")", 1),
    # the characters allowed in a path, an APPEND list, a prompt and a field: 0x80 to 0xFF
    ("SELECT/INPUT.ASM", f",{L}-{L},", lambda m: b",\x80-\xff,", 3),
    ("SELECT/INPUT.ASM", f"', -{L},'", lambda m: b"', -\xff,'", 1),
    # the selection pointer of SELECT's scroll lists: one byte; » (AF) is a guess
    ("SELECT/SCROLL.ASM", f"DB   '{L}'", lambda m: b"DB   '\xaf'", 1),
    # an assembly-time message (%OUT), framed like its neighbours' in DEV/DISPLAY: « and »
    ("DEV/DISPLAY/INT10COM.INC", f"{L}INT10COM.INC{L}", lambda m: b"\xaeINT10COM.INC\xaf", 1),
]

# Files that are binary (never get CRLF): any file with a NUL byte, and these extensions.
BINARY_EXT = {".EXE", ".COM", ".OBJ", ".LIB", ".SYS", ".CPI", ".BIN"}


def _comment_start(line):
    """Where an assembler comment starts in `line` (a ';' outside quotes), or None."""
    quote = None
    for i, c in enumerate(line):
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == ";":
            return i
    return None


def repair(name, data):
    """The bytes of a DAMAGED file as near to the original as can be told (module docstring)."""
    text = data.decode("utf-8")
    lines = text.split("\n")
    out = []
    counts = {}
    rules = [(i, r) for i, r in enumerate(REPAIRS) if r[0] == name]
    for line in lines:
        b = bytearray()
        pos = 0
        spans = []
        for i, (_, pattern, fn, _) in rules:
            for m in re.finditer(pattern, line):
                if any(s < m.end() and m.start() < e for s, e, _ in spans):
                    continue
                spans.append((m.start(), m.end(), fn(m)))
                counts[i] = counts.get(i, 0) + 1
        comment = _comment_start(line)
        for s, e, rep in sorted(spans):
            b += _encode_rest(line[pos:s], pos, comment, name)
            b += rep
            pos = e
        b += _encode_rest(line[pos:], pos, comment, name)
        out.append(bytes(b))
    for i, (_, pattern, _, n) in rules:
        if counts.get(i, 0) != n:
            raise ValueError(f"{name}: {pattern!r} matched {counts.get(i, 0)} lines, expected {n}")
    return b"\n".join(out)


def _encode_rest(s, offset, comment, name):
    """Characters outside REPAIRS: a lost byte in a comment becomes "?", one outside a comment is an
    error (REPAIRS must cover it); any other character is encoded back to the UTF-8 bytes it came from."""
    b = bytearray()
    for i, c in enumerate(s):
        if c == L:
            if comment is None or offset + i < comment:
                raise ValueError(f"{name}: a lost byte outside a comment: {s!r}")
            b += b"?"
        else:
            b += c.encode("utf-8")
    return bytes(b)


def crlf(data):
    return re.sub(rb"(?<!\r)\n", b"\r\n", data)


def source_tree(tarball):
    """{path under v4.0 (src/..., LICENSE): bytes} from the archive's bytes, repaired and with CRLF."""
    if hashlib.sha256(tarball).hexdigest() != SOURCE["sha256"]:
        raise ValueError(f"the source archive isn't the tested one (sha256 {SOURCE['sha256']})")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tar:
        for member in tar:
            if member.isfile() and member.name.startswith(PREFIX):
                files[member.name[len(PREFIX):]] = tar.extractfile(member).read()
    damaged = {p[4:] for p, d in files.items() if p.startswith("src/") and b"\xef\xbf\xbd" in d}
    if damaged != DAMAGED:
        raise ValueError(f"damaged files {sorted(damaged ^ DAMAGED)} differ from the known ones")
    out = {}
    for path, data in files.items():
        if path[4:] in DAMAGED:
            data = repair(path[4:], data)
        if b"\x00" not in data and os.path.splitext(path)[1].upper() not in BINARY_EXT:
            data = crlf(data)
        out[path] = data
    return out


# --- the build ------------------------------------------------------------------------------------

def make_steps(tree, d=""):
    """The directories (under src, DOS style) to run NMAKE in, in the release's order: a MAKEFILE whose
    `all` rule is only `cd <dir>` and `$(make)` (the root's, CMD's, DEV's, MEMM's) is followed into
    those directories instead of being run, so that no NMAKE runs under another one. Each nested NMAKE
    takes 47K, and the release's MASM needs most of what is left: with less than ~496K it stops early
    on the big DOS sources ("End of file encountered", a line misread as an include), with ~570K it
    can hang."""
    text = tree[f"src/{d}{'/' if d else ''}MAKEFILE"].decode("ascii").replace("\r", "")
    m = re.search(r"(?m)^all:[^\n]*\n((?:[ \t]+\S[^\n]*\n|[ \t]*\n)*)", text)
    cmds = [x.strip() for x in m.group(1).splitlines() if x.strip()] if m else []
    if cmds and cmds[-1].lower() == "cd ..":
        cmds = cmds[:-1]  # back where it started
    if not cmds or len(cmds) % 2 or any(not (c.lower().startswith("cd ") and n == "$(make)")
                                        for c, n in zip(cmds[::2], cmds[1::2])):
        return [d]
    steps, cur = [], d.split("/") if d else []
    for c in cmds[::2]:
        for part in c[3:].strip().replace("\\", "/").split("/"):
            cur = cur[:-1] if part == ".." else cur + [part.upper()]
        if cur != (d.split("/") if d else []):
            steps += make_steps(tree, "/".join(cur))
    return steps


# FDAUTO.BAT of the build floppy ({d}: the build disk's drive, {dos}: the DOS directory for PATH): the
# environment of SETENV.BAT with the release's include and library directories (TOOLS\BLD\INC and LIB;
# SETENV.BAT names TOOLS\INC and LIB, which aren't in the tree), NMAKE in each of make_steps (the
# console on COM1 with CTTY: the serial log is the build log), CPY.BAT from SRC into OUT, and the
# report on COM1 (the build stops at the first NMAKE that fails).
BUILD_HEAD = r"""@ECHO OFF
{d}:
CD \SRC
SET CL=
SET LINK=
SET MASM=
SET COUNTRY=usa-ms
SET BAKROOT={d}:
SET LIB={d}:\SRC\TOOLS\BLD\LIB
SET INIT={d}:\SRC\TOOLS
SET INCLUDE={d}:\SRC\TOOLS\BLD\INC
SET PATH={d}:\SRC\TOOLS;{dos}
PROMPT $P$G
MEM>{d}:\MEM.LOG
CTTY COM1
ECHO WSHBUILD start
"""
# One directory: first its message includes (the targets made from a .skl file: BUILDMSG and NOSRVBLD
# write the *.CL? files beside the target, which NMAKE can't know of in advance), then `NMAKE -n` writes
# the rest of its commands into STEP.BAT, which runs them with ECHO ON (each command in the log after
# its directory, for build() to find the one that failed). The programs themselves run from the batch
# file: started by NMAKE, MASM and NOSRVBLD fail more often (see build()). A directory that `-n` still
# can't list runs NMAKE itself.
BUILD_MSG = r"""CD \SRC\{dir}
IF EXIST {target} GOTO MSG{n}
ECHO @ECHO ON>{d}:\STEP.BAT
NMAKE -n {target} >>{d}:\STEP.BAT
IF ERRORLEVEL 1 GOTO MSG{n}
CALL {d}:\STEP.BAT
:MSG{n}
"""
BUILD_STEP = r"""CD \SRC\{dir}
ECHO @ECHO ON>{d}:\STEP.BAT
NMAKE -n >>{d}:\STEP.BAT
IF ERRORLEVEL 1 GOTO REAL{n}
CALL {d}:\STEP.BAT
GOTO NEXT{n}
:REAL{n}
CD \SRC\{dir}
NMAKE
IF ERRORLEVEL 1 GOTO FAILED
:NEXT{n}
"""
BUILD_TAIL = r"""CD \SRC
IF NOT EXIST BIOS\IO.SYS GOTO FAILED
IF NOT EXIST DOS\MSDOS.SYS GOTO FAILED
MD {d}:\OUT
CALL CPY.BAT {d}:\OUT
ECHO WSHBUILD ok
GOTO END
:FAILED
ECHO WSHBUILD failed
:END
"""


# What a failed command leaves in the build log (MASM, LINK, CL, NMAKE, the C run-time)
# (U1073, "don't know how to make", is `NMAKE -n` on a directory it can't list: expected)
BUILD_ERRORS = (r"End of file encountered|Unresolved externals|\berror [ACL]\d{4}|fatal error U(?!1073)\d{4}"
                r"|run-time error R6\d{3}|Out of memory|Bad command or file ?name")  # COMMAND.COM, FreeCOM


def message_targets(tree, d):
    """The targets in directory `d`'s MAKEFILE that are made from a .skl file (message includes)."""
    text = tree[f"src/{d}/MAKEFILE"].decode("ascii").replace("\r", "")
    text = re.sub(r"\\\n", " ", text)  # continued lines
    out = []
    for m in re.finditer(r"(?m)^([A-Za-z0-9_$().\\-]+)\s*:([^\n]*)", text):
        if m.group(1).lower().endswith((".ctl", ".cl1")) and re.search(r"\.skl\b", m.group(2), re.I):
            out.append(m.group(1))
    return out


def build_bat(tree, d, dos, end=""):
    body = ""
    for n, s in enumerate(make_steps(tree)):
        dirname = s.replace("/", "\\")
        for i, target in enumerate(message_targets(tree, s)):
            body += BUILD_MSG.format(dir=dirname, target=target, d=d, n=f"{n}_{i}")
        body += BUILD_STEP.format(dir=dirname, d=d, n=n)
    return BUILD_HEAD.format(d=d, dos=dos) + body + BUILD_TAIL.format(d=d) + end


# FDCONFIG.SYS: HimemX (from FreeDOS's package disks; the boot floppy has no XMS driver), so that
# FreeCOM swaps itself out to XMS: with the 493K that FreeDOS leaves without XMS, MASM runs out of memory
# on IFSFUNC. The kernel stays low (no DOS=HIGH): with it in the HMA programs load in the first 64K, and
# the release's EXEPACKed NMAKE stops with "Packed file is corrupt". FILES=60 for the system's file
# table (each process still has its own 20 handles; NMAKE leaves its children the same 15 free that
# COMMAND.COM does, measured). /METHOD:FAST: A20 through port 92 (HimemX otherwise picks "always on").
BUILD_CONFIG = r"""DEVICE=A:\HIMEMX.EXE /METHOD:FAST
FILES=60
BUFFERS={buffers}
LASTDRIVE=E
SHELL=A:\FREEDOS\BIN\COMMAND.COM A:\FREEDOS\BIN /E:1024 /P=A:\FDAUTO.BAT
"""
# The FreeDOS 1.4 Floppy Edition's images the build uses: the boot floppy and the six package disks
# (for HIMEMX.EXE); their sha256 are targets_dos.MEDIA's (freedos14-*.img).
FREEDOS_IMAGES = ["x86BOOT.img"] + [f"x86DSK{n:02d}.img" for n in range(1, 7)]
DISK_MB = 128
# The guest's clock during the build: the date of the 4.00 release's files
RTC_BASE = "1988-08-01T12:00:00"
# the source files' date on the build disk: 1988-06-01 12:00 UTC (mtools writes it as local time; TZ=UTC)
SOURCE_TIME = 581169600


def sh(*cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def mbr(total_sectors, heads=16, spt=63):
    """A master boot record with one FAT16 partition (type 06, active) from sector 63 to the end of the
    last whole cylinder (FreeDOS warns about a partition whose end isn't on a cylinder boundary)."""
    cyls = total_sectors // (heads * spt)
    start, size = spt, cyls * heads * spt - spt

    def chs(lba):
        c, r = divmod(lba, heads * spt)
        h, s = divmod(r, spt)
        c = min(c, 1023)
        return bytes([h, ((c >> 2) & 0xC0) | (s + 1), c & 0xFF])
    entry = bytes([0x80]) + chs(start) + bytes([0x06]) + chs(start + size - 1) + struct.pack("<II", start, size)
    return bytes(446) + entry + bytes(48) + b"\x55\xaa"


def build_disk(path, tree):
    """The build's C: drive: DISK_MB MiB, one FAT16 partition, the tree's src/ in C:\\SRC."""
    total = DISK_MB * 2048
    with open(path, "wb") as f:
        f.write(mbr(total))
        f.truncate(total * 512)
    img = f"{path}@@{63 * 512}"
    env = dict(os.environ, MTOOLS_NO_VFAT="1", MTOOLS_SKIP_CHECK="1", TZ="UTC")
    size = struct.unpack_from("<I", mbr(total), 458)[0]
    sh("mformat", "-i", img, "-T", str(size), "-h", "16", "-s", "63", "-H", "63", "-v", "MSDOS4SRC", "::",
       env=env)
    with tempfile.TemporaryDirectory() as tmp:
        for rel, data in tree.items():
            if rel.startswith("src/"):
                p = os.path.join(tmp, "SRC", *rel[4:].upper().split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(data)
                os.utime(p, (SOURCE_TIME, SOURCE_TIME))
        # -m: the files keep SOURCE_TIME, older than anything the build makes (NMAKE compares them)
        sh("mcopy", "-s", "-m", "-Q", "-i", img, os.path.join(tmp, "SRC"), "::", env=env)


def himemx(freedos):
    """HIMEMX.EXE out of FreeDOS's package disks ({image name: bytes}), checked by its sha256."""
    import answer_media
    parts = []
    for disk in FREEDOS_IMAGES[1:]:
        on_disk = answer_media.fat12_files(freedos[disk])
        parts += [on_disk[n] for n in sorted(on_disk, key=lambda n: (not n.endswith(".SAF"), n))
                  if n.startswith("FREEDOS.")]
    src, digest = answer_media.FREEDOS_CDROM_FILES["HIMEMX.EXE"]
    for body in answer_media.slicer_members(parts, [src])[src]:
        if hashlib.sha256(body).hexdigest() == digest:
            return body
    raise ValueError(f"{src} with sha256 {digest} isn't in the FreeDOS archive")


def build_floppy(path, freedos, tree, buffers):
    """FreeDOS 1.4's boot floppy with BUILD_CONFIG (BUFFERS=`buffers`) and build_bat() in place of its
    installer's start, and HimemX."""
    with open(path, "wb") as f:
        f.write(freedos["x86BOOT.img"])
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in (("FDCONFIG.SYS", BUILD_CONFIG.format(buffers=buffers).replace("\n", "\r\n").encode("ascii")),
                           ("FDAUTO.BAT", build_bat(tree, "C", r"A:\FREEDOS\BIN", "FDAPM POWEROFF\n")
                            .replace("\n", "\r\n").encode("ascii")),
                           ("HIMEMX.EXE", himemx(freedos))):
            p = os.path.join(tmp, name)
            with open(p, "wb") as f:
                f.write(data)
            sh("mcopy", "-o", "-i", path, p, f"::/{name}")
        sh("mdel", "-i", path, "::/SETUP.BAT")


# How long the build log may stay unchanged before build() takes the guest for hung (the longest
# single command, CL on a big source under TCG, is well below it)
STALL_S = 300


def run_build(work, log, timeout=7200):
    """Boot the build floppy with the build disk in QEMU (TCG) once, the console into `log` (COM1), until
    the guest powers off or reports, the log shows a failed command (BUILD_ERRORS), or it stops growing
    for STALL_S seconds. Returns "ok", "failed", "error" or "stall"."""
    args = ["qemu-system-i386", "-machine", "pc,accel=tcg", "-cpu", "pentium", "-m", "16", "-nodefaults",
            "-vga", "std", "-display", "none", "-net", "none", "-boot", "order=a", "-no-reboot",
            "-rtc", f"base={RTC_BASE},clock=vm",
            "-drive", f"if=floppy,index=0,format=raw,readonly=on,file={os.path.join(work, 'build-floppy.img')}",
            "-drive", f"if=ide,index=0,format=raw,file={os.path.join(work, 'build-disk.img')}",
            "-chardev", f"file,id=com1,path={log}", "-serial", "chardev:com1",
            # the human monitor, to look at a build that seems stuck: echo "screendump x.ppm" | socat - UNIX:...
            "-monitor", f"unix:{os.path.join(work, 'monitor.sock')},server=on,wait=off"]
    t0 = last = time.time()
    p = subprocess.Popen(args)
    report, size, status = "", -1, None
    while p.poll() is None:
        time.sleep(5)
        if os.path.exists(log):
            with open(log, "rb") as f:
                report = f.read().decode("ascii", "replace")
        if len(report) != size:
            size, last = len(report), time.time()
        m = re.search(r"WSHBUILD (ok|failed)|System halted", report)  # the last: FreeCOM gave up
        if m:
            status = "ok" if m.group(0) == "WSHBUILD ok" else "failed"
        elif re.search(BUILD_ERRORS, report):
            status = "error"
        elif time.time() - last > STALL_S:
            status = "stall"
        elif time.time() - t0 > timeout:
            monitor(work, "quit")
            raise RuntimeError(f"the build took more than {timeout} s")
        if status:
            time.sleep(10 if status in ("ok", "failed") else 0)
            monitor(work, "quit")
            break
    p.wait()
    return status or "failed"


def culprit(report):
    """The object file (path under the build disk's root) of the last MASM or CL command in a build
    log written with ECHO ON and PROMPT $P$G: the one a failed or hung attempt left behind."""
    last = None
    for m in re.finditer(r"(?im)^[A-Z]:\\([^>\r\n]*)>\s*(masm|cl)\b([^\r\n]*)", report):
        d, tool, rest = m.group(1), m.group(2).lower(), m.group(3)
        if tool == "masm":
            obj = re.search(r",\s*([^,;\s]+\.obj)", rest, re.I)
        else:
            obj = re.search(r"-Fo(\S+\.obj)", rest, re.I) or re.search(r"(\S+)\.c\b", rest, re.I)
        if obj:
            name = obj.group(1) if obj.group(1).lower().endswith(".obj") else obj.group(1) + ".obj"
            last = "/".join(x for x in (d.replace("\\", "/"), name.replace("\\", "/")) if x)
    return last


def monitor(work, command):
    """One command to the build VM's human monitor."""
    import socket
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(os.path.join(work, "monitor.sock"))
            s.sendall(command.encode("ascii") + b"\n")
            time.sleep(1)
    except OSError:
        pass  # QEMU has gone already


def read_back(work, out, attempts=1):
    """C:\\OUT (as `out`/OUT), the boot sector, MEM's report and the build's console (BUILD.LOG: each
    attempt's COM1 log, in order) into `out`."""
    img = f"{os.path.join(work, 'build-disk.img')}@@{63 * 512}"
    env = dict(os.environ, MTOOLS_SKIP_CHECK="1")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "BUILD.LOG"), "wb") as o:
        for n in range(1, attempts + 1):
            o.write(f"=== attempt {n}\r\n".encode("ascii"))
            with open(os.path.join(work, f"com1-{n}.log"), "rb") as f:
                o.write(f.read())
    for src in ("MEM.LOG", "SRC/BOOT/MSBOOT.BIN"):
        subprocess.run(["mcopy", "-n", "-i", img, f"::/{src}", os.path.join(out, os.path.basename(src))], env=env)
    subprocess.run(["mcopy", "-n", "-s", "-i", img, "::/OUT", out], env=env)


# --- the install floppy ---------------------------------------------------------------------------

# README.TXT on the floppy ({commit}: COMMIT)
README = """\
MS-DOS 4.00, built from Microsoft's open-source release
=======================================================

Source:  https://github.com/microsoft/MS-DOS, commit {commit}, v4.0/src
Licence: MIT (LICENSE.TXT on this disk, Microsoft's LICENSE from v4.0)
Built by wsh-lab (github.com/hwinther/wsh-pve, e2e/sparc/msdos4.py): the
release's own tools (NMAKE, MASM, CL, LINK) under FreeDOS 1.4 in QEMU,
after undoing a UTF-8 conversion that had damaged 20 of the source files
(box-drawing characters, mostly in comments and in SELECT's panels).

This disk boots MS-DOS 4.00 and holds the files of the release's CPY.BAT
that fit on it. To install by hand: FDISK (create the primary DOS
partition, maximum size; the machine restarts), FORMAT C: /S, MD C:\\DOS,
COPY A:*.* C:\\DOS. SELECT (the installer) is on the disk, untested.
"""
# the commit's date, 2024-04-25 20:24, on every file of the floppy
FLOPPY_DATE = ((20 << 11) | (24 << 5), ((2024 - 1980) << 9) | (4 << 5) | 25)
# what is left out when everything doesn't fit (none so far)
FLOPPY_SKIP = set()


def floppy(binaries, boot, license_text):
    """The install floppy from the build's C:\\OUT ({name: bytes}), its boot sector (MSBOOT.BIN) and
    Microsoft's LICENSE: IO.SYS and MSDOS.SYS first (hidden, system, read only), COMMAND.COM, the rest
    by name, LICENSE.TXT and README.TXT."""
    import answer_media
    first = ["IO.SYS", "MSDOS.SYS", "COMMAND.COM"]
    files = {n: binaries[n] for n in first}
    files.update({n: binaries[n] for n in sorted(binaries) if n not in first and n not in FLOPPY_SKIP})
    files["LICENSE.TXT"] = crlf(license_text)
    files["README.TXT"] = README.format(commit=COMMIT).replace("\n", "\r\n").encode("ascii")
    return answer_media.fat12_image(files, label="MSDOS400", serial=0x04000000 | int(COMMIT[:4], 16), boot=boot,
                                    attrs={"IO.SYS": 0x07, "MSDOS.SYS": 0x07}, date=FLOPPY_DATE)


def read_binaries(out):
    """{name: bytes} of a build's C:\\OUT (read back into `out`/OUT), and its boot sector."""
    binaries = {}
    for name in os.listdir(os.path.join(out, "OUT")):
        with open(os.path.join(out, "OUT", name), "rb") as f:
            binaries[name.upper()] = f.read()
    with open(os.path.join(out, "MSBOOT.BIN"), "rb") as f:
        return binaries, boot_sector(f.read())


def boot_sector(msboot):
    """The 512-byte boot sector out of the build's MSBOOT.BIN: EXE2BIN writes it from offset 0 of its
    segment (ORG 7C00h), so the file is 31,744 zero bytes and then the sector."""
    if len(msboot) != 0x7C00 + 512 or msboot[:0x7C00].strip(b"\x00") or msboot[-2:] != b"\x55\xaa":
        raise ValueError(f"MSBOOT.BIN: {len(msboot)} bytes, not 0x7C00 zeros and a boot sector")
    return msboot[0x7C00:]


# The release's MASM (and NOSRVBLD, both Microsoft C 5.1 programs) fail on a few sources at some sizes of
# free memory and not at others, to the paragraph: "End of file encountered on input file", a line
# taken for an include, a null pointer assignment, or a hang (DOS\MKNODE.ASM, DOS\MACRO2.ASM, DOS\DIR2.ASM,
# CMD\DISKCOPY\DCOPYSM.ASM; the same files under FreeDOS and MS-DOS 6.22, alone or in the build). A
# failed attempt is not the end: build() deletes the object of the command that failed or hung and
# boots again with another BUFFERS= (about 0.5K of free memory each), and `NMAKE -n` lists only what is
# still to be made. The objects of the commands that did finish are the same bytes either way.
BUILD_BUFFERS = [20, 31, 42, 53, 64, 75, 86, 97, 25, 36, 47, 58]


def build(tarball, freedos, out, work):
    """Build MS-DOS 4.00 from the source archive's bytes with FreeDOS's images ({name: bytes}) in `work`,
    the results and logs read back into `out` (BUILD.LOG: every attempt's console); returns (attempts,
    seconds). Raises when it fails."""
    tree = source_tree(tarball)
    os.makedirs(work, exist_ok=True)
    disk = os.path.join(work, "build-disk.img")
    build_disk(disk, tree)
    t0, attempts, status = time.time(), [], None
    img = f"{disk}@@{63 * 512}"
    env = dict(os.environ, MTOOLS_SKIP_CHECK="1")
    for n, buffers in enumerate(BUILD_BUFFERS, 1):
        build_floppy(os.path.join(work, "build-floppy.img"), freedos, tree, buffers)
        log = os.path.join(work, f"com1-{n}.log")
        status = run_build(work, log)
        with open(log, "rb") as f:
            report = f.read().decode("ascii", "replace")
        bad = culprit(report) if status in ("error", "stall", "failed") else None
        attempts.append({"buffers": buffers, "status": status, "culprit": bad,
                         "error": (re.search(BUILD_ERRORS, report) or [None])[0]})
        print(f"attempt {n} (BUFFERS={buffers}): {status}" + (f", {bad}" if bad else ""), flush=True)
        if status == "ok":
            break
        if bad:
            subprocess.run(["mdel", "-i", img, f"::/{bad}"], env=env, stderr=subprocess.DEVNULL)
    read_back(work, out, len(attempts))
    log = os.path.join(out, "BUILD.LOG")
    if status != "ok":
        raise RuntimeError(f"the build failed after {len(attempts)} attempts ({attempts[-1]}): see {log}")
    have = set(n.upper() for n in os.listdir(os.path.join(out, "OUT")))
    missing = [n for n in cpy_files(tree) if n not in have]
    if missing:
        raise RuntimeError(f"the build didn't make {', '.join(missing)}: see {log}")
    return attempts, time.time() - t0


def cpy_files(tree):
    """The names of the files the release's CPY.BAT gathers (`copy .\\dir\\name %1`)."""
    text = tree["src/CPY.BAT"].decode("ascii")
    return [m.group(1).upper() for m in re.finditer(r"(?im)^copy \S*\\([^\\\s]+) %1\s*$", text)]


def make(files):
    """The install floppy from {SOURCE name: the archive's bytes, and FREEDOS_IMAGES: FreeDOS 1.4's
    images}: the whole build in a temporary directory (`lab.py media msdos400 --convert <dir>`, through
    answer_media.msdos400_build)."""
    with tempfile.TemporaryDirectory(prefix="msdos4-") as tmp:
        tarball = files[SOURCE["name"]]
        build(tarball, {n: files[n] for n in FREEDOS_IMAGES}, os.path.join(tmp, "out"), os.path.join(tmp, "work"))
        binaries, boot = read_binaries(os.path.join(tmp, "out"))
    return floppy(binaries, boot, source_tree(tarball)["LICENSE"])


def cmd_floppy(a):
    binaries, boot = read_binaries(a.binaries)
    with open(a.source, "rb") as f:
        license_text = source_tree(f.read())["LICENSE"]
    img = floppy(binaries, boot, license_text)
    with open(a.out, "wb") as f:
        f.write(img)
    print(f"{a.out}: {len(img)} bytes, sha256 {hashlib.sha256(img).hexdigest()}")
    return 0


def cmd_build(a):
    with open(a.source, "rb") as f:
        tarball = f.read()
    work = a.work or tempfile.mkdtemp(prefix="msdos4-")
    try:
        freedos = {}
        for name in FREEDOS_IMAGES:
            with open(os.path.join(a.freedos, name), "rb") as f:
                freedos[name] = f.read()
        attempts, secs = build(tarball, freedos, a.out, work)
    except RuntimeError as e:
        sys.exit(str(e))
    print(f"build: {secs:.0f} s in QEMU, {len(attempts)} attempt(s)")
    binaries, boot = read_binaries(a.out)
    img = floppy(binaries, boot, source_tree(tarball)["LICENSE"])
    dest = a.floppy or os.path.join(a.out, "msdos400-disk1.img")
    with open(dest, "wb") as f:
        f.write(img)
    print(f"{dest}: {len(img)} bytes, sha256 {hashlib.sha256(img).hexdigest()}")
    if not a.work:
        shutil.rmtree(work)
    return 0


def cmd_tree(a):
    with open(a.source, "rb") as f:
        tree = source_tree(f.read())
    for rel, data in tree.items():
        p = os.path.join(a.out, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build MS-DOS 4.00 in QEMU under FreeDOS")
    b.add_argument("--source", required=True, help=f"the source archive ({SOURCE['name']}: {SOURCE['url']})")
    b.add_argument("--freedos", required=True,
                   help="the directory with FreeDOS 1.4's floppy images (x86BOOT.img, x86DSK01-06.img: the Floppy"
                        " Edition's 144m/)")
    b.add_argument("--out", required=True, help="directory for the binaries and the build's logs")
    b.add_argument("--work", help="directory for the build disk and floppy (kept; default: a temporary one)")
    b.add_argument("--floppy", help="where the install floppy goes (OUT/msdos400-disk1.img)")
    t = sub.add_parser("tree", help="write the repaired source tree")
    t.add_argument("--source", required=True)
    t.add_argument("--out", required=True)
    f = sub.add_parser("floppy", help="write the install floppy from a build's output")
    f.add_argument("--binaries", required=True, help="the build's --out directory")
    f.add_argument("--source", required=True, help="the source archive (for Microsoft's LICENSE)")
    f.add_argument("--out", required=True)
    a = p.parse_args(argv)
    return {"build": cmd_build, "tree": cmd_tree, "floppy": cmd_floppy}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
