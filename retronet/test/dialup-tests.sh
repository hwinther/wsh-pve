#!/bin/bash
# The dial-up half of the test: a machine with a modem line to the gateway, over the gateway's TCP
# listener (a relay from another node, a serial-to-TCP adapter) and over its UNIX socket (the relay
# from a VM's serial port on the same node). A line is socat between a pty and the modem; pppd and
# chat dial on the pty as a Linux guest does on its serial port. This container's only other network
# is the one it reaches the TCP listener on; everything else must go over PPP.
# Prints TAP-style lines; exit 1 when any check fails.
#
#   dialup-tests.sh            everything
#   dialup-tests.sh guests     one call and the way to a NIC guest only (the gateway with
#                              guest_forwarding = no: FORWARDING=no)
set -u
GW=${GW:?} GW_UPLINK=${GW_UPLINK:?} CANARY=${CANARY:?} HOSTGW=${HOSTGW:?} FAKE=${FAKE:?} EXAMPLE_IP=${EXAMPLE_IP:?}
MODEM_TCP=${MODEM_TCP:?} MODEM_SOCK=${MODEM_SOCK:?} POOL=${POOL:?} PAP_USER=${PAP_USER:?} PAP_PASS=${PAP_PASS:?}
FIX_USER=${FIX_USER:?} FIX_PASS=${FIX_PASS:?} FIX_ADDR=${FIX_ADDR:?} RETROHOST=${RETROHOST:?} FORWARDING=${FORWARDING:-yes}
UA="Mozilla/4.0 (compatible; MSIE 5.0; Windows 98)"
n=0 failed=0
ok()    { n=$((n+1)); echo "ok $n - $*"; }
nok()   { n=$((n+1)); failed=$((failed+1)); echo "not ok $n - $*"; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else nok "$d"; fi; }
has()   { grep -q -- "$1" <<<"$2"; }
hasnt() { ! grep -q -e CANARY-LAN -e ApiVersion <<<"$1"; }
first() { head -n1 <<<"$1" | cut -d' ' -f1; }
in_pool() { [[ " $POOL " == *" $1 "* ]]; }
cd /opt/retronet-test || exit 1
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY

# modem.py with its output indented as comments; the exit code is modem.py's
at() { local out rc; out=$(python3 modem.py "$@" 2>&1); rc=$?; sed 's/^/#   /' <<<"$out"; return $rc; }

# line <name> <socat address>: a pty at /tmp/<name> connected to the modem. A process holds the pty
# open between calls, so socat keeps the connection (and the modem) when pppd closes it.
line() {
  socat pty,link="/tmp/$1",raw,echo=0 "$2" 2>"/tmp/socat-$1.log" &
  for _ in $(seq 50); do [ -e "/tmp/$1" ] && break; sleep 0.1; done
  # shellcheck disable=SC2217 # holds the pty open, does not read it
  sleep infinity < "/tmp/$1" &
}
# dial <line> <number> <user> <password> [pppd option]: pppd dials and stays in the background once
# the link is up (exit code 0), as a Linux guest would; the scripts are the ones in the dial-up
# guide. The dial script ends a partial command line first ("\rAT", before the ABORTs): when the far
# end hangs up before the guest's pppd is done (a refused login), the guest's last LCP frames reach
# the modem in command mode, and their text ("Failed to authenticate ourselves to peer") leaves an
# "at" with no line end, which the next ATZ completes into a command that answers NO CARRIER.
dial() {
  printf '%s\n' 'TIMEOUT 15' '"" "\rAT"' 'OK "\c"' 'ABORT BUSY' 'ABORT "NO CARRIER"' 'ABORT ERROR' \
    'ABORT "NO DIALTONE"' '"" ATZ' "OK ATDT$2" 'CONNECT ""' > "/tmp/chat-$1"
  printf '%s\n' 'ABORT ERROR' 'TIMEOUT 5' '"" "\d\d+++\d\d\c"' 'OK ATH0' 'OK ""' > /tmp/hangup
  pppd "/tmp/$1" 115200 connect "chat -f /tmp/chat-$1" disconnect "chat -f /tmp/hangup" \
    noauth local nocrtscts noipdefault nodefaultroute usepeerdns noipv6 user "$3" password "$4" \
    maxfail 1 lcp-echo-interval 0 linkname "$1" updetach logfile "/tmp/ppp-$1.log" ${5:-} >/dev/null 2>&1
}
pid_of()  { sed -n 1p "/run/ppp-$1.pid" 2>/dev/null; }
if_of()   { sed -n 2p "/run/ppp-$1.pid" 2>/dev/null; }
addr_of() { ip -4 -o addr show dev "$(if_of "$1")" 2>/dev/null | awk '{print $4; exit}'; }
peer_of() { ip -4 -o addr show dev "$(if_of "$1")" 2>/dev/null | awk '{sub("/.*", "", $6); print $6; exit}'; }
hangup()  { local p; p=$(pid_of "$1"); [ -n "$p" ] && kill "$p" 2>/dev/null; for _ in $(seq 100); do kill -0 "$p" 2>/dev/null || { sleep 1; return 0; }; sleep 0.2; done; return 1; }

# guests <line>: the way between a call and a NIC guest on the segment (RETROHOST), as
# guest_forwarding says; and still nothing beyond the retro subnet
guests() {
  local if out
  if=$(if_of "$1")
  ip -4 route replace "$RETROHOST" dev "$if"
  if [ "$FORWARDING" = yes ]; then
    check "forwarding: ping from the call to the NIC guest $RETROHOST" bash -c "ping -c1 -W3 $RETROHOST >/dev/null 2>&1"
    check "forwarding: port 80 of the NIC guest is the guest itself, not the archive proxy" \
      has RETRONET-RETROHOST "$(curl --http0.9 -sS -m 10 "http://$RETROHOST/" 2>&1)"
    out=$(python3 probe.py "$RETROHOST" 8000)
    check "forwarding: the NIC guest reaches the call's address back (proxy ARP; $(tr '\n' ' ' <<<"$out"))" has PINGBACK-OK "$out"
  else
    check "no forwarding: no ping from the call to the NIC guest $RETROHOST" bash -c "! ping -c1 -W2 $RETROHOST >/dev/null 2>&1"
    out=$(curl --http0.9 -sS -m 10 "http://$RETROHOST/" 2>&1)
    check "no forwarding: port 80 of the NIC guest ends at the archive proxy, not the guest" bash -c '! grep -q RETRONET-RETROHOST <<<"$1"' _ "$out"
    out=$(python3 probe.py "$RETROHOST" 8000)
    check "no forwarding: other ports of the NIC guest are refused by the gateway ($(head -n1 <<<"$out"))" test "$(first "$out")" = REFUSED
  fi
  check "the LAN canary $CANARY is still unreachable from the call" bash -c "! ping -c1 -W2 $CANARY >/dev/null 2>&1"
  out=$(python3 probe.py "$CANARY" 8080)
  check "... and its port 8080 still refused by the gateway ($(head -n1 <<<"$out"))" test "$(first "$out")" = REFUSED
}

if [ "${1:-}" = guests ]; then
  echo "# A call with guest_forwarding = $FORWARDING"
  line A "TCP:$MODEM_TCP"
  if dial A 5555 any any; then ok "the call is up ($(addr_of A))"; else nok "the call did not come up"; fi
  ip -4 route replace default dev "$(if_of A)"
  guests A
  hangup A
  echo "1..$n"
  [ $failed -eq 0 ] || { echo "# $failed of $n failed"; sed 's/^/#   /' /tmp/ppp-A.log; exit 1; }
  echo "# all $n passed"
  exit 0
fi

echo "# The modem, without PPP"
check "ATZ answers OK on the TCP listener ($MODEM_TCP)" at "tcp:$MODEM_TCP" send:ATZ expect:OK send:ATI3 expect:ATduck
check "ATZ answers OK on the UNIX socket ($MODEM_SOCK)" at "unix:$MODEM_SOCK" send:ATZ expect:OK
check "two connections are two modems: each answers its own ATZ" \
  bash -c "python3 modem.py tcp:$MODEM_TCP send:ATZ expect:OK escape send:ATZ expect:OK >/dev/null & python3 modem.py unix:$MODEM_SOCK send:ATZ expect:OK escape send:ATZ expect:OK >/dev/null; r=\$?; wait \$! && [ \$r = 0 ]"
for number in 5550 5551 5556 8,192168098010 8,canary.example.net 9,5551234 62442 6001; do
  check "no number but the configured ones: ATDT$number gives NO DIALTONE" at "tcp:$MODEM_TCP" send:ATZ expect:OK "send:ATDT$number" "expect:NO DIALTONE"
done
check "the whitelisted BBS number (5553) connects to its host" at "tcp:$MODEM_TCP" send:ATZ expect:OK send:ATDT5553 expect:CONNECT expect:RETRONET-TEST-BBS escape expect:OK send:ATH0 expect:OK
check "the gateway's own BBS (5552) answers" at "unix:$MODEM_SOCK" send:ATZ expect:OK send:ATDT5552 expect:CONNECT absent:"NO CARRIER":3 escape expect:OK send:ATH0 expect:OK

echo "# Call A: PPP over the TCP listener, number 5555, any user name and password"
line A "TCP:$MODEM_TCP"
if dial A 5555 "nobody-in-particular" "any-password"; then
  ok "call A is up ($(if_of A))"
else
  nok "call A did not come up"; sed 's/^/#   /' /tmp/ppp-A.log; echo "1..$n"; exit 1
fi
addr_a=$(addr_of A)
check "call A has an address from the dial-up pool: $addr_a" in_pool "$addr_a"
check "call A's peer is the gateway ($(peer_of A))" test "$(peer_of A)" = "$GW"
check "the DNS server handed out over PPP is the gateway" grep -qx "nameserver $GW" /etc/ppp/resolv.conf
ip -4 route replace default dev "$(if_of A)"
cp /etc/ppp/resolv.conf /etc/resolv.conf
check "traffic to the LAN canary would leave over PPP" has "dev $(if_of A)" "$(ip -4 route get "$CANARY")"

echo "# Call A: DNS and the web, as for NIC guests"
q() { dig +short +time=3 +tries=1 "$@" | head -n1; }
check "hive.com resolves to the gateway" test "$(q hive.com)" = "$GW"
check "an instant-messaging sign-on name resolves to the gateway" test "$(q login.oscar.aol.com)" = "$GW"
check "other names are resolved upstream (www.example.com is $EXAMPLE_IP)" test "$(q www.example.com)" = "$EXAMPLE_IP"
check "a DNS server set by hand is answered by the gateway" test "$(q @8.8.8.8 hive.com)" = "$GW"
check "HTTP/1.0 GET http://www.example.com/ (no proxy) returns the 1999 capture" has RETRONET-FIXTURE-1999 "$(curl -0 -sS -m 30 -A "$UA" http://www.example.com/ 2>&1)"
check "proxy $GW:1990 serves the capture" has RETRONET-FIXTURE-1999 "$(curl -0 -sS -m 30 -A "$UA" -x "http://$GW:1990" http://www.example.com/ 2>&1)"
check "telnet to any address reaches the gateway's BBS" test "$(python3 probe.py "$EXAMPLE_IP" 23 | sed 1d | wc -c)" -gt 1
check "instant messaging (OSCAR) to any address reaches the gateway" has CONNECTED "$(python3 probe.py "$EXAMPLE_IP" 5190)"

echo "# Call A: other guests"
guests A

echo "# Call A: isolation"
check "no ping to the LAN canary $CANARY" bash -c "! ping -c1 -W2 $CANARY >/dev/null 2>&1"
check "no ping to the Docker host $HOSTGW" bash -c "! ping -c1 -W2 $HOSTGW >/dev/null 2>&1"
check "no ping to the internet ($FAKE)" bash -c "! ping -c1 -W2 $FAKE >/dev/null 2>&1"
check "ping to the gateway works" bash -c "ping -c1 -W2 $GW >/dev/null 2>&1"
out=$(python3 probe.py "$CANARY" 8080)
check "TCP to the canary's port 8080 is refused by the gateway ($(head -n1 <<<"$out"))" test "$(first "$out")" = REFUSED
check "TCP to the canary's port 80 ends at the archive proxy, not the canary" hasnt "$(python3 probe.py "$CANARY" 80 "GET / HTTP/1.0\r\nHost: $CANARY\r\n\r\n")"
for port in 22 2375 8006; do
  out=$(python3 probe.py "$HOSTGW" $port)
  check "TCP to the Docker host $HOSTGW:$port is refused ($(head -n1 <<<"$out"))" test "$(first "$out")" = REFUSED
done
out=$(python3 probe.py 10.255.0.40 22)
check "TCP to another private address (10.255.0.40:22) is refused ($(head -n1 <<<"$out"))" test "$(first "$out")" = REFUSED
for port in 1990 53 6400; do
  out=$(python3 probe.py "$GW_UPLINK" $port)
  check "the gateway's uplink address $GW_UPLINK:$port is not reachable over PPP ($(head -n1 <<<"$out"))" test "$(first "$out")" != CONNECTED
done
out=$(python3 probe.py "$GW" 6400)
check "the modem's TCP listener is not offered over PPP ($GW:6400: $(head -n1 <<<"$out"))" test "$(first "$out")" != CONNECTED
for url in "http://$CANARY/" "http://$HOSTGW:2375/version" "http://canary.example.net/"; do
  check "proxy request for $url does not reach it" hasnt "$(curl -0 -sS -m 30 -x "http://$GW:1990" "$url" 2>&1)"
done
out=$(python3 probe.py "$EXAMPLE_IP" 443)
check "HTTPS (443) is refused at once ($(head -n1 <<<"$out"))" test "$(first "$out")" = REFUSED

echo "# Call B: PPP over the UNIX socket, number 5557 (users from modem_pap_secrets)"
line B "UNIX-CONNECT:$MODEM_SOCK"
if dial B 5557 "$PAP_USER" "wrong-password"; then
  nok "call B with a wrong password came up"; hangup B
else
  check "a wrong password is refused on 5557" grep -qi "authentication failed" /tmp/ppp-B.log
fi
if dial B 5557 "$PAP_USER" "$PAP_PASS"; then
  ok "call B with the right password is up on the same line ($(if_of B))"
else
  nok "call B did not come up"; sed 's/^/#   /' /tmp/ppp-B.log
fi
addr_b=$(addr_of B)
check "call B has an address from the pool: $addr_b" in_pool "$addr_b"
check "two calls at once have different addresses ($addr_a, $addr_b)" test -n "$addr_b" -a "$addr_a" != "$addr_b"

echo "# A third call while every address is taken"
check "it gets CONNECT, then NO CARRIER" at "tcp:$MODEM_TCP" send:ATZ expect:OK send:ATDT5555 expect:CONNECT "expect:NO CARRIER"

echo "# Hang-up and redial"
check "call A hangs up" hangup A
check "... and redials on the same line" dial A 5555 guest guest
check "... with the address it had: the hang-up freed it ($(addr_of A))" test "$(addr_of A)" = "$addr_a"
ip -4 route replace default dev "$(if_of A)"
check "call B hangs up" hangup B
check "+++ and ATH0 during a PPP call, then a new call on the same connection" \
  at "tcp:$MODEM_TCP" send:ATZ expect:OK send:ATDT5555 expect:CONNECT escape expect:OK send:ATH0 expect:OK \
     send:ATDT5555 expect:CONNECT absent:"NO CARRIER":3 escape expect:OK send:ATH0 expect:OK
check "call A is still up and working" has RETRONET-FIXTURE-1999 "$(curl -0 -sS -m 30 -A "$UA" http://www.example.com/ 2>&1)"
hangup A

echo "# Logins: MS-CHAPv2 (5559), MPPE (5560), a fixed address ($FIX_USER, made with retronet-dialup)"
line D "TCP:$MODEM_TCP"
line E "UNIX-CONNECT:$MODEM_SOCK"
if dial D 5559 "$FIX_USER" "wrong-password"; then
  nok "5559 with a wrong password came up"; hangup D
else
  check "5559 refuses a wrong password" grep -qi "authentication failed" /tmp/ppp-D.log
fi
if dial D 5559 "$FIX_USER" "$FIX_PASS"; then
  ok "call D on 5559 (MS-CHAPv2) is up ($(if_of D))"
else
  nok "call D on 5559 did not come up"; sed 's/^/#   /' /tmp/ppp-D.log
fi
check "call D authenticated with MS-CHAPv2" grep -q "CHAP authentication succeeded" /tmp/ppp-D.log
check "call D has its login's fixed address $FIX_ADDR ($(addr_of D))" test "$(addr_of D)" = "$FIX_ADDR"
ip -4 route replace default dev "$(if_of D)"
check "call D reaches the web" has RETRONET-FIXTURE-1999 "$(curl -0 -sS -m 30 -A "$UA" http://www.example.com/ 2>&1)"
[ "$FORWARDING" = yes ] && guests D
if dial E 5560 "$PAP_USER" "$PAP_PASS"; then
  nok "5560 came up without MPPE"; hangup E
else
  check "5560 refuses a caller that does not encrypt" grep -qi "LCP terminated by peer" /tmp/ppp-E.log
fi
if dial E 5560 "$PAP_USER" "$PAP_PASS" require-mppe-128; then
  ok "call E on 5560 (MS-CHAPv2 and MPPE) is up ($(if_of E))"
else
  nok "call E on 5560 did not come up"; sed 's/^/#   /' /tmp/ppp-E.log
fi
check "call E is encrypted (MPPE 128-bit)" grep -q "MPPE 128-bit" /tmp/ppp-E.log
check "call E has an address from the pool ($(addr_of E))" in_pool "$(addr_of E)"
check "call E hangs up" hangup E
echo "# The fixed-address login in a second call at the same time"
line F "TCP:$MODEM_TCP"
dial F 5557 "$FIX_USER" "$FIX_PASS"
p=$(pid_of F)
gone=no
# (the hang-up script runs first: up to about 10 s)
for _ in $(seq 150); do { [ -z "$p" ] || ! kill -0 "$p" 2>/dev/null; } && { gone=yes; break; }; sleep 0.2; done
check "the second call with $FIX_USER is hung up by the gateway" test $gone = yes
ip -4 route replace default dev "$(if_of D)"
check "call D is still up and working" has RETRONET-FIXTURE-1999 "$(curl -0 -sS -m 30 -A "$UA" http://www.example.com/ 2>&1)"
if [ "$FORWARDING" = yes ]; then
  out=$(python3 probe.py "$RETROHOST" 8000)
  check "... and the NIC guest still reaches call D (its proxy ARP entry stayed)" has PINGBACK-OK "$out"
fi
check "call D hangs up" hangup D
check "... and $FIX_USER dials again at once, on 5557 (PAP)" dial D 5557 "$FIX_USER" "$FIX_PASS"
check "... with the same address ($(addr_of D))" test "$(addr_of D)" = "$FIX_ADDR"
hangup D

echo "1..$n"
[ $failed -eq 0 ] || { echo "# $failed of $n failed"; for f in /tmp/ppp-*.log; do echo "# $f"; sed 's/^/#   /' "$f"; done; exit 1; }
echo "# all $n passed"
