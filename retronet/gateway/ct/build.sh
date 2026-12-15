#!/bin/bash
# The template file: ct.Dockerfile on top of a gateway image, written by BuildKit's tar exporter
# straight to a file system tarball (owners, modes and pppd's setuid bit as in the image, and none
# of the files Docker adds to a container), compressed with zstd.
#
#   retronet/gateway/ct/build.sh retronet-gateway:local retronet-gateway_<version>_amd64.tar.zst
set -euo pipefail
gateway=${1:?usage: build.sh GATEWAY-IMAGE OUT.tar.zst}
out=${2:?usage: build.sh GATEWAY-IMAGE OUT.tar.zst}
here=$(cd "$(dirname "$0")/.." && pwd)
docker buildx build --quiet -f "$here/ct.Dockerfile" --build-arg "GATEWAY=$gateway" \
  --output type=tar,dest=- "$here" | zstd -q -T0 -19 -o "$out"
ls -l "$out"
