#!/bin/sh
# The wsh-retronet package in a throwaway Debian 13 container (as root), with Proxmox VE's
# pve-container and qemu-server from Proxmox's apt repository; no systemd running and no node:
#
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-retronet:/deb:ro" debian:trixie \
#     sh /src/packages/wsh-retronet/test.sh /deb/wsh-retronet_<version>_all.deb
#
# Checks: apt installs it with its dependencies; systemd-analyze verifies the relay unit; the relay's
# own command line (the unit's ExecStart, as systemd expands it) carries bytes both ways between a
# fake QEMU serial socket and a fake modem; the wsh-retronet command, against stand-ins for pct, qm,
# systemctl, modprobe, systemd-tmpfiles and ip that record their arguments, creates the container
# as documented (VLAN tags, a Linux or an OVS retro bridge), writes the settings on the state mount point with the container root's owner,
# shares the modem, refuses a second gateway and a VM whose console is the port, and makes and
# removes lines; after `apt purge` none of its files are left. The gateway itself and its template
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
unit=/usr/lib/systemd/system/wsh-retronet-modem@.service
check "the relay unit is installed" test -f "$unit"
check "no relay is enabled by the installation" sh -c '! ls /etc/systemd/system/multi-user.target.wants/wsh-retronet-modem@* 2>/dev/null'
systemd-analyze verify --man=no wsh-retronet-modem@900.service
ok "systemd-analyze verifies wsh-retronet-modem@900.service"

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
	900 | 902 | 903) printf 'arch: amd64\nhostname: retronet\nunprivileged: 1\nnet0: name=retro,bridge=vmbr99\n' ;;
	901) printf 'arch: amd64\nhostname: other\nunprivileged: 1\nlxc.idmap: u 0 200000 65536\nlxc.idmap: g 0 200000 65536\n' ;;
	*) exit 2 ;;
	esac
	[ -f /tmp/ct\$2.mp ] && cat /tmp/ct\$2.mp
	exit 0 ;;
"pct create") echo "mp0: tank:subvol-\$2-disk-1,mp=/var/lib/retronet,backup=1" >> /tmp/ct\$2.mp ;;
"pct list") printf 'VMID       Status     Lock         Name\n900        stopped                 retronet\n901        stopped                 other\n' ;;
"pct set")
	case "\$3" in --mp*) echo "\${3#--}: \$4" >> /tmp/ct\$2.mp ;; --dev*) echo "\${3#--}: \$4" >> /tmp/ct\$2.mp ;; esac ;;
"pct mount") mkdir -p /tmp/ct\$2/var/lib/retronet; echo "mounted CT \$2 in '/tmp/ct\$2'" ;;
"pct status") echo "status: stopped" ;;
"qm config")
	case "\$2" in
	102) printf 'name: dos\nmemory: 64\n' ;;
	103) printf 'name: sol\nserial0: socket\nvga: serial0\n' ;;
	104) printf 'name: tty\nserial0: /dev/ttyS0\n' ;;
	105) printf 'name: dos2\nserial0: socket\n' ;;
	*) exit 2 ;;
	esac ;;
"ip link") [ "\$4" = vmbr99 ] || [ "\$4" = vmbr98 ] || [ "\$4" = vmbr0 ] || exit 1 ;;
"ip -o") [ "\$6" = vmbr0 ] && echo "2: vmbr0 inet 192.0.2.5/24 scope global vmbr0" ;;
"systemctl list-unit-files") ls /etc/wsh-retro-test-enabled 2> /dev/null | sed 's/\$/ enabled enabled/' ;;
"systemctl is-active") echo inactive ;;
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
run status > /tmp/status
sed 's/^/#   /' /tmp/status
check "status lists the gateway" grep -q 'CT 900' /tmp/status
check "status lists line 103 with its target" grep -q 'VM 103: inactive, serial1 to TCP:192.0.2.10:2323' /tmp/status
: > "$log"
run unline 103
check "unline disables the relay and removes its settings" sh -c "grep -qx 'systemctl disable --now wsh-retronet-modem@103.service' $log && test ! -e /etc/wsh-retro/modem-103.env"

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
