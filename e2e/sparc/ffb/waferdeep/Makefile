# Wafer Deep stage 1 build (Linux). Solaris builds come with stage 2.
CC ?= gcc
CROSS_CC ?= sparc64-linux-gnu-gcc
WARN = -Wall -Wextra -Wvla -Wdeclaration-after-statement -Wno-unused-parameter
CFLAGS ?= -O2 -g
CFLAGS += -std=gnu99 $(WARN)

CORE = src/world.c src/mesh.c src/player.c src/play.c src/save.c src/sfx.c src/png.c
GAME = $(CORE) src/render.c src/game.c
HDRS = src/wd.h src/plat.h src/render.h

all: waferdeep waferdeep-headless wd-test

waferdeep: $(GAME) src/plat_x11.c $(HDRS)
	$(CC) $(CFLAGS) -o $@ $(GAME) src/plat_x11.c -lGL -lX11 -lm

waferdeep-headless: $(GAME) src/plat_osmesa.c $(HDRS)
	$(CC) $(CFLAGS) -o $@ $(GAME) src/plat_osmesa.c -lOSMesa -lGL -lm

wd-test: $(CORE) tests/test.c src/wd.h
	$(CC) $(CFLAGS) -o $@ $(CORE) tests/test.c -lm

# big-endian, strict-alignment check under qemu-user
wd-test-sparc64: $(CORE) tests/test.c src/wd.h
	$(CROSS_CC) $(CFLAGS) -static -o $@ $(CORE) tests/test.c -lm

check: wd-test
	./wd-test

check-sparc64: wd-test-sparc64
	qemu-sparc64 ./wd-test-sparc64

# 64-bit Windows (Win32 + WGL + waveOut), cross-built with Debian's mingw-w64
waferdeep.exe: $(GAME) src/plat_win32.c $(HDRS) build-win.sh
	sh build-win.sh $@

windows: waferdeep.exe

# Solaris (32-bit SPARC V8, runs on sun4m and sun4u): the repository's cross GCC
# (e2e/sparc/toolchain) with a sysroot that has OpenWindows and Sun OpenGL
# (cross/sysroot-x11.sh). make solaris SOL_CC=.../sparc-sun-solaris2.9-gcc SOL_SYSROOT=...
SOL_CC ?= sparc-sun-solaris2.9-gcc
SOL_SYSROOT ?= /w/sysroot-x11-sol9
SOL_OUT ?= waferdeep-sol9
SOL_CFLAGS ?= -O2
solaris: $(GAME) src/plat_x11.c $(HDRS)
	$(SOL_CC) --sysroot=$(SOL_SYSROOT) $(SOL_CFLAGS) -std=gnu99 $(WARN) \
	    -isystem $(SOL_SYSROOT)/usr/openwin/include -o $(SOL_OUT) $(GAME) src/plat_x11.c \
	    -L$(SOL_SYSROOT)/usr/openwin/lib -Wl,-R,/usr/openwin/lib \
	    -Wl,-rpath-link,$(SOL_SYSROOT)/usr/openwin/lib:$(SOL_SYSROOT)/usr/lib:$(SOL_SYSROOT)/lib \
	    -static-libgcc -lGL -lX11 -lm

clean:
	rm -f waferdeep waferdeep-headless waferdeep.exe wd-test wd-test-sparc64 waferdeep-sol*

.PHONY: all check check-sparc64 clean solaris windows
