#!/usr/bin/env bash
# Builds Commit Wars (wshcnc) for i386 Linux guests (Glide 2 through libglide.so.2) with
# gcc-multilib into OUTDIR/wshcnc: i586 (-march=pentium, x87, no P6/CMOV/SSE), custom _start
# requiring nothing newer than GLIBC_2.0, needing only libc.so.6 and libglide.so.2. Then
# campaign-test.c wins and loses the campaign's missions, built for the i386 and for the host.
#
#   e2e/3dfx/cnc/build-linux.sh OUTDIR [GLIDE_LIB_DIR]
# Copyright 2026 WsHosting ENK, GPL-3.
set -euo pipefail

[ $# -ge 1 ] || { sed -n '2,/^set -euo/{/^set -euo/d;s/^# \{0,1\}//;p}' "$0" >&2; exit 2; }
out=$1
libdir=${2:-}
here=$(cd "$(dirname "$0")" && pwd)
top=$(cd "$here/../../.." && pwd)
MAX_GLIBC=${MAX_GLIBC:-2.0}
CC=${CC:-gcc}
fail() { echo "build-linux.sh: FAIL $*" >&2; exit 1; }
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

if [ -z "$libdir" ]; then
	libdir=$work/linux-glide
	bash "$top/scripts/build-3dfx-linux-glide.sh" "$top/submodules/qemu-3dfx" 0000000 "$libdir" > /dev/null
fi
[ -e "$libdir/libglide2x.so" ] || fail "no libglide2x.so in $libdir"

"$CC" -m32 -march=pentium -mtune=generic -Os -Wall -Wextra -Wno-unused-parameter -std=gnu99 \
	-I"$here" -I"$top/e2e/wisp" -fno-pic -no-pie -fno-stack-protector -U_FORTIFY_SOURCE -fcf-protection=none \
	-fno-asynchronous-unwind-tables -fno-math-errno -nostartfiles -static-libgcc \
	-Wl,--hash-style=both -Wl,-z,noseparate-code -Wl,-z,noexecstack -Wl,--as-needed -s \
	-o "$out/wshcnc" "$here/cnc.c" "$here/be_glide2.c" "$here/plat_linux.c" -L"$libdir" -lglide2x
bin=$out/wshcnc

needed=$(objdump -p "$bin" | awk '$1 == "NEEDED" { print $2 }' | sort | paste -sd ' ')
[ "$needed" = "libc.so.6 libglide.so.2" ] || fail "$bin needs '$needed', not libglide.so.2 and libc.so.6"
newest=$(objdump -T "$bin" | grep -o 'GLIBC_[0-9][0-9.]*' | sed 's/^GLIBC_//' | sort -u -V | tail -n 1)
[ -n "$newest" ] || fail "$bin has no versioned glibc symbol"
[ "$(printf '%s\n%s\n' "$newest" "$MAX_GLIBC" | sort -V | tail -n 1)" = "$MAX_GLIBC" ] \
	|| fail "$bin needs GLIBC_$newest, newer than GLIBC_$MAX_GLIBC: $(objdump -T "$bin" | grep "GLIBC_$newest" | awk '{ print $NF }' | tr '\n' ' ')"
objdump -p "$bin" | grep -q '^ *HASH ' || fail "$bin has no SysV hash table (DT_HASH)"
p6=$(objdump -d --no-show-raw-insn "$bin" | grep -cE $'\t(cmov|fcmov|fcomi|fucomi|endbr32|nop[wl] )' || true)
[ "$p6" = 0 ] || fail "$bin has $p6 instructions a Pentium lacks (CMOV, FCOMI, ENDBR32, long NOP)"
"$top/scripts/check-3dfx-drivers-isa.sh" --no-p6 "$bin"
size=$(wc -c < "$bin")
echo "build-linux.sh: ok $bin ($size bytes, needs $needed, newest GLIBC_$newest)"

# The campaign on the host, with the C library: campaign-test.c wins each mission by its objective and
# by elimination, loses it, and checks what that unlocks
for arch in "-m32 -march=pentium -mfpmath=387" ""; do
	# shellcheck disable=SC2086 # arch is a list
	"$CC" $arch -O2 -Wall -Wextra -Wno-unused-parameter -std=gnu99 -I"$top/e2e/wisp" \
		-o "$work/campaign-test" "$here/campaign-test.c" -lm
	"$work/campaign-test" > "$work/campaign-test.log" || { cat "$work/campaign-test.log"; fail "campaign-test${arch:+ ($arch)}"; }
done
echo "build-linux.sh: ok campaign-test ($(grep -c '^ok ' "$work/campaign-test.log") checks, on the i386 and the host)"
