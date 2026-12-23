#!/bin/sh
# Build the retro driver pack inside retro-drivers/Dockerfile's image: WINVBE, WINUSB and WINAUDIO from
# the pinned commits (upstream.env, cloned to /upstream/<name>), staged into one directory tree per
# floppy, checked (check_media.py), and written to OUT:
#
#   winvbe-<commit7>.img          1.44 MB FAT12: INSTALL.EXE, WIN31\, WIN30\, WIN2X\, WIN1X\, texts
#   winusb-<commit7>.img          1.44 MB FAT12: DOS\ (INSTUSB.EXE, WINUSB.SYS ...), WIN3X\, texts
#   winaudio-<commit7>.img        1.44 MB FAT12: DOS\ (INSTAUD.EXE, WINAUDIO.SYS ...), WIN3X\, texts
#   <name>-<commit7>-src.tar.gz   the corresponding source of each (the commit's SRC/ and licence
#                                 files, or src/ and the manuals, plus these build files)
#   SHA256SUMS, CONTENTS.txt      checksums; every file on each floppy with its size and sha256
#
# Usage (in the image): WATCOM=/opt/watcom sh /retro/build.sh /out
# The same inputs give the same bytes: fixed serial numbers, every date the commit's date
# (SOURCE_DATE_EPOCH, which mtools honours; __DATE__ and __TIME__ in the C sources, which Open
# Watcom takes from the clock), files in sorted order, tarballs sorted with gzip -n.
set -eu
OUT=${1:-/out}
R=/retro
. "$R/upstream.env"
: "${WATCOM:=/opt/watcom}"
export WATCOM TZ=UTC MTOOLS_SKIP_CHECK=1 MTOOLS_NO_VFAT=1
VBE=$(printf %.7s "$WINVBE_COMMIT")
USB=$(printf %.7s "$WINUSB_COMMIT")
AUD=$(printf %.7s "$WINAUDIO_COMMIT")
W=/work
rm -rf "$W"
mkdir -p "$W" "$OUT"

# --- sources: only what is built ---------------------------------------------------------------
# WINVBE: SRC/ and the licence texts. Not its WIN1X/WIN2X/WIN30/WIN31 folders (Microsoft files and
# prebuilt drivers with Microsoft's stock bitmaps), NT/, NONPNP/, WIN9X/ or the prebuilt programs,
# and not SRC/docs (screenshots of Windows) or the prebuilt video BIOS in SRC/tools/skl-vga (a binary,
# not source, and not used by the drivers).
WINVBE_PATHS="LICENSE MESA.TXT X86EMU.TXT README.md SRC"
WINVBE_EXCLUDE=":(exclude)SRC/docs :(exclude)SRC/tools/skl-vga/vgabios-skl.bin"
git -C /upstream/winvbe archive --format=tar --prefix=winvbe/ "$WINVBE_COMMIT" -- $WINVBE_PATHS $WINVBE_EXCLUDE \
    | tar -x -C "$W"
WINUSB_PATHS="LICENSE README.md MANUAL.md src"
git -C /upstream/winusb archive --format=tar --prefix=winusb/ "$WINUSB_COMMIT" -- $WINUSB_PATHS | tar -x -C "$W"
# WINAUDIO: src/ and the documentation, without src/firmware (Intel and Sound Open Firmware DSP and
# SoundWire codec binaries under their own licences, which only its Windows 9x package carries)
WINAUDIO_PATHS="LICENSE README.md MANUAL.md src"
WINAUDIO_EXCLUDE=":(exclude)src/firmware"
git -C /upstream/winaudio archive --format=tar --prefix=winaudio/ "$WINAUDIO_COMMIT" -- $WINAUDIO_PATHS $WINAUDIO_EXCLUDE \
    | tar -x -C "$W"
for d in WIN1X WIN2X WIN30 WIN31 WIN9X NT NONPNP msfiles SRC/msfiles; do
    if [ -e "$W/winvbe/$d" ]; then
        echo "build.sh: $W/winvbe/$d exists: the build must never see WINVBE's Microsoft files" >&2
        exit 1
    fi
done
if [ -e "$W/winaudio/src/firmware" ]; then
    echo "build.sh: $W/winaudio/src/firmware exists: the firmware binaries never enter the build" >&2
    exit 1
fi

# --- the build date out of the sources -----------------------------------------------------------
# Open Watcom ignores SOURCE_DATE_EPOCH: __DATE__ and __TIME__ are the day and time of the build.
# WINUSB's and WINAUDIO's core/corent.c put "WINDRV 1.2 " __DATE__ into WINUCORE.BIN / WINACORE.BIN
# and WINUSB.386 / WINAUDIO.386, so their floppies came out with other bytes on every other day.
# In the build tree only, C sources get the commit's date and time instead, in the compiler's own
# format ("Nov  6 2026", "08:17:31", UTC); a date macro anywhere else (an assembler source, a
# __TIMESTAMP__) fails the build until it is handled here.
DATE_MACROS='__\??(DATE|TIME|TIMESTAMP)\??__'
fixdate() {  # fixdate <source tree> <repository> <commit>
    epoch=$(git -C "$2" show -s --format=%ct "$3")
    day=$(date -u -d "@$epoch" '+%b %e %Y')
    time=$(date -u -d "@$epoch" +%H:%M:%S)
    for f in $(grep -rlE "$DATE_MACROS" "$1" | LC_ALL=C sort); do
        case $f in
        *.c|*.h)
            sed -i "s/__DATE__/\"$day\"/g; s/__TIME__/\"$time\"/g" "$f"
            echo "build.sh: ${f#"$W"/}: __DATE__ \"$day\", __TIME__ \"$time\" (the commit's)"
            ;;
        esac
    done
    if grep -rnE "$DATE_MACROS" "$1" >&2; then
        echo "build.sh: $1: a build-time date macro is left (above): the bytes would depend on the day" >&2
        exit 1
    fi
}
fixdate "$W/winvbe/SRC" /upstream/winvbe "$WINVBE_COMMIT"
fixdate "$W/winusb/src" /upstream/winusb "$WINUSB_COMMIT"
fixdate "$W/winaudio/src" /upstream/winaudio "$WINAUDIO_COMMIT"

# --- WINVBE: the Windows 1.x-3.x drivers, settings program, DOS installer, VxD and fonts ---------
# Without msfiles/stock, tools/stockres.py gives the drivers WINVBE's own artwork (SRC/res).
(
    cd "$W/winvbe/SRC"
    sh drv/build.sh
    sh drv/build2.sh
    sh drv/build1.sh
    sh cfg/build.sh
    sh vxd/build.sh
    mkdir -p bin
    python3 tools/mkfon.py bin
)

# --- WINUSB: everything its build.sh makes, sorted into DOS, WIN3X, WIN9X ------------------------
(
    cd "$W/winusb/src"
    OBJ="$W/winusb/obj" OUT="$W/winusb/bin" bash ./build.sh
)

# --- WINAUDIO: the same build.sh as WINUSB's (the WINDRV packages share it) ---------------------------
# WINAUDIO's layout file lists WINDRVFW (the firmware directory) for WIN9X; without src/firmware it isn't
# made, and oslayout.py fails on a missing entry: the line goes, in the build tree only.
(
    cd "$W/winaudio/src"
    sed -i '/^WINDRVFW[[:space:]]/d' bin-layout.txt
    OBJ="$W/winaudio/obj" OUT="$W/winaudio/bin" bash ./build.sh
)

# --- staging ---------------------------------------------------------------------------------------
# put <source> <media dir> <path on the media>: every file of a floppy goes through here and is listed
# in <media dir>.list, which check_media.py compares with the tree.
put() {
    mkdir -p "$(dirname "$2/$3")"
    cp "$1" "$2/$3"
    echo "$3" >> "$2.list"
}
# text <media dir> <path>: a text file from stdin, with DOS line ends
text() {
    mkdir -p "$(dirname "$1/$2")"
    sed 's/\r$//; s/$/\r/' > "$1/$2"
    echo "$2" >> "$1.list"
}
crlf() { sed 's/\r$//; s/$/\r/' "$1"; }

V="$W/media-winvbe"
S="$W/winvbe/SRC"
put "$S/cfg/obj/install.exe" "$V" INSTALL.EXE
for d in WIN31 WIN30; do
    put "$S/vxd/obj/winvbe.386" "$V" "$d/WINVBE.386"
    put "$S/cfg/obj/winvbecf.exe" "$V" "$d/WINVBECF.EXE"
    for f in WVBSYS.FON WVBFIX.FON WVBOEM.FON; do put "$S/bin/$f" "$V" "$d/$f"; done
done
put "$S/drv/obj/winvbe.drv" "$V" WIN31/WINVBE.DRV
put "$S/cfg/obj/wvbpower.scr" "$V" WIN31/WVBPOWER.SCR
put "$S/drv/obj/winvbe30.drv" "$V" WIN30/WINVBE.DRV
put "$S/drv/obj2/winvbe2.drv" "$V" WIN2X/WINVBE.DRV
put "$S/drv/obj2/winvbe.lgo" "$V" WIN2X/WINVBE.LGO
put "$S/cfg/obj/winvbecf2.exe" "$V" WIN2X/WINVBECF.EXE
put "$S/dist/WIN2X/PREP2X.BAT" "$V" WIN2X/PREP2X.BAT
put "$S/drv/obj1/winvbe1.drv" "$V" WIN1X/WINVBE.DRV
put "$S/drv/obj2/winvbe.lgo" "$V" WIN1X/WINVBE.LGO
put "$S/cfg/obj/winvbecf1.exe" "$V" WIN1X/WINVBECF.EXE
put "$S/dist/WIN1X/PATCH1X.BAT" "$V" WIN1X/PATCH1X.BAT
crlf "$W/winvbe/LICENSE" | text "$V" COPYING.TXT
crlf "$W/winvbe/MESA.TXT" | text "$V" MESA.TXT
crlf "$W/winvbe/X86EMU.TXT" | text "$V" X86EMU.TXT
crlf /usr/share/doc/fonts-dejavu-core/copyright | text "$V" FONTS.TXT
crlf "$W/winvbe/README.md" | text "$V" WINVBE.TXT

U="$W/media-winusb"
B="$W/winusb/bin"
for f in $(ls "$B/DOS" | sort); do put "$B/DOS/$f" "$U" "DOS/$f"; done
for f in $(ls "$B/WIN3X" | sort); do put "$B/WIN3X/$f" "$U" "WIN3X/$f"; done
crlf "$W/winusb/README.md" | text "$U" DOS/README.TXT
crlf "$W/winusb/MANUAL.md" | text "$U" DOS/MANUAL.TXT
crlf "$W/winusb/LICENSE" | text "$U" COPYING.TXT

# WINAUDIO: DOS\ and WIN3X\ as in its own bin/ (INSTAUD takes the Windows files from the WIN3X folder
# next to DOS), the manual also as WIN3X\WINAUDIO.TXT (the "Read Me" item of its Program Manager
# group); not WIN9X\
A="$W/media-winaudio"
B="$W/winaudio/bin"
for f in $(ls "$B/DOS" | sort); do put "$B/DOS/$f" "$A" "DOS/$f"; done
for f in $(ls "$B/WIN3X" | sort); do put "$B/WIN3X/$f" "$A" "WIN3X/$f"; done
crlf "$W/winaudio/README.md" | text "$A" DOS/README.TXT
crlf "$W/winaudio/MANUAL.md" | text "$A" DOS/MANUAL.TXT
crlf "$W/winaudio/MANUAL.md" | text "$A" WIN3X/WINAUDIO.TXT
crlf "$W/winaudio/LICENSE" | text "$A" COPYING.TXT

# --- the texts of this pack ------------------------------------------------------------------------
OWB=$(echo "$OW_URL" | sed -n 's|.*/download/\([^/]*\)/.*|\1|p')
TOOLS="Open Watcom v2 ($OWB, sha256 $OW_SHA256), $(nasm -v | head -1),
$(i686-w64-mingw32-gcc --version | head -1), $(python3 --version), $(mformat --version | head -1);
Debian 13 (trixie) image of wsh-pve's retro-drivers/Dockerfile"
src_text() {  # src_text <name> <version> <url> <commit> <paths> <tarball>
    cat <<EOF
$1 $2, built from source by wsh-pve (https://github.com/hwinther/wsh-pve, retro-drivers/)

Upstream: ${3%.git}
Commit:   $4
Built from the commit's $5.

$1 is free software under the GNU General Public License version 3 (COPYING.TXT).
The complete corresponding source of the programs on this disk is $6:
that part of the commit and the build files that made this disk (retro-drivers/Dockerfile,
build.sh, check_media.py, upstream.env). It is published next to this disk image as an asset of
the "media" release of https://github.com/hwinther/wsh-pve, and the same files are in the
wsh-pve repository (retro-drivers/) and at the upstream address above.

Built with: $TOOLS
EOF
}
src_text WINVBE "$WINVBE_VERSION" "$WINVBE_URL" "$WINVBE_COMMIT" "SRC/ directory and licence files" \
    "winvbe-$VBE-src.tar.gz" | text "$V" SOURCES.TXT
src_text WINUSB "$WINUSB_VERSION" "$WINUSB_URL" "$WINUSB_COMMIT" "src/ directory and documentation" \
    "winusb-$USB-src.tar.gz" | text "$U" SOURCES.TXT
src_text WINAUDIO "$WINAUDIO_VERSION" "$WINAUDIO_URL" "$WINAUDIO_COMMIT" \
    "src/ directory (without src/firmware) and documentation" "winaudio-$AUD-src.tar.gz" | text "$A" SOURCES.TXT

text "$V" README.TXT <<EOF
WINVBE $WINVBE_VERSION: VESA BIOS Extensions display driver for Windows 1.x to 3.11
(on QEMU's standard VGA through the Bochs DISPI interface), from wsh-pve's retro driver pack.

Windows 3.1 and Windows for Workgroups 3.1x, from DOS (Windows not running):

    A:\\INSTALL /W:1024 /H:768 /D:16 /DIR:C:\\WINDOWS

/D: is the colour depth (8, 15, 16, 24 or 32), /AUTO the monitor's native mode, /LIST shows
the modes, INSTALL /VGA goes back to Windows' VGA driver. Without options INSTALL asks.
INSTALL takes the files of the folder for the Windows it finds (WIN31, WIN30, WIN2X, WIN1X).
The resolution can be changed later in Windows with C:\\WINDOWS\\WINVBECF.EXE.

Not on this disk: Microsoft's files that WINVBE's own release carries (fonts, grabbers,
VDDVGA30.386, WIN.CNF) and its OEMSETUP.INF files, which name them. A Windows set up for VGA has
everything INSTALL needs; Windows' own Setup ("Other display") is not supported from this disk.
Windows 95/98/ME (Device Manager) and NT are not on this disk either.

WINVBE.TXT is WINVBE's README. Licence: COPYING.TXT (GPL-3.0); MESA.TXT and X86EMU.TXT for
code under those licences, FONTS.TXT for the DejaVu fonts the large system fonts are drawn from.
Source: SOURCES.TXT.
EOF

text "$U" README.TXT <<EOF
WINUSB $WINUSB_VERSION: USB host controllers (UHCI, OHCI, EHCI, xHCI), keyboards, mice, tablets and disks
for DOS and Windows 1.x to 3.11, from wsh-pve's retro driver pack. Its mouse driver WINMOUSE.DRV
moves the Windows 3.x pointer to the absolute position of a USB tablet (QEMU's usb-tablet).

From DOS (Windows not running):

    A:\\DOS\\INSTUSB /W:C:\\WINDOWS /NOSOUND

copies the files into C:\\WINDOWS, adds WINUSB.SYS to CONFIG.SYS (after HIMEM.SYS) and sets
up WINMOUSE.DRV and WINWHEEL.EXE for that Windows; restart the computer. UNINUSB removes it.
Options and details: DOS\\MANUAL.TXT.

Windows 95/98/ME (WIN9X folder of WINUSB's own release) are not on this disk.

Licence: COPYING.TXT (GPL-3.0). Source: SOURCES.TXT.
EOF

text "$A" README.TXT <<EOF
WINAUDIO $WINAUDIO_VERSION: sound driver for DOS and Windows 3.x (HD Audio, AC'97, Ensoniq AudioPCI:
QEMU's intel-hda, AC97 and ES1370), from wsh-pve's retro driver pack: wave playback and recording, a
General MIDI synthesizer and a mixer in Windows (WINSOUND.DRV, WINMIX.EXE), and a Sound Blaster 16
emulation for DOS programs, in plain DOS and in MS-DOS boxes of Windows 3.x.

From DOS (Windows not running):

    A:\\DOS\\INSTAUD /W:C:\\WINDOWS

copies the files into C:\\WINDOWS, adds WINAUDIO.SYS to CONFIG.SYS (after HIMEM.SYS), sets
wave=, midi= and aux=winsound.drv in SYSTEM.INI and SET BLASTER in AUTOEXEC.BAT; restart the
computer. A:\\DOS\\AUDTEST lists the sound devices, AUDTEST TONE plays a test tone. UNINAUD
removes it. Options and details: DOS\\MANUAL.TXT.

Not on this disk: the Windows 95/98/ME files (WIN9X folder of WINAUDIO's own release) and the
Intel audio DSP firmware (WINDRVFW), which only notebooks with an Intel audio DSP need.

Licence: COPYING.TXT (GPL-3.0). Source: SOURCES.TXT.
EOF

# --- the build date out of the version resources -----------------------------------------------------
# Open Watcom's wrc writes the time of the build into VS_FIXEDFILEINFO's dwFileDateMS/LS (WINVBE.DRV
# for Windows 3.1): set it to 0, as Microsoft's rc leaves it, so the same inputs give the same bytes.
python3 - "$V" "$U" "$A" <<'EOF'
import os, struct, sys
SIG = struct.pack("<I", 0xFEEF04BD)
for root in sys.argv[1:]:
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            data = bytearray(open(p, "rb").read())
            at = data.find(SIG)
            while at >= 0:
                data[at + 44:at + 52] = bytes(8)  # dwFileDateMS, dwFileDateLS
                print(f"build.sh: {os.path.relpath(p, root)}: version resource date set to 0")
                at = data.find(SIG, at + 4)
            open(p, "wb").write(data)
EOF

# --- check, then the floppies and the sources -----------------------------------------------------
python3 "$R/check_media.py" --upstream /upstream/winvbe --foreign /upstream/winaudio/src/firmware \
    --foreign /upstream/winaudio/bin/WIN9X/WINDRVFW "$V" "$U" "$A"

EPOCH_VBE=$(git -C /upstream/winvbe show -s --format=%ct "$WINVBE_COMMIT")
EPOCH_USB=$(git -C /upstream/winusb show -s --format=%ct "$WINUSB_COMMIT")
EPOCH_AUD=$(git -C /upstream/winaudio show -s --format=%ct "$WINAUDIO_COMMIT")
floppy() {  # floppy <image> <label> <serial> <tree> <epoch>
    img=$1; rm -f "$img"
    find "$4" -exec touch -h -d "@$5" {} +
    SOURCE_DATE_EPOCH=$5 mformat -C -i "$img" -f 1440 -v "$2" -N "$3" ::
    (cd "$4" && find . -mindepth 1 -type d | LC_ALL=C sort) | while read -r d; do
        SOURCE_DATE_EPOCH=$5 mmd -i "$img" "::/${d#./}"
    done
    (cd "$4" && find . -type f | LC_ALL=C sort) | while read -r f; do
        SOURCE_DATE_EPOCH=$5 mcopy -m -i "$img" "$4/${f#./}" "::/${f#./}"
    done
}
floppy "$OUT/winvbe-$VBE.img" "WINVBE${WINVBE_VERSION%%.*}${WINVBE_VERSION#*.}" 57564245 "$V" "$EPOCH_VBE"
floppy "$OUT/winusb-$USB.img" "WINUSB${WINUSB_VERSION%%.*}${WINUSB_VERSION#*.}" 57555342 "$U" "$EPOCH_USB"
floppy "$OUT/winaudio-$AUD.img" "WINAUD${WINAUDIO_VERSION%%.*}${WINAUDIO_VERSION#*.}" 57415544 "$A" "$EPOCH_AUD"

srctar() {  # srctar <out.tar.gz> <prefix> <repo> <commit> <epoch> <paths...>
    out=$1 prefix=$2 repo=$3 commit=$4 epoch=$5; shift 5
    t="$W/src-$prefix"; rm -rf "$t"; mkdir -p "$t"
    git -C "$repo" archive --format=tar --prefix="$prefix/" "$commit" -- "$@" | tar -x -C "$t"
    mkdir -p "$t/$prefix/wsh-pve-build"
    cp "$R/Dockerfile" "$R/build.sh" "$R/check_media.py" "$R/upstream.env" "$t/$prefix/wsh-pve-build/"
    # cp keeps the build context's modes, which depend on the checkout (a Windows client sends every
    # file as 0755): the same modes everywhere, so the tarball's bytes don't
    chmod 0644 "$t/$prefix/wsh-pve-build/"*
    tar -C "$t" --sort=name --mtime="@$epoch" --owner=0 --group=0 --numeric-owner -cf - "$prefix" | gzip -n -9 > "$out"
}
srctar "$OUT/winvbe-$VBE-src.tar.gz" "winvbe-$VBE" /upstream/winvbe "$WINVBE_COMMIT" "$EPOCH_VBE" \
    $WINVBE_PATHS $WINVBE_EXCLUDE
srctar "$OUT/winusb-$USB-src.tar.gz" "winusb-$USB" /upstream/winusb "$WINUSB_COMMIT" "$EPOCH_USB" $WINUSB_PATHS
srctar "$OUT/winaudio-$AUD-src.tar.gz" "winaudio-$AUD" /upstream/winaudio "$WINAUDIO_COMMIT" "$EPOCH_AUD" \
    $WINAUDIO_PATHS $WINAUDIO_EXCLUDE
if tar -tzf "$OUT/winaudio-$AUD-src.tar.gz" | grep -q "^winaudio-$AUD/src/firmware"; then
    echo "build.sh: winaudio-$AUD-src.tar.gz has src/firmware" >&2
    exit 1
fi

IMGS="winvbe-$VBE.img winusb-$USB.img winaudio-$AUD.img"
python3 "$R/check_media.py" --list $(for i in $IMGS; do echo "$OUT/$i"; done) > "$OUT/CONTENTS.txt"
(cd "$OUT" && sha256sum $IMGS winvbe-$VBE-src.tar.gz winusb-$USB-src.tar.gz winaudio-$AUD-src.tar.gz > SHA256SUMS)
cat "$OUT/CONTENTS.txt" "$OUT/SHA256SUMS"
