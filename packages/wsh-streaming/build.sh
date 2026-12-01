#!/bin/sh
# Build the wsh-streaming package from the repository at /src (read only) into OUT, inside the build
# image (packages/wsh-streaming/build.Dockerfile), then run lintian on it. The version comes from
# git on the host (version.sh), passed in the environment:
#
#   eval "$(packages/wsh-streaming/version.sh | sed 's/^/export /')"
#   docker build -f packages/wsh-streaming/build.Dockerfile -t wsh-streaming-build packages/wsh-streaming
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-streaming:/out" -e WSH_STREAMING_VERSION \
#     -e WSH_STREAMING_COMMIT -e WSH_STREAMING_EPOCH \
#     wsh-streaming-build /src/packages/wsh-streaming/build.sh /out
#
# (`make wsh-streaming` does this.) The changelog's date is the commit's, so the same commit and
# build image give the same .deb. Needs no network.
set -eu
OUT=${1:?usage: build.sh OUTDIR}
SRC=${SRC:-/src}
: "${WSH_STREAMING_VERSION:?set by version.sh}" "${WSH_STREAMING_COMMIT:?set by version.sh}"
: "${WSH_STREAMING_EPOCH:?set by version.sh}"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tree="$work/wsh-streaming-$WSH_STREAMING_VERSION"
mkdir -p "$tree"
for d in bin debian man perl; do
	cp -r "$SRC/packages/wsh-streaming/$d" "$tree/"
done
find "$tree" -type d -exec chmod 755 {} +
find "$tree" -type f -exec chmod 644 {} +
chmod 755 "$tree/bin/wsh-streaming" "$tree/debian/rules"

date=$(date -u -R -d "@$WSH_STREAMING_EPOCH")
cat > "$tree/debian/changelog" <<EOT
wsh-streaming ($WSH_STREAMING_VERSION) trixie; urgency=medium

  * Built from wsh-pve commit $WSH_STREAMING_COMMIT
    (packages/wsh-streaming).

 -- WsHosting ENK <debian@wsh.no>  $date
EOT

(cd "$tree" && dpkg-buildpackage --build=all --no-sign)
mkdir -p "$OUT"
deb="wsh-streaming_${WSH_STREAMING_VERSION}_all.deb"
cp "$work/$deb" "$OUT/"
echo "built $OUT/$deb"
dpkg-deb --info "$OUT/$deb"
dpkg-deb --contents "$OUT/$deb"
sha256sum "$OUT/$deb"
lintian --info --display-info --fail-on error,warning --profile debian "$OUT/$deb"
