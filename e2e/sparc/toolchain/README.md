# GCC for Solaris 2.6, 7, 8 and 9 (sparc)

Scripts that build a cross GCC for `sparc-sun-solaris2.9`, `2.8`, `2.7` and `2.6` on x86-64 Linux
and test what it makes in the lab's Solaris guests. GCC 4.9.4 is the last release that supports
Solaris 9 and GCC 4.7 the last for Solaris 8. GCC 4.4 still has Solaris 7, but no longer accepts
Solaris 2.6. GCC 5.5.0 needs `gcc-5.5.0-solaris.patch` and GCC 7.5.0 needs
`gcc-7.5.0-solaris.patch`, which put back what later releases removed. The code
is built for SPARC V8 (`--with-cpu=v8`), so the same binaries run on sun4m (SS-5, SS-10, SS-20) and
on sun4u.

The idea came from kyuusuke-rgb's Tru64 GCC 5.5.0 work, which restored a dropped target step by step
(4.8.5, then 4.9.4, then 5.5.0). Here the cross route skips the native bootstrap chain. Only the
target side needs patches.

Nothing Sun-made is in this directory. The sysroot (Solaris headers and libraries) and the built
toolchains stay on the lab host.

## Files

| File | What it does |
|---|---|
| `mksysroot.sh` | Builds the sysroot. Runtime libraries come from the installed SS-20 disk (`install-sol9-ss20.raw`, or `install-sol8-ss20.raw`, `install-sol7-ss20.raw` and `install-sol26-ss20.raw` with `REL=8`, `7` and `26`; the root and, where it is a slice of its own, `/usr` UFS mounted read-only at the offsets in the Sun label). Headers and development files come from the install media's SVR4 packages (`SUNWhea`, `SUNWarc`, `SUNWlibm`, `SUNWlibms`, `SUNWcsl`, `SUNWtoo`, `SUNWbtool`): bzip2 cpio archives on the Solaris 9 DVD, zip archives on the Solaris 8 1/01 software CDs 1 and 2 and on the Solaris 7 3/99 CD, `reloc.cpio.Z` on the Solaris 2.6 5/98 CD, plus the symlinks from `pkgmap`. The End User install has no headers. `REL=8`, `7` and `26` write `sysroot-sol8`, `sysroot-sol7` and `sysroot-sol26`. Runs as root on the lab host, or in a `--privileged` container with `/dev/loop*` nodes. |
| `build.sh` | Runs in a Debian container with gcc 14, with the work directory mounted on `/w`. `binutils NAME` builds binutils 2.29.1. `gcc VER NAME [args]` builds GCC with gmp 6.1.2, mpfr 3.1.6 and mpc 1.0.3 in-tree, and applies `gcc-VER-solaris*.patch` when one exists. `native VER CROSS NAME` is a Canadian cross: binutils and GCC that run on Solaris, for `/opt/NAME` (or `PREFIX`), in `tc/NAME-destdir`. The target is `sparc-sun-solaris2.9` unless `T` says otherwise, and the sysroot `/w/sysroot` unless `S` does. |
| `gcc-7.5.0-solaris.patch` | The GCC 7.5.0 patch for Solaris 2.6 to 9. See below. |
| `gcc-5.5.0-solaris.patch` | The GCC 5.5.0 patch for Solaris 2.6 to 9, applied with `patch -p1`. See below. |
| `port-fixincl.py` | Copies the 5 Solaris 9 fixincludes hacks from GCC 4.9.4 into 5.5.0's `inclhack.def` and its generated `fixincl.x`, because autogen is not in the build image. The patch already contains its output. |
| `tests.sh`, `tests/` | Build `hello.c`, `cxx11.cc` and, with GCC 7 or later, `cxx17.cc` with a toolchain (`T` picks the target). Each C++ test is built twice: once with shared libstdc++, libgcc_s and libatomic (rpath to the CD and `$ORIGIN/lib`, with the libraries copied to `lib/`), once linked statically. |
| `mkiso.sh` | Builds the test CD (`iso/gcctest.iso`) from the test builds of the toolchains it is given. |
| `native-test.sh` | Puts the Canadian-cross GCC on a CD with an empty `include-fixed` (`strip-fixed.sh`), along with the sysroot and the test sources (the lab disks are End User installs, with no headers). A sun4u Solaris guest (9 unless `T`, `SYSROOT` and `V` say otherwise) copies the toolchain to `/var/tmp`, puts the sysroot's headers in `/usr/include`, runs `mkheaders`, then compiles and runs the tests with it. |
| `mknativepkg.sh` | Makes an SVR4 package of a native toolchain for the `wsh-sol-apps` CD: stripped, `include-fixed` emptied, `mkheaders` set to `/bin/ksh`, licences and the patch added. See "Packages for the CD". |
| `mkpkg.py` | Writes the package datastream (what `pkgadd -d` takes) from a directory, without Solaris's `pkgmk`. |
| `strip-fixed.sh` | Empties a native toolchain's `include-fixed`, keeping GCC's own `limits.h`, `syslimits.h` and `README`, before it goes on a CD for others. |
| `guest.sh`, `guest64.sh` | Boot a copy of a stored Solaris 2.6, 7, 8 or 9 disk with the test CD and run every test. `guest.sh` uses `solaris-boot-disk.py` (sun4m, `--var MACHINE=SS-20`). `guest64.sh` uses `sparc64-boot-disk.py` (sun4u). vold mounts the CD at `/cdrom/cdrom0`. The lab image is `$LAB` (default `wsh-sparc-lab`). |

The source tarballs are the GNU releases, checked with `gpgv` against `gnu-keyring.gpg`:

| Tarball | sha256 |
|---|---|
| `binutils-2.29.1.tar.xz` | `e7010a46969f9d3e53b650a518663f98a5dde3c3ae21b7d71e5e6803bc36b577` |
| `gcc-4.9.4.tar.bz2` | `6c11d292cd01b294f9f84c9a59c230d80e9e4a47e5c6355f046bb36d4f358092` |
| `gcc-5.5.0.tar.xz` | `530cea139d82fe542b358961130c69cfde8b3d14556370b65823d2f91f0ced87` |
| `gcc-7.5.0.tar.xz` | `b81946e7f01f90528a1f7352ab08cc602b9ccc05d4e44da4bd501c5a189ee661` |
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

# GCC 7.5.0 for Solaris 9, and for Solaris 8 (no TLS in Solaris 8's runtime linker)
REL=8 sh $G/scripts/mksysroot.sh
run sh /w/scripts/build.sh binutils x75 '&&' sh /w/scripts/build.sh gcc 7.5.0 x75
run T=sparc-sun-solaris2.8 S=/w/sysroot-sol8 sh /w/scripts/build.sh binutils x75s8 '&&' \
  T=sparc-sun-solaris2.8 S=/w/sysroot-sol8 sh /w/scripts/build.sh gcc 7.5.0 x75s8 --disable-tls
run sh /w/scripts/tests.sh x75; run T=sparc-sun-solaris2.8 sh /w/scripts/tests.sh x75s8
sh $G/scripts/mkiso.sh x75   # then guest.sh / guest64.sh as above; x75s8 with install-sol8-*.raw

# Solaris 7 and 2.6 (no TLS either); GCC 5.5.0 the same way as x55s7 and x55s26
REL=7 sh $G/scripts/mksysroot.sh; REL=26 sh $G/scripts/mksysroot.sh
run T=sparc-sun-solaris2.7 S=/w/sysroot-sol7 sh /w/scripts/build.sh binutils x75s7 '&&' \
  T=sparc-sun-solaris2.7 S=/w/sysroot-sol7 sh /w/scripts/build.sh gcc 7.5.0 x75s7 --disable-tls
run T=sparc-sun-solaris2.6 S=/w/sysroot-sol26 sh /w/scripts/build.sh binutils x75s26 '&&' \
  T=sparc-sun-solaris2.6 S=/w/sysroot-sol26 sh /w/scripts/build.sh gcc 7.5.0 x75s26 --disable-tls
run T=sparc-sun-solaris2.7 sh /w/scripts/tests.sh x75s7; run T=sparc-sun-solaris2.6 sh /w/scripts/tests.sh x75s26
sh $G/scripts/mkiso.sh x75s7 x75s26
$G/scripts/guest.sh s7 /mnt/os/disks/install-sol7-ss20.raw x75s7 --var MACHINE=SS-20 --var MEM=512
$G/scripts/guest64.sh u7 /mnt/os/disks/install-sol7-sun4u.raw x75s7   # and x75s26 with install-sol26-*.raw
```

`usrperf-base:1` is any Debian 13 image with gcc, g++, make, bison, flex, m4, perl, bzip2, xz and patch
(for `mknativepkg.sh` also python3). The
build sets `MAKEINFO=true`, so makeinfo is not needed. With 6 CPUs, binutils takes under 1 min and
each GCC (C and C++) about 6-7 min.

The host compiler is gcc 14. Its C rules are stricter than GCC 4.9-7.5's code allows, so `build.sh`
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

## What the GCC 7.5.0 patch changes

`gcc-7.5.0-solaris.patch` is the 5.5.0 patch carried forward, with the same hunks, now for Solaris 8
as well as 9. It was made by applying the 5.5.0 patch without its fixincludes part, running
`port-fixincl.py` from 4.9.4 into 7.5.0, and widening `solaris2.9` to `solaris2.[89]`:

- `gcc/config.gcc`: only `solaris2.[0-7]` stays unsupported (now `[0-5]`, below). Solaris 8 and 9
  get `use_gcc_stdint=provide` and `TARGET_SOLARIS_9` (meaning "Solaris 9 or older").
- `gcc/config/sol2.h`, `libgcc/config.host`, `libstdc++-v3/configure.host`, `os_defines.h`,
  `crossconfig.m4`, `configure` and `gengtype-lex.c`: as for 5.5.0, with `solaris2.[89]`.
- `fixincludes`: the same 5 hacks.

Solaris 8 had been gone since GCC 4.8, but nothing beyond the Solaris 9 changes was needed for it.
Its runtime linker has no TLS, so the Solaris 8 build adds `--disable-tls` (libstdc++ then uses
emulated TLS). The Solaris 8 1/01 headers and libraries were enough for the C and C++ runtime
libraries.

Two build changes came with GCC 7: `--disable-libcilkrts` (its SPARC code uses V9 instructions, and
it is gone in GCC 8), and `build.sh` now stops when a make step fails instead of printing `DONE`.

### The compiler's own qsort

`gcc/config/host-solaris.c` (only in a compiler that runs on Solaris) gets a merge sort that takes the
place of libc's `qsort` in `cc1` and `cc1plus`. Without it the native 7.5.0 died on some ordinary code at
`-O2`, `-O3` and `-Os` (`internal compiler error: Bus Error`, or a segmentation fault), on Solaris 2.6
and 7 alike; GMP 6.1.2's `tests/misc/t-printf.c` did it every time. Under gdb the crash was in
`compare_assert_loc` (`tree-vrp.c`), called from libc's `qsort` with a pointer past the array. That
function returns the difference of two unsigned hashes as an `int`, so three elements can compare in a
circle. glibc's merge sort then just gives some order, which is why the cross compilers never showed
it; Solaris's `qsort` runs out of the array. GCC 9 has a sort of its own for the same reason. With the
new one the native compilers write the same assembly for that file as the cross compiler.

Not rebuilt with it: the native toolchains for Solaris 9 (7.5.0 and 5.5.0) and the older ones for 2.6 and 7.
Whether Solaris 9's `qsort` does the same wasn't tried.

## What Solaris 2.6 and 7 needed

Both patches (5.5.0 and 7.5.0 alike) now also take `sparc-sun-solaris2.7` and
`sparc-sun-solaris2.6`; only `solaris2.[0-5]` stays unsupported. Solaris 8 was enabled for 5.5.0 on
the way, as the `[6-9]` patterns include it. Solaris 2.6 and 7 get the Solaris 8/9 changes above plus
`TARGET_SOLARIS_7` ("7 or older"), and 2.6 also `TARGET_SOLARIS_26`. Every addition is either
behind those macros, behind a `solaris2.6` or `solaris2.7` case, or behind a test for something
2.6 lacks, so the Solaris 8 and 9 builds do not change (checked below). Like Solaris 8, both have no
TLS in the runtime linker, so they are built with `--disable-tls`.

One change outside the patches applies to Solaris 8 as well: `build.sh` configures binutils for 2.6, 7
and 8 with `--disable-initfini-array`. GNU ld otherwise moves every `.ctors` entry into
`.init_array`, and the runtime linker of Solaris 2.6 to 8 ignores `DT_INIT_ARRAY` (Solaris 9 runs
it). So no static constructor ran: not libstdc++'s own, not those of C++ globals, and not GCC's own
memory pools, so the first native `cc1` for Solaris 7 crashed on the first function. With the option
the entries stay in `.ctors`, which `crtbegin.o` and `crtend.o` run from `.init` on every release,
and the binaries have no `DT_INIT_ARRAY`. `tests/cxx11.cc` now checks a static constructor; the
earlier Solaris 8 toolchain fails that check on Solaris 8 (`FAIL g.v == 42`), the rebuilt one passes.

What Solaris 7 needed beyond Solaris 8:

- `libstdc++-v3/acinclude.m4` and `configure`: libstdc++ assumed `CLOCK_MONOTONIC` on every Solaris
  (`os_defines.h` maps it to `CLOCK_HIGHRES`), but `CLOCK_HIGHRES` came with Solaris 8, so
  `chrono.cc` did not compile. On 2.6 and 7, `steady_clock` uses `CLOCK_REALTIME`; `nanosleep`,
  `sched_yield` and `clock_gettime` stay.

That was all. Solaris 7's headers already have `mbstate_t` and the wide character functions, UNIX98
recursive mutexes, `pthread_rwlock_t`, and the same `__ctype_mask` tables as Solaris 8.

What Solaris 2.6 needed on top:

- `libstdc++-v3/acinclude.m4` and `configure`: `clock_gettime` and `nanosleep` are in `libposix4`
  (librt came with Solaris 7), so libstdc++ links `-lposix4`; `gcc/config/sol2.h` makes it the
  `TIME_LIBRARY` that `g++` adds.
- `libstdc++-v3/crossconfig.m4` and `configure`: 2.6 has no `mbstate_t`, `mbrtowc` and the rest of
  ISO C Amendment 1, so `HAVE_MBSTATE_T` and `_GLIBCXX_USE_WCHAR_T` are no longer forced on.
  libstdc++ is built without `wchar_t` support (below).
- `libgcc/gthr-posix.h`: 2.6 has no `pthread_mutexattr_settype` and no `PTHREAD_MUTEX_RECURSIVE`, so
  recursive mutexes are emulated with an owner and a depth around a plain mutex, as GCC's
  `gthr-solaris.h` did. The emulation is used only when `<pthread.h>` on Solaris has no
  `PTHREAD_MUTEX_RECURSIVE`, which is true on 2.6 alone (7 defines it unconditionally).
- `libgcc/enable-execute-stack-mprotect.c`: no `_SC_STACK_PROT`; with GCC 4.4's value (515) `sysconf`
  fails on 2.6, and the trampoline page is always made executable.
- `libgcc/config/sparc/sol2-unwind.h`: no `STACK_BIAS` in `<sys/stack.h>` (2.6 has no 64-bit
  kernel); it is 0.
- `libstdc++-v3/config/os/solaris/solaris2.10/ctype_configure_char.cc`: `__trans_upper` and
  `__trans_lower` are `long *` in 2.6 and `int *` later; same size, so a cast.
- `fixincludes`: a new hack, `solaris_mutex_cond_init_26`, replaces 2.6's flat
  `PTHREAD_MUTEX_INITIALIZER` (`{0, 0, 0}`) and `PTHREAD_COND_INITIALIZER` (`{0, 0}`) with Solaris
  7's fully braced forms, which `solaris_mutex_init_2` then fixes as on 7 to 9. Without it,
  libatomic (built with `-Werror`) failed on missing braces. It is written into `inclhack.def` and
  `fixincl.x` by hand, in the generated format, as `port-fixincl.py` does.
- `gcc/config/sol2.h`: 2.6 keeps `values-Xa.o` in `/usr/ccs/lib`, so a native compiler looks there
  (`MD_STARTFILE_PREFIX`). A cross compiler ignores that prefix, so `mksysroot.sh` links the
  `values-X*.o` files into the sysroot's `/usr/lib`.

## What works and what does not

### GCC 7.5.0

| Toolchain | Guest | Result |
|---|---|---|
| cross `x75` (solaris2.9) | Solaris 9 (May 2002 FCS) on SS-20, OpenBIOS | C, C++11 and C++17, shared and static: pass |
| cross `x75` (solaris2.9) | Solaris 9 9/05 on sun4u | the same: pass |
| cross `x75s8` (solaris2.8) | Solaris 8 1/01 on SS-20, OpenBIOS | the same: pass |
| cross `x75s8` (solaris2.8) | Solaris 8 2/02 on sun4u | the same: pass |
| native GCC 7.5.0 (`gcc-7.5.0`) | Solaris 9 9/05 on sun4u | `mkheaders` 29 s, then `hello.c` 3.1 s, the C++11 test 1 min 14 s and the C++17 test 1 min 38 s to compile; all pass |
| cross `x75s7` (solaris2.7) | Solaris 7 3/99 on SS-20, OpenBIOS | C, C++11 and C++17, shared and static: pass |
| cross `x75s7` (solaris2.7) | Solaris 7 3/99 on sun4u | the same: pass |
| cross `x75s26` (solaris2.6) | Solaris 2.6 5/98 on SS-20, OpenBIOS | C, C++11 and C++17, shared and static: pass |
| cross `x75s26` (solaris2.6) | Solaris 2.6 5/98 on sun4u | the same: pass |
| native GCC 7.5.0 (`gcc-7.5.0-sol7`) | Solaris 7 3/99 on sun4u | `mkheaders` 8 s, then `hello.c` 2.0 s, the C++11 test 1 min 39 s and the C++17 test 1 min 55 s to compile; all pass |
| native GCC 7.5.0 (`gcc-7.5.0-sol26`) | Solaris 2.6 5/98 on sun4u | `mkheaders` 7 s, then `hello.c` 2.0 s, the C++11 test 1 min 29 s and the C++17 test 1 min 35 s to compile; all pass |
| native GCC 7.5.0 (package `WSHg75s26`) | Solaris 2.6 5/98 on SS-5 (256 MB), OpenBIOS | `mkheaders` 21 s, then `hello.c` 1.6 s, the C++11 test 41 s and the C++17 test 52 s to compile, the C++11 test with static libstdc++ 1 min 10 s; all pass |
| native GCC 7.5.0 (package `WSHg75s26`) | Solaris 2.6 5/98 on SS-20 (512 MB), OpenBIOS | `hello.c` 1.3 s, the C++11 test 32 s and the C++17 test 40 s to compile; all pass |
| native GCC 7.5.0 (package `WSHg75s7`) | Solaris 7 3/99 on sun4u | `hello.c` 2.8 s, the C++11 test 3 min 10 s and the C++17 test 2 min 4 s to compile (a busier host than above); all pass |

With the static constructor check added to `tests/cxx11.cc`, all of these were run again: the
2.6 and 7 toolchains and `x75s8` as built now (`--disable-initfini-array`), and `x75` and `x55` rebuilt
from the new patches. The Solaris 8 and 9 guests pass on SS-20 and sun4u, the earlier `x75s8` fails
the new check.

`tests/cxx17.cc` covers what GCC 5 could not give V8 code: `std::async`, `std::promise`,
`std::packaged_task`, an exception carried through a future, and `std::exception_ptr`. In GCC 7
these no longer need lock-free `int` atomics (`ATOMIC_INT_LOCK_FREE` is still 1 on V8; libatomic
does the work with locks). It also covers `make_unique`, generic lambdas, `shared_timed_mutex`,
`if constexpr`, `optional`, `variant`, `any`, `string_view`, structured bindings, `shared_mutex` and
64-bit `atomic`. All binaries are still plain V8 (no `casa`, ELF flags 0).

Limits of GCC 7.5.0:

- Solaris 9: `std::to_string` works (GCC 7 needs only the C99 `<stdio.h>` part for it).
  `std::stoi`, `std::stod` and the other C99 `<stdlib.h>`, `<math.h>`, `<wchar.h>` and
  `<complex.h>` parts are still missing, for the same header reasons as below.
- Solaris 8, 7 and 2.6: `std::to_string` is missing too; their `<stdio.h>` fails libstdc++'s C99
  check.
- Solaris 7 and 2.6 have no monotonic clock (`CLOCK_HIGHRES` came with Solaris 8), so
  `steady_clock` is `CLOCK_REALTIME` there and jumps when the time is set.
- Solaris 2.6: libstdc++ has no `wchar_t` support (no `mbstate_t`): no `wstring`, `wcout`, wide
  streams or `codecvt`. It has no `pthread_rwlock_t` either, so `shared_mutex` and
  `shared_timed_mutex` use libstdc++'s mutex and condition variable fallback (the C++17 test covers
  both). Recursive mutexes (`recursive_mutex`, and C++ `once_flag` users that need them) are emulated
  in `gthr-posix.h` with a mutex, an owner and a count, because 2.6 has no
  `pthread_mutexattr_settype`. Programs link `-lposix4` instead of `-lrt`; g++ adds it.
- All binaries for 2.6 and 7 run on sun4m and sun4u alike (V8 code). The tests' "static" binaries
  link libstdc++ and libgcc statically (`-static-libstdc++ -static-libgcc`); libc stays shared.
- `std::thread` still needs `--enable-libstdcxx-threads`, and `std::atomic` still needs `-latomic`.
- `libstdc++fs.a` (the filesystem TS) builds, but is not tested.

### GCC 4.9.4 and 5.5.0

Both toolchains passed the same tests (`tests/cxx11.cc`) on Solaris 9 on SS-20 (sun4m, OpenBIOS) and
on sun4u, with shared and static libstdc++:

- C;
- RTTI and `dynamic_cast`;
- exceptions;
- `string`, `vector` and `map`;
- `std::thread`, `mutex` and `condition_variable`;
- `atomic`;
- `chrono::steady_clock` and `sleep_for`.

GCC 5.5.0 for Solaris 7 (`x55s7`) and 2.6 (`x55s26`) passed `hello.c` and the C++11 test, shared
and static, on SS-20 and on sun4u.
On 2.6 and 7 the 7.5.0 limits above for the clock, `wchar_t`, `pthread_rwlock_t` and recursive
mutexes apply to 5.5.0 too.

These limits apply to both GCC versions on Solaris 9 with V8 code:

- `std::thread` needs `--enable-libstdcxx-threads`. libstdc++ turns it off on Solaris 9 because it
  breaks symbol versioning (PR libstdc++/52189). That does not matter for a private libstdc++.
- `<future>`, `std::async`, `std::promise` and `std::exception_ptr` are missing. Before GCC 7, they
  need lock-free `int` atomics, and V8 has no `cas` (`ATOMIC_INT_LOCK_FREE` is 1). GCC 7.5.0 has
  them (above).
- `std::atomic` needs `-latomic`.
- `std::to_string`, `std::stoi` and the rest of the C99 part of libstdc++ (`_GLIBCXX_USE_C99`) are
  missing. Solaris 9's headers have no `fpclassify` in `<math.h>`, no `lldiv_t` in `<stdlib.h>` and
  no `wcstold` in `<wchar.h>`. Of these checks, only `<stdio.h>` passes.
- `libitm` does not build (`-Werror`), so it is turned off.

## Native GCC (Canadian cross)

`build.sh native 7.5.0 x75 gcc-7.5.0` and `build.sh native 5.5.0 x55 gcc-5.5.0` build binutils 2.29.1 and GCC 5.5.0 for C and C++ to run on
Solaris 9, using the x55 cross toolchain. It installs them under `/opt/gcc-5.5.0`, and they can be
moved: GCC finds its parts relative to `bin/`. The build takes about 7 min.

On the sun4u Solaris 9 guest (`native-test.sh`), GCC 5.5.0 compiled and ran `hello.c` in 3.4 s and
the C++11 test in 42 s (run straight from the CD, before stripping), and GCC 7.5.0 the times in the
table above (copied to `/var/tmp`, after `mkheaders`).

The lab disks have no Solaris headers, so the test passes the sysroot with `--sysroot`. That also
needs `-Wl,-rpath-link` for libraries that need other libraries, because the native ld is not built
for a sysroot. A Solaris 9 system with `SUNWhea`, `SUNWarc` and the other development packages
installed needs neither option.

In a Canadian cross (host = target, build different), GCC's configure leaves fixincludes on
`NATIVE_SYSTEM_HEADER_DIR`, `/usr/include` of the build machine. With GCC 7.5.0 the installed
`include-fixed` therefore held edited Debian headers (`linux/`, `pixman-1/`, `pthread.h`); with
5.5.0 it held edited Sun headers. Neither belongs on a CD for others, so `strip-fixed.sh` empties
`include-fixed` (GCC's own `limits.h`, `syslimits.h` and `README` stay), and the target makes it
from its own headers:

```sh
/opt/gcc-7.5.0/libexec/gcc/sparc-sun-solaris2.9/7.5.0/install-tools/mkheaders /opt/gcc-7.5.0
```

The argument is the install prefix, so the toolchain can live anywhere. `mkheaders` runs
`fixinc.sh` with `/bin/bash`, which Solaris 9 has. It needs the system headers in `/usr/include`
(`SUNWhea`). `native-test.sh` does exactly this on the sun4u guest (29 s, 31 entries) before it
compiles the tests, and the tests pass with the result. The toolchain tarballs on the lab host
(`toolchains/native-gcc-{5.5.0,7.5.0}-sparc-sun-solaris2.9.tar.xz`) are the stripped ones.

The test command lines must fit the Solaris tty, which takes 256 characters a line.

### Native GCC 7.5.0 for Solaris 7 and 2.6

```sh
./build.sh native 7.5.0 x75s7 gcc-7.5.0-sol7 --disable-tls
./build.sh native 7.5.0 x75s26 gcc-7.5.0-sol26 --disable-tls
T=sparc-sun-solaris2.7 SYSROOT=$G/sysroot-sol7 V=7.5.0 DEST=/export/home \
  ./native-test.sh n7 /mnt/os/disks/install-sol7-sun4u.raw gcc-7.5.0-sol7
```

They are built like the Solaris 9 one, from the `x75s7` and `x75s26` cross toolchains (about
4 min each). The compilers need `libdl`, `libm`, `libc` and `librt` (Solaris 7) or `libposix4`
(Solaris 2.6), all in the core packages. Neither release has `/bin/bash`, so `mkheaders` runs with
`/bin/ksh` instead:

```sh
P=/opt/gcc-7.5.0-sol7
sed s,/bin/bash,/bin/ksh, $P/libexec/gcc/sparc-sun-solaris2.7/7.5.0/install-tools/mkheaders >/tmp/mkh
sh /tmp/mkh $P
```

The root file system of the 2.6 and 7 lab disks is too small for the toolchain, so
`native-test.sh` copies it to `DEST` (`/export/home`). On sun4u, vold can take a minute or more to
mount the CD, and on Solaris 7 sometimes never does, so `guest64.sh` and `native-test.sh` wait up to
2 min for `/cdrom/cdrom0` and then mount it by hand.

Both pass `native-test.sh` on sun4u (table above). The first build had no working static
constructors and its `cc1` crashed on every function; see `--disable-initfini-array` above.

The first builds (the 2.6 and 7 cross toolchains, the two native tarballs and
`iso/gcc-old-solaris.iso`) were no longer on the lab host on 2026-12-26, nor were their sysroots. They
were rebuilt from the same sources with the commands above, in `/mnt/runs/claude-gcc75`: the cross
toolchains are in its `toolchains/`, the native ones are the packages below (`pkgs/`, and on the CD in
`cd/`). `/mnt/runs/gcc/toolchains` still has the Solaris 8 and 9 cross toolchains and the Solaris 9
native ones. GCC 5.5.0 for 2.6 and 7 wasn't rebuilt.

### Packages for the CD

The `wsh-sol-apps` CD (`../README.md`, "GCC 7.5.0 in wsh-sol-apps") has the native GCC 7.5.0 as one SVR4
package per release, both in `/usr/local/gcc-7.5.0`:

| Datastream | Package | For |
|---|---|---|
| `gcc75-7.5.0-sol26-sparc-wsh` | `WSHg75s26` | SunOS 5.6 |
| `gcc75-7.5.0-sol7-sparc-wsh` | `WSHg75s7` | SunOS 5.7 |

```sh
export PREFIX=/usr/local/gcc-7.5.0   # compiled in, and where the package goes
T=sparc-sun-solaris2.7 S=/w/sysroot-sol7 ./build.sh native 7.5.0 x75s7 gcc-7.5.0-sol7 --disable-tls
T=sparc-sun-solaris2.7 ./mknativepkg.sh 7.5.0 x75s7 gcc-7.5.0-sol7 WSHg75s7 /w/pkgs/gcc75-7.5.0-sol7-sparc-wsh
```

- **The place.** `BASEDIR` is `/usr/local`, as for everything else on that CD: with `--post-install` it is
  the data disk, and `/opt` would be on the small root file system. The prefix compiled in is the real
  path, so no link is needed. A guest only ever gets its own release's package, so both can have
  the same path, and commands and documentation don't differ.
- **The contents.** Everything is stripped (the libraries of debug information only). Left out: libtool's
  `.la` files (they name the build directory), the plugin headers and the info directory. `include-fixed` is
  an empty directory, so no Sun header is in the package, and `pkgchk` has nothing to compare there after
  `mkheaders` (it replaces GCC's own `limits.h`, `syslimits.h` and `README` as well). `share/doc/gcc-7.5.0` has the licences, the patch
  and `build.sh`.
- **`mkheaders`** in the package runs with `/bin/ksh`, so the `sed` step above isn't needed. It must run
  once, as root, after `SUNWhea` and the other two packages are in:
  `/usr/local/gcc-7.5.0/libexec/gcc/*/7.5.0/install-tools/mkheaders /usr/local/gcc-7.5.0`.
- **`mkpkg.py`** writes the datastream directly (a text header, then two cpio archives with
  `pkginfo`, `pkgmap` and the files, padded to 512 bytes), as `pkgtrans -s` does.
