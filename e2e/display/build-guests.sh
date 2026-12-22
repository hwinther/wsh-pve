#!/bin/sh
# Builds the guests of the x86 display matrix into $1 (the build stage of e2e/display/Dockerfile),
# from Debian packages and this directory only:
#
#   DISPTEST.COM  the DOS test program (disptest.asm, nasm); the matrix puts it on a FreeDOS boot floppy
#   WINTEST.EXE   the ReactOS test program (wintest.c, mingw-w64 i686); the matrix puts it on a floppy
#   vmlinuz       Debian's kernel (linux-image-amd64)
#   initrd.gz     busybox, kmstest (kmstest.c) and fbtest (fbtest.c), static, the DRM and fbdev
#                 modules and guest-init.sh as /init
#   versions.txt  what went in
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1
mkdir -p "$out"

nasm -f bin -o "$out/DISPTEST.COM" "$here/disptest.asm"
i686-w64-mingw32-gcc -Os -Wall -Wextra -mwindows -o "$out/WINTEST.EXE" "$here/wintest.c" -lgdi32 -luser32
i686-w64-mingw32-strip "$out/WINTEST.EXE"

kver=$(ls /lib/modules | head -n 1)
cp "/boot/vmlinuz-$kver" "$out/vmlinuz"

root=$(mktemp -d)
mkdir -p "$root/bin" "$root/proc" "$root/sys" "$root/dev" "$root/mods/ko"
cp /bin/busybox "$root/bin/busybox"
cp "$here/guest-init.sh" "$root/init"
chmod 755 "$root/init"
gcc -static -Os -Wall -o "$root/bin/kmstest" "$here/kmstest.c"
gcc -static -Os -Wall -o "$root/bin/fbtest" "$here/fbtest.c"

# One load list per DRM driver the matrix uses (display_matrix.py, DRIVERS) and per fbdev driver
# (FB_CASES: cirrusfb, vga16fb; vesafb is built into Debian's kernel): its dependencies first
# (modprobe --show-depends), each module decompressed so busybox insmod can load it. The cirrus
# driver is `cirrus` up to Linux 6.14 and `cirrus-qemu` from 6.15; whichever this kernel has.
for top in bochs cirrus cirrus-qemu vmwgfx qxl virtio-gpu cirrusfb vga16fb; do
    modprobe -S "$kver" --show-depends "$top" > /tmp/deps 2>/dev/null || continue
    : > "$root/mods/$top.list"
    while read -r kind path rest; do
        [ "$kind" = insmod ] || continue
        name=$(basename "$path")
        name=${name%.xz}
        name=${name%.zst}
        if [ ! -f "$root/mods/ko/$name" ]; then
            case "$path" in
                *.xz) xz -dc "$path" > "$root/mods/ko/$name" ;;
                *.zst) zstd -dc "$path" > "$root/mods/ko/$name" ;;
                *) cp "$path" "$root/mods/ko/$name" ;;
            esac
        fi
        echo "/mods/ko/$name $rest" >> "$root/mods/$top.list"
    done < /tmp/deps
done
# uvesafb calls v86d (Debian's package) to run the video BIOS: it and its libraries
if [ -x /sbin/v86d ]; then
    mkdir -p "$root/sbin"
    cp /sbin/v86d "$root/sbin/v86d"
    for lib in $(ldd /sbin/v86d 2>/dev/null | grep -o '/[^ ]*'); do
        mkdir -p "$root$(dirname "$lib")"
        cp -L "$lib" "$root$lib"
    done
    modprobe -S "$kver" --show-depends uvesafb > /tmp/deps 2>/dev/null && {
        : > "$root/mods/uvesafb.list"
        while read -r kind path rest; do
            [ "$kind" = insmod ] || continue
            name=$(basename "$path"); name=${name%.xz}; name=${name%.zst}
            [ -f "$root/mods/ko/$name" ] || xz -dc "$path" > "$root/mods/ko/$name"
            echo "/mods/ko/$name $rest" >> "$root/mods/uvesafb.list"
        done < /tmp/deps
    }
fi
[ -f "$root/mods/cirrus-qemu.list" ] || [ ! -f "$root/mods/cirrus.list" ] || cp "$root/mods/cirrus.list" "$root/mods/cirrus-qemu.list"

(cd "$root" && find . | cpio -o -H newc --quiet | gzip -9) > "$out/initrd.gz"

{
    echo "kernel: $kver ($(dpkg-query -W -f '${Version}' "linux-image-$kver"))"
    echo "busybox-static: $(dpkg-query -W -f '${Version}' busybox-static)"
    echo "nasm: $(dpkg-query -W -f '${Version}' nasm)"
    echo "gcc: $(dpkg-query -W -f '${Version}' gcc)"
    echo "v86d: $(dpkg-query -W -f '${Version}' v86d 2>/dev/null || echo none)"
    echo "fbdev: $(grep -E '^CONFIG_FB_(VESA|CIRRUS|VGA16|UVESA)=' "/boot/config-$kver" | tr '\n' ' ')"
    echo "DRM module lists: $(cd "$root/mods" && ls ./*.list | sed 's|^\./||; s|\.list$||' | tr '\n' ' ')"
    echo "DISPTEST.COM: $(wc -c < "$out/DISPTEST.COM") bytes, sha256 $(sha256sum "$out/DISPTEST.COM" | cut -d' ' -f1)"
    echo "mingw-w64: $(dpkg-query -W -f '${Version}' gcc-mingw-w64-i686-win32)"
    echo "WINTEST.EXE: $(wc -c < "$out/WINTEST.EXE") bytes, sha256 $(sha256sum "$out/WINTEST.EXE" | cut -d' ' -f1)"
} > "$out/versions.txt"
rm -rf "$root"
cat "$out/versions.txt"
