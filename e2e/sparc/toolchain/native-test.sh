#!/bin/sh
# usage: native-test.sh NAME DISK NATIVE [extra lab --var ...]: a CD with the native toolchain
# (tc/NATIVE-destdir/opt/NATIVE), the sysroot (the lab disks have no headers) and the test sources;
# on a sun4u Solaris 9 guest, compile and run them with the native GCC from the CD.
G=${G:-/mnt/runs/gcc}; N=$1; D=$2; NT=$3; shift 3
HERE=$(cd "$(dirname "$0")" && pwd)
rm -rf $G/iso/nroot; mkdir -p $G/iso/nroot
cp -a $G/tc/$NT-destdir/opt/$NT $G/iso/nroot/
cp -a $G/sysroot $G/iso/nroot/sysroot
cp $HERE/tests/hello.c $HERE/tests/cxx11.cc $G/iso/nroot/
docker run --rm --entrypoint genisoimage -v $G:/w wsh-sparc-lab:fpuweekly -quiet -R -V GCCNATIVE -o /w/iso/native.iso /w/iso/nroot
rm -rf $G/iso/nroot $G/runs/$N; mkdir -p $G/runs/$N $G/guest
cp --sparse=always $D $G/guest/$N.raw
# the tty takes 256 characters a line: short names, set in the guest's shell first
CMDS="uname -a ;; C=/cdrom/cdrom0; S=\$C/sysroot; B=\$C/$NT/bin; L=\$C/$NT/lib; sleep 10; \$B/gcc -v 2>&1 | tail -1"
CMDS="$CMDS ;; cd /tmp; time \$B/gcc --sysroot=\$S -O2 -o h \$C/hello.c -lm && ./h"
CMDS="$CMDS ;; time \$B/g++ --sysroot=\$S -std=c++11 -O2 -pthreads -o c \$C/cxx11.cc -latomic -Wl,-R\$L -Wl,-rpath-link,\$S/lib:\$S/usr/lib && ./c"
CHECK="sun4u ;; gcc version 5.5.0 ;; hello C sqrt2=1.414214 ;; RESULT PASS"
docker run --rm --name gcc-guest-$N --cpus 2 --memory 2g -v $G:$G wsh-sparc-lab:fpuweekly \
  run scenarios/sparc64-boot-disk.py --out $G/runs/$N --no-ocr \
  --var DISK=$G/guest/$N.raw --var ISO=$G/iso/native.iso --var GUEST=solaris --var PASSWORD=wshlab \
  --var MEM=1024 --var TIMEOUT=2400 --var COMMANDS="$CMDS" --var CHECK="$CHECK" "$@" > $G/runs/$N.log 2>&1
echo "rc=$?"
python3 -c "import json,sys;r=json.load(open(sys.argv[1]));print(r.get('status'),r.get('code'))" $G/runs/$N/result.json
rm -f $G/guest/$N.raw $G/iso/native.iso
