#!/bin/sh
# usage: strip-fixed.sh PREFIX TARGET VERSION: empty a native toolchain's include-fixed before it goes
# on a CD for others. What fixincludes put there are edited copies of the build machine's headers (in
# a Canadian cross with GCC 7, Debian's /usr/include, not Solaris'). GCC's own limits.h, syslimits.h
# and README stay; the target makes the rest from its own headers with install-tools/mkheaders.
set -eu
I=$1/lib/gcc/$2/$3/include-fixed
[ -d $I ] || { echo "no $I"; exit 1; }
find $I -mindepth 1 -maxdepth 1 ! -name limits.h ! -name syslimits.h ! -name README -exec rm -rf {} +
ls $I
