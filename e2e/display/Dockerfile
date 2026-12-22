# The x86 display matrix (display_matrix.py): the PVE node of the e2e tests (e2e/pve/Dockerfile, the
# published packages) with the matrix's guests and harness in it, so the same image runs QEMU
# directly and through qemu-server (`vga:`, `qm showcmd`, `qm start`, the console through the API:
# noVNC's vncproxy/vncwebsocket and SPICE's spiceproxy).
#
# Build the PVE image first; this one adds the guests to it (build context: the repository root,
# Dockerfile.dockerignore sends only this directory and the FreeDOS pins):
#   docker build -f e2e/pve/Dockerfile -t wsh-pve-e2e:local .
#   docker build -f e2e/display/Dockerfile --build-arg PVE_IMAGE=wsh-pve-e2e:local -t wsh-display .
#
# The guests are built from Debian packages and this directory only (build-guests.sh): the DOS test
# program (nasm), Debian's kernel and busybox, kmstest (gcc), wintest.exe for ReactOS (mingw-w64).
# FreeDOS and the ReactOS CD are given at run time (FREEDOS_ZIP, REACTOS_ZIP; CI restores them from
# the Actions cache) or downloaded by URL and sha256, as in the audio matrix (e2e/audio): the pins and
# the download are e2e/sparc's.
ARG PVE_IMAGE=wsh-pve-e2e:local
ARG GUEST_BASE=debian:13

FROM ${GUEST_BASE} AS guests
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes nasm gcc libc6-dev linux-libc-dev \
        linux-image-amd64 busybox-static kmod cpio gzip xz-utils zstd v86d gcc-mingw-w64-i686-win32 \
    && rm -rf /var/lib/apt/lists/*
COPY e2e/display/disptest.asm e2e/display/kmstest.c e2e/display/fbtest.c e2e/display/wintest.c e2e/display/guest-init.sh \
    e2e/display/build-guests.sh /src/
RUN sh /src/build-guests.sh /guests

FROM ${PVE_IMAGE}
# pve-manager adds the enterprise repository, which needs a subscription. spiceproxy (masked in the
# e2e node) runs here: the matrix connects SPICE clients through it, as remote-viewer from the web UI.
RUN rm -f /etc/systemd/system/spiceproxy.service && systemctl enable spiceproxy.service \
    && rm -f /etc/apt/sources.list.d/pve-enterprise.sources /etc/apt/sources.list.d/ceph.sources \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes python3 mtools python3-gi gir1.2-spiceclientglib-2.0 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=guests /guests/ /display/guests/
COPY e2e/sparc/targets_dos.py e2e/sparc/fetch_media.py /sparc/
COPY e2e/display/display_matrix.py e2e/display/shots.py e2e/display/rfb.py e2e/display/spice_probe.py e2e/display/pveconsole.py \
    e2e/display/test_shots.py /display/
WORKDIR /display
