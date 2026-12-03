#!/bin/sh
# Build the wsh-wolf package inside the build image (packages/wsh-wolf/build.Dockerfile) from the
# repository at /src (read only) into OUT, then run lintian on it. Every source is fetched here, at
# the pins in upstream.env, and checked: Wolf with git at WOLF_COMMIT (and its tag v$WOLF_VERSION
# must still name that commit), our patches (patches/*.patch) applied to it; Boost's CMake source
# release and zstd's release archive by sha256; gst-interpipe and each of Wolf's FetchContent
# dependencies with git at their commits. Wolf's CMake files (and the top-level ones of each
# dependency, where cpptrace declares zstd and libdwarf) must declare exactly the dependencies,
# repositories, URLs and tags upstream.env lists (fetchcontent-declared.awk reads them), and every
# tag must name the pinned commit. The package then builds without network access to any of them:
# CMake runs with FETCHCONTENT_FULLY_DISCONNECTED and FETCHCONTENT_SOURCE_DIR_<NAME> for each one,
# and policy CMP0170 set, so a dependency that isn't provided stops the build instead of being
# fetched. The version comes from git on the host (version.sh), passed in the environment:
#
#   eval "$(packages/wsh-wolf/version.sh)"
#   docker build -f packages/wsh-wolf/build.Dockerfile -t wsh-wolf-build packages/wsh-wolf
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/build/wsh-wolf:/out" \
#     -e WSH_WOLF_VERSION -e WSH_WOLF_COMMIT -e WSH_WOLF_EPOCH \
#     wsh-wolf-build /src/packages/wsh-wolf/build.sh /out
#
# (`make wsh-wolf` does this.) `build.sh --check` fetches and checks the sources and stops before
# building (no version needed): the quick test of a bump. The changelog's date is the wsh-pve
# commit's, so dpkg-buildpackage sets SOURCE_DATE_EPOCH from it. JOBS limits the parallel compile
# jobs (default: all CPUs).
set -eu
check_only=
if [ "${1:-}" = --check ]; then
	check_only=1
	OUT=
else
	OUT=${1:?usage: build.sh OUTDIR | build.sh --check}
	: "${WSH_WOLF_VERSION:?set by version.sh}" "${WSH_WOLF_COMMIT:?set by version.sh}" "${WSH_WOLF_EPOCH:?set by version.sh}"
fi
SRC=${SRC:-/src}
PKG="$SRC/packages/wsh-wolf"
die() { echo "build.sh: $*" >&2; exit 1; }
value_of() { sed -n "s/^$1=//p" "$PKG/upstream.env"; }
wolf_url=$(value_of WOLF_URL)
wolf_commit=$(value_of WOLF_COMMIT)
wolf_version=$(value_of WOLF_VERSION)
boost_version=$(value_of BOOST_VERSION)
boost_sha256=$(value_of BOOST_SHA256)
interpipe_url=$(value_of INTERPIPE_URL)
interpipe_commit=$(value_of INTERPIPE_COMMIT)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tree="$work/wsh-wolf-${WSH_WOLF_VERSION:-check}"
mkdir -p "$tree/deps"

# git at one commit, without its history or submodules, then without .git
fetch_git() { # URL COMMIT DIR
	mkdir -p "$3"
	git init -q "$3"
	git -C "$3" fetch -q --depth 1 "$1" "$2" || die "can't fetch $2 from $1"
	git -C "$3" -c advice.detachedHead=false checkout -q FETCH_HEAD
	got=$(git -C "$3" rev-parse HEAD)
	[ "$got" = "$2" ] || die "fetched $got from $1, not the pinned $2"
}
# a tag must still name the pinned commit (an annotated tag through its peeled ^{} line)
check_tag() { # URL TAG COMMIT
	refs=$(git ls-remote "$1" "refs/tags/$2" "refs/tags/$2^{}") || die "can't list the tags of $1"
	got=$(printf '%s\n' "$refs" | awk -v t="refs/tags/$2^{}" '$2 == t { print $1 }')
	[ -n "$got" ] || got=$(printf '%s\n' "$refs" | awk -v t="refs/tags/$2" '$2 == t { print $1 }')
	[ -n "$got" ] || die "$1 has no tag $2"
	[ "$got" = "$3" ] || die "tag $2 of $1 is $got, upstream.env pins $3"
}
fetch_archive() { # URL SHA256 DIR
	curl -fsSL -o "$work/archive" "$1" || die "can't fetch $1"
	echo "$2  $work/archive" | sha256sum -c --quiet || die "$1 isn't the pinned sha256 $2"
	mkdir -p "$3"
	tar -xf "$work/archive" -C "$3" --strip-components=1
	rm "$work/archive"
}

# Wolf, its tag, our patches
echo "build.sh: Wolf $wolf_version at $wolf_commit"
fetch_git "$wolf_url" "$wolf_commit" "$tree/wolf"
check_tag "$wolf_url" "v$wolf_version" "$wolf_commit"
for p in "$PKG"/patches/*.patch; do
	[ -e "$p" ] || continue
	echo "build.sh: applying $(basename "$p")"
	git -C "$tree/wolf" apply "$p"
done
got=$(sed -n 's/^set(BOOST_VERSION \([0-9.]*\))$/\1/p' "$tree/wolf/cmake/BoostLoader.cmake")
[ "$got" = "$boost_version" ] || die "Wolf wants Boost '$got' (cmake/BoostLoader.cmake), upstream.env says $boost_version"

# The dependencies: fetched at their pins, then compared with what the CMake files declare. Wolf's
# files without tests/ (BUILD_TESTING=OFF: Catch2) and cmake/BoostLoader.cmake (Boost is ours, built
# before Wolf); each dependency's top-level CMakeLists.txt and cmake/*.cmake (not its tests,
# benchmarks, tools or vcpkg ports, which Wolf doesn't build).
grep '^DEP_' "$PKG/upstream.env" | sed 's/^DEP_[A-Z0-9_]*=//' > "$work/pins"
while read -r name kind url ref pin <&3; do
	case $kind in
	git)
		echo "build.sh: $name at $pin"
		fetch_git "$url" "$pin" "$tree/deps/$name"
		case $ref in
		-) ;;
		*[!0-9a-f]*) check_tag "$url" "$ref" "$pin" ;;
		*) case $pin in "$ref"*) ;; *) die "$name: GIT_TAG $ref isn't a prefix of the pin $pin" ;; esac ;;
		esac
		echo "$name $url $ref -" >> "$work/expected"
		;;
	url)
		echo "build.sh: $name from $url"
		fetch_archive "$url" "$pin" "$tree/deps/$name"
		echo "$name - - $url" >> "$work/expected"
		;;
	*) die "upstream.env: DEP line for $name has kind '$kind' (git or url)" ;;
	esac
done 3< "$work/pins"
{
	find "$tree/wolf" -path "$tree/wolf/tests" -prune -o -path "$tree/wolf/.git" -prune -o \
		\( -name CMakeLists.txt -o -name '*.cmake' \) ! -path "$tree/wolf/cmake/BoostLoader.cmake" -print
	for d in "$tree"/deps/*; do
		[ ! -f "$d/CMakeLists.txt" ] || echo "$d/CMakeLists.txt"
		find "$d" -maxdepth 2 -path "$d/cmake/*.cmake"
	done
} | sort > "$work/cmake-files"
# shellcheck disable=SC2046 # one argument per file; the paths have no spaces (mktemp, our names)
awk -f "$PKG/fetchcontent-declared.awk" $(cat "$work/cmake-files") | sort -u > "$work/declared"
sort -u "$work/expected" -o "$work/expected"
if ! cmp -s "$work/declared" "$work/expected"; then
	echo "build.sh: the FetchContent declarations differ from upstream.env (name repository tag url;" >&2
	echo "  '<' declared by the CMake files, '>' expected from upstream.env):" >&2
	diff "$work/declared" "$work/expected" | grep '^[<>]' >&2 || true
	exit 1
fi
echo "build.sh: $(wc -l < "$work/declared") FetchContent dependencies, as upstream.env pins them"

echo "build.sh: gst-interpipe at $interpipe_commit"
fetch_git "$interpipe_url" "$interpipe_commit" "$tree/gst-interpipe"
echo "build.sh: Boost $boost_version"
fetch_archive "https://github.com/boostorg/boost/releases/download/boost-$boost_version/boost-$boost_version-cmake.tar.xz" \
	"$boost_sha256" "$tree/boost"
find "$tree" -name .git -prune -exec rm -rf {} +
if [ -n "$check_only" ]; then
	echo "build.sh: --check: every source fetched and as pinned"
	exit 0
fi

# What is built in, for the package's docs (the licences: debian/copyright)
{
	echo "Built into wsh-wolf $WSH_WOLF_VERSION (from wsh-pve commit $WSH_WOLF_COMMIT):"
	echo
	echo "wolf $wolf_url $wolf_commit (v$wolf_version, with packages/wsh-wolf/patches)"
	echo "boost $boost_version https://github.com/boostorg/boost/releases (sha256 $boost_sha256)"
	echo "gst-interpipe $interpipe_url $interpipe_commit"
	while read -r name kind url ref pin; do
		echo "$name $url $pin"
	done < "$work/pins"
} > "$tree/third-party.txt"

cp -r "$PKG/debian" "$tree/"
# The scripts that run Wolf in the container (debian/rules installs them): the package's own and
# those it shares with e2e/streaming (one copy of each in the repository)
mkdir -p "$tree/scripts"
cp "$PKG"/scripts/* "$tree/scripts/"
for f in wolf-config.py wolf-input-bridge wolf-pair; do
	cp "$SRC/e2e/streaming/$f" "$tree/scripts/"
done
# debhelper runs an executable config file: only debian/rules is one
find "$tree/debian" -type f -exec chmod 644 {} +
chmod 755 "$tree/debian/rules"

date=$(date -u -R -d "@$WSH_WOLF_EPOCH")
cat > "$tree/debian/changelog" <<CHANGELOG
wsh-wolf ($WSH_WOLF_VERSION) trixie; urgency=medium

  * Wolf $wolf_version from commit
    $wolf_commit,
    built from wsh-pve commit
    $WSH_WOLF_COMMIT.

 -- WsHosting ENK <debian@wsh.no>  $date
CHANGELOG

# noddebs: no -dbgsym package (nothing publishes it)
DEB_BUILD_OPTIONS=$(echo "${DEB_BUILD_OPTIONS:-} noddebs${JOBS:+ parallel=$JOBS}" | sed 's/^ *//')
export DEB_BUILD_OPTIONS
(cd "$tree" && dpkg-buildpackage --build=binary --no-sign)
arch=$(dpkg-architecture -qDEB_HOST_ARCH)
deb="wsh-wolf_${WSH_WOLF_VERSION}_${arch}.deb"
mkdir -p "$OUT"
cp "$work/$deb" "$OUT/"
echo "built $OUT/$deb"
dpkg-deb --info "$OUT/$deb"
dpkg-deb --contents "$OUT/$deb"
sha256sum "$OUT/$deb"
# Overrides, each with its reason: debian/wsh-wolf.lintian-overrides (in the package)
lintian --info --display-info --fail-on error,warning --profile debian "$OUT/$deb"
