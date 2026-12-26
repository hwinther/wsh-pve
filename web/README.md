# Browser SPARC: the build

The files behind the [Browser SPARC](../docs/src/content/docs/guides/browser-sparc.md) page
(`docs/public/browser-sparc/`): QEMU for WebAssembly, the firmware, wisp's kernels, the games disk
and the snapshots the page resumes from. Everything is built from Debian packages and this
repository by `web/Dockerfile`; the guide explains what runs and why.

```sh
web/build.sh                      # docker build; copies the files into docs/public/browser-sparc/
python3 -m unittest discover -s web/tests -v
```

| Path | What |
| --- | --- |
| `Dockerfile` | the stages: Emscripten toolchain (Debian sid), QEMU's libraries (`scripts/build-deps.sh`), QEMU (`scripts/build-qemu.sh`), wisp's kernels (tier 1 and `kernel-fb`), wshdemo (`e2e/3dfx/demo/build-wisp.sh`), the games disk (fbDOOM, Freedoom and wshdemo), firmware and xterm.js, the snapshots, the bundle |
| `build.sh` | `docker build --target dist` into `web/dist/` and a copy next to the page |
| `patches/` | the page's own QEMU patches, applied after pve-qemu's `wsh/` series, each with its reason at the top |
| `devices/` | `<target>.mak`: the devices of a target built without QEMU's default ones (Arm: the virt board and what its display modes attach); a device a mode in `machines.json` names has to be in it |
| `patches/wasm-tcg/` | the WebAssembly TCG backend (Kohei Tokunaga's series, forward-ported; its README), applied only with `TCG=wasm` |
| `scripts/build-deps.sh`, `scripts/build-qemu.sh` | glib, pixman, libffi, pcre2, zlib, libfdt, then QEMU, for wasm64; `build-qemu.sh` also builds the native QEMUs the snapshots come from |
| `scripts/make-snapshot.py` | boots each machine in each mode on a native QEMU and saves it as a migration stream at its prompt (or at fbDOOM's title, or in wshdemo's cube) |
| `scripts/clock-check.py` | the guest's clock against the wall clock with QEMU held up (`SIGSTOP`), natively, in every mode with a shell |
| `scripts/browser-check.mjs` | the page in a headless browser: `mandel`, the clock, and in the display modes the canvas, the keyboard, fbDOOM's frame rate and wshdemo's per part, and the sound: what the page's audio worklet puts out is recorded, and a known signal in it checked by `e2e/audio/wavcheck.py` |
| `tests/` | `machines.json`, the build and the page against each other |

## The patches

| Patch | Why |
| --- | --- |
| `emscripten-display.patch` | `-display emscripten`: the console's surface as RGBA in the module's shared memory for the page's canvas, and the page's keys (Linux key codes) and mouse into QEMU's input layer. Generic: written against plain upstream QEMU |
| `emscripten-sound.patch` | `-audiodev emscripten`: what the machine plays, in a ring buffer in the module's shared memory for the page's audio worklet. The guest is paced by QEMU's clock, never by the reader. Generic: written against plain upstream QEMU, after the display patch, whose `CONFIG_EMSCRIPTEN` it uses |
| `slavio-timer-missed-ticks.patch` | the SS-5's system timer makes up for ticks a late main loop missed, so the guest's clock keeps to the wall clock (the system timer only: an SMP kernel can't take a burst of the processors' own) |

`build-qemu.sh` applies them with `patch --fuzz=0` after two series of pve-qemu's: its `extra/`
patches (upstream fixes, from the `submodules/pve-qemu` commit this repository pins, so that
submodule has to be checked out; `web/build.sh` does it) and the `wsh/` series taken from
`submodules/pve-qemu.patch`. The `wsh/` patches are written against the package's tree and need the
`extra/` ones; pve-qemu's `pve/` and `bitmap-mirror/` patches are not applied. A change to those
series can stop a patch from applying: the build then fails at once with the patch's name. Refresh
it against the series as they are (apply `extra/` and `wsh/` to QEMU 11.1.3, make the change, diff).

**The TCG backend.** By default the modules run the guest's code with TCI, the interpreter.
`docker build --build-arg TCG=wasm` (`TCG=wasm` for `build-qemu.sh`, the `tcg` input of
`browser-sparc.yml`) applies `patches/wasm-tcg/` in the order of its `series` after the others and
configures without `--enable-tcg-interpreter`: a translation block that has run often enough becomes
a WebAssembly module of its own. The files keep their names, so a build is one or the other, and
`versions.txt` says which (`tcg: ...`). The native QEMUs that make the snapshots get the patches too
(they add two hooks to every TCG backend). TCG is not part of a migration stream, so a snapshot
loads into either build (the first measurements ran the Wasm-TCG modules from a TCI build's
snapshots); no two builds make byte-identical snapshots anyway. The guide's
"How fast" has the numbers. `--build-arg JOBS=<n>` limits the parallel jobs of each stage that compiles
the libraries, QEMU and the kernels.

The QEMU and libffi versions are pinned and come from sid, so the `Dockerfile` takes sid from
snapshot.debian.org at a fixed date (`SID_SNAPSHOT`); move the date and the pins together.

## Machines and modes

`docs/public/browser-sparc/machines.json` describes each machine for the page and the snapshot
scripts alike. A machine with a `display` has display modes next to the serial shell:

| Machine | Display, keyboard and sound | Modes |
| --- | --- | --- |
| SS-5 | cg3, 1024 x 768 at 8 bits; Sun keyboard and mouse on the ESCC; its own CS4231 | `fb`, `wshdemo` |
| sun4u | std VGA at 640 x 480; PS/2 on the EBus 8042 (`-prom-env ps2-mouse?=true`); AC97 | `fb`, `doom`, `wshdemo` |
| sun4u | Creator3D (`-vga ffb`, `QEMU,ffb.bin`) at 1152 x 900 in 24 bits; the Sun keyboard and mouse on the EBus su ports (`-machine sun-keyboard=on`); AC97 | `ffb`, `ffb-doom`, `ffb-wshdemo` |
| PC | std VGA at 640 x 480; PS/2 on the i8042; AC97 | `fb`, `doom`, `wshdemo` |
| Arm virt | `bochs-display` at 640 x 480 without its ROM (`romfile=`: there is no firmware to run it); `virtio-keyboard-pci` and `virtio-mouse-pci`; the games disk on `virtio-blk-pci` (`/dev/vda`); AC97 | `fb`, `doom`, `wshdemo` |

`fb` boots `kernel-fb` with `wisp=shell` (a shell on the serial console and one on the screen),
`doom` starts fbDOOM from the games disk with `freedoom1-sound.rsp -fps -slowsnd`, and `wshdemo` starts wshdemo
(`e2e/3dfx/demo`: the lit cube, the tunnel and the plasma through the software renderer
`e2e/3dfx/soft`, 320 x 240 shown at the largest integer scale) with `@/data/wshdemo-sound.rsp`
(`-player`; its options are in a file on the disk because the SS-5's OpenBIOS stops on some words,
`-nosound` for one, when they are on the kernel command line itself): it goes through its
three parts in turn for as long as it runs, shows its frame rate on the screen and prints
`WSHDEMO: FPS part=... fps=... ms=...` on the serial console about once a second; Space switches the
part, F hides the frame rate, Esc quits to the shell. sun4u's `ffb`, `ffb-doom` and `ffb-wshdemo`
are the same on its Creator3D: a mode with a `device` takes that entry of the display's `devices` in
place of the display's own name, size, keyboard, options and ROM, and its `kind` (`fb`, `doom` or
`wshdemo`) says which of the three it is, for the page, `make-snapshot.py`, `clock-check.py` and
`browser-check.mjs` alike. OpenBIOS runs the card's FCode since its patch 0054, Linux's `ffb`
driver needs wisp's `linux-patches/0002` for `write()` on `/dev/fb0` (and pve-qemu `wsh/0416` for
its byte stores), fbDOOM draws through the card's mapped 24-bit view (`e2e/wisp/doom/patches/08`) and wshdemo
stores into its mapped 32-bit view, which the model keeps as plain RAM (`e2e/3dfx/soft/fbdev.c`). On
the SS-5 it maps the cg3 the same way. The std VGA's framebuffer it writes with `write()`: `/dev/fb0`
belongs to a DRM driver there (`bochs`), and mapped, every page of every frame takes a write fault,
which is slower (cube / tunnel / plasma 3.14 / 1.78 / 2.61 frames a second mapped against 4.54 / 2.21 /
3.22 written on the PC, 2.25 / 1.16 / 1.92 against 2.58 / 1.29 / 2.22 on sun4u; `TCG=wasm`, the
page's scripts in Node, medians of three runs, 2026-12-26). Each mode has its own snapshot
(`wisp-pc-fb-256m`, `wisp-pc-doom-256m`, ...): `make-snapshot.py ... <arch>/all` makes them all.
Doom runs at under one frame a second in the browser with the interpreter, 11-14 on Arm virt with
`TCG=wasm` (the guide, "How fast"): it shows that the
machine works, and is the thing to measure a faster QEMU with, not a game to play.
The SS-5's `kernel-fb` is built for one CPU (`TIER_FB_UP=1`): the SMP one's per-processor ticks nest
until its stack runs out when the interpreter is too slow to finish one before the next. Arm virt's
has a 100 Hz tick (`TIER_FB_HZ100=1`): at arm64's 250 Hz the interpreter spent nearly all its time on
the ticks, and the guest stood still for up to minutes (the guide, "How fast").
The SS-5 has no `doom`: fbDOOM there needs the uClibc-ng toolchain of the `wisp-fb` release, and
the games disk here is built with Debian's glibc compilers (`FBDOOM_CROSS` in
`e2e/wisp/doom/build.sh`). wshdemo is static against the kernel's nolibc, so it is on the disk for
the SS-5 as well; its `wshdemo` mode has the games disk on the ESP's first target (`if=scsi`), and
its `fb` mode keeps running without one (`"disk": false`).

## Sound

A display's `sound` in `machines.json` names its sound device and its options, which refer to the
audiodev `snd0`. The page gives that `-audiodev emscripten`; `make-snapshot.py` gives it
`-audiodev none`: a migration stream has the card's state and nothing of the backend, so the snapshots
load either way. The serial shell has no sound (its kernel has no sound driver), so its machines and
snapshots are as they were.

`docs/public/browser-sparc/audio-worklet.js` plays the ring. Both sides only load and store shared
words. QEMU drops what doesn't fit, so with the sound off, the context suspended or the worklet stuck,
the machine runs as if it were played. (A tab in the background is slower with or without sound: the
browser runs QEMU's main loop once a second there.) The worklet converts QEMU's 44,100 Hz to
the browser's rate and bends that by up to 0.5% to follow QEMU's clock.

`browser-check.mjs` records the worklet's own output (`SOUND_DIR` keeps the WAV files, `SOUND=0`
leaves the sound checks out). wisp's `soundtest sig` has to pass `e2e/audio/wavcheck.py`: each
500 ms segment's frequency on both channels, the length, no gap over 2 ms. On the SS-5 Linux's
sun-cs4231 driver can stop on a busy host; the check then says `NOT CHECKED`, as it does for Doom on a
machine that draws less than a frame in five seconds.

Only `TCG=wasm` builds have sound: `versions.txt` then has the line `audiodev: emscripten`, which the
page looks for. The interpreter is too slow to mix it, so its snapshots are made with `SOUND=0`
(`make-snapshot.py`): no cards, wshdemo with `-nosound` and Doom silent.
