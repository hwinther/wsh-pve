#!/bin/bash
# isp-services.sh: a caller of the FreeBSD ISP dials in (PPP, PAP), takes the call as its way out and
# the ISP's name server, and uses the ISP's services (isp-services.py). Run by test-freebsd-isp.sh in
# the caller's container, which has no network but its modem line.
set -u
MODEM_SOCK=${MODEM_SOCK:?} NUMBER=${ISP_NUMBER:?}
cd /opt/retronet-test || exit 1
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
socat pty,link=/tmp/line,raw,echo=0 "UNIX-CONNECT:$MODEM_SOCK" 2>/tmp/socat.log &
for _ in $(seq 50); do [ -e /tmp/line ] && break; sleep 0.1; done
# shellcheck disable=SC2217 # holds the pty open, does not read it
sleep infinity < /tmp/line &
printf '%s\n' 'TIMEOUT 30' '"" "\rAT"' 'OK "\c"' 'ABORT BUSY' 'ABORT "NO CARRIER"' 'ABORT ERROR' '"" ATZ' \
  "OK ATDT$NUMBER" 'CONNECT ""' > /tmp/chat
if ! pppd /tmp/line 115200 connect "chat -f /tmp/chat" noauth local nocrtscts noipdefault defaultroute usepeerdns noipv6 \
  user alice password alice-isp maxfail 1 linkname isp updetach logfile /tmp/ppp.log >/dev/null 2>&1; then
  echo "not ok 1 - the call did not come up"; sed 's/^/#   /' /tmp/ppp.log; exit 1
fi
cp /etc/ppp/resolv.conf /etc/resolv.conf
python3 isp-services.py
