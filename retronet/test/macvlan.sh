#!/bin/bash
# The gateway under plain Docker with a macvlan retro network, as the guide's "On a Docker host"
# shows it, run by hand as root on a Docker host (not CI: it creates a network interface):
#
#   retronet/test/macvlan.sh                 # IMAGE= the gateway image, CLIENT= the test kit image
#
# The retro segment's parent is a dummy interface made for the test (rnmv0), never the host's
# uplink, and the guide's VLAN form is kept: the macvlan network's parent is rnmv0.99, which Docker's
# macvlan driver creates. The gateway gets the guide's compose file (retro network on macvlan, the
# uplink an ordinary bridge network with NAT); a client container on the same macvlan network
# takes a DHCP lease from the gateway and checks DNS, the gateway's own pages, the archived web
# (ONLINE=0 skips it: it needs archive.org) and isolation; the Docker host has no address on the
# segment and cannot reach the gateway there. Everything is removed at the end (KEEP=1 keeps it).
# Exit 0 when every check passes.
set -uo pipefail
IMAGE=${IMAGE:-ghcr.io/hwinther/wsh-pve/retronet-gateway:latest}
# the test kit (udhcpc, dig, curl): docker compose -f retronet/compose.yml --profile trial build guest
CLIENT=${CLIENT:-retronet-testkit:local}
PARENT=${PARENT:-rnmv0}
ONLINE=${ONLINE:-1}
export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-retronet-macvlan}
n=0 failed=0
ok()  { n=$((n+1)); echo "ok $n - $*"; }
nok() { n=$((n+1)); failed=$((failed+1)); echo "not ok $n - $*"; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else nok "$d"; fi; }
[ "$(id -u)" = 0 ] || { echo "run as root on the Docker host" >&2; exit 2; }
ip link show "$PARENT" > /dev/null 2>&1 && { echo "$PARENT exists already; set PARENT" >&2; exit 2; }

tmp=$(mktemp -d)
cleanup() {
  if [ "${KEEP:-0}" != 1 ]; then
    docker compose -f "$tmp/compose.yml" down -v --remove-orphans > /dev/null 2>&1
    ip link del "$PARENT" 2> /dev/null
    rm -rf "$tmp"
  else
    echo "# kept: docker compose -f $tmp/compose.yml down -v; ip link del $PARENT"
  fi
}
trap cleanup EXIT

ip link add "$PARENT" type dummy
ip link set "$PARENT" up
printf 'retronet-macvlan-test\n' > "$tmp/admin-password"
# the guide's compose file, with the dummy parent, and a client on the segment
cat > "$tmp/compose.yml" <<EOF
services:
  gateway:
    image: $IMAGE
    cap_add: [NET_ADMIN]
    restart: unless-stopped
    environment:
      RETRONET_ADDRESS: 10.0.99.1/24
      RETRONET_UPSTREAM_DNS: 9.9.9.9 149.112.112.112
      RETRONET_ADMIN_PASSWORD_FILE: /run/secrets/retronet_admin_password
      # Docker gives the container one default route, and it may pick the retro network's (which
      # the gateway removes): name the uplink's gateway
      RETRONET_UPLINK_GATEWAY: 172.31.99.1
    secrets: [retronet_admin_password]
    networks:
      retro:
        ipv4_address: 10.0.99.1
      uplink: {}
    volumes:
      - state:/var/lib/retronet
  client:
    profiles: [test]
    image: $CLIENT
    cap_add: [NET_ADMIN]
    networks: [retro]
networks:
  retro:
    driver: macvlan
    driver_opts:
      parent: $PARENT.99
    ipam:
      config:
        - subnet: 10.0.99.0/24
          ip_range: 10.0.99.240/29
          gateway: 10.0.99.254
  uplink:
    ipam:
      config:
        - subnet: 172.31.99.0/24
          gateway: 172.31.99.1
secrets:
  retronet_admin_password:
    file: ./admin-password
volumes:
  state:
EOF
cd "$tmp" || exit 1
docker compose up -d gateway > /dev/null 2>&1 || { docker compose up -d gateway; exit 1; }
check "Docker made the VLAN interface $PARENT.99 on the dummy parent" ip -d link show "$PARENT.99"
gw=$(docker compose ps -q gateway)
for _ in $(seq 90); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$gw")" = healthy ] && break
  sleep 2
done
check "the gateway is healthy ($(docker inspect -f '{{.State.Health.Status}}' "$gw"))" \
  test "$(docker inspect -f '{{.State.Health.Status}}' "$gw")" = healthy
route=$(docker exec "$gw" ip -4 route show default)
check "the gateway's default route is the uplink, not the retro network's Docker gateway ($route)" \
  bash -c '[ -n "$1" ] && ! grep -q 10.0.99.254 <<<"$1"' _ "$route"
check "the Docker host has no address on the retro segment" bash -c "! ip -4 -o addr | grep -q ' 10\.0\.99\.'"
check "the Docker host cannot reach the gateway's retro address (macvlan)" bash -c '! ping -c1 -W2 10.0.99.1 > /dev/null 2>&1'

# the client: drop Docker's address, take a lease from the gateway, then the checks
uplink_gw=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' "${COMPOSE_PROJECT_NAME}_uplink")
out=$(docker compose run --rm -T client bash -s "$ONLINE" "$uplink_gw" <<'EOS'
set -u
online=$1 uplink_gw=$2
cd /opt/retronet-test
ip -4 addr flush dev eth0; ip -4 route flush table main
if busybox udhcpc -i eth0 -n -q -t 6 -T 2 -s /opt/retronet-test/udhcpc.script > /tmp/udhcpc.log 2>&1; then
  echo "LEASE $(ip -4 -o addr show dev eth0 | awk '{print $4}')"
else
  echo "NOLEASE"; cat /tmp/udhcpc.log; exit 0
fi
echo "ROUTE $(ip -4 route show default)"
echo "RESOLV $(grep nameserver /etc/resolv.conf | head -n1)"
echo "HIVE $(dig +short +time=3 +tries=1 hive.com | head -n1)"
echo "HOME $(curl -0 -s -m 20 -o /dev/null -w '%{http_code}' http://hive.com/)"
if [ "$online" = 1 ]; then
  echo "ARCHIVE $(curl -0 -s -m 90 -A 'Mozilla/4.0 (compatible; MSIE 5.0; Windows 98)' http://www.netscape.com/ | grep -c -i netscape)"
fi
ping -c1 -W2 9.9.9.9 > /dev/null 2>&1 && echo "PING-INTERNET yes" || echo "PING-INTERNET no"
echo "HOST22 $(python3 probe.py "$uplink_gw" 22 | head -n1 | cut -d' ' -f1)"
EOS
)
sed 's/^/#   /' <<<"$out"
lease=$(sed -n 's/^LEASE //p' <<<"$out")
check "the client got a lease from the gateway ($lease)" bash -c '[[ $1 =~ ^10\.0\.99\.1[0-9][0-9]/24$ ]]' _ "$lease"
check "its default route is the gateway" grep -q '^ROUTE default via 10.0.99.1 ' <<<"$out"
check "its DNS server is the gateway" grep -qx 'RESOLV nameserver 10.0.99.1' <<<"$out"
check "hive.com resolves to the gateway" grep -qx 'HIVE 10.0.99.1' <<<"$out"
check "the gateway's home page (VintageHive) answers" grep -qx 'HOME 200' <<<"$out"
if [ "$ONLINE" = 1 ]; then
  check "the archived www.netscape.com comes through the gateway (online)" bash -c '[ "$(sed -n "s/^ARCHIVE //p" <<<"$1")" -gt 0 ]' _ "$out"
else
  echo "# skip: the archived web (ONLINE=0)"
fi
check "no ping to the internet from the segment" grep -qx 'PING-INTERNET no' <<<"$out"
check "TCP to the Docker host's uplink address $uplink_gw:22 is refused by the gateway" grep -qx 'HOST22 REFUSED' <<<"$out"

echo "1..$n"
[ "$failed" = 0 ]
