#!/bin/sh
# The wsh-retronet package in a throwaway Debian 13 container (as root), with Proxmox VE's
# pve-container and qemu-server from Proxmox's apt repository; no systemd running and no node:
#
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-retronet:/deb:ro" debian:trixie \
#     sh /src/packages/wsh-retronet/test.sh /deb/wsh-retronet_<version>_all.deb
#
# Checks: apt installs it with its dependencies; systemd-analyze verifies the relay unit; the relay's
# own command line (the unit's ExecStart, as systemd expands it) carries bytes both ways between a
# fake QEMU serial socket and a fake modem, and with QEMU's modemctl-carrier gives the guest the
# modem's DCD and RI (and doubles 0xff); the wsh-retronet command, against stand-ins for pct, qm,
# systemctl, modprobe, systemd-tmpfiles and ip that record their arguments, creates the container
# as documented (VLAN tags, a Linux or an OVS retro bridge), writes the settings on the state mount point with the container root's owner,
# shares the modem, refuses a second gateway and a VM whose console is the port, and makes and
# removes lines (a VM's, with a dial-up login made in the gateway by `pct exec`, and a container's,
# whose socket the container's root owns and which reaches the modem), lets a Linux bridge past
# Docker's FORWARD drop (the helper against a stand-in iptables); the three units pass
# systemd-analyze verify; after `apt purge` none of its files are left. The gateway itself and its template
# are tested by retronet/test.sh and retronet/test/ct-lxc.sh. Exit 0 when everything passed.
set -eu
DEB=${1:?usage: test.sh /path/to/wsh-retronet_VERSION_all.deb}
SRC=${SRC:-/src}
export DEBIAN_FRONTEND=noninteractive
n=0
step() { printf '\n== %s\n' "$*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
ok() { n=$((n + 1)); echo "ok $n - $*"; }
check() { d=$1; shift; if "$@"; then ok "$d"; else fail "$d"; fi; }

step "apt install $DEB"
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d
chmod +x /usr/sbin/policy-rc.d
apt-get update -qq
apt-get install --no-install-recommends --assume-yes -qq ca-certificates > /dev/null
cp "$SRC/proxmox-archive-keyring-trixie.gpg" /usr/share/keyrings/proxmox-archive-keyring.gpg
printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' \
	> /etc/apt/sources.list.d/proxmox.sources
apt-get update -qq
apt-get install --no-install-recommends --assume-yes -qq systemd "$DEB" > /dev/null
dpkg-query -W -f '${Package} ${Version} ${Status}\n' wsh-retronet pve-container qemu-server socat
check "installed" test "$(dpkg-query -W -f '${Status}' wsh-retronet)" = 'install ok installed'
check "the command is /usr/sbin/wsh-retronet" test -x /usr/sbin/wsh-retronet
check "the PPP modules load at boot" grep -qx ppp_async /usr/lib/modules-load.d/wsh-retronet.conf
check "... MPPE too" grep -qx ppp_mppe /usr/lib/modules-load.d/wsh-retronet.conf
unit=/usr/lib/systemd/system/wsh-retronet-modem@.service
check "the relay unit is installed" test -f "$unit"
check "no relay is enabled by the installation" sh -c '! ls /etc/systemd/system/multi-user.target.wants/wsh-retronet-modem@* 2>/dev/null'
systemd-analyze verify --man=no wsh-retronet-modem@900.service
ok "systemd-analyze verifies wsh-retronet-modem@900.service"
mkdir -p /etc/wsh-retro
printf 'SOCKET=/tmp/x.sock\nOWNER=100000\nGROUP=100000\nMODEM=UNIX-CONNECT:/tmp/y.sock\n' > /etc/wsh-retro/ctline-901.env
systemd-analyze verify --man=no wsh-retronet-ctline@901.service
ok "systemd-analyze verifies wsh-retronet-ctline@901.service"
rm -f /etc/wsh-retro/ctline-901.env
printf 'NUMBER=5570\n' > /etc/wsh-retro/answer-120.serial0.env
systemd-analyze verify --man=no wsh-retronet-answer@120.serial0.service
ok "systemd-analyze verifies wsh-retronet-answer@120.serial0.service"
acmd=$(sed -n 's/^ExecStart=//p' /usr/lib/systemd/system/wsh-retronet-answer@.service | sed 's/%i/120.serial0/g; s/\${NUMBER}/5570/')
check "the answering line's relay: the VM's port to line-5570.sock ($acmd)" \
	test "$acmd" = "/usr/lib/wsh-retronet/modem-relay /var/run/qemu-server/120.serial0 UNIX-CONNECT:/run/wsh-retro/modem/line-5570.sock"
rm -f /etc/wsh-retro/answer-120.serial0.env
systemd-analyze verify --man=no wsh-retronet-docker-bridge@vmbr99.service 2>&1 | grep -v 'docker.service' >&2 || true
ok "systemd-analyze verifies wsh-retronet-docker-bridge@vmbr99.service (docker.service is not installed here)"

step "The relay's command line"
mkdir -p /var/run/qemu-server /run/wsh-retro/modem
# the unit's ExecStart with %i and the default Environment= expanded, as systemd does
cmd=$(sed -n 's/^ExecStart=//p' "$unit" | sed 's/%i/900/g; s/\${SERIAL}/serial0/; s|\${MODEM}|UNIX-CONNECT:/run/wsh-retro/modem/modem.sock|')
echo "# $cmd"
# the modem answers OK to whatever comes; QEMU's side sends AT and keeps what comes back
printf '#!/bin/sh\nread -r l\necho "OK ($l)"\n' > /tmp/modem.sh
chmod +x /tmp/modem.sh
socat UNIX-LISTEN:/run/wsh-retro/modem/modem.sock EXEC:/tmp/modem.sh &
modem=$!
(printf 'AT\n'; sleep 2) | socat - UNIX-LISTEN:/var/run/qemu-server/900.serial0 > /tmp/serial.out &
qemu=$!
sleep 0.5
# shellcheck disable=SC2086 # the unit's word splitting
timeout 5 $cmd || true
wait "$qemu" || true
kill "$modem" 2> /dev/null || true
check "AT through the relay comes back as OK (AT) ($(cat /tmp/serial.out))" grep -q 'OK (AT)' /tmp/serial.out
check "the relay is /usr/lib/wsh-retronet/modem-relay, executable" test -x /usr/lib/wsh-retronet/modem-relay
# QEMU with modemctl while the guest holds DTR low: every connection is hung up at once. The relay
# keeps trying and never calls the modem.
rm -f /run/wsh-retro/modem/modem.sock /var/run/qemu-server/900.serial0
socat UNIX-LISTEN:/run/wsh-retro/modem/modem.sock,fork SYSTEM:'echo call >> /tmp/modem-calls' &
modem=$!
socat UNIX-LISTEN:/var/run/qemu-server/900.serial0,fork SYSTEM:'echo x >> /tmp/qemu-calls' &
qemu=$!
: > /tmp/modem-calls
: > /tmp/qemu-calls
sleep 0.5
# shellcheck disable=SC2086 # the unit's word splitting
timeout 2 $cmd || true
kill "$qemu" "$modem" 2> /dev/null || true
wait "$qemu" "$modem" 2> /dev/null || true
check "DTR low: the relay keeps trying ($(wc -l < /tmp/qemu-calls) connections in 2 s)" test "$(wc -l < /tmp/qemu-calls)" -ge 3
check "DTR low: the modem gets no call" test ! -s /tmp/modem-calls
# The guest hangs up during a call: QEMU closes the connection; the relay closes the modem's.
rm -f /run/wsh-retro/modem/modem.sock /var/run/qemu-server/900.serial0
printf '#!/bin/sh\ncat > /tmp/modem-got\necho closed >> /tmp/modem-got\n' > /tmp/modem2.sh
chmod +x /tmp/modem2.sh
socat UNIX-LISTEN:/run/wsh-retro/modem/modem.sock EXEC:/tmp/modem2.sh &
modem=$!
(printf 'ATDT5552\r'; sleep 1) | socat - UNIX-LISTEN:/var/run/qemu-server/900.serial0 > /dev/null &
qemu=$!
sleep 0.5
# shellcheck disable=SC2086 # the unit's word splitting
$cmd &
relay=$!
wait "$qemu" || true
sleep 2
kill "$relay" 2> /dev/null || true
kill "$modem" 2> /dev/null || true
check "hang-up: the modem got the call and then its end ($(tr '\r' ' ' < /tmp/modem-got | tr '\n' ' '))" \
	sh -c 'grep -q ATDT5552 /tmp/modem-got && grep -q closed /tmp/modem-got'

step "The relay with the modem's carrier (QEMU's modemctl-carrier)"
check "modem-carrier is installed, executable" test -x /usr/lib/wsh-retronet/modem-carrier
# QEMU's pid file beside the socket and its command line, under a stand-in /proc (PROC)
echo 4242 > /var/run/qemu-server/900.pid
mkdir -p /tmp/proc/4242
qemu_cmdline() { printf '%s\0' /usr/bin/kvm -id 900 -chardev "socket,id=serial0,path=/var/run/qemu-server/900.serial0,server=on,wait=off$1" > /tmp/proc/4242/cmdline; }
# one call: the modem rings, answers the dial with CONNECT, sends data with a 0xff, and the far end
# hangs up (NO CARRIER); QEMU's side dials and keeps what comes back
cat > /tmp/modem3.sh <<'EOF'
#!/bin/sh
printf '\r\nRING\r\n'
sleep 2.5
read -r l
printf '%s\r\r\nCONNECT 115200\r\n' "$(echo "$l" | tr -d '\r')"
printf 'x\377y'
sleep 0.3
printf '\r\nNO CARRIER\r\n'
sleep 1
EOF
chmod +x /tmp/modem3.sh
carrier_call() {
	rm -f /run/wsh-retro/modem/modem.sock /var/run/qemu-server/900.serial0
	socat UNIX-LISTEN:/run/wsh-retro/modem/modem.sock EXEC:/tmp/modem3.sh &
	modem=$!
	(printf 'ATDT5552\r\n'; sleep 5) | socat - UNIX-LISTEN:/var/run/qemu-server/900.serial0 > "$1" &
	qemu=$!
	sleep 0.5
	# shellcheck disable=SC2086 # the unit's word splitting
	PROC=/tmp/proc timeout 6 $cmd > /tmp/relay3.log || true
	wait "$qemu" || true
	kill "$modem" 2> /dev/null || true
}
qemu_cmdline ,modemctl=on,modemctl-wait=on,modemctl-carrier=on
carrier_call /tmp/serial3.out
printf '\r\nRING\r\377\002\n\377\000ATDT5552\r\r\nCONNECT 115200\r\377\001\nx\377\377y\r\nNO CARRIER\r\377\000\n' > /tmp/serial3.want
cmp -s /tmp/serial3.out /tmp/serial3.want || od -An -c /tmp/serial3.out
check "carrier: RI for the ring, DCD on at CONNECT and off at NO CARRIER, 0xff doubled" \
	cmp -s /tmp/serial3.out /tmp/serial3.want
check "... the relay says so in its log" grep -q "with the modem's carrier" /tmp/relay3.log
qemu_cmdline ,modemctl=on,modemctl-wait=on
carrier_call /tmp/serial4.out
printf '\r\nRING\r\nATDT5552\r\r\nCONNECT 115200\r\nx\377y\r\nNO CARRIER\r\n' > /tmp/serial4.want
check "a QEMU without modemctl-carrier gets the modem's bytes unchanged" cmp -s /tmp/serial4.out /tmp/serial4.want
# the guest hangs up in online command mode (+++ then ATH): OK ends the carrier
qemu_cmdline ,modemctl=on,modemctl-wait=on,modemctl-carrier=on
rm -f /run/wsh-retro/modem/modem.sock /var/run/qemu-server/900.serial0
printf '#!/bin/sh\nread -r l\nprintf "CONNECT\\r\\n"\nread -r l\nprintf "OK\\r\\n"\nsleep 1\n' > /tmp/modem4.sh
chmod +x /tmp/modem4.sh
socat UNIX-LISTEN:/run/wsh-retro/modem/modem.sock EXEC:/tmp/modem4.sh &
modem=$!
(printf 'ATDT5555\r\n'; sleep 0.5; printf 'ATH\r\n'; sleep 2) | socat - UNIX-LISTEN:/var/run/qemu-server/900.serial0 > /tmp/serial5.out &
qemu=$!
sleep 0.5
# shellcheck disable=SC2086 # the unit's word splitting
PROC=/tmp/proc timeout 4 $cmd > /dev/null || true
wait "$qemu" || true
kill "$modem" 2> /dev/null || true
printf 'CONNECT\r\377\001\nOK\r\377\000\n' > /tmp/serial5.want
check "carrier: the guest's ATH in online command mode ends it at OK" cmp -s /tmp/serial5.out /tmp/serial5.want
rm -f /var/run/qemu-server/900.pid

step "A container's line: the unit's command line"
cunit=/usr/lib/systemd/system/wsh-retronet-ctline@.service
ccmd=$(sed -n 's/^ExecStart=//p' "$cunit" | sed 's|\${SOCKET}|/tmp/ctdir/retro-modem.sock|; s/\${OWNER}/100000/; s/\${GROUP}/100000/; s|\${MODEM}|UNIX-CONNECT:/run/wsh-retro/modem/modem.sock|')
echo "# $ccmd"
mkdir -p /tmp/ctdir
rm -f /run/wsh-retro/modem/modem.sock
socat UNIX-LISTEN:/run/wsh-retro/modem/modem.sock,fork EXEC:/tmp/modem.sh &
modem=$!
# shellcheck disable=SC2086 # the unit's word splitting
$ccmd &
cline=$!
for _ in $(seq 50); do [ -S /tmp/ctdir/retro-modem.sock ] && break; sleep 0.1; done
check "the container's socket belongs to its root (100000) with mode 0600 ($(stat -c '%u:%g %a' /tmp/ctdir/retro-modem.sock))" \
	test "$(stat -c '%u:%g %a' /tmp/ctdir/retro-modem.sock)" = "100000:100000 600"
out1=$(printf 'AT1\n' | timeout 3 socat - UNIX-CONNECT:/tmp/ctdir/retro-modem.sock)
out2=$(printf 'AT2\n' | timeout 3 socat - UNIX-CONNECT:/tmp/ctdir/retro-modem.sock)
check "two connections through it reach the modem, each its own ($out1, $out2)" sh -c "[ '$out1' = 'OK (AT1)' ] && [ '$out2' = 'OK (AT2)' ]"
kill "$cline" "$modem" 2> /dev/null || true
wait "$cline" "$modem" 2> /dev/null || true

step "Docker's FORWARD drop: the helper, against a stand-in iptables"
mkdir -p /tmp/ipt
cat > /tmp/ipt/iptables <<'EOF'
#!/bin/sh
# a DOCKER-USER chain in a file, one rule per line
f=/tmp/ipt/rules
touch $f
[ "$1" = -w ] && shift
case $1 in
-n) exit 0 ;;
-C) shift 2; grep -qx -- "$*" $f ;;
-I) shift 2; echo "$*" >> $f ;;
-D) shift 2; grep -vx -- "$*" $f > $f.new; mv $f.new $f ;;
esac
EOF
chmod +x /tmp/ipt/iptables
PATH=/tmp/ipt:$PATH /usr/lib/wsh-retronet/docker-bridge add vmbr99 > /dev/null
PATH=/tmp/ipt:$PATH /usr/lib/wsh-retronet/docker-bridge add vmbr99 > /dev/null
check "add inserts one rule, once ($(cat /tmp/ipt/rules))" test "$(cat /tmp/ipt/rules)" = "-i vmbr99 -o vmbr99 -j ACCEPT"
PATH=/tmp/ipt:$PATH /usr/lib/wsh-retronet/docker-bridge del vmbr99
check "del removes it" test ! -s /tmp/ipt/rules
check "a bad bridge name is refused" sh -c "! PATH=/tmp/ipt:\$PATH /usr/lib/wsh-retronet/docker-bridge add 'vmbr99 -j DROP' 2>/dev/null"

step "The command, against stand-ins"
stubs=/tmp/stubs
mkdir -p "$stubs" /tmp/ct900
log=/tmp/calls
: > "$log"
for c in pct qm systemctl modprobe systemd-tmpfiles ip; do
	cat > "$stubs/$c" <<EOF
#!/bin/sh
echo "$c \$*" >> $log
case "$c \$1" in
"pct config")
	case "\$2" in
	900 | 902 | 903 | 904 | 905) printf 'arch: amd64\nhostname: retronet\nunprivileged: 1\nnet0: name=retro,bridge=vmbr99\n' ;;
	901) printf 'arch: amd64\nhostname: other\nunprivileged: 1\nlxc.idmap: u 0 200000 65536\nlxc.idmap: g 0 200000 65536\n' ;;
	910) printf 'arch: amd64\nhostname: isdn\nunprivileged: 1\nmp0: /tmp/wsh-isdn,mp=/var/lib/wsh-isdn\n' ;;
	911) printf 'arch: amd64\nhostname: other2\nunprivileged: 1\n' ;;
	*) exit 2 ;;
	esac
	[ -f /tmp/ct\$2.mp ] && cat /tmp/ct\$2.mp
	exit 0 ;;
"pct create") echo "mp0: tank:subvol-\$2-disk-1,mp=/var/lib/retronet,backup=1" >> /tmp/ct\$2.mp ;;
"pct list") printf 'VMID       Status     Lock         Name\n900        stopped                 retronet\n901        stopped                 other\n' ;;
"pct set")
	case "\$3" in --mp*) echo "\${3#--}: \$4" >> /tmp/ct\$2.mp ;; --dev*) echo "\${3#--}: \$4" >> /tmp/ct\$2.mp ;; esac ;;
"pct mount") mkdir -p /tmp/ct\$2/var/lib/retronet; echo "mounted CT \$2 in '/tmp/ct\$2'" ;;
"pct status") if [ -e /tmp/ct\$2.running ]; then echo "status: running"; else echo "status: stopped"; fi ;;
"pct exec")
	shift 3
	echo "\$*" >> /tmp/dialup-calls
	case "\$2 \$3" in "show vm102") echo "vm102 secret12 10.0.99.30" ;; "show vm105") exit 1 ;; esac ;;
"qm config")
	case "\$2" in
	102) printf 'name: dos\nmemory: 64\n' ;;
	103) printf 'name: sol\nserial0: socket\nvga: serial0\n' ;;
	104) printf 'name: tty\nserial0: /dev/ttyS0\n' ;;
	105) printf 'name: dos2\nserial0: socket\n' ;;
	120) printf 'name: isp\nserial0: socket\nvga: std\n' ;;
	*) exit 2 ;;
	esac ;;
"ip link") [ "\$4" = vmbr99 ] || [ "\$4" = vmbr98 ] || [ "\$4" = vmbr0 ] || [ "\$4" = vmbr96 ] || exit 1 ;;
"ip -o") [ "\$6" = vmbr0 ] && echo "2: vmbr0 inet 192.0.2.5/24 scope global vmbr0" ;;
"systemctl list-unit-files")
	# as systemd 257 does: the glob is matched against unit files, which are the templates (an
	# enabled instance is a link, not listed), and no match is exit status 1
	found=1
	for u in wsh-retronet-modem@.service wsh-retronet-ctline@.service wsh-retronet-answer@.service \
		wsh-retronet-docker-bridge@.service; do
		case "\$u" in \$3) found=0; echo "\$u disabled enabled" ;; esac
	done
	exit \$found ;;
"systemctl list-units")
	# the loaded units that match the glob (the last argument): here the enabled ones, which the
	# command also started
	for g; do :; done
	for u in \$(ls /etc/wsh-retro-test-enabled 2> /dev/null); do
		case "\$u" in \$g) echo "\$u loaded active running stand-in" ;; esac
	done ;;
"systemctl is-active") [ "\$2" = --quiet ] && [ -e /tmp/docker-active ] && [ "\$3" = docker.service ] && exit 0; [ "\$2" = --quiet ] && exit 3; echo inactive ;;
"systemctl is-enabled") [ -e /tmp/docker-active ] && [ "\$3" = docker.service ] && exit 0; [ -e "/etc/wsh-retro-test-enabled/\$3" ] && exit 0; exit 1 ;;
"systemctl enable") mkdir -p /etc/wsh-retro-test-enabled; touch "/etc/wsh-retro-test-enabled/\$2" ;;
"systemctl disable") rm -f "/etc/wsh-retro-test-enabled/\$3" ;;
esac
exit 0
EOF
	chmod +x "$stubs/$c"
done
# the modem's directory and the tmpfiles entry in a scratch place, so the checks see what was made
export WSH_RETRONET_MODEM_DIR=/tmp/wsh-retro/modem WSH_RETRONET_TMPFILES=/tmp/tmpfiles.d/wsh-retronet.conf
mkdir -p /tmp/wsh-retro/modem
run() { PATH="$stubs:$PATH" /usr/sbin/wsh-retronet "$@"; }
# the device that modprobe would make on a node (Docker's default capabilities include mknod)
[ -c /dev/ppp ] || mknod /dev/ppp c 108 0

check "help" sh -c "PATH=$stubs:\$PATH /usr/sbin/wsh-retronet help | grep -q 'wsh-retronet create CTID'"
check "create refuses a retro bridge with an address on the node" sh -c \
	"! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet create 900 --template local:vztmpl/t.tar.zst --bridge vmbr0 --uplink vmbr99 --address 10.0.99.1/24 2>/dev/null"
check "create refuses an address without a prefix" sh -c \
	"! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet create 900 --template local:vztmpl/t.tar.zst --bridge vmbr99 --address 10.0.99.1 2>/dev/null"
for bad in 0 4095 10a; do
	check "create refuses --uplink-tag $bad" sh -c \
		"! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet create 900 --template local:vztmpl/t.tar.zst --bridge vmbr99 --address 10.0.99.1/24 --uplink-tag $bad 2>/dev/null"
done
check "create refuses --tag 4095" sh -c \
	"! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet create 900 --template local:vztmpl/t.tar.zst --bridge vmbr99 --address 10.0.99.1/24 --tag 4095 2>/dev/null"
check "nothing was created by the refused calls" sh -c "! grep -q '^pct create' $log"
: > "$log"
run create 900 --template local:vztmpl/retronet-gateway_0.1-gabc_amd64.tar.zst --bridge vmbr99 \
	--address 10.0.99.1/24 --storage tank --modem --start
cat "$log" | sed 's/^/#   /'
create=$(grep '^pct create' "$log")
for want in '900 local:vztmpl/retronet-gateway_0.1-gabc_amd64.tar.zst' '--unprivileged 1' '--ostype debian' \
	'--rootfs tank:2' '--mp0 tank:4,mp=/var/lib/retronet,backup=1' '--net0 name=retro,bridge=vmbr99,ip=10.0.99.1/24' \
	'--net1 name=uplink,bridge=vmbr0,ip=dhcp' '--onboot 1'; do
	check "pct create has $want" sh -c "printf '%s' \"\$1\" | grep -qF -- \"\$2\"" _ "$create" "$want"
done
check "pct create has no tag without --tag and --uplink-tag" sh -c "! printf '%s' \"\$1\" | grep -q tag=" _ "$create"
conf=/tmp/ct900/var/lib/retronet/retronet.conf
check "the settings have the address" grep -qx 'address = 10.0.99.1/24' "$conf"
check "the settings have modem = yes" grep -qx 'modem = yes' "$conf"
check "the settings belong to the container's root (100000) and are 0640" \
	test "$(stat -c '%u:%g %a' "$conf")" = "100000:100000 640"
check "the container was unmounted" grep -qx 'pct unmount 900' "$log"
check "the PPP modules were loaded" grep -q '^modprobe -a ppp_generic ppp_async' "$log"
check "the tmpfiles entry gives the directory to uid 100000" \
	grep -qx 'd /tmp/wsh-retro/modem 0770 100000 100000 -' /tmp/tmpfiles.d/wsh-retronet.conf
check "the directory belongs to 100000" test "$(stat -c '%u:%g' /tmp/wsh-retro/modem)" = "100000:100000"
check "/dev/ppp as dev0" grep -qx 'pct set 900 --dev0 /dev/ppp' "$log"
check "the directory as mp1 (mp0 is the state)" grep -qx 'pct set 900 --mp1 /tmp/wsh-retro/modem,mp=/tmp/wsh-retro/modem' "$log"
check "started" grep -qx 'pct start 900' "$log"
: > "$log"
run create 902 --template local:vztmpl/retronet-gateway_0.1-gabc_amd64.tar.zst --bridge vmbr99 \
	--address 10.0.99.1/24 --storage tank --tag 99 --uplink-tag 20 > /dev/null
create=$(grep '^pct create' "$log")
check "--tag: net0 has tag=99" sh -c "printf '%s' \"\$1\" | grep -qF -- '--net0 name=retro,bridge=vmbr99,ip=10.0.99.1/24,tag=99'" _ "$create"
check "--uplink-tag: net1 has tag=20" sh -c "printf '%s' \"\$1\" | grep -qF -- '--net1 name=uplink,bridge=vmbr0,ip=dhcp,tag=20'" _ "$create"
# an Open vSwitch bridge is a network device like a Linux bridge (ip link / ip addr see both): the
# stand-in ip knows vmbr98 as one, with no address
: > "$log"
run create 903 --template local:vztmpl/retronet-gateway_0.1-gabc_amd64.tar.zst --bridge vmbr98 \
	--address 10.0.98.1/24 --storage tank > /dev/null
check "create on an OVS bridge (vmbr98) checks it with ip and creates net0 on it" sh -c \
	"grep -qx 'ip link show dev vmbr98' $log && grep -q -- '--net0 name=retro,bridge=vmbr98,ip=10.0.98.1/24' $log"
check "create refuses a bridge the node doesn't have" sh -c \
	"! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet create 904 --template local:vztmpl/t.tar.zst --bridge vmbr97 --address 10.0.97.1/24 2>/dev/null"
: > "$log"
run modem 900 > /tmp/out
check "modem again on the same container adds nothing" sh -c "! grep -q '^pct set' $log"
check "a second gateway with the modem is refused" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet modem 901 2>/dev/null"

: > "$log"
run line 102
check "line: serial0 socket for a VM without a serial port" grep -qx 'qm set 102 --serial0 socket' "$log"
check "line: the relay is enabled and (re)started" sh -c "grep -qx 'systemctl enable wsh-retronet-modem@102.service' $log && grep -qx 'systemctl restart wsh-retronet-modem@102.service' $log"
check "line: no settings file for the defaults" test ! -e /etc/wsh-retro/modem-102.env
check "line: no modemctl with this (stock) qemu-server" sh -c "! grep -q modemctl $log"
check "line refuses the VM's console port" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet line 103 2>/dev/null"
: > "$log"
run line 103 --serial serial1 --tcp 192.0.2.10:2323
check "line --serial --tcp: the settings file" sh -c "grep -qx SERIAL=serial1 /etc/wsh-retro/modem-103.env && grep -qx MODEM=TCP:192.0.2.10:2323 /etc/wsh-retro/modem-103.env"
check "line refuses a port that isn't a socket" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet line 104 2>/dev/null"
# the wsh-pve qemu-server, which knows socket,modemctl=1
echo "modemctl => {" > /tmp/Serial.pm
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run line 102
check "line with the wsh-pve qemu-server: serial0 socket,modemctl=1" grep -qx 'qm set 102 --serial0 socket,modemctl=1' "$log"
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run line 105
check "... and an existing 'serial0: socket' gets modemctl=1" grep -qx 'qm set 105 --serial0 socket,modemctl=1' "$log"
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run line 102 --no-modemctl
check "line --no-modemctl: plain socket" grep -qx 'qm set 102 --serial0 socket' "$log"
# the wsh-pve qemu-server that also knows carrier=1
printf 'modemctl => {\ncarrier => {\n' > /tmp/Serial.pm
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run line 102
check "line with carrier=1 in qemu-server: serial0 socket,modemctl=1,carrier=1" grep -qx 'qm set 102 --serial0 socket,modemctl=1,carrier=1' "$log"
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run line 102 --no-carrier
check "line --no-carrier: socket,modemctl=1" grep -qx 'qm set 102 --serial0 socket,modemctl=1' "$log"
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run line 102 --no-modemctl
check "line --no-modemctl: no carrier either" grep -qx 'qm set 102 --serial0 socket' "$log"
echo "modemctl => {" > /tmp/Serial.pm
run status > /tmp/status
sed 's/^/#   /' /tmp/status
check "status lists the gateway" grep -q 'CT 900' /tmp/status
check "status lists line 103 with its target" grep -q 'VM 103: inactive, serial1 to TCP:192.0.2.10:2323' /tmp/status
: > "$log"
run unline 103
check "unline disables the relay and removes its settings" sh -c "grep -qx 'systemctl disable --now wsh-retronet-modem@103.service' $log && test ! -e /etc/wsh-retro/modem-103.env"

# a dial-in machine (an ISP guest): its ports as answering lines
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run answer 120 5570 --serial serial0,serial1 > /tmp/out
sed 's/^/#   /' /tmp/out
check "answer: serial0 (socket) gets modemctl=1" grep -qx 'qm set 120 --serial0 socket,modemctl=1' "$log"
check "answer: serial1 (none) becomes socket,modemctl=1" grep -qx 'qm set 120 --serial1 socket,modemctl=1' "$log"
check "answer: one relay per port, enabled and started" sh -c "grep -qx 'systemctl enable wsh-retronet-answer@120.serial0.service' $log && grep -qx 'systemctl restart wsh-retronet-answer@120.serial1.service' $log"
check "answer: the settings name the number" sh -c "grep -qx NUMBER=5570 /etc/wsh-retro/answer-120.serial0.env && grep -qx NUMBER=5570 /etc/wsh-retro/answer-120.serial1.env"
check "answer: says that the gateway needs modem_lines" grep -q 'modem_lines = 5570' /tmp/out
check "answer refuses the VM's console port" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet answer 103 5570 2>/dev/null"
check "answer refuses a port that is the VM's dial-out line" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet answer 105 5570 2>/dev/null"
check "answer refuses a number that is not digits" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet answer 120 55-70 2>/dev/null"
check "answer refuses serial4" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet answer 120 5570 --serial serial4 2>/dev/null"
check "answer refuses a container" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet answer 900 5570 2>/dev/null"
run status > /tmp/status
check "status lists the answering lines" sh -c "grep -q 'VM 120 serial0: inactive, answers 5570' /tmp/status && grep -q 'VM 120 serial1: inactive, answers 5570' /tmp/status"
: > "$log"
run unanswer 120 > /dev/null
check "unanswer disables both relays and removes their settings" sh -c "grep -qx 'systemctl disable --now wsh-retronet-answer@120.serial0.service' $log && grep -qx 'systemctl disable --now wsh-retronet-answer@120.serial1.service' $log && ! ls /etc/wsh-retro/answer-120.* 2>/dev/null"
printf 'modemctl => {\ncarrier => {\n' > /tmp/Serial.pm
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run answer 120 5570 > /dev/null
check "answer with a qemu-server that knows carrier: socket,modemctl=1,carrier=1" grep -qx 'qm set 120 --serial0 socket,modemctl=1,carrier=1' "$log"
: > "$log"
WSH_RETRONET_QS_SERIAL=/tmp/Serial.pm run answer 120 5570 --no-carrier > /dev/null
check "answer --no-carrier keeps socket,modemctl=1" grep -qx 'qm set 120 --serial0 socket,modemctl=1' "$log"
run unanswer 120 > /dev/null
echo "modemctl => {" > /tmp/Serial.pm

# a dial-up login with a fixed address, made in the gateway (CT 900, running)
touch /tmp/ct900.running
: > "$log"
: > /tmp/dialup-calls
run line 102 --address 10.0.99.30 > /tmp/out
sed 's/^/#   /' /tmp/out
check "line --address: the login is made in the gateway with retronet-dialup" \
	grep -qx -- '/usr/local/sbin/retronet-dialup add vm102 --address 10.0.99.30' /tmp/dialup-calls
check "... and line says what to dial, with the password" grep -q 'login vm102, password secret12, address 10.0.99.30: dial 5557' /tmp/out
: > /tmp/dialup-calls
run line 105 --login --user dos5 --password pw5 > /dev/null 2>&1 || true
check "line --login --user --password: a pool login" \
	grep -qx -- '/usr/local/sbin/retronet-dialup add dos5 --password pw5 --pool' /tmp/dialup-calls
check "line refuses a bad --address" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet line 102 --address 10.0.99 2>/dev/null"
: > /tmp/dialup-calls
run unline 102 > /dev/null
check "unline removes the VM's login" grep -qx -- '/usr/local/sbin/retronet-dialup del vm102' /tmp/dialup-calls
rm -f /tmp/ct900.running

# a container's line: a directory it mounts (--dir), or a mount point of its own
mkdir -p /tmp/wsh-isdn
: > "$log"
run line 910 --dir /tmp/wsh-isdn > /tmp/out
sed 's/^/#   /' /tmp/out
check "line CTID --dir: the settings" sh -c "grep -qx SOCKET=/tmp/wsh-isdn/retro-modem.sock /etc/wsh-retro/ctline-910.env && grep -qx OWNER=100000 /etc/wsh-retro/ctline-910.env && grep -qx MODEM=UNIX-CONNECT:/tmp/wsh-retro/modem/modem.sock /etc/wsh-retro/ctline-910.env"
check "... the unit is enabled and started" sh -c "grep -qx 'systemctl enable wsh-retronet-ctline@910.service' $log && grep -qx 'systemctl restart wsh-retronet-ctline@910.service' $log"
check "... and line says where the container finds it" grep -q '/var/lib/wsh-isdn/retro-modem.sock in the container' /tmp/out
check "... no VM serial port is touched" sh -c "! grep -q '^qm set' $log"
check "line CTID --dir refuses a directory the container does not mount" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet line 910 --dir /tmp/elsewhere 2>/dev/null"
check "line refuses the gateway itself" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet line 900 2>/dev/null"
: > "$log"
WSH_RETRONET_CT_LINE_DIR=/tmp/ctlines run line 911 > /dev/null
check "line CTID: a mount point of its own" grep -qx 'pct set 911 --mp0 /tmp/ctlines/ct-911,mp=/var/lib/wsh-retro' "$log"
check "... with the socket in it" grep -qx SOCKET=/tmp/ctlines/ct-911/retro-modem.sock /etc/wsh-retro/ctline-911.env
run status > /tmp/status
check "status lists the container's line" grep -q 'CT 910: inactive, /tmp/wsh-isdn/retro-modem.sock to UNIX-CONNECT' /tmp/status
: > "$log"
run unline 910 > /dev/null
check "unline CTID disables its line and removes its settings" sh -c "grep -qx 'systemctl disable --now wsh-retronet-ctline@910.service' $log && test ! -e /etc/wsh-retro/ctline-910.env"

# Docker's FORWARD drop: a Linux bridge (a "bridge" directory in sysfs) and an OVS bridge (none)
export WSH_RETRONET_SYSFS_NET=/tmp/sysfs
mkdir -p /tmp/sysfs/vmbr99/bridge /tmp/sysfs/vmbr98
: > "$log"
run bridge vmbr99 > /dev/null
check "bridge: the unit for vmbr99 is enabled" grep -qx 'systemctl enable wsh-retronet-docker-bridge@vmbr99.service' "$log"
check "bridge refuses an Open vSwitch bridge" sh -c "! PATH=$stubs:\$PATH /usr/sbin/wsh-retronet bridge vmbr98 2>/dev/null"
: > "$log"
run bridge vmbr99 --off > /dev/null
check "bridge --off disables it" grep -qx 'systemctl disable --now wsh-retronet-docker-bridge@vmbr99.service' "$log"
touch /tmp/docker-active
mkdir -p /tmp/sysfs/vmbr96/bridge
: > "$log"
run create 904 --template local:vztmpl/t.tar.zst --bridge vmbr96 --address 10.0.96.1/24 --storage tank > /dev/null
check "create on a node with Docker and a Linux bridge turns the rule on" grep -qx 'systemctl enable wsh-retronet-docker-bridge@vmbr96.service' "$log"
: > "$log"
run create 905 --template local:vztmpl/t.tar.zst --bridge vmbr98 --address 10.0.98.1/24 --storage tank > /dev/null
check "... and not for an OVS bridge" sh -c "! grep -q docker-bridge $log"
rm -f /tmp/docker-active

step "apt purge"
dpkg -L wsh-retronet | while read -r f; do [ -d "$f" ] || echo "$f"; done > /tmp/files
# what the command made on a node, for postrm to remove
mkdir -p /etc/systemd/system/multi-user.target.wants /etc/tmpfiles.d
ln -sf "$unit" /etc/systemd/system/multi-user.target.wants/wsh-retronet-modem@102.service
printf 'SERIAL=serial1\n' > /etc/wsh-retro/modem-102.env
printf 'd /run/wsh-retro/modem 0770 100000 100000 -\n' > /etc/tmpfiles.d/wsh-retronet.conf
apt-get purge --assume-yes -qq wsh-retronet > /dev/null
left=$(while read -r f; do [ ! -e "$f" ] || echo "$f"; done < /tmp/files)
check "no file of the package is left${left:+: $left}" test -z "$left"
check "the relays' enable links are gone" sh -c '! ls /etc/systemd/system/multi-user.target.wants/wsh-retronet-modem@* 2>/dev/null'
check "the lines' settings and the tmpfiles entry are gone" sh -c 'test ! -e /etc/wsh-retro && test ! -e /etc/tmpfiles.d/wsh-retronet.conf'

echo
echo "# all $n passed"
