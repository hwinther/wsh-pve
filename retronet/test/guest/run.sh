#!/bin/sh
# The dial-up guest as a VM on a node: QEMU with COM1 on a UNIX socket (what "serial0: socket" gives
# a Proxmox VE VM), and the node's relay, the command of wsh-retronet-modem@.service (packages/wsh-retronet), from
# that socket to the gateway's modem socket (/run/wsh-retro/modem, a shared volume here). Prints the
# guest's results; exit code 0 when the guest got an address from the pool and fetched the page.
set -u
SOCK=/run/wsh-retro/modem/modem.sock
rm -f /tmp/serial0 /tmp/console.log
accel=tcg; [ -w /dev/kvm ] && accel=kvm
timeout 300 qemu-system-x86_64 -accel $accel -m 256 -display none -no-reboot -nic none \
  -chardev socket,id=serial0,path=/tmp/serial0,server=on,wait=off -device isa-serial,chardev=serial0 \
  -chardev file,id=con,path=/tmp/console.log -device isa-serial,chardev=con \
  -kernel /guest/vmlinuz -initrd /guest/initrd.gz \
  -append "console=ttyS1 quiet panic=-1 dial.num=${NUM:-5555} dial.url=${URL:?} dial.expect=${EXPECT:?} dial.pool=${POOL:?} dial.gw=${GW:?}" &
qemu=$!
i=0; while [ ! -S /tmp/serial0 ] && [ $i -lt 100 ]; do sleep 0.1; i=$((i+1)); done
# the relay on the node
socat UNIX-CONNECT:/tmp/serial0 "UNIX-CONNECT:$SOCK" &
relay=$!
s=$(date +%s)
wait $qemu
echo "# the guest ran $(( $(date +%s) - s )) s ($accel)"
kill $relay 2>/dev/null
grep '^GUEST:' /tmp/console.log | sed 's/^/# /'
grep -q '^GUEST: ADDRESS-IN-POOL yes' /tmp/console.log \
  && grep -q '^GUEST: PEER-IS-GATEWAY yes' /tmp/console.log \
  && grep -q '^GUEST: DNS-IS-GATEWAY yes' /tmp/console.log \
  && grep -q '^GUEST: FETCH OK' /tmp/console.log
