#!/bin/bash
# Publish the Debian changelog of every package in the apt repository and point apt at them.
#
# Runs in the repo container (repo.Dockerfile) after reprepro has exported the repository, from
# its base directory (/opt/repo). `apt-get changelog` (and so the Changelog button of the PVE
# updates view, which runs `apt-get changelog -qq -- <pkg>=<version>`) builds the changelog URL
# from the `Changelogs:` field of the Release file, replacing @CHANGEPATH@ with
# <component>/<prefix>/<source>/<source>_<source version without epoch>, where <prefix> is the
# first four letters of a source starting with "lib" and the first letter otherwise. Without the
# field apt reports "Changelog unavailable" for every package that isn't from Debian or Ubuntu.
#
# 1. Writes changelogs/@CHANGEPATH@_changelog (plain text) from usr/share/doc/<pkg>/changelog.Debian.gz
#    (or changelog.gz for native packages) of the debs in pool/. Binary packages from one source
#    share the file; the first deb of the source that has a changelog provides it.
# 2. Adds `Changelogs: <repo URL>/changelogs/@CHANGEPATH@_changelog` to dists/*/Release. reprepro
#    (5.3.2 in trixie) can't write that field, so the Release file is changed after the export and
#    InRelease and Release.gpg are signed again with the distribution's SignWith key. The Release
#    file doesn't list itself, so its checksums stay valid.
#
# The repo URL is REPO_URL, by default the URIs of conf/wsh-pve.sources (the sources file clients
# install). The passphrase of the signing key comes from SIGNING_PASSWORD, like for reprepro.exp;
# without it gpg has to find the key unprotected or the passphrase cached in the agent.
set -euo pipefail

base=${1:-.}
cd "$base"

repo_url=${REPO_URL:-}
if [ -z "$repo_url" ]; then
	repo_url=$(awk '/^URIs:/ { print $2; exit }' conf/wsh-pve.sources)
fi
repo_url=${repo_url%/}
if [ -z "$repo_url" ]; then
	echo "ERROR: no repository URL (set REPO_URL or URIs in conf/wsh-pve.sources)" >&2
	exit 1
fi
changelogs_field="Changelogs: $repo_url/changelogs/@CHANGEPATH@_changelog"

# --- 1. Changelog files -------------------------------------------------------------------------

rm -rf changelogs
mkdir -p changelogs
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

declare -A done_sources=() wanted_sources=()
while IFS= read -r -d '' deb; do
	# pool/<component>/<prefix>/<source>/<file>.deb
	component=${deb#pool/}
	component=${component%%/*}
	pkg=$(dpkg-deb -f "$deb" Package)
	version=$(dpkg-deb -f "$deb" Version)
	source_field=$(dpkg-deb -f "$deb" Source)
	source=${source_field%% *}
	source=${source:-$pkg}
	source_version=$version
	if [[ $source_field == *"("*")"* ]]; then
		source_version=${source_field#*(}
		source_version=${source_version%)*}
	fi
	source_version=${source_version#*:}
	if [[ $source == lib* ]]; then
		prefix=${source:0:4}
	else
		prefix=${source:0:1}
	fi
	path="$component/$prefix/$source/${source}_${source_version}"
	wanted_sources[$path]=1
	[ -z "${done_sources[$path]:-}" ] || continue

	rm -rf "$tmp/x"
	mkdir -p "$tmp/x"
	dpkg-deb --fsys-tarfile "$deb" | tar -x -C "$tmp/x" --wildcards \
		"./usr/share/doc/$pkg/changelog.Debian.gz" "./usr/share/doc/$pkg/changelog.gz" 2> /dev/null || true
	for name in changelog.Debian.gz changelog.gz; do
		file="$tmp/x/usr/share/doc/$pkg/$name"
		if [ -f "$file" ] && [ ! -L "$file" ]; then
			mkdir -p "changelogs/${path%/*}"
			zcat "$file" > "changelogs/${path}_changelog"
			done_sources[$path]=1
			echo "changelog: $deb -> changelogs/${path}_changelog"
			break
		fi
	done
done < <(find pool -name '*.deb' -print0 2> /dev/null | sort -z)

for path in "${!wanted_sources[@]}"; do
	[ -n "${done_sources[$path]:-}" ] || echo "WARNING: no deb of $path has a changelog" >&2
done

# --- 2. Changelogs field and signatures ---------------------------------------------------------

for release in dists/*/Release; do
	[ -f "$release" ] || continue
	dist=$(dirname "$release")
	codename=$(awk '/^Codename:/ { print $2; exit }' "$release")

	# Header fields end at the first checksum list; put the field right before it.
	awk -v field="$changelogs_field" '
		/^Changelogs:/ { next }
		!added && /^(MD5Sum|SHA1|SHA256|SHA512):/ { print field; added = 1 }
		{ print }
		END { if (!added) print field }
	' "$release" > "$release.new"
	mv "$release.new" "$release"
	echo "$release: $changelogs_field"

	# SignWith of this codename in conf/distributions (stanzas are separated by empty lines).
	key=$(awk -v c="$codename" '
		/^$/ { cn = ""; sw = ""; next }
		/^Codename:/ { cn = $2 }
		/^SignWith:/ { sw = $2 }
		cn == c && sw != "" { print sw; exit }
	' conf/distributions)
	if [ -z "$key" ]; then
		echo "WARNING: no SignWith for $codename: $release stays unsigned" >&2
		rm -f "$dist/InRelease" "$dist/Release.gpg"
		continue
	fi

	gpg_sign() {
		if [ -n "${SIGNING_PASSWORD:-}" ]; then
			printf '%s\n' "$SIGNING_PASSWORD" | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 \
				--local-user "$key" "$@"
		else
			gpg --batch --yes --local-user "$key" "$@"
		fi
	}
	gpg_sign --clearsign --output "$dist/InRelease.new" "$release"
	gpg_sign --armor --detach-sign --output "$dist/Release.gpg.new" "$release"
	mv "$dist/InRelease.new" "$dist/InRelease"
	mv "$dist/Release.gpg.new" "$dist/Release.gpg"

	gpg --batch --verify "$dist/InRelease" 2> /dev/null
	gpg --batch --verify "$dist/Release.gpg" "$release" 2> /dev/null
	echo "$dist: InRelease and Release.gpg signed again with $key"
done
