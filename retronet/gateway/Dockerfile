# The retro net gateway: one image with DHCP/DNS (dnsmasq), the redirects and the egress filter
# (nftables), the archive cache (Python), VintageHive, and the modem for dial-up guests (atduck and
# pppd, off by default), run by a small supervisor under tini. The same image runs under Docker and
# as a Proxmox VE container created from an OCI image.
#
#   docker build -f retronet/gateway/Dockerfile -t retronet-gateway retronet
#
# amd64 only: VintageHive is published self-contained for linux-x64.

# VintageHive, built from a pinned commit (https://github.com/FoxCouncil/VintageHive, MIT).
FROM mcr.microsoft.com/dotnet/sdk:11.0@sha256:2a660309f71c98a08ed4f643fa97af262918c1ceb692121c05b08ad9b5e36e01 AS vintagehive
ARG VINTAGEHIVE_COMMIT=5c2d4f0e8526d54f5f4da3542344d11b7cd49285
WORKDIR /src
RUN git init -q . \
 && git remote add origin https://github.com/FoxCouncil/VintageHive.git \
 && git fetch -q --depth 1 origin "$VINTAGEHIVE_COMMIT" \
 && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "$VINTAGEHIVE_COMMIT"
# One local change: build the HTTPS listener only when that service is on (gateway/patches).
COPY gateway/patches/vintagehive-*.patch /patches/
RUN git apply --verbose /patches/vintagehive-*.patch
RUN dotnet publish VintageHive.csproj -c Release -r linux-x64 --self-contained true \
      -p:UseAppHost=true -p:PublishReadyToRun=false -o /out \
 # Not used here, and not redistributed: ffmpeg (radio is off), the Windows DLLs, Ghostscript (printing
 # is off) and the bundled OpenSSL 1.0.2a (only the HTTPS "DialNine" proxy loads it, and it is off).
 && rm -f /out/libs/ffmpeg* /out/libs/*.dll /out/libs/libssl.so /out/libs/libcrypto.so \
 && cp LICENSE /out/LICENSE.VintageHive \
 && echo "$VINTAGEHIVE_COMMIT" > /out/VINTAGEHIVE_COMMIT

# atduck, the Hayes modem emulator (https://github.com/nandhp/atduck, GPL-2.0-or-later), at the
# commit e2e/dialup tests. Plain Perl; only the program and its modules are copied.
FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS atduck
ARG ATDUCK_COMMIT=352c5f9ef963ea1ed0e1f2440acb3f6437f3c203
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY gateway/patches/atduck-*.patch /patches/
RUN git init -q . \
 && git remote add origin https://github.com/nandhp/atduck.git \
 && git fetch -q --depth 1 origin "$ATDUCK_COMMIT" \
 && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "$ATDUCK_COMMIT" \
 # two small fixes (gateway/patches): a busy loop with two calls at once, a warning per unknown number
 && git apply --verbose /patches/atduck-*.patch \
 && mkdir /out \
 && cp -r atduck lib /out/ \
 && cp COPYING /out/COPYING.atduck \
 && echo "$ATDUCK_COMMIT" > /out/ATDUCK_COMMIT

FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
LABEL org.opencontainers.image.source="https://github.com/hwinther/wsh-pve" \
      org.opencontainers.image.description="Retro net gateway: DHCP, DNS, filtered egress and the web of 1999 (VintageHive) for retro guests"
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tini dnsmasq-base nftables python3 sqlite3 iproute2 procps ca-certificates libicu76 \
      perl libio-pty-perl ppp \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --home-dir /var/lib/retronet/vintagehive --shell /usr/sbin/nologin vintagehive \
 && useradd --system --home-dir /var/lib/retronet/archive-cache --shell /usr/sbin/nologin archivecache \
 # atduck runs as "modem"; group dip may run the setuid pppd, which reads its privileged options
 # from root-owned files in /etc/ppp/peers (written by the modem service's init hook)
 && useradd --system --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin --groups dip modem \
 && getent passwd dnsmasq >/dev/null \
 && test "$(stat -c '%a %U %G' /usr/sbin/pppd)" = "4754 root dip" \
 # Debian's defaults (auth, crtscts, lock, ...) are for a real modem line; the peers files say everything
 && printf '# Empty on purpose: the retro net gateway puts every option in /etc/ppp/peers/retronet-*.\n' > /etc/ppp/options

COPY --from=vintagehive /out /opt/vintagehive
COPY --from=atduck /out /opt/atduck
COPY gateway/rootfs/ /
COPY services/ /etc/retronet/services.d/
RUN chmod 0755 /usr/local/sbin/retronet-* /usr/local/bin/retronet-* /etc/retronet/services.d/*/run /etc/retronet/services.d/*/init 2>/dev/null; \
    chmod 0755 /opt/vintagehive/VintageHive /opt/atduck/atduck /etc/retronet/services.d/modem/answer \
      /etc/retronet/services.d/modem/secrets /etc/retronet/services.d/modem/ip-pre-up \
      /etc/retronet/services.d/modem/ip-down \
 # VintageHive opens libs/geonames.db in WAL mode, which needs a writable directory
 && chown -R vintagehive:vintagehive /opt/vintagehive/libs \
 # VintageHive keeps its state in <app dir>/vfs; point that at the state directory.
 && ln -s /var/lib/retronet/vintagehive /opt/vintagehive/vfs \
 # atduck's dial plan is the __DATA__ of DialPlan.pm; the modem service's init hook writes it from the
 # configuration, so atduck's own plan (a shell, telnet to anywhere, dial-out) is never used
 && mv /opt/atduck/lib/ATduck/DialPlan.pm /opt/atduck/DialPlan.pm.dist \
 && ln -s /run/retronet/modem/DialPlan.pm /opt/atduck/lib/ATduck/DialPlan.pm \
 && rm -f /etc/retronet/services.d/README.md

# All state lives here (leases, the archive cache, VintageHive's databases and hosted files, the
# generated admin password).
VOLUME /var/lib/retronet

HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 CMD ["/usr/local/sbin/retronet-health"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/sbin/retronet-entrypoint"]
