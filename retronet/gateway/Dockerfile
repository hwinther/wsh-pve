# The retro net gateway: one image with DHCP/DNS (dnsmasq), the redirects and the egress filter
# (nftables), the archive cache (Python), VintageHive, and the modem for dial-up guests (atduck and
# pppd, off by default), run by a small supervisor under tini. The same image runs under Docker and
# as a Proxmox VE container created from an OCI image.
#
#   docker build -f retronet/gateway/Dockerfile -t retronet-gateway retronet
#
# The same image with WRP, the Web Rendering Proxy, and a headless Chromium for it (today's web as
# pictures for old browsers; off unless `wrp = yes`), is the stage gateway-wrp:
#
#   docker build -f retronet/gateway/Dockerfile --target gateway-wrp -t retronet-gateway:wrp retronet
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

# WRP, the Web Rendering Proxy (https://github.com/tenox7/wrp, Apache-2.0), built from a pinned
# commit for the stage gateway-wrp only, with one local change (gateway/patches: its proxy refuses
# addresses that are not http or https, such as file://). Its Go modules come through the Go module
# proxy, checked against go.sum; their licence files go into the image with the program.
FROM golang:1.26-trixie@sha256:b2c8c53becd3d01a624909c470eb30447fd04bbdd6785b24dfc6ec9842f73045 AS wrp
ARG WRP_COMMIT=df6efb1a3bd89d23ab269f411ad8b4a72023bc79
ENV CGO_ENABLED=0 GOFLAGS=-mod=readonly GOTOOLCHAIN=local
WORKDIR /src
COPY gateway/patches/wrp-*.patch /patches/
RUN git init -q . \
 && git remote add origin https://github.com/tenox7/wrp.git \
 && git fetch -q --depth 1 origin "$WRP_COMMIT" \
 && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "$WRP_COMMIT" \
 && git apply --verbose /patches/wrp-*.patch \
 && go build -trimpath -ldflags='-s -w' -o /out/wrp . \
 && cp LICENSE /out/LICENSE.wrp \
 && echo "$WRP_COMMIT" > /out/WRP_COMMIT \
 # the licences of the modules linked into the program
 && mkdir /out/licenses \
 && go list -deps -f '{{with .Module}}{{.Path}} {{.Dir}}{{end}}' . | sort -u | while read -r mod dir; do \
      [ -n "$mod" ] && [ "$mod" != github.com/tenox7/wrp ] || continue; \
      found=0; \
      for f in "$dir"/LICENSE* "$dir"/LICENCE* "$dir"/COPYING* "$dir"/NOTICE* "$dir"/PATENTS; do \
        [ -f "$f" ] || continue; \
        cp "$f" "/out/licenses/$(echo "$mod" | tr / _).$(basename "$f")"; found=1; \
      done; \
      # tenox7/gip v1.0.2 has no licence file; its README says "Same as Go's standard library (BSD-style)"
      if [ $found = 0 ] && [ "$mod" = github.com/tenox7/gip ]; then \
        cp "$dir/README.md" /out/licenses/github.com_tenox7_gip.README.md; found=1; \
      fi; \
      [ $found = 1 ] || { echo "no licence file for $mod"; exit 1; }; \
    done

FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS gateway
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

# The gateway with WRP: Debian's headless Chromium (the "headless shell", without GTK, as WRP's own
# image uses), a few fonts, and WRP as user "wrp". The service is off unless `wrp = yes`; the egress
# filter lets this user reach ports 80 and 443 on the internet and nothing else (retronet-init).
FROM gateway AS gateway-wrp
LABEL org.opencontainers.image.description="Retro net gateway with WRP: the web of 1999 (VintageHive) and today's web rendered as pictures (WRP) for retro guests"
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      chromium-headless-shell fonts-liberation fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --home-dir /run/retronet/wrp-home --no-create-home --shell /usr/sbin/nologin wrp
COPY --from=wrp /out /opt/wrp
RUN chmod 0755 /opt/wrp/wrp /etc/retronet/services.d/wrp/browser \
 && test -x "$(command -v chromium-headless-shell)"

# The default image (no --target): the gateway without WRP.
FROM gateway
