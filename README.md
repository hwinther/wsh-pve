# wsh-pve

| | |
|---|---|
| **Packages** | [![Proxmox VE](https://debian.wshosting.no/badges/pve.svg)](https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages) [![Debian](https://debian.wshosting.no/badges/distro.svg)](https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages) [![pve-manager](https://debian.wshosting.no/badges/pkg-pve-manager.svg)](https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages) [![qemu-server](https://debian.wshosting.no/badges/pkg-qemu-server.svg)](https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages) [![pve-qemu-kvm](https://debian.wshosting.no/badges/pkg-pve-qemu-kvm.svg)](https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages) [![libpve-storage-perl](https://debian.wshosting.no/badges/pkg-libpve-storage-perl.svg)](https://debian.wshosting.no/debian/dists/trixie/main/binary-amd64/Packages) [![wsh-lab](https://debian.wshosting.no/badges/pkg-wsh-lab.svg)](https://debian.wshosting.no/guides/lab-install/) [![wsh-openglide](https://debian.wshosting.no/badges/pkg-wsh-openglide.svg)](https://debian.wshosting.no/guides/3dfx/) |
| **Build and publish** | [![E2E on main](https://github.com/hwinther/wsh-pve/actions/workflows/e2e.yml/badge.svg?branch=main&event=push)](https://github.com/hwinther/wsh-pve/actions/workflows/e2e.yml) [![Apt repository and docs (GitHub Pages)](https://github.com/hwinther/wsh-pve/actions/workflows/repo-update.yml/badge.svg)](https://github.com/hwinther/wsh-pve/actions/workflows/repo-update.yml) [![Submodule patches apply](https://github.com/hwinther/wsh-pve/actions/workflows/check-patches.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/check-patches.yml) [![wsh-openglide package](https://github.com/hwinther/wsh-pve/actions/workflows/wsh-openglide.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/wsh-openglide.yml) |
| **Tests** | [![E2E tests](https://debian.wshosting.no/badges/tests-e2e.svg)](https://github.com/hwinther/wsh-pve/actions/workflows/e2e.yml?query=branch%3Amain+event%3Apush) [![qemu-3dfx check](https://github.com/hwinther/wsh-pve/actions/workflows/qemu-3dfx-check.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/qemu-3dfx-check.yml) [![Browser SPARC](https://github.com/hwinther/wsh-pve/actions/workflows/browser-sparc.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/browser-sparc.yml) [![retronet](https://github.com/hwinther/wsh-pve/actions/workflows/retronet.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/retronet.yml) |
| **Lab** | [![sparc lab (install matrix)](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab.yml) [![sparc lab NetBSD](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab-netbsd.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab-netbsd.yml) [![wsh-lab package](https://github.com/hwinther/wsh-pve/actions/workflows/wsh-lab.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/wsh-lab.yml) [![3dfx in Windows 98](https://github.com/hwinther/wsh-pve/actions/workflows/3dfx-win98.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/3dfx-win98.yml) [![audio matrix](https://github.com/hwinther/wsh-pve/actions/workflows/audio-matrix.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/audio-matrix.yml) [![display matrix](https://github.com/hwinther/wsh-pve/actions/workflows/display-matrix.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/display-matrix.yml) [![sparc lab DOS](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab-dos.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab-dos.yml) [![sparc lab MCP](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab-mcp.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sparc-lab-mcp.yml) |
| **wisp** | [![wisp boot](https://github.com/hwinther/wsh-pve/actions/workflows/wisp-boot.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/wisp-boot.yml) [![wisp-test action](https://github.com/hwinther/wsh-pve/actions/workflows/wisp-test-action.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/wisp-test-action.yml) [![wisp toolchain](https://github.com/hwinther/wsh-pve/actions/workflows/publish-wisp-toolchain.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/publish-wisp-toolchain.yml) |
| **Upstream sync** | [![Sync pve-qemu](https://github.com/hwinther/wsh-pve/actions/workflows/sync-pve-qemu.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sync-pve-qemu.yml) [![Sync pve-manager](https://github.com/hwinther/wsh-pve/actions/workflows/sync-pve-manager.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sync-pve-manager.yml) [![Sync qemu-server](https://github.com/hwinther/wsh-pve/actions/workflows/sync-qemu-server.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sync-qemu-server.yml) [![Sync pve-storage](https://github.com/hwinther/wsh-pve/actions/workflows/sync-pve-storage.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sync-pve-storage.yml) [![Sync qemu-3dfx](https://github.com/hwinther/wsh-pve/actions/workflows/sync-qemu-3dfx.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/sync-qemu-3dfx.yml) |
| **Security** | [![zizmor - GitHub Actions SAST](https://github.com/hwinther/wsh-pve/actions/workflows/zizmor.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/zizmor.yml) [![poutine - GitHub Actions SAST](https://github.com/hwinther/wsh-pve/actions/workflows/poutine.yml/badge.svg?branch=main)](https://github.com/hwinther/wsh-pve/actions/workflows/poutine.yml) |

Badges are rendered by [`repo-update.yml`](https://github.com/hwinther/wsh-pve/blob/main/.github/workflows/repo-update.yml) from the apt repository and the quality summary of the newest E2E run on main.

WSH Proxmox Virtualization Environment patches: old and non-x86 guests as ordinary Proxmox VMs (created, configured, backed up and started from the web UI and API), on tested machine profiles, with the QEMU and firmware fixes they need.

## What runs where

| Guest | x86 | sparc32 SS-5 | sparc32 SS-10/SS-20 | sparc64 sun4u | aarch64 |
| --- | :-: | :-: | :-: | :-: | :-: |
| ☀️ SunOS 4.1.3 | | | ✅ ¹² 🔧 | | |
| ☀️ SunOS 4.1.3_U1B | | ✅ | ✅ ⁴ | | |
| ☀️ SunOS 4.1.4 | | ✅ | | | |
| ☀️ Solaris 2.1, 2.2 | | | ✅ ⁵ 🔧 | | |
| ☀️ Solaris 2.3, 2.4 | | ✅ ⁶ 🔧 | ✅ ⁴ ⁶ 🔧 | | |
| ☀️ Solaris 2.5.1 | | ✅ ¹ 🔧 | ✅ ⁴ ⁶ 🔧 | | |
| ☀️ Solaris 2.5 | | ✅ ⁶ | ✅ ⁴ ⁶ | | |
| ☀️ Solaris 2.6, 7 | | ✅ 🔧 | ✅ ¹⁰ | ✅ ¹¹ 🔧 | |
| ☀️ Solaris 8, 9 | | ✅ ³ | ✅ ⁴ | ✅ ³ 🔧 | |
| ☀️ Solaris 10 | | | | ✅ ¹³ 🔧 | |
| 🔥 illumos (Tribblix m34) | | | | ✅ 🔧 | |
| 🚩 NetBSD 9.3, 11.1 | | ✅ | ✅ | ✅ | |
| 🐡 OpenBSD 5.9, 8.0 | | ✅ ⁹ | ✅ ⁹ | ✅ ⁷ 🔧 | |
| ⬛ NeXTSTEP 3.3, OPENSTEP 4.2 | | ◐ ⁸ | | | |
| 🎩 Red Hat Linux 6.2 | | ✅ | ✅ | | |
| 🌀 Debian 4.0 | | ✅ 🔧 | ✅ 🔧 | | |
| 🌀 Debian 12 (ports) | | | | ◐ ² | |
| 🏔️ Alpine Linux | ✔ | | | | ✔ |
| 💾 MS-DOS 6.22, FreeDOS 1.4 | ✅ | | | | |
| 💾🪟🐧 MS-DOS 3+, Windows 1.x-9x (3dfx/Mesa 3D), Linux 2.x | ✔ | | | | |

🔧 doesn't work with stock QEMU 11.1 and OpenBIOS: needs this repository's patches (table below) · ✅ installs unattended with `wsh-lab install <target>` through PVE and is checked after its first boot ([lab install targets](https://debian.wshosting.no/guides/lab-install/)) · ✔ runs (booted through PVE in the tests, or installed by hand) · ◐ the installer boots, the install or the installed system doesn't finish · blank: not tried or not supported.
¹ with the Sun PROM `ss5.bin` and the CD answering as a disk (`cd_as_disk=1`) · ² see the [SPARC guide](https://debian.wshosting.no/guides/sparc/#sparc64-sun4u) · ³ the SS-5 and sun4u targets install 8 2/02 and 9 9/05 (on the SS-5, 8 2/02 also with the Sun PROM `ss5.bin`); on sun4u with pve-qemu-kvm 11.1.3-2+wsh23 or later, and for 9 11.1.3-2+wsh25 or later, which has OpenBIOS patch 0025 (without it the installed system's first boot panics in the floppy driver) · ⁴ on the SS-20 · ⁵ on the SS-10 (their only sun4m machine), OpenBIOS with `cd_as_disk=1`, pve-qemu-kvm 11.1.3-2+wsh22 or later (2.1: 11.1.3-2+wsh29 or later, which has the QEMU fix its kernel needs) · ⁶ OpenBIOS with `cd_as_disk=1` (2.3 and 2.4: pve-qemu-kvm 11.1.3-2+wsh22 or later; on the SS-20 also with 2 or 4 CPUs) · ⁷ pve-qemu-kvm 11.1.3-2+wsh22 or later; ntpd off (with a network that reaches NTP servers the disk times out after ntpd slews the clock); now and then an IDE timeout stops the guest's disk without ntpd too, see ² · ⁸ installs in the lab with `ss5.bin`, a TCX and the VM option `machine: SS-5,esp-irq-latency=500` (the [SCSI interrupt delay](https://debian.wshosting.no/guides/sparc/#scsi-interrupt-delay-esp-irq-latency), pve-qemu-kvm 11.1.3-2+wsh24 and qemu-server 9.2.19+wsh2 or later); without it the install hangs on the disk. Not an install target yet: the install runs on the framebuffer, which the lab doesn't script yet. · ⁹ OpenBSD 5.9, the last release for 32-bit sparc (8.0 is the sun4u column), OpenBIOS, one CPU; a serial display only (with a framebuffer QEMU adds the Sun keyboard, and 5.9's kernel panics); the sets come from a CD that `wsh-lab media` makes from the release's files · ¹⁰ on the SS-10 and the SS-20, one install target for each machine · ¹¹ Solaris 7 only (the 2.6 boot block stops in OpenBIOS), 2048 MB, pve-qemu-kvm 11.1.3-2+wsh23 or later (OpenBIOS patch 0024) · ¹² the original SunOS 4.1.3 (Solaris 1.1) on the SS-10, its only sun4m machine, OpenBIOS, one CPU, pve-qemu-kvm 11.1.3-2+wsh31 or later, which has the QEMU fix its kernel needs (the SS-10 Sun PROM doesn't run on QEMU's SS-10) · ¹³ also on `sun4v-ldom`, a sun4v logical domain with up to 4 CPUs and 4 GB, virtual disks and NICs and a serial console only (no graphics, PCI or sound), pve-qemu-kvm with `wsh/0325` (the lab's `sol10-sun4v-ldom` target; see the [SPARC guide](https://debian.wshosting.no/guides/sparc/)).

### What stock QEMU and OpenBIOS can't do

The 🔧 cells, and what breaks without the patches carried here (`pve-qemu-kvm`'s `wsh/` series and `openbios/patches/`; details in [`submodules/SPARC.md`](submodules/SPARC.md)). Rows without 🔧 aren't known to need them, but not every one was tried on stock QEMU.

| Guest | Without the patches | Fixed by |
| --- | --- | --- |
| SunOS 4.1.3 on the SS-10 | the CD's kernel panics in its VME probe (`BAD TRAP: type=29`: a bus error on a SuperSPARC load takes the access error trap instead of the access exception) | QEMU `wsh/0049` |
| Solaris 2.2-2.4 under OpenBIOS | the boot block stops (`(is ?`, exception 0x9); 2.3/2.4 kernels panic (`can't remove OBP hole`, `BAD TRAP`) | OpenBIOS 0019-0022 |
| Solaris 2.5.1 | its CD loops on "gross error in esp status" (QEMU 10.1 and later) | QEMU `wsh/0001` |
| Solaris 2.6 on the SS-5 | panics when its `pmc` driver attaches (the APC region is 1 byte) | QEMU `wsh/0011` |
| Solaris 2.5.1-9 with 2-4 CPUs (SS-10/SS-20) | hangs within minutes (an interrupt unmasked in a delay slot isn't taken) | QEMU `wsh/0019` |
| Solaris 10 on sun4u | doesn't reach or finish its installer (`no nucleus hblk8`, no console input, DVD and disk not found, `Interrupt not seen`) | OpenBIOS 0003-0011, QEMU `wsh/0021` |
| Solaris 8 and 9 on sun4u | the kernel panics early (`BOP_ALLOC failed`, `VAC too big!`, then `boot_alloc: pp is NULL or free`); with those fixed, 9's first boot after the install panics in the floppy driver | OpenBIOS 0003-0011, 0024, 0025 (9), QEMU `wsh/0021` |
| Tribblix (illumos) on sun4u | firmware crashes on the live CD, the ZFS boot block crashes; the clock stops in a third of long runs | OpenBIOS 0016-0017, QEMU `wsh/0036` |
| OpenBSD 8.0 on sun4u | the installed kernel panics right after the loader | OpenBIOS 0023 |
| Debian 4.0 | the disk and CD go offline at the first command (`esp` driver) | QEMU `wsh/0038` |
| NeXTSTEP 3.3, OPENSTEP 4.2 | hang on disk access (the driver spins on a lock when the ESP interrupts in the same instruction that starts a command) | QEMU `wsh/0040`, opt-in per VM (`machine: SS-5,esp-irq-latency=500`; the installs still need a framebuffer scenario) |
| sun4u guests with more than 3 GB | OpenBIOS stops before its banner, NetBSD can't claim memory | OpenBIOS 0013-0015 |

Not about whether a guest runs, but also carried: idle CPUs that stop instead of spinning (SunOS 4.1.4, Solaris 2.5.1-9, from LEMU and ours), sound on the SS-5 (CS4231, from LEMU), cg3 at any size (LEMU), a Creator3D (FFB) in sun4u's UPA slot for Sun's OpenBoot, NetBSD and Solaris consoles (`vga: ffb`, `wsh/0333`-`0334`), Solaris's X on it (`wsh/0347`), Sun OpenGL through its own 3D pipeline (`wsh/0349`) and the real card's video modes up to 1920x1200 (`vga: ffb,res=`, `wsh/0351`), the SS-5 as fast as the SS-20 (`wsh/0017`), each sun4u VM's own MAC (`wsh/0034`), Stop-A that stops instead of powering off (OpenBIOS 0008).

Profiles, limits and known problems per system: [guest operating systems](https://debian.wshosting.no/guides/operating-systems/), [SPARC](https://debian.wshosting.no/guides/sparc/), [DOS](https://debian.wshosting.no/guides/dos/).

## Getting started

To get started continue to the [setup guide](https://debian.wshosting.no/guides/setup/)

## Build

Run `make build-containers` to build the PVE build image which creates debian packages from the submodules and the djgpp build image which is used to build windows drivers.
This is an optional step as the packages are already published in the apt repository at [debian.wshosting.no](https://debian.wshosting.no/guides/setup/).

Run `make all` to build the debian packages and copy them into the build directory.
Run `make repo-update` to populate a debian package repository under the repo directory, you will need a gpg key in order to sign the packages.

Run `make wsh-lab` for the optional `wsh-lab` package (the sparc lab, `e2e/sparc`, as `apt install wsh-lab` and a `wsh-lab` command on a PVE node; see [Lab install targets](https://debian.wshosting.no/guides/lab-install/)). It is `Architecture: all`, depends on none of the patched packages, and the `wsh-lab package` workflow builds, tests and publishes it with them.

Run `make wsh-openglide` for the optional `wsh-openglide` package: OpenGLide from [kjliew/qemu-xtra](https://github.com/kjliew/qemu-xtra) at a pinned commit, the `libglide2x.so`/`libglide3x.so` host libraries that the Glide half of the 3dfx pass-through loads (see [3DFX / Mesa passthrough](https://debian.wshosting.no/guides/3dfx/)). The `wsh-openglide package` workflow builds it, renders a Glide 2 and a Glide 3 test scene through the installed libraries under Xvfb and checks the pixels (`packages/wsh-openglide/test.sh`), and publishes it.

Run `make wsh-qemu-rdp` for the optional `wsh-qemu-rdp` package: qemu-rdp from Marc-André Lureau's [qemu-display](https://gitlab.com/marcandre.lureau/qemu-display) at a pinned commit (its crates from crates.io), an RDP server with sound for a VM's D-Bus display, and the unit `wsh-qemu-rdp@<vmid>` (see [RDP (qemu-rdp)](https://debian.wshosting.no/reference/display/#rdp-qemu-rdp) and `packages/wsh-qemu-rdp/README.md`). The `wsh-qemu-rdp package` workflow builds it, serves an x86 and an SS-5 guest through it to FreeRDP and checks the login, picture, input and sound (`packages/wsh-qemu-rdp/test.sh`), and publishes it.

Run `make wsh-streaming` for the optional `wsh-streaming` package: the read-only API behind a node's **Streaming** panel (the panel itself is in `submodules/pve-manager.patch`) and the command `wsh-streaming` (see [Streaming panel](https://debian.wshosting.no/reference/display/#streaming-panel)). It is `Architecture: all`; the `wsh-streaming package` workflow builds it, runs its unit tests against the published packages it depends on (`packages/wsh-streaming/test.sh`), and publishes it.

The WSH look of the web UI is a choice, not the default: user menu → **Color Theme** → **WSH (auto)**, **WSH (light)**, **WSH Dark** or **WSH Compact** (WSH (auto) with denser rows), per browser like the stock themes. It brings coloured icons, a teal accent, a top bar with a WSH mark, clearer guest status in the tree and the task list, a login background, an architecture badge on guests that aren't x86, and coloured noVNC and xterm.js console pages. Without a choice the UI looks like stock PVE. The CSS is in `submodules/pve-manager.patch` (`www/themes/`); `pve-manager` installs it next to the stock dark theme in `proxmox-widget-toolkit`'s themes directory, where `pveproxy` looks for `theme-<cookie>.css`. The accent layer (`wsh-accent.css`, `wsh-accent-dark.css`) is generated from the stock CSS by `scripts/wsh-theme-accent.py`; run it again after an update that changes the stock colours (its docstring says how).

Run `make retro-drivers` for the retro driver pack: ages2001's GPL-3.0 [WINVBE](https://github.com/ages2001/WINVBE) (VBE / Bochs DISPI display driver), [WINUSB](https://github.com/ages2001/WINUSB) (USB stack with an absolute pointer for QEMU's USB tablet) and [WINAUDIO](https://github.com/ages2001/WINAUDIO) (HD Audio / AC'97 sound, Sound Blaster emulation for DOS) for DOS and Windows 1.x-3.x, built from pinned commits (`retro-drivers/upstream.env`) into three 1.44 MB floppies with their corresponding source and no Microsoft file or firmware on them (`retro-drivers/check_media.py`). The [retro driver media workflow](https://github.com/hwinther/wsh-pve/actions/workflows/retro-drivers.yml) rebuilds them weekly and on pull requests that touch them and fails unless they come out byte for byte as pinned (`retro-drivers/check_pins.py`). Install and lab targets (`win31-modern`, `wfw311-modern`, `win31-audio`, `wfw311-audio`): [Windows 3.x with a modern display, pointer and sound](https://debian.wshosting.no/guides/windows3-modern/).

Run `make retro-drivers-softgpu` for SoftGPU on Windows 98 over qemu-3dfx: JHRobotics' MIT-licensed [VMDisp9x](https://github.com/JHRobotics/vmdisp9x) (display driver for the std VGA, with Open Watcom 1.9), [VMHAL9x](https://github.com/JHRobotics/vmhal9x) and LGPL [Wine9x](https://github.com/JHRobotics/wine9x) (WineD3D) built from the commits of SoftGPU's release 0.8.2025.53 (`retro-drivers/softgpu/upstream.env`) into a reproducible CD image with our unattended installer, licences and corresponding source, and no Microsoft file (`retro-drivers/softgpu/check_media.py`). The same workflow rebuilds it and compares it with its pin. With the qemu-3dfx drivers' OpenGL ICD (`qmfxgl32.dll`) Direct3D 8 and 9 and Windows' own OpenGL go to the host: [Direct3D and an OpenGL ICD in Windows 98](https://debian.wshosting.no/guides/3dfx/#direct3d-and-an-opengl-icd-in-windows-98-softgpu).

Run `make 3dfx-drivers` to build the qemu-3dfx guest drivers (Windows/DOS), `make 3dfx-games 3dfx-games-package` for the four 3dfx games as a zip, a Linux tarball and a CD image (`e2e/3dfx/games`, `build/wshgames`), and `make pve-qemu-bundle` for the `pve-qemu-kvm` package with the 3dfx/Mesa pass-through binary (`qemu-system-x86_64-3dfx`, from `make pve-qemu-3dfx`).

### Optional extras

`pve-qemu-kvm` (`make pve-qemu-bundle`) has four parts that never fail its build: when one doesn't build, the package is built and published without it.

| Extra | Make target | In the package | Without it |
| --- | --- | --- | --- |
| `3dfx` | `pve-qemu-3dfx` | `/usr/bin/qemu-system-x86_64-3dfx` | VMs with 3DFX/Mesa enabled don't start |
| `openbios` | `openbios-sparc32` | `openbios-sparc32`, `QEMU,cgthree.bin` from `openbios/` | QEMU's images, without the fixes in `submodules/SPARC.md` |
| `openbios-sparc64` | `openbios-sparc32` (the same `openbios/Dockerfile`) | `openbios-sparc64` from `openbios/` | QEMU's image: Solaris 10 on sun4u stops at `no nucleus hblk8 to allocate` |
| `sun-proms` | `restore-sparc` (`submodules/sparc`) | `ss5.bin`, `ss10_v2.25_rom`, `ss20_v2.25_rom` | VMs with a Sun PROM don't start |

A target whose extra drops out prints `WARNING: optional extra <name> missing: <reason>`. `scripts/check-qemu-extras.sh --deb <file>` (or `--root /` on a host) lists what a package has. The `build-deb.yml` run of `pve-qemu` puts that list in its job summary and release notes, opens an issue per missing extra (updated by later builds, closed by the first one that has it again; the Sun PROMs are only expected in this repository, not in forks), and the e2e tests (`e2e/tests/qemu-extras.spec.ts`) fail when a published package lacks one.

The 3dfx binary is QEMU from the same tree as the package (Proxmox's patches, then ours from `pve-qemu.patch`) plus [qemu-3dfx](https://github.com/hwinther/qemu-3dfx) at the `submodules/qemu-3dfx` commit: its `hw/3dfx` and `hw/mesa`, and `submodules/pve-qemu-qemu-3dfx.patch`, our port of its QEMU patch (upstream's targets QEMU 9.2), applied as the quilt patch `wsh/0099-WSH-qemu-3dfx.patch`. When a new pve-qemu breaks that patch, `pve-qemu-3dfx` says so before the long build, and `scripts/refresh-qemu-3dfx-patch.sh` refreshes it: it applies the patch to that tree, merges it with `git apply --3way` when it doesn't apply and leaves the conflicts to resolve, then rewrites it (`--continue`); `--check` only tests it.

The `submodules/qemu-3dfx` pin moves only through a pull request: the daily sync keeps the fork up to date, and `promote-qemu-3dfx.yml` opens or updates one PR (`promote/qemu-3dfx`) with the upstream commits, `refresh-qemu-3dfx-patch.sh --check` and `scripts/check-qemu-3dfx-build.sh`, which builds only `qemu-system-x86_64` with qemu-3dfx from the package's tree (a few minutes). PRs that change the pin, the port or pve-qemu run the same build (`qemu-3dfx-check.yml`). Details in the [3dfx guide](docs/src/content/docs/guides/3dfx.md).

## Development

Run `make dev-links` to symlink the PVE pm and js files that are currently altered, in order to be able to reload and observe changes quickly.
Note: There are still manual steps in this process due to the pvemanagerlib.js file being cached in the browser, and changes to the PVE API will often require a `systemctl restart pvedaemon pveproxy`

### wisp, the tiny test system

`e2e/wisp/` builds a minimal distroless Linux (kernel + an initramfs whose only file is a static nolibc PID 1) for x86_64, i386, sparc32 and sparc64 and boots it under any QEMU binary in 2-3 s under TCG: a smoke test for a QEMU build and a TCG/TCI comparison. See [e2e/wisp/README.md](e2e/wisp/README.md).

## Roadmap

[ROADMAP.md](ROADMAP.md): what is done, what is in progress and what comes next.

## Usage

Once the packages have been installed on a PVE host, the proxmox frontend will have additional options, some of which are listed here:

* SPARC guests: sparc32 (sun4m) with OpenBIOS or an original Sun boot PROM, and sparc64 (sun4u) with OpenBIOS
  * Limited to the tested profiles: SS-5 (up to 256 MB, one CPU), SS-10 or SS-20 (up to 2048 MB and 1 to 4 CPUs with OpenBIOS, 512 MB with the Sun PROM), and sun4u (up to 8192 MB, one CPU, IDE disks); see the [SPARC guide](https://debian.wshosting.no/guides/sparc/).
  * Sound on the SS-5 and on sun4u, the Ultra 5/10's CS4231 under OpenBIOS and OpenBoot 3.31 (`audio0: device=cs4231`, play and record); the SS-10, the SS-20 and the LX have their DBRI (`device=dbri`), under OpenBIOS and the Sun PROMs.
  * Add the network device before installing Solaris: the installer configures the interfaces it finds.
  * An installed VM with known login details from one command on a node: the [lab install targets](https://debian.wshosting.no/guides/lab-install/) (`wsh-lab` package) cover SunOS 4.1.4, Solaris 2.4-10, NetBSD, Red Hat Linux 6.2 and more. Sun software and disks with it installed are not published.
  * Installs take a long time under emulation and keep a host core at 100% meanwhile; pin the VM to a slow core or use a test node. Once installed, SunOS 4.1.4 and Solaris 2.5.1-9 on sun4m and NetBSD, OpenBSD, Solaris 7-10, Tribblix and Linux on sun4u stop the CPU when idle (sun4u: the kernel builds in `submodules/SPARC.md`).

* Floppy disk support: a dedicated `floppy` storage content type (stored in `template/floppy` next to the iso folder) with upload/listing in the UI, up to two floppy drives per VM (A:/B:) with boot-from-floppy and live media swap. Enable the **Floppy image** content type on a storage first (Datacenter → Storage → edit), or the storage list in **Add → Floppy Drive** stays empty - see the [floppy reference](https://debian.wshosting.no/reference/floppy/)

* ISO and floppy images from a NAS folder tree without copying them: a mirror storage of symlinks (`wsh-lab mirror sync`), the folders kept in the volume name (`Solaris__2.6__solaris_2.6_598_sparc.iso`) and shown as folders in the storage view and the ISO and floppy selectors; volumes renamed into folders and links to another storage's images added from the storage view - see the [mirror storage reference](https://debian.wshosting.no/reference/mirror/)

* Selecting an architecture and CPU outside of the default x86(-64) set (on create only; an existing VM keeps its architecture)

* Support for forwarding GTK/SDL UI and alsa/pulseaudio/pipewire audio to the host.
* The reason behind this is that old operating systems do not have matching virtio drivers, and some even benefit from the older devices such as cirrus or cg3 display. Those displays can not be used in combination with SPICE and VNC can be challenging to use especially with the mouse pointer bug (which is hacked together through a mousepad driver for operating systems that recognize such a device)
* Streaming display and audio from a headless node (a desktop in a container with Sunshine or Wolf) is planned; see "x86 retro" in the [roadmap](ROADMAP.md).

* Operating systems that are known to work: Linux as old as 2.x, SunOS 4.1.4 and Solaris 2.4 and up, illumos (Tribblix), NetBSD, MS-DOS 3 and up, Windows 1.x and up, Windows 9x with VBE-enhanced drivers and 3dfx/Mesa passthrough for 3D acceleration. Notes per system are in the [guest operating systems guide](https://debian.wshosting.no/guides/operating-systems/), with the [SPARC](https://debian.wshosting.no/guides/sparc/), [DOS](https://debian.wshosting.no/guides/dos/) and [3dfx](https://debian.wshosting.no/guides/3dfx/) guides.

### Graphical forwarding to host

1. Start X as a regular user
2. Run `xhost SI:localuser:root` to allow root to connect to your session
3. Configure pulseaudio or pipewire to allow unrestricted access (below)
4. In the VM's Hardware tab, set **Display → Server** to the X display (for example `:0`); the VM then gets a GTK window (SDL when 3DFX/Mesa is enabled) instead of VNC. Set the audio device's **server** to the PulseAudio socket (default `unix:/tmp/pulse-server`). See the [Display](https://debian.wshosting.no/reference/display/) and [Audio device](https://debian.wshosting.no/reference/audiodev/) references.

#### Pulseaudio configuration

* For pulseaudio, add the following to /etc/pulse/client.conf:

```bash
default-server = unix:/tmp/pulse-server
enable-memfd = yes
auto-connect-localhost = yes
cookie-file = /tmp/.pulse-cookie
```

* Edit /etc/pulse/default.pa and modify the line related to the unix protocol:

```bash
load-module module-native-protocol-unix auth-group=audio socket=/tmp/pulse-server
```

* Add root to the audio group:

```bash
sudo usermod -aG audio root
```

#### Pipewire

* As the desktop user, add a drop-in that makes `pipewire-pulse` listen on `/tmp/pulse-server` as well as its usual socket:

```bash
mkdir -p ~/.config/pipewire/pipewire-pulse.conf.d
cat > ~/.config/pipewire/pipewire-pulse.conf.d/10-wsh-pve.conf << 'EOF'
pulse.properties = {
    server.address = [
        "unix:native"
        {
          address = "unix:/tmp/pulse-server"
          client.access = "unrestricted"
        }
    ]
}
EOF
```

  The drop-in replaces the whole `server.address` list, so keep `"unix:native"` in it: without it, the desktop's own programs lose their sound.

  Don't edit `/usr/share/pipewire/pipewire-pulse.conf` instead. A package upgrade overwrites it, and every user's `pipewire-pulse` reads it, the display manager's login screen (SDDM, GDM) included. The login screen then takes `/tmp/pulse-server` first, and the desktop user's `pipewire-pulse` logs `socket '/tmp/pulse-server' is in use` and doesn't listen on it until it is restarted. To undo an earlier edit there, run `sudo apt install --reinstall pipewire-pulse`.

* Don't add the PulseAudio `client.conf` lines above when the sound server is PipeWire. `default-server` sends every program on the host to `/tmp/pulse-server`, so the desktop has no sound when that socket is missing. QEMU doesn't need them: it gets the server from the VM's audio device.

* Restart the service and verify that the unix-socket is created under /tmp

```bash
systemctl --user restart pipewire-pulse.service

ls -la /tmp/pulse-server

srwxrwxrwx 1 user user 0 Sep  6 21:41 /tmp/pulse-server

# both sockets answer
pactl info | grep 'Server String'
PULSE_SERVER=unix:/tmp/pulse-server pactl info | grep 'Server String'
```
