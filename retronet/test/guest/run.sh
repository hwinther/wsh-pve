#!/bin/sh
# The dial-up guest as a VM on a node: QEMU with COM1 on a UNIX socket (what "serial0: socket" gives
# a Proxmox VE VM), and the node's relay, modem-relay as wsh-retronet-modem@.service runs it
# (packages/wsh-retronet), from that socket to the gateway's modem socket (/run/wsh-retro/modem, a
# shared volume here). Debian's QEMU has no modemctl, so the line stays up as with a plain
# "serial0: socket". Prints the guest's results; exit code 0 when the guest got an address from the
# pool and fetched the page, and so did each call of MORE (number/user/password[/pppd option], comma
# separated: the login numbers).
set -u
SOCK=/run/wsh-retro/modem/modem.sock
rm -f /tmp/serial0 /tmp/console.log
accel=tcg; [ -w /dev/kvm ] && accel=kvm
# MODEMCTL=1 (a QEMU with modemctl, e.g. pve-qemu's; QEMU= its path): the port carries DTR, and the
# guest makes a terminal call to BBS (with BANNER) after the PPP call and hangs it up by closing it.
# CARRIER=1 too (modemctl-carrier, "serialN: socket,modemctl=1,carrier=1"): the relay gives the
# guest the modem's DCD; the first PPP call waits for it (pppd's "modem"), and a call to FAR (with
# FARBANNER), a BBS that hangs up by itself, must end with NO CARRIER and DCD off
modemctl='' bbs='' firmware='' far=''
if [ "${MODEMCTL:-0}" = 1 ]; then
  modemctl=,modemctl=on,modemctl-wait=on
  bbs="dial.bbs=${BBS:?} dial.banner=${BANNER:?}"
fi
if [ "${CARRIER:-0}" = 1 ]; then
  modemctl=$modemctl,modemctl-carrier=on
  far="dial.carrier=1 dial.far=${FAR:?} dial.farbanner=${FARBANNER:?}"
fi
export CARRIER=${CARRIER:-0}
# a QEMU from a build directory finds its firmware in pc-bios/ beside it
[ -n "${QEMU:-}" ] && [ -d "${QEMU%/*}/pc-bios" ] && firmware="-L ${QEMU%/*}/pc-bios"
# shellcheck disable=SC2086 # $firmware is empty or two words
timeout 300 "${QEMU:-qemu-system-x86_64}" $firmware -accel $accel -m 256 -display none -no-reboot -nic none \
  -chardev socket,id=serial0,path=/tmp/serial0,server=on,wait=off$modemctl -device isa-serial,chardev=serial0 \
  -chardev file,id=con,path=/tmp/console.log -device isa-serial,chardev=con \
  -kernel /guest/vmlinuz -initrd /guest/initrd.gz \
  -append "console=ttyS1 quiet panic=-1 dial.num=${NUM:-5555} dial.url=${URL:?} dial.expect=${EXPECT:?} dial.pool=${POOL:?} dial.gw=${GW:?} ${MORE:+dial.more=$MORE} $bbs $far" &
qemu=$!
i=0; while [ ! -S /tmp/serial0 ] && [ $i -lt 100 ]; do sleep 0.1; i=$((i+1)); done
# the relay on the node
modem-relay /tmp/serial0 "UNIX-CONNECT:$SOCK" &
relay=$!
s=$(date +%s)
wait $qemu
echo "# the guest ran $(( $(date +%s) - s )) s ($accel)"
kill $relay 2>/dev/null
grep '^GUEST:' /tmp/console.log | sed 's/^/# /'
grep -q '^GUEST: ADDRESS-IN-POOL yes' /tmp/console.log \
  && grep -q '^GUEST: PEER-IS-GATEWAY yes' /tmp/console.log \
  && grep -q '^GUEST: DNS-IS-GATEWAY yes' /tmp/console.log \
  && grep -q '^GUEST: FETCH OK' /tmp/console.log \
  && { [ -z "$bbs" ] || { grep -q '^GUEST: BBS CONNECTED' /tmp/console.log && grep -q '^GUEST: BBS REDIAL OK' /tmp/console.log; }; } \
  && { [ -z "$far" ] || { grep -q '^GUEST: CARRIER PPP OK' /tmp/console.log && grep -q '^GUEST: FAR DCD BEFORE off' /tmp/console.log \
    && grep -q '^GUEST: FAR DCD CONNECTED on' /tmp/console.log && grep -q '^GUEST: FAR NO CARRIER' /tmp/console.log \
    && grep -q '^GUEST: FAR DCD AFTER off' /tmp/console.log; }; } \
  && for call in $(echo "${MORE:-}" | tr , ' '); do grep -q "^GUEST: CALL ${call%%/*} OK" /tmp/console.log || exit 1; done
