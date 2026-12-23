#!/bin/sh
# usage: guest64.sh NAME DISK "TC..." [extra lab --var ...]: boot a copy of a sun4u Solaris DISK with the
# test CD (iso/gcctest.iso, vold mounts it at /cdrom/cdrom0) and run each toolchain's tests.
G=${G:-/mnt/runs/gcc}; N=$1; D=$2; TCS=$3; shift 3
# Wait for vold to mount the CD and link /cdrom/cdrom0 (up to 2 min; it can be slow), else mount it by
# hand: on Solaris 7 on sun4u vold sometimes never mounts it (secondary IDE master, c0t2d0)
CDMOUNT='for i in 1 2 3 4 5 6 7 8 9 10 11 12; do [ -d /cdrom/cdrom0 ] || sleep 10; done; [ -d /cdrom/cdrom0 ] || { mkdir -p /cdrom/cdrom0; mount -F hsfs -o ro /dev/dsk/c0t2d0s0 /cdrom/cdrom0; }'
rm -rf $G/runs/$N; mkdir -p $G/runs/$N $G/guest
cp --sparse=always $D $G/guest/$N.raw
FIRST=${TCS%% *}; C="uname -a ;; $CDMOUNT ;; ls /cdrom/cdrom0"; E="sun4u ;; ;; $FIRST"
for TC in $TCS; do
  C="$C ;; /cdrom/cdrom0/$TC/hello ;; /cdrom/cdrom0/$TC/cxx11-dyn ;; /cdrom/cdrom0/$TC/cxx11-static"
  E="$E ;; hello C sqrt2=1.414214 ;; RESULT PASS ;; RESULT PASS"
  if [ -f $G/tests/out/$TC/cxx17-dyn ]; then  # GCC 7 and later
    C="$C ;; /cdrom/cdrom0/$TC/cxx17-dyn ;; /cdrom/cdrom0/$TC/cxx17-static"; E="$E ;; RESULT PASS ;; RESULT PASS"
  fi
done
docker run --rm --name gcc-guest-$N --cpus 2 --memory 2g -v $G:$G -v /mnt/os/iso:/mnt/os/iso:ro ${LAB:-wsh-sparc-lab} \
  run scenarios/sparc64-boot-disk.py --out $G/runs/$N --no-ocr \
  --var DISK=$G/guest/$N.raw --var ISO=$G/iso/gcctest.iso --var GUEST=solaris --var PASSWORD=wshlab \
  --var MEM=1024 --var TIMEOUT=2400 --var COMMANDS="$C" --var CHECK="$E" "$@" > $G/runs/$N.log 2>&1
echo "rc=$?"
python3 -c "import json,sys;r=json.load(open(sys.argv[1]));print(r.get('status'),r.get('code'))" $G/runs/$N/result.json
rm -f $G/guest/$N.raw
