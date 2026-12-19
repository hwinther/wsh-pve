#!/bin/sh
# usage: mkiso.sh TC...: the test CD (iso/gcctest.iso) with each toolchain's test binaries and the sources
G=${G:-/mnt/runs/gcc}
rm -rf $G/iso/root; mkdir -p $G/iso/root
for TC in "$@"; do cp -a $G/tests/out/$TC $G/iso/root/; done
cp "$(dirname "$0")"/tests/hello.c "$(dirname "$0")"/tests/cxx11.cc "$(dirname "$0")"/tests/cxx17.cc $G/iso/root/
docker run --rm --entrypoint genisoimage -v $G:/w ${LAB:-wsh-sparc-lab} -quiet -R -V GCCTEST -o /w/iso/gcctest.iso /w/iso/root
ls -la $G/iso/gcctest.iso
