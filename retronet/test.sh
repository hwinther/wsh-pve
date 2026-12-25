#!/bin/bash
# The retro net gateway test, hermetic (no internet): builds the gateway and the helpers, brings up
# the gateway between a retro network, a LAN and a fake internet, and checks it from the retro client
# (DHCP, DNS, the 1999 web transparently and through the proxy, instant messaging, isolation), from
# a dial-up client (the modem over TCP and over its UNIX socket, PPP, the same web and isolation),
# from a QEMU guest dialling on its serial port through the node relay, from a caller of a stand-in
# ISP behind one of the modem's answering lines (stage 5), and from the LAN. The 1999
# web comes from the gateway's archive cache replaying a synthetic dataset (offline); then the
# gateway is recreated online, with the modem off, to check the cache's miss path, its store, the
# warm-up command and export/import against a small upstream stub. Everything is removed at the end.
# Exit code 0 when every check passes. The Docker host needs /dev/ppp (modprobe ppp_generic).
#
#   retronet/test.sh            # KEEP=1 leaves the stack running for a look afterwards
#   MODEMCTL_QEMU_DIR=<dir> retronet/test.sh   # also the guest's hang-up with a modemctl QEMU
set -uo pipefail
cd "$(dirname "$0")"

export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-retronet-test}
export RETRONET_TEST_ARCHIVE_MODE=offline RETRONET_TEST_MODEM=yes
dc() { docker compose -f compose.yml -f compose.test.yml "$@"; }
n=0 failed=0
ok()  { n=$((n+1)); echo "ok $n - $*"; }
nok() { n=$((n+1)); failed=$((failed+1)); echo "not ok $n - $*"; }
expect() { local d=$1; shift; if "$@"; then ok "$d"; else nok "$d"; fi; }
tmp=$(mktemp -d)
quiet() { "$@" >/dev/null; }

# requests the upstream stub has seen for one key ("cdx <url>" or "web <url>"), or all
stub() {
  dc exec -T fakenet python3 -c "import json, urllib.request; d = json.load(urllib.request.urlopen('http://127.0.0.1/_stats')); print(sum(d.values()) if '$1' == 'all' else d.get('$1', 0))"
}
# a field of the running archive cache's statistics
acstat() {
  dc exec -T gateway sh -c "retronet-archive stats --server | python3 -c 'import json, sys; print(json.load(sys.stdin)[\"$1\"])'"
}
# forget what VintageHive cached itself, so the next request reaches the archive cache
clear_vh_cache() {
  dc exec -T gateway sqlite3 /var/lib/retronet/vintagehive/data/cache.db "DELETE FROM wayback; DELETE FROM waybackavailability;"
}
# GET from the archive cache inside the gateway: prints the status
acget() {
  dc exec -T gateway python3 -c "import urllib.request, urllib.error
try: print(urllib.request.urlopen('http://127.0.0.1:8890$1').status)
except urllib.error.HTTPError as e: print(e.code)"
}

cleanup() {
  if [ $failed -ne 0 ] || [ "${SHOW_LOGS:-0}" = 1 ]; then
    echo "# gateway log (last 150 lines)"
    dc logs --no-color --tail 150 gateway 2>&1 | sed 's/^/#   /'
    echo "# nftables counters"
    dc exec -T gateway nft list table inet retronet 2>&1 | grep -E 'counter packets [1-9]' | sed 's/^/#   /'
  fi
  [ "${KEEP:-0}" = 1 ] || dc down -v --remove-orphans >/dev/null 2>&1
  rm -rf "$tmp"
}
trap cleanup EXIT

echo "# build"
start=$(date +%s)
dc build gateway fakenet dialvm || { nok "build"; exit 1; }
echo "# built in $(( $(date +%s) - start )) s"
if ! docker run --rm --device /dev/ppp "retronet-testkit:${RETRONET_TAG:-local}" true >/dev/null 2>&1; then
  nok "the Docker host has /dev/ppp (needed by the modem and the dial-up client: modprobe ppp_generic)"; exit 1
fi

dc down -v --remove-orphans >/dev/null 2>&1 # leftovers of a KEEP=1 run
echo "# start the gateway (archive cache offline), the fake internet and the LAN canary"
if ! dc up -d --wait --wait-timeout 180 gateway fakenet canary retrohost isp; then
  nok "the gateway became healthy"; exit 1
fi
ok "the gateway is healthy"

dc exec -T gateway retronet-user add alice alice123 && dc exec -T gateway retronet-user add bob bob123 \
  && ok "two accounts created with retronet-user" || nok "retronet-user add"
out=$(tar -C test/dataset -czf - v1 | dc exec -T gateway retronet-archive import -)
expect "the synthetic dataset imported into the archive cache ($out)" grep -q '"added": 8' <<<"$out"

echo "# LAN side: positive controls"
dc exec -T canary sh -c 'curl -sS -m 5 http://192.168.98.10/ | grep -q CANARY-LAN' \
  && ok "control: the canary answers on the LAN" || nok "control: the canary does not answer"
dc exec -T canary ping -c1 -W2 192.168.98.1 >/dev/null \
  && ok "control: the Docker host answers ping on the LAN (192.168.98.1)" || nok "control: no ping from the Docker host"
before=$(dc exec -T canary cat /tmp/hits | wc -l)

echo "# retro client"
dc run --rm -T client
rc=$?
[ $rc -eq 0 ] && ok "the retro client's checks passed" || nok "the retro client's checks failed (exit $rc)"
dc run --rm -T client /opt/retronet-test/cache-tests.sh offline
rc=$?
[ $rc -eq 0 ] && ok "the retro client's offline cache checks passed" || nok "the retro client's offline cache checks failed (exit $rc)"

echo "# dial-up logins (retronet-dialup)"
expect "retronet-dialup adds a login with a fixed address" \
  quiet dc exec -T gateway retronet-dialup add fixuser --password fix-123 --address 192.168.99.60
for bad in 192.168.99.150 192.168.99.201 192.168.99.1 192.168.98.60; do
  if dc exec -T gateway retronet-dialup add baduser --address $bad >/dev/null 2>&1; then
    nok "retronet-dialup took $bad (DHCP pool, modem_range, the gateway, another subnet)"
  else
    ok "retronet-dialup refuses the address $bad"
  fi
done
if dc exec -T gateway retronet-dialup add dialuser >/dev/null 2>&1; then
  nok "retronet-dialup took a user that modem_pap_secrets has"
else
  ok "retronet-dialup refuses a user that modem_pap_secrets has"
fi
expect "the login is in chap-secrets with its address" \
  dc exec -T gateway grep -q '^"fixuser"[[:space:]]retronet-chap[[:space:]]"fix-123"[[:space:]]192.168.99.60$' /etc/ppp/chap-secrets

echo "# dial-up client"
dc run --rm -T dialer
rc=$?
[ $rc -eq 0 ] && ok "the dial-up client's checks passed" || nok "the dial-up client's checks failed (exit $rc)"
gone=no
for _ in $(seq 20); do
  if dc exec -T gateway sh -c '! pgrep -x pppd >/dev/null && ! ls /sys/class/net | grep -q "^ppp"'; then gone=yes; break; fi
  sleep 0.5
done
expect "every call ended with the client's connection (no pppd, no ppp interface left)" test $gone = yes
expect "the gateway refused the second call of the fixed-address login (ip-pre-up)" \
  dc exec -T gateway grep -q '192.168.99.60 is in another call already' /run/retronet/modem/fixed/refused.log
logs=$(dc logs --no-color gateway 2>&1)
# The interface name depends on the order Docker attaches the networks, which differs between Docker
# versions: look up the one that has the gateway's retro address.
retro_if=$(dc exec -T gateway ip -o -4 addr show | awk '$4 ~ /^192\.168\.99\.1\// {print $2; exit}')
expect "pppd published the dial-up addresses on the retro segment (proxy ARP on ${retro_if:-?})" \
  grep -q "found interface ${retro_if:-none} for proxy arp" <<<"$logs"
grep -i "proxy arp" <<<"$logs" | sort | uniq -c | sed 's/^/#   /'
expect "atduck logged no Perl warnings" bash -c '! grep -q "Use of uninitialized" <<<"$1"' _ "$logs"

echo "# stage 5: a caller dials the stand-in ISP on the answering line 5570"
expect "the gateway listens for the ISP's lines (line-5570.sock)" dc exec -T gateway test -S /run/wsh-retro/modem/line-5570.sock
expect "the dial plan has the answering line" dc exec -T gateway grep -q '^<5570> type=Line line=5570$' /run/retronet/modem/DialPlan.pm
dc run --rm -T ispcaller
rc=$?
[ $rc -eq 0 ] && ok "the ISP caller's checks passed" || nok "the ISP caller's checks failed (exit $rc)"
expect "atduck is still up after the ISP calls" quiet dc exec -T gateway pgrep -f /opt/atduck/atduck

echo "# hang-up: a terminal call ends with the line"
# atduck's telnet connections to the whitelisted BBS (192.88.99.10:2323), seen from the gateway
bbs_calls() { dc exec -T gateway ss -Htn state established dst 192.88.99.10:2323 | grep -c . ; }
until_calls() { local i; for i in $(seq 20); do [ "$(bbs_calls)" = "$1" ] && return 0; sleep 0.5; done; return 1; }
expect "no BBS call is up before the hang-up checks" until_calls 0
expect "TCP listener: a caller reaches the BBS (5553) and then just closes the connection" \
  quiet dc run --rm -T dialer python3 modem.py tcp:192.168.97.2:6400 send:ATZ expect:OK send:ATDT5553 expect:RETRONET-TEST-BBS
expect "TCP listener: the BBS call ends when the caller closes the connection (a PC's adapter drops it)" until_calls 0
# the node's relay (modem-relay) with a stand-in for QEMU's socket with modemctl=on (relay-test.py)
dc run --rm -T -e HOLD=5 dialer python3 relay-test.py UNIX-CONNECT:/run/wsh-retro/modem/modem.sock \
  > "$tmp/relay.out" 2> "$tmp/relay.err" &
relay_pid=$!
wait_for() { local i; for i in $(seq 120); do grep -q "^$1" "$tmp/relay.out" && return 0; sleep 0.5; done; return 1; }
if wait_for BBS-UP; then
  expect "relay: the BBS call is up on the gateway during the call" until_calls 1
  wait_for HUNG-UP
  expect "relay: the guest's hang-up (DTR low, QEMU closes the socket) ends the BBS call on the gateway" until_calls 0
else
  nok "relay: the BBS call did not come up"
fi
wait $relay_pid
rc=$?
sed 's/^/#   /' "$tmp/relay.out"
sed 's/^/#   relay: /' "$tmp/relay.err" | head -20
[ $rc -eq 0 ] && ok "the node relay's checks passed (DTR low: no call; DTR up: AT, the BBS; hang-up; back)" \
  || nok "the node relay's checks failed (exit $rc)"

dc run --rm -T dialvm
rc=$?
[ $rc -eq 0 ] && ok "a QEMU guest dialled on its serial port through the node relay into the modem's UNIX socket and fetched the page, on 5555, 5557 (PAP), 5559 (MS-CHAPv2) and 5560 (MPPE)" \
  || nok "the QEMU guest's dial-up failed (exit $rc)"
# the same guest calls the stand-in ISP after its first call: the ISP's own login and pool, the
# archived web through the ISP (stage 5)
dc run --rm -T -e MORE=5570/alice/alice-isp -e POOL=192.168.99.200,192.168.99.201,192.168.99.71,192.168.99.72 dialvm
rc=$?
[ $rc -eq 0 ] && ok "the QEMU guest dialled the ISP (5570) with the ISP's login, got the ISP's address and the page through it" \
  || nok "the QEMU guest's call to the ISP failed (exit $rc)"
# The guest's hang-up of a terminal call through QEMU itself needs a QEMU with modemctl (pve-qemu's),
# which Debian's is not: MODEMCTL_QEMU_DIR= a directory with a pve-qemu qemu-system-x86_64 built for
# Debian 13, its pc-bios/ and the libraries it needs beyond Debian's QEMU (libproxmox_backup_qemu)
# runs it; CI skips it.
if [ -n "${MODEMCTL_QEMU_DIR:-}" ]; then
  dc run --rm -T -v "$MODEMCTL_QEMU_DIR:/q:ro" -e MODEMCTL=1 -e QEMU=/q/qemu-system-x86_64 -e LD_LIBRARY_PATH=/q \
    -e BBS=5553 -e BANNER=RETRONET dialvm
  rc=$?
  [ $rc -eq 0 ] && ok "a QEMU guest with modemctl: PPP, then a BBS call it hangs up by closing its port (DTR drops), then OK on the next open" \
    || nok "the QEMU guest's terminal call with modemctl failed (exit $rc)"
  # the modem's carrier (modemctl-carrier): pppd waits for DCD, and a BBS that hangs up by itself
  # ends the call with NO CARRIER and DCD off in the guest
  dc run --rm -T -v "$MODEMCTL_QEMU_DIR:/q:ro" -e MODEMCTL=1 -e CARRIER=1 -e QEMU=/q/qemu-system-x86_64 \
    -e LD_LIBRARY_PATH=/q -e BBS=5553 -e BANNER=RETRONET -e FAR=5554 -e FARBANNER=BYEBBS -e MORE= dialvm
  rc=$?
  [ $rc -eq 0 ] && ok "a QEMU guest with modemctl-carrier: PPP waits for DCD; the far end's hang-up gives NO CARRIER and DCD off" \
    || nok "the QEMU guest's carrier checks failed (exit $rc)"
else
  echo "# skip: the guest's hang-up through QEMU's modemctl (set MODEMCTL_QEMU_DIR)"
fi
out=$(dc run --rm -T stranger)
expect "the TCP listener ignores an address not on the allow-list ($(head -n1 <<<"$out"))" test "$(cut -d' ' -f1 <<<"$out")" = TIMEOUT

echo "# LAN side"
for port in 1990 80 53 5190 8890 22 6400; do
  if dc exec -T canary python3 probe.py 192.168.98.2 $port | grep -q '^CONNECTED'; then
    nok "the gateway answers on its uplink address, port $port"
  else
    ok "nothing on the gateway's uplink address, port $port"
  fi
done
dc exec -T canary sh -c '! dig +short +time=2 +tries=1 @192.168.98.2 hive.com | grep -v "^;" | grep -q .' \
  && ok "no DNS for the LAN on the gateway's uplink address" || nok "the gateway answers DNS on the uplink"
hits=$(dc exec -T canary cat /tmp/hits)
extra=$(sed "1,${before}d" <<<"$hits")
if [ -z "$extra" ]; then
  ok "the canary saw no connection from the retro side or the gateway"
else
  nok "the canary was reached: $extra"
fi

echo "# archive cache, offline"
expect "nothing reached the upstream stub while offline" test "$(stub all)" = 0
expect "the archive cache answered from its store ($(acstat hits) hits, $(acstat upstream_requests) upstream requests)" \
  test "$(acstat hits)" -gt 0 -a "$(acstat upstream_requests)" = 0

echo "# egress: only the archive cache reaches the web"
probe_as() { dc exec -T gateway setpriv --reuid="$1" --regid="$1" --init-groups timeout 5 bash -c "exec 3<>/dev/tcp/$2/${3:-80}" >/dev/null 2>&1; }
if probe_as vintagehive 192.88.99.10; then nok "VintageHive's user can open port 80 on the internet"; else ok "VintageHive's user cannot open port 80 on the internet (the stub)"; fi
if probe_as archivecache 192.88.99.10; then ok "the archive cache's user can"; else nok "the archive cache's user cannot reach the upstream"; fi
if probe_as archivecache 192.168.98.10; then nok "the archive cache's user reaches the LAN canary"; else ok "the archive cache's user cannot reach the LAN canary"; fi
rules=$(dc exec -T gateway nft list chain inet retronet output)
vh_uid=$(dc exec -T gateway id -u vintagehive | tr -d '\r')
if probe_as modem 192.88.99.10 2323; then ok "the modem's user reaches its whitelisted BBS (192.88.99.10:2323)"; else nok "the modem's user cannot reach its whitelisted BBS"; fi
if probe_as modem 192.88.99.10 80; then nok "the modem's user can open port 80 on the internet"; else ok "the modem's user cannot reach any other port of that host"; fi
if probe_as modem 192.168.98.10 80; then nok "the modem's user reaches the LAN canary"; else ok "the modem's user cannot reach the LAN canary"; fi
if probe_as modem 192.168.99.1 1990; then nok "the modem's user reaches the gateway's proxy"; else ok "the modem's user cannot reach the gateway's other services"; fi
expect "no rule lets VintageHive out except to ProtoWeb's port 7851" \
  bash -c "[ \"\$(grep -E 'skuid (vintagehive|$vh_uid) ' <<<\"\$1\" | grep -v 'oifname \"lo\"' | grep -vc 'dport 7851')\" = 0 ]" _ "$rules"

echo "# stop and start"
web_before=$(acstat web)
s=$(date +%s)
dc stop -t 20 gateway >/dev/null 2>&1
e=$(( $(date +%s) - s ))
[ $e -lt 15 ] && ok "the gateway stops on SIGTERM (${e} s)" || nok "the gateway took ${e} s to stop"
if dc start gateway >/dev/null 2>&1 && dc up -d --wait --wait-timeout 120 gateway >/dev/null 2>&1; then
  ok "the gateway starts again on its existing state"
else
  nok "the gateway did not come back"
fi
grep -qx alice <<<"$(dc exec -T gateway retronet-user list)" && ok "accounts survive the restart" || nok "accounts lost on restart"
grep -qx "fixuser 192.168.99.60" <<<"$(dc exec -T gateway retronet-dialup list)" && ok "dial-up logins survive the restart" || nok "dial-up logins lost on restart"

echo "# guest_forwarding = no (gateway recreated)"
export RETRONET_TEST_FORWARDING=no
if dc up -d --wait --wait-timeout 120 gateway >/dev/null 2>&1; then
  ok "the gateway is recreated with guest_forwarding = no"
else
  nok "the gateway did not come back with guest_forwarding = no"
fi
expect "... and its forward chain accepts nothing" bash -c '! grep -q accept <<<"$1"' _ "$(dc exec -T gateway nft list chain inet retronet forward)"
dc run --rm -T dialer /opt/retronet-test/dialup-tests.sh guests
rc=$?
[ $rc -eq 0 ] && ok "with guest_forwarding = no a call reaches the gateway only" || nok "the checks with guest_forwarding = no failed (exit $rc)"
export RETRONET_TEST_FORWARDING=yes
expect "the archive store survives the restart ($web_before captures)" test "$(acstat web)" = "$web_before"

echo "# archive cache, online, and the modem off (gateway recreated)"
export RETRONET_TEST_ARCHIVE_MODE=online RETRONET_TEST_MODEM=no
if dc up -d --wait --wait-timeout 120 gateway >/dev/null 2>&1; then
  ok "the gateway is recreated with the archive cache online and the modem off"
else
  nok "the gateway did not come back online"
fi
expect "with the modem off, no atduck runs" dc exec -T gateway sh -c '! pgrep -f "^perl /opt/atduck/" >/dev/null'
expect "... and no socket is left in /run/wsh-retro/modem" dc exec -T gateway test ! -e /run/wsh-retro/modem/modem.sock
expect "... and the filter has no TCP listener rule" bash -c '! grep -q "dport 6400" <<<"$1"' _ "$(dc exec -T gateway nft list chain inet retronet input)"
out=$(dc run --rm -T dialer python3 probe.py 192.168.97.2 6400)
expect "... and the allowed address gets no answer on port 6400 ($(head -n1 <<<"$out"))" test "$(cut -d' ' -f1 <<<"$out")" != CONNECTED
clear_vh_cache
dc run --rm -T client /opt/retronet-test/cache-tests.sh online
rc=$?
[ $rc -eq 0 ] && ok "the retro client's online cache checks passed" || nok "the retro client's online cache checks failed (exit $rc)"
expect "the miss went upstream once: one lookup, one page, one image" \
  test "$(stub 'cdx http://stub.example.com/')$(stub 'web http://stub.example.com/')$(stub 'web http://stub.example.com/stub.gif')" = 111
expect "the 429 was retried once (two lookups for busy.example.com)" test "$(stub 'cdx http://busy.example.com/')" = 2
expect "the dataset's page did not go upstream" test "$(stub 'cdx http://www.example.com/')" = 0
upstream_before=$(stub all)
clear_vh_cache
dc run --rm -T client /opt/retronet-test/cache-tests.sh again
rc=$?
[ $rc -eq 0 ] && ok "the retro client's repeat checks passed" || nok "the retro client's repeat checks failed (exit $rc)"
expect "the second request was served from the store, without an upstream request" test "$(stub all)" = "$upstream_before"

echo "# warm-up"
out=$(dc exec -T gateway retronet-warm --requisites http://warm.example.com/ http://nothing.example.com/)
sed 's/^/#   /' <<<"$out"
expect "retronet-warm archives a page and its image" grep -q 'archived *http://warm.example.com/ .*requisites 1/1' <<<"$out"
expect "retronet-warm reports what is not archived" grep -q 'not archived *http://nothing.example.com/' <<<"$out"
dc exec -T gateway retronet-warm http://nothing.example.com/ >/dev/null
expect "\"not archived\" is cached too (one upstream lookup for two warm-ups)" test "$(stub 'cdx http://nothing.example.com/')" = 1

echo "# export and import"
dc exec -T gateway retronet-archive export - > "$tmp/store.tgz"
web=$(acstat web) cdx=$(acstat cdx)
expect "export writes the store ($(wc -c < "$tmp/store.tgz") bytes, $web captures, $cdx lookups)" test -s "$tmp/store.tgz"
dc exec -T gateway retronet-archive purge --yes >/dev/null
expect "purge empties the store" test "$(acstat web)" = 0
out=$(dc exec -T gateway retronet-archive import - < "$tmp/store.tgz")
expect "import restores it ($out)" test "$(acstat web)" = "$web" -a "$(acstat cdx)" = "$cdx"
upstream_before=$(stub all)
expect "an imported capture is served" test "$(acget '/web/19990605120000if_/http://warm.example.com/')" = 200
expect "... from the store, without an upstream request" test "$(stub all)" = "$upstream_before"
if printf 'not a tarball' | dc exec -T gateway retronet-archive import - >/dev/null 2>&1; then
  nok "import accepted garbage"
else
  ok "import refuses garbage"
fi

echo "1..$n"
echo "# image: $(docker image inspect "retronet-gateway:${RETRONET_TAG:-local}" --format '{{.Size}}' | awk '{printf "%.0f MB", $1/1000000}')"
[ $failed -eq 0 ] || { echo "# $failed of $n failed"; exit 1; }
echo "# all $n passed"
