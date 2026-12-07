#!/usr/bin/env python3
"""Writes NOTICE-netbsd, the copyright notices and licences for the published wisp-netbsd files.

    notice.py [--src /usr/src/netbsd] [--license LICENSE] > NOTICE-netbsd

Everything NetBSD's comes from the pinned source tree the kernels are built from (the image's
$NETBSDSRCDIR, the release's source sets checked by SHA-256 in the Dockerfile), so the notice
matches the release:
  - sys/conf/copyright: the notice the kernel itself prints at boot;
  - the NetBSD Foundation's licence, as it heads distrib/notes/common/legal.common;
  - share/legal/COPYRIGHT: the University of California's licence and the IEEE, ANSI and Open
    Group permissions (NetBSD installs it as /usr/share/legal/COPYRIGHT);
  - distrib/notes/common/legal.common: the acknowledgements and other notices NetBSD's release
    notes carry for a binary distribution, rendered from roff to plain text. It covers all of
    NetBSD, more than these kernels and libc contain.
PID 1 (init.c) is this repository's, under its licence (--license, the GPL version 3).
"""
import argparse
import os
import re
import sys

ESCAPES = {r"\(oa": "\u00e5", r"\(:o": "\u00f6", r"\(ae": "\u00e6", r"\(em": "--", r"\-": "-",
           r"\&": "", r"\e": "\\"}


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def strip_rcs(text):
    """Drop the '#  $NetBSD: ...$' header lines of a file."""
    lines = text.split("\n")
    return "\n".join(line for line in lines if not re.match(r"^#\s", line)).strip("\n")


def foundation_licence(legal):
    """The NetBSD Foundation's licence: the comment block that heads legal.common."""
    lines = []
    for line in legal.split("\n"):
        if not line.startswith('.\\"'):
            if lines:
                break
            continue
        text = line[3:]
        text = text[1:] if text.startswith(" ") else text
        if "$NetBSD" in text:
            continue
        lines.append(text)
    return "\n".join(lines).strip("\n")


def render_roff(legal):
    """legal.common as plain text: comments, the .ig block and macros dropped; .It and .Pp start a
    new paragraph. The per-port conditional blocks are all kept."""
    out = []
    skip = False
    for line in legal.split("\n"):
        if skip:
            if line.strip() == "..":
                skip = False
            continue
        if line.startswith(".ig"):
            skip = True
            continue
        if line.startswith('.\\"') or line.strip() in ("", "."):
            continue
        if line.startswith(".") or line.startswith("'"):
            macro = line[1:].split()[0] if line[1:].split() else ""
            if macro in ("It", "Pp", "(item", "item)"):
                out.append("")
            continue
        for esc, rep in ESCAPES.items():
            line = line.replace(esc, rep)
        line = re.sub(r"\\s[+-]?\d", "", line)
        out.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip("\n")
    return text


def section(title, body):
    rule = "=" * 76
    return f"{rule}\n{title}\n{rule}\n\n{body}\n\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=os.environ.get("NETBSDSRCDIR", "/usr/src/netbsd"))
    ap.add_argument("--license", required=True, help="this repository's LICENSE (PID 1's licence)")
    args = ap.parse_args(argv)
    version = os.environ.get("NETBSD_VERSION", "unknown")
    legal = read(os.path.join(args.src, "distrib/notes/common/legal.common"))

    head = (
        "NOTICE-netbsd: copyright notices and licences for the files of the wisp-netbsd\n"
        "release (kernel-sparc32, disk-sparc64.img, kernel-x86_64) of hwinther/wsh-pve.\n\n"
        f"The kernels are NetBSD {version}, built from NetBSD's own source sets (pinned by\n"
        "SHA-256 in e2e/wisp-netbsd/Dockerfile at the commit in VERSION) with the\n"
        "configurations in e2e/wisp-netbsd/config. Each kernel carries a memory-disk root that\n"
        "holds PID 1, a static program (e2e/wisp-netbsd/init.c) linked against NetBSD's libc\n"
        "and its C startup files and GCC's libgcc. disk-sparc64.img also holds NetBSD's boot\n"
        "programs bootblk and ofwboot.\n\n"
        "NetBSD's parts are under the BSD licences that follow, as their source files say;\n"
        "the notices below are taken from the same NetBSD source tree. libgcc is GPL version 3\n"
        "with the GCC Runtime Library Exception (external/gpl3/gcc/dist/COPYING.RUNTIME in\n"
        "NetBSD's sources), which allows the combined program under its own terms. init.c is\n"
        "this repository's and under its licence, the GNU General Public License version 3,\n"
        "at the end of this file; its source is in the repository at the commit in VERSION.\n\n"
        "NetBSD is a registered trademark of The NetBSD Foundation, Inc.\n\n"
    )

    def src(path):
        return read(os.path.join(args.src, path))

    parts = [
        ("1. The kernel's copyright notice (NetBSD sys/conf/copyright)",
         src("sys/conf/copyright").strip("\n")),
        ("2. The NetBSD Foundation's licence (NetBSD distrib/notes/common/legal.common)",
         foundation_licence(legal)),
        ("3. The University of California's licence and permissions\n"
         "   (NetBSD share/legal/COPYRIGHT)",
         strip_rcs(src("share/legal/COPYRIGHT"))),
        ("4. Acknowledgements and other notices of NetBSD's release notes\n"
         "   (NetBSD distrib/notes/common/legal.common)",
         render_roff(legal)),
        ("5. PID 1 (init.c): this repository's licence", read(args.license).strip("\n")),
    ]
    sys.stdout.write(head + "".join(section(title, body) for title, body in parts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
