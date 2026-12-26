#!/bin/bash
# The ISP caller's checks of the retro net test (test.sh, stage 5) against the real ISP: the FreeBSD
# 4.11 guest in QEMU (compose.freebsd-isp.yml) in the stand-in's place, its COM1 and COM2 on the
# gateway's answering line 5570 through the node's modem relay with the modem control lines. A
# caller logs in, makes PPP calls and is refused as on the stand-in; then it uses the ISP's services
# (test/isp-services.py), and the tiny QEMU guest dials the ISP too. Hermetic like test.sh, but not in
# CI: it needs the installed disk (FreeBSD's media are the user's own) and the lab image, on the
# Docker host, with /dev/kvm, /dev/net/tun and /dev/ppp.
#
#   ISP_DISK=/path/disk.raw LAB_IMAGE=wsh-sparc-lab retronet/test-freebsd-isp.sh     # KEEP=1 leaves it running
set -uo pipefail
cd "$(dirname "$0")" || exit 1
: "${ISP_DISK:?the raw disk of an installed freebsd411-isp, an absolute path on the Docker host}"
export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-retronet-freebsd-isp} ISP_DISK
export RETRONET_TEST_ARCHIVE_MODE=offline RETRONET_TEST_MODEM=yes
dc() { docker compose -f compose.yml -f compose.test.yml -f compose.freebsd-isp.yml "$@"; }
n=0 failed=0
ok()  { n=$((n+1)); echo "ok $n - $*"; }
nok() { n=$((n+1)); failed=$((failed+1)); echo "not ok $n - $*"; }
passed() { local rc=$1; shift; if [ "$rc" -eq 0 ]; then ok "$*"; else nok "$* (exit $rc)"; fi; }
cleanup() {
  [ $failed -eq 0 ] || dc logs --no-color --tail 60 gateway isp
  if [ "${KEEP:-0}" = 1 ]; then echo "# KEEP=1: left running (docker compose -p $COMPOSE_PROJECT_NAME down -v)"; return; fi
  dc --profile test down -v --remove-orphans >/dev/null 2>&1
}
trap cleanup EXIT

dc build gateway fakenet dialvm isp || { nok "build"; exit 1; }
dc down -v --remove-orphans >/dev/null 2>&1
dc up -d --wait --wait-timeout 180 gateway fakenet canary isp || { nok "the gateway became healthy"; exit 1; }
tar -C test/dataset -czf - v1 | dc exec -T gateway retronet-archive import - >/dev/null || nok "the archive cache's dataset"

echo "# the guest boots"
start=$(date +%s) up=no
for _ in $(seq 90); do
  # a container on the retro segment asks
  page=$(dc run --rm -T --entrypoint curl client -0 -sS -m 3 http://192.168.99.70/ 2>/dev/null)
  if [[ $page == *RETRO-ISP-HOMEPAGE* ]]; then up=yes; break; fi
  sleep 2
done
if [ $up = yes ]; then ok "the ISP's home page on the segment after $(( $(date +%s) - start )) s"; else nok "the ISP guest came up"; exit 1; fi
sleep "${ISP_SETTLE:-10}" # mgetty initializes the modems

dc run --rm -T ispcaller
passed $? "the ISP caller's checks (as against the stand-in)"
sleep 5
dc run --rm -T ispcaller /opt/retronet-test/isp-services.sh
passed $? "a caller uses the ISP's services over PPP"
sleep 5
dc run --rm -T -e MORE=5570/alice/alice-isp -e POOL=192.168.99.200,192.168.99.201,192.168.99.71,192.168.99.72 dialvm
passed $? "a QEMU guest dialled the gateway, then the ISP with the ISP's login, and got the page through it"

echo "1..$n"
[ $failed -eq 0 ] || { echo "# $failed of $n failed"; exit 1; }
echo "# all $n passed"
