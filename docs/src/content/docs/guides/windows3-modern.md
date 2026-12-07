---
title: Windows 3.x with a modern display, pointer and sound
description: Windows 3.1 and Windows for Workgroups 3.11 at 1024x768 and above on QEMU's standard VGA with WINVBE, an absolute USB tablet pointer with WINUSB, and HD Audio sound with WINAUDIO, from floppies built from source
---

Windows 3.x set up the usual way (see [DOS, Windows 3.x](/guides/dos/#windows-3x)) runs Windows' own VGA
driver: 640x480 in 16 colours, and a PS/2 mouse that moves relative to where Windows thinks the
pointer is, so the pointer in the console and the host's pointer drift apart, and no sound. Three
GPL-3.0 drivers by ages2001 fix that on an unchanged VM type:

- **WINVBE** is a display driver for Windows 1.x to 3.11 (and 9x) that sets VESA BIOS Extensions
  modes, and on QEMU's standard VGA programs the Bochs DISPI interface directly: 640x480 up to the
  largest mode that fits the video memory, in 8, 15, 16, 24 or 32 bits per pixel.
- **WINUSB** is a USB stack for DOS and Windows 3.x (UHCI, OHCI, EHCI, xHCI; keyboards, mice,
  tablets, disks). Its mouse driver `WINMOUSE.DRV` puts the Windows pointer at the absolute position
  a USB tablet reports: QEMU's `usb-tablet`, which follows the host's pointer in the console.
- **WINAUDIO** is a sound driver for DOS and Windows 3.x (and 9x) on HD Audio, AC'97, Ensoniq
  AudioPCI and Sound Blaster Live!: `WINSOUND.DRV` for Windows' wave, MIDI (a General MIDI
  synthesizer) and mixer, and Sound Blaster 16 emulation for DOS programs, in plain DOS and in
  Windows' MS-DOS boxes. On PVE it drives the `audio0` device (`intel-hda` or `AC97`).

wsh-pve builds them from source at pinned commits into 1.44 MB floppies with no Microsoft file and
no firmware on them (the retro driver pack, `retro-drivers/` in the repository), and the lab installs
and checks them on top of the `wfw311` and `win31` targets. WINDISK, the fourth driver of the same
family, was tried and left out (see [WINDISK](#windisk)).

## The VM

The [DOS VM](/guides/dos/#the-vm) with one change: the USB tablet on.

| Option | Value | Why |
| --- | --- | --- |
| USB tablet | on (`tablet: 1`) | On `machine: pc` qemu-server adds a PIIX3 UHCI controller and `usb-tablet` on its first port: what WINUSB drives. |
| Display | `vga: std` | The standard VGA has the Bochs DISPI registers WINVBE programs, and a VGA core for DOS, Setup's text part and full-screen MS-DOS boxes. 16 MB of video memory (QEMU's default) holds 1024x768 in 32 bpp four times over; for larger modes raise it (`vga: std,memory=32`). |
| Mouse | PS/2 stays | The PS/2 mouse is still there for DOS programs; Windows uses the tablet. |

```sh
qm set <vmid> --tablet 1 --vga std
```

Do **not** use `bochs-display`: it has the DISPI registers but no VGA core, so DOS and the text-mode
parts of Windows show nothing. `cirrus` and `vmware` have no DISPI interface WINVBE knows.

## The floppies

```sh
make retro-drivers        # build/retro-drivers/ (Docker)
```

| File | What |
| --- | --- |
| `winvbe-<commit>.img` | `INSTALL.EXE` and the drivers for each Windows (`WIN31`, `WIN30`, `WIN2X`, `WIN1X`): `WINVBE.DRV`, `WINVBE.386`, `WINVBECF.EXE` (the settings program), the `WVB*.FON` system fonts, `WVBPOWER.SCR`; licence and source notes |
| `winusb-<commit>.img` | `DOS\INSTUSB.EXE`, `DOS\WINUSB.SYS` and the DOS tools, `WIN3X\WINUSB.386`, `WIN3X\WINMOUSE.DRV`, `WIN3X\WINWHEEL.EXE`; the manual, licence and source notes |
| `winaudio-<commit>.img` | `DOS\INSTAUD.EXE`, `DOS\WINAUDIO.SYS` and the DOS tools (`AUDTEST`, `AUDMIX`, `WININFO`), `WIN3X\WINSOUND.DRV` and the Windows programs (volume control, sound test); the manual, licence and source notes |
| `*-src.tar.gz` | The corresponding source of each floppy: the commit's source tree and the build files |
| `SHA256SUMS`, `CONTENTS.txt` | Checksums; every file on each floppy with its size and sha256 |

The same inputs give the same bytes (fixed serial numbers and dates, sorted files), so the lab pins
the floppies by sha256 (`targets_dos.py`, `RETRO_DRIVERS`). The published copies are assets of the
`media` release, next to their source; `fetch_media.py /mnt/os/floppy winvbe-<commit>.img
winusb-<commit>.img winaudio-<commit>.img` puts them into the lab's floppy directory.

## Installing by hand

From DOS, with Windows set up for VGA and not running:

```bat
A:\INSTALL /W:1024 /H:768 /D:16 /DIR:C:\WINDOWS
```

with the WINVBE floppy in A:, then, for full-screen MS-DOS boxes on QEMU (see [QEMU quirks](#qemu-quirks)):

```bat
ECHO VddMode=1>>C:\WINDOWS\SYSTEM.INI
```

and with the WINUSB floppy:

```bat
A:\DOS\INSTUSB /W:C:\WINDOWS /NOSOUND
```

and restart the VM (INSTUSB adds `WINUSB.SYS` to `CONFIG.SYS`). `WIN` then starts in the new mode with
the tablet pointer; the first start makes a WINVBE and a WINUSB group in Program Manager.

- WINVBE's `INSTALL /LIST` shows the modes, `/AUTO` takes the monitor's preferred one, `/VGA` goes back
  to Windows' VGA driver. Without options it asks. In Windows, `WINVBECF.EXE` changes the mode.
- `INSTALL` reuses what Windows' VGA setup already has (the VGA fonts, grabbers and `*vddvga`), so it
  needs nothing from Microsoft's disks. Windows' own Setup ("Change system settings", "Other display")
  isn't supported from this floppy: WINVBE's `OEMSETUP.INF` names Microsoft files that the floppy
  doesn't carry.
- `INSTUSB` without `/NOSOUND` adds WINUSB's USB audio driver as well; the lab's VM has no USB sound
  device. `UNINUSB` removes WINUSB again.

## Sound with WINAUDIO

The VM needs a sound device. qemu-server's `audio0` puts it behind the second PCI bridge (`02:0c.0`);
WINAUDIO finds it there:

```sh
qm set <vmid> --audio0 device=intel-hda,driver=spice   # or device=AC97; driver=none|spice|wav
```

`intel-hda` gets the `hda-micro` and `hda-duplex` codecs; WINAUDIO plays through the first one.
`driver=spice` sends the sound to a SPICE client; with noVNC there is no sound in the browser, and
`driver=wav` records it into `/var/run/qemu-server/<vmid>-audio0.wav` on the node (what the lab
checks). Then, from DOS with the WINAUDIO floppy in A:

```bat
A:\DOS\INSTAUD /W:C:\WINDOWS
```

and restart. `INSTAUD` copies the files into `C:\WINDOWS`, adds `WINAUDIO.SYS` to `CONFIG.SYS` and
`SET BLASTER=A220 I5 D1 H5 P330 T6` to `AUTOEXEC.BAT`, makes `WINSOUND.DRV` the wave, MIDI and aux
driver in `SYSTEM.INI`, points the MIDI Mapper's "General MIDI" setup at WINAUDIO's synthesizer, and
keeps the originals (`*.WNA`). At the restart `WINAUDIO.SYS` reports the device (`HD Audio 8086:2668 at
PCI 02:0c.0, IRQ 11, 48000 Hz`) and starts its own V86 monitor for the Sound Blaster emulation; the
VxD takes the device over when Windows starts in 386 Enhanced Mode, and gives it back when Windows
ends. In DOS, `AUDTEST` lists the devices and `AUDTEST TONE 1000` plays a test tone; `UNINAUD` removes
WINAUDIO again.

- **Windows' own sounds.** Windows 3.x plays its start and exit sounds only with a `[sounds]` section
  in `WIN.INI`, which the batch setup of the lab's disks doesn't write. The lab's first boot adds
  `SystemStart=tada.wav` and `SystemExit=chimes.wav` (Windows' own files) after `INSTAUD`
  (`_win3.WIN_SOUNDS`); by hand, Control Panel, Sound.
- **CPU use.** WINAUDIO polls its core: in DOS from the timer and DOS idle interrupts, switching to
  protected mode each time, and in Windows every 10 ms. Under TCG the guest then took 38-53% of a core
  at the DOS prompt (with `WINAUDIO.SYS /NOSB` or `/NOV86` as well), against 4% without WINAUDIO, and
  37-57% in Program Manager with the Sound Blaster emulation on, 6% with `/NOSB` or `/NOV86` (no
  emulation). The lab records these numbers without a limit for the `-audio` targets. KVM not tried.
- **Sound Blaster emulation.** It needs WINAUDIO's own V86 monitor (no EMM386) and takes the Sound
  Blaster ports; `WINAUDIO.SYS /NOSB` turns it off, `/NOV86` keeps DOS in real mode (no emulation).
  The emulation itself (a DOS game) wasn't tried.

## With the lab

```sh
wsh-lab install win31-modern --vmid <vmid> --check
wsh-lab install wfw311-modern --vmid <vmid> --check
wsh-lab install win31-audio --vmid <vmid> --check     # and wfw311-audio: with WINAUDIO as well
```

These are the `win31` and `wfw311` targets with `tablet: 1` and the two driver floppies as further
first-boot media. After Windows' setup the first boot inserts the WINVBE floppy and runs `INSTALL`
at 1024x768x16, inserts the WINUSB floppy and runs `INSTUSB`, checks `SYSTEM.INI` and `CONFIG.SYS`,
restarts, and starts Windows once (it must come up at 1024x768 in 16 bpp). The check then does what
the `win31` check does, and in addition:

- **The mode.** The screenshot (QMP `screendump`) must be 1024x768 and have more than a handful of
  colours, and the standard VGA's Bochs DISPI registers, read through its MMIO BAR (`query-pci`,
  `pmemsave` at BAR 2 + 0x500), must say enabled, 1024x768, 16 bpp: the mode the display really is in.
- **The pointer.** With Program Manager still minimized, QMP `input-send-event` sends absolute
  positions (0-32767 on each axis, which QEMU hands to the USB tablet) for three points across the
  screen. Between two screenshots only the pointer may change, and the arrow's tip must be within 3
  pixels of the point sent. WINVBE draws the pointer into the frame buffer, so the screenshots show it.

The floppies are assets of the `media` release and in the lab's floppy directory, so the weekly
install matrix installs both targets like the other Windows 3.x targets.

The `win31-audio` and `wfw311-audio` targets are the `-modern` ones with `audio0:
device=intel-hda,driver=wav` and the WINAUDIO floppy as one more first-boot medium. The first boot
also runs `INSTAUD`, checks `SYSTEM.INI` (`wave=winsound.drv`) and `CONFIG.SYS`, and adds Windows'
start and exit sounds to `WIN.INI`; the restart loads `WINAUDIO.SYS`. The check additionally reads
the wav recording:

- **DOS.** `AUDTEST` must list a device with its sample rate, and `AUDTEST TONE 1000` must put a
  1000 Hz tone of 1.5-2.6 s into the recording (what was recorded after the command was typed,
  analysed with `e2e/audio/wavcheck.py`).
- **Windows.** What the recording got between `WIN` and Program Manager must hold at least 0.5 s of
  sound: Windows' start sound, played by `WINSOUND.DRV` through WINAUDIO's VxD.

The WINAUDIO floppy and its source tarball are assets of the `media` release, so the weekly matrix
installs these two targets like the others.

### Measured

The first boot's driver part and the check, in the lab's own QEMU (pve-qemu-kvm 11.1.3-4+wsh41, TCG,
the profile above), on copies of the stored `win31` and `wfw311` disks, 2026-12-07:

| Target | Driver part of the first boot | Check |
| --- | --- | --- |
| `win31-modern` | passed: INSTALL and INSTUSB unattended (about 16 s each), restart with WINUSB.SYS, Windows up at 1024x768x16 (DISPI enabled, 1024x768, 16 bpp) | passed: 1024x768x16 by screenshot and DISPI; pointer at (716,230), (460,652), (307,499): the arrow's tip exactly there (0 px off); Program Manager by OCR; host CPU 4.2% at the prompt, 5.7% at Program Manager |
| `wfw311-modern` | passed, as `win31-modern` | passed, as `win31-modern`; 4.0% / 5.9% |

Each run took about 4 minutes (first boot from the stored disk 110 s, check 113 s). The full install from
the MS-DOS floppies (`wsh-lab install ... --check` on PVE) wasn't run for these targets yet.

With WINAUDIO, the same way (the lab's own QEMU with the same `intel-hda` device and codecs and the
wav backend), 2026-12-07:

| Target | Driver part of the first boot | Check |
| --- | --- | --- |
| `win31-audio` | passed: INSTALL, INSTUSB and INSTAUD unattended (INSTAUD about 24 s), `[sounds]` added, restart with WINUSB.SYS and WINAUDIO.SYS (`HD Audio 8086:2668 at PCI 02:0c.0, IRQ 11, 48000 Hz`, Sound Blaster emulation), Windows up at 1024x768x16 | passed: as `win31-modern`, and `AUDTEST TONE 1000`: 999.8 Hz for 1.9 s in the recording; Windows' start sound: 1.6 s of sound between `WIN` and Program Manager; host CPU 49% at the prompt, 47% at Program Manager |
| `wfw311-audio` | passed, as `win31-audio` | passed, as `win31-audio`; tone 999.8 Hz for 2.0 s, start sound 0.7 s; 39% / 57% |

Each run took about 5 minutes (first boot 146 s, check 131-134 s). The `-audio` targets weren't run
on PVE yet (qemu-server's `audio0` with `driver=wav`), and `AC97` wasn't tried.

## QEMU quirks

- **Full-screen MS-DOS boxes and `VddMode`.** With WINVBE's default on QEMU's standard VGA (`VddMode`
  0: `WINVBE.386` alone saves and restores the display), Windows 3.1 and WfW 3.11 came back from a
  full-screen MS-DOS program (the check's probe) to a black text screen with the DISPI interface off;
  the program itself had run. With `VddMode=1` in `SYSTEM.INI` `[WINVBE]` (the VDD tells the driver to
  leave and set its mode, INT 2Fh 4001h/4002h) Windows' desktop comes back. The lab's first boot adds
  that line after `INSTALL` (`_win3.WINVBE_SETTINGS`); by hand, add it to the end of `SYSTEM.INI`,
  where `INSTALL` puts `[WINVBE]`. Seen under TCG; KVM not tried.
- **SeaBIOS and USB devices.** WINUSB's manual: DOS boxes can close while SeaBIOS still drives a USB
  keyboard or mouse it found at boot. With the lab's VM (PS/2 keyboard, only the tablet on USB) the
  check's full-screen MS-DOS box ran and returned; other DOS programs weren't tried. If DOS boxes
  close, see WINUSB's manual (`/O`, `/NOPS2`).
- **INSTUSB and CD drives.** `INSTUSB` also adds `WINUCD.SYS` and `LASTDRIVE=Z` to `CONFIG.SYS` and
  `MSCDEX /D:WINUCD01` to `AUTOEXEC.BAT` (for USB CD/DVD drives), and WINUSB.SYS reserves drive letters
  for USB disks (`D:`, `E:`); the originals are kept as `CONFIG.WNU` and `AUTOEXEC.WNU`.
- **Program Manager groups.** Both installers create their group at the next start of Windows; when
  they run together, WINUSB's items can end up in the WINVBE group. Cosmetic.
- **Video memory.** The largest mode is limited by the VGA's memory: width x height x bytes per pixel
  must fit (`vga: std,memory=<MB>`).
- **TCG.** In 16 bpp at 1024x768 the screen has ten times the bytes of VGA's 640x480 in 4 bits per
  pixel; how much slower redrawing is under TCG has not been measured.

## WINDISK

[WINDISK](https://github.com/ages2001/WINDISK) (IDE, AHCI, NVMe, CD/DVD and SD driver, GPL-3.0) builds
the same way, and its `WINDISK.386` would give Windows 3.1 32-bit disk access (FastDisk) for disks
that `WDCTRL` can't drive, such as the lab's 1 GiB disk. On the lab's VM it gave nothing: `WINDISK.SYS`
leaves a disk on an IDE channel the BIOS uses alone ("on an IDE channel the BIOS uses ... skipped"),
which is the only disk there, and after Windows had run its log showed no 32-bit disk access. With the
disk on AHCI (`-device ahci`, the lab's own QEMU) WINDISK took the disk, but its log on QEMU's debug
port (`WINDISK.SYS /V`) showed no FastDisk lines either; not looked into further.
Its DOS CD driver (`WINCD.SYS`) only matters with an IDE or AHCI CD drive. So it isn't in the pack;
`retro-drivers/` could add it in a few lines once a VM type needs it (a VM with AHCI or NVMe disks
and the full Windows 3.x setup on them).

## Licences and what is not on the floppies

WINVBE, WINUSB and WINAUDIO are GPL-3.0 (`COPYING.TXT` on each floppy). WINVBE has parts under the MIT licence
(Mesa, x86emu; `MESA.TXT`, `X86EMU.TXT`), and its large system fonts are drawn from the DejaVu fonts
(`FONTS.TXT`). Each floppy's `SOURCES.TXT` names the upstream commit, and the complete corresponding
source is the `*-src.tar.gz` published next to it (the commit's source and the build files), as
GPL-3.0 section 6 asks for the object code.

WINVBE's repository also carries Microsoft's files for its own releases (fonts, grabbers,
`VDDVGA30.386`, `WIN.CNF`) and builds its drivers with bitmaps taken from Microsoft's VGA drivers when
they are there (`msfiles/stock`). wsh-pve builds only the source tree: there is no `msfiles`, so the
drivers get WINVBE's own artwork, and `retro-drivers/check_media.py` fails the build when any file on
a floppy isn't one the build made or wrote, has the name of one of those Microsoft files, or has the
same bytes as any file in those folders or as WINVBE's own prebuilt drivers. Windows 9x is left out
for now: WINVBE's 9x package needs a Mesa build for its OpenGL parts, WINUSB's 9x files don't fit on
the floppy next to the DOS and Windows 3.x ones, and WINAUDIO's 9x package is left out with them.

WINAUDIO's repository carries DSP firmware (`src/firmware`: Intel AVS and Sound Open Firmware images
and a Cirrus Logic codec's, under their own non-free licences) that only its Windows 9x package uses,
for notebooks with an Intel audio DSP. The build takes WINAUDIO's tree without `src/firmware`, drops
the firmware folder from its layout, and fails when that folder is there; `check_media.py` also fails
when any file on a floppy has the name or the bytes of one of those firmware files, or the name of a
Microsoft DOS or Windows file that the installers refer to (`HIMEM.SYS`, `MSCDEX.EXE`,
`MMSYSTEM.DLL`, ...), and the source tarball leaves `src/firmware` out as well. The DOS and Windows
3.x drivers don't need it: QEMU's HD Audio has no DSP.
