# Helpers for the retro net test: the fake internet (Wayback stand-in, DNS, a BBS), the LAN canary,
# the retro client and the dial-up client (pppd, chat, socat, and the node's modem relay from the
# package wsh-retronet, the "relay" build context), and the stand-in ISP of stage 5 (mgetty,
# test/isp.sh). One image, several commands (see retronet/compose.test.yml).
FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 curl busybox dnsmasq-base bind9-dnsutils iproute2 iputils-ping ca-certificates ppp socat mgetty \
 && rm -rf /var/lib/apt/lists/*
COPY . /opt/retronet-test/
COPY --from=relay --chmod=0755 modem-relay modem-carrier /usr/local/bin/
RUN chmod 0755 /opt/retronet-test/*.sh /opt/retronet-test/*.py /opt/retronet-test/udhcpc.script
WORKDIR /opt/retronet-test
