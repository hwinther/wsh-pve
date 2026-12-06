# The build image of the wsh-openglide package (packages/wsh-openglide/build.sh): Debian 13, pinned
# by digest (Dependabot bumps it), with debhelper, the package's build dependencies, git (the
# upstream source is fetched at the pinned commit) and lintian. Build context: packages/wsh-openglide.
#   docker build -f packages/wsh-openglide/build.Dockerfile -t wsh-openglide-build packages/wsh-openglide
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes build-essential debhelper dpkg-dev \
       libegl-dev libgl-dev libglu1-mesa-dev libtool libx11-dev libxxf86vm-dev git ca-certificates lintian \
    && rm -rf /var/lib/apt/lists/*
