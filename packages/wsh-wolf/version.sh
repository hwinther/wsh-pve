#!/bin/sh
# The version of the wsh-wolf package at the checked-out commit, from git and the pinned Wolf
# commit (upstream.env), printed as shell assignments (eval "$(packages/wsh-wolf/version.sh)"):
#
#   WSH_WOLF_VERSION=<v>+git<date>.<sha7>.wsh<N>   v: Wolf's release at the pin (WOLF_VERSION);
#                                                  date and sha7: the pinned Wolf commit's; N:
#                                                  commits on the path to HEAD that touch the
#                                                  package's inputs (INPUTS below)
#   WSH_WOLF_COMMIT=<sha>                          the newest of those wsh-pve commits
#   WSH_WOLF_EPOCH=<unix time>                     its committer date (SOURCE_DATE_EPOCH)
#
# The inputs are the files the package is built from: packages/wsh-wolf and the scripts build.sh
# copies from e2e/streaming. A newer pin raises the date (or Wolf's release) and every commit that
# changes an input adds one to N, so on main (linear: squash merges) the version only goes up, and a
# later commit that leaves the inputs alone gives the same version: the same package, which
# wsh-wolf.yml releases once. Only ever add paths to INPUTS (removing one could lower N). A working
# tree with uncommitted changes to the inputs gets ".dirty" appended (local builds only). Needs the
# full history (fetch-depth: 0).
set -eu
cd "$(dirname "$0")/../.."
PKG=packages/wsh-wolf
INPUTS="$PKG
e2e/streaming/wolf-config.py
e2e/streaming/wolf-input-bridge
e2e/streaming/wolf-pair"

if [ "$(git rev-parse --is-shallow-repository)" = true ]; then
	echo "version.sh: a shallow clone can't count the commits (fetch the full history)" >&2
	exit 1
fi
value_of() { sed -n "s/^$1=//p" "$PKG/upstream.env"; }
upstream=$(value_of WOLF_COMMIT)
date=$(value_of WOLF_DATE)
wolf=$(value_of WOLF_VERSION)
# shellcheck disable=SC2086 # INPUTS is a list of paths without spaces
n=$(git rev-list --count HEAD -- $INPUTS)
# shellcheck disable=SC2086
commit=$(git log -1 --format=%H -- $INPUTS)
# shellcheck disable=SC2086
epoch=$(git log -1 --format=%ct -- $INPUTS)
if [ -z "$commit" ]; then  # not committed yet (a local build of a new package)
	commit=$(git rev-parse HEAD)
	epoch=$(git log -1 --format=%ct HEAD)
fi
version="$wolf+git$date.$(printf %.7s "$upstream").wsh$n"
# shellcheck disable=SC2086
if [ -n "$(git status --porcelain -- $INPUTS)" ]; then
	version="$version.dirty"
fi
echo "WSH_WOLF_VERSION=$version"
echo "WSH_WOLF_COMMIT=$commit"
echo "WSH_WOLF_EPOCH=$epoch"
