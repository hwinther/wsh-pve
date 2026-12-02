# The build image of the wsh-streaming package (packages/wsh-streaming/build.sh): Debian 13, pinned
# by digest (Dependabot bumps it), with build-essential, debhelper and lintian. Build context:
# packages/wsh-streaming.
#   docker build -f packages/wsh-streaming/build.Dockerfile -t wsh-streaming-build packages/wsh-streaming
FROM debian:trixie@sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes build-essential debhelper lintian \
    && rm -rf /var/lib/apt/lists/*
