#!/bin/sh
# The fpu matrix's work in a NetBSD sparc or sparc64 guest (scenarios/fpu.py), one phase per call, run
# from the fpu CD mounted on /mnt: sh /mnt/fpu.sh PHASE [HOST]. Each phase writes its output to
# $W/log/PHASE.log and ends with the line "FPU-PHASE PHASE rc=N"; the checks then print their counts
# ("FPU-COUNT PHASE PASS=n SKIP=n ..."), paranoia and fpq their verdict lines.
#
#   setup        the compiler set (comp.tgz from the NetBSD CD) and the sources into $W
#   gmp-make     GMP: configure --disable-shared for HOST (both --build and --host, so GMP doesn't
#                pick a CPU of its own), make, make install into $W/gmp
#   gmp-check    make check
#   mpfr-make    MPFR against $W/gmp: configure --disable-shared, make
#   mpfr-check   make check
#   paranoia     Kahan's paranoia in double and in single precision (-DSingle), -O0
#   fpq          fpq.c (the SPARC FPU's rounding modes, flags, subnormals and the quad ops), -O0
#
# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-2.0-or-later

W=/var/tmp/fpu
CD=/mnt
GMP=gmp-6.3.0
MPFR=mpfr-4.2.2
phase=$1
host=${2:-sparc-unknown-netbsd}
mkdir -p $W/log
log=$W/log/$phase.log

# the results of every test from automake's .trs files (":test-result: PASS", SKIP, XFAIL, FAIL, XPASS,
# ERROR), the bad ones by name
counts() {
    p=$1; shift
    awk -v p="$p" '/^:test-result: /{n[$2]++; if ($2 ~ /^(FAIL|XPASS|ERROR)$/) print "FPU-BAD " $2 " " FILENAME}
        END{printf "FPU-COUNT %s", p; split("PASS SKIP XFAIL FAIL XPASS ERROR", k, " ");
            for (i = 1; i <= 6; i++) printf " %s=%d", k[i], n[k[i]] + 0; print ""}' "$@"
}

run() {
    case $phase in
    setup)
        tar xzpf $CD/comp.tgz -C / || return 1
        rm -rf $W/$GMP $W/$MPFR $W/gmp $W/test && mkdir -p $W/test || return 1
        cd $W && xz -dc $CD/$GMP.tar.xz | tar xf - && xz -dc $CD/$MPFR.tar.xz | tar xf - || return 1
        cp $CD/paranoia.c $CD/fpq.c $W/test/ && cc --version && df -k $W ;;
    gmp-make)
        cd $W/$GMP && ./configure --build=$host --host=$host --disable-shared --prefix=$W/gmp &&
            make && make install ;;
    gmp-check)
        cd $W/$GMP && make check ;;
    mpfr-make)
        cd $W/$MPFR && ./configure --build=$host --host=$host --disable-shared --with-gmp=$W/gmp && make ;;
    mpfr-check)
        cd $W/$MPFR && make check ;;
    paranoia)
        cd $W/test && cc -O0 -DNOPAUSE -o paranoia-d paranoia.c -lm &&
            cc -O0 -DNOPAUSE -DSingle -o paranoia-s paranoia.c -lm || return 1
        ./paranoia-d > paranoia-d.out 2>&1; d=$?
        ./paranoia-s > paranoia-s.out 2>&1; s=$?
        cat paranoia-d.out paranoia-s.out
        [ $d -eq 0 ] && [ $s -eq 0 ] ;;
    fpq)
        cd $W/test && cc -O0 -o fpq fpq.c -lm && ./fpq ;;
    *)
        echo "unknown phase $phase"; return 2 ;;
    esac
}

run > $log 2>&1
rc=$?
case $phase in
gmp-check) counts gmp $(ls $W/$GMP/tests/*.trs $W/$GMP/tests/*/*.trs 2>/dev/null) ;;
mpfr-check) counts mpfr $(ls $W/$MPFR/tests/*.trs 2>/dev/null) ;;
paranoia)
    for p in d s; do
        echo "FPU-PARANOIA $p $(grep -c 'appears to be Excellent' $W/test/paranoia-$p.out 2>/dev/null)"
        grep -E '^The number of ' $W/test/paranoia-$p.out 2>/dev/null | sed "s/^/FPU-PARANOIA-$p /"
    done ;;
fpq) grep -E '^(FAIL |fpq: )' $log ;;
esac
[ $rc -eq 0 ] || tail -40 $log
echo "FPU-PHASE $phase rc=$rc"
