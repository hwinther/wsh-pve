#!/bin/sh
# usage: native-test.sh NAME DISK NATIVE [extra lab --var ...]: a CD with the native toolchain
# (tc/NATIVE-destdir/opt/NATIVE, include-fixed emptied as for a CD for others), the sysroot (the lab
# disks have no headers) and the test sources. On a sun4u Solaris 9 guest: copy the toolchain to
# /var/tmp, put the sysroot's headers in /usr/include, run mkheaders to make include-fixed from them,
# then compile and run the tests with the native GCC.
G=${G:-/mnt/runs/gcc}; N=$1; D=$2; NT=$3; shift 3
HERE=$(cd "$(dirname "$0")" && pwd)
V=${NT#gcc-}; T=sparc-sun-solaris2.9
rm -rf $G/iso/nroot; mkdir -p $G/iso/nroot
cp -a $G/tc/$NT-destdir/opt/$NT $G/iso/nroot/
sh $HERE/strip-fixed.sh $G/iso/nroot/$NT $T $V
cp -a $G/sysroot $G/iso/nroot/sysroot
cp $HERE/tests/hello.c $HERE/tests/cxx11.cc $HERE/tests/cxx17.cc $G/iso/nroot/
docker run --rm --entrypoint genisoimage -v $G:/w ${LAB:-wsh-sparc-lab} -quiet -R -V GCCNATIVE -o /w/iso/native.iso /w/iso/nroot
rm -rf $G/iso/nroot $G/runs/$N; mkdir -p $G/runs/$N $G/guest
cp --sparse=always $D $G/guest/$N.raw
# the tty takes 256 characters a line: short names, set in the guest's shell first
CMDS="uname -a ;; C=/cdrom/cdrom0; S=\$C/sysroot; P=/var/tmp/$NT; B=\$P/bin; L=\$P/lib; sleep 10; cp -rp \$C/$NT /var/tmp && \$B/gcc -v 2>&1 | tail -1"
CMDS="$CMDS ;; I=\$P/lib/gcc/$T/$V/include-fixed; ls \$I | wc -l; (cd \$S/usr && tar cf - include) | (cd /usr && tar xf -); ls -l /bin/bash"
CMDS="$CMDS ;; time \$P/libexec/gcc/$T/$V/install-tools/mkheaders \$P; ls \$I | wc -l; ls \$I/pthread.h"
CMDS="$CMDS ;; cd /tmp; time \$B/gcc --sysroot=\$S -O2 -o h \$C/hello.c -lm && ./h"
CMDS="$CMDS ;; time \$B/g++ --sysroot=\$S -std=c++11 -O2 -pthreads -o c \$C/cxx11.cc -latomic -Wl,-R\$L -Wl,-rpath-link,\$S/lib:\$S/usr/lib && ./c"
CHECK="sun4u ;; gcc version $V ;; /bin/bash ;; pthread.h ;; hello C sqrt2=1.414214 ;; RESULT PASS"
if [ "${V%%.*}" -ge 7 ]; then
  CMDS="$CMDS ;; time \$B/g++ --sysroot=\$S -std=c++17 -O2 -pthreads -o d \$C/cxx17.cc -latomic -Wl,-R\$L -Wl,-rpath-link,\$S/lib:\$S/usr/lib && ./d"
  CHECK="$CHECK ;; RESULT PASS"
fi
docker run --rm --name gcc-guest-$N --cpus 2 --memory 2g -v $G:$G ${LAB:-wsh-sparc-lab} \
  run scenarios/sparc64-boot-disk.py --out $G/runs/$N --no-ocr \
  --var DISK=$G/guest/$N.raw --var ISO=$G/iso/native.iso --var GUEST=solaris --var PASSWORD=wshlab \
  --var MEM=1024 --var TIMEOUT=3600 --var COMMANDS="$CMDS" --var CHECK="$CHECK" "$@" > $G/runs/$N.log 2>&1
echo "rc=$?"
python3 -c "import json,sys;r=json.load(open(sys.argv[1]));print(r.get('status'),r.get('code'))" $G/runs/$N/result.json
rm -f $G/guest/$N.raw $G/iso/native.iso
