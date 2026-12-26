"""The wisp games disk's layout: what goes on it, the shell's manifest games.txt, the response files, the
README.txt and the reproducible squashfs. Standard library only, so that the two builders share it:
e2e/wisp/games.py in the repository (which also fetches Freedoom and checks its demos) and `wsh-lab
wisp-vm` (e2e/sparc/wisp_vm.py; the wsh-lab package ships this file next to it).

On the disk: <program>-<arch> for each program and architecture given (fbdoom, wshdemo), both Freedoom
WADs under their own names, fbDOOM's response files, with wshdemo its response files wshdemo.rsp and
wshdemo-sound.rsp, Freedoom's licence, games.txt and README.txt. PID 1's
shell lists games.txt with `games` and starts an entry with `play <name>` (init.c, "Programs and games").

Copyright (c) 2026 Hans Christian Winther-Sorensen
"""
import hashlib
import os
import shutil
import subprocess

# The machines of each architecture (e2e/wisp/run.py's ARCHES; tests/test_games.py checks they agree)
MACHINES = {"x86_64": "pc", "sparc32": "SS-5", "sparc64": "sun4u", "aarch64": "virt"}
FBDOOM = "fbdoom"    # on the disk as fbdoom-<arch>
WSHDEMO = "wshdemo"  # on the disk as wshdemo-<arch>
PROGRAMS = (FBDOOM, WSHDEMO)
LICENCE = "COPYING-freedoom.txt"
ABOUT = "README.txt"
# The shell's games and play commands read it into a buffer of 2,048 bytes (init.c, cmd_games)
MANIFEST = "games.txt"
MANIFEST_MAX = 2047
# Freedoom's release the WADs come from (e2e/wisp/doom/fetch.py's pin)
FREEDOOM_VERSION = "0.13.0"

# Freedoom's games: the WAD (fbDOOM identifies the game by its file name) and the title
GAMES = {"freedoom1": ("freedoom1.wad", "Freedoom: Phase 1"),
         "freedoom2": ("freedoom2.wad", "Freedoom: Phase 2")}
TITLES = {game: title for game, (_, title) in GAMES.items()}
# fbDOOM's response files per game: suffix, what it starts, sound effects, the DEMO1 timedemo
MODES = (
    ("", "play from the title screen at the largest scale, no sound", False, False),
    ("-sound", "the same with sound effects (OSS)", True, False),
    ("-demo", "the DEMO1 timedemo at 1x, no sound (prints 'timed N gametics')", False, True),
)
# wshdemo's entries (e2e/3dfx/demo through the software renderer, e2e/3dfx/soft): name, arguments,
# what it does. Its arguments are short, so they go into games.txt without a response file.
# WSHDEMO_RSP holds the first entry's arguments for the kernel command line (wisp_run=... --
# @/data/wshdemo.rsp): the SS-5's OpenBIOS stops with an illegal instruction trap before Linux
# starts when the command line has the word -nosound in it (the Browser SPARC page's SS-5).
WSHDEMO_MODES = (
    ("wshdemo", "-nosound",
     "wshdemo, the cube, tunnel and plasma (software renderer), no music; Space: next part, Esc quits"),
    ("wshdemo-sound", "", "wshdemo, the same with its music (OSS)"),
    ("wshdemo-check", "-check -hold 3",
     "wshdemo -check: each part drawn once and its probe pixels checked, then it ends"),
)
WSHDEMO_RSP = "wshdemo.rsp"
# The same for wshdemo with its music on a machine that draws only a few frames a second (the Browser
# SPARC page): the music from a process of its own (plat_wisp.c, -player).
WSHDEMO_SOUND_RSP = "wshdemo-sound.rsp"
WSHDEMO_SOUND_ARGS = "-player"


def fbdoom_response(game, sound=False, demo=False):
    """fbDOOM's arguments in a response file (as e2e/wisp/doom.py's response() writes them): play from the
    title screen at the largest scale, or the DEMO1 timedemo at 1x."""
    words = ["-iwad", f"/data/{GAMES[game][0]}", "-nomusic" if sound else "-nosound"]
    if demo:
        words += ["-scaling", "1", "-timedemo", "demo1"]
    return " ".join(words) + "\n"


def response_files(games=None):
    """{file name: contents} of fbDOOM's response files."""
    return {f"{game}{suffix}.rsp": fbdoom_response(game, sound, demo)
            for game in games or GAMES for suffix, _, sound, demo in MODES}


def entries(games=None, fbdoom=True, wshdemo=False):
    """games.txt's entries, (name, program, arguments, description): fbDOOM's per game and mode, then
    wshdemo's."""
    out = []
    if fbdoom:
        for game in games or GAMES:
            for suffix, what, _, _ in MODES:
                out.append((f"{game}{suffix}", FBDOOM, f"@/data/{game}{suffix}.rsp", f"{TITLES[game]}, {what}"))
    if wshdemo:
        out += [(name, WSHDEMO, args, what) for name, args, what in WSHDEMO_MODES]
    return out


def entry(name, games=None, fbdoom=True, wshdemo=True):
    """The entry called name, or None."""
    return next((e for e in entries(games, fbdoom, wshdemo) if e[0] == name), None)


def manifest(items):
    """games.txt: a line per entry, "name TAB program TAB arguments TAB description". PID 1 runs
    /data/<program>-<arch> and lists only the entries its architecture has the program for."""
    lines = ["# wisp games: name, program (/data/<program>-<arch>), arguments, description; tab-separated"]
    for item in items:
        if any("\t" in field or "\n" in field for field in item) or not item[0] or not item[1]:
            raise ValueError(f"games.txt: bad entry {item!r}")
        lines.append("\t".join(item))
    text = "\n".join(lines) + "\n"
    if len(text.encode()) > MANIFEST_MAX:
        raise ValueError(f"games.txt has {len(text.encode())} bytes; PID 1 reads {MANIFEST_MAX}")
    return text


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def executables(root, program):
    """The architectures root has <program>-<arch> for, sorted."""
    return sorted(name[len(program) + 1:] for name in os.listdir(root)
                  if name.startswith(f"{program}-") and name[len(program) + 1:] in MACHINES)


def about(root, header="wisp games disk", fbdoom_commit=None):
    """README.txt: how to start each entry, the licences and sources, and the SHA-256 of every other file."""
    doom_archs, demo_archs = executables(root, FBDOOM), executables(root, WSHDEMO)
    games = [game for game, (wad, _) in GAMES.items() if os.path.exists(os.path.join(root, wad))]
    lines = [
        header,
        "",
        "wisp's framebuffer kernel (kernel-fb) mounts this disk read-only on /data. From PID 1's shell",
        "(wisp=shell wisp_data=/dev/sda), 'games' lists what is in games.txt and 'play <name>' starts",
        "one; the shell comes back when it ends. Or the kernel command line starts one:",
        "",
        "    wisp=run wisp_data=/dev/sda wisp_run=/data/<program>-<arch> -- <arguments from games.txt>",
        "",
        "and with wisp_after=shell the shell follows (else PID 1 powers the machine off).",
        "",
        "Executables: " + ", ".join(f"{program}-{arch} ({MACHINES[arch]})" for program, archs in
                                    ((FBDOOM, doom_archs), (WSHDEMO, demo_archs)) for arch in archs),
    ]
    if doom_archs:
        lines += ["", "fbDOOM's response files (play <name without .rsp>):"]
        for game in games:
            for suffix, what, _, _ in MODES:
                lines.append(f"    {game}{suffix}.rsp  {TITLES[game]}: {what}")
        lines += ["Backspace quits fbDOOM, ` toggles its FPS overlay."]
    if demo_archs:
        lines += ["", "wshdemo (play <name>):"]
        lines += [f"    {name:<15} {args or '(no arguments)'}" for name, args, _ in WSHDEMO_MODES]
        lines += [f"{WSHDEMO_RSP} holds the first one's arguments for the kernel command line (-- @/data/{WSHDEMO_RSP}),",
                  f"{WSHDEMO_SOUND_RSP} those for its music on a slow machine ({WSHDEMO_SOUND_ARGS}: from a process of its own).",
                  "Space goes to the next part, M toggles the music, Esc quits."]
    lines += [""]
    if doom_archs:
        lines += [f"fbDOOM is GPL-2.0: commit {fbdoom_commit} of" if fbdoom_commit else "fbDOOM is GPL-2.0:"]
        lines += [
            "https://github.com/maximevince/fbDOOM with the patches in e2e/wisp/doom/patches of",
            "https://github.com/hwinther/wsh-pve, built by e2e/wisp/doom/build.sh (the source of the",
            "executables, also fbdoom-source.tar.gz in the wisp-fb release).",
        ]
    if games:
        lines.append(f"Freedoom {FREEDOOM_VERSION} is BSD-3-Clause, https://freedoom.github.io/: {LICENCE}.")
    if demo_archs:
        lines += [
            "wshdemo is GPL-3.0: e2e/3dfx/demo and e2e/3dfx/soft of https://github.com/hwinther/wsh-pve,",
            "built by e2e/3dfx/demo/build-wisp.sh.",
        ]
    lines += ["", "SHA-256:"]
    lines += [f"{sha256(os.path.join(root, name))}  {name}" for name in sorted(os.listdir(root)) if name != ABOUT]
    return "\n".join(lines) + "\n"


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def stage(root, fbdoom, wads, licence, wshdemo=None, header="wisp games disk", fbdoom_commit=None):
    """Lay the disk out in the new directory root: fbdoom-<arch> ({arch: path}), the WADs ({game: path},
    under their own names) with their response files, Freedoom's licence, wshdemo-<arch> ({arch: path})
    with its response files, games.txt and README.txt; executables 0755, the rest 0644."""
    os.makedirs(root, mode=0o755)
    for program, binaries in ((FBDOOM, fbdoom), (WSHDEMO, wshdemo or {})):
        for arch, path in binaries.items():
            if arch not in MACHINES:
                raise ValueError(f"{program}: unknown architecture {arch}")
            shutil.copyfile(path, os.path.join(root, f"{program}-{arch}"))
    if wshdemo:
        write(os.path.join(root, WSHDEMO_RSP), WSHDEMO_MODES[0][1] + "\n")
        write(os.path.join(root, WSHDEMO_SOUND_RSP), WSHDEMO_SOUND_ARGS + "\n")
    for game, path in wads.items():
        shutil.copyfile(path, os.path.join(root, GAMES[game][0]))
    for name, text in response_files(list(wads)).items():
        write(os.path.join(root, name), text)
    if wads:
        shutil.copyfile(licence, os.path.join(root, LICENCE))
    write(os.path.join(root, MANIFEST), manifest(entries(list(wads), bool(fbdoom), bool(wshdemo))))
    write(os.path.join(root, ABOUT), about(root, header, fbdoom_commit))
    for name in os.listdir(root):
        executable = any(name.startswith(f"{program}-") for program in PROGRAMS)
        os.chmod(os.path.join(root, name), 0o755 if executable else 0o644)
    return root


def squash_command(root, output, epoch=None):
    """mksquashfs for a reproducible XZ image: fixed owners, modes and times (0, or SOURCE_DATE_EPOCH),
    no xattrs."""
    if epoch is None:
        epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    return ["mksquashfs", str(root), str(output), "-comp", "xz", "-no-xattrs", "-all-root",
            "-mkfs-time", str(epoch), "-all-time", str(epoch), "-root-mode", "755",
            "-noappend", "-quiet", "-no-progress"]


def squash(root, output, epoch=None):
    """The squashfs of root at output (replaced)."""
    if os.path.exists(output):
        os.unlink(output)
    subprocess.run(squash_command(root, output, epoch), check=True)
    return output
