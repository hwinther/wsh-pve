# The build image of the wsh-streaming package (packages/wsh-streaming/build.sh): Debian 13, pinned
# by digest (Dependabot bumps it), with build-essential, debhelper and lintian. Build context:
# packages/wsh-streaming.
#   docker build -f packages/wsh-streaming/build.Dockerfile -t wsh-streaming-build packages/wsh-streaming
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes build-essential debhelper lintian \
    && rm -rf /var/lib/apt/lists/*
