#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Runs a command in the build container on the shared runner, with this
# source tree copied in. Usage: scripts/docker.sh 'make check'
# Needs DOCKER_HOST (tcp://localhost:2375 through the runner tunnel).
set -e
here=$(cd "$(dirname "$0")/.." && pwd)
name=waferdeep-run
image=${IMAGE:-waferdeep-build:1}
docker rm -f $name >/dev/null 2>&1 || true
docker run -d --name $name --cpus=2 -w /work $image sleep 3600 >/dev/null
(cd "$here" && tar cf - --exclude=./shots --exclude=./.git --exclude='./waferdeep*' --exclude='./wd-test*' .) |
    docker exec -i $name tar xf - -C /work
set +e
docker exec $name sh -c "$1"
status=$?
set -e
if [ -n "$OUT" ]; then
    mkdir -p "$here/$OUT"
    docker exec $name sh -c "cd /work && tar cf - $OUT" | (cd "$here" && tar xf -)
fi
docker rm -f $name >/dev/null
exit $status
