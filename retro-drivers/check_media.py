#!/usr/bin/env python3
"""Check the retro driver pack's staged floppies before they are written, and list the written ones.

    check_media.py --upstream <WINVBE clone> [--foreign <dir> ...] <media dir> [<media dir> ...]
    check_media.py --list <image> [<image> ...]

The first form fails (exit 1) unless, for every media directory:
  - its files are exactly those build.sh put there (<media dir>.list): nothing else came along;
  - no file has a name of the Microsoft files WINVBE's repository carries for its own release (VGA
    and other system fonts, grabbers, VDDVGA30.386, WIN.CNF, code page tables, logo files) or of a
    Microsoft display driver whose bitmaps WINVBE's build would copy (msfiles/stock);
  - no file has the bytes of any file in the clone's WIN1X, WIN2X, WIN30, WIN31, WIN9X, NT and
    NONPNP folders that WINVBE's build doesn't make (the Microsoft files, whatever their name);
  - no directory named msfiles exists in the build tree (the stock bitmaps' source), and no display
    driver on the media has the bytes of WINVBE's prebuilt one for the same Windows, which carries
    Microsoft's stock bitmaps (its README, "Building from source");
  - no file has the name of a firmware binary or firmware licence of WINAUDIO's src/firmware (Intel
    and Sound Open Firmware DSP images, a SoundWire codec's, their licence texts) or of a Microsoft
    DOS / Windows file the installers on the media refer to (HIMEM.SYS, MSCDEX.EXE, ...), and none has
    the bytes of any file under a --foreign directory (WINAUDIO's src/firmware and the WINDRVFW
    folder of its prebuilt Windows 9x package: non-free binaries, whatever their name).

The second form prints every file on each FAT image (mtools) with its size and sha256: CONTENTS.txt.
Standard library and mtools only.
"""
import fnmatch
import hashlib
import os
import subprocess
import sys
import tempfile

# The upstream folders that hold Microsoft files next to WINVBE's own prebuilt ones
MS_FOLDERS = ("WIN1X", "WIN2X", "WIN30", "WIN31", "WIN9X", "NT", "NONPNP")
# Names WINVBE's build (or its packaging) makes: everything else in MS_FOLDERS is someone else's
WINVBE_NAMES = {"WINVBE.DRV", "WINVBE.386", "WINVBECF.EXE", "WVBSYS.FON", "WVBFIX.FON", "WVBOEM.FON",
                "WVBPOWER.SCR", "WINVBE.LGO", "OEMSETUP.INF", "PREP2X.BAT", "PATCH1X.BAT", "WINVBE.INF",
                "WVBDD32.DLL", "WVBGL32.DLL", "WVBGLX.DLL", "WVBGLS.DLL", "915PATCH.VXD", "WINVBE.SYS",
                "WINVBE.DLL", "VGA.SYS", "OPENGL32.DLL", "WVGDI.DLL", "GL31PAT.EXE", "GL31SYS.EXE",
                "README.TXT", "WVBGL32W.DLL", "WVBGL64.DLL"}
# Names that must never be on the media (case-insensitive globs)
FORBIDDEN = ["VDDVGA*.386", "WIN.CNF", "*.GR2", "*.GR3", "*.2GR", "*.3GR", "*.GRB", "*.3EX", "XLAT*.BIN",
             "WVBLOGO.*", "VGA*.DRV", "EGA*.DRV", "VGA*.DLL", "VGA*.FON", "EGA*.FON", "CGA*.FON", "8514*.FON",
             "HERC*.FON", "COUR*.FON", "HELV*.FON", "TMSR*.FON", "SSERIF*.FON", "SERIF*.FON", "SMALL*.FON",
             "SYMBOL*.FON", "MODERN.FON", "ROMAN.FON", "SCRIPT.FON", "DOSAPP.FON", "APP850.FON", "DISK[0-9]",
             # WINAUDIO's src/firmware: Intel AVS / Sound Open Firmware DSP images, a Cirrus codec's
             # firmware, their licence and notes texts (WINDRVFW of its Windows 9x package)
             "*.RI", "DSPSKL.BIN", "CS42L43.BIN", "LICSOF.TXT", "LICSST.TXT", "LICCIRR.TXT", "FIRMWARE.TXT",
             "WINDRVFW",
             # Microsoft's DOS and Windows files that WINAUDIO's and WINUSB's installers name
             # (CONFIG.SYS, AUTOEXEC.BAT, SYSTEM.INI lines), which only the guest's own DOS and Windows
             # bring
             "HIMEM.SYS", "EMM386.*", "MSCDEX.EXE", "SMARTDRV.*", "IFSHLP.SYS", "MMSYSTEM.DLL", "MMSOUND.DRV",
             "SOUND.DRV", "MIDIMAP.*", "*.WAV", "*.MID"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def tree(root):
    """Every file under root, as a relative path with / separators, sorted."""
    out = []
    for d, _, files in os.walk(root):
        out += [os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for f in files]
    return sorted(out)


def foreign_hashes(upstream):
    """sha256 -> path of every non-empty file in the upstream MS_FOLDERS that WINVBE doesn't build."""
    out = {}
    for folder in MS_FOLDERS:
        base = os.path.join(upstream, folder)
        for rel in tree(base) if os.path.isdir(base) else []:
            path = os.path.join(base, rel)
            if os.path.basename(rel).upper() not in WINVBE_NAMES and os.path.getsize(path):
                out[sha256(path)] = f"{folder}/{rel}"
    return out


def prebuilt_drivers(upstream):
    """sha256 -> path of WINVBE's prebuilt display drivers (WIN1X, WIN2X, WIN30, WIN31): built with
    Microsoft's stock bitmaps, so a driver of ours must never be one of them."""
    out = {}
    for folder in ("WIN1X", "WIN2X", "WIN30", "WIN31"):
        path = os.path.join(upstream, folder, "WINVBE.DRV")
        if os.path.isfile(path):
            out[sha256(path)] = f"{folder}/WINVBE.DRV"
    return out


def foreign_files(dirs):
    """sha256 -> path of every non-empty file under the --foreign directories (missing ones are skipped:
    WINAUDIO's prebuilt WINDRVFW may go from a later commit)."""
    out = {}
    for base in dirs:
        for rel in tree(base) if os.path.isdir(base) else []:
            path = os.path.join(base, rel)
            if os.path.getsize(path):
                out[sha256(path)] = os.path.join(base, rel)
    return out


def check(media, foreign):
    problems = []
    with open(media + ".list", encoding="ascii") as f:
        listed = sorted(line.strip() for line in f if line.strip())
    got = tree(media)
    if len(set(listed)) != len(listed):
        problems.append(f"{media}: a file was staged twice")
    for extra in sorted(set(got) - set(listed)):
        problems.append(f"{media}/{extra}: not staged by build.sh")
    for missing in sorted(set(listed) - set(got)):
        problems.append(f"{media}/{missing}: staged but gone")
    for rel in got:
        name = os.path.basename(rel).upper()
        if any(fnmatch.fnmatchcase(part, pat) for part in rel.upper().split("/") for pat in FORBIDDEN):
            problems.append(f"{media}/{rel}: the name of a Microsoft file or a firmware binary")
        digest = sha256(os.path.join(media, rel))
        if digest in foreign:
            problems.append(f"{media}/{rel}: the same bytes as {foreign[digest]}")
        if name != os.path.basename(rel) or not all(
                part and len(part.split(".")[0]) <= 8 and len(part.partition(".")[2]) <= 3
                for part in rel.upper().split("/")):
            problems.append(f"{media}/{rel}: not an 8.3 name in capitals")
    return problems


def list_images(images):
    for img in images:
        print(f"{os.path.basename(img)} ({os.path.getsize(img)} bytes, sha256 {sha256(img)})")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["mcopy", "-s", "-n", "-m", "-i", img, "::/*", tmp], check=True,
                           env={**os.environ, "MTOOLS_SKIP_CHECK": "1"})
            files = tree(tmp)
            for rel in files:
                path = os.path.join(tmp, rel)
                print(f"  {rel.replace('/', chr(92)):<24} {os.path.getsize(path):>8}  {sha256(path)}")
            print(f"  {len(files)} files, {sum(os.path.getsize(os.path.join(tmp, r)) for r in files)} bytes")
        print()


def main(argv):
    if len(argv) >= 2 and argv[0] == "--list":
        list_images(argv[1:])
        return 0
    if len(argv) < 3 or argv[0] != "--upstream":
        print(__doc__.strip(), file=sys.stderr)
        return 2
    upstream, rest, extra = argv[1], argv[2:], []
    while len(rest) >= 2 and rest[0] == "--foreign":
        extra.append(rest[1])
        rest = rest[2:]
    media_dirs = rest
    if not media_dirs:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    foreign = {d: f"WINVBE's {p}" for d, p in foreign_hashes(upstream).items()}
    if not foreign:
        print(f"check_media: no Microsoft files found in {upstream}: not WINVBE's clone?", file=sys.stderr)
        return 1
    firmware = foreign_files(extra)
    if extra and not firmware:
        print(f"check_media: no files in {', '.join(extra)}: not WINAUDIO's clone?", file=sys.stderr)
        return 1
    problems = []
    stock = {d: f"WINVBE's {p}" for d, p in prebuilt_drivers(upstream).items()}
    for media in media_dirs:
        problems += check(media, {**foreign, **stock, **firmware})
    build_root = os.path.dirname(os.path.abspath(media_dirs[0]))
    for d, dirs, _ in os.walk(build_root):
        problems += [f"{os.path.join(d, x)}: an msfiles directory in the build tree" for x in dirs
                     if x.lower() == "msfiles"]
    for p in problems:
        print(f"check_media: {p}", file=sys.stderr)
    if problems:
        return 1
    print(f"check_media: {', '.join(media_dirs)}: only staged files, none of the {len(foreign)} Microsoft"
          " files of WINVBE's repository by name or bytes, no driver with stock bitmaps, no msfiles"
          + (f", none of the {len(firmware)} firmware files by name or bytes" if extra else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
