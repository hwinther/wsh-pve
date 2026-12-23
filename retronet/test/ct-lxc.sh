#!/bin/bash
# The gateway's container template (retronet/gateway/ct.Dockerfile) in LXC, set up the way Proxmox
# VE runs a container made from it with `wsh-retronet create --modem`: unpacked into a root file
# system shifted to uid 100000 (as pct does, with lxc-usernsexec), unprivileged, /etc/network/interfaces
# as Proxmox VE writes it for ostype debian (net0 "retro" static, net1 "uplink" DHCP), the settings on
# a separate state mount at /var/lib/retronet, /dev/ppp and the node's /run/wsh-retro/modem passed in,
# and stopped with SIGPWR (lxc-stop, as `pct shutdown`). Needs root, lxc, uidmap, busybox, socat and
# curl, ppp on the host (the hosted runner of .github/workflows/retronet.yml), and the PPP modules.
#
#   sudo retronet/test/ct-lxc.sh retronet-gateway_<version>_amd64.tar.zst
#
# Checks: the container starts and the gateway turns healthy; PID 1 is the template's init; the
# uplink got its address by DHCP from the host's lxcbr0 and the retro side has the gateway's address
# from the settings on the state mount; a guest on the retro bridge gets a DHCP lease and an HTTP
# answer from the gateway; the node reaches the modem through the shared directory, and a call
# starts pppd on /dev/ppp in the unprivileged container; a full PPP call from the node (pppd there)
# with guest_forwarding = yes: forwarding on the retro side and the call's interface but not on the
# uplink, the gateway answers ARP for the call's address on the segment (proxy ARP), and the guest
# and the call ping each other; the uplink's DHCP client renews its lease through the gateway's
# filter; lxc-stop's SIGPWR stops the gateway cleanly, and it starts again, then with
# guest_forwarding = no: no forwarding anywhere, no proxy ARP answer, no ping between them.
# Exit 0 when every check passed. Everything is removed at the end (KEEP=1 leaves it).
set -uo pipefail
TEMPLATE=$(realpath "${1:?usage: ct-lxc.sh TEMPLATE.tar.zst}")
CT=retronet-ct-test
LXC=/var/lib/lxc/$CT
STATE=/srv/$CT-state
MODEM_DIR=/run/wsh-retro/modem
BR=rntestbr0
NS=rntestguest
ADDR=10.0.99.1
n=0 failed=0
ok() { n=$((n + 1)); echo "ok $n - $*"; }
nok() { n=$((n + 1)); failed=$((failed + 1)); echo "not ok $n - $*"; }
expect() { local d=$1; shift; if "$@"; then ok "$d"; else nok "$d"; fi; }
att() { lxc-attach -n "$CT" -- "$@"; }
wait_healthy() {
	local _
	for _ in $(seq 1 "$1"); do
		att /usr/local/sbin/retronet-health > /dev/null 2>&1 && return 0
		sleep 2
	done
	return 1
}

cleanup() {
	if [ $failed -ne 0 ] || [ "${SHOW_LOGS:-0}" = 1 ]; then
		echo "# console (last 120 lines)"
		tail -n 120 /tmp/$CT-console.log 2> /dev/null | sed 's/^/#   /'
		echo "# lxc log (errors)"
		grep -E 'ERROR|WARN' /tmp/$CT-lxc.log 2> /dev/null | tail -n 30 | sed 's/^/#   /'
	fi
	[ "${KEEP:-0}" = 1 ] && return
	lxc-stop -n "$CT" -k > /dev/null 2>&1
	lxc-destroy -n "$CT" > /dev/null 2>&1
	rm -rf "$LXC" "$STATE"
	ip netns del "$NS" 2> /dev/null
	ip link del rntestv0 2> /dev/null
	ip link del "$BR" 2> /dev/null
	hangup_node
}

# a dial-up "guest" on the node: pppd on a pty that socat connects to the modem's socket
dial_node() {
	hangup_node
	socat pty,link=/tmp/rnct-line,raw,echo=0 "UNIX-CONNECT:$MODEM_DIR/modem.sock" 2> /dev/null &
	line_pids=$!
	for _ in $(seq 50); do [ -e /tmp/rnct-line ] && break; sleep 0.1; done
	sleep infinity < /tmp/rnct-line &
	line_pids="$line_pids $!"
	printf '%s\n' 'ABORT BUSY' 'ABORT "NO CARRIER"' 'ABORT ERROR' 'TIMEOUT 15' '"" ATZ' 'OK ATDT5555' 'CONNECT ""' > /tmp/rnct-chat
	pppd /tmp/rnct-line 115200 connect "chat -f /tmp/rnct-chat" noauth local nocrtscts noipdefault \
		nodefaultroute noipv6 user guest password guest maxfail 1 lcp-echo-interval 0 linkname rnct \
		updetach logfile /tmp/rnct-ppp.log > /dev/null 2>&1 || return 1
	call_if=$(sed -n 2p /run/ppp-rnct.pid)
	call_addr=$(ip -4 -o addr show dev "$call_if" | awk '{ print $4; exit }')
	# the guest's subnet behind the call, as a dial-up guest with a default route has it
	ip route replace 10.0.99.0/24 dev "$call_if"
}
hangup_node() {
	local p
	p=$(sed -n 1p /run/ppp-rnct.pid 2> /dev/null)
	if [ -n "$p" ]; then
		kill "$p" 2> /dev/null
		for _ in $(seq 50); do kill -0 "$p" 2> /dev/null || break; sleep 0.2; done
	fi
	# shellcheck disable=SC2086 # a list of pids
	[ -z "${line_pids:-}" ] || kill $line_pids 2> /dev/null
	line_pids=
	rm -f /tmp/rnct-line
	return 0
}
fwd() { att cat "/proc/sys/net/ipv4/conf/$1/forwarding" 2> /dev/null; }
# whether the guest's ARP request for an address gets the gateway's MAC (proxy ARP): a fresh
# neighbour entry from one ping (it resolves even when the ping itself gets no answer)
arp_answer() {
	local mac
	mac=$(att cat /sys/class/net/retro/address)
	ip -n "$NS" neigh flush dev rntestv1
	ip netns exec "$NS" ping -c 1 -W 2 "$1" > /dev/null 2>&1
	ip -n "$NS" neigh show "$1" dev rntestv1 | grep -q "lladdr ${mac:-none}"
}
trap cleanup EXIT

[ "$(id -u)" = 0 ] || { echo "needs root" >&2; exit 2; }
modprobe -a ppp_generic ppp_async
grep -q '^root:100000:65536$' /etc/subuid || echo root:100000:65536 >> /etc/subuid
grep -q '^root:100000:65536$' /etc/subgid || echo root:100000:65536 >> /etc/subgid
systemctl start lxc-net
grep -q inet <<< "$(ip -4 addr show lxcbr0)" || { nok "the host's lxcbr0 (lxc-net) has an address"; exit 1; }
cleanup

echo "# unpack the template as pct does (root of the container = uid 100000)"
mkdir -p "$LXC/rootfs" "$STATE" "$MODEM_DIR"
chown 100000:100000 "$LXC/rootfs" "$STATE" "$MODEM_DIR"
chmod 0770 "$MODEM_DIR"
# devN: /dev/ppp the way Proxmox VE passes it: its own node under the container's directory, owned by
# the container's root (uid/gid 0 mapped), bind-mounted over /dev/ppp
mkdir -p "$LXC/passthrough"
mknod -m 0600 "$LXC/passthrough/ppp" c 108 0
chown 100000:100000 "$LXC/passthrough/ppp"
zstd -dc "$TEMPLATE" | lxc-usernsexec -m u:0:100000:65536 -m g:0:100000:65536 -- \
	tar -x -p --numeric-owner --xattrs --xattrs-include='security.capability' -C "$LXC/rootfs" --exclude './dev/*' -f -
expect "pppd keeps its setuid bit, root:dip (100000:100030 on the host)" \
	test "$(stat -c '%a %u:%g' "$LXC/rootfs/usr/sbin/pppd")" = "4754 100000:100030"

echo "# what Proxmox VE writes into a debian container, and the settings on the state mount"
r=$LXC/rootfs
echo retronet > "$r/etc/hostname"
printf '127.0.0.1 localhost\n127.0.1.1 retronet\n' > "$r/etc/hosts"
printf 'nameserver %s\n' "$(ip -4 -o addr show lxcbr0 | awk '{ sub(/\/.*/, "", $4); print $4 }')" > "$r/etc/resolv.conf"
cat > "$r/etc/network/interfaces" <<EOF
auto lo
iface lo inet loopback

auto retro
iface retro inet static
	address $ADDR/24

auto uplink
iface uplink inet dhcp
EOF
chown 100000:100000 "$r/etc/hostname" "$r/etc/hosts" "$r/etc/resolv.conf" "$r/etc/network/interfaces"
printf 'address = %s/24\nmodem = yes\n' "$ADDR" > "$STATE/retronet.conf"
chown 100000:100000 "$STATE/retronet.conf"
chmod 0640 "$STATE/retronet.conf"

echo "# the retro bridge (no address on the host) with a guest in a network namespace"
ip link add "$BR" type bridge
ip link set "$BR" up
ip netns add "$NS"
ip link add rntestv0 type veth peer name rntestv1
ip link set rntestv0 master "$BR" up
ip link set rntestv1 netns "$NS"
ip -n "$NS" link set lo up
ip -n "$NS" link set rntestv1 up

cat > "$LXC/config" <<EOF
lxc.uts.name = retronet
lxc.arch = amd64
lxc.include = /usr/share/lxc/config/common.conf
lxc.include = /usr/share/lxc/config/userns.conf
lxc.idmap = u 0 100000 65536
lxc.idmap = g 0 100000 65536
lxc.rootfs.path = dir:$LXC/rootfs
lxc.apparmor.profile = generated
lxc.apparmor.allow_nesting = 0
lxc.net.0.type = veth
lxc.net.0.link = $BR
lxc.net.0.name = retro
lxc.net.0.flags = up
lxc.net.1.type = veth
lxc.net.1.link = lxcbr0
lxc.net.1.name = uplink
lxc.net.1.flags = up
# the device list of Proxmox VE's own common.conf (lxc-pve uses cgroup2 keys; Ubuntu's common.conf
# has only the cgroup1 ones, so one cgroup2 rule alone would leave even /dev/null denied), then
# what dev0: /dev/ppp adds
lxc.cgroup2.devices.deny = a
lxc.cgroup2.devices.allow = c *:* m
lxc.cgroup2.devices.allow = b *:* m
lxc.cgroup2.devices.allow = c 1:3 rwm
lxc.cgroup2.devices.allow = c 1:5 rwm
lxc.cgroup2.devices.allow = c 1:7 rwm
lxc.cgroup2.devices.allow = c 1:8 rwm
lxc.cgroup2.devices.allow = c 1:9 rwm
lxc.cgroup2.devices.allow = c 5:0 rwm
lxc.cgroup2.devices.allow = c 5:1 rwm
lxc.cgroup2.devices.allow = c 5:2 rwm
lxc.cgroup2.devices.allow = c 136:* rwm
lxc.cgroup2.devices.allow = c 10:200 rwm
lxc.cgroup2.devices.allow = c 108:0 rwm
lxc.mount.entry = $LXC/passthrough/ppp dev/ppp none bind,create=file 0 0
lxc.mount.entry = $STATE var/lib/retronet none bind,create=dir 0 0
lxc.mount.entry = $MODEM_DIR run/wsh-retro/modem none bind,create=dir 0 0
lxc.console.logfile = /tmp/$CT-console.log
EOF

echo "# start"
: > /tmp/$CT-console.log
if ! lxc-start -n "$CT" -l INFO -o /tmp/$CT-lxc.log; then
	nok "lxc-start"
	exit 1
fi
ok "lxc-start"
if wait_healthy 90; then ok "the gateway is healthy"; else nok "the gateway is healthy (180 s)"; exit 1; fi

pid1=$(att cat /proc/1/cmdline | tr '\0' ' ')
expect "PID 1 is the template's init ($pid1)" grep -q '/sbin/init' <<< "$pid1"
uplink=$(att ip -4 -o addr show uplink | awk '{ print $4 }')
expect "the uplink has an address from lxcbr0 by DHCP (${uplink:-none})" test -n "$uplink"
expect "the retro side has the gateway's address from the state mount's settings" \
	sh -c "lxc-attach -n $CT -- ip -4 -o addr show retro | grep -q ' $ADDR/24 '"
expect "the gateway read /var/lib/retronet/retronet.conf (RETRONET_CONFIG)" \
	att sh -c 'grep -qa RETRONET_CONFIG=/var/lib/retronet/retronet.conf /proc/[0-9]*/environ'

echo "# a guest on the retro bridge"
lease=$(ip netns exec "$NS" busybox udhcpc -i rntestv1 -n -q -t 10 -s /bin/true 2>&1 | grep -o 'lease of [0-9.]* obtained' || true)
expect "the guest gets a DHCP lease (${lease:-none})" grep -q '^lease of 10\.0\.99\.' <<< "$lease"
ip -n "$NS" addr add 10.0.99.50/24 dev rntestv1
# with an uplink that reaches the internet the proxy first asks the archive about the page, which
# can take longer than a test should wait; the path through the filter and the redirect to the
# proxy is what is checked here (the content is the guest tests' job), so: the connection, and the
# response if one comes within 60 s
expect "port 80 on the gateway reaches the HTTP proxy from the retro side" \
	ip netns exec "$NS" timeout 5 bash -c "exec 3<>/dev/tcp/$ADDR/80"
code=$(ip netns exec "$NS" curl -s -o /dev/null -m 60 -w '%{http_code}' "http://$ADDR/" || true)
echo "# HTTP status from the proxy: ${code:-none}"

echo "# the modem, from the node through the shared directory"
expect "the modem's socket is in the node's $MODEM_DIR" test -S "$MODEM_DIR/modem.sock"
out=$( (printf 'AT\r'; sleep 2) | timeout 10 socat - "UNIX-CONNECT:$MODEM_DIR/modem.sock" | tr -d '\r' || true)
expect "AT gets OK" grep -qx OK <<< "$out"
# a call: CONNECT, then the gateway's pppd waits for the caller's LCP on /dev/ppp
(printf 'ATDT5555\r'; sleep 6) | timeout 15 socat - "UNIX-CONNECT:$MODEM_DIR/modem.sock" > /tmp/$CT-call.out 2>&1 &
call=$!
sleep 4
expect "a call to 5555 gets CONNECT" grep -q CONNECT /tmp/$CT-call.out
expect "pppd runs on /dev/ppp in the unprivileged container" att pgrep -x pppd
wait "$call" 2> /dev/null

echo "# a PPP call from the node, guest_forwarding = yes (the default)"
if dial_node; then ok "the node's pppd is connected ($call_if, $call_addr)"; else nok "the node's pppd did not connect"; sed 's/^/#   /' /tmp/rnct-ppp.log; fi
gw_call_if=$(att sh -c "ip -o -4 addr show | awk '/ peer ${call_addr:-none}\\// { print \$2; exit }'")
expect "forwarding is on for the retro side ($(fwd retro)) and the call's interface ${gw_call_if:-?} ($(fwd "${gw_call_if:-none}"))" \
	test "$(fwd retro)$(fwd "${gw_call_if:-none}")" = 11
expect "... and off for the uplink ($(fwd uplink))" test "$(fwd uplink)" = 0
expect "the gateway answers ARP for the call's address on the segment (proxy ARP)" arp_answer "${call_addr:-10.0.99.200}"
expect "the guest on the segment pings the dial-up call" ip netns exec "$NS" ping -c 2 -W 3 "${call_addr:-10.0.99.200}"
expect "the dial-up call pings the guest" ping -c 2 -W 3 10.0.99.50
hangup_node

echo "# the uplink's DHCP client renews through the gateway's filter"
before=$(journalctl -u lxc-net --no-pager -q 2> /dev/null | grep -c 'DHCPACK(lxcbr0)')
att dhcpcd -4 -n uplink > /dev/null 2>&1
sleep 5
after=$(journalctl -u lxc-net --no-pager -q 2> /dev/null | grep -c 'DHCPACK(lxcbr0)')
expect "a renewal got an ACK from lxcbr0's server ($before then $after)" test "$after" -gt "$before"
expect "the uplink still has its address" sh -c "lxc-attach -n $CT -- ip -4 -o addr show uplink | grep -q inet"

echo "# stop with SIGPWR (lxc-stop, as pct shutdown) and start again"
t0=$(date +%s)
lxc-stop -n "$CT" -t 30
rc=$?
dt=$(($(date +%s) - t0))
expect "lxc-stop stopped it cleanly in ${dt} s (exit $rc, no kill)" test "$rc" = 0 -a "$dt" -lt 30
expect "the supervisor stopped the services" grep -q 'retronet-supervise: stopping' /tmp/$CT-console.log
# and with guest_forwarding = no in the settings
echo 'guest_forwarding = no' >> "$STATE/retronet.conf"
lxc-start -n "$CT" -l INFO -o /tmp/$CT-lxc.log
if wait_healthy 90; then ok "it starts again and turns healthy"; else nok "it starts again and turns healthy"; fi

echo "# a PPP call from the node, guest_forwarding = no"
if dial_node; then ok "the node's pppd is connected ($call_if, $call_addr)"; else nok "the node's pppd did not connect"; sed 's/^/#   /' /tmp/rnct-ppp.log; fi
gw_call_if=$(att sh -c "ip -o -4 addr show | awk '/ peer ${call_addr:-none}\\// { print \$2; exit }'")
expect "forwarding is off: retro side $(fwd retro), the call's interface $(fwd "${gw_call_if:-none}"), uplink $(fwd uplink)" \
	test "$(fwd retro)$(fwd "${gw_call_if:-none}")$(fwd uplink)" = 000
if arp_answer "${call_addr:-10.0.99.200}"; then nok "the gateway does not answer ARP for the call's address"; else ok "the gateway does not answer ARP for the call's address"; fi
expect "the guest does not reach the dial-up call" sh -c "! ip netns exec $NS ping -c 1 -W 2 ${call_addr:-10.0.99.200} > /dev/null 2>&1"
expect "the dial-up call reaches the gateway only, not the guest" sh -c "ping -c 1 -W 2 $ADDR > /dev/null && ! ping -c 1 -W 2 10.0.99.50 > /dev/null 2>&1"
hangup_node

echo
if [ $failed -eq 0 ]; then echo "# all $n passed"; else echo "# $failed of $n failed"; fi
[ $failed -eq 0 ]
