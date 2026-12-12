#!/usr/bin/env python3
# Copyright (c) 2026 Hans Christian Winther-Sorensen
"""Build the wisp games disk: one read-only XZ squashfs with fbDOOM for each architecture given, both
Freedoom 0.13.0 WADs, Phase 1 and Phase 2, with a response file per game and mode, and wshdemo (the 3dfx
demo through the software renderer) for each architecture given with --wshdemo.

    python3 games.py --binary x86_64=/tmp/fbdoom-x86_64 --binary sparc32=/tmp/fbdoom-sparc32 \\
        --wshdemo x86_64=build/wshdemo-wisp/wshdemo-x86_64 --output out/games.squashfs

The WADs and Freedoom's licence come from Freedoom's release by doom/fetch.py's pin (--cache); the
wshdemo executables from e2e/3dfx/demo/build-wisp.sh (make 3dfx-demo-wisp). The layout is
gamesdisk.py's, which `wsh-lab wisp-vm` shares. The same inputs give the same image byte for byte: fixed
modes, owners and timestamps (0, or SOURCE_DATE_EPOCH), no xattrs, sorted entries. PID 1 starts a game
from the kernel command line:

    wisp=run wisp_data=/dev/sda wisp_run=/data/fbdoom-<arch> -- @/data/<game>[-demo|-sound].rsp
    wisp=run wisp_data=/dev/sda wisp_run=/data/wshdemo-<arch> -- -nosound

(with wisp_after=shell the shell follows), or from its shell (wisp=shell wisp_data=/dev/sda) with
`games` and `play <name>`, which read the manifest games.txt. `doom.py --disk` boots it (README, "The
games disk")."""

import argparse
from pathlib import Path
import shutil
import sys
import tempfile

import doom
import gamesdisk
from gamesdisk import ABOUT, LICENCE, MANIFEST, TITLES, manifest, sha256, squash  # noqa: F401 (the API)
import run

PROGRAM = gamesdisk.FBDOOM


def parse_binaries(values, option="--binary", program=PROGRAM, required=True):
    """{arch: path} from ARCH=PATH arguments."""
    binaries = {}
    for value in values:
        arch, sep, path = value.partition("=")
        if not sep or arch not in gamesdisk.MACHINES:
            raise ValueError(f"{option} {value!r}: expected ARCH=PATH, ARCH one of {', '.join(gamesdisk.MACHINES)}")
        if arch in binaries:
            raise ValueError(f"{option}: {arch} given twice")
        binaries[arch] = Path(path)
    if required and not binaries:
        raise ValueError(f"no {program} executable: {option} ARCH=PATH")
    return dict(sorted(binaries.items()))


def stage(root, binaries, wads, licence, wshdemo=None):
    """Lay the disk out in root (gamesdisk.stage) after checking that every WAD's DEMO1 has the gametics
    doom.GAMES expects."""
    for game, path in wads.items():
        tics = doom.demo_tics(path, doom.GAMES[game].demo)
        if tics != doom.GAMES[game].gametics:
            raise ValueError(f"{path}: {doom.GAMES[game].demo} has {tics} gametics, "
                             f"not {doom.GAMES[game].gametics}")
    return Path(gamesdisk.stage(root, binaries, wads, licence, wshdemo, fbdoom_commit=doom.load_fetch().COMMIT))


def build(output, binaries, cache, epoch=None, wshdemo=None):
    """The games disk from fbdoom executables ({arch: path}), wshdemo executables ({arch: path}) and
    Freedoom's pinned release in cache."""
    fetch = doom.load_fetch()
    cache.mkdir(parents=True, exist_ok=True)
    wads = {game: fetch.wad(cache, g.wad) for game, g in doom.GAMES.items()}
    licence = fetch.member(cache, "COPYING.txt")
    with tempfile.TemporaryDirectory() as tmp:
        root = stage(Path(tmp) / "data", binaries, wads, licence, wshdemo)
        return Path(squash(root, output, epoch))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--binary", action="append", default=[], metavar="ARCH=PATH",
                        help="a static fbdoom executable for ARCH (repeat for each architecture)")
    parser.add_argument("--wshdemo", action="append", default=[], metavar="ARCH=PATH",
                        help="a wshdemo executable for ARCH from build-wisp.sh (repeat for each architecture)")
    parser.add_argument("--output", type=Path, default=Path(run.HERE) / "out" / "games.squashfs")
    parser.add_argument("--cache", type=Path, default=Path(run.HERE) / "out" / "wisp-fb",
                        help="Freedoom's release archive, downloaded and checked by doom/fetch.py's pin")
    args = parser.parse_args()
    try:
        binaries = parse_binaries(args.binary)
        wshdemo = parse_binaries(args.wshdemo, "--wshdemo", gamesdisk.WSHDEMO, required=False)
    except ValueError as error:
        parser.error(str(error))
    if not shutil.which("mksquashfs"):
        parser.error("the games disk needs mksquashfs: apt install squashfs-tools")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    disk = build(args.output, binaries, args.cache.resolve(), wshdemo=wshdemo)
    programs = [f"fbdoom-{arch}" for arch in binaries] + [f"wshdemo-{arch}" for arch in wshdemo]
    print(f"{sha256(disk)}  {disk} ({disk.stat().st_size} bytes; {', '.join(programs)})")


if __name__ == "__main__":
    sys.exit(main())
