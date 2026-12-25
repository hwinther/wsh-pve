# Wafer Deep

A small voxel sandbox in C on OpenGL 1.1, made for the emulated Sun
workstations: Solaris 8, 9 and 10 on an Ultra 10 with a Creator3D (FFB) and
Sun OpenGL, sound through the CS4231. Dig for glowing lumen shards deep in
the caves under the wafer of rock strata, and set eight of them into the
spire at the centre of the world. Everything can be played from the
keyboard.

When the eighth shard is set, a fanfare plays, a beam of light climbs from
the spire into the sky (seen from anywhere, by day and night), a summary
shows the time played, the blocks dug and placed and the deepest point
reached, and the nights grow lighter. Then play goes on; the save keeps the
win and the statistics.

[DESIGN.md](DESIGN.md) has the design, the numbers and the Solaris and lab
results.

## Play

| Key | Action |
| --- | --- |
| W A S D | walk |
| arrow keys (or the mouse, after a click grabs it) | look |
| Space / Shift or Z | jump; fly up / down |
| X (or the left button) | dig |
| C (or the right button) | place, or set a shard into a socket |
| 1-9, 0, -, =, Tab | pick a block |
| G | fly on or off |
| F | the statistics line (`-s` at start) |
| K or F5 / L or F9 | save / load (`-o file`, default `wafer.wds`) |
| N | skip time ahead |
| PgUp / PgDn | view distance limit |
| Esc | release the mouse; again to quit. Q quits. |

`waferdeep -h` lists the options: `-w WxH` window size (640x480), `-r N`
frame rate cap (20), `-v N` view distance in chunks (3; the game lowers it
when frames are slow and raises it again), `-s` statistics, `-q` no sound,
`-c` endless blocks.

## Build on Linux

Needs gcc, make, Xlib/GL headers, and OSMesa for the headless build. With
Debian: `gcc make libgl-dev libx11-dev libosmesa6-dev`.

```sh
make                  # waferdeep (X11/GLX), waferdeep-headless (OSMesa), wd-test
make check            # unit tests
make check-sparc64    # needs sparc64-linux-gnu-gcc and qemu-sparc64
sh scripts/shots.sh   # screenshots and benchmarks with the headless build (shots/)
sh scripts/xinput-test.sh   # the X11 build under Xvfb, driven by xdotool
```

`docker/Dockerfile` has everything; `scripts/docker.sh 'make check'` runs a
command in it with this tree copied in (set `DOCKER_HOST`). The
`Wafer Deep` workflow runs all of these.

## Build for Windows

`build-win.sh` cross-builds `waferdeep.exe` for 64-bit Windows with
Debian's mingw-w64 (`gcc-mingw-w64-x86-64`, in `docker/Dockerfile`), on the
Win32 platform layer in `src/plat_win32.c`: a window with an OpenGL 1.1
context from `opengl32.dll` (WGL), raw mouse input while the pointer is
grabbed, and sound through WinMM's waveOut. The program is static and
imports only Windows' own DLLs (KERNEL32, USER32, GDI32, OPENGL32, WINMM
and msvcrt); the script fails if it imports anything else.

```sh
sh build-win.sh               # or: make windows
OUT=win scripts/docker.sh 'mkdir -p win && sh build-win.sh win/waferdeep.exe'   # in the container
```

The `Wafer Deep` workflow uploads it as the `waferdeep-windows` artifact.
Start it from a console to see the `-s` statistics and the other output
there. F11 or Alt+Enter switches to a borderless full screen; `-f` starts
in it. The frame rate cap is 20 unless `-r` (up to 60) raises it.

## Build on Solaris

With OpenWindows and Sun OpenGL installed (`SUNWxwinc`, `SUNWglh`,
`SUNWglrt`) and a GCC, from this directory or a CD:

```sh
sh build.sh /tmp/waferdeep    # CC picks the compiler; Solaris 10 has /usr/sfw/bin/gcc
/tmp/waferdeep
```

The program is 32-bit SPARC V8 and links libGL, libX11 and libm from
`/usr/openwin/lib`. Sound goes to `/dev/audio` (16-bit linear, mono, 16 kHz);
run `devfsadm -i audiocs` once if the device is missing.

## Cross build for Solaris 8 and 9/10

`cross/` builds both binaries on Linux with the repository's cross GCC 7.5.0
([../../toolchain](../../toolchain/README.md): `x75` for
`sparc-sun-solaris2.9`, which also runs on Solaris 10, and `x75s8` for
`sparc-sun-solaris2.8`) and puts them on a CD with the source:

```sh
# the toolchain sysroots plus OpenWindows, Sun OpenGL and the audio headers, taken
# from the install media with bsdtar (no mounts, no root)
sh cross/sysroot-x11.sh 9 $G/sysroot $W/sysroot-x11-sol9
sh cross/sysroot-x11.sh 8 $G/sysroot-sol8 $W/sysroot-x11-sol8
# with the toolchain tarballs unpacked in $W/tc (x75, x75s8)
W=$W sh cross/build-cd.sh $W/waferdeep.iso
```

The CD holds `build.sh`, `src/`, `README.md` and `bin/waferdeep-sol9` and
`bin/waferdeep-sol8`. The sysroots and the CD stay on the lab host: they
hold Sun's headers and libraries (the binaries link Sun's `values-Xa.o` and
`crt` start files).

## Lab

[solaris-ffb-waferdeep.py](../../scenarios/solaris-ffb-waferdeep.py) runs
the game on the emulated Creator3D: it adds the FFB driver and Sun OpenGL,
starts Xsun, takes four fixed-camera pictures (fog on and off must differ),
then plays from the keyboard alone and records the statistics.
`sol10-obp-ffb-waferdeep` in [matrix.py](../../matrix.py)
(`openboot-features`) builds the game in the guest with Solaris 10's GCC.
For Solaris 9, which has no compiler, give it the cross-built CD:

```sh
python3 lab.py run scenarios/solaris-ffb-waferdeep.py --out "$RUN" \
    --var TEMPLATE="$SOL9_DISK" --var ISO="$SOL9_DVD" --var PASSWORD="$PASSWORD" \
    --var BIOS=ultra5-obp-3.31.bin --var MEM=1024 --var WD_CD="$W/waferdeep.iso" --var WD_BIN=sol9
```

## License

GPL-3.0-only.
