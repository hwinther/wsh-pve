# A single-node Proxmox VE in a container, for the e2e tests: the web UI (pveproxy on 8006), the API
# and `qm`, with the WSH packages installed over the Proxmox ones. It never starts a guest; the tests
# create VMs and check the resulting /etc/pve/qemu-server/<vmid>.conf and `qm showcmd` output.
#
# Runs systemd as PID 1 in a privileged container (pmxcfs mounts /etc/pve with FUSE). No kernel, no
# cluster, no storage daemons: only pve-cluster (pmxcfs), pvedaemon and pveproxy.
#
# Build context: the repository root (for proxmox-archive-keyring-trixie.gpg and repo/conf).
#
#   PACKAGES=repo     install the WSH packages from the published apt repo (debian.wshosting.no),
#                     with the optional wsh-streaming once that has it
#   PACKAGES=local    install the .deb files in e2e/pve/debs/ instead (the build-deb artifacts)
#   PACKAGES=mixed    the published apt repo, with the .deb files in e2e/pve/debs/ installed over it
#                     (e2e.yml on a pull request that changes qemu-server or pve-manager: the pull
#                     request's builds, e2e/pve/build-pr-debs.sh, with the published rest)
#
# With local, wsh-streaming is only installed from e2e/pve/debs/. With mixed, the published one is
# added after the local .debs, with those held so apt can't swap them for the published ones: it
# needs qemu-server >= 9.2.24+wsh3, which build-pr-debs.sh's versions (one +wsh entry above the
# published changelog) satisfy. If it can't be installed the image is built without it, and the
# streaming specs that need it skip.
FROM debian:13

ARG PVE_COMPONENT=pve-no-subscription
ARG PACKAGES=repo

ENV DEBIAN_FRONTEND=noninteractive \
    container=docker

COPY proxmox-archive-keyring-trixie.gpg /usr/share/keyrings/proxmox-archive-keyring.gpg
COPY repo/conf/wsh-pve.gpg.key /tmp/wsh-pve.gpg.key

# Package scripts must not try to start services during the build; systemd starts them at run time.
RUN printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d && chmod +x /usr/sbin/policy-rc.d

RUN apt-get update \
    && apt-get install --no-install-recommends --assume-yes ca-certificates gnupg \
    && gpg --dearmor < /tmp/wsh-pve.gpg.key > /usr/share/keyrings/wsh-pve.gpg \
    && printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: %s\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' \
        "$PVE_COMPONENT" > /etc/apt/sources.list.d/proxmox.sources \
    && if [ "$PACKAGES" = repo ] || [ "$PACKAGES" = mixed ]; then \
        printf 'Types: deb\nURIs: https://debian.wshosting.no/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/wsh-pve.gpg\n' \
            > /etc/apt/sources.list.d/wsh-pve.sources; \
        printf 'Package: pve-manager qemu-server pve-qemu-kvm libpve-storage-perl\nPin: origin debian.wshosting.no\nPin-Priority: 1001\n' \
            > /etc/apt/preferences.d/wsh-pve; \
    fi

COPY e2e/pve/debs/ /tmp/debs/

# The PVE stack without the kernel or proxmox-ve meta package. With PACKAGES=local or mixed, apt installs
# the local .debs in the same transaction so their dependencies resolve from the repos. apt still picks
# the pinned repo version when it is higher (a local build is 9.2.24, the repo's 9.2.24+wsh9), so dpkg
# then installs the local .debs over it: the image must run the code under test.
RUN apt-get update \
    && LOCAL_DEBS="" OPTIONAL="" \
    && if [ "$PACKAGES" = local ] || [ "$PACKAGES" = mixed ]; then LOCAL_DEBS="$(ls /tmp/debs/*.deb)"; fi \
    && if [ "$PACKAGES" = repo ] && apt-cache show wsh-streaming > /dev/null 2>&1; then OPTIONAL=wsh-streaming; fi \
    && apt-get install --no-install-recommends --assume-yes \
        systemd systemd-sysv dbus iproute2 curl procps \
        pve-cluster pve-manager qemu-server pve-qemu-kvm libpve-storage-perl proxmox-widget-toolkit \
        $LOCAL_DEBS $OPTIONAL \
    && if [ -n "$LOCAL_DEBS" ]; then dpkg -i $LOCAL_DEBS; fi \
    && if [ "$PACKAGES" = mixed ] && ! ls /tmp/debs/wsh-streaming_*.deb > /dev/null 2>&1 \
        && apt-cache show wsh-streaming > /dev/null 2>&1; then \
        HOLD=$(for d in $LOCAL_DEBS; do dpkg-deb -f "$d" Package; done) \
        && apt-mark hold $HOLD \
        && { apt-get install --no-install-recommends --assume-yes wsh-streaming \
            || echo "wsh-streaming not installed: it doesn't fit the local packages"; } \
        && apt-mark unhold $HOLD; \
    fi \
    && rm -rf /var/lib/apt/lists/* /tmp/debs

# Everything a container node doesn't need. Masking a unit that doesn't exist is harmless.
RUN systemctl mask \
        pve-firewall.service pve-ha-crm.service pve-ha-lrm.service pve-guests.service \
        pvescheduler.service pvebanner.service pvenetcommit.service corosync.service \
        ksmtuned.service ksm.service lxcfs.service lxc.service lxc-net.service lxc-monitord.service \
        spiceproxy.service proxmox-firewall.service pve-lxc-syscalld.service \
        postfix.service chrony.service systemd-timesyncd.service smartmontools.service \
        rpcbind.service rpcbind.socket nfs-blkmap.service open-iscsi.service iscsid.service iscsid.socket \
        lvm2-monitor.service lvm2-lvmpolld.socket dm-event.socket blk-availability.service \
        zfs-import-cache.service zfs-import-scan.service zfs-mount.service zfs-share.service zfs-zed.service \
        ceph.target rrdcached.service \
        systemd-networkd.service systemd-networkd.socket systemd-resolved.service networking.service \
        getty@tty1.service console-getty.service systemd-logind.service \
        apt-daily.timer apt-daily-upgrade.timer e2scrub_all.timer fstrim.timer \
    && rm -f /usr/sbin/policy-rc.d

COPY e2e/pve/pve-e2e-setup.sh /usr/local/sbin/pve-e2e-setup
COPY --chmod=644 e2e/pve/pve-e2e-setup.service /etc/systemd/system/
COPY e2e/pve/entrypoint.sh /usr/local/sbin/entrypoint
RUN chmod +x /usr/local/sbin/pve-e2e-setup /usr/local/sbin/entrypoint \
    && systemctl enable pve-e2e-setup.service

EXPOSE 8006
STOPSIGNAL SIGRTMIN+3
HEALTHCHECK --interval=5s --timeout=5s --start-period=60s --retries=24 \
    CMD test -f /run/pve-e2e-ready && curl -skf -o /dev/null https://localhost:8006/

ENTRYPOINT ["/usr/local/sbin/entrypoint"]
