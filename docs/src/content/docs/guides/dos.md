---
title: DOS under Proxmox VE
description: MS-DOS 3.31, 5.00a, 6.22 and 7.1 and FreeDOS in a Proxmox VE VM with the WSH packages, from floppies or CD by hand or with the lab, and what DOS gets of the first megabyte under SeaBIOS
---

MS-DOS 6.22 installs from its three Setup floppies into an ordinary x86 VM. The WSH packages add
what makes that comfortable: floppy images as a storage content type, two floppy drives per VM, the
floppy drive in the boot order and live disk swaps (see [Floppy drives](/reference/floppy/)). This
page is the recommended VM, the install by hand and with the lab (also MS-DOS 3.31, 5.00a and 7.1,
and a CD-ROM driver), and what was measured about the memory between 640K and 1 MB.

## The VM

| Option | Value | Why |
| --- | --- | --- |
| Machine | `pc` (i440fx) | `isapc` would have no PCI and no option ROMs, but qemu-server doesn't accept it (`machine: isapc` fails the format check). |
| CPU | `pentium` (`486` works too) | Period plausible for DOS 6.22 and enough for HIMEM.SYS and EMM386.EXE (they need a 386). |
| KVM | off (`kvm: 0`) for the lab, on is fine | TCG gives the same timing every run; DOS doesn't need the speed. DOS busy-waits either way; the lab's installs add an idle driver ([Idle](#idle)). |
| Memory | 32 MB, `balloon: 0` | HIMEM.SYS of DOS 6.22 handles up to 64 MB; DOS has no balloon driver. |
| USB tablet | off (`tablet: 0`) | DOS has no USB mouse driver. qemu-server adds the UHCI controller anyway; it has no option ROM. |
| Display | `vga: std` (`std,retrace=precise` for games) | `cirrus` and `vmware` measured the same for upper memory (each VGA BIOS takes C0000-C9FFF). Some games need the precise retrace, see [VGA retrace](#vga-retrace-games). |
| Disk | IDE, 1 GiB, raw | One FAT16 partition; SeaBIOS translates the geometry for disks above 504 MB. |
| Floppy | `floppy0` with Disk 1, `ro=1` | Read only: the images are shared reference media, and a written image no longer matches its checksum. |
| Boot order | `order=floppy0;ide0` | The floppy first while installing; SETUP's restart boots Disk 1 again. |
| NIC | `ne2k_pci` (unused by the install) | A DOS packet driver exists (RTL8029). Its iPXE option ROM costs 4K of upper memory (below). `ne2k_isa` would cost none but doesn't start, see "Known issues". |

The storage that holds the floppies needs the **Floppy image** content type (it is off on every
storage until enabled; [Floppy drives](/reference/floppy/)):

```sh
pvesm set local --content iso,vztmpl,backup,floppy     # the whole list: it replaces the current one
qm create 130 --name msdos622 --ostype other --machine pc --cpu pentium --kvm 0 --memory 32 --balloon 0 \
  --tablet 0 --vga std --net0 ne2k_pci,bridge=vmbr0 --ide0 local:1,format=raw \
  --floppy0 local:floppy/msdos622-disk1.img,ro=1 --boot 'order=floppy0;ide0'
```

## Installing by hand

Start the VM and open its console. SETUP offers to configure the unallocated disk space (it
partitions, then asks to restart with Disk 1 still in A:), formats C:, confirms date, country and
keyboard, takes `C:\DOS`, and asks for Setup Disk #2 and #3. Swap a disk on the running VM in its
**Hardware** panel or with `qm set 130 --floppy0 local:floppy/msdos622-disk2.img,ro=1`, then press
ENTER. When SETUP asks for the floppy to be removed, `qm set 130 --floppy0 none`, ENTER, and the VM
boots from C:. Then `qm set 130 --boot order=ide0`. Under TCG the whole install takes under a minute.

## Installing with the lab

[Lab install targets](/guides/lab-install/) has the target `msdos622`: it checks the three floppies
by sha256, creates the VM above through the API, drives SETUP on the VGA text screen (read exactly
from the text buffer, not by OCR), swaps the disks when SETUP asks, writes a known `CONFIG.SYS` and
`AUTOEXEC.BAT` (HIMEM, `DOS=HIGH`, no SMARTDRV, the idle driver `C:\DOS\WSHIDLE.COM`, see
[Idle](#idle)) and the marker `C:\WSHLAB.TXT`, and with `--check` boots once more and checks `VER`,
the marker, `MEM` and that the VM idles at the prompt (below 25% of a host core):

```sh
wsh-lab install msdos622 --vmid 130 --check                  # ~7.5 min
wsh-lab install msdos622 --vmid 131 --check --keyboard no    # adds KEYB NO to AUTOEXEC.BAT
```

DOS has no login: the VM's notes say so instead of a password. `freedos14` is the same for FreeDOS 1.4
from its Floppy Edition (seven disks), which is also what the CI test installs.

## Windows 3.x

Two more targets put Windows on top of the `msdos622` install, in the same VM (std VGA, PS/2 mouse,
32 MB, TCG): `wfw311` (Windows for Workgroups 3.11, eight Setup disks) and `win31` (Windows 3.1,
six). Both need the MS-DOS floppies and the Windows ones on the floppy storage; the file names and
checksums are in [Lab install targets](/guides/lab-install/#media). Microsoft's disks are never part
of this project.

```sh
wsh-lab install wfw311 --vmid 132 --check     # ~18 min
wsh-lab install win31 --vmid 133 --check      # ~15 min
```

What the first boot does after MS-DOS's (the idle driver, `CONFIG.SYS`, `AUTOEXEC.BAT`, the marker):

- **The disks to the hard disk.** The scenario inserts each Windows floppy itself and copies it with
  `COPY A:\*.* C:\WININST`; Setup then finds every disk in that one directory and asks for none.
  `C:\WININST` stays, so adding a driver or a component later doesn't ask for floppies either
  (point Windows Setup at `C:\WININST`).
- **Batch setup.** `SETUP /H:C:\WININST\WSHLAB.SHH` reads its answers from a settings file the
  scenario types in (`e2e/sparc/scenarios/_win3.py`, `settings()`): no System Configuration screen,
  `machine=ibm_compatible`, `display=vga` (Windows' own VGA driver, 640x480 in 16 colours),
  `mouse=ps2mouse`, `network=nonet`, the US keyboard, `C:\WINDOWS`, no printer, no tutorial, nothing
  set up from the disk, `configfiles=save` and `endopt=exit`. Setup's DOS part and its graphical part
  in Windows run without a single question, and Setup exits to the DOS prompt. Nothing is typed into
  a dialogue and nothing needs OCR. WfW's graphical part takes about 2 minutes under TCG; Windows 3.1
  copies most files from DOS and is in graphics mode for 15-25 seconds.
- **CONFIG.SYS and AUTOEXEC.BAT.** With `configfiles=save` Setup writes its proposals to
  `C:\WINDOWS\CONFIG.WIN` and `AUTOEXEC.WIN` (they go into the evidence). The first boot takes what
  Windows needs from them: `DEVICE=C:\WINDOWS\IFSHLP.SYS` (WfW 3.11's 32-bit file access),
  `STACKS=9,256` and `C:\WINDOWS` on the `PATH`. It leaves out SMARTDRV, which caches writes, so a
  VM stopped from outside would lose them. Windows isn't started from `AUTOEXEC.BAT`: the VM boots to
  `C:\>`, and `WIN` starts Windows.

The check boots to the prompt and checks what `msdos622`'s does (`VER`, the marker, `MEM`, idle). Then it
types `WIN C:\WSHWIN.BAT`. The probe `C:\WSHWIN.BAT` (written with `DEBUG` on the first boot) is
`SET>C:\WSHWIN.TXT`: an MS-DOS program that Windows starts in a DOS box. Windows adds `windir` to the
environment of what it starts, and to nothing else. Windows starts Program Manager minimized when
WIN gets a program; the check restores it (Alt-Space, R), finds "Program Manager" on the framebuffer
by OCR, checks the screen is 640x480 and not blank, and measures the host CPU. Then Alt-F4 and Enter
end Windows. Back at the prompt, `C:\WSHWIN.TXT` must contain `windir=C:\WINDOWS`, and the VM must
idle at the prompt again.

**Idle under Windows.** Windows 3.x has no idle driver of its own: at Program Manager it keeps a host
core at 100%, like DOS at its prompt. With `WSHIDLE.COM` loaded before `WIN` it idles as well: Program
Manager took 2.5-2.8% of a core, against 100% in the same VM without the TSR (TCG, measured over 15 s,
WfW 3.11 and Windows 3.1). Which of the TSR's two hooks Windows reaches when it has nothing to do (INT 28h
or INT 2Fh AX=1680h) was not traced. The check also fails if Program Manager uses 25% of a core or more.

**Higher resolutions, an absolute pointer and sound.** The `win31-modern` and `wfw311-modern` targets
add WINVBE (1024x768 in 16 bpp on the standard VGA) and WINUSB (the USB tablet as an absolute pointer)
from floppies built from source, and `win31-audio` and `wfw311-audio` WINAUDIO (HD Audio) as well:
[Windows 3.x with a modern display, pointer and sound](/guides/windows3-modern/).

## MS-DOS 5.00a, 3.31 and 7.1

Three more MS-DOS versions are lab targets in the same VM as `msdos622` (i440fx, Pentium, 32 MB, std
VGA, TCG), each with the idle driver, the marker and the same check (`VER`, the marker, `MEM`, idle
below 25% of a core). Their media are user-provided like 6.22's: names, sizes and checksums are in
[Lab install targets](/guides/lab-install/#media), and Microsoft's files are never part of this
project.

```sh
wsh-lab install msdos500a --vmid 134 --check    # ~7 min, three 720 KB disks
wsh-lab install msdos331 --vmid 135 --check     # ~7 min, one 1.44 MB disk, by hand
wsh-lab install msdos71 --vmid 136 --check      # ~7 min, from its CD, FAT32
```

- **`msdos500a`, MS-DOS 5.00a.** Microsoft's generic set of three 3.5" 720 KB disks. QEMU's floppy
  drive takes the 720 KB images as they are, also through PVE, and the 1.44 MB CD-ROM driver floppy
  after them in the same drive. SETUP asks less than 6.22's: the settings, `C:\DOS`, whether to run
  the MS-DOS Shell on startup (the lab says no, so the first boot ends at `C:\>`), "Allocate all free
  hard disk space" (FDISK and FORMAT without a restart), Disk 2 and Disk 3. Its menus keep their
  place between visits, so the scenario moves the bar until the highlighted line is the answer
  (`_dos.select`). DOS 5's HIMEM.SYS (2.78) reports only 15 MB of the VM's 32 MB as XMS; nothing in
  DOS needs more.
- **`msdos331`, MS-DOS 3.31.** One bootable 1.44 MB disk and no SETUP, so the lab installs it as its
  manual says: the disk boots to the date and time questions and `A>`, `FDISK` makes one primary
  partition at the maximum size (it warns that it "may not be accessible by other DOS versions"),
  restarts, `FORMAT C: /S`, `MD C:\DOS`, `COPY A:*.* C:\DOS`, the floppy out and Ctrl-Alt-Del. MS-DOS
  3.31 handles FAT16 partitions up to 512 MB, so the target's disk is 0.5 GiB: on a 1 GiB disk FDISK
  makes a partition that 3.31 itself can't use (`FORMAT C:` says "Invalid drive specification"). It
  has no HIMEM.SYS and no `MEM`: `CONFIG.SYS` is `FILES` and `BUFFERS` only, and the check runs
  `CHKDSK`, which reports the memory too. WSHIDLE.COM works on it unchanged: DOS 3.31 calls INT 28h
  while COMMAND.COM waits for a key, as later versions do (1.4% of a core at the prompt).
- **`msdos71`, MS-DOS 7.1.** The DOS of Windows 98 SE (`VER`: 7.10.1999) on a bootable CD with its own
  setup (batch files under the GPL around Microsoft's files). The CD boots into a menu whose default,
  after 10 seconds, starts the setup floppy image from the CD. Its dialogues are text-mode boxes;
  the scenario recognises each by its text and answers with the button's hotkey (Alt and the red
  letter). On the empty disk the setup creates one primary partition (GDISK: FAT32, the whole 4 GiB
  disk) and restarts; then the MBR, `C:\DOS71`, a full installation, no AccessDOS, no Add-Ons, no
  startup logo, no EMM386, its IDE CD-ROM driver (VIDE-CDD.SYS) and MSCDEX, its default programs
  (SHARE, DOSLFN, CTMOUSE; no SMARTDRV). The lab keeps the setup's `CONFIG.SYS` and `AUTOEXEC.BAT`
  and only adds WSHIDLE.COM. The check also runs `CHKDSK C:` (it must say "Checking FAT32" and more
  than 2 GB) and `MEM /M MSCDEX`. After the install the CD drive is left empty, and MSCDEX makes it
  D:.

### CD-ROM drivers

`msdos500a` and `msdos331` also get a CD-ROM driver, from FreeDOS rather than from Microsoft: UDVD2
(the IDE/SATA CD/DVD driver FreeDOS loads; free with sources) and SHSUCDX (in place of MSCDEX;
freeware with sources), and for MS-DOS 3.31 HimemX (the XMS driver UDVD2 needs; GPL). They come from
the FreeDOS 1.4 Floppy Edition that the `freedos14` target already uses: `freedos14-cdrom.img` is a
1.44 MB floppy made from its six package disks (`answer_media.freedos_cdrom`: the files taken out of
FreeDOS's package archive and checked by their sha256, on an image that comes out the same byte for
byte), with a `README.TXT` that says where each file comes from:

```sh
wsh-lab media msdos500a --convert /path/to/FD14-FloppyEdition/144m   # the directory with x86DSK01-06.img
```

The first boot inserts it, copies the drivers to `C:\DOS`, and adds `DEVICE=C:\DOS\UDVD2.SYS
/D:CDROM1` to `CONFIG.SYS` (after `DEVICE=C:\DOS\HIMEMX.EXE` on 3.31) and `C:\DOS\SHSUCDX
/D:CDROM1` to `AUTOEXEC.BAT`. The VM gets an empty CD drive (`ide2: none,media=cdrom`); put a CD
in it and it is drive D:. The check runs `SHSUCDX /D`, which must list D:. UDVD2 reports QEMU's
PIIX3 IDE as "BAD Controller" (it has no UltraDMA) and reads the drive in PIO mode; reading a CD
works (tried with `DIR D:` on DOS 5 and 3.31).

The disk that came with "MS-DOS 6.22 with CD-Rom Support" (a preinstalled VHD) uses CD1.SYS, the OAK
Technology ATAPI driver (V340), with Microsoft's MSCDEX (CD2.SYS-CD4.SYS beside it are Mitsumi's,
Lite-On's and another of OAK's); those are proprietary and the lab doesn't use them. MS-DOS 7.1's
VIDE-CDD.SYS comes from its own CD. `msdos622` (and so Windows 3.x) doesn't get the FreeDOS drivers
yet; see the roadmap.

## MS-DOS 4.00 from Microsoft's source

In April 2024 Microsoft published the source of MS-DOS 4.00 under the MIT licence
([github.com/microsoft/MS-DOS](https://github.com/microsoft/MS-DOS), `v4.0/src`, beside 1.25 and
2.0). It comes with the tools it was built with (MASM, Microsoft C 5.10, LINK, NMAKE and the message
tools), so it can be built again, and the result may be shared with the licence beside it. The lab
builds it under FreeDOS in QEMU (`e2e/sparc/msdos4.py`), writes a bootable install floppy from the
result, and installs it as the target `msdos400`, by hand like `msdos331`, with the same first boot,
CD-ROM driver and check:

```sh
wsh-lab media msdos400 --convert /path/to/FD14-FloppyEdition/144m   # with MS-DOS-2d04cacc.tar.gz put there
wsh-lab install msdos400 --vmid 137 --check                         # ~7 min
```

**The source.** One commit has the 4.0 tree, `2d04cacc5322951f187bb17e017c12920ac8ebe2` (2024-04-25,
"MZ is back!", still the head of `main`); nothing was fixed in it later. The lab takes GitHub's
archive of that commit, `MS-DOS-2d04cacc.tar.gz` (123,130,683 bytes, sha256
`a366c2528f1e3d33c85218bf02fb48cd8dd461ec36f36ca0917571c9e4231f96`):

```sh
curl -L -o MS-DOS-2d04cacc.tar.gz \
  https://codeload.github.com/microsoft/MS-DOS/tar.gz/2d04cacc5322951f187bb17e017c12920ac8ebe2
python3 msdos4.py tree --source MS-DOS-2d04cacc.tar.gz --out v4.0    # the repaired tree, to read
```

**What is damaged in it, and the repair.** Before the release, 20 of the source files went through
a conversion to UTF-8: their CP437 bytes (box drawing, `«`, `»`) were decoded as UTF-8, and every byte
that wasn't valid UTF-8 became U+FFFD, so those bytes are gone from the repository. Most are in
comments; the rest are in SELECT, the installer (the frames of its panels, the characters a path may
contain, its list pointer), and in one assembly-time message of DISPLAY.SYS. `msdos4.py` repairs the
tree: characters that did decode (a pair like `C4 BF`, "─┐", came through as U+013F) are encoded back
to their bytes; each lost byte in a string the program uses is put back from its context (a frame's
corners, sides and dividers, whose widths agree with the panel's own `PANELnn_W` arithmetic); the
lost bytes in comments become `?`. Every rule must match the expected number of lines, and a lost
byte outside a comment that no rule covers is an error. Two choices can't be checked against
anything: the order of SELECT's eight border characters after the three that survived (taken as the
frame's order around), and its pointer character (`»`, a guess). Git also stored the text files with
LF line ends; they get DOS's CRLF back.

**The build.** `msdos4.py build` puts the repaired tree on a 128 MB FAT16 disk and boots FreeDOS
1.4's boot floppy (`x86BOOT.img` of the Floppy Edition, the one `freedos14` installs from) in QEMU
(TCG, a Pentium, 16 MB), with HimemX from the Floppy Edition's package disks (checked by sha256) and
an `FDAUTO.BAT` that sets the environment of the release's `SETENV.BAT` (with the include and library
directories where the tree has them, `TOOLS\BLD\INC` and `TOOLS\BLD\LIB`) and works through the
release's makefiles directory by directory, in their order, with the console on COM1 (`CTTY COM1`:
the serial log is the build log). Then the release's `CPY.BAT` gathers its 62 files, and the script
checks that each was made.

```sh
python3 msdos4.py build --source MS-DOS-2d04cacc.tar.gz --freedos /path/to/FD14-FloppyEdition/144m --out out/
```

The release's tools needed some care, all of it measured:

- **Memory.** FreeDOS without an XMS driver leaves 493K, and MASM runs out of memory on IFSFUNC.
  With HimemX, FreeCOM swaps itself to XMS (567K free). The kernel must stay low (no `DOS=HIGH`):
  a program loaded in the first 64K makes the release's EXEPACKed NMAKE stop with "Packed file is
  corrupt". Each NMAKE that runs another one holds about 47K, so the root `MAKEFILE` (and CMD's,
  DEV's, MEMM's, which only change into each directory and run NMAKE) is followed by the script
  instead of being run: 57 directories.
- **No tool under NMAKE.** In each directory `NMAKE -n` writes the commands into a batch file, which
  runs them (`ECHO ON` under `PROMPT $P$G`, so the log shows each command and its directory). The
  message includes come first: BUILDMSG and NOSRVBLD write the `*.CL?` files beside their target,
  which `-n` can't foresee, so the targets made from a `.skl` file are listed and run on their own
  before the rest.
- **MASM's sensitivity to free memory.** The release's MASM (and NOSRVBLD, both Microsoft C 5.1
  programs) fail on a few sources at some sizes of free memory and not at others, to the paragraph:
  "End of file encountered on input file", a plain `If (not sharef)` line taken for an include, a
  null pointer assignment, or a hang (`DOS\MKNODE.ASM`, `DOS\MACRO2.ASM`, `DOS\DIR2.ASM`,
  `CMD\DISKCOPY\DCOPYSM.ASM`), under FreeDOS and MS-DOS 6.22 alike, alone or in the build. File
  handles aren't it (a probe showed the same 15 free under NMAKE as under COMMAND.COM). So a failed
  or hung attempt (no log output for 300 s) isn't the end: the script deletes the object of the
  command that failed, boots again with another `BUFFERS=` (about 0.5K less or more free memory),
  and `NMAKE -n` lists only what is left. `DCOPYSM.ASM` hangs with `BUFFERS=20` and 31 and
  assembles with 42, so the script starts with 42: the whole tree then builds in one attempt.

The source files get a fixed 1988 date and the guest clock a later one (NMAKE compares them). Three
builds gave the same bytes, all 62 files of `CPY.BAT` and the floppy: two with three attempts each
(1498 s and 1623 s, starting from `BUFFERS=20`) and the `--convert` in the PVE test node with one
(about 15 minutes on the lab host).

**The floppy.** `msdos400-disk1.img` (1.44 MB) has MS-DOS 4.00's boot sector from the build (which
EXE2BIN leaves at offset 7C00h of `MSBOOT.BIN`; the script writes the 1.44 MB disk's BPB into it),
`IO.SYS` and `MSDOS.SYS` first (hidden, system, read only, from cluster 2 on), `COMMAND.COM`, the
other files of `CPY.BAT` (SELECT, FDISK, FORMAT, SYS, MEM, CHKDSK, DEBUG, the drivers and code
pages: 64 files, 1,095,597 bytes, 275K left), Microsoft's licence as `LICENSE.TXT` and a
`README.TXT` that says where it comes from. Every file has the commit's date and the serial number
is fixed, so the same binaries give the same image: sha256 `b1d5c18196e0a0e75ad40314c2845d66be938d7f39dba16a62e7aed44aeac645`. `lab.py media msdos400
--convert` runs the build and checks that. The MIT licence allows publishing the floppy as it is.

**The install** (`dos4-install.py`): the floppy boots to the date and time questions and `A>`;
FDISK (menu-driven since 4.0) creates the primary DOS partition at the maximum size, active, and
restarts; `FORMAT C: /S` (it asks for a volume label: none); `MD C:\DOS`, `COPY A:*.* C:\DOS`, the
floppy out and Ctrl-Alt-Del. DOS 4.00 has FAT16 partitions up to 2 GB, so the 1 GiB disk is one
partition. It has no HIMEM.SYS: the first boot writes `FILES` and `BUFFERS` only (`CONFIG=plain`, as
for 3.31) and HimemX from the CD-ROM driver floppy for UDVD2; the check runs `MEM`, which 4.00 has.
Through PVE with the published packages (pve-qemu-kvm 11.1.3-4+wsh39): the floppy built by `lab.py media --convert` in the PVE test node (one attempt, about 15 minutes, the checksum above), then the install in 38 s, the first boot in 293 s (WSHIDLE.COM typed in with the DEBUG built from the source, the CD-ROM drivers copied) and the check in 42 s: `VER` "MS-DOS Version 4.00", the marker, `MEM` (561K largest executable program), `SHSUCDX /D` lists D:, 1.5% of a host core at the prompt.

**In CI** (`.github/workflows/msdos400.yml`, GitHub-hosted, weekly and on pull requests that touch it).
MS-DOS 4.00 is the one real Microsoft DOS that public CI may run; the other MS-DOS versions' media
are private and stay in the lab. The floppy is published as `msdos400-disk1.img` in the repository's
`media` release, and `fetch_media.py` downloads it and checks it against the sha256 above
(`targets_dos.py` has the URL). `tests/test_msdos4.py` installs it with the lab's own QEMU (the
published pve-qemu-kvm, TCG, not PVE), as `tests/test_freedos.py` installs FreeDOS, with the
target's own scenarios, the CD-ROM driver floppy made from the FreeDOS zip, and an empty CD drive on
the secondary master. Then the same harnesses as the FreeDOS jobs, given the installed disk instead
of FreeDOS's floppy: the DOS audio cases (`audio_matrix.py qemu --only 'dos-*' --dos-disk`: SB16,
AdLib, PC speaker, the three together, GUS, CS4231A) and the Glide test (`dos-test.sh --dos-disk`:
`GLIDEDOS.EXE` and `GLID3DOS.EXE` through `GLIDE2X.DXE`/`GLIDE3X.DXE`, the demo, wshspace and wshdemo
`-audiotest`, under no memory manager, HimemX, and HimemX with JEMM386), each booting a copy of the
disk with its own `CONFIG.SYS` and `AUTOEXEC.BAT`. A weekly job builds the floppy from the source
archive (from codeload.github.com, checked by size and sha256) and checks that it is still the
published one. In the lab image on the lab host (TCG, pve-qemu-kvm 11.1.3-4+wsh39), 2026-11-29:

| Run | Result | Time |
| --- | --- | --- |
| `tests/test_msdos4.py` | passed: `VER` 4.00, the marker, `MEM` (574K largest program, HimemX holding all 31 MB of extended memory), D: from SHSUCDX, idle 1.1% | 257 s (install 22 s, first boot 199 s, check 33 s) |
| `audio_matrix.py qemu --only 'dos-*' --dos-disk` | 6/6 passed, the same tones as under FreeDOS | 36 s |
| `dos_test.py --dos-disk` (KVM) | 3/3 profiles passed: Glide 2, Glide 3, the demo, both `-audiotest` recordings | 139 s |
| `msdos4.py build` (the source fetched by `fetch_media.py`), then `fetch_media.py --check` | passed: one attempt (`BUFFERS=42`), the same sha256 as the published floppy | 694 s (691 s in QEMU; the download 6 s) |

What runs on 4.00: everything those tests run. AUDTEST needs only DOS's program loader and
`INT 21h`. The DJGPP programs run under FreeDOS's CWSDPMI r7 with no memory manager (raw memory
through INT 15h), over HimemX's XMS, and as a VCPI client under JEMM386; HimemX, JEMM386 and FreeDOS's
FDAPM (`POWEROFF`, for the end of each boot) all load and work on 4.00. What differs: 4.00's `MEM`
has no XMS line (it shows "0 bytes available extended memory" once HimemX has taken it, which is
what the Glide harness checks for the XMS profiles), `SHELL ... /P` runs `C:\AUTOEXEC.BAT` only
(no `/P=file`), `SWITCHES=/N /F` doesn't exist yet, and `%ERRORLEVEL%` isn't a variable in 4.00's
COMMAND.COM (the Glide batch file's "exit" lines are empty there; nothing reads them).

## Idle

DOS has no idle loop of its own: at the `C:\>` prompt it polls the keyboard and calls INT 28h ("DOS
is idle") in between, so a DOS VM keeps one host core at 100% all the time, under TCG and KVM alike.
An idle driver halts the CPU (`HLT`) while DOS waits; the timer and the keyboard interrupts wake it.

- **MS-DOS 6.22: `WSHIDLE.COM`** (in the repository: `e2e/sparc/dos_tools.py com --name wshidle`,
  142 bytes, 304 bytes resident). A TSR that does `STI; HLT` in INT 28h and in INT 2Fh AX=1680h
  ("release the time slice", which Windows-aware DOS programs call while they wait), then goes on to
  the previous handler. The `msdos622` target types it in with `DEBUG` on the first boot (no file
  transfer needed) as `C:\DOS\WSHIDLE.COM` and loads it from `AUTOEXEC.BAT`. By hand: copy it onto
  the disk, add `C:\DOS\WSHIDLE.COM` (or `LH C:\DOS\WSHIDLE.COM` with EMM386) to `AUTOEXEC.BAT`.
  `MEM` still reports 621K of conventional memory free with it (HIMEM, `DOS=HIGH`).
- **MS-DOS's own `POWER.EXE`** (`DEVICE=C:\DOS\POWER.EXE` in `CONFIG.SYS`) idles as well: it calls
  the APM BIOS, which SeaBIOS has, and halts the CPU there. But it also takes keyboard polls
  (INT 16h AH=01h) for idle time, so a program that polls the keyboard in its main loop, as many games
  do, runs 2.5-10 times slower, with `ADV:MAX` (the default), `ADV:REG` and `ADV:MIN` alike.
  `scenarios/dos-firstboot.py` takes it instead of WSHIDLE with `IDLE=power` (not a `wsh-lab install`
  option).
- **FreeDOS 1.4** idles out of the box: its installer writes `lh fdapm APMDOS` into `FDAUTO.BAT`
  (boot menu entries 1-3, the default is 2). Nothing to add; the `freedos14` check verifies it.

Measured through PVE (TCG, the `msdos622` and `freedos14` VMs, `scenarios/dos-idle.py`): host CPU of
the VM at the prompt over 30-60 s, the BIOS timer (ticks per second at 0040:006C), a typed `ECHO`,
and two busy programs that count loop iterations for five seconds (`BUSY.COM`, and `BUSYK.COM`, which
also polls INT 16h AH=01h in every iteration; `dos_tools.py com`). The busy counts vary by about ±20%
from run to run on the shared lab host; the ranges are over 6 runs (MS-DOS without and with
WSHIDLE, three of them alternating) and 2-3 runs for the others.

| Guest | Idle driver | Host CPU at the prompt | Timer | BUSY (millions / 5 s) | BUSYK (thousands / 5 s) |
| --- | --- | --- | --- | --- | --- |
| MS-DOS 6.22 | none | 100% | 18.1-18.4/s | 1043-1416 | 73-105 |
| MS-DOS 6.22 | `WSHIDLE.COM` | **1.1-1.6%** | 18.1-18.2/s | 1005-1380 | 73-87 |
| MS-DOS 6.22 | `POWER.EXE` (ADV:MAX) | 1.2-1.5% | 18.2-18.4/s | 1106-1337 | **9-20** |
| MS-DOS 6.22 | `POWER.EXE ADV:REG` / `ADV:MIN` | 1.1-1.4% | 18.0-18.2/s | 880-1234 | **12-33** |
| MS-DOS 6.22, EMM386 NOEMS | none | 100% | 18.2/s | 1719 | 86 |
| MS-DOS 6.22, EMM386 NOEMS | `WSHIDLE.COM` | 1.5% | 18.2/s | 1429 | 74 |
| MS-DOS 6.22, EMM386 NOEMS | `POWER.EXE` | 1.4% | 18.4/s | 1857 | 19 |
| FreeDOS 1.4 (JEMMEX) | none (`fdapm` removed) | 100% | 18.2/s | 1622 | 80 |
| FreeDOS 1.4 (JEMMEX) | `FDAPM APMDOS` (as installed) | **1.2%** | 18.2/s | 1887 | 97 |
| FreeDOS 1.4 (JEMMEX) | `WSHIDLE.COM` instead | 1.3% | 18.2/s | 1504 | 94 |

The keyboard answered in every run (the typed `ECHO` came back on the screen), and `HLT`
works under EMM386 and JEMMEX (V86 mode) too. Under KVM the same drivers apply; that was not measured.

## The first megabyte

What DOS 6.22 sees between 640K and 1 MB in this VM, measured with `MEM /D`, `EMM386` and UMASCAN
(a 1993 PC Magazine tool that maps 640K-1M in 2K cells), with SeaBIOS 1.17.0 as shipped in
pve-qemu-kvm 11.1, TCG, 32 MB. SeaBIOS's debug log gave the ROM addresses and the free gap.

**Layout of a stock VM** (std VGA, ne2k_pci):

| Range | What | Writable |
| --- | --- | --- |
| C0000-C9FFF | VGA BIOS (40K) | no |
| CA000-CAFFF | the NIC's iPXE ROM (4K after it shrinks itself) | no |
| CB000-CD7FF | `kvmvapic.bin` (10K, QEMU's APIC helper ROM, always loaded) | yes |
| CD800-E8FFF | free, zero-filled, read only: SeaBIOS's "Space available for UMB" (110K) | no |
| E9000-EFFFF | SeaBIOS's own runtime data (UMASCAN sees E8000-EFFFF as RAM) | **yes** |
| F0000-FFFFF | SeaBIOS | no |

**CONFIG.SYS on the stock VM** (no driver loaded high, so "upper memory" is what DOS could use):

| CONFIG.SYS | Conventional free | Upper memory (UMB) | Largest UMB | DOS usable |
| --- | --- | --- | --- | --- |
| none | 575K | 0 | 0 | yes |
| `HIMEM.SYS`, `DOS=HIGH` | 620K | 0 | 0 | yes |
| + `EMM386.EXE NOEMS`, `DOS=HIGH,UMB` | 617K | 98K | 98K, one block from CF4A | yes |
| + `EMM386.EXE NOEMS HIGHSCAN` | 617K | 98K | 98K | yes |
| + `EMM386.EXE NOEMS I=CE00-E8FF` (the gap) | 617K | 102K | 102K | yes |
| + `EMM386.EXE RAM` | 617K | 34K | 34K; 64K EMS page frame at D800 | yes |
| + `EMM386.EXE RAM I=CE00-E8FF` | 617K | 102K | 102K; no page frame reported | yes |
| + `EMM386.EXE NOEMS I=CE00-EFFF` | - | - | - | **no**: boots, then the keyboard is dead |

**VM variants** (EMM386 NOEMS, `DOS=HIGH,UMB`; HIMEM only gives 620K conventional in every variant):

| VM | Option ROMs (SeaBIOS) | Free gap | UMB, default scan | UMB, `I=` the gap | Needs `args:` |
| --- | --- | --- | --- | --- | --- |
| stock (std VGA, ne2k_pci) | VGA C0000, NIC CA000, vapic CB000 | 110K | 98K | 102K | no |
| `vga: cirrus` / `vga: vmware` | the same | 110K | 98K | 102K | no |
| no NIC | VGA, vapic | 114K | 102K | 106K | no |
| `-global ne2k_pci.romfile=` | VGA, vapic | 114K | 102K | 106K | yes |
| no NIC, `-global apic-common.vapic=off` | VGA only | 124K | 114K | **118K** | yes |
| `machine: pc,legacy-bios-layout=1` (ne2k_pci kept) | VGA only | 124K | 114K | **118K** | no |
| dummy ROM 4K | + CD800 | 106K | 94K | 98K | yes |
| dummy ROM 32K | + CD800 | 78K | 66K | 70K | yes |
| dummy ROM 100K (valid) | + CD800 | 10K | 98K (EMM386 maps over it) | 102K | yes |
| the owner's file (text, not a ROM) | none added | 110K | 98K | 102K | yes |

Every UMB was one contiguous block. Conventional memory is 617K with EMM386 loaded and nothing
moved high; loading drivers high (`DEVICEHIGH`, `LOADHIGH`) is what the UMB is for.

**Recommended:**

- Maximum conventional memory with nothing to load high: `HIMEM.SYS` and `DOS=HIGH` (620K).
- Maximum contiguous UMB with plain PVE options: no NIC (or a NIC only when needed), and

  ```text
  DEVICE=C:\DOS\HIMEM.SYS
  DEVICE=C:\DOS\EMM386.EXE NOEMS I=CD00-E8FF
  DOS=HIGH,UMB
  ```

  for 106K in one block (102K without the `I=`). With a NIC the range starts at CE00 (102K).
- The most with a PVE option: **Legacy BIOS memory layout** (below) drops the NIC's option ROM and
  QEMU's vapic ROM (10K) and keeps the NIC: 114K in one block, 118K with `I=CA00-E8FF`.
- The range to include is the free gap SeaBIOS reports: start one 4K page after the last ROM, end
  at E8FF. Never past E8FF: from E9000 on is SeaBIOS's data.

## The dummy option ROM

An old qemu-devel thread ("memory problem with qemu/seabios", 2012) suggested a 100K dummy option
ROM (`-option-rom dummy.rom`) for a program that misbehaved because SeaBIOS 1.7 left the upper memory
area writable. SeaBIOS changed in 2013 (1.7.4): unused upper memory is read only now, and only its
own data at the top of the E segment stays writable.

- **The original command writes no option ROM under Python 3.**
  `python3 -c 'import sys; sys.stdout.write("\x55\xaa\xc8\xcb\x6e" + "\x00"*(100*1024 - 5))'`
  writes text: Python 3 encodes `"\xaa"` as UTF-8, so the file is 102403 bytes starting
  `55 C2 AA C3 88 C3 8B 6E` and has no `55 AA` signature. SeaBIOS ignores it, so the VM is exactly a
  stock one (measured: the same gap and the same UMB as without it).
- **Written as bytes it is valid** (`C8` = 200 blocks of 512 bytes, `CB` = RETF as the init entry,
  `6E` makes the checksum zero):

  ```sh
  python3 -c 'import sys; sys.stdout.buffer.write(b"\x55\xaa\xc8\xcb\x6e" + b"\x00"*(100*1024 - 5))' > dummy.rom
  ```

  `e2e/sparc/dos_tools.py rom --kb 32 --out dummy32k.rom` writes one of any size with the checksum.
- **A valid dummy ROM never helps.** SeaBIOS puts it right after the other ROMs, inside the free
  gap, and write-protects it like them. Up to 64K (size byte below 0x80) EMM386 recognises it as a
  ROM and the UMB shrinks by exactly its size: 4K gave 94K instead of 98K, 32K gave 66K. At 100K
  (size byte 0xC8) neither takes it for a ROM (UMASCAN's source sign-extends the size byte; EMM386
  behaves the same, by measurement) and EMM386 maps its own RAM over it: the UMB is the stock 98K, as if the ROM weren't there. It makes
  no other area read only or more contiguous, and it doesn't protect SeaBIOS's writable data, which
  is above the gap.

## Legacy BIOS memory layout

The only gains beyond plain options come from dropping ROMs: the NICs' (4K for `ne2k_pci`) and QEMU's
vapic ROM (10K). The WSH qemu-server does both for one VM with a key of `machine`:

```sh
qm set 130 --machine pc,legacy-bios-layout=1
```

In the web UI it is **Hardware > Machine > Advanced > Legacy BIOS memory layout** (x86 VMs only).
qemu-server then adds `romfile=` (no option ROM) to every PCI NIC's `-device` and
`-global apic-common.vapic=off` (the abstract APIC type, so it covers QEMU's `apic` under TCG and
`kvm-apic` under KVM). An ISA NIC (`ne2k_isa`) has no ROM to drop. The rest of the VM stays as it was:
the NIC still works for a DOS packet driver, it only can't network-boot (no iPXE). The API refuses the
key on other architectures and with OVMF (`bios: ovmf`), where the option ROMs are UEFI drivers and
there is no upper memory area to gain. No `args:` and no root rights are needed.

Measured through PVE on the `msdos622` VM (TCG; EMM386 `NOEMS`, `DOS=HIGH,UMB`):

| `machine` | SeaBIOS option ROMs | Free gap | UMB, default scan | UMB, `I=` the gap |
| --- | --- | --- | --- | --- |
| `pc` (stock, ne2k_pci) | VGA C0000, NIC CA000, vapic CB000 | 110K (CD800-E8FFF) | 98K from CF4A | 102K |
| `pc,legacy-bios-layout=1` | VGA C0000 only | 124K (CA000-E8FFF) | 114K from CB4A | 118K (`I=CA00-E8FF`) |

The same as removing the NIC and adding `-global apic-common.vapic=off` by hand (measured side by
side). Under KVM the vapic ROM (`kvmvapic.bin` in `info roms`) is gone with the key as well; the UMB
was measured under TCG only.

## VGA retrace (games)

Wolfenstein 3D starts, switches to mode 13h and stays on a black screen. Before it sets the CRTC
start address it polls the VGA input status register (port 3DAh): first for display enable (bit 0
clear), then for several reads in a row with the display blanked (bit 0 set) but not in vertical
retrace (bit 3 clear), which is a horizontal blank. QEMU's default retrace emulation (`dumb`) flips
both bits together on every read, so a read with bit 0 set always has bit 3 set too, and the loop
starts over. Its only way out is a timeout of two ticks of the game's own timer counter, which isn't
running yet at that point: sampled in the lab, the CPU sat in this loop with interrupts off and the
counter at 0 for the whole run, under TCG and under KVM alike. So no memory profile, `CONFIG.SYS` or
driver changes it, and it isn't the attribute controller (`VGAAR` passes on plain `std` with
pve-qemu-kvm 11.1.3-3+wsh2 and later). Doom doesn't wait this way and runs on plain `std`. QEMU's
precise emulation reports both bits with a real CRT's timing. The WSH qemu-server sets it per VM:

```sh
qm set 130 --vga std,retrace=precise
```

In the web UI: **Hardware > Display > VGA retrace: Precise (DOS games)**. qemu-server accepts it with
`std`, `cirrus`, `vmware`, `qxl` and `virtio` (the [display reference](/reference/display/#vga-retrace)),
on x86 only; it was tried with `std` here. No `args:` and no root rights are needed.

Measured through PVE (TCG, an MS-DOS 6.22 VM with the game on D:, sb16-adlib-pcspk):

| `vga` | QEMU command | After `WOLF3D` (60 s, keys pressed at 15, 22, 30 and 40 s) |
| --- | --- | --- |
| `std` | `-device VGA` | mode 13h, black for the whole minute: 2 distinct screens (the prompt and black) |
| `std,retrace=precise` | `-vga none,retrace=precise -device VGA` | the title and menu screens: 12 distinct screens, the last change at 57 s |

In the same lab study on plain QEMU, DOOM, DOOM II, Duke Nukem 3D, Dune, Dune II, Commander Keen 1
and 4 and Leisure Suit Larry 1 ran with the default retrace as well as with the precise one. The
Incredible Machine 1 and 2 stayed on their first screen with both: a different problem.

## Memory profiles

No single `CONFIG.SYS` suits every DOS program: protected-mode games want XMS and no EMS frame in
the way, older ones want EMS, real-mode ones want every K of conventional memory, and a few DOS
extenders refuse to start under EMM386 at all. Four profiles cover them. The text below is for a VM
without a NIC (the free gap starts at CD800; with `ne2k_pci` start the ranges at CE00) and with
QEMU's Sound Blaster 16 (`audio0` or `args: -device sb16`), and assumes `WSHIDLE.COM` in `C:\DOS`
([Idle](#idle)).

**Full** (XMS and upper memory, no EMS): DOS/4GW and other protected-mode games such as Doom and
Duke Nukem 3D, and most programs.

```text
DEVICE=C:\DOS\HIMEM.SYS /TESTMEM:OFF
DEVICE=C:\DOS\EMM386.EXE NOEMS I=CD00-E8FF
DOS=HIGH,UMB
FILES=40
BUFFERS=20
STACKS=9,256
LASTDRIVE=Z
SHELL=C:\COMMAND.COM C:\ /E:1024 /P
```

```text
@ECHO OFF
PROMPT $P$G
PATH C:\DOS
SET BLASTER=A220 I5 D1 H5 T6
LH C:\DOS\WSHIDLE.COM
```

Load CD-ROM, mouse and keyboard drivers with `DEVICEHIGH=` and `LH` as well.

**EMS** (a page frame at D800 and upper memory around it): games that want expanded memory (The
Incredible Machine 2, Dune, King's Quest VII), and DOS/4GW games as well. The same as Full except
the EMM386 line:

```text
DEVICE=C:\DOS\EMM386.EXE RAM FRAME=D800 I=CD00-D7FF I=E800-E8FF
```

Set the frame and the `I=` ranges around it explicitly. With `I=` over the whole gap, EMM386 finds
no room for a frame and quietly has no EMS at all: `MEM` shows no expanded memory, and a game that
needs it says it hasn't enough memory. Give `RAM` no size: EMM386 then takes its EMS and VCPI
memory from all free XMS as programs ask for it. A size caps both, and DOS/4GW games get their
memory through VCPI from that pool: with `RAM 4096` Duke Nukem 3D stops at once, "requires 2607200
more bytes".

With this line one boot runs every game in the table below (with `retrace=precise` for
Wolfenstein 3D), so a startup menu is only needed for programs that refuse EMM386: give those a
second entry without it (Maximum conventional or No EMM386). With
[Legacy BIOS memory layout](#legacy-bios-memory-layout) the free gap starts at CA00, and
`I=CA00-D7FF I=E800-E8FF` gives 55K of upper memory around the frame instead of 43K (measured in the
lab: no NIC, `-global apic-common.vapic=off`, which is what the option does).

**Maximum conventional** (HIMEM only, nothing else loaded): real-mode games that need the most
conventional memory (Commander Keen, Leisure Suit Larry, Dune II):

```text
DEVICE=C:\DOS\HIMEM.SYS /TESTMEM:OFF
DOS=HIGH
```

with the same `FILES`/`BUFFERS`/`SHELL` lines, and only `SET BLASTER` and `C:\DOS\WSHIDLE.COM` in
`AUTOEXEC.BAT`.

**No EMM386** (HIMEM, drivers low): DOS extenders that refuse V86 mode. Like Maximum conventional,
with the drivers loaded low (`DEVICE=`, no `LH`).

`BLASTER=A220 I5 D1 H5 T6` is QEMU's SB16: port 220h, IRQ 5, 8-bit DMA 1, 16-bit DMA 5, type 6. QEMU
has no MPU-401, so no `P330`. MS-DOS 6's startup menu can hold all four in one `CONFIG.SYS`
(`[MENU]`, one block per profile, `GOTO %CONFIG%` in `AUTOEXEC.BAT`);
`e2e/sparc/dos_profiles.py show --flavour msdos --menu` prints one. FreeDOS 1.4's own startup menu
already has entries like Full (1), a compatible JEMMEX (2) and EMS with JEMM386 (3);
`dos_profiles.py show --flavour freedos` prints the four profiles for FreeDOS (JEMMEX `NOEMS`,
JEMMEX `FRAME=D800`, HIMEMX only, HIMEMX with the drivers low).

### Trying profiles with the lab

`e2e/sparc/dos_profiles.py` keeps the profiles as data and tries them on an installed disk without
touching it: for each profile it copies the disk, writes the profile's `CONFIG.SYS` and
`AUTOEXEC.BAT` and small test programs of ours onto the copy with mtools, boots the copy in the
lab's own QEMU and reads the results back from the copy. It measures `MEM`; `EMSCHK.COM` (EMS pages
and frame); `VGARTRC.COM` (does the VGA report display enable on eight reads of port 3DAh in a row,
as Wolfenstein 3D waits for: never with QEMU's default retrace, always with
`retrace=precise`); `VGAAR.COM` (does port 3C0h read back the attribute address in the data
state, what The Incredible Machine needs: `FAIL` before pve-qemu `wsh/0051`); `SNDCHK.COM` (the Sound
Blaster DSP's version, and an AdLib tone and a PC speaker beep that QEMU records into a WAV file);
whether the screen is lit at the end; and QEMU's guest-error log. With a games disk it starts one
game per run, presses its keys and samples the screen and the sound.

```sh
cd e2e/sparc
python3 dos_profiles.py show --flavour msdos                    # the profiles' CONFIG.SYS and AUTOEXEC.BAT
python3 dos_profiles.py run --flavour freedos --disk c.raw --out /work/prof --vga std,retrace=precise
python3 dos_profiles.py run --flavour msdos --disk c.raw --out /work/prof --menu        # the startup menu
python3 dos_profiles.py run --flavour msdos --disk c.raw --games-disk d.raw --games games.txt --out ...
```

It runs in the lab image (`e2e/sparc/Dockerfile`, which has mtools). CI runs it on FreeDOS after
installing FreeDOS from its floppies (`sparc-lab-dos.yml`, `tests/test_dos_profiles.py`): the
FreeDOS profiles, the startup menu and plain `-vga std`, with our own programs only.

### Measured

Lab image with pve-qemu-kvm 11.1.3-3+wsh2, the lab's own QEMU (TCG, Pentium, 32 MB, std VGA with
`retrace=precise`, no NIC, sb16 + adlib + PC speaker), 2026-11-21. In every run below VGARTRC
reported display enable, VGAAR read 20h in both states, `SNDCHK` found DSP 4.05 and its tone and
beep were in the recording, and the screen was lit at the end. Under plain `-vga std` VGARTRC never
saw two reads in a row with display enable; under pve-qemu-kvm 11.1.3-2+wsh16 (without `wsh/0051`)
VGAAR read `00` in the data state.

| Disk | Profile | Conventional free | Largest program | Upper free | EMS (frame) | XMS free |
| --- | --- | --- | --- | --- | --- | --- |
| MS-DOS 6.22 (the lab's `msdos622` install) | as installed (HIMEM, `DOS=HIGH`, WSHIDLE) | 621K | 620K | - | none | 31,552K |
| | Full | 614K | 613K | 107K | none | 31,240K |
| | EMS | 614K | 613K | 42K | 31,936K (D800) | 31,040K |
| | Maximum conventional / No EMM386 | 616K | 616K | - | none | 31,552K |
| MS-DOS 6.22 with a CD-ROM driver, mouse, `KEYB` and an idle TSR | its own `CONFIG.SYS` and `AUTOEXEC.BAT` | 613K | 612K | 63K | none | 20,815K |
| | Full | 613K | 613K | 86K | none | 31,240K |
| | EMS | 613K | 613K | 22K | 31,936K (D800) | 31,040K |
| | Maximum conventional (idle TSR only) | 616K | 616K | - | none | 31,552K |
| | No EMM386 (all of them low) | 595K | 595K | - | none | 31,552K |
| FreeDOS 1.4 (the `freedos14` install) | as installed (menu entry 2: JEMMEX `NOEMS`) | 628K | 628K | 86K | none | 31,073K |
| | Full (JEMMEX `NOEMS`, FDAPM and CTMOUSE high) | 628K | 628K | 94K | none | 31,201K |
| | EMS (JEMMEX `FRAME=D800`) | 626K | 626K | 32K | 31,760K (D800) | 31,249K |
| | Maximum conventional (HIMEMX, FDAPM) | 616K | 615K | - | none | 31,457K |
| | No JEMM (HIMEMX, FDAPM and CTMOUSE low) | 613K | 612K | - | none | 31,457K |

Booted from the MS-DOS 6 startup menu (one `CONFIG.SYS` with the four profiles, the entry picked at
the menu) and from FreeDOS's menu, each entry measured the same as its profile on its own. FreeDOS's
`MEM` also lists 8,592K of EMS under JEMMEX `NOEMS`: JEMM keeps a pool for VCPI, without a frame
(`EMSCHK` finds no EMS device). That disk's own `CONFIG.SYS` loads the Sound Blaster's CSP driver,
which sends commands QEMU's SB16 doesn't know (32 lines in the guest-error log, harmless); no other
run logged any.

**Games per profile** (the MS-DOS 6.22 disk with the drivers above, the games on a second disk,
`retrace=precise`; each game started after the measurements, keys pressed at fixed times, the screen
sampled once a second for 45-75 s). Cells: distinct screens, seconds with sound in the recording.
"Own files" is that disk's own `CONFIG.SYS`/`AUTOEXEC.BAT` (no `BLASTER` set). Every game that
started was still running at the end. The EMS column is the profile as it is now (`RAM` without a
size).

| Game | Own files | Full | EMS | Maximum conventional | No EMM386 |
| --- | --- | --- | --- | --- | --- |
| Doom | 54, 56 s | 55, 54 s | 55, 55 s | 55, 54 s | 55, 55 s |
| Duke Nukem 3D | 62, 70 s | 64, 69 s | 63, 70 s | 62, 69 s | 62, 69 s |
| Wolfenstein 3D | 12, 46 s | 12, 46 s | 12, 46 s | 12, 46 s | 12, 46 s |
| Commander Keen 4 | 17, none | 16, none | 16, none | 18, none | 15, none |
| Leisure Suit Larry 1 | 11, 11 s | 11, 11 s | 12, 11 s | 12, 11 s | 11, 11 s |
| The Incredible Machine | 17, 2 s | 17, 2 s | 17, 2 s | 19, 2 s | 17, 2 s |
| The Incredible Machine 2 | **needs EMS** | **needs EMS** | 20, 42 s | **needs EMS** | **needs EMS** |
| Dune | 40, none | 41, none | 40, none | 19, none | 41, none |
| Dune II | 16, 37 s | 17, 37 s | 18, 38 s | 17, 37 s | 16, 37 s |

- **Duke Nukem 3D and the EMS pool**: under EMM386 DOS/4GW gets its memory through VCPI, from
  EMM386's EMS pool. The first version of the EMS profile had `RAM 4096`, which limits the pool to
  4 MB, and Duke Nukem 3D stopped at once ("requires 2607200 more bytes"). With `RAM` and no size
  (the profile now) the pool is all free XMS and Duke Nukem 3D runs as under Full. Under Full
  (`NOEMS`) EMM386 still offers VCPI from XMS, which is why it ran there.
- **Wolfenstein 3D needs `retrace=precise`**: the same run under the Full profile with plain
  `-vga std` showed 2 distinct screens (the prompt and black) and no sound in 60 s, and VGARTRC
  timed out (longest run of display enable: 1 read); with `retrace=precise`, 12 screens and 46 s of
  sound. Doom on plain `std` ran as with the precise retrace (54 screens, 54 s of sound). With an EMS
  page frame and every driver high, on plain `std` Wolfenstein 3D stayed black as well (1 distinct
  screen): it is the retrace loop in [VGA retrace](#vga-retrace-games), not memory.
- **The Incredible Machine 2** needs 256K of EMS and says so without it; only the EMS profile runs
  it (with the 3C0h fix it shows its screens). It is also sensitive to the memory manager: with the
  same EMS line but Windows 95's `HIMEM.SYS` and `EMM386.EXE` (4.95) in place of MS-DOS 6.22's, it
  stayed on its loading clock on a black screen; tools that move DOS's own data (files, buffers,
  `LASTDRIVE`, the shell) into upper memory had the same effect in most combinations tried, for 3-8K
  more conventional memory. Use MS-DOS 6.22's own `HIMEM.SYS` and `EMM386.EXE` with it.
- Keen 4 and Dune made no sound in the sampled time with any profile; Doom, Duke Nukem 3D,
  Wolfenstein 3D and Dune II played sound with every profile that ran them, also with the disk's own
  files without `BLASTER` (they keep their own sound settings).

## Known issues

- **`ne2k_isa` doesn't start.** qemu-server offers the model but puts the ISA card on the PCI bus:
  `Device 'ne2k_isa' can't go on PCI bus`. Until that is fixed, use `ne2k_pci` (4K of option ROM) or
  no NIC.
- **No per-NIC ROM option in PVE.** `machine: ...,legacy-bios-layout=1` drops the ROM of every NIC
  of the VM (and the vapic ROM); removing only one NIC's ROM still needs
  `args: -global ne2k_pci.romfile=` (root only).
- **The Incredible Machine 1 and 2 show a black screen while their music plays.** QEMU's VGA read
  the attribute controller's address register (port 3C0h) as 0 when its flip-flop was in the data
  state; the games save the address that way while loading the palette and write it back, which
  turns the display off (the palette address source bit) for as long as they run. Every `vga`
  model QEMU offers has the same code, so changing it doesn't help. pve-qemu patch `wsh/0051`
  returns the address in both states, as the VGA does; pve-qemu-kvm 11.1.3-3+wsh2 and later have it
  (`VGAAR.COM` in [Memory profiles](#trying-profiles-with-the-lab) checks it).
  The Incredible Machine 2 also needs 256K of EMS (EMM386 with `RAM`); without it, it stops with
  "You do not have enough memory to run this program".
- **EMM386 must not include the top of the E segment.** `I=` up to EFFF lets DOS boot, then the
  keyboard is dead: SeaBIOS's data at E9000-EFFFF was handed out as UMB. Stay within the gap.
