#!/bin/sh
# The wsh-wolf package in a throwaway Debian 13 container (as root), no GPU and no systemd running:
#
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-wolf:/deb:ro" -v "$OUT:/out" debian:trixie \
#     sh /src/packages/wsh-wolf/test.sh /deb/wsh-wolf_<version>_amd64.deb /out
#
# 1. A first installation (no hand-made Wolf): every library Wolf and the interpipe plugin need is
#    found (ldd), gst-inspect-1.0 finds interpipesrc and interpipesink on the private plugin path
#    /usr/lib/wsh-wolf/gstreamer-1.0 (and, without it, finds no interpipe elsewhere), Wolf's
#    default configuration is the one the patched Wolf builds with; the postinst made a uuid and
#    the template settings and enabled wsh-wolf.service; systemd-analyze verifies the unit; the
#    unit's start condition skips a configuration without VMs. Wolf, run as the unit runs it
#    (wsh-wolf-run with its environment), answers serverinfo with that uuid as its uniqueid and
#    makes its certificate in /var/lib/wsh-wolf; started again, the same uuid and certificate; an
#    upgrade (the package installed again) leaves the state as it was; remove keeps it, purge
#    removes it and the unit's enable link. The command wsh-wolf (JSON): status without and with
#    Wolf (the uuid, the VMs Wolf has apps for, the API answers), vms (no bus here), clients (none),
#    pair without a request (fails, says why), new-uuid refused for a uuid that isn't empty.
# 2. A hand-made setup as e2e/streaming's `ct` template had it before it took the package: Wolf in
#    /usr/local/bin (the package's binary copied there), wolf-start (tests/hand-made) and the
#    scripts from e2e/streaming, its unit wsh-wolf.service (tests/hand-made) in
#    /etc/systemd/system, /etc/default/wsh-wolf, and a Moonlight client paired
#    (a client certificate in Wolf's config). wolf-start runs Wolf: its uniqueid, its server
#    certificate and the paired client (HTTPS serverinfo with the client's certificate: PairStatus
#    1, another certificate refused) are noted. The package installed while that Wolf runs: the
#    postinst copies the setup (config with the pairing, key and certificate, the settings), keeps
#    the empty uuid, says why it neither enables nor starts the unit and doesn't; the originals are
#    unchanged. After wolf-start --stop, the package's Wolf (as the unit runs it) has the same
#    uniqueid, host name and server certificate, and the client is still paired; so after a
#    restart and an upgrade. wsh-wolf status names the hand-made unit in the way, then lists the
#    paired client; wsh-wolf new-uuid gives the migrated host a uuid, which Wolf then reports, the
#    client still paired; wsh-wolf migrate takes the hand-made setup again (the empty uniqueid
#    back, the client still paired, the package's files in a backup). With the uuid file removed,
#    wsh-wolf-run makes one at the start and says that the paired client sees a new host;
#    wsh-wolf unpair removes the client (an unknown id refused; the client refused after, gone
#    from Wolf's config.toml); with the uuid removed again, no new host is mentioned (no clients
#    paired). Purge removes the package's state, never the hand-made files.
#
# Not here: Wolf under systemd itself (no systemd runs in the container: the unit's sandboxing
# inside a PVE container), a stream (e2e/streaming), a GPU, a real Moonlight client.
#
# OUTDIR gets summary.txt, ldd's output, the package's file list and the logs. Exit 0 when every
# check passes.
set -eu
DEB=${1:?usage: test.sh WSH-WOLF-DEB OUTDIR}
OUT=${2:?usage: test.sh WSH-WOLF-DEB OUTDIR}
SRC=${SRC:-/src}
WOLF=/usr/lib/wsh-wolf/wolf
PLUGINS=/usr/lib/wsh-wolf/gstreamer-1.0
STATE=/var/lib/wsh-wolf
CONF=/etc/wsh-wolf/wsh-wolf.conf
ENABLED=/etc/systemd/system/multi-user.target.wants/wsh-wolf.service
QUERY='serverinfo?uniqueid=0123456789ABCDEF'
export DEBIAN_FRONTEND=noninteractive
fail() { echo "FAIL $*" | tee -a "$OUT/summary.txt"; }
pass() { echo "PASS $*" | tee -a "$OUT/summary.txt"; }
note() { echo "NOTE $*" | tee -a "$OUT/summary.txt"; }
step() { printf '\n== %s\n' "$*"; }
check() { # NAME COMMAND...: PASS when COMMAND succeeds
	name=$1
	shift
	if "$@"; then pass "$name"; else fail "$name"; fi
}
no() { ! "$@" > /dev/null; }
mkdir -p "$OUT"
: > "$OUT/summary.txt"
W=$(mktemp -d)

# an element of an XML reply: its text, "" when empty, MISSING when it isn't there (the helpers
# here print something and succeed, so that set -e doesn't end the test at a failed check)
xml() { # ELEMENT FILE
	python3 -c 'import sys, xml.etree.ElementTree as E
e = E.parse(sys.argv[2]).getroot().find(sys.argv[1])
print("MISSING" if e is None else (e.text or ""))' "$1" "$2" 2> /dev/null || echo UNREADABLE
}
# until Wolf answers serverinfo over HTTP (60 s), the reply in FILE
wolf_up() { # FILE
	for _ in $(seq 120); do
		curl -fsS "http://localhost:47989/$QUERY" > "$1" 2> /dev/null && return 0
		sleep 0.5
	done
	return 1
}
# HTTPS serverinfo with a client certificate: "PairStatus=N", or the HTTP status
pair_status() { # CERT KEY
	code=$(curl -sk -o "$W/https.xml" -w '%{http_code}' --cert "$1" --key "$2" "https://localhost:47984/$QUERY") || code=000
	if [ "$code" = 200 ]; then echo "PairStatus=$(xml PairStatus "$W/https.xml")"; else echo "HTTP $code"; fi
}
# the certificate Wolf's HTTPS port presents, and a certificate file's (SHA-256 fingerprints)
server_fp() {
	openssl s_client -connect localhost:47984 -cert "$W/client.pem" -key "$W/client.key" < /dev/null 2> /dev/null |
		openssl x509 -noout -fingerprint -sha256 2> /dev/null || echo "no certificate from Wolf"
}
file_fp() { openssl x509 -in "$1" -noout -fingerprint -sha256 2> /dev/null || echo "no certificate in $1"; }
sums() { for f in "$@"; do sha256sum "$f" 2> /dev/null || echo "missing $f"; done; }
no_match() { ! grep -Eq "$1" "$2"; } # PATTERN FILE
is_uuid() { printf '%s\n' "$1" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'; }
# wsh-wolf ARGS with JSON output into FILE: its exit status in $ww_rc
ww() { # FILE ARGS...
	f=$1
	shift
	ww_rc=0
	wsh-wolf "$@" --output-format json > "$f" 2> "$f.err" || ww_rc=$?
}
# a Python expression on a JSON file's object d, printed (UNREADABLE when it can't be)
js() { # FILE EXPRESSION
	python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2" 2> /dev/null ||
		echo UNREADABLE
}
foreign_wolf_is() { /usr/lib/wsh-wolf/wsh-wolf-state foreign-wolf | grep -q "$1"; } # EXE
no_foreign_wolf() { ! /usr/lib/wsh-wolf/wsh-wolf-state foreign-wolf > /dev/null; }
# the package's Wolf as wsh-wolf.service runs it: its EnvironmentFile, Environment= and the
# directories systemd would make (VMIDS overrides WOLF_VMIDS)
wolf_pid=
start_package_wolf() { # LOG [VMIDS]
	(
		set -a
		# shellcheck source=/dev/null # the settings: NAME="value" lines
		. "$CONF"
		[ -z "${2:-}" ] || export WOLF_VMIDS="$2"
		set +a
		mkdir -p /run/wsh-wolf
		chmod 0700 /run/wsh-wolf
		export HOME=$STATE STATE_DIRECTORY=$STATE RUNTIME_DIRECTORY=/run/wsh-wolf
		cd "$STATE"
		exec /usr/lib/wsh-wolf/wsh-wolf-run
	) > "$1" 2>&1 &
	wolf_pid=$!
}
# SIGTERM, SIGKILL after 15 s (Wolf sometimes hangs on its way out), then PulseAudio
stop_package_wolf() {
	if [ -n "$wolf_pid" ] && kill "$wolf_pid" 2> /dev/null; then
		for _ in $(seq 75); do
			kill -0 "$wolf_pid" 2> /dev/null || break
			sleep 0.2
		done
		kill -KILL "$wolf_pid" 2> /dev/null || true
		wait "$wolf_pid" 2> /dev/null || true
	fi
	wolf_pid=
	pkill -x pulseaudio 2> /dev/null || true
	sleep 1
}

apt-get update -qq
apt-get install --no-install-recommends --assume-yes -qq gstreamer1.0-tools binutils systemd openssl \
	curl procps python3 > /dev/null

step "1. A first installation"
if apt-get install --no-install-recommends --assume-yes -q "$DEB" > "$OUT/install-fresh.log" 2>&1; then
	pass "install: the package installs"
else
	tail -30 "$OUT/install-fresh.log"
	fail "install: the package doesn't install (install-fresh.log)"
	exit 1
fi
dpkg-query -W -f '${Package} ${Version}\n' wsh-wolf | tee "$OUT/versions.txt"
dpkg -L wsh-wolf > "$OUT/files.txt"

ldd "$WOLF" "$PLUGINS/libgstinterpipe.so" > "$OUT/ldd.txt" 2>&1 || true
if [ -x "$WOLF" ] && ! grep -q 'not found' "$OUT/ldd.txt"; then
	pass "ldd: every library of wolf and libgstinterpipe.so is found"
else
	grep 'not found' "$OUT/ldd.txt" || true
	fail "ldd: a library is missing (ldd.txt)"
fi

for e in interpipesrc interpipesink; do
	if GST_PLUGIN_PATH=$PLUGINS gst-inspect-1.0 "$e" > /dev/null 2>&1; then
		pass "gst-inspect: $e from $PLUGINS"
	else
		fail "gst-inspect: no $e on $PLUGINS"
	fi
done
if gst-inspect-1.0 interpipesrc > /dev/null 2>&1; then
	fail "gst-inspect: interpipesrc is found without $PLUGINS (the plugin isn't private)"
else
	pass "gst-inspect: no interpipe on GStreamer's default path"
fi

conf=/usr/share/wsh-wolf/config.include.toml
if grep -Eq '^config_version = [0-9]+' "$conf" 2> /dev/null; then
	pass "config: $conf ($(grep -E '^config_version = ' "$conf"))"
else
	fail "config: no config_version in $conf"
fi

if strings "$WOLF" | grep -E '/tmp/tmp\.[A-Za-z0-9]+/' | head -3 | grep -q .; then
	note "paths: wolf holds the build directory (/tmp/tmp.*): not reproducible across paths"
else
	note "paths: no build directory in wolf"
fi

for f in wsh-wolf-run wsh-wolf-state wolf-config.py wolf-input-bridge wolf-pair; do
	check "scripts: /usr/lib/wsh-wolf/$f is installed and executable" test -x "/usr/lib/wsh-wolf/$f"
done
check "command: /usr/sbin/wsh-wolf is installed and executable" test -x /usr/sbin/wsh-wolf
check "command: its manual page" test -f /usr/share/man/man8/wsh-wolf.8.gz
check "scripts: the Python scripts run /usr/bin/python3" \
	grep -qx '#!/usr/bin/python3' /usr/lib/wsh-wolf/wolf-config.py
check "scripts: nothing installed into /usr/local or /usr/bin" no_match "^/usr/(local|bin)/" "$OUT/files.txt"

uuid=$(cat "$STATE/uuid" 2> /dev/null || echo none)
check "fresh: the postinst made a random host uuid ($uuid)" is_uuid "$uuid"
check "fresh: $CONF is the template" cmp -s "$CONF" /usr/share/wsh-wolf/wsh-wolf.conf
check "fresh: the postinst enabled wsh-wolf.service" test -L "$ENABLED"
check "fresh: no collision reported" no_match "not enabling" "$OUT/install-fresh.log"
if out=$(systemd-analyze verify --man=no /usr/lib/systemd/system/wsh-wolf.service 2>&1) &&
	! printf '%s' "$out" | grep -q 'wsh-wolf'; then
	pass "unit: systemd-analyze verify wsh-wolf.service"
else
	printf '%s\n' "$out" | tee "$OUT/systemd-analyze.txt"
	fail "unit: systemd-analyze verify wsh-wolf.service (systemd-analyze.txt)"
fi
rc=0
# shellcheck source=/dev/null # the settings: NAME="value" lines
(set -a && . "$CONF" && /usr/lib/wsh-wolf/wsh-wolf-run --has-vms) 2> /dev/null || rc=$?
check "unit: the start condition skips the template's empty WOLF_VMIDS (exit $rc)" test "$rc" = 1
check "unit: after network.target, not network-online.target" \
	grep -qx 'After=network.target' /usr/lib/systemd/system/wsh-wolf.service

ww "$W/status.json" status
check "wsh-wolf status: exit 0, api-version 1" test "$ww_rc/$(js "$W/status.json" 'd["api-version"]')" = 0/1
check "wsh-wolf status: the host uuid" test "$(js "$W/status.json" 'd["uuid"]')" = "$uuid"
check "wsh-wolf status: the package's version" \
	test "$(js "$W/status.json" 'd["version"]')" = "$(dpkg-query -W -f '${Version}' wsh-wolf)"
check "wsh-wolf status: Wolf not running, no VMs (a failed check each)" \
	test "$(js "$W/status.json" '([d["running"]] + [c["id"] for c in d["checks"] if not c["ok"]])[:3]')" = "[False, 'vms', 'wolf']"
check "wsh-wolf status: nothing in the way" test "$(js "$W/status.json" 'd["collision"]')" = None
check "wsh-wolf status: text output" sh -c 'wsh-wolf status > /dev/null'
ww "$W/new-uuid.json" new-uuid
check "wsh-wolf new-uuid: refused for a uuid that isn't empty ($ww_rc)" test "$ww_rc" = 1
check "wsh-wolf new-uuid: says --force" grep -q -- --force "$W/new-uuid.json"
check "wsh-wolf new-uuid: the uuid unchanged" test "$(cat "$STATE/uuid")" = "$uuid"
sed -i 's/^WOLF_VMIDS=""$/WOLF_VMIDS="100"/' "$CONF"

# a Moonlight client's certificate (paired with the hand-made Wolf below) and another one (not
# paired); server_fp needs one for the TLS handshake, also in the fresh checks
for c in client other; do
	openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=NVIDIA GameStream Client" \
		-keyout "$W/$c.key" -out "$W/$c.pem" 2> /dev/null
done

start_package_wolf "$OUT/wolf-fresh.log" 100
if wolf_up "$W/fresh.xml"; then
	pass "fresh: the package's Wolf answers serverinfo"
	got=$(xml uniqueid "$W/fresh.xml")
	check "fresh: its uniqueid is the host uuid ($got)" test "$got" = "$uuid"
	got=$(xml hostname "$W/fresh.xml")
	check "fresh: its host name is the default ($got)" test "$got" = wsh-pve
	check "fresh: Wolf made its key and certificate in $STATE" test -s "$STATE/key.pem" -a -s "$STATE/cert.pem"
	fp=$(file_fp "$STATE/cert.pem")
	check "fresh: Wolf presents that certificate" test "$(server_fp)" = "$fp"
	check "fresh: the config holds the uuid" grep -qx "uuid = \"$uuid\"" "$STATE/config.toml"
	ww "$W/status-running.json" status
	check "wsh-wolf status: Wolf runs and its API answers" \
		test "$(js "$W/status-running.json" '[d["running"], d["api"], d["streamed-vmids"], d["restart-needed"]]')" = "[True, True, [100], False]"
	check "wsh-wolf status: the wolf check passes" \
		test "$(js "$W/status-running.json" '[c["ok"] for c in d["checks"] if c["id"] == "wolf"]')" = "[True]"
	ww "$W/vms.json" vms
	check "wsh-wolf vms: VM 100, no bus here" \
		test "$ww_rc $(js "$W/vms.json" '[(v["vmid"], v["bus"], v["streamed"]) for v in d["vms"]]')" = "0 [(100, 'missing', True)]"
	ww "$W/clients.json" clients
	check "wsh-wolf clients: none paired, no requests" \
		test "$ww_rc $(js "$W/clients.json" '[d["clients"], d["pending"]]')" = "0 [[], []]"
	ww "$W/pair.json" pair 1234 --timeout 1
	check "wsh-wolf pair: fails without a pair request ($ww_rc)" test "$ww_rc" = 1
	check "wsh-wolf pair: says why" grep -q "no pair request within" "$W/pair.json"
else
	tail -30 "$OUT/wolf-fresh.log"
	fail "fresh: the package's Wolf doesn't answer serverinfo (wolf-fresh.log)"
	fp=none
fi
stop_package_wolf
start_package_wolf "$OUT/wolf-fresh-restart.log" 100
if wolf_up "$W/fresh2.xml"; then
	check "restart: the same uniqueid" test "$(xml uniqueid "$W/fresh2.xml")" = "$uuid"
	check "restart: the same certificate" test "$(server_fp)" = "$fp"
else
	tail -30 "$OUT/wolf-fresh-restart.log"
	fail "restart: the package's Wolf doesn't answer serverinfo (wolf-fresh-restart.log)"
fi
stop_package_wolf

before=$(sums "$STATE/uuid" "$STATE/key.pem" "$STATE/cert.pem" "$STATE/config.toml" "$CONF")
dpkg -i "$DEB" > "$OUT/upgrade-fresh.log" 2>&1 || { tail -20 "$OUT/upgrade-fresh.log"; fail "upgrade: dpkg -i failed"; }
check "upgrade: uuid, key, certificate, config and settings unchanged" \
	test "$before" = "$(sums "$STATE/uuid" "$STATE/key.pem" "$STATE/cert.pem" "$STATE/config.toml" "$CONF")"
check "upgrade: says the state is kept" grep -q "keeping the state in $STATE" "$OUT/upgrade-fresh.log"

# The stand-in for a hand-made setup (part 2) needs Wolf and the interpipe plugin outside the
# package: copied before it goes
install -D -m 0755 "$WOLF" /usr/local/bin/wolf
mkdir -p /usr/local/lib/wolf-gstreamer /usr/local/share/wolf
cp "$PLUGINS"/*.so /usr/local/lib/wolf-gstreamer/
cp /usr/share/wsh-wolf/config.include.toml /usr/local/share/wolf/

apt-get remove --assume-yes -q wsh-wolf > "$OUT/remove-fresh.log" 2>&1 || fail "remove: apt-get remove failed (remove-fresh.log)"
check "remove: the state is kept" test -f "$STATE/uuid" -a -f "$CONF"
dpkg --purge wsh-wolf > "$OUT/purge-fresh.log" 2>&1 || fail "purge: dpkg --purge failed (purge-fresh.log)"
check "purge: $STATE and /etc/wsh-wolf are gone" test ! -e "$STATE" -a ! -e /etc/wsh-wolf
check "purge: the enable link is gone" test ! -e "$ENABLED" -a ! -L "$ENABLED"

step "2. A hand-made setup, migrated"
install -m 0755 "$SRC/packages/wsh-wolf/tests/hand-made/wolf-start" /usr/local/bin/
for f in wolf-config.py wolf-input-bridge wolf-pair; do
	install -m 0755 "$SRC/e2e/streaming/$f" /usr/local/bin/
done
mkdir -p /etc/wolf/cfg /etc/default /etc/systemd/system
install -m 0644 "$SRC/packages/wsh-wolf/tests/hand-made/wsh-wolf.service" /etc/systemd/system/wsh-wolf.service
cat > /etc/default/wsh-wolf << 'EOF'
# Written by wolf-start: the VMs Wolf streams (an app "<vmid> <name>" each) and its settings
WOLF_VMIDS="100"
WOLF_HOSTNAME="pve-handmade"
EOF
# the pairing as Wolf keeps it in its config; wolf-start's wolf-config.py keeps it when it writes
# the config again
{
	echo '[[paired_clients]]'
	echo "client_cert = '''"
	cat "$W/client.pem"
	echo "'''"
	echo 'app_state_folder = "4242"'
} > /etc/wolf/cfg/config.toml
# wolf-start without systemd running: Wolf in the background, its log in /var/log/wolf.log
if env PATH="/usr/local/bin:$PATH" WOLF_HOSTNAME=pve-handmade GST_PLUGIN_PATH=/usr/local/lib/wolf-gstreamer \
	wolf-start 100 > "$OUT/wolf-start.log" 2>&1 && wolf_up "$W/handmade.xml"; then
	pass "hand-made: wolf-start's Wolf answers serverinfo"
else
	cat "$OUT/wolf-start.log"
	tail -30 /var/log/wolf.log || true
	fail "hand-made: wolf-start's Wolf doesn't run (wolf-start.log)"
	exit 1
fi
hm_uid=$(xml uniqueid "$W/handmade.xml")
hm_fp=$(server_fp)
note "hand-made: uniqueid '$hm_uid', server certificate $hm_fp"
check "hand-made: no uuid in its config, so an empty uniqueid" test "$hm_uid" = ""
check "hand-made: it presents /etc/wolf/cfg/cert.pem" test "$hm_fp" = "$(file_fp /etc/wolf/cfg/cert.pem)"
got=$(pair_status "$W/client.pem" "$W/client.key")
check "hand-made: the client is paired ($got)" test "$got" = PairStatus=1
got=$(pair_status "$W/other.pem" "$W/other.key")
check "hand-made: another client is refused ($got)" test "$got" = "HTTP 401"
originals="/etc/wolf/cfg/config.toml /etc/wolf/cfg/key.pem /etc/wolf/cfg/cert.pem /etc/default/wsh-wolf /etc/systemd/system/wsh-wolf.service /usr/local/bin/wolf /usr/local/bin/wolf-start"
# shellcheck disable=SC2086 # $originals is paths without spaces
orig_sums=$(sums $originals)

if apt-get install --no-install-recommends --assume-yes -q "$DEB" > "$OUT/install-migrate.log" 2>&1; then
	pass "migrate: the package installs while the hand-made Wolf runs"
else
	tail -30 "$OUT/install-migrate.log"
	fail "migrate: the package doesn't install (install-migrate.log)"
	exit 1
fi
sed -n 's/^wsh-wolf: /  /p' "$OUT/install-migrate.log"
for f in config.toml key.pem cert.pem; do
	check "migrate: /etc/wolf/cfg/$f copied to $STATE" cmp -s "/etc/wolf/cfg/$f" "$STATE/$f"
done
check "migrate: the host's empty uuid kept" test -f "$STATE/uuid" -a "$(cat "$STATE/uuid")" = ""
check "migrate: wolf-start's VMs in $CONF" grep -qx 'WOLF_VMIDS="100"' "$CONF"
check "migrate: the postinst says it doesn't enable or start the unit (the hand-made unit)" \
	grep -q "not enabling or starting wsh-wolf.service: the hand-made wsh-wolf.service" "$OUT/install-migrate.log"
check "migrate: the unit isn't enabled" test ! -e "$ENABLED" -a ! -L "$ENABLED"
check "migrate: wsh-wolf-state sees wolf-start's Wolf running" foreign_wolf_is /usr/local/bin/wolf
ww "$W/status-migrated.json" status
check "wsh-wolf status: names the hand-made unit in the way" \
	grep -q "hand-made wsh-wolf.service" "$W/status-migrated.json"
check "wsh-wolf status: the empty uuid, one paired client, the hand-made files" \
	test "$(js "$W/status-migrated.json" '[d["uuid"], d["paired-clients"], len(d["hand-made"])]')" = "['', 1, 4]"

env PATH="/usr/local/bin:$PATH" wolf-start --stop > /dev/null 2>&1 || true
pkill -x pulseaudio 2> /dev/null || true
sleep 1
check "switch: no foreign Wolf after wolf-start --stop" no_foreign_wolf

for run in migrated restarted; do
	start_package_wolf "$OUT/wolf-$run.log"
	if wolf_up "$W/$run.xml"; then
		check "$run: the package's Wolf has the hand-made Wolf's uniqueid" test "$(xml uniqueid "$W/$run.xml")" = "$hm_uid"
		check "$run: and its host name" test "$(xml hostname "$W/$run.xml")" = pve-handmade
		check "$run: and its server certificate" test "$(server_fp)" = "$hm_fp"
		got=$(pair_status "$W/client.pem" "$W/client.key")
		check "$run: the client paired with the hand-made Wolf is paired ($got)" test "$got" = PairStatus=1
		got=$(pair_status "$W/other.pem" "$W/other.key")
		check "$run: another client is refused ($got)" test "$got" = "HTTP 401"
		ww "$W/clients-$run.json" clients
		check "$run: wsh-wolf clients lists the paired client" \
			test "$ww_rc $(js "$W/clients-$run.json" 'len(d["clients"])')" = "0 1"
	else
		tail -30 "$OUT/wolf-$run.log"
		fail "$run: the package's Wolf doesn't answer serverinfo (wolf-$run.log)"
	fi
	stop_package_wolf
done

# a new uuid for the migrated host (its uuid is empty), then the hand-made setup taken again
ww "$W/new-uuid-migrated.json" new-uuid
new=$(js "$W/new-uuid-migrated.json" 'd["uuid"]')
check "wsh-wolf new-uuid: a uuid for the migrated host ($new)" is_uuid "$new"
check "wsh-wolf new-uuid: written to the state" test "$(cat "$STATE/uuid")" = "$new"
start_package_wolf "$OUT/wolf-new-uuid.log"
if wolf_up "$W/new-uuid.xml"; then
	check "new uuid: Wolf reports it as its uniqueid" test "$(xml uniqueid "$W/new-uuid.xml")" = "$new"
	check "new uuid: the same server certificate" test "$(server_fp)" = "$hm_fp"
	got=$(pair_status "$W/client.pem" "$W/client.key")
	check "new uuid: the client is still paired ($got)" test "$got" = PairStatus=1
	ww "$W/migrate-running.json" migrate
	check "wsh-wolf migrate: refused while the package's Wolf runs ($ww_rc)" test "$ww_rc" = 1
else
	tail -30 "$OUT/wolf-new-uuid.log"
	fail "new uuid: the package's Wolf doesn't answer serverinfo (wolf-new-uuid.log)"
fi
stop_package_wolf
ww "$W/migrate.json" migrate
check "wsh-wolf migrate: takes the hand-made setup again ($ww_rc)" test "$ww_rc" = 0
check "wsh-wolf migrate: the empty uuid again" test -f "$STATE/uuid" -a "$(cat "$STATE/uuid")" = ""
backup=$(js "$W/migrate.json" 'd["backup"]')
check "wsh-wolf migrate: the package's uuid in the backup ($backup)" test "$(cat "$backup/uuid" 2> /dev/null)" = "$new"
for f in config.toml key.pem cert.pem; do
	check "wsh-wolf migrate: $f is the hand-made one" cmp -s "/etc/wolf/cfg/$f" "$STATE/$f"
done
start_package_wolf "$OUT/wolf-migrated-again.log"
if wolf_up "$W/again.xml"; then
	check "migrated again: the hand-made Wolf's uniqueid" test "$(xml uniqueid "$W/again.xml")" = "$hm_uid"
	got=$(pair_status "$W/client.pem" "$W/client.key")
	check "migrated again: the client is paired ($got)" test "$got" = PairStatus=1
else
	tail -30 "$OUT/wolf-migrated-again.log"
	fail "migrated again: the package's Wolf doesn't answer serverinfo (wolf-migrated-again.log)"
fi
stop_package_wolf

# the uuid removed while a client is paired: wsh-wolf-run makes one and says the client sees a new
# host; then the client unpaired through wsh-wolf; the uuid removed again: made without that
rm "$STATE/uuid"
start_package_wolf "$OUT/wolf-uuid-removed.log"
if wolf_up "$W/uuid-removed.xml"; then
	removed=$(cat "$STATE/uuid")
	check "uuid removed: a new one made at the start ($removed)" is_uuid "$removed"
	check "uuid removed: Wolf reports it" test "$(xml uniqueid "$W/uuid-removed.xml")" = "$removed"
	check "uuid removed: the log says the paired clients see a new host" \
		grep -q "now see a new host" "$OUT/wolf-uuid-removed.log"
	ww "$W/unpair-unknown.json" unpair 4444
	check "wsh-wolf unpair: refuses a client id nobody has ($ww_rc)" test "$ww_rc" = 1
	ww "$W/clients-unpair.json" clients
	id=$(js "$W/clients-unpair.json" 'd["clients"][0]["client-id"]')
	ww "$W/unpair.json" unpair "$id"
	check "wsh-wolf unpair: unpairs the client $id ($ww_rc)" \
		test "$ww_rc $(js "$W/unpair.json" 'd["client-id"]')" = "0 $id"
	got=$(pair_status "$W/client.pem" "$W/client.key")
	check "wsh-wolf unpair: the client is refused now ($got)" test "$got" = "HTTP 401"
	ww "$W/clients-unpaired.json" clients
	check "wsh-wolf unpair: wsh-wolf clients lists none" \
		test "$ww_rc $(js "$W/clients-unpaired.json" 'len(d["clients"])')" = "0 0"
	grep paired_clients "$STATE/config.toml" > "$OUT/config-unpaired.txt" || true
	# Wolf writes paired_clients = [] when none is left
	check "wsh-wolf unpair: Wolf removed it from its config.toml" \
		no grep -Eq '^[[:space:]]*\[\[[[:space:]]*paired_clients' "$STATE/config.toml"
else
	tail -30 "$OUT/wolf-uuid-removed.log"
	fail "uuid removed: the package's Wolf doesn't answer serverinfo (wolf-uuid-removed.log)"
fi
stop_package_wolf
rm "$STATE/uuid"
start_package_wolf "$OUT/wolf-uuid-unpaired.log"
if wolf_up "$W/uuid-unpaired.xml"; then
	check "no clients: the log says none were paired" grep -q "no clients paired yet" "$OUT/wolf-uuid-unpaired.log"
	check "no clients: and nothing of a new host" no grep -q "new host" "$OUT/wolf-uuid-unpaired.log"
else
	tail -30 "$OUT/wolf-uuid-unpaired.log"
	fail "no clients: the package's Wolf doesn't answer serverinfo (wolf-uuid-unpaired.log)"
fi
stop_package_wolf

before=$(sums "$STATE/uuid" "$STATE/key.pem" "$STATE/cert.pem" "$STATE/config.toml" "$CONF")
dpkg -i "$DEB" > "$OUT/upgrade-migrated.log" 2>&1 || { tail -20 "$OUT/upgrade-migrated.log"; fail "upgrade: dpkg -i failed"; }
check "upgrade: the migrated state unchanged" \
	test "$before" = "$(sums "$STATE/uuid" "$STATE/key.pem" "$STATE/cert.pem" "$STATE/config.toml" "$CONF")"
check "upgrade: still neither enabled nor started while the hand-made unit is there" \
	grep -q "not enabling or starting" "$OUT/upgrade-migrated.log"

apt-get remove --assume-yes -q wsh-wolf > "$OUT/remove-migrated.log" 2>&1 || fail "remove: apt-get remove failed (remove-migrated.log)"
check "remove: the migrated state is kept" test -f "$STATE/uuid" -a -f "$STATE/config.toml"
dpkg --purge wsh-wolf > "$OUT/purge-migrated.log" 2>&1 || fail "purge: dpkg --purge failed (purge-migrated.log)"
check "purge: the package's state is gone" test ! -e "$STATE" -a ! -e /etc/wsh-wolf
check "purge: wsh-wolf is gone" test ! -e /usr/sbin/wsh-wolf
# shellcheck disable=SC2086 # $originals is paths without spaces
check "purge: the hand-made files (config, key, certificate, settings, unit, Wolf) are untouched" \
	test "$orig_sums" = "$(sums $originals 2> /dev/null)"

rm -rf "$W"
cat "$OUT/summary.txt"
if grep -q '^FAIL' "$OUT/summary.txt"; then
	echo "test.sh: some checks failed" >&2
	exit 1
fi
echo "test.sh: all checks passed"
