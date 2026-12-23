#!/bin/sh
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-3.0-only
#
# Cross-builds Wafer Deep for Solaris 9/10 and Solaris 8 and puts both binaries
# on a CD with the source and build.sh. Runs in a Debian container with make,
# genisoimage and the toolchains from e2e/sparc/toolchain unpacked in $W/tc:
#   $W/tc/x75    cross GCC 7.5.0 for sparc-sun-solaris2.9 (runs on Solaris 9 and 10)
#   $W/tc/x75s8  cross GCC 7.5.0 for sparc-sun-solaris2.8
#   $W/sysroot-x11-sol9, $W/sysroot-x11-sol8   from cross/sysroot-x11.sh
#     W=/w sh cross/build-cd.sh /w/waferdeep.iso
# The CD: /build.sh, /src, /README.md, /bin/waferdeep-sol9, /bin/waferdeep-sol8.
set -eu
W=${W:-/w}
ISO=${1:-$W/waferdeep.iso}
here=$(cd "$(dirname "$0")/.." && pwd)
out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
mkdir -p "$out/bin"
build() { # tc triplet sysroot name
    make -s -C "$here" solaris SOL_CC="$W/tc/$1/bin/$2-gcc" SOL_SYSROOT="$W/$3" SOL_OUT="$out/bin/$4"
    "$W/tc/$1/bin/$2-strip" "$out/bin/$4"
    echo "$4: $(wc -c < "$out/bin/$4") bytes"
}
build x75 sparc-sun-solaris2.9 sysroot-x11-sol9 waferdeep-sol9
build x75s8 sparc-sun-solaris2.8 sysroot-x11-sol8 waferdeep-sol8
genisoimage -quiet -R -V WAFERDEEP -o "$ISO" -graft-points \
    build.sh="$here/build.sh" README.md="$here/README.md" src="$here/src" bin="$out/bin"
ls -l "$ISO"
