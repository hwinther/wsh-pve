#!/usr/bin/env bash
# Packages the four 3dfx games (e2e/3dfx/{space,racer,keep,cnc}) as release assets in OUTDIR, from
# what `make 3dfx-games` built (BUILDDIR/wsh<game>/{windows,dos,linux}):
#
#   wshgames-REV.zip            the Windows and DOS programs, with READMEs (CR LF)
#   wshgames-linux-REV.tar.gz   the i386 Linux programs, with READMEs
#   wsh-games-REV.iso           the zip's files in the root directory, plus LINUX/
#
# The ISO is ISO 9660 level 1 (8.3 names, for DOS) with Joliet (Windows 9x and later) and Rock Ridge
# (Linux). Every name is checked to be a unique 8.3 one, and the ISO's three listings and the files
# in it against the tree it was made from. Needs zip and genisoimage (isoinfo).
#
#   e2e/3dfx/games/package.sh REV COMMIT BUILDDIR OUTDIR
#
# REV is the short qemu-3dfx commit, as in the names of the release's other assets; COMMIT is the
# wsh-pve commit, for the README. `make 3dfx-games-package` runs this in a Debian container.
# Copyright 2026 WsHosting ENK, GPL-3.
set -euo pipefail

[ $# -eq 4 ] || { sed -n '2,/^set -euo/{/^set -euo/d;s/^# \{0,1\}//;p}' "$0" >&2; exit 2; }
rev=$1
commit=$2
build=$3
mkdir -p "$4"
out=$(cd "$4" && pwd)
here=$(cd "$(dirname "$0")" && pwd)
fail() { echo "package.sh: FAIL $*" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

zipname=wshgames-$rev
tarname=wshgames-linux-$rev
isoname=wsh-games-$rev
tree=$work/$zipname
ltree=$work/$tarname
iso=$out/$isoname.iso
mkdir -p "$tree" "$ltree"
rm -f "$out/$zipname.zip" "$out/$tarname.tar.gz" "$iso"

sed -e "s/@REV@/$rev/g" -e "s/@COMMIT@/$commit/g" "$here/README.txt" > "$ltree/README.txt"
sed 's/$/\r/' "$ltree/README.txt" > "$tree/README.TXT"
for game in space racer keep cnc; do
	name=wsh$game
	upper=${name^^}
	for f in "windows/$upper.EXE" "dos/$upper.EXE" "linux/$name"; do
		[ -s "$build/$name/$f" ] || fail "missing game artifact: $build/$name/$f"
	done
	mkdir -p "$tree/$upper/DOS"
	install -m 644 "$build/$name/windows/$upper.EXE" "$tree/$upper/$upper.EXE"
	install -m 644 "$build/$name/dos/$upper.EXE" "$tree/$upper/DOS/$upper.EXE"
	sed 's/$/\r/' "$here/../$game/README.txt" > "$tree/$upper/README.TXT"
	install -m 755 "$build/$name/linux/$name" "$ltree/$name"
	cp "$here/../$game/README.txt" "$ltree/$name.txt"
done

(cd "$work" && zip -q -X -r "$out/$zipname.zip" "$zipname")
tar -C "$work" --owner=0 --group=0 -czf "$out/$tarname.tar.gz" "$tarname"

# The CD: the zip's tree, and the Linux programs in LINUX (their READMEs are the ones of the games)
cd_root=$work/cd
cp -r "$tree" "$cd_root"
mkdir "$cd_root/LINUX"
for game in space racer keep cnc; do
	install -m 755 "$ltree/wsh$game" "$cd_root/LINUX/wsh$game"
done
(cd "$cd_root" && find . -type f | sed 's|^\.||' | LC_ALL=C sort) > "$work/names"
bad=$(find "$cd_root" -mindepth 1 -printf '%f\n' | grep -vE '^[A-Za-z0-9_]{1,8}(\.[A-Za-z0-9_]{1,3})?$' || true)
[ -z "$bad" ] || fail "not 8.3 names: $bad"
dup=$(tr '[:lower:]' '[:upper:]' < "$work/names" | LC_ALL=C sort | uniq -d)
[ -z "$dup" ] || fail "names that differ only in case: $dup"

genisoimage -quiet -iso-level 1 -input-charset utf-8 -J -r -V WSHGAMES -o "$iso" "$cd_root"

# isoinfo without -R or -J reads the plain ISO 9660 names (upper case, with a ;1 version, and a dot
# after a name without an extension), as DOS does
isoinfo -i "$iso" -f > "$work/plain"
isoinfo -J -i "$iso" -f > "$work/joliet"
isoinfo -R -i "$iso" -f > "$work/rockridge"
isoinfo -d -i "$iso" > "$work/pvd"
grep -q '^Volume id: WSHGAMES$' "$work/pvd" || fail "wrong volume id in $iso"
grep -q '^Joliet with UCS level' "$work/pvd" || fail "no Joliet in $iso"
grep -q '^Rock Ridge signatures version' "$work/pvd" || fail "no Rock Ridge in $iso"
while read -r f; do
	plain=$(echo "$f" | tr '[:lower:]' '[:upper:]')
	case ${f##*/} in *.*) ;; *) plain=$plain. ;; esac
	grep -qxF "$plain;1" "$work/plain" || fail "$plain;1 isn't in the ISO 9660 tree"
	grep -qxF "$f" "$work/joliet" || fail "$f isn't in the Joliet tree"
	grep -qxF "$f" "$work/rockridge" || fail "$f isn't in the Rock Ridge tree"
	isoinfo -i "$iso" -x "$plain;1" | cmp - "$cd_root$f" || fail "$f on the ISO differs"
	isoinfo -J -i "$iso" -x "$f" | cmp - "$cd_root$f" || fail "$f on the ISO differs (Joliet)"
done < "$work/names"

echo "package.sh: ok $zipname.zip, $tarname.tar.gz and $isoname.iso ($(wc -l < "$work/names") files on the ISO)"
