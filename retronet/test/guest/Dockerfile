# The tiny dial-up guest for the retro net test: a Debian kernel, busybox and pppd as an initramfs,
# run by QEMU with its COM1 on a UNIX socket, relayed to the gateway's modem (run.sh). The guest is
# built by e2e/dialup's build-guest.sh (the "dialup" build context in compose.test.yml); its /init is
# this directory's.
FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      qemu-system-x86 linux-image-amd64 busybox-static ppp socat cpio xz-utils \
 && rm -rf /var/lib/apt/lists/*
COPY --from=dialup scripts/build-guest.sh /guest-src/build-guest
COPY init /guest-src/init
COPY run.sh /usr/local/bin/run-guest
COPY --from=relay --chmod=0755 modem-relay modem-carrier /usr/local/bin/
RUN chmod 0755 /usr/local/bin/run-guest && sh /guest-src/build-guest
CMD ["/usr/local/bin/run-guest"]
