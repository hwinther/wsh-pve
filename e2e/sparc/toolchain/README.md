# GCC for Solaris 8 and 9 (sparc)

Scripts that build a cross GCC for `sparc-sun-solaris2.9` and `sparc-sun-solaris2.8` on x86-64 Linux
and test what it makes in the lab's Solaris 8 and 9 guests. GCC 4.9.4 is the last release that
supports Solaris 9, and GCC 4.7 the last for Solaris 8. GCC 5.5.0 needs `gcc-5.5.0-solaris2.9.patch`
and GCC 7.5.0 needs `gcc-7.5.0-solaris.patch`, which put back what later releases removed. The code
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
| `mksysroot.sh` | Builds the sysroot. Runtime libraries come from the installed SS-20 disk (`install-sol9-ss20.raw`, or `install-sol8-ss20.raw` with `REL=8`, UFS mounted read-only). Headers and development files come from the install media's SVR4 packages (`SUNWhea`, `SUNWarc`, `SUNWlibm`, `SUNWlibms`, `SUNWcsl`, `SUNWtoo`, `SUNWbtool`): bzip2 cpio archives on the Solaris 9 DVD, zip archives on the Solaris 8 1/01 software CDs 1 and 2, plus the symlinks from `pkgmap`. The End User install has no headers. `REL=8` writes `sysroot-sol8`. Runs as root on the lab host. |
| `build.sh` | Runs in a Debian container with gcc 14, with the work directory mounted on `/w`. `binutils NAME` builds binutils 2.29.1. `gcc VER NAME [args]` builds GCC with gmp 6.1.2, mpfr 3.1.6 and mpc 1.0.3 in-tree, and applies `gcc-VER-solaris*.patch` when one exists. `native VER CROSS NAME` is a Canadian cross: binutils and GCC that run on Solaris, installed under `/opt/NAME` in `tc/NAME-destdir`. The target is `sparc-sun-solaris2.9` unless `T` says otherwise, and the sysroot `/w/sysroot` unless `S` does. |
| `gcc-7.5.0-solaris.patch` | The GCC 7.5.0 patch for Solaris 8 and 9. See below. |
| `gcc-5.5.0-solaris2.9.patch` | The GCC 5.5.0 patch, applied with `patch -p1`. See below. |
| `port-fixincl.py` | Copies the 5 Solaris 9 fixincludes hacks from GCC 4.9.4 into 5.5.0's `inclhack.def` and its generated `fixincl.x`, because autogen is not in the build image. The patch already contains its output. |
| `tests.sh`, `tests/` | Build `hello.c`, `cxx11.cc` and, with GCC 7 or later, `cxx17.cc` with a toolchain (`T` picks the target). Each C++ test is built twice: once with shared libstdc++, libgcc_s and libatomic (rpath to the CD and `$ORIGIN/lib`, with the libraries copied to `lib/`), once linked statically. |
| `mkiso.sh` | Builds the test CD (`iso/gcctest.iso`) from the test builds of the toolchains it is given. |
| `native-test.sh` | Puts the Canadian-cross GCC on a CD with an empty `include-fixed` (`strip-fixed.sh`), along with the sysroot and the test sources (the lab disks are End User installs, with no headers). A sun4u Solaris 9 guest copies the toolchain to `/var/tmp`, puts the sysroot's headers in `/usr/include`, runs `mkheaders`, then compiles and runs the tests with it. |
| `strip-fixed.sh` | Empties a native toolchain's `include-fixed`, keeping GCC's own `limits.h`, `syslimits.h` and `README`, before it goes on a CD for others. |
| `guest.sh`, `guest64.sh` | Boot a copy of a stored Solaris 8 or 9 disk with the test CD and run every test. `guest.sh` uses `solaris-boot-disk.py` (sun4m, `--var MACHINE=SS-20`). `guest64.sh` uses `sparc64-boot-disk.py` (sun4u). vold mounts the CD at `/cdrom/cdrom0`. The lab image is `$LAB` (default `wsh-sparc-lab`). |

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
```

`usrperf-base:1` is any Debian 13 image with gcc, g++, make, bison, flex, m4, perl, bzip2 and xz. The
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

- `gcc/config.gcc`: only `solaris2.[0-7]` stays unsupported. Solaris 8 and 9 get
  `use_gcc_stdint=provide` and `TARGET_SOLARIS_9` (meaning "Solaris 9 or older").
- `gcc/config/sol2.h`, `libgcc/config.host`, `libstdc++-v3/configure.host`, `os_defines.h`,
  `crossconfig.m4`, `configure` and `gengtype-lex.c`: as for 5.5.0, with `solaris2.[89]`.
- `fixincludes`: the same 5 hacks.

Solaris 8 had been gone since GCC 4.8, but nothing beyond the Solaris 9 changes was needed for it.
Its runtime linker has no TLS, so the Solaris 8 build adds `--disable-tls` (libstdc++ then uses
emulated TLS). The Solaris 8 1/01 headers and libraries were enough for the C and C++ runtime
libraries.

Two build changes came with GCC 7: `--disable-libcilkrts` (its SPARC code uses V9 instructions, and
it is gone in GCC 8), and `build.sh` now stops when a make step fails instead of printing `DONE`.

## What works and what does not

### GCC 7.5.0

| Toolchain | Guest | Result |
|---|---|---|
| cross `x75` (solaris2.9) | Solaris 9 (May 2002 FCS) on SS-20, OpenBIOS | C, C++11 and C++17, shared and static: pass |
| cross `x75` (solaris2.9) | Solaris 9 9/05 on sun4u | the same: pass |
| cross `x75s8` (solaris2.8) | Solaris 8 1/01 on SS-20, OpenBIOS | the same: pass |
| cross `x75s8` (solaris2.8) | Solaris 8 2/02 on sun4u | the same: pass |
| native GCC 7.5.0 (`gcc-7.5.0`) | Solaris 9 9/05 on sun4u | `mkheaders` 29 s, then `hello.c` 3.1 s, the C++11 test 1 min 14 s and the C++17 test 1 min 38 s to compile; all pass |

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
- Solaris 8: `std::to_string` is missing too; its `<stdio.h>` fails libstdc++'s C99 check.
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
