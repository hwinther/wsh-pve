#!/bin/bash
# The caller's half of the ISP test (stage 5, "The ISP era"): a machine with a modem line to the
# gateway dials the ISP (the stand-in, test/isp.sh, or the FreeBSD guest) on its number, which rings the ISP's answering lines.
# A terminal call logs in to a shell account; PPP calls get the ISP's addresses, its home page, and
# the archived web through the ISP's route to the gateway. This container has no network: everything
# goes over the calls. Prints TAP-style lines; exit 1 when any check fails.
set -u
MODEM_SOCK=${MODEM_SOCK:?} NUMBER=${ISP_NUMBER:?} ISP_ADDR=${ISP_ADDR:?} GW=${GW:?} CANARY=${CANARY:?}
# the name server the ISP gives its callers: the gateway (the stand-in), or its own (the FreeBSD ISP)
ISP_DNS=${ISP_DNS:-$GW}
read -r -a POOL <<<"${ISP_POOL:?}"
UA="Mozilla/4.0 (compatible; MSIE 5.0; Windows 98)"
n=0 failed=0
ok()    { n=$((n+1)); echo "ok $n - $*"; }
nok()   { n=$((n+1)); failed=$((failed+1)); echo "not ok $n - $*"; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else nok "$d"; fi; }
has()   { grep -q -- "$1" <<<"$2"; }
in_pool() { [[ " ${POOL[*]} " == *" $1 "* ]]; }
cd /opt/retronet-test || exit 1
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY

at() { local out rc; out=$(python3 modem.py "$@" 2>&1); rc=$?; sed 's/^/#   /' <<<"$out"; return $rc; }
# the same line and dial helpers as dialup-tests.sh
line() {
  socat pty,link="/tmp/$1",raw,echo=0 "$2" 2>"/tmp/socat-$1.log" &
  for _ in $(seq 50); do [ -e "/tmp/$1" ] && break; sleep 0.1; done
  # shellcheck disable=SC2217 # holds the pty open, does not read it
  sleep infinity < "/tmp/$1" &
}
dial() {
  # the ISP answers after the first RING (up to 6 s), and mgetty's answer takes a moment more; the
  # "\rAT" first ends what a refused call may have left in the modem (see dialup-tests.sh)
  printf '%s\n' 'TIMEOUT 30' '"" "\rAT"' 'OK "\c"' 'ABORT BUSY' 'ABORT "NO CARRIER"' 'ABORT ERROR' \
    'ABORT "NO DIALTONE"' '"" ATZ' "OK ATDT$2" 'CONNECT ""' > "/tmp/chat-$1"
  printf '%s\n' 'ABORT ERROR' 'TIMEOUT 5' '"" "\d\d+++\d\d\c"' 'OK ATH0' 'OK ""' > /tmp/hangup
  pppd "/tmp/$1" 115200 connect "chat -f /tmp/chat-$1" disconnect "chat -f /tmp/hangup" \
    noauth local nocrtscts noipdefault nodefaultroute usepeerdns noipv6 user "$3" password "$4" \
    maxfail 1 lcp-echo-interval 0 linkname "$1" updetach logfile "/tmp/ppp-$1.log" >/dev/null 2>&1
}
pid_of()  { sed -n 1p "/run/ppp-$1.pid" 2>/dev/null; }
if_of()   { sed -n 2p "/run/ppp-$1.pid" 2>/dev/null; }
addr_of() { ip -4 -o addr show dev "$(if_of "$1")" 2>/dev/null | awk '{sub("/.*", "", $4); print $4; exit}'; }
peer_of() { ip -4 -o addr show dev "$(if_of "$1")" 2>/dev/null | awk '{sub("/.*", "", $6); print $6; exit}'; }
hangup()  { local p; p=$(pid_of "$1"); [ -n "$p" ] && kill "$p" 2>/dev/null; for _ in $(seq 100); do kill -0 "$p" 2>/dev/null || { sleep 1; return 0; }; sleep 0.2; done; return 1; }

echo "# A terminal call to the ISP ($NUMBER): mgetty answers, a shell account"
check "the ISP's line rings and answers: its banner, login, a shell" at "unix:$MODEM_SOCK" send:ATZ expect:OK \
  "send:ATDT$NUMBER" expect:CONNECT "expect:Retro ISP dial-in" expect:login: send:alice expect:assword \
  send:alice-isp 'expect:$' 'send:echo ISP-SHELL-$((6*7)); cat .plan' expect:ISP-SHELL-42 expect:"Welcome to your shell" \
  send:exit "expect:NO CARRIER"
check "a wrong password gets no shell" at "unix:$MODEM_SOCK" send:ATZ expect:OK "send:ATDT$NUMBER" expect:CONNECT \
  expect:login: send:alice expect:assword send:wrong-password "expect:Login incorrect" absent:'alice@':3 escape expect:OK send:ATH0 expect:OK

echo "# PPP calls to the ISP: PAP against its accounts, its addresses, its home page, the way out"
# the ISP's lines come back with a new modem a second or two after a call
sleep 3
line A "UNIX-CONNECT:$MODEM_SOCK"
if dial A "$NUMBER" alice alice-isp; then
  ok "call A is up ($(addr_of A), peer $(peer_of A))"
else
  nok "call A did not come up"; sed 's/^/#   /' /tmp/ppp-A.log; echo "1..$n"; exit 1
fi
check "call A has an address of the ISP's pool ($(addr_of A))" in_pool "$(addr_of A)"
check "call A's peer is the ISP ($ISP_ADDR), not the gateway" test "$(peer_of A)" = "$ISP_ADDR"
check "the ISP's DNS server for the call is $ISP_DNS" grep -q "^nameserver $ISP_DNS\$" /etc/ppp/resolv.conf
ip -4 route replace default dev "$(if_of A)"
cp /etc/ppp/resolv.conf /etc/resolv.conf
check "the ISP's home page" has RETRO-ISP-HOMEPAGE "$(curl -0 -sS -m 20 -A "$UA" "http://$ISP_ADDR/" 2>&1)"
check "the archived web through the ISP's route to the gateway" has RETRONET-FIXTURE-1999 \
  "$(curl -0 -sS -m 30 -A "$UA" http://www.example.com/ 2>&1)"
check "the LAN canary $CANARY is unreachable through the ISP" bash -c "! ping -c1 -W2 $CANARY >/dev/null 2>&1"

line B "UNIX-CONNECT:$MODEM_SOCK"
if dial B "$NUMBER" alice alice-isp; then ok "call B rides the ISP's second line ($(addr_of B))"; else nok "call B did not come up"; sed 's/^/#   /' /tmp/ppp-B.log; fi
check "calls A and B have different addresses" test "$(addr_of A)" != "$(addr_of B)"
check "a third call finds both lines in use: BUSY" at "unix:$MODEM_SOCK" send:ATZ expect:OK "send:ATDT$NUMBER" expect:BUSY
hangup B
check "after B hangs up, a terminal call gets the free line" at "unix:$MODEM_SOCK" send:ATZ expect:OK \
  "send:ATDT$NUMBER" expect:CONNECT expect:login: escape expect:OK send:ATH0 expect:OK
hangup A
line C "UNIX-CONNECT:$MODEM_SOCK"
# the ISP's lines come back with a new modem a second or two after a call
sleep 3
if dial C "$NUMBER" alice alice-isp; then ok "after both hang up, a new call comes up ($(addr_of C))"; else nok "call C did not come up"; sed 's/^/#   /' /tmp/ppp-C.log; fi
hangup C
line D "UNIX-CONNECT:$MODEM_SOCK"
sleep 3
if dial D "$NUMBER" alice wrong-password; then nok "a PPP call with a wrong password came up"; hangup D; else ok "a PPP call with a wrong password is refused"; fi

echo "1..$n"
[ $failed -eq 0 ] || { echo "# $failed of $n failed"; for f in /tmp/ppp-*.log; do echo "# $f"; sed 's/^/#   /' "$f"; done; exit 1; }
echo "# all $n passed"
