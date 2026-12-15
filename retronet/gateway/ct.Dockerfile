# The retro net gateway as a Proxmox VE container template (a vztmpl file for `pct create`, built and
# published by .github/workflows/retronet.yml): the gateway image (Dockerfile) with ifupdown and
# dhcpcd for the addresses Proxmox VE writes into /etc/network/interfaces, and an /sbin/init that
# brings them up and runs the image's entry point (ct/init). The image's file system is the
# template, written as a tarball by BuildKit (ct/build.sh):
#
#   retronet/gateway/ct/build.sh retronet-gateway:local retronet-gateway_<version>_amd64.tar.zst
#
# The OCI image stays the way for Docker and for Proxmox VE's "Pull from OCI registry".
ARG GATEWAY=retronet-gateway:local
# hadolint ignore=DL3006
FROM ${GATEWAY}
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes ifupdown dhcpcd-base \
    && rm -rf /var/lib/apt/lists/*
COPY --chmod=0755 ct/init /sbin/init
