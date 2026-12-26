---
title: Browser SPARC
description: A SPARCstation 5 emulated in the browser, and wisp's other three machines (sun4u, PC, Arm virt), with QEMU built for WebAssembly and wisp's Linux shell on the serial console and wisp's framebuffer on a canvas
---

[Browser SPARC](/browser-sparc/) runs QEMU in the page: by default a SPARCstation 5
(`qemu-system-sparc`) with OpenBIOS as its firmware runs [wisp](/guides/wisp/), the tiny test
system, with `wisp=shell` on its command line, and wisp's shell answers on the serial console in a
terminal (xterm.js). Type `help`, `info`, `bench`, `mandel` or `banner`; `poweroff` turns the
machine off and Restart starts it again. Nothing is sent anywhere: the page downloads its files and
runs them locally.

The buttons above the terminal pick one of wisp's other machines instead, the same ones its CI
boots (`?arch=` in the address):

| Machine | `?arch=` | QEMU | Firmware |
| --- | --- | --- | --- |
| SPARCstation 5 (the default) | `sparc32` | `qemu-system-sparc -M SS-5`, 128 MB | OpenBIOS |
| Sun Ultra class (sun4u) | `sparc64` | `qemu-system-sparc64 -M sun4u`, 256 MB | OpenBIOS |
| PC | `x86_64` | `qemu-system-x86_64 -M pc`, 128 MB | SeaBIOS |
| Arm virt | `aarch64` | `qemu-system-aarch64 -M virt -cpu cortex-a57`, 256 MB | none: QEMU loads the kernel |

Each machine is a QEMU of its own, so the SS-5's page downloads only the SS-5's files, as before.
The shell is the same on all four (built per architecture); `info` shows which one runs.

A second row of buttons picks the mode (`?mode=`):

| Mode | `?mode=` | Machines | What it is |
| --- | --- | --- | --- |
| Serial shell (the default) | | all four | The shell above, in the terminal alone |
| Framebuffer | `fb` | all four | wisp's framebuffer kernel with a second shell on the machine's own screen, a canvas next to the terminal, and its own keyboard. Try `fbtest` (colour bars), `mandel fb` or `keytest` at either prompt |
| Doom | `doom` | sun4u, PC, Arm virt | fbDOOM with Freedoom: Phase 1, resumed at its title screen, with its sound effects (see "How fast" for its speed) |
| Creator3D | `ffb` | sun4u | The framebuffer mode on sun4u's Creator3D (FFB) in the UPA slot instead of the std VGA: 1152 x 900 in 24 bits, with the Sun keyboard and mouse |
| Creator3D Doom | `ffb-doom` | sun4u | Doom on the Creator3D, at 3x (960 x 600) |
| wshdemo | `wshdemo` | all four | wshdemo (`e2e/3dfx/demo`, the 3dfx guide's demo) through its software renderer: a lit cube, a tunnel and a plasma, 10 s each, round and round, drawn at 320 x 240 and shown at 2x (3x on the SS-5's cg3, through a 6x7x6 colour cube with a dither). Its frame rate is in the corner and on the serial console once a second: the speed test (see "How fast"). Space: next part, F: frame rate on or off, M: music on or off, Esc: the shell |
| Creator3D wshdemo | `ffb-wshdemo` | sun4u | wshdemo on the Creator3D, at 3x (960 x 720) |

Click the screen to type on the machine's keyboard, and the terminal to type on the serial line.
"Capture the mouse" hands the pointer to the machine until Esc. The screens are the SS-5's cg3
(1024 x 768, 8 bits) with a Sun Type 5 keyboard, the std VGA (640 x 480) with a PS/2 keyboard on
sun4u and the PC, a `bochs-display` (640 x 480) with a virtio keyboard and mouse on Arm virt's PCI
Express bus, and sun4u's Creator3D (1152 x 900, 24 bits) with a Sun Type 5 keyboard and mouse
on the EBus su ports (`-vga ffb -machine sun-keyboard=on`, as an Ultra 10 with the card and as
qemu-server sets it). OpenBIOS runs the card's FCode (`QEMU,ffb.bin`) since its patch 0054; Linux's
`ffb` draws the console with the card's FBC, fbDOOM draws through the card's 24-bit view, which
it maps as an X server does (`e2e/wisp/README.md`, "On the Creator3D"), and wshdemo stores into
the card's 32-bit view, mapped the same way (`e2e/3dfx/soft/fbdev.c`).

The page only runs free software: QEMU, OpenBIOS, SeaBIOS, wisp's Linux kernel and shell, fbDOOM
and Freedoom. No
Sun PROM, Sun disk or other Sun or Oracle software is part of it, and none ever will be.

## What runs

| File | Size | What it is |
| --- | --- | --- |
| `qemu-system-sparc.wasm`, `.js` | 13.0 MB, 0.4 MB | Upstream QEMU 11.1.3 with this project's patches (pve-qemu's `wsh/` series: all of them apply to upstream as they are) and the page's own `web/patches/` (see "How fast"), built with Emscripten for a wasm64 host. QEMU has no code generator for WebAssembly, so it runs the guest's code with TCI, its TCG interpreter (a build with `TCG=wasm` uses an out-of-tree one instead: "How fast") |
| `qemu-system-sparc64.wasm`, `.js` | 18.6 MB, 0.4 MB | The same for sun4u |
| `qemu-system-x86_64.wasm`, `.js` | 36.3 MB, 0.4 MB | The same for the PC (every x86 board and device QEMU builds by default) |
| `qemu-system-aarch64.wasm`, `.js` | 27.1 MB, 0.4 MB | The same for Arm, with the virt board and the devices of its display modes only (`web/devices/aarch64-softmmu.mak`: all of Arm's boards made it 52 MB) |
| `openbios-sparc32`, `openbios-sparc64` | 0.4 MB, 1.6 MB | OpenBIOS from the published `pve-qemu-kvm` package, the firmware a PVE sparc VM uses |
| `bios-256k.bin`, `linuxboot_dma.bin`, `kvmvapic.bin` | 0.3 MB | SeaBIOS and the option ROMs QEMU's PC loads (for `-kernel`, and the APIC's), from the same package |
| `qemu-cgthree.bin`, `qemu-ffb.bin`, `vgabios-stdvga.bin` | 1 KB, 2 KB, 39 KB | The displays' ROMs, from the same package: the cg3's and the Creator3D's FCode and the std VGA's BIOS (display modes only) |
| `wisp-<arch>-kernel` | 1.3-3.1 MB | wisp's tier-1 kernel per architecture: Linux 7.3 `tinyconfig` with a one-program initramfs (PID 1 built with nolibc) |
| `wisp-<arch>-kernel-fb` | 3.6, 4.9, 2.1, 4.9 MB | The framebuffer kernel for the display modes of the SS-5, sun4u, the PC and Arm virt: the display, keyboard, disk and sound drivers on top |
| `wisp-games.squashfs` | 18.2 MB | The games disk (Doom and wshdemo modes only): fbDOOM for sun4u, the PC and Arm virt, Freedoom 0.13.0, and wshdemo for all four (`e2e/3dfx/demo`, GPL-3, about 0.2 MB each). `fbdoom-source.tar.gz` is fbDOOM's source (GPL-2.0) |
| `wisp-ss5-128m`, `wisp-sun4u-256m`, `wisp-pc-128m`, `wisp-virt-256m` `.state` and `.log` | 4.8, 14.3, 12.9, 9.7 MB | Each machine saved at wisp's first prompt, and the console output up to there (see below) |
| `wisp-ss5-fb-128m`, `wisp-sun4u-fb-256m`, `wisp-pc-fb-256m`, `wisp-virt-fb-256m`, `wisp-sun4u-ffb-256m` | 6.9, 18.6, 18.1, 13.5, 19.7 MB | The same for the framebuffer mode (the last on the Creator3D) |
| `wisp-sun4u-doom-256m`, `wisp-pc-doom-256m`, `wisp-virt-doom-256m`, `wisp-sun4u-ffb-doom-256m` | 47.1, 44.1, 42.4, 64.3 MB | The machine with fbDOOM at its title screen (the last on the Creator3D) |
| `wisp-ss5-wshdemo-128m`, `wisp-sun4u-wshdemo-256m`, `wisp-pc-wshdemo-256m`, `wisp-virt-wshdemo-256m` | 14.7, 28.4, 27.2, 24.7 MB | The machine with wshdemo running in its cube |
| `machines.json` | 4 KB | The machines' QEMU options, firmware and kernel, read by the page and by the build's snapshot scripts |
| `xterm.js`, `xterm.css` | 0.3 MB | The terminal, from Debian's `libjs-xterm` 5.5.0 |
| `audio-worklet.js` | 6 KB | The sound's player on the browser's audio thread (see "The sound") |
| `coi-sw.js` | 2 KB | A service worker that makes the page cross-origin isolated (see below) |

The WebAssembly modules and the snapshots compress well: gzip takes the four modules to 4.9, 6.8,
8.3 and 8.5 MB, the serial shells' snapshots to 1.3-2.5 MB, the framebuffer ones to 2.0-4.2 MB and
Doom's to 12-13 MB (the Creator3D's: 3.1 and 12.9 MB). All the files together are 587 MB; a page
downloads only its own machine's and mode's.

On the SS-5, QEMU starts as

```sh
qemu-system-sparc -M SS-5 -bios /fw/openbios-sparc32 -m 128 -nodefaults -display none -monitor none \
  -chardev pipe,id=console,path=/dev/wsh-serial -serial chardev:console \
  -kernel /wisp/wisp-sparc32-kernel -append "console=ttyS0 wisp=shell" \
  -incoming file:/snap/state
```

and the other machines the same way with their own `-M` and firmware from `machines.json` (the
PC with `-L /fw -bios /fw/bios-256k.bin`, Arm with no firmware and `console=ttyAMA0`). The
firmware, the kernel and the snapshot are written into Emscripten's in-memory file system first.
Arm virt's display modes add `-device bochs-display,xres=640,yres=480,romfile= -device
virtio-keyboard-pci -device virtio-mouse-pci` and the games disk with `-drive ...,if=virtio`: the
display is a plain linear framebuffer that Linux's `bochs` driver sets up by itself, so it needs no
firmware and no video ROM (`romfile=` leaves it out).

**The snapshot.** Booting under the interpreter takes minutes in a browser (most of it in
OpenBIOS on the SS-5). So the build boots each machine once on a native QEMU, compiled from exactly
the same sources and patches, waits for wisp's prompt and saves the machine with a migration
(`web/scripts/make-snapshot.py`). The page loads that with `-incoming`, shows the saved console
output, and presses Enter for a fresh prompt: the machine runs within a second or two. The "Boot
from the firmware instead" link (`?cold`) skips the snapshot and boots.

The sun4u snapshot needed a fix in QEMU: its sabre host bridge had no migration state at all, so a
resumed machine came back with every interrupt mapping register disabled and the serial console
never answered. pve-qemu's `wsh/0133` migrates the sabre's interrupt state, the sun4u IOMMU, the
PCI configuration space of the ebus and of the sabre's own function, and the sparc64 CPU's SOFTINT
and interrupt vector (it began as a patch of this page's own, and PVE's snapshots and migrations of
sun4u VMs need it as well). The PC and Arm virt machines migrate as they are.

Since sun4u sets up its PROM before its RAM (2026-12-17, OpenBoot's default), its RAM is not at
QEMU's RAM address 0, and two more fixes were needed for its snapshots, both in PVE's sun4u VMs
too: `wsh/0418`, in QEMU's migration code (TCG was told the pages of a block were clean at the
block's offset instead of its address, and the assertion that checks the range aborted QEMU at the
first pass), and `wsh/0419`, in the simba PCI bridges (the APB maps cleared the read-only type
bits of the prefetchable window, so the saved machine failed to load: `Bad config data: i=0x24`).

**The serial console.** `/dev/wsh-serial` is a character device the page registers in
Emscripten's file system. The file system lives on the page's main thread and QEMU's threads reach
it through proxied system calls, so the device's handlers run next to the terminal: QEMU's
`write()` goes to xterm.js, `read()` takes what was typed, and `poll()` says whether input is
waiting. QEMU's main loop sleeps in `poll()` and typing wakes it, so an idle machine costs little.
The guest's line discipline does the echo and the line editing (Backspace, Ctrl-U, Ctrl-W, Ctrl-C).
What is typed before wisp's first prompt waits in the page and goes to the guest at that prompt:
the snapshot's transcript shows a prompt before QEMU has started, and keys sent then reached the
serial port before loading the snapshot replaced its state, so the shell lost the first of them.

**The screen and the keyboard.** In a display mode QEMU runs with `-display emscripten`, a small
display backend the page brings (`web/patches/emscripten-display.patch`). QEMU's main loop runs in a
worker, and its memory is one `SharedArrayBuffer`, so the two sides only share a block of it: QEMU
keeps an RGBA copy of the machine's screen and the rectangle that changed, and the page copies that
rectangle to the canvas on every animation frame. The other way, the page writes key presses (as Linux key
codes), mouse motion and buttons into a ring that QEMU empties 33 times a second into the machine's
own keyboard and mouse. The snapshots are taken with the same display devices and no display
backend, which a migration stream doesn't record.

**The sound.** The machines of the display modes have a sound card: the SS-5 its own CS4231, the other
three an AC97, which wisp's framebuffer kernels have drivers for on all of them. The Sound button
above the screen plays it; browsers allow sound only after a click, so it is off until then. QEMU
runs with `-audiodev emscripten`, a small audio driver the page brings
(`web/patches/emscripten-sound.patch`). It writes what the guest plays into a ring buffer in the
module's shared memory, and an AudioWorklet (`audio-worklet.js`) on the browser's audio thread reads
it from there and converts it from QEMU's 44,100 Hz to the browser's rate. Neither side ever waits for the other. The
guest's card runs on QEMU's clock and what doesn't fit in the ring is dropped, so the machine runs
the same with the sound on, off, or with an audio thread that has stopped. The two clocks drift
apart, so the worklet bends the rate by up to half a per cent to keep 0.12 s in hand, more (up to
0.4 s) once the ring has run dry.

An emulated machine that takes 100 ms or more for a frame can't mix its sound once a frame, as games
do: the sound would stop between the frames. So wshdemo mixes its music in a process of its own
(`-player`) into 0.74 s of buffer, and fbDOOM (`-slowsnd`) keeps about two frames' time in its
buffer. Doom's effects therefore come up to half a second late, and the music follows the picture by up to a second.
On the SS-5 the music is at 11,025 Hz: Linux's driver for the CS4231 (`sun-cs4231`) can stop for good
when the CPU serves its interrupts a buffer late, and a quarter of the rate makes its 32 KB last four times
as long, 0.74 s. The player opens the device again when it happens all the same. `soundtest` in the SS-5's
framebuffer shell has no such care: on a busy computer it can end with an error (`errno=5`), or hang when the
tab is in the background.

The interpreter's build (`TCG=tci`) has no sound: mixing the music takes nearly all of its time, and a
frame of wshdemo on the PC then takes about a minute. `versions.txt` says `audiodev: emscripten` in
a build with sound; without that line the page hides the button and starts the machines without
their cards, which their snapshots don't have then either.

Measured 2026-12-26 in headless Chromium on a quiet host, in two rounds of every check: the worklet's
output has the signature at 22,050 and 44,100 Hz (11,025 and 22,050 on the SS-5) at 4.00 s for 4 s,
with no gap over 0.2 ms, and the music plays without a silent stretch on every machine. The guest
mixes the music whether the button is on or off, and that costs wshdemo frames, against the same build
without sound:

| Cube / tunnel / plasma, frames a second | Without sound | With sound (two runs) |
| --- | --- | --- |
| SS-5 | 4.7 / 1.9 / 3.3 | 2.1 / 1.6 / 3.1 and 4.1 / 1.5 / 3.1 |
| sun4u | 3.6 / 1.8 / 2.8 | 3.4 / 1.8 / 2.9 and 3.5 / 1.8 / 2.8 |
| PC | 6.8 / 3.1 / 5.1 | 6.2 / 2.7 / 4.6 and 5.0 / 2.4 / 3.8 |
| Arm virt | 11.6 / 5.4 / 9.3 | 11.7 / 5.2 / 8.8 and 11.4 / 5.3 / 9.1 |

In a tab in the background the browser runs the page's timers once a second, and QEMU's main loop with
them. A program that waits for the sound card slows down with it then; wshdemo's frames don't.

**Cross-origin isolation.** QEMU runs its threads (main loop, vCPU) as Web Workers sharing one
`SharedArrayBuffer`, which browsers allow only in a page served with the
`Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`
headers. GitHub Pages can't send headers, so on the first visit the page registers `coi-sw.js`, a
service worker that adds them to every response within `/browser-sparc/`, and reloads once. A
server that sends the headers itself needs no service worker; the page skips it when it is
already isolated.

**Browsers.** It needs WebAssembly with 64-bit memory (Memory64) and threads. It was tested with
Chromium; current Chrome, Edge and Firefox have both.

## How fast

The serial shell, measured with headless Chromium 156 on a desktop PC (a 16-vCPU virtual machine),
the page served from `localhost`:

| | SS-5 (sparc32) | sun4u (sparc64) | PC (x86_64) | Arm virt (aarch64) |
| --- | --- | --- | --- | --- |
| From the snapshot to a running prompt, after QEMU starts | 1.8-2.2 s | 1.7 s | 1.6 s | 3.8 s |
| Boot from the firmware (`?cold`) to the prompt | 167 s: OpenBIOS's first line at 16 s, Linux starts at 125 s | 175 s: OpenBIOS at once, Linux at 94 s | 80 s: SeaBIOS (silent on the serial line), Linux at 65 s | 15 s: Linux at 7 s |
| `bench` (4,096 rounds of the CRC loop), wall time | 47 s | 36 s | 39 s | 37-44 s |
| `mandel`, wall time with its output | 9.6-10.9 s | 1.3-1.4 s | 0.6 s | 1.1-1.2 s |
| Guest clock against the wall clock, idle / page thread busy | 0.98-1.00 / 1.00 | 1.00 / 1.00 | 0.95-1.00 / 0.99-1.00 | 0.99-1.00 / 1.00 |

`mandel`'s 20 rows match `e2e/wisp/tests/mandel.txt` on all four, and `bench`'s own time is within
1.5% of the wall clock. The SS-5's `mandel` is slow because the terminal's drawing keeps the
page's thread busy while it prints and the guest then works through the timer ticks it was owed
(below); the other machines print the same rows in about a second. The Arm machine takes longer
from its snapshot to the prompt (the time from the restore to the answer to the first Enter); it
boots fastest, with no firmware. Under TCG in the published package `bench` takes 0.34-0.37 s, so the guest
runs about 100 times slower than QEMU's TCG on a PC, and about 5 times slower than QEMU's
interpreter built natively (`SPARC.md`, "TCI (QEMU's TCG interpreter)"): the interpreter compiled
to WebAssembly with 64-bit memory and Asyncify. Output and input are immediate once the machine is
idle.

The display modes, measured with headless Chromium 156 on a 14-vCPU virtual machine (Core i9-9900K),
the page served from `localhost`:

| | SS-5 | sun4u | PC |
| --- | --- | --- | --- |
| Framebuffer: from the snapshot to a running prompt, after QEMU starts | 1.8 s | 1.8 s | 1.7 s |
| Doom: from the snapshot to its first line | | 2.4-4.0 s | 2.7-3.3 s |
| Doom, a frame in the demo after the title (median) | | 2.6 s | 0.94 s |
| Doom, a frame in a started game (median) | | 2.2 s | 0.80 s |
| Doom, frames per second over a minute, demo / game, with one level load in each | | 0.33 / 0.34 | 0.85 / 0.94 |
| Doom, the longest wait without a frame (loading a level) | | 13-17 s | 7-18 s |
| Canvas redraws per second while Doom runs | | 9 | 11-12 |

sun4u's Creator3D modes, measured 2026-12-23 the same way (headless Chromium from Playwright
1.64.1, the same 14-vCPU virtual machine; sun4u's std VGA in the same run for comparison):

| | sun4u std VGA (640 x 400, 2x) | sun4u Creator3D (960 x 600, 3x) |
| --- | --- | --- |
| Framebuffer: from the snapshot to a running prompt, after QEMU starts | | 2.1 s |
| Framebuffer: `fbtest` (Linux's `write()` on `/dev/fb0`) | | 105 s |
| Doom: from the snapshot to its first line | | 6.6 s |
| Doom, a frame in the demo after the title (median) | 3.4 s | 4.0-5.1 s |
| Doom, a frame in a started game (median) | 3.0 s | 7.2 s |
| Doom, frames per second over a minute, demo / game | 0.24 / 0.23 | 0.14 / 0.09-0.10 |
| Doom, the longest wait without a frame | 18-23 s | 16-30 s |

On the Creator3D a frame has 2.25 times the pixels, and each one fbDOOM stores through the card's
24-bit view is an access to a device in QEMU, where the std VGA's frame is copied into RAM. Linux's
`write()` on the card goes a byte at a time, so `fbtest` takes almost two minutes there; fbDOOM maps the view
instead and stores whole pixels, only those that changed.

So under the interpreter Doom runs, with the right picture and the keyboard working, at about a frame a second on the PC and
one every two to three seconds on sun4u: a demonstration, not a game. The same fbDOOM holds 60-70
frames a second at its title in the native QEMU that makes the snapshot. The canvas is redrawn more
often than Doom finishes a frame because a frame arrives in pieces: the guest takes long enough to
write it that several screen refreshes catch it half way.

The framebuffer shell is quick enough to use, and what it draws is exact: `fbtest`'s colour bars are
on the canvas pixel for pixel on every machine, `keytest` reports the machine's own keyboard and
the keys pressed on the canvas, and `mousetest` the captured mouse's motion and buttons.

**Arm virt's display modes** came later (2026-12-26) and are measured with both builds, the
interpreter's and the WebAssembly backend's (next section): headless Chromium 156 (Playwright 1.64.1)
in a container on 8 of the 14 vCPUs of the same virtual machine, other jobs on the rest (load
average 1.4-2.9), three runs each.

| Arm virt (bochs-display, 640 x 480) | TCI | WebAssembly |
| --- | --- | --- |
| Framebuffer: from the snapshot to a running prompt, after QEMU starts | 3.9-4.2 s | 1.1-1.3 s |
| Framebuffer: `fbtest` | 5.4-6.5 s | 0.9-1.1 s |
| Doom, wshdemo: from the snapshot to the first line | 1.4-1.6 s, 2.1-2.2 s | 1.3-1.5 s, 1.4-1.5 s |
| Doom, frames per second, demo / game | 0.57-0.61 / 0.63-0.65 | 11.1-11.5 / 11.6-14.2 |
| Doom, a frame in a started game (median) | 1.1-1.2 s | 0.07-0.09 s |
| Doom, the longest wait without a frame | 18-19 s | 0.6-0.9 s |
| wshdemo, frames per second, cube / tunnel / plasma | 0.67-0.69 / 0.27-0.30 / 0.49-0.53 | 11.2-11.9 / 5.1-5.5 / 8.9-9.5 |

Under the interpreter it is about as fast as the PC, and with the WebAssembly backend the fastest of
the four machines. Its framebuffer kernel ticks 100 times a second instead of arm64's usual 250
(`TIER_FB_HZ100=1` in `web/Dockerfile`). At 250 the same kernel stood still under the interpreter for
up to four minutes at a time, and took 71 s instead of 25 to boot even without a display: every tick
reads and writes the interrupt controller and the timer, each access leaves the interpreter, and the
ticks took nearly all of its time. The WebAssembly backend kept up with 250 as well.

### With the WebAssembly code generator (`TCG=wasm`)

The numbers above are the interpreter's. A build with `--build-arg TCG=wasm` (`web/README.md`) uses
Kohei Tokunaga's WebAssembly TCG backend instead (`tcg/wasm64`, version 4 of his series for upstream
QEMU, not merged; `web/patches/wasm-tcg/README.md` has where it comes from and what changed for this
tree). QEMU then translates a guest block to TCI bytecode and to a small WebAssembly module at once:
the block runs in the interpreter until it has run 50 times (1,500 in the measurements of 2026-12-24
and 2026-12-25 below; "wshdemo" has what the change gave), and from then on as its own module,
compiled by the browser. Memory accesses take QEMU's TLB fast path inside the module.

Measured 2026-12-24 with headless Chromium 156 (Playwright 1.64.1) on a 14-vCPU virtual machine
(Core i9-9900K), the page served from `localhost`, every check of `browser-check.mjs` with `BENCH=1
COLD=1`: the build as it is (TCI), the same build linked with `-O3` (the series' patch 30, below), and
the WebAssembly backend, all three built from the same tree. Each number is the median of three runs (five for the WebAssembly backend),
with the same snapshots. Every check passed in every run, on all four machines and in every mode.

| | SS-5 | sun4u | PC | Arm virt |
| --- | --- | --- | --- | --- |
| `bench`, TCI / TCI `-O3` / WebAssembly | 35.8 / 31.6 / 3.0 s | 30.0 / 20.7 / 3.1 s | 35.8 / 27.0 / 3.3 s | 38.7 / 27.2 / 2.0 s |
| Boot from the firmware to the prompt (`?cold`) | 136 / 124 / 18.5 s | 143 / 119 / 20.4 s | 60 / 44 / 17.5 s | 12.3 / 9.7 / 7.8 s |
| of which until Linux starts | 102 / 96 / 9.9 s | 79 / 66 / 8.8 s | 47 / 34 / 7.9 s | 6.4 / 5.0 / 4.0 s |
| From the snapshot to a running prompt, any of the three | 0.7-0.9 s | 0.6-0.8 s | 0.5-0.8 s | 0.6-1.3 s |
| `fbtest`, framebuffer mode | 5.1 / 3.7 / 2.1 s | 3.3 / 2.6 / 1.4 s (Creator3D: 102 / 82 / 56 s) | 3.7 / 2.4 / 0.8 s | |

| Doom, TCI / TCI `-O3` / WebAssembly | sun4u std VGA | sun4u Creator3D | PC |
| --- | --- | --- | --- |
| Frames per second, demo after the title | 0.27 / 0.33 / 0.87 | 0.14 / 0.22 / 0.31 | 0.66 / 1.11 / 4.5 |
| Frames per second, a started game | 0.22 / 0.32 / 1.26 | 0.06 / 0.07 / 0.73 | 0.60 / 1.11 / 6.6 |
| A frame in the game (median) | 2.6 / 1.8 / 0.46 s | 26 / 22 / 0.62 s | 0.83 / 0.54 / 0.14 s |
| The longest wait without a frame | 18 / 15 / 9.6 s | 26 / 22 / 9.7 s | 16.7 / 12.5 / 1.2 s |

So the compute loop runs 10-19 times faster than under the interpreter, a boot from the firmware 7
times faster on the sparc machines (OpenBIOS and Linux both), and Doom on the PC goes from a frame
a second to six or seven, a frame in 0.13-0.15 s: slow, but a game. On sun4u it gets to one to
three frames a second with the std VGA (below) and under one on the Creator3D, where every pixel
fbDOOM stores is still an access to a device. The resumed snapshots were already quick and stay so.

**Doom varies with the host's load, more than under the interpreter.** In the slow runs Doom fell to
1.9-2.8 frames a second on the PC and 0.3-0.5 on sun4u, near the interpreter's numbers, while
`bench` mostly stayed within 10%; another job shared the VM then (a load average of 4-6 on its 14
vCPUs where it was recorded). On the idle VM sun4u's Doom held 2.3-2.8 frames a second in a game in
three runs (two of them sun4u's display modes alone), the PC's 7.6-8.0. A build that prints the
backend's own counters showed it isn't the limit of 12,000 modules: two minutes into sun4u's Doom
about 5,000 exist and 98-99% of the blocks QEMU enters run as modules. That leaves the browser's own
compiler, which compiles each module quickly first and optimises it later on background threads, as
the likely cause; this is not measured.

**Size and memory.** The modules are smaller: 7.8, 11.0, 13.1 and 14.3 MB (gzip 2.3, 3.2, 3.7 and
3.3 MB) against the published 13.6, 19.5, 36.5 and 26.8 MB (gzip 5.1, 7.2, 8.4 and 8.4). That is not
the backend: its patch 30 passes `-O3` to Emscripten's link step as well, so Binaryen optimises the
module after Asyncify has instrumented it, and that alone makes the interpreter's modules as small
(7.4, 10.6, 12.9, 14.1 MB) and `bench` 1.1-1.5 times faster (the middle numbers above). The
browser, sampled every 10 s through the checks (Chromium and the page's server, without the files
in the page cache), used a median of 0.95 GB with the WebAssembly backend against 0.82 GB with the
interpreter, 1.3 GB at the 90th percentile with either, at most 1.6 GB.

**The guest's clock.** It keeps to the wall clock on all four (`info`'s uptime, `bench`'s time).
Builds before `web/patches/slavio-timer-missed-ticks.patch` let the SS-5's fall behind, about 3
times in the first measurements, and almost stop while the page was busy: Linux on the SS-5 counts
the system timer's 100 Hz interrupts to keep time, and QEMU raised the next one only when its main
loop came round. That loop sleeps in `poll()`, whose timeout Emscripten runs as a `setTimeout()` on
the page's main thread, so anything else on that thread (the terminal, the browser) wakes it late,
the timer then runs several periods at once, and all but one of their interrupts were lost. The
patch counts them and raises the interrupt again each time the guest clears it, so a late main loop
now delivers the ticks in a burst; natively nothing changes. Right after such a busy spell the SS-5's
shell takes a few seconds to answer while the guest works through the ticks it was owed.

The other three needed nothing: their Linux keeps time from a clock it reads rather than from
interrupts it counts (sun4u's `%stick`, the PC's TSC, Arm's generic timer), and QEMU computes those
from its virtual clock, which follows the host's, so a late main loop only delays their timer
interrupts.

The build checks it: `clock-check.py` holds up each native QEMU with `SIGSTOP`, and the workflow
runs every machine in headless Chrome with its main thread kept busy and checks `mandel` there too
(`web/scripts/browser-check.mjs`).

The SS-5's framebuffer kernel is wisp's `kernel-fb` built for one CPU. The usual one is an SMP
kernel, for the SS-10 and SS-20 as well, and takes a second tick from each processor's own timer.
Its handler can be interrupted by the next tick before it has left the stack, and the interpreter in
a browser can be too slow to finish one in the 10 ms between them: the ticks nested until the
kernel's stack ran out and QEMU stopped. The patch makes up for the system timer's ticks only, the
ones Linux counts, so that it doesn't do the same to an SMP kernel.

### wshdemo

wshdemo (the `wshdemo` mode) draws everything with the emulated CPU: a software renderer
(`e2e/3dfx/soft`) fills a 320 x 240 frame with textured, lit, fogged and blended triangles, converts
it for the display and writes it to `/dev/fb0`. It has no files to load and no waits of its own, so
its frame rate is a speed test of the emulator; it prints `WSHDEMO: FPS part=... fps=... ms=...` on
the serial console about once a second (once a frame when a frame takes longer) as well as showing
it on the screen. Each part runs for 10 s of the guest's time, round and round.

Measured 2026-12-25 with headless Chromium 156 (Debian's `chromium`, driven by Playwright 1.64.1) in
a container on a 14-vCPU virtual machine (Core i9-9900K), the page served from `localhost`, with
`MODES=wshdemo browser-check.mjs`, three runs each of a TCI and a `TCG=wasm` build made from the
same tree with `web/Dockerfile`. The check resumes the snapshot (taken in the cube), waits for the
cube, the tunnel, the plasma, the cube and the tunnel again, and takes each part's frame rate over
its first whole turn after the one it was resumed in, from the frame times on the FPS lines, less
each turn's first line. Frames a second, the median of three runs:

| TCI / WebAssembly | SS-5 (cg3, 8 bits, 3x) | sun4u (std VGA, 2x) | PC (std VGA, 2x) |
| --- | --- | --- | --- |
| Cube | 0.27 / 2.54 | 0.40 / 3.17 | 0.56 / 4.13 |
| Tunnel | 0.12 / 1.43 | 0.17 / 1.62 | 0.21 / 2.33 |
| Plasma | 0.21 / 2.44 | 0.33 / 2.81 | 0.45 / 3.17 |

So a frame takes 2-8 s under the interpreter and 0.25-0.7 s with the WebAssembly backend, 7-12 times
faster, more in the tunnel (its fog and blending, per pixel) than in the cube. The runs agreed within
10% except the SS-5's cube (0.22-0.27 and 2.2-2.9). The native QEMU (TCG on the same host) that makes
the snapshots shows 62, 68-75 and 105-110 frames a second in the cube on the SS-5, sun4u and the PC
(on the transcript the page shows before it resumes), so the browser runs this 22-26 times slower
than native TCG with the WebAssembly backend and 180-230 times with the interpreter. The SS-5 is the slowest of the three: its frame is
dithered into the cg3's 256 colours and shown at 3x, 960 x 720, where the others show it at 2x.
The workflow's checks print the same numbers for its runner (`wshdemo frames`).

sun4u's Creator3D (`ffb-wshdemo`, 3x, 960 x 720) keeps up with its std VGA although it shows 2.25
times the pixels. wshdemo maps the card's 32-bit view, as an X server does, and stores each pixel
there; QEMU's model keeps that view as plain RAM (`e2e/3dfx/soft/fbdev.c`). Measured on 2026-12-25
in the same way, frames a second:

| Cube / tunnel / plasma | sun4u Creator3D (3x) | sun4u std VGA (2x), same runs |
| --- | --- | --- |
| TCI, the VM above (median of three runs) | 0.40 / 0.18 / 0.33 | 0.42 / 0.18 / 0.33 |
| WebAssembly, the workflow's runner (one run) | 3.44 / 2.12 / 3.01 | 3.78 / 2.21 / 3.29 |
| Native TCG, the snapshot's transcript | 49-50 in the cube | 63-64 in the cube |

Before that, wshdemo wrote each frame to `/dev/fb0`, which Linux's `ffb` driver passes to the card's
24-bit view a byte at a time, each byte an access to a device in QEMU. A frame then took 160-165 s
under the interpreter, 100-200 s with the WebAssembly backend (on a busy host) and about 1.1 s in a
native QEMU, in every part alike. With the WebAssembly backend the VM above was shared with other
jobs during these measurements, and its numbers varied too much to give.

**Compiling blocks earlier (2026-12-26).** The WebAssembly backend made a block a module after 1,500
runs; now after 50 (`web/patches/wasm-tcg/README.md`). Frames a second in Chrome on the workflow's
runner, `TCG=wasm`. GitHub's runners come in two speeds, told apart by how long the build takes, and
these three runs were all on the slower one (two runs before, one after):

| Cube / tunnel / plasma | 1,500 runs | 50 runs |
| --- | --- | --- |
| PC | 3.04-3.07 / 1.81-1.84 / 2.31-2.33 | 3.97 / 2.06 / 2.91 |
| SS-5 | 2.42-2.49 / 1.18-1.24 / 1.89-1.95 | 2.39 / 1.25 / 1.91 |
| sun4u, std VGA | 2.57-2.62 / 1.33 / 2.07-2.09 | 2.66 / 1.41 / 2.24 |
| sun4u, Creator3D | 2.37-2.39 / 1.28 / 2.04-2.08 | 2.34 / 1.34 / 1.96 |

Doom in a game went from 4.5-4.6 to 5.1 frames a second on the PC and from 2.2-2.3 to 2.3 on sun4u's
std VGA. So the PC gains 13-30%; the SPARC machines stay about where they were.

**A fixed-point renderer and a mapped cg3 (2026-12-26).** wshdemo's renderer now sets up edges, rows
and perspective steps in fixed point instead of floating point, which TCG computes in helper calls,
and on the SS-5 each frame goes straight into the mapped cg3 instead of through `write()`. The
filtering is the same, and nearly every pixel that differs does so by one step of 255. With this and
the earlier compiling together, in Chrome with `TCG=wasm`, all on the faster kind of the workflow's
runner (two runs before, one of them without the Creator3D mode, and two after):

| Cube / tunnel / plasma | Before both | After both |
| --- | --- | --- |
| PC | 3.86-3.88 / 2.38-2.39 / 3.00-3.01 | 4.92-5.12 / 2.62-2.71 / 3.86-3.89 |
| SS-5 | 3.02-3.12 / 1.59-1.68 / 2.43-2.46 | 4.57-4.69 / 1.94-1.98 / 3.24-3.30 |
| sun4u, std VGA | 3.12-3.20 / 1.76-1.77 / 2.64-2.68 | 3.38-3.44 / 1.87-1.94 / 2.63-2.74 |
| sun4u, Creator3D | 2.93 / 1.72 / 2.55 | 3.15-3.23 / 1.86 / 2.56-2.58 |

The SS-5 gains most, 51 / 20 / 34%, nearly all of it from the renderer and the mapping. The PC's
30 / 12 / 29% is about what the earlier compiling gave alone, so the renderer adds little there. sun4u gains
8-9% in the cube and the tunnel, and nothing in the plasma beyond the runs' spread.

## Building it

`web/Dockerfile` builds the files from Debian packages only: Emscripten 6.0.5 from Debian sid,
QEMU's and its libraries' sources from Debian source packages (`apt-get source`: QEMU 11.1.3,
glib 2.84, pixman, libffi 3.5.2, pcre2, zlib, and libfdt from dtc 1.7.2 for the Arm virt machine),
Debian's kernel source and xterm.js, and OpenBIOS and SeaBIOS from this project's apt repository.
The two things from elsewhere are fbDOOM's source and Freedoom's release, checked against pinned
SHA-256 sums. sid is taken from snapshot.debian.org at a fixed date, since sid itself drops the pinned
versions within weeks.
QEMU gets the upstream fixes pve-qemu carries (`debian/patches/extra/`), its `wsh/` patches and then
the page's own in `web/patches/`, each with its reason at the top (the display, the sound and the SS-5
timer fix above); they go into the native QEMU that makes the snapshots too, since a migration stream only
loads into the same device models.
`--build-arg TCG=wasm` builds the emulators with the WebAssembly TCG backend of
`web/patches/wasm-tcg/` instead of the interpreter (the files keep their names; the workflow's `tcg`
input). The SS-5, sun4u and PC emulators share one build tree with QEMU's default devices; the Arm one has a
tree of its own with only the virt board and its display modes' devices (`web/devices/`). The `Browser SPARC` workflow
(`.github/workflows/browser-sparc.yml`, run by hand) builds them, checks every machine in headless
Chrome, and can publish them as the assets of the `browser-sparc` release, which every Pages deploy
copies next to the page.

To run it locally:

```sh
web/build.sh                       # docker build; copies the files into docs/public/browser-sparc/
cd docs && npm run dev             # then open http://localhost:4321/browser-sparc/
```

Any static server for `docs/public/` works too (`python3 -m http.server`); on `localhost` the
service worker is allowed without HTTPS. `python3 -m unittest discover -s web/tests` checks that
`machines.json`, the build and the page agree.

## Not done yet

- Doom on the SS-5: fbDOOM for sparc32 needs the uClibc-ng toolchain, which this build doesn't have.
- The SS-5's OpenBIOS stops with an illegal instruction trap after "switching to new context", before
  Linux starts, when the kernel command line has the word `-nosound` in it, at its end or at its
  start (the same line with `--` and no `-nosound` boots). The wshdemo mode takes its options
  from a file on the games disk instead (`wshdemo-sound.rsp`, `wshdemo.rsp` for `-nosound`); the cause in OpenBIOS is not looked into.
- Networking (a WebSocket proxy).
- Doom's music (fbDOOM has sound effects only).
- The SS-5's `soundtest` on a busy computer: Linux's `sun-cs4231` driver would have to go on after
  late interrupts ("The sound" above).
- A smaller PC module: like Arm's, it could leave out the boards and devices the `pc` machine
  doesn't use.
- A local file picker for a user's own PROM or disk images, which never leave the browser.
- Speed: the WebAssembly code generator (an out-of-tree series, not in QEMU 11.2) is a build option
  (`TCG=wasm`, "How fast"): 10-19 times the interpreter's speed, Doom at six or seven frames a second
  on the PC. The files published on 2026-12-25 use it (`versions.txt` next to the page says
  which); the default build is still the interpreter. Doom with it slows down more on a busy machine.
