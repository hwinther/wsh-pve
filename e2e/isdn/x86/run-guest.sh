#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# run-guest.sh <qemu-system-x86_64> <kernel> <initrd.gz> <TE socket> [isdn-te-test args, comma separated]
# Boots the test initramfs with an hfc-s-pci on an exchange's line and powers off when the test is
# done. The test's lines and its exit status are on the serial console; the card's line and FIFO
# trace goes to hfc-trace.log; EXTRA adds kernel arguments (isdntest2=, ppphold=, ...). Examples:
#   run-guest.sh ./qemu-system-x86_64 vmlinuz initrd.gz /var/lib/wsh-isdn/lab-te.sock          # layer 2
#   run-guest.sh ./qemu-system-x86_64 vmlinuz initrd.gz /var/lib/wsh-isdn/lab-te.sock -c,2000,-s,5
set -e
QEMU=$1; KERNEL=$2; INITRD=$3; SOCK=$4; ARGS=${5:-}
accel=tcg; [ -w /dev/kvm ] && accel=kvm
exec timeout "${TIMEOUT:-120}" "$QEMU" -accel $accel -m 512 -nodefaults -nographic -serial stdio \
  -kernel "$KERNEL" -initrd "$INITRD" \
  -append "console=ttyS0 quiet isdntest=$ARGS hfcdebug=${HFCDEBUG:-0x1}${EXTRA:+ $EXTRA}" \
  -chardev socket,id=isdn0,path="$SOCK",server=off,reconnect-ms=2000 \
  -device hfc-s-pci,isdn=isdn0 \
  -D hfc-trace.log -trace 'hfc_s_pci_l1' -trace 'hfc_s_pci_line' -trace 'hfc_s_pci_b_act' -trace 'hfc_s_pci_b_hdlc'
