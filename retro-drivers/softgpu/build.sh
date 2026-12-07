#!/bin/sh
# Build SoftGPU's guest components for Windows 98 on qemu-3dfx inside retro-drivers/softgpu/
# Dockerfile's image: VMDisp9x, VMHAL9x and Wine9x from the pinned commits (upstream.env, cloned to
# /upstream/<name>), SGINST.EXE from sginst.c, staged into one directory tree, checked
# (check_media.py) and written to OUT:
#
#   softgpu-qemu3dfx-<v>.iso          ISO 9660 + Joliet, volume SOFTGPU<v>: DRIVER\ (VMDISP9X.INF, the
#                                     driver, the HAL, WineD3D, SGINST.EXE, INSTALL.TXT), LICENSES\,
#                                     SOURCE\ (the source tarball below), README.TXT, SOURCES.TXT
#   softgpu-qemu3dfx-<v>-src.tar.gz   the corresponding source: the three commits with their
#                                     submodules, and these build files
#   SHA256SUMS, CONTENTS.txt          checksums; every file on the ISO with its size and sha256
#
# Usage (in the image): sh /sg/build.sh /out
# The same inputs give the same bytes: every date the newest commit's (SOURCE_DATE_EPOCH, which GCC,
# ld's PE time stamp and xorriso honour), the version resources' file date zeroed, the upstream
# build numbers (git rev-list --count main) counted to the pinned commits, tarballs sorted, gzip -n.
set -eu
OUT=${1:-/out}
SG=/sg
. "$SG/upstream.env"
export WATCOM=/opt/watcom PATH=/opt/watcom/binl:$PATH INCLUDE=/opt/watcom/h TZ=UTC LC_ALL=C.UTF-8
V=$MEDIA_VERSION
NAME=softgpu-qemu3dfx-$V
W=/work
rm -rf "$W"
mkdir -p "$W" "$OUT"
CC=i686-w64-mingw32-gcc

# --- the sources: copies of the clones, `main` at the pinned commit -----------------------------------
# Wine9x and VMHAL9x number their builds with `git rev-list --count main`: count to the pin, not to
# whatever upstream's main was when the image was built.
EPOCH=0
for r in "vmdisp9x $VMDISP9X_COMMIT" "vmhal9x $VMHAL9X_COMMIT" "wine9x $WINE9X_COMMIT"; do
    set -- $r
    cp -a "/upstream/$1" "$W/$1"
    git -C "$W/$1" checkout --quiet -B main "$2"
    [ "$(git -C "$W/$1" status --porcelain)" = "" ] || { echo "build.sh: $1 isn't clean at $2" >&2; exit 1; }
    e=$(git -C "$W/$1" show -s --format=%ct "$2")
    [ "$e" -gt "$EPOCH" ] && EPOCH=$e
done
export SOURCE_DATE_EPOCH=$EPOCH

# --- VMDisp9x: the std VGA driver (16-bit DRV and VxD) ------------------------------------------------
# The release commit's makefile is for Open Watcom 1.9 on Windows. On Linux, what upstream's own
# Linux build (105149a, after the release) changed: objects written as .obj (the Linux tools write
# .o), the Linux paths and a gcc build of fixlink. Line ends stay CR LF.
python3 - "$W/vmdisp9x" <<'EOF'
import re, sys
d = sys.argv[1]
mk = open(d + "/makefile", "rb").read().decode("latin-1")
n = len(mk)
mk = re.sub(r"^(CFLAGS(?:32)? = .*?)\s*\r$", r"\1 -fo=.obj\r", mk, flags=re.M)
mk = mk.replace("wasm -q ", "wasm -q -fo=$@ ").replace("wcc -q $(INCS)", "wcc -q -fo=.obj $(INCS)")
assert mk.count("-fo=.obj") >= 6 and len(mk) > n, "VMDisp9x's makefile changed upstream"
open(d + "/makefile", "wb").write(mk.encode("latin-1"))
c = open(d + "/control.c", "rb").read()
old = b"#include <string.h> /* _fmemset */\r\n"
assert c.count(old) == 1
open(d + "/control.c", "wb").write(c.replace(old, old + b"#include <stdint.h> /* uint32_t */\r\n"))
EOF
(cd "$W/vmdisp9x" && wmake -h FIXLINK_EXE=./fixlink.bin \
    "FIXLINK_CC=gcc -Dstricmp=strcasecmp fixlink/fixlink.c -o ./fixlink.bin" \
    "INCS=-I$WATCOM/h/win -Iddk -Ivmware -I$WATCOM/h" qemumini.drv qemumini.vxd > "$W/vmdisp9x.log" 2>&1) \
    || { tail -30 "$W/vmdisp9x.log"; exit 1; }

# --- VMHAL9x: the DirectDraw and Direct3D HAL (vmhal9x.dll; vmdisp9x.dll, which it loads) ----------
# memory.c includes <Windows.h> (built on Windows upstream); mingw-w64's header is windows.h
mkdir -p "$W/shim" && ln -sf /usr/share/mingw-w64/include/windows.h "$W/shim/Windows.h"
cat > "$W/vmhal9x/config.mk" <<EOF
D3DHAL=1
CC=$CC
CXX=i686-w64-mingw32-g++
WINDRES=i686-w64-mingw32-windres
DLLTOOL=i686-w64-mingw32-dlltool
HOST_CC=gcc -Dstricmp=strcasecmp
RELEASE=1
CODENUKED=1
TUNE += -march=pentium2 -mtune=core2
TUNE += -pipe
TUNE += -I$W/shim
TUNE_LD=,--strip-all
EOF
# HOST_SUFFIX: its host tool fixlink would be ./fixlink, which is the submodule's directory on Linux
(cd "$W/vmhal9x" && make HOST_SUFFIX=.bin vmhal9x.dll vmdisp9x.dll > "$W/vmhal9x.log" 2>&1) || { tail -30 "$W/vmhal9x.log"; exit 1; }

# --- Wine9x: WineD3D and its DirectDraw, Direct3D 8 and 9 front ends --------------------------------
# config.mk-sample as it is: mingw-w64, optimised, silent, -march=pentium2 (no SSE: a Pentium II
# guest runs it under TCG too)
cp "$W/wine9x/config.mk-sample" "$W/wine9x/config.mk"
(cd "$W/wine9x" && make -j"$(nproc)" wined3d.dll winedd.dll wined8.dll wined9.dll > "$W/wine9x.log" 2>&1) \
    || { tail -30 "$W/wine9x.log"; exit 1; }

# --- SGINST.EXE ---------------------------------------------------------------------------------------
$CC -O2 -Wall -Wextra -march=i486 -fno-tree-loop-distribute-patterns -fno-stack-protector \
    -fno-asynchronous-unwind-tables -mno-stack-arg-probe -nostdlib -nostartfiles -mwindows \
    -Wl,--subsystem,windows:4.0 -Wl,--major-os-version,4 -Wl,--minor-os-version,0 -s \
    -o "$W/sginst.exe" "$SG/sginst.c" -ladvapi32 -luser32 -lkernel32 -lgcc

# --- the build date out of the version resources --------------------------------------------------
# Open Watcom's wrc writes the build's time into VS_FIXEDFILEINFO's dwFileDateMS/LS: set it to 0
python3 - "$W/vmdisp9x/qemumini.drv" <<'EOF'
import struct, sys
SIG = struct.pack("<I", 0xFEEF04BD)
for p in sys.argv[1:]:
    data = bytearray(open(p, "rb").read())
    at = data.find(SIG)
    while at >= 0:
        data[at + 44:at + 52] = bytes(8)  # dwFileDateMS, dwFileDateLS
        at = data.find(SIG, at + 4)
    open(p, "wb").write(data)
EOF

# --- staging --------------------------------------------------------------------------------------
# put <source> <path on the media>: every file goes through here or text() and is listed in
# media.list, which check_media.py compares with the tree
M="$W/media"
put() {
    mkdir -p "$(dirname "$M/$2")"
    cp "$1" "$M/$2"
    echo "$2" >> "$M.list"
}
text() {  # a text file from stdin, with CR LF line ends
    mkdir -p "$(dirname "$M/$1")"
    sed 's/\r$//; s/$/\r/' > "$M/$1"
    echo "$1" >> "$M.list"
}
python3 "$SG/mkinf.py" "$W/vmdisp9x/vmdisp9x.inf" "$W/VMDISP9X.INF" "$W/INSTALL.TXT"
put "$W/VMDISP9X.INF" DRIVER/VMDISP9X.INF
put "$W/INSTALL.TXT" DRIVER/INSTALL.TXT
put "$W/sginst.exe" DRIVER/SGINST.EXE
put "$W/vmdisp9x/qemumini.drv" DRIVER/QEMUMINI.DRV
put "$W/vmdisp9x/qemumini.vxd" DRIVER/QEMUMINI.VXD
for f in vmhal9x vmdisp9x; do put "$W/vmhal9x/$f.dll" "DRIVER/$(echo $f | tr a-z A-Z).DLL"; done
for f in wined3d winedd wined8 wined9; do put "$W/wine9x/$f.dll" "DRIVER/$(echo $f | tr a-z A-Z).DLL"; done
# every file INSTALL.TXT copies must be on the media
for f in $(sed -n 's/^COPY\t\([^\r]*\)\r\{0,1\}$/\1/p' "$W/INSTALL.TXT"); do
    [ -f "$M/DRIVER/$f" ] || { echo "build.sh: INSTALL.TXT copies $f, which isn't staged" >&2; exit 1; }
done

text LICENSES/VMDISP9X.TXT < "$W/vmdisp9x/LICENSE"
text LICENSES/VMHAL9X.TXT < "$W/vmhal9x/LICENSE"
text LICENSES/WINE9X.TXT < "$W/wine9x/LICENSE"
text LICENSES/LGPL21.TXT < /usr/share/common-licenses/LGPL-2.1
text LICENSES/NOCRT.TXT < "$W/wine9x/nocrt/licence.txt"
text LICENSES/PTHRD9X.TXT < "$W/wine9x/pthread9x/licence.txt"
text LICENSES/REGEX.TXT < "$W/vmhal9x/regex/LICENSE"
text LICENSES/SGINST.TXT < /usr/share/common-licenses/GPL-3

# --- the corresponding source -------------------------------------------------------------------------
# Each commit's tree with its submodules (not the docs/ folders: screenshots and a PDF, no source)
S="$W/src/$NAME-src"
mkdir -p "$S"
for r in "vmdisp9x $VMDISP9X_COMMIT" "vmhal9x $VMHAL9X_COMMIT" "wine9x $WINE9X_COMMIT"; do
    set -- $r
    git -C "$W/$1" archive --format=tar --prefix="$1/" "$2" -- . ':(exclude)docs' | tar -x -C "$S"
    git -C "$W/$1" submodule --quiet foreach 'echo "$sm_path $sha1"' | while read -r p c; do
        git -C "$W/$1/$p" archive --format=tar --prefix="$1/$p/" "$c" | tar -x -C "$S"
    done
done
mkdir -p "$S/wsh-pve-build"
cp "$SG/Dockerfile" "$SG/build.sh" "$SG/check_media.py" "$SG/mkinf.py" "$SG/sginst.c" "$SG/upstream.env" "$S/wsh-pve-build/"
# cp keeps the build context's modes, which depend on the checkout (a Windows client sends every file
# as 0755): the same modes everywhere, so the tarball's (and the ISO's) bytes don't
chmod 0644 "$S/wsh-pve-build/"*
tar -C "$W/src" --sort=name --mtime="@$EPOCH" --owner=0 --group=0 --numeric-owner -cf - "$NAME-src" \
    | gzip -n -9 > "$OUT/$NAME-src.tar.gz"
put "$OUT/$NAME-src.tar.gz" SOURCE/SG${V}SRC.TGZ

# --- the texts ---------------------------------------------------------------------------------------
c7() { printf %.7s "$1"; }
TOOLS="$($CC --version | head -1), $(i686-w64-mingw32-ld --version | head -1), $(nasm -v | head -1),
Open Watcom 1.9 ($(basename "$OW_URL"), sha256 $OW_SHA256), $(python3 --version),
$(xorriso -version 2>/dev/null | head -1); Debian 13 (trixie) image of wsh-pve's retro-drivers/softgpu/Dockerfile"
text SOURCES.TXT <<EOF
SoftGPU's guest components for Windows 98 on qemu-3dfx, media $V, built from source by wsh-pve
(https://github.com/hwinther/wsh-pve, retro-drivers/softgpu/)

VMDisp9x  ${VMDISP9X_URL%.git}  commit $VMDISP9X_COMMIT  (MIT)
VMHAL9x   ${VMHAL9X_URL%.git}  commit $VMHAL9X_COMMIT  (MIT)
Wine9x    ${WINE9X_URL%.git}  commit $WINE9X_COMMIT  (LGPL-2.1-or-later)
  with the submodules these commits pin: nocrt (MIT-0), pthread9x (see LICENSES\\PTHRD9X.TXT),
  tiny-regex-c (public domain), fixlink (a build tool, not on this disc)
SGINST.EXE: wsh-pve's (GPL-3.0, LICENSES\\SGINST.TXT)

The complete corresponding source of every program on this disc is SOURCE\\SG${V}SRC.TGZ: the three
commits with their submodules (without their docs/ folders) and the build files that made this
disc (Dockerfile, build.sh, check_media.py, mkinf.py, sginst.c, upstream.env). The same file is
published next to this ISO as $NAME-src.tar.gz, an asset of the "media" release of
https://github.com/hwinther/wsh-pve; the build files are in that repository (retro-drivers/softgpu/),
and the sources at the upstream addresses above.

Built with: $TOOLS
EOF

text README.TXT <<EOF
SoftGPU for Windows 98 on qemu-3dfx (media $V, from wsh-pve's retro driver pack)

Direct3D 6 to 9 and OpenGL through the host's GPU in a Windows 98 SE guest of wsh-pve's qemu-3dfx
QEMU (PVE: vga: std,mesa=1), with JHRobotics' SoftGPU components, built from source:

  VMDisp9x ($(c7 $VMDISP9X_COMMIT))  display driver for QEMU's std VGA (QEMUMINI.DRV, .VXD)
  VMHAL9x ($(c7 $VMHAL9X_COMMIT))   its DirectDraw HAL; sends DirectDraw, Direct3D 8 and 9 to WineD3D
  Wine9x ($(c7 $WINE9X_COMMIT))    WineD3D 1.7.55 (WINED3D.DLL; WINEDD.DLL, WINED8.DLL, WINED9.DLL)

WineD3D draws with OpenGL, and Windows' OPENGL32.DLL hands OpenGL to the installable client driver
the display driver names: QMFXGL32.DLL of qemu-3dfx's guest drivers, which passes it to the host.

Install (Windows 98 SE, desktop up, the std VGA working as "Standard PCI Graphics Adapter"):

 1. From the qemu-3dfx-drivers-<rev> release of wsh-pve whose revision the host's QEMU names
    (qemu-system-x86_64-3dfx --version), copy QMFXGL32.DLL and FXMEMMAP.VXD to C:\\WINDOWS\\SYSTEM.
 2. Run DRIVER\\SGINST.EXE from this disc (/MODE:32,1024,768 sets the desktop's mode; /D:<dir>
    copies the two files of step 1 from <dir>; /Q without the closing message).
    Or by hand: Device Manager, the display adapter, Update Driver, "Have Disk", DRIVER\\ (the INF
    is set up as SoftGPU's installer sets it up for its QEMU-3dfx profile).
 3. Restart Windows.

Programs that load Windows' DDRAW.DLL (Direct3D 6 and 7) get WineD3D through VMHAL9x. Direct3D 8
and 9 games need Microsoft's DirectX 8.1 or 9.0c runtime installed from your own media (it is not
on this disc); VMHAL9x then sends D3D8.DLL and D3D9.DLL to WineD3D. Full screen only for 3D (the
frame is shown by QEMU's console, not in a window on the desktop). Not on this disc: Mesa9x (the
software renderer; on qemu-3dfx the host draws), OpenGlide9x (qemu-3dfx has Glide), SoftGPU's
installer and every Microsoft file it bundles.

Licences: LICENSES\\ (MIT for VMDisp9x and VMHAL9x, LGPL-2.1 for Wine9x, GPL-3.0 for SGINST.EXE).
Source: SOURCES.TXT.
EOF

# --- check, then the ISO -------------------------------------------------------------------------------
python3 "$SG/check_media.py" --built "$W" "$M"
find "$M" -exec touch -h -d "@$EPOCH" {} +
rm -f "$OUT/$NAME.iso"
xorriso -as mkisofs -quiet -iso-level 1 -J -r -V "SOFTGPU$V" -o "$OUT/$NAME.iso" \
    --modification-date="$(date -u -d "@$EPOCH" +%Y%m%d%H%M%S00)" "$M" 2> "$W/xorriso.log" \
    || { cat "$W/xorriso.log"; exit 1; }
python3 "$SG/check_media.py" --list "$OUT/$NAME.iso" > "$OUT/CONTENTS.txt"
(cd "$OUT" && sha256sum "$NAME.iso" "$NAME-src.tar.gz" > SHA256SUMS)
cat "$OUT/CONTENTS.txt" "$OUT/SHA256SUMS"
