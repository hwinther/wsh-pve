#!/bin/sh
# The version of the retro net gateway (its image and its container template) at the checked-out
# commit, from git, printed as shell assignments (eval "$(retronet/version.sh)"):
#
#   RETRONET_VERSION=0.<N>-g<sha7>   N: commits on the path to HEAD that touch the gateway's inputs
#                                     (INPUTS); sha7: the newest's. A "-", not a "+": it is an image tag
#   RETRONET_COMMIT=<sha>            that newest commit
#
# On main (linear: squash merges) the version only goes up, and a later commit that leaves the
# inputs alone gives the same version. Only ever add paths to INPUTS. Needs the full history.
set -eu
cd "$(dirname "$0")/.."
INPUTS="retronet/gateway
retronet/services"

if [ "$(git rev-parse --is-shallow-repository)" = true ]; then
	echo "version.sh: a shallow clone can't count the commits (fetch the full history)" >&2
	exit 1
fi
# shellcheck disable=SC2086 # INPUTS is a list of paths without spaces
n=$(git rev-list --count HEAD -- $INPUTS)
# shellcheck disable=SC2086
commit=$(git log -1 --format=%H -- $INPUTS)
echo "RETRONET_VERSION=0.$n-g$(printf %.7s "$commit")"
echo "RETRONET_COMMIT=$commit"
