# GCC for Solaris 9 (sparc)

Scripts that build a cross GCC for `sparc-sun-solaris2.9` on x86-64 Linux and test what it makes in
the lab's Solaris 9 guests. GCC 4.9.4 is the last release that supports Solaris 9. GCC 5.5.0 needs
`gcc-5.5.0-solaris2.9.patch`, which puts back what GCC 5 removed for it. The code is built for SPARC
V8 (`--with-cpu=v8`), so the same binaries run on sun4m (SS-5, SS-10, SS-20) and on sun4u.

The idea came from kyuusuke-rgb's Tru64 GCC 5.5.0 work, which restored a dropped target step by step
(4.8.5, then 4.9.4, then 5.5.0). Here the cross route skips the native bootstrap chain. Only the
target side needs patches.

Nothing Sun-made is in this directory. The sysroot (Solaris headers and libraries) and the built
toolchains stay on the lab host.

## Files

| File | What it does |
|---|---|
| `mksysroot.sh` | Builds the sysroot. Runtime libraries come from the installed SS-20 disk (`install-sol9-ss20.raw`, UFS mounted read-only). Headers and development files come from the Solaris 9 DVD's SVR4 packages (`SUNWhea`, `SUNWarc`, `SUNWlibm`, `SUNWlibms`, `SUNWcsl`, `SUNWtoo`, `SUNWbtool`): the bzip2 cpio archives, plus the symlinks from `pkgmap`. The End User install has no headers. Runs as root on the lab host. |
| `build.sh` | Runs in a Debian container with gcc 14, with the work directory mounted on `/w`. `binutils NAME` builds binutils 2.29.1. `gcc VER NAME [args]` builds GCC with gmp 6.1.2, mpfr 3.1.6 and mpc 1.0.3 in-tree, and applies `gcc-VER-solaris2.9.patch` when one exists. `native VER CROSS NAME` is a Canadian cross: binutils and GCC that run on Solaris 9, installed under `/opt/NAME` in `tc/NAME-destdir`. |
| `gcc-5.5.0-solaris2.9.patch` | The GCC 5.5.0 patch, applied with `patch -p1`. See below. |
| `port-fixincl.py` | Copies the 5 Solaris 9 fixincludes hacks from GCC 4.9.4 into 5.5.0's `inclhack.def` and its generated `fixincl.x`, because autogen is not in the build image. The patch already contains its output. |
| `tests.sh`, `tests/` | Build `hello.c` and `cxx11.cc` with a toolchain. The C++ build is made twice: once with shared libstdc++, libgcc_s and libatomic (rpath to the CD and `$ORIGIN/lib`, with the libraries copied to `lib/`), once linked statically. |
| `mkiso.sh` | Builds the test CD (`iso/gcctest.iso`) from the test builds of the toolchains it is given. |
| `native-test.sh` | Puts the Canadian-cross GCC on a CD, along with the sysroot and the test sources (the lab disks are End User installs, with no headers), then has a sun4u Solaris 9 guest compile and run the tests with it. |
| `guest.sh`, `guest64.sh` | Boot a copy of a stored Solaris 9 disk with the test CD and run every test. `guest.sh` uses `solaris-boot-disk.py` (sun4m, `--var MACHINE=SS-20`). `guest64.sh` uses `sparc64-boot-disk.py` (sun4u). vold mounts the CD at `/cdrom/cdrom0`. |

The source tarballs are the GNU releases, checked with `gpgv` against `gnu-keyring.gpg`:

| Tarball | sha256 |
|---|---|
| `binutils-2.29.1.tar.xz` | `e7010a46969f9d3e53b650a518663f98a5dde3c3ae21b7d71e5e6803bc36b577` |
| `gcc-4.9.4.tar.bz2` | `6c11d292cd01b294f9f84c9a59c230d80e9e4a47e5c6355f046bb36d4f358092` |
| `gcc-5.5.0.tar.xz` | `530cea139d82fe542b358961130c69cfde8b3d14556370b65823d2f91f0ced87` |
| `gmp-6.1.2.tar.xz` | `87b565e89a9a684fe4ebeeddb8399dce2599f9c9049854ca8c0dfbdea0e21912` |
| `mpfr-3.1.6.tar.xz` | `7a62ac1a04408614fccdc506e4844b10cf0ad2c2b1677097f8f35d3a1344a950` |
| `mpc-1.0.3.tar.gz` | `617decc6ea09889fb08ede330917a00b16809b8db88c29c31bfbb49cbf88ecc3` |

## Building

The work directory is `/mnt/runs/gcc` on the lab host, with the tarballs in `src/`. These scripts are
in `scripts/`.

```sh
G=/mnt/runs/gcc; sh $G/scripts/mksysroot.sh
run() { docker run --rm --cpus 6 --memory 6g -v $G:/w --entrypoint /bin/sh usrperf-base:1 -c "$*"; }
run sh /w/scripts/build.sh binutils x49 '&&' sh /w/scripts/build.sh gcc 4.9.4 x49 --enable-obsolete
run sh /w/scripts/build.sh binutils x55 '&&' sh /w/scripts/build.sh gcc 5.5.0 x55
run sh /w/scripts/tests.sh x49; run sh /w/scripts/tests.sh x55
sh $G/scripts/mkiso.sh x49 x55
$G/scripts/guest.sh ss20 /mnt/os/disks/install-sol9-ss20.raw "x49 x55" --var MACHINE=SS-20 --var MEM=512
$G/scripts/guest64.sh u4 /mnt/os/disks/install-sol9-sun4u.raw "x49 x55"
```

`usrperf-base:1` is any Debian 13 image with gcc, g++, make, bison, flex, m4, perl, bzip2 and xz. The
build sets `MAKEINFO=true`, so makeinfo is not needed. With 6 CPUs, binutils takes under 1 min and
each GCC (C and C++) about 6-7 min.

The host compiler is gcc 14. Its C rules are stricter than GCC 4.9/5.5's code allows, so `build.sh`
builds the host side with `-std=gnu11 -fcommon -Wno-implicit-function-declaration ...` and
`-std=gnu++98 -fpermissive`. The target libraries are not affected.

## What the GCC 5.5.0 patch changes

Each hunk puts back something GCC 5 removed with Solaris 9 support (the 4.9.4 code was the guide).
Solaris 10 and later are not affected.

- `gcc/config.gcc`: `*-*-solaris2.9` is no longer in the unsupported list. Solaris 9 gets
  `use_gcc_stdint=provide` (it has no `<stdint.h>`) and `TARGET_SOLARIS_9`.
- `gcc/config/sol2.h`: on Solaris 9, `TARGET_LIBC_HAS_FUNCTION` is `no_c99_libc_has_function`, because
  libm has no float or long double C99 functions.
- `libgcc/config.host`: Solaris 9 has no `crt1.o`, `crti.o`, `crtn.o` or `gcrt1.o` (they came with
  Sun's compilers), so libgcc builds all four, as 4.9 did.
- `libstdc++-v3/configure.host`: `solaris2.9` uses `os/solaris/solaris2.10`.
- `libstdc++-v3/config/os/solaris/solaris2.10/os_defines.h`: `CLOCK_MONOTONIC` falls back to
  `CLOCK_HIGHRES`.
- `libstdc++-v3/crossconfig.m4` and the generated `configure`: on Solaris 9, the Solaris 10 C99
  functions (`strtof`, `strtold`, `isnan`, `isnanf`, `modff`, `hypot`) are not assumed to exist.
  Without this change, `c++locale.cc` does not compile.
- `fixincludes/inclhack.def` and the generated `fixincl.x`: 5 hacks for Solaris 9 headers are back:
  - `solaris_int_types`: `intmax_t` clashes with GCC's `<stdint.h>`;
  - `solaris_mutex_init_2` and `solaris_once_init_2`: the `PTHREAD_*_INITIALIZER` values have
    too few braces for C++, so `std::mutex` does not compile;
  - `solaris_longjmp_noreturn`;
  - `solaris_sys_va_list`.

  After this change, 5.5.0's `include-fixed` matches 4.9.4's except for the newer `gets` and
  `limits.h` changes.
- `gcc/gengtype-lex.c`: the release's pre-generated file starts with `#include "bconfig.h"`. That line
  breaks the host `gengtype` in a Canadian cross (it takes glibc's `fread_unlocked` and similar
  functions from the build machine's config). This affects any GCC 5 Canadian cross, not only
  Solaris.

GCC 4.9.4 needs no patch, only `--enable-obsolete`.

## What works and what does not

Both toolchains passed the same tests (`tests/cxx11.cc`) on Solaris 9 on SS-20 (sun4m, OpenBIOS) and
on sun4u, with shared and static libstdc++:

- C;
- RTTI and `dynamic_cast`;
- exceptions;
- `string`, `vector` and `map`;
- `std::thread`, `mutex` and `condition_variable`;
- `atomic`;
- `chrono::steady_clock` and `sleep_for`.

These limits apply to both GCC versions on Solaris 9 with V8 code:

- `std::thread` needs `--enable-libstdcxx-threads`. libstdc++ turns it off on Solaris 9 because it
  breaks symbol versioning (PR libstdc++/52189). That does not matter for a private libstdc++.
- `<future>`, `std::async`, `std::promise` and `std::exception_ptr` are missing. Before GCC 7, they
  need lock-free `int` atomics, and V8 has no `cas` (`ATOMIC_INT_LOCK_FREE` is 1). Building for
  V8plus (`-mcpu=v9`, sun4u only) or using GCC 7 or later would bring them back.
- `std::atomic` needs `-latomic`.
- `std::to_string`, `std::stoi` and the rest of the C99 part of libstdc++ (`_GLIBCXX_USE_C99`) are
  missing. Solaris 9's headers have no `fpclassify` in `<math.h>`, no `lldiv_t` in `<stdlib.h>` and
  no `wcstold` in `<wchar.h>`. Of these checks, only `<stdio.h>` passes.
- `libitm` does not build (`-Werror`), so it is turned off.

## Native GCC (Canadian cross)

`build.sh native 5.5.0 x55 gcc-5.5.0` builds binutils 2.29.1 and GCC 5.5.0 for C and C++ to run on
Solaris 9, using the x55 cross toolchain. It installs them under `/opt/gcc-5.5.0`, and they can be
moved: GCC finds its parts relative to `bin/`. The build takes about 7 min.

On the sun4u Solaris 9 guest (`native-test.sh`), run straight from the CD, it compiled and ran
`hello.c` in 3.4 s and the C++11 test in 42 s, which passed.

The lab disks have no Solaris headers, so the test passes the sysroot with `--sysroot`. That also
needs `-Wl,-rpath-link` for libraries that need other libraries, because the native ld is not built
for a sysroot. A Solaris 9 system with `SUNWhea`, `SUNWarc` and the other development packages
installed needs neither option.

Without `--with-build-sysroot`, fixincludes in a Canadian cross works on the build machine's glibc
headers, and `<pthread.h>` then asks for `features.h`. `build.sh` passes the option.

`include-fixed` holds edited Sun headers. Before the toolchain goes on a CD for others, remove it and
let the target make it from its own headers with
`libexec/gcc/sparc-sun-solaris2.9/5.5.0/install-tools/mkheaders`. This has not been tried yet.

The test command lines must fit the Solaris tty, which takes 256 characters a line.
