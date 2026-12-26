#!/bin/bash
# isp-vm.sh: the FreeBSD ISP as a VM on a node would run (qemu-server's freebsd411-isp profile), in a
# container on the retro network. Its NIC is bridged to the container's (which has no address of its
# own then), and COM1 and COM2 are sockets with the modem control lines, each relayed to the gateway's
# answering line by the node's modem-relay, as `wsh-retronet answer VMID 5570 --serial
# serial0,serial1` sets it up. The disk is read only: what the guest writes is gone at the end.
set -eu
DISK=${DISK:-/disk.raw} NUMBER=${ISP_NUMBER:-5570} RUN=/run/isp-vm
mkdir -p $RUN
ip link add br0 type bridge
ip addr flush dev eth0
ip link set eth0 master br0
ip tuntap add tap0 mode tap
ip link set tap0 master br0
ip link set eth0 up; ip link set tap0 up; ip link set br0 up
accel=tcg; [ -w /dev/kvm ] && accel=kvm
modem=server=on,wait=off,modemctl=on,modemctl-wait=on,modemctl-carrier=on
qemu-system-x86_64 -machine pc,accel=$accel -cpu pentium3 -m 256 -vga std -display none -nodefaults -boot order=c \
	-netdev tap,id=net0,ifname=tap0,script=no,downscript=no -device i82557b,netdev=net0,mac=52:54:00:55:70:01 \
	-device lsi,id=scsihw0 -drive "if=none,id=drive-scsi0,format=raw,file=$DISK,snapshot=on" \
	-device scsi-hd,bus=scsihw0.0,scsi-id=0,drive=drive-scsi0 \
	-chardev "socket,id=serial0,path=$RUN/isp.serial0,$modem" -device isa-serial,chardev=serial0 \
	-chardev "socket,id=serial1,path=$RUN/isp.serial1,$modem" -device isa-serial,chardev=serial1 \
	-qmp unix:$RUN/isp.qmp,server=on,wait=off -pidfile $RUN/isp.pid &
qemu=$!
for port in serial0 serial1; do
	CARRIER=1 modem-relay "$RUN/isp.$port" "UNIX-CONNECT:/run/wsh-retro/modem/line-$NUMBER.sock" 2>&1 | sed "s/^/$port: /" &
done
echo "the ISP guest runs ($accel)"
wait $qemu
