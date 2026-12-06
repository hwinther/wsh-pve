# The build image of the wsh-wolf package (packages/wsh-wolf/build.sh): Debian 13, pinned by digest
# (Dependabot bumps it), with debhelper, git and curl (the sources are fetched at their pins), CMake,
# Ninja and meson, the C and C++ libraries Wolf and gst-interpipe build against (those of the
# wolf-build stage of e2e/streaming/Dockerfile) and lintian. No Boost: Wolf's comes from source.
# Build context: packages/wsh-wolf.
#   docker build -f packages/wsh-wolf/build.Dockerfile -t wsh-wolf-build packages/wsh-wolf
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes build-essential debhelper dpkg-dev \
       ca-certificates git curl xz-utils cmake ninja-build meson pkgconf libssl-dev \
       libcurl4-openssl-dev libevdev-dev libudev-dev libpulse-dev libunwind-dev libdrm-dev \
       libpci-dev libicu-dev libwayland-dev libglib2.0-dev libgstreamer1.0-dev \
       libgstreamer-plugins-base1.0-dev zlib1g-dev lintian \
    && rm -rf /var/lib/apt/lists/*
