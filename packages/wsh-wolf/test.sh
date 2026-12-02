#!/bin/sh
# The wsh-wolf package in a throwaway Debian 13 container (as root), no GPU and no systemd:
#
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-wolf:/deb:ro" -v "$OUT:/out" debian:trixie \
#     sh /src/packages/wsh-wolf/test.sh /deb/wsh-wolf_<version>_amd64.deb /out
#
# Installs the package from the file (its shared libraries from Debian) with GStreamer's tools, then
# checks: every library Wolf and the interpipe plugin need is found (ldd), gst-inspect-1.0 finds
# interpipesrc and interpipesink on the private plugin path /usr/lib/wsh-wolf/gstreamer-1.0 (and,
# without it, finds no interpipe elsewhere), Wolf's default configuration is the one the patched
# Wolf builds with (config_version in it). A NOTE, not a check: whether the build directory left a
# path in Wolf (it is built in a mktemp directory, which -ffile-prefix-map should remove).
#
# OUTDIR gets summary.txt, ldd's output and the package's file list. Exit 0 when every check passes.
set -eu
DEB=${1:?usage: test.sh WSH-WOLF-DEB OUTDIR}
OUT=${2:?usage: test.sh WSH-WOLF-DEB OUTDIR}
WOLF=/usr/lib/wsh-wolf/wolf
PLUGINS=/usr/lib/wsh-wolf/gstreamer-1.0
export DEBIAN_FRONTEND=noninteractive
fail() { echo "FAIL $*" | tee -a "$OUT/summary.txt"; }
pass() { echo "PASS $*" | tee -a "$OUT/summary.txt"; }
note() { echo "NOTE $*" | tee -a "$OUT/summary.txt"; }
mkdir -p "$OUT"
: > "$OUT/summary.txt"

apt-get update -qq
apt-get install --no-install-recommends --assume-yes -qq "$DEB" gstreamer1.0-tools binutils > /dev/null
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

cat "$OUT/summary.txt"
if grep -q '^FAIL' "$OUT/summary.txt"; then
	echo "test.sh: some checks failed" >&2
	exit 1
fi
echo "test.sh: all checks passed"
