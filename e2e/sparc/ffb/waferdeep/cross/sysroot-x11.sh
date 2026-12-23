#!/bin/sh
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-3.0-only
#
# Adds OpenWindows (X11) and Sun OpenGL to a copy of a toolchain sysroot
# (e2e/sparc/toolchain/mksysroot.sh), so the cross GCC can link Wafer Deep.
# The packages come straight out of the install media with bsdtar: no loop
# mounts, no root. Nothing here is Sun-made; the result stays on the lab host.
#
#   sysroot-x11.sh 9 /w/gcc/sysroot /w/out/sysroot-x11-sol9
#   sysroot-x11.sh 8 /w/gcc/sysroot-sol8 /w/out/sysroot-x11-sol8
#
# Media (override with ISO9, ISO8, ISO8B, ISO8S):
#   Solaris 9: the DVD (Solaris_9/Product: SUNWxwinc SUNWxwplt SUNWxwrtl SUNWxwice SUNWaudh; SW_Supp_CD/OpenGL_1.2.2: SUNWglh SUNWglrt)
#   Solaris 8 1/01: software CD 1 (SUNWxwplt SUNWxwrtl SUNWxwice), CD 2 (SUNWxwinc SUNWaudh), the supplement CD (OpenGL_1.2.1)
# Needs bsdtar (libarchive-tools), bzip2, cpio, unzip, gzip.
set -eu
REL=$1 BASE=$2 OUT=$3
OS=${OS:-/mnt/os/iso}
case $REL in
9) X="${ISO9:-$OS/SOL_9_SPARC_DVD.iso}:Solaris_9/Product:SUNWxwinc SUNWxwplt SUNWxwrtl SUNWxwice SUNWaudh"
   GL="${ISO9:-$OS/SOL_9_SPARC_DVD.iso}:SW_Supp_CD/OpenGL_1.2.2/Product:SUNWglh SUNWglrt" ;;
8) X="${ISO8:-$OS/sun-solaris-8-0101-software-cd1-sparc.iso}:Solaris_8/Product:SUNWxwplt SUNWxwrtl SUNWxwice
${ISO8B:-$OS/sun-solaris-8-0101-software-cd2-sparc.iso}:Solaris_8/Product:SUNWxwinc SUNWaudh"
   GL="${ISO8S:-$OS/sun-solaris-8-0101-software-supplement-sparc.iso}:OpenGL_1.2.1/Product:SUNWglh SUNWglrt" ;;
*) echo "REL must be 8 or 9" >&2; exit 1 ;;
esac
rm -rf "$OUT"; mkdir -p "$OUT"
cp -a "$BASE"/. "$OUT"/
chmod -R u+rwX "$OUT"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT

# One package: its files (relative to BASEDIR) into $OUT$BASEDIR, then the pkgmap's links.
unpack() { # dir-of-package
    P=$1
    B=$(sed -n 's/^BASEDIR=//p' "$P/pkginfo"); B=${B:-/}
    D=$OUT$B; mkdir -p "$D"
    if [ -f "$P/archive/none.bz2" ]; then (cd "$D" && bzip2 -dc "$P/archive/none.bz2" | cpio -idmu --quiet 2>/dev/null)
    elif [ -f "$P/archive/none" ] && [ "$(head -c 2 "$P/archive/none")" = PK ]; then (cd "$D" && unzip -qo "$P/archive/none")
    elif [ -f "$P/archive/none.Z" ]; then (cd "$D" && gzip -dc "$P/archive/none.Z" | cpio -idmu --quiet 2>/dev/null)
    elif [ -f "$P/archive/none" ]; then (cd "$D" && cpio -idmu --quiet < "$P/archive/none" 2>/dev/null)
    elif [ -f "$P/reloc.cpio.Z" ]; then (cd "$T" && rm -rf rc && mkdir rc && cd rc && gzip -dc "$P/reloc.cpio.Z" | cpio -idmu --quiet 2>/dev/null; cp -a "$T"/rc/reloc/. "$D"/ 2>/dev/null || cp -a "$T"/rc/. "$D"/)
    fi
    [ -d "$P/reloc" ] && cp -a "$P/reloc/." "$D"/
    # symbolic (s) and hard (l) links from the pkgmap: "1 s none path=target"
    awk '$2 == "s" || $2 == "l" { print $2, $4 }' "$P/pkgmap" | while read -r kind spec; do
        path=${spec%%=*} target=${spec#*=}
        case $path in /*) dst=$OUT$path ;; *) dst=$D/$path ;; esac
        mkdir -p "$(dirname "$dst")"
        [ -e "$dst" ] || [ -L "$dst" ] && continue
        if [ "$kind" = s ]; then ln -s "$target" "$dst"
        else case $target in /*) src=$OUT$target ;; *) src=$D/$target ;; esac
             [ -e "$src" ] && ln "$src" "$dst" || true
        fi
    done
    echo "pkg $(basename "$P") -> $B"
}

printf '%s\n%s\n' "$X" "$GL" | while IFS=: read -r iso dir pkgs; do
    [ -n "$iso" ] || continue
    rm -rf "$T/m"; mkdir -p "$T/m"
    for p in $pkgs; do (cd "$T/m" && bsdtar xf "$iso" "$dir/$p"); done
    for p in $pkgs; do unpack "$T/m/$dir/$p"; done
done
chmod -R u+rwX "$OUT"
for f in usr/openwin/include/X11/Xlib.h usr/openwin/lib/libX11.so usr/openwin/lib/libGL.so; do
    ls -l "$OUT/$f"
done
ls "$OUT"/usr/openwin/share/include/GL/gl.h "$OUT"/usr/openwin/include/GL/gl.h 2>/dev/null || true
