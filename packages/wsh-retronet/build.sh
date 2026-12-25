#!/bin/sh
# Build the wsh-retronet package from the repository at /src (read only) into OUT, inside the build
# image (packages/wsh-retronet/build.Dockerfile), then run lintian on it. The version comes from
# git on the host (version.sh), passed in the environment:
#
#   eval "$(packages/wsh-retronet/version.sh | sed 's/^/export /')"
#   docker build -f packages/wsh-retronet/build.Dockerfile -t wsh-retronet-build packages/wsh-retronet
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-retronet:/out" -e WSH_RETRONET_VERSION \
#     -e WSH_RETRONET_COMMIT -e WSH_RETRONET_EPOCH \
#     wsh-retronet-build /src/packages/wsh-retronet/build.sh /out
#
# (`make wsh-retronet` does this.) The changelog's date is the commit's, so the same commit and
# build image give the same .deb. Needs no network.
set -eu
OUT=${1:?usage: build.sh OUTDIR}
SRC=${SRC:-/src}
: "${WSH_RETRONET_VERSION:?set by version.sh}" "${WSH_RETRONET_COMMIT:?set by version.sh}"
: "${WSH_RETRONET_EPOCH:?set by version.sh}"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tree="$work/wsh-retronet-$WSH_RETRONET_VERSION"
mkdir -p "$tree"
for d in bin debian lib man modules-load systemd; do
	cp -r "$SRC/packages/wsh-retronet/$d" "$tree/"
done
find "$tree" -type d -exec chmod 755 {} +
find "$tree" -type f -exec chmod 644 {} +
chmod 755 "$tree/bin/wsh-retronet" "$tree/lib/modem-relay" "$tree/lib/modem-carrier" "$tree/lib/docker-bridge" "$tree/debian/rules" "$tree/debian/postinst" "$tree/debian/prerm" "$tree/debian/postrm"

date=$(date -u -R -d "@$WSH_RETRONET_EPOCH")
cat > "$tree/debian/changelog" <<EOT
wsh-retronet ($WSH_RETRONET_VERSION) trixie; urgency=medium

  * Built from wsh-pve commit $WSH_RETRONET_COMMIT
    (packages/wsh-retronet).

 -- WsHosting ENK <debian@wsh.no>  $date
EOT

(cd "$tree" && dpkg-buildpackage --build=all --no-sign)
mkdir -p "$OUT"
deb="wsh-retronet_${WSH_RETRONET_VERSION}_all.deb"
cp "$work/$deb" "$OUT/"
echo "built $OUT/$deb"
dpkg-deb --info "$OUT/$deb"
dpkg-deb --contents "$OUT/$deb"
sha256sum "$OUT/$deb"
lintian --info --display-info --fail-on error,warning --profile debian "$OUT/$deb"
