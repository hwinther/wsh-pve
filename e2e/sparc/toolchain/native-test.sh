#!/bin/sh
# usage: native-test.sh NAME DISK NATIVE [extra lab --var ...]: a CD with the native toolchain
# (tc/NATIVE-destdir/opt/NATIVE, include-fixed emptied as for a CD for others), the sysroot (the lab
# disks have no headers) and the test sources. On a sun4u Solaris 9 guest: copy the toolchain to
# /var/tmp, put the sysroot's headers in /usr/include, run mkheaders to make include-fixed from them,
# then compile and run the tests with the native GCC. T (sparc-sun-solaris2.9), SYSROOT ($G/sysroot)
# and V (the GCC version; default: NATIVE without "gcc-") select another release, e.g.
# T=sparc-sun-solaris2.7 SYSROOT=$G/sysroot-sol7 V=7.5.0 for Solaris 7.
# Without /bin/bash (Solaris 2.6 and 7), mkheaders runs fixinc.sh with /bin/ksh. DEST (/var/tmp) is where
# the toolchain is copied; the Solaris 2.6 and 7 disks need /export/home (their root slice is small).
G=${G:-/mnt/runs/gcc}; N=$1; D=$2; NT=$3; shift 3
# Wait for vold to mount the CD and link /cdrom/cdrom0 (up to 2 min; it can be slow), else mount it by
# hand: on Solaris 7 on sun4u vold sometimes never mounts it (secondary IDE master, c0t2d0)
CDMOUNT='for i in 1 2 3 4 5 6 7 8 9 10 11 12; do [ -d /cdrom/cdrom0 ] || sleep 10; done; [ -d /cdrom/cdrom0 ] || { mkdir -p /cdrom/cdrom0; mount -F hsfs -o ro /dev/dsk/c0t2d0s0 /cdrom/cdrom0; }'
HERE=$(cd "$(dirname "$0")" && pwd)
V=${V:-${NT#gcc-}}; T=${T:-sparc-sun-solaris2.9}; SYSROOT=${SYSROOT:-$G/sysroot}; DEST=${DEST:-/var/tmp}
rm -rf $G/iso/nroot; mkdir -p $G/iso/nroot
cp -a $G/tc/$NT-destdir/opt/$NT $G/iso/nroot/
sh $HERE/strip-fixed.sh $G/iso/nroot/$NT $T $V
cp -a $SYSROOT $G/iso/nroot/sysroot
cp $HERE/tests/hello.c $HERE/tests/cxx11.cc $HERE/tests/cxx17.cc $G/iso/nroot/
docker run --rm --entrypoint genisoimage -v $G:/w ${LAB:-wsh-sparc-lab} -quiet -R -V GCCNATIVE -o /w/iso/native.iso /w/iso/nroot
rm -rf $G/iso/nroot $G/runs/$N; mkdir -p $G/runs/$N $G/guest
cp --sparse=always $D $G/guest/$N.raw
# the tty takes 256 characters a line: short names, set in the guest's shell first
CMDS="uname -a ;; $CDMOUNT ;; ls /cdrom/cdrom0"
CMDS="$CMDS ;; C=/cdrom/cdrom0; S=\$C/sysroot; P=$DEST/$NT; B=\$P/bin; L=\$P/lib; cp -rp \$C/$NT $DEST && \$B/gcc -v 2>&1 | tail -1"
CMDS="$CMDS ;; I=\$P/lib/gcc/$T/$V/include-fixed; ls \$I | wc -l; (cd \$S/usr && tar cf - include) | (cd /usr && tar xf -); ls /usr/include/stdio.h"
CMDS="$CMDS ;; M=\$P/libexec/gcc/$T/$V/install-tools/mkheaders; [ -x /bin/bash ] || { sed s,/bin/bash,/bin/ksh, \$M >/tmp/mkh; M='sh /tmp/mkh'; }"
CMDS="$CMDS ;; time \$M \$P; ls \$I | wc -l; ls \$I/pthread.h"
CMDS="$CMDS ;; cd /tmp; time \$B/gcc --sysroot=\$S -O2 -o h \$C/hello.c -lm && ./h"
CMDS="$CMDS ;; time \$B/g++ --sysroot=\$S -std=c++11 -O2 -pthreads -o c \$C/cxx11.cc -latomic -Wl,-R\$L -Wl,-rpath-link,\$S/lib:\$S/usr/lib && ./c"
CHECK="sun4u ;; ;; $NT ;; gcc version $V ;; stdio.h ;; ;; pthread.h ;; hello C sqrt2=1.414214 ;; RESULT PASS"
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
