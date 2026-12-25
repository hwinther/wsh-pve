#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# mkinitrd.sh <out.cpio.gz> <kernel version>: a busybox initramfs with mISDN, hfcpci, isdn-te-test
# and pppd. Run it in a container with the kernel's modules at /hostmod and a static busybox at
# /hostbin/busybox, for example on an Ubuntu 24.04 host (kernel 6.8, busybox-static):
#   docker run --rm -v "$PWD":/w -v /lib/modules:/hostmod:ro -v /usr/bin:/hostbin:ro \
#     <image with gcc, zstd, gzip, cpio and ppp> /w/mkinitrd.sh /w/initrd.gz "$(uname -r)"
# pppd comes from the container, with the libraries it links (Debian 13's ppp 2.5 works).
set -e
OUT=$1; KV=$2; D=$(dirname "$0")
T=$(mktemp -d)
mkdir -p $T/bin $T/lib $T/proc $T/sys $T/dev
cp /hostbin/busybox $T/bin/busybox
for m in mISDN/mISDN_core hardware/mISDN/hfcpci; do
  zstd -q -d -c /hostmod/$KV/kernel/drivers/isdn/$m.ko.zst > $T/lib/$(basename $m).ko
done
zstd -q -d -c /hostmod/$KV/kernel/drivers/net/ppp/ppp_async.ko.zst > $T/lib/ppp_async.ko
gcc -static -O2 -Wall -o $T/bin/isdn-te-test $D/isdn-te-test.c
cp $D/init $T/init; chmod +x $T/init
mkdir -p $T/usr/sbin $T/etc/ppp $T/run $T/var
ln -s ../run $T/var/run
cp /usr/sbin/pppd $T/usr/sbin/pppd
for l in $(ldd /usr/sbin/pppd | grep -o '/[^ ]*'); do
  mkdir -p $T$(dirname $l); cp -L $l $T$l
done
# pppd 2.5 loads OpenSSL's legacy provider (MD4, for MS-CHAP) at start and exits without it
for p in /usr/lib/*/ossl-modules/legacy.so; do
  [ -f $p ] && { mkdir -p $T$(dirname $p); cp $p $T$p; }
done
: > $T/etc/ppp/options
cp $D/ip-up $T/etc/ppp/ip-up; chmod +x $T/etc/ppp/ip-up
(cd $T && find . | cpio -o -H newc 2>/dev/null | gzip -9) > $OUT
rm -rf $T
echo "$OUT: $(stat -c %s $OUT) bytes"
