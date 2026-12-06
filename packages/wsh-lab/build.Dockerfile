# The build image of the wsh-lab package (packages/wsh-lab/build.sh): Debian 13, pinned by digest
# (Dependabot bumps it), with build-essential, debhelper, dh-python and lintian. Build context: packages/wsh-lab.
#   docker build -f packages/wsh-lab/build.Dockerfile -t wsh-lab-build packages/wsh-lab
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes build-essential debhelper dh-python python3 lintian ca-certificates \
    && rm -rf /var/lib/apt/lists/*
