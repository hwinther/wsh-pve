#!/bin/sh
# Builds the guests of the x86 display matrix into $1 (the build stage of e2e/display/Dockerfile),
# from Debian packages and this directory only:
#
#   DISPTEST.COM  the DOS test program (disptest.asm, nasm); the matrix puts it on a FreeDOS boot floppy
#   vmlinuz       Debian's kernel (linux-image-amd64)
#   initrd.gz     busybox, kmstest (kmstest.c, static), the DRM modules and guest-init.sh as /init
#   versions.txt  what went in
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1
mkdir -p "$out"

nasm -f bin -o "$out/DISPTEST.COM" "$here/disptest.asm"

kver=$(ls /lib/modules | head -n 1)
cp "/boot/vmlinuz-$kver" "$out/vmlinuz"

root=$(mktemp -d)
mkdir -p "$root/bin" "$root/proc" "$root/sys" "$root/dev" "$root/mods/ko"
cp /bin/busybox "$root/bin/busybox"
cp "$here/guest-init.sh" "$root/init"
chmod 755 "$root/init"
gcc -static -Os -Wall -o "$root/bin/kmstest" "$here/kmstest.c"

# One load list per DRM driver the matrix uses (display_matrix.py, DRIVERS): its dependencies first
# (modprobe --show-depends), each module decompressed so busybox insmod can load it. The cirrus
# driver is `cirrus` up to Linux 6.14 and `cirrus-qemu` from 6.15; whichever this kernel has.
for top in bochs cirrus cirrus-qemu vmwgfx qxl virtio-gpu; do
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
[ -f "$root/mods/cirrus-qemu.list" ] || [ ! -f "$root/mods/cirrus.list" ] || cp "$root/mods/cirrus.list" "$root/mods/cirrus-qemu.list"

(cd "$root" && find . | cpio -o -H newc --quiet | gzip -9) > "$out/initrd.gz"

{
    echo "kernel: $kver ($(dpkg-query -W -f '${Version}' "linux-image-$kver"))"
    echo "busybox-static: $(dpkg-query -W -f '${Version}' busybox-static)"
    echo "nasm: $(dpkg-query -W -f '${Version}' nasm)"
    echo "gcc: $(dpkg-query -W -f '${Version}' gcc)"
    echo "DRM module lists: $(cd "$root/mods" && ls ./*.list | sed 's|^\./||; s|\.list$||' | tr '\n' ' ')"
    echo "DISPTEST.COM: $(wc -c < "$out/DISPTEST.COM") bytes, sha256 $(sha256sum "$out/DISPTEST.COM" | cut -d' ' -f1)"
} > "$out/versions.txt"
rm -rf "$root"
cat "$out/versions.txt"
