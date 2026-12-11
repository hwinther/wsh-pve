#!/usr/bin/env python3
# Copyright (c) 2026 Hans Christian Winther-Sorensen
"""Build the wisp games disk: one read-only XZ squashfs with fbDOOM for each architecture given and
both Freedoom 0.13.0 WADs, Phase 1 and Phase 2, with a response file per game and mode.

    python3 games.py --binary x86_64=/tmp/fbdoom-x86_64 --binary sparc32=/tmp/fbdoom-sparc32 \\
        --output out/games.squashfs

The WADs and Freedoom's licence come from Freedoom's release by doom/fetch.py's pin (--cache).
The same inputs give the same image byte for byte: fixed modes, owners and timestamps (0, or
SOURCE_DATE_EPOCH), no xattrs, sorted entries. PID 1 starts a game from the kernel command line:

    wisp=run wisp_data=/dev/sda wisp_run=/data/fbdoom-<arch> -- @/data/<game>[-demo|-sound].rsp

(with wisp_after=shell the shell follows), or from its shell (wisp=shell wisp_data=/dev/sda) with
`games` and `play <game>[-demo|-sound]`, which read the manifest games.txt. `doom.py --disk` boots
it (README, "The games disk")."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import doom
import framebuffer
import run

LICENCE = "COPYING-freedoom.txt"
ABOUT = "README.txt"
# The shell's games and play commands read it (init.c, "Programs and games")
MANIFEST = "games.txt"
PROGRAM = "fbdoom"  # on the disk as fbdoom-<arch>
# The response files of a game, what they start, and their words (doom.response arguments)
MODES = (
    ("", "play from the title screen at the largest scale, no sound", {"play": True}),
    ("-sound", "the same with sound effects (OSS)", {"play": True, "with_sound": True}),
    ("-demo", "the DEMO1 timedemo at 1x, no sound (prints 'timed N gametics')", {"scale": 1}),
)
TITLES = {"freedoom1": "Freedoom: Phase 1", "freedoom2": "Freedoom: Phase 2"}


def parse_binaries(values):
    """{arch: path} from ARCH=PATH arguments."""
    binaries = {}
    for value in values:
        arch, sep, path = value.partition("=")
        if not sep or arch not in framebuffer.DISPLAYS:
            raise ValueError(f"--binary {value!r}: expected ARCH=PATH, ARCH one of {', '.join(framebuffer.DISPLAYS)}")
        if arch in binaries:
            raise ValueError(f"--binary: {arch} given twice")
        binaries[arch] = Path(path)
    if not binaries:
        raise ValueError("no fbdoom executable: --binary ARCH=PATH")
    return dict(sorted(binaries.items()))


def sha256(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def about(root):
    """README.txt: how to start each game, the licences, and the SHA-256 of every other file."""
    archs = sorted(p.name.removeprefix(f"{PROGRAM}-") for p in root.glob(f"{PROGRAM}-*"))
    lines = [
        "wisp games disk",
        "",
        "wisp's framebuffer kernel (kernel-fb) mounts this disk read-only on /data and runs a game:",
        "",
        "    wisp=run wisp_data=/dev/sda wisp_run=/data/fbdoom-<arch> -- @/data/<response file>",
        "",
        "With wisp_after=shell, PID 1 starts its shell when the game ends. From the shell",
        "(wisp=shell wisp_data=/dev/sda), 'games' lists the games in games.txt and 'play <name>'",
        "starts one (a response file's name below without .rsp); the shell comes back when it ends.",
        "",
        "Executables: " + ", ".join(f"fbdoom-{arch} ({run.ARCHES[arch][1][1]})" for arch in archs),
        "",
        "Response files:",
    ]
    for game in doom.GAMES:
        for suffix, what, _ in MODES:
            lines.append(f"    {game}{suffix}.rsp  {TITLES[game]}: {what}")
    lines += [
        "",
        "Backspace quits (PID 1 powers the machine off, or the shell comes back), ` toggles the",
        "FPS overlay.",
        "",
        f"fbDOOM is GPL-2.0: commit {doom.load_fetch().COMMIT} of",
        "https://github.com/maximevince/fbDOOM with the patches in e2e/wisp/doom/patches of",
        "https://github.com/hwinther/wsh-pve, built by e2e/wisp/doom/build.sh. That directory and the",
        "pinned upstream archive are the source of the executables (also fbdoom-source.tar.gz in the",
        "wisp-fb release).",
        f"Freedoom {doom.load_fetch().VERSION} is BSD-3-Clause, https://freedoom.github.io/: {LICENCE}.",
        "",
        "SHA-256:",
    ]
    lines += [f"{sha256(path)}  {path.name}" for path in sorted(root.iterdir()) if path.name != ABOUT]
    return "\n".join(lines) + "\n"


def manifest(games=None):
    """games.txt: a line per game and mode, "name TAB program TAB arguments TAB description". PID 1
    runs /data/<program>-<arch> and lists only the games its architecture has the program for."""
    lines = ["# wisp games: name, program (/data/<program>-<arch>), arguments, description; tab-separated"]
    for game in games or doom.GAMES:
        for suffix, what, _ in MODES:
            lines.append("\t".join((f"{game}{suffix}", PROGRAM, f"@/data/{game}{suffix}.rsp",
                                    f"{TITLES[game]}, {what}")))
    return "\n".join(lines) + "\n"


def stage(root, binaries, wads, licence):
    """Lay the disk out in root: fbdoom-<arch>, the WADs under their own names, the response files,
    Freedoom's licence and README.txt. Every WAD's DEMO1 must have the gametics doom.GAMES expects."""
    root.mkdir(mode=0o755)
    for arch, path in binaries.items():
        shutil.copyfile(path, root / f"{PROGRAM}-{arch}")
    for game, path in wads.items():
        wad = root / doom.GAMES[game].wad
        shutil.copyfile(path, wad)
        tics = doom.demo_tics(wad, doom.GAMES[game].demo)
        if tics != doom.GAMES[game].gametics:
            raise ValueError(f"{path}: {doom.GAMES[game].demo} has {tics} gametics, "
                             f"not {doom.GAMES[game].gametics}")
        for suffix, _, words in MODES:
            (root / f"{game}{suffix}.rsp").write_bytes(doom.response(game=game, **words).encode())
    shutil.copyfile(licence, root / LICENCE)
    (root / MANIFEST).write_bytes(manifest(wads).encode())
    (root / ABOUT).write_bytes(about(root).encode())
    for path in root.iterdir():
        path.chmod(0o755 if path.name.startswith("fbdoom-") else 0o644)
    return root


def squash(root, output, epoch=None):
    """A reproducible XZ squashfs of root at output."""
    if epoch is None:
        epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    output.unlink(missing_ok=True)
    subprocess.run(["mksquashfs", root, output, "-comp", "xz", "-no-xattrs", "-all-root",
                    "-mkfs-time", str(epoch), "-all-time", str(epoch), "-root-mode", "755",
                    "-noappend", "-quiet", "-no-progress"], check=True)
    return output


def build(output, binaries, cache, epoch=None):
    """The games disk from fbdoom executables ({arch: path}) and Freedoom's pinned release in cache."""
    fetch = doom.load_fetch()
    cache.mkdir(parents=True, exist_ok=True)
    wads = {game: fetch.wad(cache, g.wad) for game, g in doom.GAMES.items()}
    licence = fetch.member(cache, "COPYING.txt")
    with tempfile.TemporaryDirectory() as tmp:
        root = stage(Path(tmp) / "data", binaries, wads, licence)
        return squash(root, output, epoch)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--binary", action="append", default=[], metavar="ARCH=PATH",
                        help="a static fbdoom executable for ARCH (repeat for each architecture)")
    parser.add_argument("--output", type=Path, default=Path(run.HERE) / "out" / "games.squashfs")
    parser.add_argument("--cache", type=Path, default=Path(run.HERE) / "out" / "wisp-fb",
                        help="Freedoom's release archive, downloaded and checked by doom/fetch.py's pin")
    args = parser.parse_args()
    try:
        binaries = parse_binaries(args.binary)
    except ValueError as error:
        parser.error(str(error))
    if not shutil.which("mksquashfs"):
        parser.error("the games disk needs mksquashfs: apt install squashfs-tools")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    disk = build(args.output, binaries, args.cache.resolve())
    print(f"{sha256(disk)}  {disk} ({disk.stat().st_size} bytes; {', '.join(binaries)})")


if __name__ == "__main__":
    sys.exit(main())
