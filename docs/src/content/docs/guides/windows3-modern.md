---
title: Windows 3.x with a modern display and pointer
description: Windows 3.1 and Windows for Workgroups 3.11 at 1024x768 and above on QEMU's standard VGA with WINVBE, and an absolute USB tablet pointer with WINUSB, from floppies built from source
---

Windows 3.x set up the usual way (see [DOS, Windows 3.x](/guides/dos/#windows-3x)) runs Windows' own VGA
driver: 640x480 in 16 colours, and a PS/2 mouse that moves relative to where Windows thinks the
pointer is, so the pointer in the console and the host's pointer drift apart. Two GPL-3.0 drivers by
ages2001 fix both on an unchanged VM type:

- **WINVBE** is a display driver for Windows 1.x to 3.11 (and 9x) that sets VESA BIOS Extensions
  modes, and on QEMU's standard VGA programs the Bochs DISPI interface directly: 640x480 up to the
  largest mode that fits the video memory, in 8, 15, 16, 24 or 32 bits per pixel.
- **WINUSB** is a USB stack for DOS and Windows 3.x (UHCI, OHCI, EHCI, xHCI; keyboards, mice,
  tablets, disks). Its mouse driver `WINMOUSE.DRV` puts the Windows pointer at the absolute position
  a USB tablet reports: QEMU's `usb-tablet`, which follows the host's pointer in the console.

wsh-pve builds both from source at pinned commits into two 1.44 MB floppies with no Microsoft file
on them (the retro driver pack, `retro-drivers/` in the repository), and the lab installs and
checks them on top of the `wfw311` and `win31` targets.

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
| `*-src.tar.gz` | The corresponding source of each floppy: the commit's source tree and the build files |
| `SHA256SUMS`, `CONTENTS.txt` | Checksums; every file on each floppy with its size and sha256 |

The same inputs give the same bytes (fixed serial numbers and dates, sorted files), so the lab pins
the floppies by sha256 (`targets_dos.py`, `RETRO_DRIVERS`). The published copies are assets of the
`media` release, next to their source; `fetch_media.py /mnt/os/floppy winvbe-<commit>.img
winusb-<commit>.img` puts them into the lab's floppy directory.

## Installing by hand

From DOS, with Windows set up for VGA and not running:

```bat
A:\INSTALL /W:1024 /H:768 /D:16 /DIR:C:\WINDOWS
```

with the WINVBE floppy in A:, then with the WINUSB floppy:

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

## With the lab

```sh
wsh-lab install win31-modern --vmid <vmid> --check
wsh-lab install wfw311-modern --vmid <vmid> --check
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

Both targets have `matrix_skip` until the floppies are in the lab's floppy directory: the weekly
install matrix installs them only on request (`--reinstall win31-modern`).

## QEMU quirks

- **SeaBIOS and USB devices.** WINUSB's manual: DOS boxes can close while SeaBIOS still drives a USB
  keyboard or mouse it found at boot. The lab's VM keeps the PS/2 keyboard and has only the tablet on
  USB; whether SeaBIOS takes the tablet for a boot mouse has not been checked yet. If DOS boxes close,
  see WINUSB's manual (`/O`, `/NOPS2`).
- **Video memory.** The largest mode is limited by the VGA's memory: width x height x bytes per pixel
  must fit (`vga: std,memory=<MB>`).
- **TCG.** In 16 bpp at 1024x768 the screen has ten times the bytes of VGA's 640x480 in 4 bits per
  pixel; how much slower redrawing is under TCG has not been measured.

## Licences and what is not on the floppies

WINVBE and WINUSB are GPL-3.0 (`COPYING.TXT` on each floppy). WINVBE has parts under the MIT licence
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
for now: WINVBE's 9x package needs a Mesa build for its OpenGL parts, and WINUSB's 9x files don't fit
on the floppy next to the DOS and Windows 3.x ones.
