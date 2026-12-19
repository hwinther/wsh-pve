#!/bin/sh
# usage: guest.sh NAME DISK "TC..." [extra lab --var ...]: boot a copy of a sun4m Solaris DISK with the test CD
# (iso/gcctest.iso, mounted by vold at /cdrom/cdrom0) and run each toolchain's tests.
G=${G:-/mnt/runs/gcc}; N=$1; D=$2; TCS=$3; shift 3
rm -rf $G/runs/$N; mkdir -p $G/runs/$N $G/guest
cp --sparse=always $D $G/guest/$N.raw
C=""; E=""
NL='
'
for TC in $TCS; do
  C="$C/cdrom/cdrom0/$TC/hello$NL/cdrom/cdrom0/$TC/cxx11-dyn$NL/cdrom/cdrom0/$TC/cxx11-static$NL"
  E="${E}hello C sqrt2=1.414214${NL}RESULT PASS${NL}RESULT PASS${NL}"
  if [ -f $G/tests/out/$TC/cxx17-dyn ]; then  # GCC 7 and later
    C="$C/cdrom/cdrom0/$TC/cxx17-dyn$NL/cdrom/cdrom0/$TC/cxx17-static$NL"
    E="${E}RESULT PASS${NL}RESULT PASS${NL}"
  fi
done
C=${C%?}; E=${E%?}
docker run --rm --name gcc-guest-$N --cpus 2 --memory 1536m -v $G:$G -v /mnt/os/iso:/mnt/os/iso:ro ${LAB:-wsh-sparc-lab} \
  run scenarios/solaris-boot-disk.py --out $G/runs/$N --no-ocr \
  --var DISK=$G/guest/$N.raw --var ISO=$G/iso/gcctest.iso --var ROOT_PASSWORD=wshlab \
  --var COMMANDS="uname -a; sleep 5; ls /cdrom/cdrom0" \
  --var MORE_COMMANDS="$C" --var MORE_EXPECT="$E" "$@" > $G/runs/$N.log 2>&1
echo "rc=$?"
python3 -c "import json,sys;r=json.load(open(sys.argv[1]));print(r.get('status'),r.get('code'))" $G/runs/$N/result.json
rm -f $G/guest/$N.raw
