# The FreeBSD ISP guest of the retro net's stage 5 for test-freebsd-isp.sh: the lab image (the
# published pve-qemu-kvm, whose serial sockets have the modem control lines: modemctl), socat, and the
# node's modem relay from the package wsh-retronet (the "relay" build context). The installed disk is
# the user's own (`wsh-lab install freebsd411-isp`, or the lab scenarios) and is mounted, not copied.
ARG LAB_IMAGE=wsh-sparc-lab
FROM ${LAB_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends socat && rm -rf /var/lib/apt/lists/*
COPY --from=relay --chmod=0755 modem-relay modem-carrier /usr/local/bin/
COPY --chmod=0755 isp-vm.sh /usr/local/bin/isp-vm
ENTRYPOINT ["/usr/local/bin/isp-vm"]
