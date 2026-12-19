#!/bin/sh
# Builds the qemu-server and/or pve-manager packages of the checked-out commit for the e2e image
# (e2e.yml's debs job), versioned like build-deb.yml's: the package's changelog patch
# (submodules/<package>.changelog.patch, the +wsh entries published so far), then one more +wsh
# entry, so the build is newer than the published package. That keeps wsh-streaming installable
# (it depends on qemu-server >= 9.2.24+wsh3) and lets apt prefer the build over the published one.
#
# Usage: sh e2e/pve/build-pr-debs.sh <out dir> <changelog entry> <package>...
#   e.g. e2e/pve/build-pr-debs.sh e2e/pve/debs "e2e build of pull request #12" qemu-server pve-manager
# Run from the repository root on a runner with Docker and sudo. pve-manager is built without its
# own tests (DEB_BUILD_OPTIONS=nocheck); build-deb.yml runs them.
set -eu

out=$1
entry=$2
shift 2
[ $# -gt 0 ] || { echo "usage: $0 <out dir> <changelog entry> <package>..." >&2; exit 2; }
mkdir -p "$out"

image=$(sed -n 's/^DOCKER_BUILD_IMAGE = //p' Makefile)
[ -n "$image" ] || { echo "$0: no DOCKER_BUILD_IMAGE in the Makefile" >&2; exit 1; }

# https instead of ssh: no ssh keys on the runner (as in build-deb.yml)
sed -i -e 's|git@github.com:|https://github.com/|' .gitmodules
for pkg in "$@"; do
    git submodule update --init "submodules/$pkg"
done
git checkout -- .gitmodules

for pkg in "$@"; do
    case $pkg in
        qemu-server | pve-manager) ;;
        *) echo "$0: $pkg is not built here (qemu-server, pve-manager)" >&2; exit 2 ;;
    esac
    if [ -f "submodules/$pkg.changelog.patch" ]; then
        if ! patch -d "submodules/$pkg" -p1 -u --no-backup-if-mismatch --reject-file=/dev/null \
            -i "../$pkg.changelog.patch"; then
            echo "::warning title=$pkg changelog::submodules/$pkg.changelog.patch doesn't apply: the build gets a lower version than the published package"
        fi
    fi
    docker run --rm -v "$PWD:/src" -w "/src/submodules/$pkg" \
        -e DEBEMAIL=e2e@wsh-pve.invalid -e DEBFULLNAME="wsh-pve e2e" \
        -e WSH_CHANGELOG_ENTRIES="$entry" \
        "$image" bash /src/scripts/wsh-changelog-dch.sh trixie
    echo "$pkg: $(sed -n '1s/^[^(]*(\([^)]*\)).*/\1/p' "submodules/$pkg/debian/changelog")"
    if [ "$pkg" = pve-manager ]; then
        sudo make pve-manager VERBOSE=2 DOCKER=docker DOCKER_ARG='--user root' DEB_BUILD_OPTIONS=nocheck
    else
        sudo make qemu-server VERBOSE=2 DOCKER=docker DOCKER_ARG='--user root'
    fi
    cp "build/repo/${pkg}_"*.deb "$out/"
done
ls -l "$out"
