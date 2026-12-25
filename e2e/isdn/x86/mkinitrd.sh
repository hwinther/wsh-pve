#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# mkinitrd.sh <out.cpio.gz> <kernel version>: a busybox initramfs with mISDN, hfcpci and isdn-te-test
# Run it in a container with the kernel's modules at /hostmod and a static busybox at
# /hostbin/busybox, for example on an Ubuntu 24.04 host (kernel 6.8, busybox-static):
#   docker run --rm -v "$PWD":/w -v /lib/modules:/hostmod:ro -v /usr/bin:/hostbin:ro \
#     <image with gcc, zstd and gzip> /w/mkinitrd.sh /w/initrd.gz "$(uname -r)"
set -e
OUT=$1; KV=$2; D=$(dirname "$0")
T=$(mktemp -d)
mkdir -p $T/bin $T/lib $T/proc $T/sys $T/dev
cp /hostbin/busybox $T/bin/busybox
for m in mISDN/mISDN_core hardware/mISDN/hfcpci; do
  zstd -q -d -c /hostmod/$KV/kernel/drivers/isdn/$m.ko.zst > $T/lib/$(basename $m).ko
done
gcc -static -O2 -Wall -o $T/bin/isdn-te-test $D/isdn-te-test.c
cp $D/init $T/init; chmod +x $T/init
(cd $T && find . | /hostbin/busybox cpio -o -H newc 2>/dev/null | gzip -9) > $OUT
rm -rf $T
echo "$OUT: $(stat -c %s $OUT) bytes"
