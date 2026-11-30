wshgames - the four wsh-pve 3dfx games
======================================

wsh-pve commit @COMMIT@, published with the guest drivers of
qemu-3dfx @REV@:
  https://github.com/hwinther/wsh-pve/releases/tag/qemu-3dfx-drivers-@REV@

  WSHSPACE  space exploration and asteroid mining
  WSHRACER  anti-gravity hover racer
  WSHKEEP   dungeon crawler
  WSHCNC    Commit Wars, real-time strategy

Each game is one program without data files. The keys and options are in the README of its
directory. All builds are for a Pentium (no CMOV, MMX or SSE).

What's inside
  The zip and the CD (wsh-games-@REV@.iso); on the CD the files are in its root directory:
    <GAME>\<GAME>.EXE       Windows 9x/ME/2000/XP: Glide 2, Glide 3 or OpenGL
    <GAME>\DOS\<GAME>.EXE   DOS (DJGPP): Glide 2; also Glide 3 (-api glide3), except WSHSPACE
    <GAME>\README.TXT
  The CD and the Linux tarball (wshgames-linux-@REV@.tar.gz), in LINUX on the CD:
    wshspace, wshracer, wshkeep, wshcnc   i386 Linux (glibc 2.0 or later): Glide 2
    The tarball also has each game's README (wshspace.txt and so on).

What they need
  On the host: a VM with "3DFX/Mesa" enabled (pve-qemu-kvm's qemu-system-x86_64-3dfx), and the
  wsh-openglide package for Glide (OpenGL doesn't need it). In the guest: the drivers of the
  same qemu-3dfx revision as the host binary (its --version names it; the wrappers refuse
  another one). They are not in here: get qemu-3dfx-drivers-<rev>.zip, or for Linux
  qemu-3dfx-linux-glide-<rev>.tar.gz, from the release with the host's revision.

  Windows 9x/ME    FXMEMMAP.VXD, GLIDE2X.DLL and GLIDE3X.DLL in C:\WINDOWS\SYSTEM
  Windows 2000/XP  FXPTL.SYS in system32\drivers, the Glide DLLs in system32, and INSTDRV.EXE
                   run as Administrator
  OpenGL           the drivers' OPENGL32.DLL next to the game's EXE, so copy the game to the
                   hard disk first. -hostgl uses the system's OpenGL in a window instead, with
                   no drivers and no 3DFX/Mesa.
  DOS              GLIDE2X.DXE (GLIDE3X.DXE for -api glide3) in the current directory or in one
                   named in LD_LIBRARY_PATH, and a DPMI host: CWSDPMI.EXE next to the game or on
                   the PATH (FreeDOS has it). From the CD, copy the game to the hard disk first.
  Linux            libglide.so.2 and libglide2x.so in /usr/lib, then ldconfig; run as root, from
                   a text console (the wrapper uses /dev/mem)

How to run them
  Windows  start the EXE and pick the API, or pass -api glide2, -api glide3 or -api opengl
  DOS      go to the game's directory on the hard disk and start the EXE
  Linux    ./wshspace (or another game)
  Any      -check draws a test picture and prints PASS or FAIL; -nosound turns the sound off
