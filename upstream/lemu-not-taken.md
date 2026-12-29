# LEMU: what wsh-pve has not taken (yet)

A catalogue of what [tenox7/lemu](https://github.com/tenox7/lemu) has and wsh-pve does not carry, kept so that
later work (PowerPC, PA-RISC, more x86 retro hardware) can start from it. Compared against tenox7/lemu master
`bdada69621` on 2026-12-12, the commits up to `ca1051ba43` on 2026-12-18 (LEMU intake r4) up to `1aa297ddcb` on 2026-12-19 (r5) and up to `07a854bca5` on 2026-12-22 (r6). Patch-level mapping of what *is* shared lives in [lemu-port.md](lemu-port.md); its
section "In LEMU, not in wsh-pve" covers the SPARC side in detail and is not repeated here.

LEMU code stays out of QEMU: nothing here is to be proposed upstream (see [README.md](README.md)).

## What adding a new architecture means in wsh-pve

pve-qemu builds only `x86_64-softmmu,aarch64-softmmu,sparc-softmmu,sparc64-softmmu`. Running any machine below
needs, on top of LEMU's device and machine code:

- the target added to pve-qemu's `target-list` and its firmware packaged (`debian/rules`);
- qemu-server: the `arch` value, a machine/profile table (like `$SPARC64_PROFILE`), allowed `vga`, NIC, disk and
  firmware options, cfg2cmd tests;
- pve-manager: the arch in the create wizard and the matching hardware lists;
- e2e (Playwright `showcmd`/`qemuAccepts`) and, for anything we promise, a lab install target.

## Machines in LEMU, by architecture

| Architecture (QEMU target) | Machines in LEMU | Guests LEMU runs |
|---|---|---|
| PowerPC 32-bit (`ppc`) | IBM 40P (7020-40P, PReP, 601/604) | AIX 4.1.5, 4.3.3, 5.1; Windows NT 3.51, 4.0; OS/2 Warp (PPC); Solaris 2.5.1 (PPC) |
| | IBM RS/6000 7006-41T (601) | AIX 3.2.5 |
| | Be Inc. BeBox (2× 603e) | BeOS 1.1d7 to R5 |
| | AmigaOne (7457 G4) | AmigaOS 4.0 |
| | Genesi/bPlan Pegasos II (7457 G4) | MorphOS 3.21, AmigaOS 4.1 FE U1 |
| | ACube Sam440ep (440EP) | AmigaOS 4.1 |
| | Apple Power Mac G4 (`mac99`) | Power MachTen 4.1.4 |
| PowerPC 64-bit (`ppc64`) | IBM pSeries (POWER7 to POWER9) | AIX 5.3 to 7.3 |
| PA-RISC (`hppa`) | HP B160L (PA-7300LC, 4 CPUs), C3700 and A400 (PA-8700, 64-bit), 9000/715 (PA-7100LC) | HP-UX 9.05 to 11i v3 |
| Itanium (`ia64`, LEMU's import of syunnPC's qemu-system-ia64) | HP i2000, Integrity rx2660, `itanium2-vpc` | AIX 5.1, HP-UX 11.20/11i v3, OpenVMS 8.4, Windows Server 2003/2008 |
| ARM (`arm`) | Acorn Archimedes (A420, A540, R140), A3000, A5000 and Risc PC (#24, 2026-12-19) | Arthur 1.20, RISC OS 2.00 to 3.71, RISC iX 1.21 |
| MIPS (`mips64el`) | Siemens Nixdorf RM200/RM300, MIPS Magnum (Jazz), R3000 Jazz (`r3kjazz`, #12, 2026-12-19) | Windows NT 3.1 to 4.0 (also SMP), SINIX-N 5.45 |
| MIPS (`mips`) | MIPS RC2030 and RS2030 workstation (R2000/R3000 with the V50 I/O processor, AIC-6250 SCSI, Am7990 Ethernet; merged 2026-12-20) | RISC/os 4.52 with X11 and RISCwindows |
| Alpha (`alpha`) | DEC Jensen (DECpc AXP 150) | Windows NT 3.1 to 4.0, OpenVMS AXP 1.5-1H1 |
| 68k (`m68k`) | Apple Lisa, Lisa 2/5, 2/10 and Macintosh XL (#25, 2026-12-19), Apple Quadra 800, Macintosh II (`macii`, with the `nubus-toby` video card and a NuBus Ethernet card, 2026-12-17/18), HP 9000/370 (HP-UX 7.0 tape kit, 2026-12-20), Atari TT030 (since 2026-12-12; EtherNEC NE2000 on the cartridge port and modem 1 control lines, 2026-12-21), NeXT Computer/cube/station (68030/68040) | A/UX 0.7, 2.0 and 3.1.1, MachTen 2.3, HP-UX 7.0 and 9.10, Atari System V, NeXTSTEP 0.8 to 3.3, OPENSTEP 4.0/4.2 |
| x86 (`i386`/`x86_64`), machines we lack | 486 PC AT (ISA), IBM PC XT (5160, `xt-hdc`) | 386/ix, INTERACTIVE UNIX, SCO XENIX, PC/IX; plus NT 3.x, AIX PS/2, Dell UNIX, DG/UX, SINIX-Z, UnixWare on the PCI PC |
| SPARC | sun4v-ldom (up to 64 CPUs, Solaris 10; Solaris 11.4 with `-cpu Sun-UltraSparc-T2` since 2026-12-20) | carried since 2026-12-19 (`wsh/0325`-`0330`, `machine: sun4v-ldom`, up to 4 vCPUs and 4096 MB in PVE), with LEMU's later fixes (`wsh/0376`-`0378`, r6); qemu-server passes no `-cpu`, so the T2 and Solaris 11.4 are not offered in PVE yet; see lemu-port.md |

Merged on 2026-12-19: #24 Acorn, #25 Apple Lisa, #26 the OS/2 PPC beta kit and #12 Jazz R3000. Still open on
2026-12-12: #27 more 43P PReP models.

## PowerPC notes, for when we get there

- Most PowerPC display work in LEMU is claunia's: the `radeon` device with R100/R200 3D and TCL for AmigaOne,
  Pegasos II and Sam440ep (#6, merged), and #23 (open), which makes `radeon` one device for 15 R100/R200 chips
  and puts a Rage 128 on `mac99` in a UniNorth AGP slot (Mac OS 9 to 10.4). The Mac ATI ROMs it uses are not in
  git.
- PReP 40P display work: S3 Trio (`s3_vga.c`, Ørjan Malde), Weitek P9100, `s3-trio64`; #31 (open) improves the
  S3 864 for NT 3.50.
- BeBox: Cirrus fixes from claunia (#3, merged), some behind properties.
- The firmware for each machine (OpenFirmware/SLOF variants, PReP and BeBox ROMs, AmigaOne U-Boot) needs checking
  for licence and packaging before anything is offered in PVE.

## x86 retro hardware in LEMU we don't offer

All on master; each would need a qemu-server device or `vga` value.

| Kind | Devices | Note |
|---|---|---|
| Display | `s3-trio64` (PCI), ISA `s3-928`, ISA `et3000`, `laserview`, `nvidia-quadro2` (`-vga quadro2`, from the IA-64 import) | S3 cards need a video BIOS romfile; the S3 928 BIOS comes from 86Box. Quadro2 with Win9x drivers is untested |
| Audio | `cs4281` (PCI) | has Win9x drivers |
| Network | `3c905c`, `via-rhine`, ISA `wd8003`; pcnet `fast` mode (Am79C971) | common DOS/Win9x drivers |
| Storage | ISA `aha154x` (needs the Adaptec BIOS ROM), `xt-hdc` | `aha154x` gives one mailbox in per interrupt since `f773153ab5` (2026-12-20) |
| Machine | `pc-i440bx` with AGP and GART and `-vga radeon` | only with #23 (open), which ships its own SeaBIOS build |
| CD | track lists and raw sectors (AaruFormat, #7) | READ CD returns audio sectors, but there is no analogue CD audio |

The small x86 fixes (APIC after reset, PS/2 mouse, Cirrus, cs4231a DMA) are carried as `wsh/0223`-`0237`, and
vmmouse's 32-bit backdoor registers (Solaris 11 x86) as `wsh/0381` (r6); they
and the few looked at and not taken (the F8 wait, the GD5434 32 bpp pitch, `partial-init`) are in lemu-port.md,
section "x86".

## SPARC items waiting on LEMU merges

#29 and #30 (sun4m cg14 + SX, cg6, a DBRI that plays, `sun-hme-sbus`) are merged and carried as one patch,
`wsh/0256` (2026-12-17); its DBRI replaced our wsh/0057, 0066-0067 and 0210. #35 (our SS-600MP series) is
merged too (2026-12-18); the patches in it now have `Applied-Upstream:`. Details in lemu-port.md.

[#150](https://github.com/tenox7/lemu/pull/150) (the Ultra 2) and [#145](https://github.com/tenox7/lemu/pull/145) were merged on 2026-12-28. Their small
fixes that also apply here are carried: `wsh/0473`-`0485` and `0532` (lemu-port.md). The machine with one CPU is carried
since 2026-12-29, `wsh/0544`-`0557`. Left out of it (ROADMAP.md, "Sun Ultra 2"):

- the second CPU: the queue of 16 interrupt vectors per CPU in `target/sparc`, the CPU number in `ASI_UPA_CONFIG` and the
  arbitration of the CPUs' LEDs;
- the Creator3D and its FCode, and the SBus slots with their cards;
- `hw/sparc64`'s own idle halt: ours (`target/sparc/sparc64_idle.c`) finds the same loops;
- the CS4231's rules for late buffers: ours are `wsh/0372`, `0373` and `0452`;
- the floppy's TC and DUMPREG on every machine: only the Ultra 2 has them here (`chip-pio`).

`wsh/0532` is
[`6297443ae1`](https://github.com/tenox7/lemu/commit/6297443ae15945edea56ba293166923d14fdb79a), an ESCC Tx interrupt kept when one CPU resets it while another
writes the next character: FreeBSD with two CPUs hits it on the Ultra 2; it did not show in a guest here
(`submodules/SPARC.md`, "The Creator3D's buffers B and C in a migration").

Left out of LEMU's FFB: the retrace interrupt's enable bits in the user UCSR ([`e9536ee8b0`](https://github.com/tenox7/lemu/commit/e9536ee8b0d9b40dccaea568b6287baa68f21699)). Solaris 2.6 and
7 write them to the kernel register only, traced on sun4u; what hung X there was the interrupt's number (`wsh/0538`).

## LEMU's MCP

LEMU's MCP server (`mcp/`, `ui/pointer.c`, the `screen-layout` QMP command and the `cursor_state` hooks of
the display cards) is not carried; wsh-pve drives its lab VMs with its own `wsh-lab` MCP. Its commits of
2026-12-14 to 12-18 (serial-connect after a reset, serial-run end markers, pointer calibration, memory
addresses through pointers) and `62568a0286` (a qtest for `screen-layout`) were looked at in intake r4 and
not taken, nor were its commits of 2026-12-20/21 in r6 (serial-run with progress meters, a VM's PID that
is its start script, the Atari TT and GEM menu bar pointer work, a build with gcc again).

## Serial lines

LEMU's `bbs` chardev (2026-12-21: a command line for the guest on a serial port, Hayes commands, XMODEM,
RTS/CTS and XON/XOFF, the guest's line speed) and the `modemctl` option of socket chardevs (the guest's
DTR and DCD, Darrin M. Gorski's patch) are not carried (r6): qemu-server passes neither. `modemctl` is the
one to look at again for a dial-in line in the retro network work.

## Elsewhere

- MW0MWZ/UltraViolet (source of the Rage Pro) also models an FFB (Creator3D) and an EBus CS4231 for sun4u.
  LEMU's `master` has another FFB since #150 (`hw/display/sun_ffb.c`, for the Ultra 2). wsh-pve has both,
  written from the open drivers instead: the Ultra 5/10's CS4231 on the EBus (#755) and the Creator3D (#757).
- jadenekotenshi/qemu branch `cs4231-audio`: CS4231 ADPCM and companded capture (`608ef3fb6f`), left out of LEMU #22.
