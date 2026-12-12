#!/usr/bin/env bash
# Tests the sun-proms extra of scripts/check-qemu-extras.sh on fake roots, with fake PROM files and
# a test manifest (never real images): PROMs installed by wsh-sun-proms
# (packages/wsh-lab/sun-proms/sun_proms.py, run from this checkout) count as present and are named
# as its; files nobody recorded count too, as "not recorded"; a file changed after the install is
# no longer the tool's; a missing PROM fails the check. The openbios-sparc64 extra of an installed
# root, on fake images: the banner's build date (one-digit days have one space) must be within two
# days of qemu-system-sparc64, and an image without a date never counts. The openbios-m64 extra on
# fake ROMs: a PCI expansion ROM for 1002:4750 counts, another device's ROM, a file without the
# header and no file don't, and with --built it must be the file built.
#
#   scripts/test-check-qemu-extras.sh
#
# Needs bash and python3. Exit status: 0 when every case passes, 1 otherwise.
set -euo pipefail

top=$(cd "$(dirname "$0")/.." && pwd)
check="$top/scripts/check-qemu-extras.sh"
tool="$top/packages/wsh-lab/sun-proms/sun_proms.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

failed=0
pass() { echo "ok   $1"; }
fail() { echo "FAIL $1: $2"; failed=1 case_failed=1; }

# The fake PROMs and a manifest of them
mkdir -p "$work/src"
for f in ss5.bin ss10_v2.25_rom ss20_v2.25_rom lx.bin; do
    printf 'fake %s\n' "$f" > "$work/src/$f"
done
python3 - "$work/src" "$work/manifest.json" <<'EOF'
import hashlib, json, os, sys
src, out = sys.argv[1], sys.argv[2]
proms = []
for name in sorted(os.listdir(src)):
    data = open(os.path.join(src, name), "rb").read()
    proms.append({"name": name, "machine": "test", "size": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(), "description": "fake"})
json.dump({"proms": proms}, open(out, "w"))
EOF

# install ROOT [NAME...]: wsh-sun-proms into ROOT/usr/share/kvm with its record under ROOT
install() {
    local root="$1"
    shift
    python3 "$tool" install --manifest "$work/manifest.json" --dir "$root/usr/share/kvm" \
        --state "$root/var/lib/wsh-sun-proms/installed.tsv" --source "$work/src" "$@" > /dev/null
}
# run NAME ROOT: the check of sun-proms on ROOT, output in $work/NAME.out, status in $rc
run() {
    case_failed=0
    rc=0
    "$check" --root "$2" --only sun-proms > "$work/$1.out" 2>&1 || rc=$?
}
has() { grep -qF -- "$2" "$work/$1.out" || fail "$1" "expected '$2' in: $(cat "$work/$1.out")"; }
done_case() { [ "$case_failed" = 1 ] || pass "$1"; }

# 1. All four installed by wsh-sun-proms
root="$work/root1"
install "$root"
run tool "$root"
[ "$rc" = 0 ] || fail tool "exit status $rc"
has tool "present"
has tool "(wsh-sun-proms: ss5.bin, ss10_v2.25_rom, ss20_v2.25_rom, lx.bin)"
done_case tool

# 2. Two by the tool, two copied by hand
root="$work/root2"
install "$root" ss5.bin lx.bin
cp "$work/src/ss10_v2.25_rom" "$work/src/ss20_v2.25_rom" "$root/usr/share/kvm/"
run mixed "$root"
[ "$rc" = 0 ] || fail mixed "exit status $rc"
has mixed "(wsh-sun-proms: ss5.bin, lx.bin; not recorded: ss10_v2.25_rom, ss20_v2.25_rom)"
done_case mixed

# 3. Changed after the install: still present (the check only needs the file), no longer the tool's
printf 'changed\n' >> "$root/usr/share/kvm/lx.bin"
run changed "$root"
[ "$rc" = 0 ] || fail changed "exit status $rc"
has changed "(wsh-sun-proms: ss5.bin; not recorded: ss10_v2.25_rom, ss20_v2.25_rom, lx.bin)"
done_case changed

# 4. One missing: the check fails and names it
rm "$root/usr/share/kvm/ss20_v2.25_rom"
run missing "$root"
[ "$rc" = 1 ] || fail missing "exit status $rc, expected 1"
has missing "missing"
has missing "no ss20_v2.25_rom"
done_case missing

# 5. The older three only (SUN_PROMS), with wsh-sun-proms
root="$work/root3"
install "$root" ss5.bin ss10_v2.25_rom ss20_v2.25_rom
case_failed=0 rc=0
SUN_PROMS="ss5.bin ss10_v2.25_rom ss20_v2.25_rom" "$check" --root "$root" --only sun-proms > "$work/older.out" 2>&1 || rc=$?
[ "$rc" = 0 ] || fail older "exit status $rc"
has older "(wsh-sun-proms: ss5.bin, ss10_v2.25_rom, ss20_v2.25_rom)"
done_case older

# openbios-sparc64 on an installed root: a fake image with banner TEXT and the patch 0009 marker,
# and a qemu-system-sparc64 dated WHEN (UTC)
# fake_sparc64 ROOT TEXT WHEN
fake_sparc64() {
    mkdir -p "$1/usr/share/kvm" "$1/usr/bin"
    printf 'OpenBIOS\0%s\0version\0upa-portid>bustype\0' "$2" > "$1/usr/share/kvm/openbios-sparc64"
    : > "$1/usr/bin/qemu-system-sparc64"
    TZ=UTC touch -d "$3" "$1/usr/bin/qemu-system-sparc64"
}
# run_sparc64 NAME ROOT
run_sparc64() {
    case_failed=0 rc=0
    "$check" --root "$2" --only openbios-sparc64 > "$work/$1.out" 2>&1 || rc=$?
}

# 6. Built on the 2nd of a month: "Dec 2 2026 23:16", one space before the day
fake_sparc64 "$work/ob1" "Dec 2 2026 23:16" "2026-12-02 23:17"
run_sparc64 ob-one-digit-day "$work/ob1"
[ "$rc" = 0 ] || fail ob-one-digit-day "exit status $rc"
has ob-one-digit-day "openbios-sparc64 built on Dec 2 2026 23:16"
done_case ob-one-digit-day

# 7. Two-digit day
fake_sparc64 "$work/ob2" "Nov 16 2026 06:37" "2026-11-17 01:00"
run_sparc64 ob-two-digit-day "$work/ob2"
[ "$rc" = 0 ] || fail ob-two-digit-day "exit status $rc"
done_case ob-two-digit-day

# 8. Built months before the package (QEMU's image)
fake_sparc64 "$work/ob3" "Mar 4 2026 10:00" "2026-12-02 23:17"
run_sparc64 ob-old "$work/ob3"
[ "$rc" = 1 ] || fail ob-old "exit status $rc, expected 1"
has ob-old "not with the package (QEMU's)"
done_case ob-old

# 9. No build date in the image: never ours, whatever today is
fake_sparc64 "$work/ob4" "no date here" "now"
run_sparc64 ob-no-date "$work/ob4"
[ "$rc" = 1 ] || fail ob-no-date "exit status $rc, expected 1"
has ob-no-date "no build date in openbios-sparc64"
done_case ob-no-date

# 10. A date-shaped string date(1) can't read
fake_sparc64 "$work/ob5" "Feb 31 2026 10:00" "2026-02-28 10:00"
run_sparc64 ob-bad-date "$work/ob5"
[ "$rc" = 1 ] || fail ob-bad-date "exit status $rc, expected 1"
has ob-bad-date "unreadable build date 'Feb 31 2026 10:00' in openbios-sparc64"
done_case ob-bad-date

# openbios-m64: a fake PCI expansion ROM, 0x55AA, the PCI data structure at 0x1c ("PCIR", vendor,
# device), padded to 64 bytes
# fake_m64 ROOT VENDOR DEVICE (four hex digits each; "none" for a file without the header)
fake_m64() {
    mkdir -p "$1/usr/share/kvm"
    local f="$1/usr/share/kvm/QEMU,m64B.bin"
    if [ "$2" = none ]; then
        printf 'not a ROM at all, just some bytes of text, long enough to look at\n' > "$f"
        return
    fi
    {
        printf '\x55\xaa\x34'
        head -c 21 /dev/zero
        printf '\x1c\x00\x00\x00PCIR'
        printf "\\x${2:2:2}\\x${2:0:2}\\x${3:2:2}\\x${3:0:2}"
        head -c 28 /dev/zero
    } > "$f"
}
# run_m64 NAME ROOT [OPTION...]
run_m64() {
    local name="$1" root="$2"
    shift 2
    case_failed=0 rc=0
    "$check" --root "$root" --only openbios-m64 "$@" > "$work/$name.out" 2>&1 || rc=$?
}

# 11. The Rage Pro's ROM
fake_m64 "$work/m1" 1002 4750
run_m64 m64-ok "$work/m1"
[ "$rc" = 0 ] || fail m64-ok "exit status $rc"
has m64-ok "QEMU,m64B.bin (64 bytes, 1002:4750) from openbios/m64"
done_case m64-ok

# 12. Another card's ROM
fake_m64 "$work/m2" 1013 00b8
run_m64 m64-other "$work/m2"
[ "$rc" = 1 ] || fail m64-other "exit status $rc, expected 1"
has m64-other "is not the Rage Pro's expansion ROM (1013:00b8)"
done_case m64-other

# 13. No ROM header
fake_m64 "$work/m3" none
run_m64 m64-text "$work/m3"
[ "$rc" = 1 ] || fail m64-text "exit status $rc, expected 1"
has m64-text "(no PCI ROM header)"
done_case m64-text

# 14. No file
mkdir -p "$work/m4/usr/share/kvm"
run_m64 m64-missing "$work/m4"
[ "$rc" = 1 ] || fail m64-missing "exit status $rc, expected 1"
has m64-missing "no /usr/share/kvm/QEMU,m64B.bin"
done_case m64-missing

# 15. --built: the same file passes, another one doesn't
mkdir -p "$work/built"
cp "$work/m1/usr/share/kvm/QEMU,m64B.bin" "$work/built/"
run_m64 m64-built "$work/m1" --built "$work/built"
[ "$rc" = 0 ] || fail m64-built "exit status $rc"
done_case m64-built
printf 'x' >> "$work/built/QEMU,m64B.bin"
run_m64 m64-not-built "$work/m1" --built "$work/built"
[ "$rc" = 1 ] || fail m64-not-built "exit status $rc, expected 1"
has m64-not-built "QEMU,m64B.bin is not the one built"
done_case m64-not-built

exit "$failed"
