#!/bin/bash
# isp.sh: the stand-in for the ISP machine of the retro net's "ISP era" (stage 5) in the hermetic
# test, until a FreeBSD guest takes its place. A dial-in host as a small ISP of the late 1990s ran
# it: mgetty on each serial line answers the modem's RING (ATA), gives a login prompt, and starts
# pppd when the caller speaks PPP instead (AutoPPP); PAP checks the system's own accounts; each call
# gets an address of the ISP's pool, published on the LAN by proxy ARP; the ISP routes its callers
# to the retro net's gateway, and serves its own home page.
#
# A "serial line" here is a pty that isp-line.py connects to the gateway modem's answering line
# (line-<number>.sock), as the node's relay connects a VM's serial port: one modem per line. It
# hangs the pty up when the modem says NO CARRIER (the caller hung up), as a real line's DCD would.
# When a call ends mgetty (or the login, the shell, pppd it became) exits, as on a real line where
# init starts it again; the line's connection is closed, and it comes back with a new modem.
#
# Environment: ISP_ADDR (this machine on the retro net), GW (the gateway), ISP_POOL (the callers'
# addresses, one per line), ISP_NUMBER (5570), ISP_SOCK_DIR (/run/wsh-retro/modem).
set -u
ADDR=${ISP_ADDR:?} GW=${GW:?} NUMBER=${ISP_NUMBER:-5570} SOCK_DIR=${ISP_SOCK_DIR:-/run/wsh-retro/modem}
read -r -a POOL <<<"${ISP_POOL:?}"
log() { echo "isp: $*" >&2; }

# --- the ISP's own things: an account, a home page, the way out ----------------------------------
id alice >/dev/null 2>&1 || useradd -m -s /bin/bash alice
echo 'alice:alice-isp' | chpasswd
echo 'Welcome to your shell account at Retro ISP.' > /home/alice/.plan
mkdir -p /srv/www
echo '<html><head><title>Retro ISP</title></head><body><h1>RETRO-ISP-HOMEPAGE</h1>Welcome to Retro ISP.</body></html>' > /srv/www/index.html
busybox httpd -p "$ADDR:80" -h /srv/www
ip route replace default via "$GW" 2>/dev/null || log "warning: no default route via $GW"

# --- PPP: one address per call, from a lock file per address (as the gateway's "answer") --------
mkdir -p /run/isp
cat > /etc/ppp/options.isp <<EOF
# The ISP's dial-in PPP, started by mgetty (AutoPPP) on the caller's line.
auth
require-pap
login
refuse-chap
refuse-mschap
refuse-mschap-v2
refuse-eap
name retro-isp
local
nocrtscts
proxyarp
ms-dns $GW
noipv6
nodefaultroute
lcp-echo-interval 30
lcp-echo-failure 4
logfd 2
EOF
# PAP for any client name, checked against the system's accounts ("login")
echo '* retro-isp "" *' > /etc/ppp/pap-secrets
cat > /usr/local/sbin/isp-ppp <<EOF
#!/bin/bash
# mgetty's AutoPPP program: the first free address of the pool, held by pppd through fd 9
for a in ${POOL[*]}; do
  exec 9>/run/isp/\$a.lock
  flock -n 9 && exec /usr/sbin/pppd file /etc/ppp/options.isp $ADDR:\$a
done
echo "isp-ppp: no free address" >&2
exit 1
EOF
chmod 0755 /usr/local/sbin/isp-ppp
sed -i 's|^/AutoPPP/.*|/AutoPPP/ -\ta_ppp\t/usr/local/sbin/isp-ppp|' /etc/mgetty/login.config

# --- mgetty: the modem init, the answer on RING, the login prompt ---------------------------------
cat > /etc/mgetty/mgetty.config <<'EOF'
# The ISP's dial-in lines. The modem is the gateway's (atduck) answering line; a pty has no modem
# control lines, so mgetty does not toggle DTR or watch DCD here (a QEMU serial port with the
# modem's carrier would).
speed 115200
data-only yes
modem-type data
toggle-dtr no
ignore-carrier yes
init-chat "" ATZ OK ATE0 OK
rings 1
answer-chat "" ATA CONNECT \c \r
issue-file /etc/issue.isp
login-prompt @ login: 
fido-send-emsi no
EOF
printf '\r\nRetro ISP dial-in (%s)\r\n\r\n' "$NUMBER" > /etc/issue.isp

line() { # <n>: one dial-in line, again and again
  local tty=ttyL$1 sp mp
  while :; do
    rm -f "/dev/$tty"
    python3 /opt/retronet-test/isp-line.py "$SOCK_DIR/line-$NUMBER.sock" "/dev/$tty" 2>/dev/null &
    sp=$!
    for _ in $(seq 50); do [ -e "/dev/$tty" ] && break; kill -0 $sp 2>/dev/null || break; sleep 0.1; done
    if [ -e "/dev/$tty" ]; then
      mgetty -x 0 "$tty" </dev/null &
      mp=$!
      # the session ends, or the line hangs up (NO CARRIER): mgetty at its login prompt and login
      # do not all end on the pty's hang-up, so the line's end stops what is left, as init would
      wait -n "$sp" "$mp"
      kill -HUP "$mp" 2>/dev/null; sleep 0.5; kill -KILL "$mp" 2>/dev/null
    fi
    kill $sp 2>/dev/null; wait
    sleep 1
  done
}
for ((i = 0; i < ${#POOL[@]}; i++)); do
  line "$i" &
done
log "dial-in on $NUMBER: ${#POOL[@]} lines, callers ${POOL[*]}, home page http://$ADDR/"
wait
