#!/bin/sh
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-3.0-only
#
# Cross-builds Wafer Deep for 64-bit Windows with Debian's mingw-w64
# (gcc-mingw-w64-x86-64): one static waferdeep.exe on the Win32 + WGL + waveOut
# platform layer (src/plat_win32.c). It needs no MinGW runtime DLLs: the check
# below fails the build if it imports anything but Windows' own DLLs.
#   sh build-win.sh [output-file]      CC and OBJDUMP pick the tools
set -eu
d=$(cd "$(dirname "$0")" && pwd)
s=$d/src
exe=${1:-waferdeep.exe}
CC=${CC:-x86_64-w64-mingw32-gcc}
OBJDUMP=${OBJDUMP:-x86_64-w64-mingw32-objdump}
"$CC" -O2 -std=gnu99 -Wall -Wextra -Wvla -Wdeclaration-after-statement -Wno-unused-parameter \
    -static -mwindows -s -o "$exe" "$s/world.c" "$s/mesh.c" "$s/player.c" "$s/play.c" "$s/save.c" \
    "$s/sfx.c" "$s/png.c" "$s/render.c" "$s/game.c" "$s/plat_win32.c" \
    -lopengl32 -lgdi32 -lwinmm -luser32 -lkernel32 -lm
dlls=$("$OBJDUMP" -p "$exe" | sed -n 's/^\tDLL Name: //p' | tr '[:lower:]' '[:upper:]' | sort | tr '\n' ' ')
for dll in $dlls; do
    case $dll in
    KERNEL32.DLL | USER32.DLL | GDI32.DLL | OPENGL32.DLL | WINMM.DLL | MSVCRT.DLL | API-MS-WIN-CRT-*) ;;
    *)
        echo "build-win.sh: $exe imports $dll (only Windows' own DLLs are allowed)" >&2
        exit 1
        ;;
    esac
done
echo "build-win.sh: ok $exe ($(wc -c < "$exe") bytes, imports $dlls)"
