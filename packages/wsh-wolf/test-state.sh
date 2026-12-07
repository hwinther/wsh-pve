#!/bin/sh
# The wsh-wolf package's state script (scripts/wsh-wolf-state) and the unit's start condition
# (scripts/wsh-wolf-run --has-vms) against fixtures in a temporary directory: no package, no root,
# no systemd, no GPU (sh, python3 3.11 or later for tomllib):
#
#   sh packages/wsh-wolf/test-state.sh
#
# Checks: a first installation without a hand-made setup (a new uuid, the template settings); the
# migration of a hand-made setup (wolf-start, tests/hand-made: /etc/wolf/cfg and
# /etc/default/wsh-wolf) by copying, its originals unchanged, its empty uuid kept, a uuid in its
# config kept; running it again changes nothing (also after an interrupted run); an upgrade keeps
# the state as it is; an unreadable config stops it; migrate takes the hand-made setup again after
# that (the package's files kept in a backup, an unreadable config changes nothing); new-uuid
# replaces an empty uuid, and one that isn't only with --force; start-uuid (wsh-wolf-run) makes a
# missing uuid and says that clients see a new host only when some were paired; the collision
# checks (the hand-made unit, a mask, another Wolf process, the package's own Wolf and a zombie not
# counted).
# The command wsh-wolf: tests/test_wsh_wolf.py. The package's install, upgrade, purge and Wolf
# itself: test.sh.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
STATE_SH="$HERE/scripts/wsh-wolf-state"
RUN_SH="$HERE/scripts/wsh-wolf-run"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failed=0
pass() { echo "PASS $*"; }
fail() {
	echo "FAIL $*"
	failed=1
}
check() { # NAME COMMAND...: pass when COMMAND succeeds
	name=$1
	shift
	if "$@"; then pass "$name"; else fail "$name"; fi
}
state() { # ROOT ARGS...
	root=$1
	shift
	ROOT=$root PROC=$root/proc SHARE="$HERE/scripts" sh "$STATE_SH" "$@"
}
no() { ! "$@" > /dev/null; }
output_of() { # FILE COMMAND...: COMMAND's output into FILE, its status
	out=$1
	shift
	"$@" > "$out"
}
has_vms() { # WOLF_VMIDS STATUS: wsh-wolf-run --has-vms exits with STATUS
	rc=0
	WOLF_VMIDS=$1 sh "$RUN_SH" --has-vms 2> /dev/null || rc=$?
	[ "$rc" = "$2" ]
}
# every file under a directory with its sha256 (the "unchanged" checks)
sums() { (cd "$1" && find . -type f | LC_ALL=C sort | xargs -r sha256sum); }
is_uuid() { printf '%s\n' "$1" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'; }

# A hand-made setup as wolf-start leaves it: Wolf's config (wolf-config.py writes no uuid; a
# paired client), the server's key and certificate, wolf-start's settings, its unit
handmade() { # ROOT
	mkdir -p "$1/etc/wolf/cfg" "$1/etc/default" "$1/etc/systemd/system" "$1/proc"
	cat > "$1/etc/wolf/cfg/config.toml" << 'EOF'
# Written by wolf-config.py: PVE VMs' D-Bus displays as Moonlight apps
hostname = "pve-handmade"
config_version = 7

[[profiles]]
id = "moonlight-profile-id"

[[profiles.apps]]
title = "100 wisp"

[[paired_clients]]
client_cert = "-----BEGIN CERTIFICATE-----\nMIIBfixture\n-----END CERTIFICATE-----\n"
app_state_folder = "4242"
EOF
	printf 'KEY fixture\n' > "$1/etc/wolf/cfg/key.pem"
	chmod 0600 "$1/etc/wolf/cfg/key.pem"
	printf 'CERT fixture\n' > "$1/etc/wolf/cfg/cert.pem"
	cat > "$1/etc/default/wsh-wolf" << 'EOF'
# Written by wolf-start: the VMs Wolf streams (an app "<vmid> <name>" each) and its settings
WOLF_VMIDS="100 101"
WOLF_HOSTNAME="pve-handmade"
EOF
	cp "$HERE/tests/hand-made/wsh-wolf.service" "$1/etc/systemd/system/wsh-wolf.service"
}

echo "== a first installation, no hand-made setup"
r=$work/fresh
mkdir -p "$r/proc"
state "$r" init > "$work/fresh.out"
uuid=$(cat "$r/var/lib/wsh-wolf/uuid")
check "fresh: a new random uuid ($uuid)" is_uuid "$uuid"
check "fresh: wsh-wolf.conf is the template" cmp -s "$r/etc/wsh-wolf/wsh-wolf.conf" "$HERE/scripts/wsh-wolf.conf"
check "fresh: no config.toml, key or certificate yet (Wolf makes them)" \
	test ! -e "$r/var/lib/wsh-wolf/config.toml" -a ! -e "$r/var/lib/wsh-wolf/key.pem"
check "fresh: the state directory is 0700" test "$(stat -c %a "$r/var/lib/wsh-wolf")" = 700
check "fresh: logged" grep -q "made a new host uuid" "$r/var/lib/wsh-wolf/migration.log"
check "fresh: nothing in the way" no state "$r" collision
before=$(sums "$r")
state "$r" init > /dev/null
check "fresh: init again (an upgrade) changes nothing" test "$before" = "$(sums "$r")"

echo "== the migration of a hand-made setup"
r=$work/migrate
handmade "$r"
orig=$(sums "$r/etc/wolf")
orig_defaults=$(sha256sum < "$r/etc/default/wsh-wolf")
orig_unit=$(sha256sum < "$r/etc/systemd/system/wsh-wolf.service")
state "$r" init > "$work/migrate.out"
s=$r/var/lib/wsh-wolf
for f in config.toml key.pem cert.pem; do
	check "migrate: $f copied" cmp -s "$r/etc/wolf/cfg/$f" "$s/$f"
done
check "migrate: key.pem keeps its mode 0600" test "$(stat -c %a "$s/key.pem")" = 600
check "migrate: the empty uuid of the hand-made setup is kept" test "$(cat "$s/uuid")" = "" -a -f "$s/uuid"
check "migrate: the empty uuid is explained" grep -q "kept the host's empty uuid" "$work/migrate.out"
check "migrate: wsh-wolf.conf has wolf-start's VMs" grep -qx 'WOLF_VMIDS="100 101"' "$r/etc/wsh-wolf/wsh-wolf.conf"
check "migrate: wsh-wolf.conf says where it came from" grep -q "^# Copied by the wsh-wolf package from" "$r/etc/wsh-wolf/wsh-wolf.conf"
check "migrate: the originals in /etc/wolf are unchanged" test "$orig" = "$(sums "$r/etc/wolf")"
check "migrate: /etc/default/wsh-wolf is unchanged" test "$orig_defaults" = "$(sha256sum < "$r/etc/default/wsh-wolf")"
check "migrate: the hand-made unit is unchanged" test "$orig_unit" = "$(sha256sum < "$r/etc/systemd/system/wsh-wolf.service")"
check "migrate: the log names each copy" test "$(grep -c '^.* copied ' "$s/migration.log")" = 4
before=$(sums "$r")
state "$r" init > "$work/again.out"
check "migrate: init again changes nothing" test "$before" = "$(sums "$r")"
check "migrate: init again says the state is kept" grep -q "keeping the state" "$work/again.out"

echo "== an upgrade after the hand-made setup changed: the state stays as it is"
printf '[[paired_clients]]\nclient_cert = "NEW"\n' >> "$r/etc/wolf/cfg/config.toml"
printf 'OTHER\n' > "$r/etc/wolf/cfg/cert.pem"
before=$(sums "$s")
state "$r" init > /dev/null
check "upgrade: config, certificate and uuid untouched" test "$before" = "$(sums "$s")"

echo "== an interrupted first run (no uuid yet, one file copied) finishes on the next"
r=$work/interrupted
handmade "$r"
mkdir -p "$r/var/lib/wsh-wolf"
cp "$r/etc/wolf/cfg/key.pem" "$r/var/lib/wsh-wolf/key.pem"
printf 'partial' > "$r/var/lib/wsh-wolf/cert.pem.new"
state "$r" init > "$work/interrupted.out"
check "interrupted: cert.pem copied" cmp -s "$r/etc/wolf/cfg/cert.pem" "$r/var/lib/wsh-wolf/cert.pem"
check "interrupted: config.toml copied" cmp -s "$r/etc/wolf/cfg/config.toml" "$r/var/lib/wsh-wolf/config.toml"
check "interrupted: the half copy was replaced" test ! -e "$r/var/lib/wsh-wolf/cert.pem.new"
check "interrupted: the kept key is logged" grep -q "kept .*key.pem (already there" "$work/interrupted.out"

echo "== a hand-made config with a uuid keeps that uuid"
r=$work/withuuid
handmade "$r"
sed -i '2a uuid = "3f2a1b4c-5d6e-4f70-8192-a3b4c5d6e7f8"' "$r/etc/wolf/cfg/config.toml"
state "$r" init > /dev/null
check "uuid: the config's uuid kept" test "$(cat "$r/var/lib/wsh-wolf/uuid")" = 3f2a1b4c-5d6e-4f70-8192-a3b4c5d6e7f8

echo "== an unreadable config stops the configuration (no new uuid that would unpair clients)"
r=$work/broken
handmade "$r"
printf 'this is = = not toml\n' > "$r/etc/wolf/cfg/config.toml"
if state "$r" init > "$work/broken.out" 2>&1; then
	fail "broken: init succeeded"
else
	pass "broken: init fails"
fi
check "broken: no uuid written" test ! -e "$r/var/lib/wsh-wolf/uuid"
check "broken: says what to do" grep -q "dpkg --configure -a" "$work/broken.out"

echo "== migrate: the hand-made setup taken again after the first installation"
r=$work/again
mkdir -p "$r/proc"
state "$r" init > /dev/null
s=$r/var/lib/wsh-wolf
pkg_uuid=$(cat "$s/uuid")
printf 'PACKAGE KEY\n' > "$s/key.pem"
printf 'uuid = "%s"\n' "$pkg_uuid" > "$s/config.toml"
pkg_conf=$(sha256sum < "$r/etc/wsh-wolf/wsh-wolf.conf")
if state "$r" migrate > "$work/again-none.out" 2>&1; then
	fail "again: migrate without a hand-made setup succeeded"
else
	pass "again: migrate without a hand-made setup fails"
fi
check "again: says there is nothing to take" grep -q "no hand-made Wolf setup to take" "$work/again-none.out"
handmade "$r"
orig=$(sums "$r/etc/wolf")
BACKUP=$s/before-migrate-test state "$r" migrate > "$work/again.out"
for f in config.toml key.pem cert.pem; do
	check "again: $f taken" cmp -s "$r/etc/wolf/cfg/$f" "$s/$f"
done
check "again: the hand-made setup's empty uuid" test -f "$s/uuid" -a "$(cat "$s/uuid")" = ""
check "again: wolf-start's VMs" grep -qx 'WOLF_VMIDS="100 101"' "$r/etc/wsh-wolf/wsh-wolf.conf"
check "again: the package's uuid kept in the backup" test "$(cat "$s/before-migrate-test/uuid")" = "$pkg_uuid"
check "again: the package's key kept in the backup" grep -qx 'PACKAGE KEY' "$s/before-migrate-test/key.pem"
check "again: the package's settings kept in the backup" \
	test "$pkg_conf" = "$(sha256sum < "$s/before-migrate-test/wsh-wolf.conf")"
check "again: the backup is 0700" test "$(stat -c %a "$s/before-migrate-test")" = 700
check "again: the originals in /etc/wolf are unchanged" test "$orig" = "$(sums "$r/etc/wolf")"
check "again: logged" grep -q "took the hand-made Wolf setup again" "$s/migration.log"
printf 'this is = = not toml\n' > "$r/etc/wolf/cfg/config.toml"
before=$(sums "$s")
if BACKUP=$s/before-migrate-broken state "$r" migrate > "$work/again-broken.out" 2>&1; then
	fail "again: an unreadable hand-made config didn't stop migrate"
else
	pass "again: an unreadable hand-made config stops migrate"
fi
check "again: and nothing was changed" test "$before" = "$(sums "$s")"

echo "== new-uuid"
r=$work/again
check "new-uuid: the empty uuid replaced" output_of "$work/new-uuid.out" state "$r" new-uuid
uuid=$(cat "$r/var/lib/wsh-wolf/uuid")
check "new-uuid: a random uuid ($uuid)" is_uuid "$uuid"
check "new-uuid: says clients must add the host again" grep -q "must add it again" "$work/new-uuid.out"
if state "$r" new-uuid > "$work/new-uuid-again.out" 2>&1; then
	fail "new-uuid: replaced a uuid without --force"
else
	pass "new-uuid: refuses a uuid that isn't empty"
fi
check "new-uuid: the uuid unchanged" test "$(cat "$r/var/lib/wsh-wolf/uuid")" = "$uuid"
check "new-uuid: --force replaces it" state "$r" new-uuid --force > /dev/null
check "new-uuid: another uuid" test "$(cat "$r/var/lib/wsh-wolf/uuid")" != "$uuid"

echo "== start-uuid (wsh-wolf-run, before Wolf starts)"
# a container made from the ct template: the package's state without a uuid, nothing paired
r=$work/template
state "$r" init > /dev/null
s=$r/var/lib/wsh-wolf
rm "$s/uuid" "$s/migration.log"
check "start-uuid: makes the uuid the template hasn't" output_of "$work/start-uuid.out" state "$r" start-uuid
uuid=$(cat "$s/uuid")
check "start-uuid: a random uuid ($uuid)" is_uuid "$uuid"
check "start-uuid: says no clients were paired yet" grep -q "no clients paired yet" "$work/start-uuid.out"
check "start-uuid: says nothing of a new host" no grep -q "new host" "$work/start-uuid.out"
check "start-uuid: logged" grep -q "made the host uuid" "$s/migration.log"
check "start-uuid: keeps a uuid" output_of "$work/start-uuid-again.out" state "$r" start-uuid
check "start-uuid: the same uuid" test "$(cat "$s/uuid")" = "$uuid"
check "start-uuid: and says nothing" test ! -s "$work/start-uuid-again.out"
# a state whose uuid was removed while Wolf had paired clients (DIR as wsh-wolf-run passes it)
r=$work/again
s=$r/var/lib/wsh-wolf
rm "$s/uuid"
check "start-uuid: paired clients, DIR given" output_of "$work/start-uuid-paired.out" state /nonexistent start-uuid "$s"
check "start-uuid: a uuid in DIR" is_uuid "$(cat "$s/uuid")"
check "start-uuid: says the paired clients see a new host" grep -q "now see a new host" "$work/start-uuid-paired.out"
# an empty uuid (migrated) is kept
r=$work/migrate
check "start-uuid: keeps an empty uuid" output_of /dev/null state "$r" start-uuid
check "start-uuid: still empty" test -f "$r/var/lib/wsh-wolf/uuid" -a "$(cat "$r/var/lib/wsh-wolf/uuid")" = ""

echo "== collisions"
r=$work/migrate
check "collision: the hand-made unit is in the way" output_of "$work/collision.out" state "$r" collision
check "collision: names wolf-start's unit" grep -q "hand-made wsh-wolf.service" "$work/collision.out"
check "collision: says how to switch" grep -q "systemctl enable --now wsh-wolf.service" "$work/collision.out"
rm "$r/etc/systemd/system/wsh-wolf.service"
ln -s /dev/null "$r/etc/systemd/system/wsh-wolf.service"
check "collision: a mask is in the way" output_of "$work/masked.out" state "$r" shadowed
check "collision: the mask is named" grep -q masked "$work/masked.out"
rm "$r/etc/systemd/system/wsh-wolf.service"
check "collision: nothing in the way without the unit" no state "$r" collision
# processes as /proc shows them: comm, status, exe
proc() { # PID COMM STATE EXE
	mkdir -p "$r/proc/$1"
	echo "$2" > "$r/proc/$1/comm"
	printf 'Name:\t%s\nState:\t%s (x)\n' "$2" "$3" > "$r/proc/$1/status"
	ln -s "$4" "$r/proc/$1/exe"
}
proc 10 bash S /usr/bin/bash
proc 11 wolf S /usr/lib/wsh-wolf/wolf
proc 12 wolf Z /usr/local/bin/wolf
check "collision: the package's own Wolf and a zombie don't count" no state "$r" foreign-wolf
proc 13 wolf S /usr/local/bin/wolf
check "collision: wolf-start's Wolf is in the way" output_of "$work/foreign.out" state "$r" foreign-wolf
check "collision: that Wolf is named" grep -q "pid 13, /usr/local/bin/wolf" "$work/foreign.out"

echo "== the unit's start condition"
check "condition: no VMs skips the start (exit 1)" has_vms "" 1
check "condition: VMs start it (exit 0)" has_vms "100 101" 0
check "condition: a word that isn't a VM id fails it (exit 255)" has_vms "100 win98" 255

if [ "$failed" = 0 ]; then
	echo "test-state.sh: all checks passed"
else
	echo "test-state.sh: some checks failed" >&2
	exit 1
fi
