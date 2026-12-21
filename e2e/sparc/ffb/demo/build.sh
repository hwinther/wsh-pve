#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# sh /path/to/build.sh [output-file]
set -e
PATH=/usr/sfw/bin:/usr/ccs/bin:$PATH
export PATH

source_dir=`dirname "$0"`
exec "${CC:-gcc}" -m32 -O2 -Wall -I/usr/openwin/include -I/usr/openwin/share/include \
    -o "${1:-ffb-demo}" "$source_dir/ffb-demo.c" "$source_dir/music.c" "$source_dir/scenes.c" \
    -L/usr/openwin/lib -Wl,-R,/usr/openwin/lib -lGL -lX11 -lm
