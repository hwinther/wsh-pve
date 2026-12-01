#!/bin/sh
# The wsh-streaming package in a throwaway Debian 13 container (as root), with the published
# packages it depends on (pve-manager, qemu-server, pve-qemu-kvm, ...); no systemd and no node:
#
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-streaming:/deb:ro" debian:trixie \
#     sh /src/packages/wsh-streaming/test.sh /deb/wsh-streaming_<version>_all.deb
#
# apt installs it with its dependencies from Proxmox's and our apt repositories, so this also checks
# that the published packages satisfy them. The unit tests (tests/streaming.t) pass against the
# installed modules, the command compiles, and the API module still loads, as "not supported",
# without PVE::QemuServer::DBusDisplay's functions. The panel and the API on a node are
# tested by e2e/tests/streaming.spec.ts. After `apt purge` none of its files are left. Exit 0 when
# everything passed.
set -eu
DEB=${1:?usage: test.sh /path/to/wsh-streaming_VERSION_all.deb}
SRC=${SRC:-/src}
export DEBIAN_FRONTEND=noninteractive
step() { printf '\n== %s\n' "$*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

step "apt install $DEB"
# No service is started in the container (as in e2e/pve/Dockerfile)
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d
chmod +x /usr/sbin/policy-rc.d
apt-get update -qq
apt-get install --no-install-recommends --assume-yes -qq ca-certificates gnupg > /dev/null
cp "$SRC/proxmox-archive-keyring-trixie.gpg" /usr/share/keyrings/proxmox-archive-keyring.gpg
gpg --dearmor < "$SRC/repo/conf/wsh-pve.gpg.key" > /usr/share/keyrings/wsh-pve.gpg
printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' \
	> /etc/apt/sources.list.d/proxmox.sources
printf 'Types: deb\nURIs: https://debian.wshosting.no/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/wsh-pve.gpg\n' \
	> /etc/apt/sources.list.d/wsh-pve.sources
printf 'Package: pve-manager qemu-server pve-qemu-kvm libpve-storage-perl\nPin: origin debian.wshosting.no\nPin-Priority: 1001\n' \
	> /etc/apt/preferences.d/wsh-pve
apt-get update -qq
apt-get install --no-install-recommends --assume-yes -qq systemd systemd-sysv "$DEB" > /dev/null
dpkg-query -W -f '${Package} ${Version} ${Status}\n' wsh-streaming pve-manager qemu-server pve-qemu-kvm pve-container
[ "$(dpkg-query -W -f '${Status}' wsh-streaming)" = 'install ok installed' ] || fail "not installed"

step "Unit tests against the installed modules"
perl "$SRC/packages/wsh-streaming/tests/streaming.t"

step "The command"
# Even its help needs a node (pmxcfs); e2e/tests/streaming.spec.ts runs it on one
[ -x /usr/sbin/wsh-streaming ] || fail "/usr/sbin/wsh-streaming isn't executable"
perl -c /usr/sbin/wsh-streaming

step "Without the qemu-server part"
module=/usr/share/perl5/PVE/QemuServer/DBusDisplay.pm
mv "$module" /tmp/DBusDisplay.pm
# Our PVE::QemuServer needs a module of that name (a stock one doesn't), so it gets an empty one
printf 'package PVE::QemuServer::DBusDisplay;\n1;\n' > "$module"
perl -e 'use PVE::API2::WshStreaming; exit(PVE::WshStreaming::have_dbus_display() ? 1 : 0)' ||
	fail "supported without the D-Bus display"
mv /tmp/DBusDisplay.pm "$module"

step "apt purge"
dpkg -L wsh-streaming | while read -r f; do [ -d "$f" ] || echo "$f"; done > /tmp/files
grep -q '^/usr/share/perl5/PVE/API2/WshStreaming.pm$' /tmp/files || fail "the API module isn't in the package"
apt-get purge --assume-yes -qq wsh-streaming > /dev/null
while read -r f; do
	[ ! -e "$f" ] || fail "$f is left after the purge"
done < /tmp/files

echo "test.sh: all checks passed"
