# Stage 3d of the 3dfx/streaming plan: Moonlight to Wolf, with a VM's D-Bus display as Wolf's video
# and audio source (e2e/streaming/test.sh builds and runs these images; see its header).
#
# Wolf is the wsh-wolf package (packages/wsh-wolf, built from source at its pins with its patches):
# the build in the context's debs/ when there is one, else the published package from the wsh-pve
# apt repository; moonlight-embedded and our probe client are built here from source at pinned
# commits on Debian 13. No prebuilt Wolf or Moonlight image or binary is used.
# Build context: a directory test.sh assembles (this directory's files, the apt keyrings,
# qemu-server's bus policy, and debs/ with the wsh-wolf and wsh-gst-qemu-dbus builds test.sh was
# given, if any; it may be empty).
#
#   node         a PVE node's streaming side in one container: the published pve-qemu-kvm and
#                wsh-gst-qemu-dbus from the wsh-pve apt repository (or the build of
#                wsh-gst-qemu-dbus in debs/, from test.sh's WSH_GST_DEB), dbus-daemon with
#                qemu-server's bus policy, the wsh-wolf package (Wolf, the interpipe elements,
#                wolf-config.py, wolf-input-bridge, wolf-pair, wsh-wolf-run; PulseAudio, x264 by its
#                dependencies) and node.sh as the entry point, which runs Wolf as wsh-wolf.service
#                does
#   client-build moonlight-embedded at MOONLIGHT_COMMIT (its moonlight-common-c submodule as
#                pinned there) and wsh-moonlight-probe (moonlight-probe.c) on its libraries
#   client       moonlight-embedded's `moonlight` (pairing), wsh-moonlight-probe and stream3d.py
#   ct           a PVE container template for a node (below)
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2 AS client-build
ARG MOONLIGHT_COMMIT=33142e58ebd576085a076f4ce24881d20b3c4ef5
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes ca-certificates git build-essential \
       cmake pkgconf libopus-dev libexpat1-dev libssl-dev libavahi-client-dev uuid-dev \
       libcurl4-openssl-dev libevdev-dev libudev-dev libavcodec-dev libavutil-dev libswscale-dev \
       libsdl2-dev libasound2-dev \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/moonlight-stream/moonlight-embedded.git /src/moonlight \
    && git -C /src/moonlight checkout --quiet "$MOONLIGHT_COMMIT" \
    && git -C /src/moonlight submodule update --init --recursive --quiet
WORKDIR /src/moonlight
RUN cmake -B /build/moonlight -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local \
       -DENABLE_X11=OFF -DENABLE_CEC=OFF -DENABLE_PULSE=OFF \
    && make -C /build/moonlight -j "$(nproc)" \
    && DESTDIR=/out make -C /build/moonlight install
COPY moonlight-probe.c /src/probe/
RUN gcc -O2 -Wall -Wextra -Wno-unused-parameter -o /out/usr/local/bin/wsh-moonlight-probe \
       /src/probe/moonlight-probe.c -I/src/moonlight/libgamestream \
       -I/src/moonlight/third_party/moonlight-common-c/src \
       -L/build/moonlight/libgamestream -lgamestream -lmoonlight-common \
       $(pkg-config --cflags --libs libavcodec libavutil libswscale opus) -lpthread -lm

FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2 AS client
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes ca-certificates libopus0 libexpat1 \
       libssl3t64 libavahi-client3 libuuid1 libcurl4t64 libevdev2 libudev1 libavcodec61 \
       libavutil59 libswscale8 libasound2t64 libsdl2-2.0-0 python3 curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=client-build /out/ /
COPY --chmod=0755 stream3d.py /usr/local/bin/
RUN ldconfig && moonlight --help > /dev/null 2>&1; ldd /usr/local/bin/moonlight /usr/local/bin/wsh-moonlight-probe | grep -v "=> /" | grep -q "not found" && exit 1 || true

FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2 AS node
ENV DEBIAN_FRONTEND=noninteractive
COPY proxmox-archive-keyring-trixie.gpg /usr/share/keyrings/proxmox-archive-keyring.gpg
COPY wsh-pve.gpg.key /tmp/wsh-pve.gpg.key
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes ca-certificates gnupg \
    && gpg --dearmor < /tmp/wsh-pve.gpg.key > /usr/share/keyrings/wsh-pve.gpg \
    && printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' \
       > /etc/apt/sources.list.d/proxmox.sources \
    && printf 'Types: deb\nURIs: https://debian.wshosting.no/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/wsh-pve.gpg\n' \
       > /etc/apt/sources.list.d/wsh-pve.sources \
    && printf 'Package: pve-qemu-kvm\nPin: origin debian.wshosting.no\nPin-Priority: 1001\n' > /etc/apt/preferences.d/wsh-pve \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes pve-qemu-kvm wsh-gst-qemu-dbus dbus-daemon \
       gstreamer1.0-tools libegl1 libegl-mesa0 libgl1-mesa-dri procps \
    && rm -rf /var/lib/apt/lists/* /tmp/wsh-pve.gpg.key
# The wsh-wolf package: a build in debs/ (test.sh: WSH_WOLF_DEB) or else the published one from the
# wsh-pve apt repository; and a wsh-gst-qemu-dbus build to test instead of the published one
# (test.sh: WSH_GST_DEB), if there is one; their dependencies from the apt repositories
COPY debs/ /tmp/debs/
RUN wolf=wsh-wolf \
    && if ls /tmp/debs/wsh-wolf_*.deb > /dev/null 2>&1; then wolf=; fi \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes --allow-downgrades $(ls /tmp/debs/*.deb 2> /dev/null) $wolf \
    && rm -rf /var/lib/apt/lists/* /tmp/debs \
    && dpkg-query -W wsh-wolf wsh-gst-qemu-dbus
COPY dbus-display.conf /usr/share/qemu-server/dbus-display.conf
COPY --chmod=0755 node.sh /usr/local/bin/
RUN ! ldd /usr/lib/wsh-wolf/wolf | grep "not found" \
    && GST_PLUGIN_PATH=/usr/lib/wsh-wolf/gstreamer-1.0 gst-inspect-1.0 interpipesrc > /dev/null \
    && gst-inspect-1.0 x264enc > /dev/null && gst-inspect-1.0 qemudbussrc > /dev/null \
    && groupadd --system wsh-display
ENTRYPOINT ["/usr/local/bin/node.sh"]

# A PVE container template for a node (docs: display reference, "Streaming to Moonlight"): the
# wsh-wolf package (Wolf, its scripts in /usr/lib/wsh-wolf and wsh-wolf.service; PulseAudio and x264
# by its dependencies), wsh-gst-qemu-dbus, GStreamer's nvcodec elements (NVENC, with the node's
# NVIDIA libraries copied in; libnvrtc12 from Debian's non-free, so that the CUDA elements can scale
# on the GPU), and the client for checks from inside the container, on systemd. The VMs go in
# /etc/wsh-wolf/wsh-wolf.conf (WOLF_VMIDS), then `systemctl restart wsh-wolf`: the unit is enabled
# and skips its start while no VM is listed. No QEMU: the VM runs on the node. `docker export` of
# this image is the template.
FROM debian:trixie@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2 AS ct
ENV DEBIAN_FRONTEND=noninteractive
COPY wsh-pve.gpg.key /tmp/wsh-pve.gpg.key
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes ca-certificates gnupg \
    && gpg --dearmor < /tmp/wsh-pve.gpg.key > /usr/share/keyrings/wsh-pve.gpg \
    && printf 'Types: deb\nURIs: https://debian.wshosting.no/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/wsh-pve.gpg\n' \
       > /etc/apt/sources.list.d/wsh-pve.sources \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes systemd-sysv ifupdown dhcpcd-base iproute2 \
       wsh-gst-qemu-dbus gstreamer1.0-tools gstreamer1.0-plugins-bad procps \
       libopus0 libexpat1 libavahi-client3 libuuid1 libcurl4t64 libevdev2 libudev1 libavcodec61 \
       libavutil59 libswscale8 libasound2t64 libsdl2-2.0-0 \
    && sed -i 's/^Components: main$/Components: main non-free/' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes libnvrtc12 \
    && rm -rf /var/lib/apt/lists/* /tmp/wsh-pve.gpg.key \
    && groupadd --system wsh-display
# As in node: the wsh-wolf package (the build in debs/, or the published one) and, if there is one,
# a wsh-gst-qemu-dbus build. Its postinst enables wsh-wolf.service and makes the host's uuid; the
# uuid goes again, so that each container made from the template gets its own (wsh-wolf-run makes it
# at Wolf's first start) instead of one that every container shares (Moonlight clients know a host
# by it)
COPY debs/ /tmp/debs/
RUN wolf=wsh-wolf \
    && if ls /tmp/debs/wsh-wolf_*.deb > /dev/null 2>&1; then wolf=; fi \
    && apt-get update \
    && apt-get install --no-install-recommends --assume-yes --allow-downgrades $(ls /tmp/debs/*.deb 2> /dev/null) $wolf \
    && rm -rf /var/lib/apt/lists/* /tmp/debs \
    && dpkg-query -W wsh-wolf wsh-gst-qemu-dbus \
    && test -L /etc/systemd/system/multi-user.target.wants/wsh-wolf.service \
    && rm -f /var/lib/wsh-wolf/uuid /var/lib/wsh-wolf/migration.log
COPY --from=client-build /out/ /
COPY --chmod=0755 stream3d.py stream3dfx.py /usr/local/bin/
RUN ldconfig && ! ldd /usr/lib/wsh-wolf/wolf /usr/local/bin/wsh-moonlight-probe | grep "not found"
