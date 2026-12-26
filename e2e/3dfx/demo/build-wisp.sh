#!/bin/sh
# Builds wshdemo for wisp's framebuffer tier (e2e/wisp, kernel-fb): the software renderer
# (e2e/3dfx/soft) and the front end plat_wisp.c, static against the kernel's nolibc as wisp's PID 1
# is, into OUTDIR/wshdemo-ARCH. In the wisp image (e2e/wisp/Dockerfile: the cross compilers and
# linux-source):
#
#   e2e/3dfx/demo/build-wisp.sh ARCH OUTDIR [SYSROOT]      (ARCH: x86_64, sparc32, sparc64, aarch64)
#
# SYSROOT: the UAPI and nolibc headers to build with, a directory holding include/ or a
# sysroot.tar.xz from e2e/wisp/build.sh (out/ARCH/sysroot.tar.xz). Default: that file of the wisp
# tree next to this one when it is there, else the headers installed from the image's
# /usr/src/linux-source-*.tar.xz into WORK (default /tmp/wshdemo-wisp; reused by the next build).
#
# On an x86_64 host the x86_64 build then runs `wshdemo -headless -check` (the three parts drawn and
# their probe pixels checked, nothing shown), and every build is checked for being a static
# executable without an interpreter.
#
# Copyright (c) 2026 Hans Christian Winther-Sorensen
set -eu
[ $# -ge 2 ] || { sed -n '2,/^set -eu/{/^set -eu/d;s/^# \{0,1\}//;p}' "$0" >&2; exit 2; }
arch=$1 out=$2 sysroot=${3:-}
here=$(cd "$(dirname "$0")" && pwd)
top=$(cd "$here/../../.." && pwd)
fail() { echo "build-wisp.sh: FAIL $*" >&2; exit 1; }
case "$arch" in
x86_64) karch=x86_64 cc=gcc cflags="-m64" ;;
sparc32) karch=sparc cc=sparc64-linux-gnu-gcc cflags="-m32 -mcpu=v8" ;;
sparc64) karch=sparc64 cc=sparc64-linux-gnu-gcc cflags="-m64 -Wl,-z,max-page-size=8192" ;;
# the kernel's page size instead of the linker's 64 KiB default, as e2e/wisp/build.sh does for init
aarch64) karch=arm64 cc=aarch64-linux-gnu-gcc cflags="-Wl,-z,max-page-size=4096" ;;
*) fail "unknown architecture $arch (x86_64, sparc32, sparc64, aarch64)" ;;
esac
mkdir -p "$out"
work=${WORK:-/tmp/wshdemo-wisp}
mkdir -p "$work"

# The headers
[ -n "$sysroot" ] || [ ! -f "$top/e2e/wisp/out/$arch/sysroot.tar.xz" ] || sysroot=$top/e2e/wisp/out/$arch/sysroot.tar.xz
base=$work/$arch
inc=$base/sysroot/include
case "$sysroot" in
"")
	if [ ! -f "$inc/nolibc.h" ]; then
		ksrc=$work/linux
		if [ ! -f "$ksrc/Makefile" ]; then
			tarball=$(ls /usr/src/linux-source-*.tar.xz 2>/dev/null | sort -V | tail -n 1)
			[ -n "$tarball" ] || fail "no SYSROOT, no e2e/wisp/out/$arch/sysroot.tar.xz and no /usr/src/linux-source-*.tar.xz"
			mkdir -p "$ksrc"
			tar -xJf "$tarball" -C "$ksrc" --strip-components=1
		fi
		# as e2e/wisp/build.sh: the UAPI headers, then nolibc's into OUTPUT/sysroot/include next to them
		make -s -C "$ksrc" O="$base/kbuild" ARCH=$karch headers_install INSTALL_HDR_PATH="$base/sysroot"
		make -s -C "$ksrc/tools/include/nolibc" headers OUTPUT="$base/" >/dev/null
	fi
	;;
*.tar.xz)
	rm -rf "$base/sysroot"
	mkdir -p "$base/sysroot"
	tar -xJf "$sysroot" -C "$base/sysroot"
	;;
*)
	inc=$sysroot/include
	;;
esac
[ -f "$inc/nolibc.h" ] || fail "no nolibc.h in $inc"

# -nostdlib -nostdinc -static as wisp's init (and tools/testing/selftests/nolibc); libgcc where the
# compiler has it. -O2: the rasterizer's loops want speed more than size. -fno-math-errno makes
# __builtin_sqrt one instruction; -ffp-contract=off keeps aarch64 from fusing into FMA, so every
# architecture computes the same frame.
# SOFT_FIXED: the fixed-point set-up of soft.c, for an emulated CPU. Against the float version, over
# 600 frames of each part at 320x240 (-bench 600), 99.9% of the cube's pixels are identical, 99.3% of the
# tunnel's and 97.9% of the plasma's, and nearly all the others differ by one step of 255 in a channel;
# 0.0007% of the tunnel's differ by more than 8 (pixels on triangle edges, 13 in the worst frame).
libgcc=$($cc $cflags -print-libgcc-file-name 2>/dev/null || true)
[ -f "$libgcc" ] || libgcc=
bin=$out/wshdemo-$arch
# shellcheck disable=SC2086
$cc $cflags -O2 -std=gnu99 -static -nostdlib -nostdinc -s -fno-asynchronous-unwind-tables -fno-ident \
	-fno-stack-protector -fno-math-errno -ffp-contract=off -Wall -Wextra -Wno-unused-parameter \
	-DSOFT_HEADER='"demo.h"' -DSOFT_FIXED=1 -I"$here" -I"$inc" -o "$bin" \
	"$here/demo.c" "$here/music.c" "$here/plat_wisp.c" "$top/e2e/3dfx/soft/soft.c" "$top/e2e/3dfx/soft/fbdev.c" $libgcc

# static, no interpreter: the ELF program headers have no PT_INTERP (3) and no PT_DYNAMIC (2)
python3 - "$bin" <<'EOF' || fail "$bin is not a static executable"
import struct, sys
data = open(sys.argv[1], "rb").read()
wide, order = data[4] == 2, "<" if data[5] == 1 else ">"
assert data[:4] == bytes([127]) + b"ELF", "not an ELF file"
assert struct.unpack_from(order + "H", data, 16)[0] == 2, "not an executable (ET_EXEC)"
if wide:
    phoff, phentsize, phnum = struct.unpack_from(order + "Q", data, 32)[0], *struct.unpack_from(order + "HH", data, 54)
else:
    phoff, phentsize, phnum = struct.unpack_from(order + "I", data, 28)[0], *struct.unpack_from(order + "HH", data, 42)
types = [struct.unpack_from(order + "I", data, phoff + i * phentsize)[0] for i in range(phnum)]
assert 2 not in types and 3 not in types, f"program header types {types}"
EOF
echo "build-wisp.sh: ok $bin ($(wc -c < "$bin") bytes)"

if [ "$arch" = x86_64 ] && [ "$(uname -m)" = x86_64 ]; then
	"$bin" -headless -check > "$work/check.log" 2>&1 || { cat "$work/check.log"; fail "wshdemo -headless -check"; }
	grep "CHECK part=" "$work/check.log"
	echo "build-wisp.sh: ok wshdemo -headless -check on the build host"
fi
