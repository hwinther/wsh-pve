#!/bin/bash
# WRP's test, hermetic (no internet): builds the gateway with WRP (the Dockerfile's stage
# gateway-wrp) and the helpers, brings the gateway up with `wrp = yes` between a retro network, a LAN
# and a fake internet with one page server, and checks from a retro client (test/wrp-client.py: the
# form and the proxy as HTTP/1.0, the picture and a click on its image map, simple HTML mode, what the
# browser must not reach), then from the gateway (DNS name, the filter's counters, the canary's log,
# what the page server saw). Everything is removed at the end. Exit code 0 when every check passes.
#
#   retronet/test-wrp.sh            # KEEP=1 leaves the stack running for a look afterwards
set -uo pipefail
cd "$(dirname "$0")" || exit 1

export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-retronet-wrp-test}
dc() { docker compose -f compose.yml -f compose.wrp-test.yml "$@"; }
n=0 failed=0
ok()  { n=$((n+1)); echo "ok $n - $*"; }
nok() { n=$((n+1)); failed=$((failed+1)); echo "not ok $n - $*"; }

cleanup() {
  if [ $failed -ne 0 ] || [ "${SHOW_LOGS:-0}" = 1 ]; then
    echo "# gateway log (last 80 lines)"
    dc logs --no-color --tail 80 gateway 2>&1 | sed 's/^/#   /'
  fi
  [ "${KEEP:-0}" = 1 ] || dc down -v --remove-orphans >/dev/null 2>&1
}
trap cleanup EXIT

echo "# build"
start=$(date +%s)
dc build gateway fakenet || { nok "build"; exit 1; }
echo "# built in $(( $(date +%s) - start )) s"

dc down -v --remove-orphans >/dev/null 2>&1 # leftovers of a KEEP=1 run
echo "# start the gateway with WRP, the fake internet with its page server and the LAN canary"
if ! dc up -d --wait --wait-timeout 180 gateway fakenet livesite canary; then
  nok "the gateway with WRP became healthy"; exit 1
fi
ok "the gateway with WRP is healthy"

log=$(dc logs --no-color gateway 2>&1)
grep -q "WRP: http://wrp.retro.lan:8080/" <<<"$log" && ok "the gateway announces WRP at http://wrp.retro.lan:8080/" \
  || nok "the gateway announces WRP"
echo "# $(grep -m1 "Chromium's sandbox\|no user namespaces" <<<"$log" | sed 's/.*| //')"
out=$(dc exec -T gateway sh -c 'getent hosts wrp.retro.lan')
grep -q '^192.168.99.1 ' <<<"$out" && ok "wrp.retro.lan is the gateway's address ($out)" || nok "wrp.retro.lan resolves to the gateway ($out)"
out=$(dc exec -T gateway sqlite3 /var/lib/retronet/vintagehive/data/hive.db "SELECT link FROM links WHERE name = 'Today''s web (WRP)'")
[ "$out" = "http://wrp.retro.lan:8080/" ] && ok "VintageHive's portal links to WRP" || nok "VintageHive's portal links to WRP ($out)"

echo "# the retro client"
dc run --rm -T client
rc=$?
[ $rc = 0 ] && ok "the retro client's WRP checks passed" || nok "the retro client's WRP checks ($rc failed)"

echo "# what the browser reached"
site=$(dc logs --no-color livesite 2>&1)
grep -q '"GET / HTTP' <<<"$site" && ok "the page server saw WRP's browser fetch the page" || nok "the page server saw no fetch"
grep -q '"GET /second.html HTTP' <<<"$site" && ok "the page server saw the click's page (/second.html)" || nok "the page server saw no /second.html"
hits=$(dc exec -T canary cat /tmp/hits 2>/dev/null)
[ -z "$hits" ] && ok "the LAN canary saw no connection" || nok "the LAN canary was reached: $hits"
rules=$(dc exec -T gateway nft list table inet retronet)
lo=$(awk '/oifname "lo" meta skuid [0-9]+ counter packets/ && /reject/ && !/\{/ {for (i = 1; i <= NF; i++) if ($i == "packets") print $(i+1); exit}' <<<"$rules")
[ "${lo:-0}" -gt 0 ] && ok "the filter refused WRP's browser on loopback ($lo packets)" || nok "no refusals for WRP's browser on loopback (${lo:-none})"
web=$(awk '/tcp dport \{ 80, 443 \} counter packets/ {for (i = 1; i <= NF; i++) if ($i == "packets") print $(i+1)}' <<<"$rules" | tail -n1)
[ "${web:-0}" -gt 0 ] && ok "the filter let WRP's browser out on 80/443 ($web packets)" || nok "no packets for WRP's browser on 80/443 (${web:-none})"
mem=$(dc exec -T gateway sh -c 'ps -u wrp -o rss= | awk "{s += \$1} END {print int(s / 1024)}"')
echo "# memory of WRP and its browser: ${mem} MiB (RSS, shared pages counted per process)"

echo "1..$n"
[ $failed = 0 ]
