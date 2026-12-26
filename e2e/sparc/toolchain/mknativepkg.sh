#!/bin/sh
# The native GCC of `PREFIX=/usr/local/gcc-VER build.sh native VER XTC NAME` as an SVR4 package for the
# wsh-sol-apps CD (README.md, "Packages for the CD"). Runs in the build container, after the build.
# usage: T=sparc-sun-solaris2.7 mknativepkg.sh VER XTC NAME PKG OUT
#   e.g. T=sparc-sun-solaris2.7 mknativepkg.sh 7.5.0 x75s7 gcc-7.5.0-sol7 WSHg75s7 /w/pkgs/gcc-7.5.0-sol7-sparc-wsh
# Debug information, libtool's .la files and the plugin headers are left out, include-fixed is an empty
# directory (mkheaders fills it on the target and replaces what is there: files in the package would
# fail pkgchk afterwards), and mkheaders runs with /bin/ksh (Solaris 2.6 and 7 have no /bin/bash).
set -eu
V=$1; XTC=$2; N=$3; PKG=$4; OUT=$5
HERE=$(cd "$(dirname "$0")" && pwd)
W=${W:-/w}; SRC=$W/src; ST=$W/stage/$N; D=gcc-$V; P=$ST/$D; STRIP=$W/tc/$XTC/bin/$T-strip
rm -rf $ST; mkdir -p $ST $(dirname $OUT)
cp -a $W/tc/$N-destdir/usr/local/$D $ST/
find $P/lib/gcc/$T/$V/include-fixed -mindepth 1 -delete
rm -rf $P/share/info $P/lib/gcc/$T/$V/plugin $P/libexec/gcc/$T/$V/plugin
find $P -name '*.la' -exec rm -f {} +
M=$P/libexec/gcc/$T/$V/install-tools/mkheaders
sed s,/bin/bash,/bin/ksh, $M > $M.new; cat $M.new > $M; rm $M.new
grep -q /bin/ksh $M && ! grep -q /bin/bash $M
# (each hard-linked file once: strip replaces the file and would undo the links)
find $P -type f -links +1 -printf '%i %p\n' | sort | awk '$1 == i {print f, $2} $1 != i {i = $1; f = $2}' | while read f l; do
  ln -sf "$(realpath --relative-to="$(dirname $l)" $f)" $l
done
find $P -type f | while read f; do
  case $(head -c 8 $f | tr -d '\0') in
  *ELF*) case $f in *.o) $STRIP --strip-debug $f ;; *.so.*) $STRIP --strip-unneeded $f ;; *) $STRIP $f ;; esac ;;
  '!<arch>'*) $STRIP --strip-debug $f ;;
  esac
done
mkdir -p $P/share/doc/gcc-$V
tar xf $SRC/gcc-$V.tar.xz -C $ST gcc-$V/COPYING3 gcc-$V/COPYING3.LIB gcc-$V/COPYING.RUNTIME --transform "s,^gcc-$V/,$D/share/doc/gcc-$V/,"
cp $HERE/gcc-$V-solaris.patch $HERE/build.sh $P/share/doc/gcc-$V/
find $ST -type d -exec chmod 755 {} +; find $P -type f -exec chmod u+w,go-w {} +
python3 $HERE/mkpkg.py --pkg $PKG --name "GCC $V (C, C++) and binutils 2.29.1 for SunOS 5.${T##*2.}" --version $V $ST $OUT
du -sk $P
