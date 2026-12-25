# SPDX-License-Identifier: GPL-3.0-only
FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    gcc make libc6-dev libosmesa6-dev libgl-dev libx11-dev libxext-dev mesa-utils xvfb xauth xdotool python3-pil \
    qemu-user qemu-user-binfmt python3 file ca-certificates gcc-mingw-w64-x86-64 \
 && (apt-get install -y --no-install-recommends gcc-sparc64-linux-gnu libc6-dev-sparc64-cross || true) \
 && rm -rf /var/lib/apt/lists/*
