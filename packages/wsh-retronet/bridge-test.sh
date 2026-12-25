#!/bin/sh
# The Docker bridge helper (lib/docker-bridge, run by wsh-retronet-docker-bridge@<bridge>) against
# the real iptables and a real Linux bridge with br_netfilter, in a privileged throwaway container's
# own network namespace (nothing on the Docker host changes):
#
#   docker run --rm --privileged -v "$PWD:/src:ro" debian:trixie sh /src/packages/wsh-retronet/bridge-test.sh
#
# or as root on a host that has iptables and iproute2, in a network namespace of its own:
#
#   ip netns add bt && SRC=$PWD ip netns exec bt sh packages/wsh-retronet/bridge-test.sh; ip netns del bt
#
# Two network namespaces on a bridge, the FORWARD policy DROP and a jump to DOCKER-USER as Docker
# sets them, and bridge-nf-call-iptables = 1: frames between the bridge's ports are dropped until
# "docker-bridge add" inserts its rule (once, however often it runs), pass with it, are dropped
# again after "del", and "add" puts the rule back after Docker has flushed DOCKER-USER. Without a
# DOCKER-USER chain "add" fails and "del" does nothing. The bridge part needs br_netfilter loaded on
# the host (Docker loads it); without it only the rule handling is checked. Exit 0 when all pass.
set -eu
SRC=${SRC:-/src}
helper=$SRC/packages/wsh-retronet/lib/docker-bridge
export DEBIAN_FRONTEND=noninteractive
n=0
fail() { echo "FAIL: $*" >&2; exit 1; }
ok() { n=$((n + 1)); echo "ok $n - $*"; }
check() { d=$1; shift; if "$@"; then ok "$d"; else fail "$d"; fi; }

if ! command -v iptables > /dev/null || ! command -v ping > /dev/null || ! command -v ip > /dev/null; then
	apt-get update -qq
	apt-get install --no-install-recommends --assume-yes -qq iptables iproute2 iputils-ping > /dev/null
fi
echo "# $(iptables --version)"
# a namespace of our own: nothing here may touch a host's filter
[ -z "$(iptables -w -S | grep -v '^-P')" ] || fail "iptables has rules here; run it in a network namespace of its own"
cleanup() {
	for g in a b; do ip netns del "bt-g$g" 2> /dev/null || true; done
	ip link del br-retro 2> /dev/null || true
}
trap cleanup EXIT
rules() { iptables -w -S DOCKER-USER | grep -c -- '-i br-retro -o br-retro -j ACCEPT' || true; }

check "without a DOCKER-USER chain, add fails" sh -c "! sh $helper add br-retro 2> /dev/null"
check "... and del does nothing" sh "$helper" del br-retro

# the guests: two namespaces on a Linux bridge
ip link add br-retro type bridge
ip link set br-retro up
for g in a b; do
	ip netns add "bt-g$g"
	ip link add "v$g" type veth peer name eth0 netns "bt-g$g"
	ip link set "v$g" master br-retro up
	ip -n "bt-g$g" link set eth0 up
done
ip -n bt-ga addr add 10.0.99.10/24 dev eth0
ip -n bt-gb addr add 10.0.99.20/24 dev eth0
# Docker's filter: FORWARD DROP, the jump to DOCKER-USER first
iptables -w -P FORWARD DROP
iptables -w -N DOCKER-USER
iptables -w -A FORWARD -j DOCKER-USER
reach() { ip netns exec bt-ga ping -c 1 -W 1 10.0.99.20 > /dev/null 2>&1; }

netfilter=0
if [ -w /proc/sys/net/bridge/bridge-nf-call-iptables ]; then
	echo 1 > /proc/sys/net/bridge/bridge-nf-call-iptables
	netfilter=1
	check "br_netfilter with FORWARD DROP: the guests on the bridge do not reach each other" sh -c "! $(command -v ip) netns exec bt-ga ping -c 1 -W 1 10.0.99.20 > /dev/null 2>&1"
else
	echo "# skip: no br_netfilter on this host (/proc/sys/net/bridge); only the rule handling is checked"
fi

sh "$helper" add br-retro
sh "$helper" add br-retro > /dev/null
check "add twice: one rule ($(iptables -w -S DOCKER-USER | tr '\n' ' '))" test "$(rules)" = 1
[ "$netfilter" = 0 ] || check "with the rule the guests reach each other" reach
sh "$helper" del br-retro
check "del removes it" test "$(rules)" = 0
[ "$netfilter" = 0 ] || check "... and they no longer do" sh -c "! $(command -v ip) netns exec bt-ga ping -c 1 -W 1 10.0.99.20 > /dev/null 2>&1"
iptables -w -I DOCKER-USER -i br-retro -o br-retro -j ACCEPT
iptables -w -I DOCKER-USER -i br-retro -o br-retro -j ACCEPT
sh "$helper" del br-retro
check "del removes every copy" test "$(rules)" = 0
# a restarted Docker keeps DOCKER-USER but another firewall may flush it; the unit runs add again
sh "$helper" add br-retro > /dev/null
iptables -w -F DOCKER-USER
sh "$helper" add br-retro > /dev/null
check "add after a flush puts it back" test "$(rules)" = 1
[ "$netfilter" = 0 ] || check "... and the guests reach each other again" reach
check "only frames that stay on the bridge: the rule has -i and -o br-retro" \
	sh -c "iptables -w -S DOCKER-USER | grep -qx -- '-A DOCKER-USER -i br-retro -o br-retro -j ACCEPT'"

echo "1..$n"
