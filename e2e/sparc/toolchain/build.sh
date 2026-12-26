#!/bin/sh
# Cross toolchain for sparc-sun-solaris2.9, 2.8, 2.7 or 2.6 (V8), built in a Debian container with /w =
# the work directory (src/ with the verified GNU tarballs, sysroot/ from mksysroot.sh; build/ and tc/
# are made). T=sparc-sun-solaris2.8 S=/w/sysroot-sol8 selects Solaris 8 (2.7 and sysroot-sol7, 2.6 and
# sysroot-sol26 the older ones). See README.md.
# usage: build.sh binutils NAME | gcc VER NAME [extra configure args] | native VER CROSS_NAME NAME [extra]
set -eu
T=${T:-sparc-sun-solaris2.9}
HERE=$(cd "$(dirname "$0")" && pwd)
W=${W:-/w}; S=${S:-$W/sysroot}; SRC=$W/src; B=$W/build
export MAKEINFO=true
HCFLAGS="-O2 -g0 -std=gnu11 -fcommon -Wno-implicit-function-declaration -Wno-int-conversion -Wno-incompatible-pointer-types -Wno-implicit-int -Wno-return-mismatch"
HCXXFLAGS="-O2 -g0 -std=gnu++98 -fpermissive -Wno-narrowing"
JOBS=${JOBS:-6}
# GNU ld moves .ctors into .init_array, and the runtime linker of Solaris 2.6 to 8 ignores
# DT_INIT_ARRAY (Solaris 9 runs it): static constructors (C++ globals, libstdc++'s own) would never
# run. Keep them in .ctors, which crtbegin.o and crtend.o run from .init on every release.
case $T in *-solaris2.[678]) BUX=--disable-initfini-array ;; *) BUX= ;; esac
case "$1" in
binutils)
  P=$W/tc/$2
  mkdir -p $B && cd $B && rm -rf binutils-2.29.1 bu && tar xf $SRC/binutils-2.29.1.tar.xz && mkdir bu && cd bu
  CFLAGS="$HCFLAGS" CXXFLAGS="$HCXXFLAGS" ../binutils-2.29.1/configure --target=$T --prefix=$P \
    --with-sysroot=$S --disable-nls --disable-werror --disable-gdb --disable-sim $BUX > ../bu.configure.log 2>&1
  make -j$JOBS > ../bu.make.log 2>&1 && make install > ../bu.install.log 2>&1 || exit 1
  ;;
gcc)
  V=$2; P=$W/tc/$3; EXTRA=${4:-}
  cd $B && rm -rf gcc-$V g$V && tar xf $(ls $SRC/gcc-$V.tar.* | grep -v -e "\.sig$" -e "\.asc$") && cd gcc-$V
  for d in gmp-6.1.2 mpfr-3.1.6 mpc-1.0.3; do tar xf $(ls $SRC/$d.tar.* | grep -v -e "\.sig$" -e "\.asc$"); ln -s $d ${d%%-*}; done
  for p in $HERE/gcc-$V-solaris*.patch; do if [ -f $p ]; then patch -p1 < $p; fi; done
  mkdir ../g$V && cd ../g$V
  CFLAGS="$HCFLAGS" CXXFLAGS="$HCXXFLAGS" CFLAGS_FOR_TARGET="-O2 -g" CXXFLAGS_FOR_TARGET="-O2 -g" \
  ../gcc-$V/configure --target=$T --prefix=$P --with-sysroot=$S \
    --with-gnu-as --with-gnu-ld --with-as=$P/bin/$T-as --with-ld=$P/bin/$T-ld \
    --with-cpu=v8 --disable-multilib --enable-languages=c,c++ --disable-nls \
    --enable-threads=posix --enable-shared --disable-libsanitizer --disable-libgomp \
    --disable-libquadmath --disable-libssp --disable-libitm --disable-libcilkrts --enable-libstdcxx-threads $EXTRA > ../g$V.configure.log 2>&1
  make -j$JOBS > ../g$V.make.log 2>&1 && make install > ../g$V.install.log 2>&1 || exit 1
  ;;
esac
[ "$1" = native ] || { echo "DONE $*"; exit 0; }
# Canadian cross: binutils + GCC that run on Solaris (host = target = $T), built
# with the cross toolchain in /w/tc/$XTC; relocatable (no sysroot, found relative to bin/).
# usage: build.sh native VER XTC NAME [extra configure args, e.g. --disable-tls for Solaris 2.6 to 8]
# PREFIX: where it is to be installed (default /opt/NAME); the files are in tc/NAME-destdir/PREFIX.
if [ "$1" = native ]; then
  V=$2; XTC=$3; P=${PREFIX:-/opt/$4}; D=$W/tc/$4-destdir; EXTRA=${5:-}
  export PATH=$W/tc/$XTC/bin:$PATH
  rm -rf $D; mkdir -p $D
  cd $B && rm -rf nbu && mkdir nbu && cd nbu
  CFLAGS="-O2" CXXFLAGS="-O2" ../binutils-2.29.1/configure --build=x86_64-pc-linux-gnu --host=$T --target=$T \
    --prefix=$P --disable-nls --disable-werror --disable-gdb --disable-sim $BUX > ../nbu.configure.log 2>&1
  make -j$JOBS > ../nbu.make.log 2>&1 && make install DESTDIR=$D > ../nbu.install.log 2>&1 || exit 1
  cd $B && rm -rf n$V && mkdir n$V && cd n$V
  CFLAGS="-O2" CXXFLAGS="-O2" CFLAGS_FOR_BUILD="$HCFLAGS" CXXFLAGS_FOR_BUILD="$HCXXFLAGS" \
  ../gcc-$V/configure --build=x86_64-pc-linux-gnu --host=$T --target=$T --prefix=$P --with-build-sysroot=$S \
    --with-gnu-as --with-gnu-ld --with-cpu=v8 --disable-multilib --enable-languages=c,c++ --disable-nls \
    --enable-threads=posix --enable-shared --disable-libsanitizer --disable-libgomp \
    --disable-libquadmath --disable-libssp --disable-libitm --disable-libcilkrts --enable-libstdcxx-threads $EXTRA > ../n$V.configure.log 2>&1
  make -j$JOBS > ../n$V.make.log 2>&1 && make install DESTDIR=$D > ../n$V.install.log 2>&1 || exit 1
  echo "DONE native"
fi
