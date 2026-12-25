#!/bin/sh
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-3.0-only
#
# Builds Wafer Deep on Solaris 8-10 with the system's GCC (Solaris 10's
# /usr/sfw/bin/gcc 3.4.3, or a native GCC from e2e/sparc/toolchain) against
# OpenWindows and Sun OpenGL (SUNWxwinc, SUNWglh, SUNWglrt). Works from a
# read-only CD:  sh /cdrom/waferdeep/build.sh /tmp/waferdeep
#   sh build.sh [output-file]      CC picks the compiler (gcc)
set -e
PATH=/usr/sfw/bin:/usr/ccs/bin:$PATH
export PATH

d=`dirname "$0"`
s=$d/src
exec "${CC:-gcc}" -O2 -std=gnu99 -Wall -I/usr/openwin/include -I/usr/openwin/share/include \
    -o "${1:-waferdeep}" "$s/world.c" "$s/mesh.c" "$s/player.c" "$s/play.c" "$s/save.c" \
    "$s/sfx.c" "$s/png.c" "$s/render.c" "$s/game.c" "$s/plat_x11.c" \
    -L/usr/openwin/lib -Wl,-R,/usr/openwin/lib -lGL -lX11 -lm
