#!/bin/sh
# Build the smoke tests (tests/) with toolchain tc/$1 into $W/tests/out/$1: C, and C++11 with
# libstdc++/libgcc_s/libatomic shared (rpath to the CD and $ORIGIN/lib, copied to lib/) and static;
# with GCC 7 or later also C++17 (cxx17.cc: <future>, exception_ptr, optional, variant ...) the same two ways.
set -u
HERE=$(cd "$(dirname "$0")" && pwd); W=${W:-/w}
TC=$1; T=${T:-sparc-sun-solaris2.9}; P=$W/tc/$TC/bin/$T-; O=$W/tests/out/$TC; mkdir -p $O; cd $HERE/tests
RP=/cdrom/cdrom0/$TC/lib
${P}gcc -O2 -o $O/hello hello.c -lm && echo "hello ok"
${P}g++ -std=c++11 -O2 -pthreads -o $O/cxx11-dyn cxx11.cc -latomic -Wl,-rpath,$RP -Wl,-rpath,\$ORIGIN/lib && echo "cxx11-dyn ok"
${P}g++ -std=c++11 -O2 -pthreads -static-libstdc++ -static-libgcc -o $O/cxx11-static cxx11.cc -Wl,-Bstatic -latomic -Wl,-Bdynamic && echo "cxx11-static ok"
if [ "$(${P}gcc -dumpversion | cut -d. -f1)" -ge 7 ]; then
  ${P}g++ -std=c++17 -O2 -pthreads -o $O/cxx17-dyn cxx17.cc -latomic -Wl,-rpath,$RP -Wl,-rpath,\$ORIGIN/lib && echo "cxx17-dyn ok"
  ${P}g++ -std=c++17 -O2 -pthreads -static-libstdc++ -static-libgcc -o $O/cxx17-static cxx17.cc -Wl,-Bstatic -latomic -Wl,-Bdynamic && echo "cxx17-static ok"
fi
mkdir -p $O/lib; cp -L $W/tc/$TC/$T/lib/libstdc++.so.6 $W/tc/$TC/$T/lib/libgcc_s.so.1 $W/tc/$TC/$T/lib/libatomic.so.1 $O/lib/
$W/tc/$TC/bin/$T-readelf -d $O/cxx11-dyn | grep -E "NEEDED|RPATH|RUNPATH"
$W/tc/$TC/bin/$T-readelf -h $O/cxx11-static | grep -E "Machine|Flags"
for x in $O/cxx11-static $O/cxx17-static; do [ -f $x ] && echo "$x:" && $W/tc/$TC/bin/$T-objdump -d $x | grep -oE "^\s+[0-9a-f]+:\s+([0-9a-f]{2} ){4}\s+(casa|ldstub|swap|udiv|umul|smul|sdiv|popc|fmuld|fsmuld)\b" | awk "{print \$NF}" | sort | uniq -c; done  # V8 only: no casa/popc
ls -la $O
