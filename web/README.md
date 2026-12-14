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
| `Dockerfile` | the stages: Emscripten toolchain (Debian sid), QEMU's libraries (`scripts/build-deps.sh`), QEMU (`scripts/build-qemu.sh`), wisp's kernels (tier 1 and `kernel-fb`), the games disk (fbDOOM and Freedoom), firmware and xterm.js, the snapshots, the bundle |
| `build.sh` | `docker build --target dist` into `web/dist/` and a copy next to the page |
| `patches/` | the page's own QEMU patches, applied after pve-qemu's `wsh/` series, each with its reason at the top |
| `scripts/build-deps.sh`, `scripts/build-qemu.sh` | glib, pixman, libffi, pcre2, zlib, libfdt, then QEMU, for wasm64; `build-qemu.sh` also builds the native QEMUs the snapshots come from |
| `scripts/make-snapshot.py` | boots each machine in each mode on a native QEMU and saves it as a migration stream at its prompt (or at fbDOOM's title) |
| `scripts/clock-check.py` | the guest's clock against the wall clock with QEMU held up (`SIGSTOP`), natively, in every mode with a shell |
| `scripts/browser-check.mjs` | the page in a headless browser: `mandel`, the clock, and in the display modes the canvas, the keyboard and fbDOOM's frame rate |
| `tests/` | `machines.json`, the build and the page against each other |

## The patches

| Patch | Why |
| --- | --- |
| `emscripten-display.patch` | `-display emscripten`: the console's surface as RGBA in the module's shared memory for the page's canvas, and the page's keys (Linux key codes) and mouse into QEMU's input layer. Generic: written against plain upstream QEMU |
| `slavio-timer-missed-ticks.patch` | the SS-5's system timer makes up for ticks a late main loop missed, so the guest's clock keeps to the wall clock (the system timer only: an SMP kernel can't take a burst of the processors' own) |

`build-qemu.sh` applies them with `patch --fuzz=0` after the `wsh/` series taken from
`submodules/pve-qemu.patch`, so a change to that series can stop one from applying: the build
then fails at once with the patch's name. Refresh it against the series as it is (apply the
`wsh/` patches to QEMU 11.1.3, make the change, diff).

The QEMU and libffi versions are pinned and come from sid, so the `Dockerfile` takes sid from
snapshot.debian.org at a fixed date (`SID_SNAPSHOT`); move the date and the pins together.

## Machines and modes

`docs/public/browser-sparc/machines.json` describes each machine for the page and the snapshot
scripts alike. A machine with a `display` has display modes next to the serial shell:

| Machine | Display and keyboard | Modes |
| --- | --- | --- |
| SS-5 | cg3, 1024 x 768 at 8 bits; Sun keyboard and mouse on the ESCC | `fb` |
| sun4u | std VGA at 640 x 480; PS/2 on the EBus 8042 (`-prom-env ps2-mouse?=true`) | `fb`, `doom` |
| PC | std VGA at 640 x 480; PS/2 on the i8042 | `fb`, `doom` |
| Arm virt | none yet (the `minimal` device set has no bochs-display or virtio-keyboard) | |

`fb` boots `kernel-fb` with `wisp=shell` (a shell on the serial console and one on the screen),
`doom` starts fbDOOM from the games disk with `freedoom1.rsp -fps`. Each mode has its own snapshot
(`wisp-pc-fb-256m`, `wisp-pc-doom-256m`, ...): `make-snapshot.py ... <arch>/all` makes them all.
Doom runs at under one frame a second in the browser (the guide, "How fast"): it shows that the
machine works, and is the thing to measure a faster QEMU with, not a game to play.
The SS-5's `kernel-fb` is built for one CPU (`TIER_FB_UP=1`): the SMP one's per-processor ticks nest
until its stack runs out when the interpreter is too slow to finish one before the next.
The SS-5 has no `doom`: fbDOOM there needs the uClibc-ng toolchain of the `wisp-fb` release, and
the games disk here is built with Debian's glibc compilers (`FBDOOM_CROSS` in
`e2e/wisp/doom/build.sh`).
