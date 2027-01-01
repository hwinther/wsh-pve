#!/usr/bin/env python3
"""Run a fixed list of lab cases (scenario + variables) one after another and summarise them.

    matrix.py smoke --runs /mnt/runs/m1 [--disks /mnt/os/disks] [--iso /mnt/os/iso]
    matrix.py benchdisk --runs /mnt/runs/b1 [--bench /mnt/os/disks/bench-sol26.raw]

Each case runs `lab.py run` in <runs>/<case>/. A case that boots an installed disk gets a sparse copy
of it there (the image in --disks is never booted), deleted again when the case is done, so <runs>
ends up with only the evidence: result.json, index.html, steps.log, screenshots. Prints the summary
as a Markdown table (also written to <runs>/summary.md) and exits 1 if any case failed.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# name -> [(case, scenario, installed disk or None, install CD or None, variables)]
# The installed disks (End User installs by solaris-install-serial.py on SS-5) and the CD.
SOL26, SOL251 = "sol26-enduser-installed.raw", "sol251-enduser-installed.raw"
SOL26PMC = "sol26-enduser-pmc-installed.raw"  # SOL26 + the pmc driver (README: "Idle")
SUNOS414 = "sunos414-installed.raw"  # Quick Install, Programmer set (README: "SunOS 4.1.4")
SUNOS = {"PROMPT": "login:", "BUSY": "dd if=/dev/zero of=/dev/null count=20000"}
NETBSD111 = "netbsd111-installed.raw"  # sysinst Minimal installation (README: "Idle")
PLAN9CD = "other-os/plan9-2e.iso"  # Plan 9 2nd Edition CD, from the Plan 9 Foundation's history archive
PLAN9DISK = "plan9-2e-ss10.raw"  # 1 GB, prep -a + kfs, the CD's tree and a kfs kernel (README: "Plan 9")
# Red Hat Linux 5.1-6.1 for SPARC: plain data CDs of the FTP install trees (each with its .iso.json)
RHTREE = "other-os/redhat-{}-sparc-tree.iso"
# The same End User install on SS-10 and SS-20 (each machine needs its own install), the last one with
# the Sun SS-20 PROM. That PROM only runs with -cpu TI-SuperSparc-40/50/60 (submodules/SPARC.md).
SOL26SS10, SOL26SS20 = "sol26-enduser-ss10-installed.raw", "sol26-enduser-ss20-installed.raw"
SOL26SS20PROM = "sol26-enduser-ss20prom-installed.raw"
SS20PROM = {"MACHINE": "SS-20", "BIOS": "ss20_v2.25_rom", "CPU": "TI-SuperSparc-50"}
# Sun's SS-10 PROM on QEMU's SS-10 with its default CPU (SuperSPARC-II); 448 MB as the first cases ran
# with (it gets through its self test with 64 to 1024 MB since pve-qemu wsh/0120-0188; SPARC.md, "SS-10
# and SS-20")
SS10PROM = {"MACHINE": "SS-10", "BIOS": "ss10_v2.25_rom", "MEM": "448"}
# NetBSD on sparc32: the installed disks boot with OpenBIOS, 256 MB and the console on ttya
NB_SPARC32 = {"ARCH": "sparc", "QEMU": "qemu-system-sparc", "BIOS": "openbios-sparc32", "MEM": "256",
              "VGA": "none", "REFRESH": "0"}
CD26, CD251 = "solaris_2.6_598_sparc.iso", "solaris_2.5.1_1197.iso"
SOLARIS_IDLE = {"TRACE": "sparc_solaris_idle_match", "CPU_BELOW": "10"}
SOLARIS_SMP_IDLE = {"TRACE": "sparc_solaris_idle_mp_match", "CPU_BELOW": "20"}
SOLARIS_EARLY_IDLE = {"TRACE": "sparc_solaris_early_idle_match", "CPU_BELOW": "10"}
# The 2.1 and 2.2 installers' first question: the host CPU over 60 s (pve-qemu wsh/0271, wsh/0273)
SOLARIS_EARLY_CD_IDLE = {**SOLARIS_EARLY_IDLE, "IDLE": "60"}
# The Solaris 2.1 and 2.2 install CDs boot as a plain scsi-cd since pve-qemu wsh/0270 (the sun4m scsi-cd
# quirks); before it their sd driver couldn't mount root from the CD
CD21 = "sun_solaris/Solaris/2.1/SPARC/solaris2_1_sparc.iso"
CD22 = "sun_solaris/Solaris/2.2/SPARC/Solaris_2.2.img"
REDHAT_IDLE = {"PROMPT": "login:", "PASSWORD": "wshlab"}
LINUX_IDLE = {"TRACE": "sparc_linux_idle_match", "TRACE_EXPECT": "Linux 2.2 idle loop", "CPU_BELOW": "10"}
# The sparc32 profiles (submodules/SPARC.md, "Supported profiles") and the 2.6 disk installed on each
DISPLAY_PROFILES = [("openbios-ss5", {}), ("ss5bin-ss5", {"BIOS": "ss5.bin"}),
                    ("openbios-ss10", {"MACHINE": "SS-10"}), ("openbios-ss20", {"MACHINE": "SS-20"}),
                    ("ss20prom-ss20", SS20PROM)]
DISPLAY_DISKS = [SOL26, SOL26, SOL26SS10, SOL26SS20, SOL26SS20PROM]
# The cg6 and cg14 (pve-qemu wsh/0256) with the firmware that drives them (qemu-server's
# $sparc32_display_where; submodules/SPARC.md, "cg6 and cg14"), at the size QEMU gives them without -g
# (RES empty), as qemu-server starts them, and the 2.6 disk installed for each
CG6_PROFILES = [("ss5bin-ss5", {"BIOS": "ss5.bin"}, SOL26), ("ss20prom-ss20", SS20PROM, SOL26SS20PROM),
                ("ss600mpprom-ss600mp", {"MACHINE": "SS-600MP", "BIOS": "ss600mp.bin"}, None),
                ("ss10prom-ss10", SS10PROM, SOL26SS10)]
# not the SS-10 PROM: Xsun stops with "Unable to map spam context" (QEMU's SS-10 has no SX)
CG14_PROFILES = [("ss20prom-ss20", SS20PROM, SOL26SS20PROM)]
BENCH = {"DISK2": "@bench"}  # the bench disk (--bench), on target 4 read only (README: "The bench disk")
MATRICES = {
    "smoke": [
        ("sol26-disk-openbios-ss5", "solaris-boot-disk.py", SOL26, None, {}),
        ("sol251-disk-ss5bin-ss5", "solaris-boot-disk.py", SOL251, None, {"BIOS": "ss5.bin"}),
        ("sol26-cd-openbios-ss5", "solaris-boot-cd.py", None, CD26, {}),
    ],
    # SS-10/SS-20: the install CDs, and the disks installed on these machines (an SS-5 disk doesn't
    # boot there: Solaris finds neither c0t3d0s6 nor le0, can't mount /usr and halts). More than 512 MB
    # needs pve-qemu wsh/0143 and openbios 0040 (submodules/SPARC.md, "More than 512 MB on SS-10 and
    # SS-20"); 2048 MB is the most tested. The CD reaches the installer with 2 and 4 CPUs; the installed 2.6
    # with more than one CPU is in the smp matrix (it needs pve-qemu patch 0019).
    # A CD boot sometimes stops after "Configuring devices..." because Solaris's init lost the end of
    # the installer's rcS (RETRY below); such a case boots once more.
    "machines": [
        ("sol26-cd-openbios-ss10", "solaris-boot-cd.py", None, CD26, {"MACHINE": "SS-10"}),
        ("sol26-cd-openbios-ss10-512m", "solaris-boot-cd.py", None, CD26, {"MACHINE": "SS-10", "MEM": "512"}),
        ("sol26-cd-openbios-ss20", "solaris-boot-cd.py", None, CD26, {"MACHINE": "SS-20"}),
        ("sol26-cd-openbios-ss20-512m", "solaris-boot-cd.py", None, CD26, {"MACHINE": "SS-20", "MEM": "512"}),
        ("sol26-cd-openbios-ss20-smp2", "solaris-boot-cd.py", None, CD26, {"MACHINE": "SS-20", "SMP": "2"}),
        ("sol26-cd-openbios-ss20-smp4", "solaris-boot-cd.py", None, CD26, {"MACHINE": "SS-20", "SMP": "4"}),
        ("sol26-cd-ss20prom-ss20-512m", "solaris-boot-cd.py", None, CD26, {**SS20PROM, "MEM": "512"}),
        ("sol251-cd-openbios-ss20", "solaris-boot-cd.py", None, CD251, {"MACHINE": "SS-20", "CDROM_AS": "hd"}),
        ("sol251-cd-ss20prom-ss20", "solaris-boot-cd.py", None, CD251, {**SS20PROM, "CDROM_AS": "hd"}),
        ("sol21-cd-ss20prom-ss20", "solaris-boot-cd.py", None, CD21, {**SS20PROM, **SOLARIS_EARLY_CD_IDLE}),
        ("sol22-cd-ss20prom-ss20", "solaris-boot-cd.py", None, CD22, {**SS20PROM, **SOLARIS_EARLY_CD_IDLE}),
        ("sol26-disk-openbios-ss10", "solaris-boot-disk.py", SOL26SS10, None, {"MACHINE": "SS-10"}),
        ("sol26-disk-openbios-ss20", "solaris-boot-disk.py", SOL26SS20, None, {"MACHINE": "SS-20"}),
        ("sol26-disk-openbios-ss20-512m", "solaris-boot-disk.py", SOL26SS20, None, {"MACHINE": "SS-20", "MEM": "512"}),
        ("sol26-disk-openbios-ss10-1024m", "solaris-boot-disk.py", SOL26SS10, None, {"MACHINE": "SS-10", "MEM": "1024"}),
        ("sol26-disk-openbios-ss20-2048m", "solaris-boot-disk.py", SOL26SS20, None, {"MACHINE": "SS-20", "MEM": "2048"}),
        ("sol26-disk-ss20prom-ss20", "solaris-boot-disk.py", SOL26SS20PROM, None, SS20PROM),
        # Sun's SS-10 PROM on the SS-10 (qemu-server's SS-10 profile takes it since this change):
        # the 2.6 CD and the disks installed under OpenBIOS on the SS-10 and SS-20. Their first boot
        # under the PROM reconfigures (BOOT_ARGS=-r): the PROM's device tree has nodes OpenBIOS's
        # lacks (the DBRI in slot f, the bpp)
        ("sol26-cd-ss10prom-ss10", "solaris-boot-cd.py", None, CD26, SS10PROM),
        ("sol26-disk-ss10prom-ss10", "solaris-boot-disk.py", SOL26SS10, None, {**SS10PROM, "BOOT_ARGS": "-r"}),
        ("sol7-disk-ss10prom-ss10", "solaris-boot-disk.py", "install-sol7-ss10.raw", None,
         {**SS10PROM, "BOOT_ARGS": "-r", "ROOT_PASSWORD": "wshlab"}),
        ("sol8-disk-ss10prom-ss10", "solaris-boot-disk.py", "install-sol8-ss20.raw", None,
         {**SS10PROM, "BOOT_ARGS": "-r", "ROOT_PASSWORD": "wshlab"}),
        ("sol9-disk-ss10prom-ss10", "solaris-boot-disk.py", "install-sol9-ss20.raw", None,
         {**SS10PROM, "BOOT_ARGS": "-r", "ROOT_PASSWORD": "wshlab"}),
        ("netbsd111-disk-ss10prom-ss10", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
         {**NB_SPARC32, **SS10PROM, "ROOT_PASSWORD": "wshlab"}),
    ],
    # bench.py: the same jobs on SS-5 and SS-20 (one CPU); the numbers go to result.json. Only
    # meaningful on an otherwise idle host. The disks are fresh installs, so boot_s includes the
    # first-boot questions.
    "bench": [
        ("bench-sol26-openbios-ss5", "bench.py", SOL26, None, {}),
        ("bench-sol26-openbios-ss20", "bench.py", SOL26SS20, None, {"MACHINE": "SS-20"}),
        ("bench-sol26-ss20prom-ss20", "bench.py", SOL26SS20PROM, None, SS20PROM),
    ],
    # bench-disk.py: the bench disk's Dhrystone, Whetstone, Hanoi, nbench and lmbench on every machine
    # and firmware, one CPU, 256 MB, Solaris 2.6, and 2.5.1 on SS-5; the le0 tests over QEMU user
    # networking (bench-disk.py's NET default). Only meaningful on an otherwise idle host; ~10-12 min
    # a case (fresh disks: the first boot asks its questions).
    "benchdisk": [
        ("benchdisk-sol26-openbios-ss5", "bench-disk.py", SOL26, None, BENCH),
        ("benchdisk-sol26-ss5bin-ss5", "bench-disk.py", SOL26, None, {**BENCH, "BIOS": "ss5.bin"}),
        ("benchdisk-sol26-openbios-ss10", "bench-disk.py", SOL26SS10, None, {**BENCH, "MACHINE": "SS-10"}),
        ("benchdisk-sol26-openbios-ss20", "bench-disk.py", SOL26SS20, None, {**BENCH, "MACHINE": "SS-20"}),
        ("benchdisk-sol26-ss20prom-ss20", "bench-disk.py", SOL26SS20PROM, None, {**BENCH, **SS20PROM}),
        ("benchdisk-sol251-ss5bin-ss5", "bench-disk.py", SOL251, None, {**BENCH, "BIOS": "ss5.bin"}),
    ],
    # smp-soak.py: Solaris 2.6 with 2 and 4 CPUs (OpenBIOS, the only firmware that starts the other
    # CPUs) under load for SOAK seconds, every CPU on-line and busy, plus the speed-up of a parallel
    # job. Needs a package with pve-qemu patch 0019: before it, 2.6 hung within minutes with more
    # than one CPU (submodules/SPARC.md, "SMP"). Not single-threaded TCG: there every cross-call
    # waits for the other vCPU's time slice and the boot alone takes most of an hour.
    "smp": [
        ("smp-sol26-openbios-ss20-2cpu", "smp-soak.py", SOL26SS20, None,
         {**BENCH, "MACHINE": "SS-20", "SMP": "2", "SOAK": "600"}),
        ("smp-sol26-openbios-ss20-4cpu", "smp-soak.py", SOL26SS20, None,
         {**BENCH, "MACHINE": "SS-20", "SMP": "4", "SOAK": "600"}),
        ("smp-sol26-openbios-ss10-2cpu", "smp-soak.py", SOL26SS10, None,
         {**BENCH, "MACHINE": "SS-10", "SMP": "2", "SOAK": "600"}),
        # 2048 MB (pve-qemu wsh/0143, openbios 0040)
        ("smp-sol26-openbios-ss20-2cpu-2048m", "smp-soak.py", SOL26SS20, None,
         {**BENCH, "MACHINE": "SS-20", "SMP": "2", "SOAK": "600", "MEM": "2048"}),
        # netbsd-smp-soak.py: the stored disk of the install target netbsd111-sparc-ss20 (root password
        # targets.DEFAULT_ROOT_PASSWORD) with the CD's GENERIC.MP kernel put in place by the scenario;
        # hw.ncpu, the idle host CPU (~5% of a core with 2 CPUs, ~12% with 4) and the soak with writes +
        # sync (submodules/SPARC.md, "SMP")
        *[(f"smp-netbsd111-ss20-{n}cpu", "netbsd-smp-soak.py", "install-netbsd111-sparc-ss20.raw",
           "other-os/NetBSD-11.1-sparc.iso", {"ROOT_PASSWORD": "wshlab", "SMP": str(n), "SOAK": "600",
            "CPU_BELOW": below}) for n, below in ((2, "10"), (4, "20"))],
    ],
    # sparc64-smp.py: the Sun Ultra 2 with both of its CPUs (pve-qemu wsh/0562-0566, submodules/SPARC.md,
    # "The second CPU"), from the stored disks of the install targets, and with one to compare. Needs Sun's
    # OpenBoot 3.25. With two CPUs there is no idle halt, so no CPU_BELOW.
    "smp-ultra2": [
        (f"smp-{disk}-{n}cpu", "sparc64-smp.py", f"install-{disk}.raw", None,
         {"GUEST": guest, "PASSWORD": "wshlab", "MEM": "1024", "SMP": str(n), "SOAK": "1800" if n == 2 else "600",
          **({} if n == 2 else {"CPU_BELOW": "20"})})
        for guest, disk in (("netbsd", "netbsd111-ultra2"), ("solaris", "sol9-ultra2")) for n in (2, 1)
    ],
    # cg3 sizes (needs a package with the cg3 patches): OpenBIOS banner and the 2.6 disk to its login
    # prompt with the console on the framebuffer, each screenshot checked for the size; the Sun PROM
    # stays at 1024x768.
    "display": [
        ("cg3-ss5bin-1024x768", "cg3-display.py", None, None, {"BIOS": "ss5.bin"}),
        *[(f"sol26-disk-openbios-cg3-{res}", "cg3-display.py", SOL26, None, {"RES": res})
          for res in ("1024x768", "1152x900", "1280x1024", "1600x1200", "1920x1080")],
        # TCX (fb-display.py, submodules/SPARC.md "cg3 and TCX"): the banner at depth 8 and 24 with every
        # profile's firmware, the cg3 banner on SS-10/SS-20, and a 2.6 installed without a TCX (no
        # SUNWtcx): console through the PROM, no X
        *[(f"tcx{d}-{name}", "fb-display.py", None, None, {"VGA": "tcx", "RES": f"1024x768x{d}", **extra})
          for d in (8, 24) for name, extra in DISPLAY_PROFILES],
        *[(f"cg3-{name}", "fb-display.py", None, None, {"VGA": "cg3", **extra})
          for name, extra in DISPLAY_PROFILES if not name.endswith("ss5")],
        ("sol26-disk-openbios-tcx-nodriver-ss5", "fb-display.py", SOL26, CD26,
         {"VGA": "tcx", "PREPARE": "1", "PKGS": "", "EXPECT": "console", "DRIVER_EXPECT": "Can.t find driver",
          "XERR_EXPECT": "unknown type|Error loading module"}),
        # cg6 and cg14: the Sun PROM's banner on each, and the 2.6 disk to dtlogin on it (the End User
        # install has the cgsix and cgfourteen drivers; Stop-A ends the PROM's network boot, `boot disk`)
        *[(f"{vga}-{name}", "fb-display.py", None, None, {"VGA": vga, "RES": "", **extra})
          for vga, profiles in (("cg6", CG6_PROFILES), ("cg14", CG14_PROFILES)) for name, extra, _ in profiles],
        *[(f"sol26-disk-{vga}-{name}", "fb-display.py", disk, None, {"VGA": vga, "RES": "", "SETTLE": "5", **extra})
          for vga, profiles in (("cg6", CG6_PROFILES), ("cg14", CG14_PROFILES)) for name, extra, disk in profiles
          if disk],

        # The Sun mouse under X at dtlogin (sun-mouse.py): Solaris's ms module throws away the first 48
        # packets after X opens the mouse (about 10-14 since pve-qemu wsh/0429); after lab.sun_mouse_wake (what the MCP mouse tool sends first)
        # every move must reach the pointer
        *[(f"sol26-disk-{vga}-ss20prom-ss20-mouse", "sun-mouse.py", SOL26SS20PROM, None,
           {"VGA": vga, "RES": "", "MEM": "512", "ROUNDS": "8", **SS20PROM}) for vga in ("cg3", "cg6")],
    ],
    # The 2.6 disks into the CDE desktop on TCX (depth 8 and 24) and cg3: PREPARE adds the TCX packages
    # and a ttya login first, then dtlogin, root's CDE session, the depth, the keyboard, idle CPU.
    # ~9 min a case. Left out: TCX 24 under ss5.bin (QEMU stops: TCX's ROM describes an 8-bit TCX
    # under a Sun PROM) and the SS-20 PROM (Solaris panics with any framebuffer console).
    "display-x": [
        (f"sol26-x-{vga}{d if vga == 'tcx' else ''}-{name}", "fb-display.py", disk, CD26,
         {"VGA": vga, **({"RES": f"1024x768x{d}"} if vga == "tcx" else {}), "PREPARE": "1", "X": "1",
          "DEPTH": str(d), "INPUT": "1", "IDLE": "60", **extra})
        for vga, d in (("tcx", 8), ("tcx", 24), ("cg3", 8))
        for (name, extra), disk in zip(DISPLAY_PROFILES, DISPLAY_DISKS)
        if name != "ss20prom-ss20" and not (d == 24 and name == "ss5bin-ss5")
    ] + [
        # cg6 and cg14 under the Sun PROMs: the drivers are in every 2.6 install (PREPARE only for the
        # ttya shell, no packages), at the size QEMU gives them without -g
        (f"sol26-x-{vga}-{name}", "fb-display.py", disk, CD26,
         {"VGA": vga, "RES": "", "PREPARE": "1", "PKGS": "", "X": "1", "DEPTH": "8", "INPUT": "1", "IDLE": "60",
          "DRIVER_EXPECT": {"cg6": "cgsix", "cg14": "cgfourteen"}[vga], **extra})
        for vga, profiles in (("cg6", CG6_PROFILES), ("cg14", CG14_PROFILES)) for name, extra, disk in profiles if disk
    ],
    # Host CPU use of an idle guest (needs a package with the idle patches, submodules/SPARC.md):
    # Solaris 2.5.1 and 2.6 are halted in their idle loop by the solaris-idle machine option (on by
    # default), on SS-5 and SS-20; with it off, 2.6 with the pmc driver still idles through the APC
    # and without it the CPU spins.
    "idle": [
        ("sol26-idle-ss5", "idle.py", SOL26, None, {**SOLARIS_IDLE, "TRACE_EXPECT": r"Solaris idle loop \(2\.6"}),
        ("sol26-noidle-spins-ss5", "idle.py", SOL26, None, {"MACHINE": "SS-5,solaris-idle=off", "CPU_ABOVE": "80"}),
        ("sol26-pmc-idle-ss5", "idle.py", SOL26PMC, None,
         {"CHECK": "modinfo | grep pmc", "CHECK_EXPECT": r"pmc \(Power Management", "CPU_BELOW": "10"}),
        ("sol26-pmc-noidle-apc-ss5", "idle.py", SOL26PMC, None,
         {"MACHINE": "SS-5,solaris-idle=off", "CHECK": "modinfo | grep pmc",
          "CHECK_EXPECT": r"pmc \(Power Management", "CPU_BELOW": "10"}),
        ("sol26-idle-ss20", "idle.py", SOL26SS20, None,
         {**SOLARIS_IDLE, "MACHINE": "SS-20", "TRACE_EXPECT": r"Solaris idle loop \(2\.6"}),
        ("sol26-noidle-spins-ss20", "idle.py", SOL26SS20, None, {"MACHINE": "SS-20,solaris-idle=off", "CPU_ABOVE": "80"}),
        # More than one CPU: the multiprocessor idle loop, halted by solaris-smp-idle (on by default)
        ("sol26-idle-ss20-2cpu", "idle.py", SOL26SS20, None,
         {**SOLARIS_SMP_IDLE, "MACHINE": "SS-20", "SMP": "2", "TRACE_EXPECT": r"multiprocessor idle loop \(2\.6"}),
        ("sol26-idle-ss20-4cpu", "idle.py", SOL26SS20, None,
         {**SOLARIS_SMP_IDLE, "MACHINE": "SS-20", "SMP": "4", "TRACE_EXPECT": r"multiprocessor idle loop \(2\.6"}),
        ("sol26-noidle-spins-ss20-2cpu", "idle.py", SOL26SS20, None,
         {"MACHINE": "SS-20,solaris-smp-idle=off", "SMP": "2", "CPU_ABOVE": "150"}),
        ("sol251-idle-ss5", "idle.py", SOL251, None,
         {**SOLARIS_IDLE, "BIOS": "ss5.bin", "TRACE_EXPECT": r"Solaris idle loop \(2\.5\.1"}),
        # Solaris 2.1 and 2.2 (no idle_cpu): halted at the branch back to the top of their idle loop by
        # solaris-idle (pve-qemu wsh/0271, and wsh/0273 for the Generic 2.2 kernel of the 2.2 CD), the
        # stored disks of the install targets sol21-ss10 and sol22-ss10
        ("sol21-idle-ss10", "idle.py", "install-sol21-ss10.raw", None,
         {**SOLARIS_EARLY_IDLE, "PASSWORD": "wshlab", "MACHINE": "SS-10", "TRACE_EXPECT": r"Solaris 2\.1 idle loop"}),
        ("sol22-idle-ss10", "idle.py", "install-sol22-ss10.raw", None,
         {**SOLARIS_EARLY_IDLE, "PASSWORD": "wshlab", "MACHINE": "SS-10", "CHECK": "uname -v", "CHECK_EXPECT": "Generic",
          "TRACE_EXPECT": r"Solaris 2\.2 Generic idle loop"}),
        ("sol22-noidle-spins-ss10", "idle.py", "install-sol22-ss10.raw", None,
         {"PASSWORD": "wshlab", "MACHINE": "SS-10,solaris-idle=off", "CPU_ABOVE": "80"}),
        # SunOS 4.1.4: halted in its idle loop by the sunos-idle machine option (on by default). Its dd
        # takes ~5 ms a block, so a tenth of the count.
        ("sunos414-idle-ss5", "idle.py", SUNOS414, None,
         {**SUNOS, "TRACE": "sparc_sunos_idle_match", "TRACE_EXPECT": "SunOS idle loop", "CPU_BELOW": "10"}),
        ("sunos414-noidle-spins-ss5", "idle.py", SUNOS414, None,
         {**SUNOS, "MACHINE": "SS-5,sunos-idle=off", "CPU_ABOVE": "80"}),
        # NetBSD 11.1's apc driver writes register 0 only, as before the APC got its 16 bytes
        ("netbsd111-idle-ss5", "idle.py", NETBSD111, None,
         {"PROMPT": "login:", "CHECK": "dmesg | grep apc", "CHECK_EXPECT": "apc0 at", "CPU_BELOW": "10"}),
        # Red Hat 6.2 (Linux 2.2.14, no APC driver): halted in sys_idle() by the linux-idle machine
        # option (on by default, pve-qemu wsh/0215-0217), the stored disk of the install target
        ("redhat62-idle-ss5", "idle.py", "install-redhat62-ss5.raw", None, {**REDHAT_IDLE, **LINUX_IDLE}),
        ("redhat62-noidle-spins-ss5", "idle.py", "install-redhat62-ss5.raw", None,
         {**REDHAT_IDLE, "MACHINE": "SS-5,linux-idle=off", "CPU_ABOVE": "80"}),
    ],
    # Stop-A (L1-A) on running guests (stop-a.py, two rounds each): QEMU stays up, the guest stops at
    # the firmware prompt and `go` resumes it; `boot` there resets and boots again. Needs
    # openbios/patches/0008 (before it OpenBIOS powered the machine off). At 1152x900 Solaris's X
    # server doesn't start, so the console login prompt stays on the screen; at 1024x768 dtlogin.
    # NetBSD's GENERIC kernel enters ddb instead of the firmware. The chord in the wrong order is
    # ignored. A break on a ttya console (QMP chardev-send-break) does the same as Stop-A; it needs
    # pve-qemu wsh/0141 (before it the ESCC never ended a break and the guest hung in its serial
    # interrupt, submodules/SPARC.md, "Stop-A").
    "stopa": [
        ("stopa-sol26-console-openbios-ss5", "stop-a.py", SOL26, None, {"RES": "1152x900"}),
        ("stopa-sol26-dtlogin-openbios-ss5", "stop-a.py", SOL26, None, {"AT": "dtlogin"}),
        ("stopa-sol26-boot-openbios-ss5", "stop-a.py", SOL26, None, {"RES": "1152x900", "RESUME": "boot", "REPEAT": "1"}),
        ("stopa-sol26-reversed-openbios-ss5", "stop-a.py", SOL26, None, {"RES": "1152x900", "KEYS": "a stop", "EXPECT": "none"}),
        ("stopa-sol26-console-openbios-ss10", "stop-a.py", SOL26SS10, None, {"MACHINE": "SS-10", "RES": "1152x900"}),
        ("stopa-sol26-console-openbios-ss20", "stop-a.py", SOL26SS20, None, {"MACHINE": "SS-20", "RES": "1152x900"}),
        ("stopa-sunos414-openbios-ss5", "stop-a.py", SUNOS414, None, {"GUEST": "sunos"}),
        ("stopa-netbsd111-ddb-openbios-ss5", "stop-a.py", NETBSD111, None, {"GUEST": "netbsd", "EXPECT": "db.", "RESUME": "c"}),
        ("stopa-firmware-prompt-openbios-ss5", "stop-a.py", None, None, {"GUEST": "none", "EXPECT": "none"}),
        ("stopa-sol26-break-openbios-ss5", "stop-a.py", SOL26, None, {"CONSOLE": "serial", "BREAK": "1"}),
        ("stopa-sunos414-break-openbios-ss5", "stop-a.py", SUNOS414, None,
         {"GUEST": "sunos", "CONSOLE": "serial", "BREAK": "1", "SHELL": "0"}),
        ("stopa-netbsd111-break-ddb-openbios-ss5", "stop-a.py", NETBSD111, None,
         {"GUEST": "netbsd", "CONSOLE": "serial", "BREAK": "1", "SHELL": "0", "EXPECT": "db>", "RESUME": "c"}),
        ("stopa-break-firmware-prompt-openbios-ss5", "stop-a.py", None, None,
         {"GUEST": "none", "CONSOLE": "serial", "BREAK": "1", "EXPECT": "none"}),
    ],
    # Plan 9 2nd Edition on the SS-10 under Sun's PROM (scenarios/plan9-boot.py, README "Plan 9"): the
    # kernel by `boot net` from the lab's RARP and TFTP server (so the lab container needs NET_ADMIN and
    # /dev/net/tun), root from the CD, and from the kfs disk the install made (PLAN9DISK, whose boot
    # partition holds the kernel built on it). Needs pve-qemu wsh/0181 (IOMMU_BYPASS), the awk case also
    # wsh/0283.
    "plan9": [
        ("plan9-2e-cd-ss10prom-ss10", "plan9-boot.py", None, PLAN9CD, {}),
        ("plan9-2e-disk-ss10prom-ss10", "plan9-boot.py", PLAN9DISK, None, {}),
        ("plan9-2e-cd-ss20prom-ss20", "plan9-boot.py", None, PLAN9CD,
         {"MACHINE": "SS-20", "BIOS": "ss20_v2.25_rom", "CPU": "TI-SuperSparc-50"}),
        # awk with floating point: one-operand FPops with rs1 set (pve-qemu wsh/0283)
        ("plan9-2e-cd-awk-ss10prom-ss10", "plan9-boot.py", None, PLAN9CD,
         {"COMMANDS": "awk 'BEGIN { print 1+1.5 }'; echo PLAN9-''OK", "EXPECT": r"\n2\.5\s+PLAN9-OK"}),
        # 8 1/2 on the framebuffer at 1152x900: the console and login on the screen, a window swept with
        # the mouse, COMMANDS typed into it and read back by OCR. The kernel finds the card by its name at
        # the start of the FCode ROM (openbios patch 0050 for the cg3, openbios/cgsix); the cg3 needs its
        # colour map to read back (pve-qemu wsh/0300) or 8 1/2 is inverted. Videos in real time.
        ("plan9-2e-cd-8half-cg6-ss10prom-ss10", "plan9-boot.py", None, PLAN9CD,
         {"VGA": "cg6", "FB_VIDEO": "0.5", "FB_VIDEO_SPEED": "1"}),
        ("plan9-2e-cd-8half-cg3-ss10prom-ss10", "plan9-boot.py", None, PLAN9CD,
         {"VGA": "cg3", "FB_VIDEO": "0.5", "FB_VIDEO_SPEED": "1"}),
    ],
    # The Red Hat Linux 5.1, 5.2, 6.0 and 6.1 installers on the SS-5 (scenarios/redhat-old-installer.py,
    # README "Red Hat Linux 5.1-6.1 installers"): kernel and ramdisk from the tree ISOs with
    # -kernel/-initrd, walked to a screen well into the install without installing. 5.1 and 5.2 on ttya
    # need pve-qemu wsh/0279 (-global escc.tx-pace-ns=100000, which an older QEMU refuses); 6.0 on the
    # cg3 (a video); 6.1 by HTTP from the lab process (QEMU user networking, no tap).
    # Then 6.0 and 6.1 installed with kickstart and booted to login: (scenarios/redhat-old-install.py,
    # README "Red Hat Linux 6.0 and 6.1 installs"), each with an idle check after the login: 6.1's 2.2.12
    # and 6.0's 2.2.5 below 10% of a core (linux-idle traced; 2.2.5's schedule() needs pve-qemu wsh/0315,
    # before it sparc_linux_idle_unknown and about 100%). 6.0 gets its kickstart file by BOOTP
    # and NFS from the lab on a tap (kickstart_nfs.py), so this matrix's container needs NET_ADMIN and
    # /dev/net/tun, as plan9's. 5.1 and 5.2 the same way (their files by BOOTP and NFS too, on ttya with
    # wsh/0279's pacing); their 2.0.3x idle loop (sys_idle calling schedule()) isn't matched either and
    # is only measured.
    "redhat": [
        ("redhat51-installer-openbios-ss5", "redhat-old-installer.py", None, RHTREE.format("5.1"), {"RELEASE": "5.1"}),
        ("redhat52-installer-openbios-ss5", "redhat-old-installer.py", None, RHTREE.format("5.2"), {"RELEASE": "5.2"}),
        ("redhat60-installer-cg3-openbios-ss5", "redhat-old-installer.py", None, RHTREE.format("6.0"),
         {"RELEASE": "6.0"}),
        ("redhat61-installer-http-openbios-ss5", "redhat-old-installer.py", None, RHTREE.format("6.1"),
         {"RELEASE": "6.1"}),
        ("redhat60-install-cg3-openbios-ss5", "redhat-old-install.py", None, RHTREE.format("6.0"),
         {"RELEASE": "6.0"}),
        ("redhat61-install-http-openbios-ss5", "redhat-old-install.py", None, RHTREE.format("6.1"),
         {"RELEASE": "6.1"}),
        ("redhat51-install-openbios-ss5", "redhat-old-install.py", None, RHTREE.format("5.1"),
         {"RELEASE": "5.1"}),
        ("redhat52-install-openbios-ss5", "redhat-old-install.py", None, RHTREE.format("5.2"),
         {"RELEASE": "5.2"}),
    ],
}

# The SS-5's CS4231 (scenarios/_sound.py, submodules/SPARC.md "Audio"): the boot scenarios with SOUND=1
# play a 3 s 400 Hz u-law tone made in the guest (SunOS: cat to /dev/audio; Solaris: audioplay -v 100)
# into a `wav` audiodev, and check the file after the power-off: one burst, 3 s, 400 Hz, every half
# period 53-58 samples at 44.1 kHz (no sample lost or repeated), no gap, and the command back when the
# sound has played. The disks are the install targets' stored disks (`lab.py install --check
# --export`, root password targets.DEFAULT_ROOT_PASSWORD), on the serial console with `-vga none`;
# with a framebuffer (the last cases) the display shares SBus level 5 with the codec through an OR
# gate (pve-qemu wsh/0030). Solaris 8 and 9 play through their audio mixer (16-bit stereo at
# 48 kHz): their command ends ~1 s late, and Solaris 8 under OpenBIOS lost samples in one of five
# runs; the cause of both is open (submodules/SPARC.md, "Audio").
SOUND = {"SOUND": "1", "ROOT_PASSWORD": "wshlab"}
RECORD = {"RECORD": "1", "ROOT_PASSWORD": "wshlab"}
MATRICES["sound"] = [
    ("sound-sunos414-openbios-ss5", "sunos-boot-disk.py", "install-sunos414-ss5.raw", None, SOUND),
    # SunOS's abort of a play: 12 s with `cat > /dev/audio`, Ctrl-C after 2 s, then the tone as
    # above (SOUND_ABORT). The guest froze at the tone before pve-qemu wsh/0211.
    ("sound-abort-sunos414-openbios-ss5", "sunos-boot-disk.py", "install-sunos414-ss5.raw", None,
     {**SOUND, "SOUND_ABORT": "1"}),
    ("sound-sol26-openbios-ss5", "solaris-boot-disk.py", "install-sol26-ss5.raw", None, SOUND),
    ("sound-sol26-ss5bin-ss5", "solaris-boot-disk.py", "install-sol26-ss5.raw", None, {**SOUND, "BIOS": "ss5.bin"}),
    ("sound-sol251-openbios-ss5", "solaris-boot-disk.py", "install-sol251-ss5.raw", None, SOUND),
    ("sound-sol251-ss5bin-ss5", "solaris-boot-disk.py", "install-sol251-ss5.raw", None, {**SOUND, "BIOS": "ss5.bin"}),
    ("sound-sol7-openbios-ss5", "solaris-boot-disk.py", "install-sol7-ss5.raw", None, SOUND),
    ("sound-sol8-openbios-ss5", "solaris-boot-disk.py", "install-sol8-ss5.raw", None, SOUND),
    ("sound-sol8-ss5bin-ss5", "solaris-boot-disk.py", "install-sol8-ss5-prom.raw", None, {**SOUND, "BIOS": "ss5.bin"}),
    ("sound-sol9-openbios-ss5", "solaris-boot-disk.py", "install-sol9-ss5.raw", None, SOUND),
    # With a framebuffer (fb-display.py, OpenBIOS): the console goes to it, so PREPARE gives root a
    # login on ttya first (solaris-tcx-packages.py, which boots with the CD; for the TCX also its
    # packages from it), on the End User disk without a root password (SOL26). At dtlogin (X idle),
    # on the CDE desktop with xsetroot repainting the root window and allocating colour cells while
    # the tone plays (SOUND_LOAD=fill), and the same on the TCX at depth 8.
    ("sound-sol26-cg3-openbios-ss5", "fb-display.py", SOL26, CD26,
     {"SOUND": "1", "VGA": "cg3", "PREPARE": "1", "PKGS": "", "SHELL": "1"}),
    ("sound-sol26-cg3-x-openbios-ss5", "fb-display.py", SOL26, CD26,
     {"SOUND": "1", "VGA": "cg3", "PREPARE": "1", "PKGS": "", "X": "1", "SOUND_LOAD": "fill"}),
    ("sound-sol26-tcx8-x-openbios-ss5", "fb-display.py", SOL26, CD26,
     {"SOUND": "1", "VGA": "tcx", "RES": "1024x768x8", "PREPARE": "1", "X": "1", "SOUND_LOAD": "fill"}),
    # Recording through the APC (pve-qemu wsh/0323, submodules/SPARC.md "Recording through the
    # CS4231"): RECORD=1 as in `sound-dbri`, the lab's 400 Hz tone into QEMU's input through the
    # D-Bus display, 3 s of 8 kHz u-law recorded (audiorecord on Solaris and NetBSD, dd on SunOS)
    # and measured in the guest.
    ("record-sunos414-openbios-ss5", "sunos-boot-disk.py", "install-sunos414-ss5.raw", None, RECORD),
    ("record-sol26-openbios-ss5", "solaris-boot-disk.py", "install-sol26-ss5.raw", None, RECORD),
    ("record-sol26-ss5bin-ss5", "solaris-boot-disk.py", "install-sol26-ss5.raw", None,
     {**RECORD, "BIOS": "ss5.bin"}),
    ("record-sol8-openbios-ss5", "solaris-boot-disk.py", "install-sol8-ss5.raw", None, RECORD),
    ("record-sol9-openbios-ss5", "solaris-boot-disk.py", "install-sol9-ss5.raw", None, RECORD),
    # NetBSD 11.1 (the install target netbsd111-sparc): netbsd-boot-disk.py takes sparc64's
    # defaults unless the run gives the SS-5's
    ("record-netbsd111-openbios-ss5", "netbsd-boot-disk.py", "install-netbsd111-sparc.raw", None,
     {**RECORD, "ARCH": "sparc", "QEMU": "qemu-system-sparc", "BIOS": "openbios-sparc32", "MACHINE": "SS-5",
      "MEM": "256", "VGA": "none", "REFRESH": "0"}),
    # Red Hat 6.2 (Linux 2.2.14, the Sun audio API's cs4231.o, loaded by the scenario): `cat` to
    # /dev/audio, and `dd` from it. The play's close waits for the APC's PI of the zero next pair
    # the driver ends with (pve-qemu wsh/0339; before it the close never returned)
    ("sound-redhat62-openbios-ss5", "redhat-boot-disk.py", "install-redhat62-ss5.raw", None,
     {**SOUND, "SOUND_MODULE": "cs4231"}),
    ("record-redhat62-openbios-ss5", "redhat-boot-disk.py", "install-redhat62-ss5.raw", None,
     {**RECORD, "SOUND_MODULE": "cs4231"}),
    # The other encodings the device records in (RECORD_ENCODING: A-law, 16-bit linear), each
    # measured in that encoding in the guest (_sound.rec_awk)
    *[(f"record-{guest}-openbios-ss5-{enc}", scenario, disk, None, {**variables, "RECORD_ENCODING": enc})
      for guest, scenario, disk, variables in (
          ("sol9", "solaris-boot-disk.py", "install-sol9-ss5.raw", RECORD),
          ("netbsd111", "netbsd-boot-disk.py", "install-netbsd111-sparc.raw",
           {**RECORD, "ARCH": "sparc", "QEMU": "qemu-system-sparc", "BIOS": "openbios-sparc32",
            "MACHINE": "SS-5", "MEM": "256", "VGA": "none", "REFRESH": "0"}))
      for enc in ("alaw", "linear")],
    # The codec's input gain (I0, I1; pve-qemu wsh/0345): Solaris 2.6's audiorecord -v 0 records the
    # tone at gain 0 (-5.8 dBFS in the lab, 2026-12-19), -v 100 at 22.5 dB, clipped (-0.2 dBFS); without
    # the gain both read -5.8. Solaris 8 and 9 take -v in their audio mixer and leave the codec at
    # gain 7 (10.5 dB), which clips the lab's tone, as the other drivers' defaults do
    ("record-sol26-openbios-ss5-v0", "solaris-boot-disk.py", "install-sol26-ss5.raw", None,
     {**RECORD, "RECORD_VOLUME": "0", "RECORD_MIN_PEAK": "-8", "RECORD_MAX_PEAK": "-4"}),
    ("record-sol26-openbios-ss5-v100", "solaris-boot-disk.py", "install-sol26-ss5.raw", None,
     {**RECORD, "RECORD_VOLUME": "100", "RECORD_MIN_PEAK": "-1.5"}),
]

# The DBRI and its CS4215 on the SS-10 and SS-20 (submodules/SPARC.md, "The DBRI under Sun's boot
# PROMs"): the tone of `sound`, played the same way, under Sun's boot PROMs and, in the -openbios-
# cases, under OpenBIOS ("The DBRI under OpenBIOS": OpenBIOS 0052 makes the chip's node; before it
# OpenBIOS's guests had no /dev/audio). The SS-20's codec is on the board; the SS-10 has its DBRI in
# slot f and its codec in the SpeakerBox (pve-qemu wsh/0285-0286; before them the SS-10 had no DBRI).
# Disks installed without a node for the chip have none in /devices: their first boot with one is a
# reconfiguration boot (BOOT_ARGS=-r). SunOS 4.1.3 plays with `cat` as on the SS-5. The SS-20 PROM
# wants a SuperSPARC-40/50/60, the SS-10 PROM 448 MB (SPARC.md, "SS-10 and SS-20"). No LX case: no
# installed LX disk is stored (an LX install played the tone by hand, PROM_BLIND=1).
# The record-* cases record instead (pve-qemu wsh/0288, SPARC.md "Recording through the DBRI"): the
# lab feeds a 400 Hz square wave into QEMU's audio input through the D-Bus display (AUDIO=dbus) and
# the guest records 3 s of 8 kHz u-law (audiorecord on Solaris, dd on SunOS) and measures it itself.
OB_DBRI_SS20 = {"MACHINE": "SS-20", "BOOT_ARGS": "-r"}
MATRICES["sound-dbri"] = [
    ("sound-sol26-ss20prom-ss20", "solaris-boot-disk.py", SOL26SS20PROM, None, {"SOUND": "1", **SS20PROM}),
    ("sound-sol8-ss20prom-ss20", "solaris-boot-disk.py", "install-sol8-ss20.raw", None,
     {**SOUND, **SS20PROM, "MEM": "512", "BOOT_ARGS": "-r"}),
    ("sound-sol26-ss10prom-ss10", "solaris-boot-disk.py", SOL26SS10, None,
     {"SOUND": "1", **SS10PROM, "BOOT_ARGS": "-r"}),
    ("sound-sunos413u1b-ss20prom-ss20", "sunos-boot-disk.py", "install-sunos413u1b-ss20.raw", None,
     {**SOUND, **SS20PROM}),
    ("sound-sunos413-ss10prom-ss10", "sunos-boot-disk.py", "install-sunos413-ss10.raw", None,
     {**SOUND, **SS10PROM}),
    ("sound-sol8-ss10prom-ss10", "solaris-boot-disk.py", "install-sol8-ss20.raw", None,
     {**SOUND, **SS10PROM, "BOOT_ARGS": "-r"}),
    ("sound-sol9-ss10prom-ss10", "solaris-boot-disk.py", "install-sol9-ss20.raw", None,
     {**SOUND, **SS10PROM, "BOOT_ARGS": "-r"}),
    ("sound-netbsd111-ss10prom-ss10", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
     {**SOUND, **NB_SPARC32, **SS10PROM}),
    ("record-sol26-ss20prom-ss20", "solaris-boot-disk.py", SOL26SS20PROM, None, {"RECORD": "1", **SS20PROM}),
    ("record-sol8-ss20prom-ss20", "solaris-boot-disk.py", "install-sol8-ss20.raw", None,
     {**RECORD, **SS20PROM, "MEM": "512", "BOOT_ARGS": "-r"}),
    ("record-sol26-ss10prom-ss10", "solaris-boot-disk.py", SOL26SS10, None,
     {"RECORD": "1", **SS10PROM, "BOOT_ARGS": "-r"}),
    ("record-sunos413u1b-ss20prom-ss20", "sunos-boot-disk.py", "install-sunos413u1b-ss20.raw", None,
     {**RECORD, **SS20PROM}),
    ("record-sunos413-ss10prom-ss10", "sunos-boot-disk.py", "install-sunos413-ss10.raw", None,
     {**RECORD, **SS10PROM}),
    # Under OpenBIOS (openbios patch 0052 makes the node). NetBSD plays with `cat` and needs
    # netbsd-boot-disk.py's SOUND
    ("sound-sol26-openbios-ss20", "solaris-boot-disk.py", SOL26SS20, None, {"SOUND": "1", **OB_DBRI_SS20}),
    ("sound-sol8-openbios-ss20", "solaris-boot-disk.py", "install-sol8-ss20.raw", None,
     {**SOUND, **OB_DBRI_SS20, "MEM": "512"}),
    ("sound-sol9-openbios-ss20", "solaris-boot-disk.py", "install-sol9-ss20.raw", None,
     {**SOUND, **OB_DBRI_SS20, "MEM": "512"}),
    ("sound-sol26-openbios-ss10", "solaris-boot-disk.py", SOL26SS10, None,
     {"SOUND": "1", **OB_DBRI_SS20, "MACHINE": "SS-10"}),
    ("sound-netbsd111-openbios-ss20", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
     {**SOUND, **NB_SPARC32, "MACHINE": "SS-20"}),
    ("record-sol26-openbios-ss20", "solaris-boot-disk.py", SOL26SS20, None, {"RECORD": "1", **OB_DBRI_SS20}),
    ("record-netbsd111-openbios-ss20", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
     {**RECORD, **NB_SPARC32, "MACHINE": "SS-20"}),
    # Red Hat 6.2 (Linux 2.2.14's dbri.o, the Sun audio API) plays and records; Debian 4.0's 2.6.18
    # (ALSA snd-sun-dbri) is left out: its OSS emulation commits 4096 frames of a write and plays
    # silence after them, a guest bug (submodules/SPARC.md, "Linux on the DBRI")
    ("sound-redhat62-openbios-ss20", "redhat-boot-disk.py", "install-redhat62-ss20.raw", None,
     {**SOUND, "MACHINE": "SS-20"}),
    ("record-redhat62-openbios-ss20", "redhat-boot-disk.py", "install-redhat62-ss20.raw", None,
     {**RECORD, "MACHINE": "SS-20"}),
    # A-law and 16-bit linear recorded through the DBRI, each measured in that encoding
    *[(f"record-sol26-openbios-ss20-{enc}", "solaris-boot-disk.py", SOL26SS20, None,
       {"RECORD": "1", **OB_DBRI_SS20, "RECORD_ENCODING": enc}) for enc in ("alaw", "linear")],
    # The CS4215's output gain: audioplay -v 50 instead of 100 plays the tone 5.2 dB lower (-17.5
    # against -12.3 dBFS in the lab, 2026-12-19). SOUND_MAX_PEAK fails the case if the gain is ignored
    ("sound-sol26-openbios-ss20-v50", "solaris-boot-disk.py", SOL26SS20, None,
     {"SOUND": "1", **OB_DBRI_SS20, "SOUND_VOLUME": "50", "SOUND_MAX_PEAK": "-15", "SOUND_MIN_PEAK": "-20"}),
    # The CS4215's input gain (pve-qemu wsh/0341) and input select (wsh/0343), under the SS-20 PROM:
    # Solaris 2.6 records from the microphone by default, with its 20 dB boost (MLB clear), and
    # switches to the line input for audiorecord -p line only under the PROM, whose node lists the
    # inputs (input-line); under OpenBIOS `-p line` leaves the microphone on. From the line input
    # -v 0 records the tone at gain 0 (-5.8 dBFS in the lab, 2026-12-19), -v 100 at 22.5 dB, clipped
    # (-0.2 dBFS); from the microphone -v 0 is 20 dB louder, clipped too. Without the gain all read
    # -5.8, without the input select the microphone's -v 0 does
    ("record-sol26-ss20prom-ss20-line-v0", "solaris-boot-disk.py", SOL26SS20PROM, None,
     {"RECORD": "1", **SS20PROM, "RECORD_PORT": "line", "RECORD_VOLUME": "0", "RECORD_MIN_PEAK": "-8",
      "RECORD_MAX_PEAK": "-4"}),
    ("record-sol26-ss20prom-ss20-line-v100", "solaris-boot-disk.py", SOL26SS20PROM, None,
     {"RECORD": "1", **SS20PROM, "RECORD_PORT": "line", "RECORD_VOLUME": "100", "RECORD_MIN_PEAK": "-1.5"}),
    ("record-sol26-ss20prom-ss20-mic-v0", "solaris-boot-disk.py", SOL26SS20PROM, None,
     {"RECORD": "1", **SS20PROM, "RECORD_PORT": "mic", "RECORD_VOLUME": "0", "RECORD_MIN_PEAK": "-1.5"}),
    # The audiodev's input unplugged from the microphone (the DBRI's mic-in property): the microphone
    # records silence, under OpenBIOS (its default input) and the PROM, and the line input still
    # records the tone. Without the input select all three record the tone
    ("record-sol26-openbios-ss20-mic-unplugged", "solaris-boot-disk.py", SOL26SS20, None,
     {"RECORD": "1", **OB_DBRI_SS20, "EXTRA": "-global sun-DBRI.mic-in=off", "RECORD_SILENT": "1"}),
    ("record-sol26-ss20prom-ss20-mic-unplugged", "solaris-boot-disk.py", SOL26SS20PROM, None,
     {"RECORD": "1", **SS20PROM, "EXTRA": "-global sun-DBRI.mic-in=off", "RECORD_PORT": "mic",
      "RECORD_SILENT": "1"}),
    ("record-sol26-ss20prom-ss20-line-mic-unplugged", "solaris-boot-disk.py", SOL26SS20PROM, None,
     {"RECORD": "1", **SS20PROM, "EXTRA": "-global sun-DBRI.mic-in=off", "RECORD_PORT": "line",
      "RECORD_VOLUME": "0", "RECORD_MIN_PEAK": "-8", "RECORD_MAX_PEAK": "-4"}),
    # Recording on the SS-10 (its DBRI in slot f, the codec in the SpeakerBox) under the SS-10 PROM
    # and under OpenBIOS, as on the SS-20 above
    ("record-sol9-ss10prom-ss10", "solaris-boot-disk.py", "install-sol9-ss20.raw", None,
     {**RECORD, **SS10PROM, "BOOT_ARGS": "-r"}),
    ("record-netbsd111-ss10prom-ss10", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
     {**RECORD, **NB_SPARC32, **SS10PROM}),
    ("record-sol26-openbios-ss10", "solaris-boot-disk.py", SOL26SS10, None,
     {"RECORD": "1", **OB_DBRI_SS20, "MACHINE": "SS-10"}),
    ("sound-netbsd111-openbios-ss10", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
     {**SOUND, **NB_SPARC32, "MACHINE": "SS-10"}),
    ("record-netbsd111-openbios-ss10", "netbsd-boot-disk.py", "install-netbsd111-sparc-ss20.raw", None,
     {**RECORD, **NB_SPARC32, "MACHINE": "SS-10"}),
    # SunOS 4.1.3 (SS-10) and 4.1.3_U1B (SS-20) under OpenBIOS: the disks were installed under it
    ("sound-sunos413-openbios-ss10", "sunos-boot-disk.py", "install-sunos413-ss10.raw", None,
     {**SOUND, "MACHINE": "SS-10"}),
    ("record-sunos413-openbios-ss10", "sunos-boot-disk.py", "install-sunos413-ss10.raw", None,
     {**RECORD, "MACHINE": "SS-10"}),
    ("sound-sunos413u1b-openbios-ss20", "sunos-boot-disk.py", "install-sunos413u1b-ss20.raw", None,
     {**SOUND, "MACHINE": "SS-20"}),
    ("record-sunos413u1b-openbios-ss20", "sunos-boot-disk.py", "install-sunos413u1b-ss20.raw", None,
     {**RECORD, "MACHINE": "SS-20"}),
]

# sparc64 (sun4u, OpenBIOS, scenarios/_sparc64.py): disk and CD-ROM on the built-in IDE, sunhme, serial
# console unless stated (submodules/SPARC.md, "sparc64"). The installed disk is in /mnt/os/disks on
# the lab host: run with --disks /mnt/os/disks. The network cases need outside access (NET=user).
NB111_64 = "netbsd111-sparc64-installed.raw"  # netbsd-install-sparc64.py with the defaults
NB111_CD64, NB93_CD64 = "other-os/NetBSD-11.1-sparc64.iso", "other-os/NetBSD-9.3-sparc64.iso"
OB80_CD64, DEB12_CD64 = "other-os/openbsd8.0/install80.iso", "other-os/debian-12.0.0-sparc64-NETINST-1.iso"
NB_NET64 = {"NET": "user",
            "COMMANDS": "dhcpcd -w -1 2>&1 | tail -1; ifconfig -a | grep 'inet ' ;; ftp -4 -o /tmp/r "
                        "http://cdn.netbsd.org/pub/NetBSD/README >/dev/null 2>&1; test -s /tmp/r && echo FETCHED",
            "CHECK": r"inet 10\.0\.2\.15 ;; FETCHED"}
HME2_64 = {"NET": "user",
           "EXTRA": "-netdev user,id=net1,net=10.0.3.0/24 -device sunhme,mac=52:54:00:aa:bb:02,netdev=net1,bus=pciB",
           "COMMANDS": "ifconfig hme0 | grep address:; ifconfig hme1 | grep address: ;; pkill dhcpcd; sleep 2; "
                       "ifconfig hme1 inet 10.0.3.15 netmask 255.255.255.0 up; sleep 4; ping -c 3 10.0.3.2"}
MATRICES["sparc64"] = [
    ("nb111-cd-sparc64", "sparc64-boot-cd.py", None, NB111_CD64, {"GUEST": "netbsd"}),
    ("nb93-cd-sparc64", "sparc64-boot-cd.py", None, NB93_CD64, {"GUEST": "netbsd"}),
    ("ob80-cd-sparc64", "sparc64-boot-cd.py", None, OB80_CD64, {"GUEST": "openbsd"}),
    ("deb12-cd-sparc64", "sparc64-boot-cd.py", None, DEB12_CD64, {"GUEST": "debian"}),
    # -vga std with OpenBIOS's VGA driver; the keyboard is the i8042 PS/2 one (QMP send-key): on the
    # framebuffer sysinst asks no terminal type, so pick German in its first menu and look for it.
    # Needs openbios-sparc64 with patch 0042: NetBSD's pckbc_ebus attaches the keyboard only when the
    # 8042 has an interrupt per port (submodules/SPARC.md, "The PS/2 keyboard on sun4u after 0039")
    ("nb111-cd-vga-sparc64", "sparc64-boot-cd.py", None, NB111_CD64,
     {"GUEST": "netbsd", "VGA": "std", "CONSOLE": "fb", "EXPECT": "Installation auf Deutsch", "TYPE": "b\r",
      "TYPE_EXPECT": "Festplatte|installieren"}),
    # the same on the Creator3D in the UPA slot, whose FCode OpenBIOS runs since its patch 0054, with
    # the Sun keyboard as qemu-server gives it (sun-keyboard=on): ffb0 and sysinst on the card
    ("nb111-cd-ffb-sparc64", "sparc64-boot-cd.py", None, NB111_CD64,
     {"GUEST": "netbsd", "VGA": "ffb", "CONSOLE": "fb", "MACHINE": "sun4u,sun-keyboard=on",
      "EXPECT": "Installation auf Deutsch", "TYPE": "b\r", "TYPE_EXPECT": "Festplatte|installieren"}),
    # Debian 12's CD on the Creator3D: GRUB's menu on the card (OpenBIOS patch 0056: /options
    # screen-#columns and screen-#rows are the FCode console's 80x34), then the installer on fbcon.
    # Linux's ffb gives /dev/fb0 no memory size (smem_len 0, on a real card too), so the installer's
    # bterm can't map it and the screen stays black; framebuffer=false keeps it on fbcon
    ("deb12-cd-ffb-sparc64", "sparc64-boot-cd.py", None, DEB12_CD64,
     {"GUEST": "debian", "VGA": "ffb", "CONSOLE": "fb", "MACHINE": "sun4u,sun-keyboard=on",
      "DI_ARGS": "debian-installer/framebuffer=false", "EXPECT": r"Select a language|Choose a language"}),
    ("nb111-install-sparc64", "netbsd-install-sparc64.py", None, NB111_CD64, {}),
    ("nb111-disk-sparc64", "sparc64-boot-disk.py", NB111_64, None, {"GUEST": "netbsd", "BOOTS": "2", **NB_NET64}),
    # two sunhme with local-mac-address? true, as qemu-server passes it for more than one: each has its
    # own address (openbios patch 0057 with pve-qemu wsh/0522; without either hme1 has hme0's), and
    # without it both have the first one's, as on a real Ultra 5/10. A ping of the second one's gateway
    ("nb111-net2-sparc64", "sparc64-boot-disk.py", NB111_64, None,
     {"GUEST": "netbsd", **HME2_64, "PROM_ENV": "local-mac-address?=true",
      "CHECK": r"address: 52:54:00:12:34:56\s+address: 52:54:00:aa:bb:02 ;; [1-3] packets received"}),
    ("nb111-net2-default-sparc64", "sparc64-boot-disk.py", NB111_64, None,
     {"GUEST": "netbsd", **HME2_64,
      "CHECK": r"address: 52:54:00:12:34:56\s+address: 52:54:00:12:34:56 ;; [1-3] packets received"}),
    # virtio-net-pci as the NIC and a virtio-blk disk (the CD as a read-only disk): NetBSD drives both;
    # OpenBIOS doesn't boot from virtio-blk, so the system disk stays on IDE
    ("nb111-virtio-sparc64", "sparc64-boot-disk.py", NB111_64, NB111_CD64,
     {"GUEST": "netbsd", "NIC": "virtio-net-pci", "CD_BUS": "virtio-blk", **NB_NET64,
      "COMMANDS": NB_NET64["COMMANDS"] + " ;; dd if=/dev/rld0c of=/dev/null bs=64k count=160 2>&1 | tail -1",
      "CHECK": NB_NET64["CHECK"] + " ;; bytes transferred"}),
    # NetBSD/sparc64 spins in its idle loop on sun4u (nothing lets it stop the CPU); pve-qemu wsh/0042
    # halts it there (idle-halt, on by default): below 10% of a core, the loop recognised; with
    # idle-halt=off it spins, above 80%. Needs a package with wsh/0042-0044
    ("nb111-idle-sparc64", "sparc64-idle.py", NB111_64, None,
     {"GUEST": "netbsd", "WAIT": "pkill makemandb; sleep 2", "CPU_BELOW": "10", "TRACE": "sparc64_idle_match",
      "TRACE_EXPECT": "NetBSD idle loop"}),
    ("nb111-noidle-spins-sparc64", "sparc64-idle.py", NB111_64, None,
     {"GUEST": "netbsd", "WAIT": "pkill makemandb; sleep 2", "MACHINE": "sun4u,idle-halt=off", "CPU_ABOVE": "80"}),
    # reboot from the guest: the firmware's boot service resets the machine (openbios-sparc64 patch
    # 0030, pve-qemu-kvm 11.1.3-4+wsh3 or later; before it the boot service returned and the machine
    # didn't reset), the banner comes back in the same QEMU process and the disk boots to login: again, twice.
    # The second case passes a boot string (reboot -- netbsd): openbios 0041 (pve-qemu-kvm
    # 11.1.3-4+wsh38 and later) keeps it across the reset and boots it (submodules/SPARC.md, "The
    # reboot's boot string on sun4u"); before 0041 the firmware dropped it and booted its boot device
    ("nb111-reboot-sparc64", "sparc64-reboot.py", NB111_64, None, {"GUEST": "netbsd", "REBOOTS": "2"}),
    ("nb111-reboot-bootstr-sparc64", "sparc64-reboot.py", NB111_64, None,
     {"GUEST": "netbsd", "REBOOT": "reboot -- netbsd", "REBOOTS": "1",
      "EXPECT": r"Rebooting with command: boot netbsd"}),
]

# Solaris 10 on sun4u: NEEDS THE SUN DVD on the lab host (/mnt/os/iso/sol-10-u11-ga-sparc-dvd.iso,
# Oracle's Solaris 10 1/13 SPARC DVD; Sun software, never in the repository). Its installer with the
# package's openbios-sparc64 and QEMU: the IDE disk attaches as dad0 without "Interrupt not seen after
# set_features" (pve-qemu wsh/0021), the language and terminal questions are answered on ttya
# (openbios/patches/0009) and the installer's first screen comes up. Needs the package built with
# openbios-sparc64; with QEMU's image the kernel stops at "no nucleus hblk8 to allocate".
SOL10_DVD = "sol-10-u11-ga-sparc-dvd.iso"
# The installed disk is solaris10-install-sparc64.py's (Sun software too: only on the lab host, in
# --disks), booted to the login prompt; the network check is the DHCP lease on hme0 and a ping of the
# user network's gateway.
SOL10_64 = "sol10-sun4u-installed.raw"
SOL10_NET = {"NET": "user", "TIMEOUT": "1500",
             "COMMANDS": "uname -a ;; echo | format ;; ifconfig hme0 ;; ping 10.0.2.2",
             "CHECK": r"SunOS \S+ 5\.10 ;; c0t0d0 ;; inet 10\.0\.2\.15 ;; is alive"}
# The FPU under real numeric software, weekly (scenarios/fpu.py): the stored NetBSD 11.1 disks (root
# password targets.DEFAULT_ROOT_PASSWORD; Minimal installs, the compiler set comes from the release CD)
# with a CD the scenario makes from the CD's comp.tgz and the sources pinned in fpu_sources.py (on the
# lab host in other-os/src under the media directory). sun4u: paranoia (double and single) and fpq
# only, ~4 min (also in the sparc64 matrix); GMP and MPFR there take ~5 h. SS-20 (512 MB, as installed): GMP 6.3.0 and MPFR 4.2.2
# built static and checked (2026-12-19: GMP 177 PASS + 1 SKIP, MPFR 195 PASS + 3 SKIP, no FAIL), then
# paranoia and fpq, ~2 h (make 21 + 15 min, check 42 + 41 min). The workflow gives the matrix --timeout 10800.
MATRICES["fpu"] = [
    ("fpu-quick-netbsd111-sun4u", "fpu.py", "install-netbsd111-sparc64.raw", "other-os/NetBSD-11.1-sparc64.iso",
     {"ARCH": "sparc64", "ROOT_PASSWORD": "wshlab", "PHASES": "quick"}),
    ("fpu-netbsd111-ss20", "fpu.py", "install-netbsd111-sparc-ss20.raw", "other-os/NetBSD-11.1-sparc.iso",
     {"ROOT_PASSWORD": "wshlab"}),
]
MATRICES["sparc64"].append(MATRICES["fpu"][0])

MATRICES["solaris10"] = [
    ("sol10-cd-sparc64", "sparc64-boot-cd.py", None, SOL10_DVD, {"GUEST": "solaris10", "MEM": "1024"}),
    ("sol10-disk-sparc64", "sparc64-boot-disk.py", SOL10_64, None, {"GUEST": "solaris10", "MEM": "1024", **SOL10_NET}),
    # QMP set_link down and up 8 times at the installer's language menu (what qemu-server does when a
    # running VM's bridge or VLAN tag changes): the console must answer after each. Hung after the
    # first before pve-qemu wsh/0196 and wsh/0198
    ("sol10-linktoggle-sparc64", "sparc64-link-toggle.py", None, SOL10_DVD, {"MEM": "1024"}),
]
# The install itself (~80 min): not part of any scheduled run; needs --timeout 9000 (default 3600)
MATRICES["solaris10-install"] = [
    ("sol10-install-sparc64", "solaris10-install-sparc64.py", None, SOL10_DVD, {}),
    # sun4v-ldom (pve-qemu wsh/0325): the same install on virtual disks with 2 CPUs (~45 min)
    ("sol10-install-sun4v-ldom", "solaris10-install-sparc64.py", None, SOL10_DVD,
     {"MACHINE": "sun4v-ldom", "SMP": "2", "MEM": "2048", "DHCP": "no"}),
]

# The disk that install leaves (`sol10-sun4v-ldom-installed.raw`, Sun software, lab host only) on
# sun4v-ldom with 4 CPUs and 4 GB (the most that boots): all CPUs on-line, the memory seen, the network on vnet0.
SOL10_LDOM = "sol10-sun4v-ldom-installed.raw"
MATRICES["solaris10-ldom"] = [
    ("sol10-disk-sun4v-ldom-4cpu-4g", "sparc64-boot-disk.py", SOL10_LDOM, None,
     {"MACHINE": "sun4v-ldom", "GUEST": "solaris10", "SMP": "4", "MEM": "4096", "NET": "user", "TIMEOUT": "1800",
      "COMMANDS": "psrinfo | grep -c on-line ;; prtconf | grep Memory ;; ifconfig vnet0 ;; ping 10.0.2.2",
      "CHECK": r"(?m)^4\s*$ ;; Memory size: 4096 Megabytes ;; inet 10\.0\.2\.15 ;; is alive"}),
]

# A branch of LEMU, the owner's fork (sparc-lab-lemu.yml, README "LEMU branches"): the install
# targets' stored disks (`lab.py install --check --export`, root password targets.DEFAULT_ROOT_PASSWORD)
# under that branch's QEMU and its own firmware (lemu.Dockerfile). Per guest `<guest>-boot` (to the
# login prompt, log in, power off), `<guest>-idle` (the host CPU of the idle guest with the idle halt
# on, the default; the loop recognised in trace.log) and `<guest>-noidle` (the same with it off, where
# the machine has the option). lemu_summary.py makes the table per guest from these names.
# LEMU_NEEDS: guests that can't boot with the ref's OpenBIOS because it lacks one of our patches
# (openbios/patches, submodules/SPARC.md). Their boot case runs and is expected to fail; their idle
# cases are skipped with the reason. Empty since LEMU carries our OpenBIOS patches: master 88d8e6fed6
# has machines/openbios/patches 0003, 0004-0011, 0024 and 0025 (45 in all, to 0048) and its
# pc-bios/openbios-sparc64 was rebuilt with them on 2026-12-10. Solaris 10 and 9 (`BOP_ALLOC failed`,
# 0003; `vfs_mountroot`, 0009/0011) and Debian 13's GRUB (`canonicalise devname failed`, 0009/0011)
# got past the firmware on master and on two branches (sparc-lab-lemu runs 50185964602 and
# 50185979370, 2026-12-17), so their idle cases run again. A guest goes back in here only when a ref's
# firmware stops it again.
#
# Debian 13 can still stop in emergency mode on LEMU, as on wsh-pve: its stored disk mounts /boot by a
# UUID the whole disk also carries (see the debian13-sun4u row below), not a LEMU or sabre bug. The
# emergency mode prompt is in LEMU_FAIL, so such a case fails in ~80 s instead of waiting its 30 min.
LEMU_PW = {"PASSWORD": "wshlab"}
# What ends a boot early: a kernel panic, the firmware giving up or systemd's emergency mode (else the
# case waits its TIMEOUT) (a panic at a line start or after a kernel timestamp: NetBSD's boot prints
# "ddb.onpanic: 1 -> 0")
LEMU_FAIL = {"FAIL": r"(^|\] )panic(\[cpu| - kernel|: )|Kernel panic|BOP_ALLOC failed|Fast Data Access MMU Miss|"
                     r"Unhandled Exception|Can't open boot device|No valid state has been set|"
                     r"You are in emergency mode"}
LEMU_NEEDS = {}
# (guest, stored disk, GUEST of _sparc64.GUESTS, variables for every case, the idle cases' own, the
# kernel name sparc64_idle_match logs)
LEMU_SUN4U = [
    ("netbsd111-sun4u", "install-netbsd111-sparc64.raw", "netbsd", {},
     {"WAIT": "pkill makemandb; sleep 2"}, "NetBSD"),
    # systemd under TCG: the login prompt 4-20 min after the kernel, and busy for a while after it. The
    # stored disk of 2026-11-22 can stop in emergency mode on /boot under any QEMU or firmware: its fstab
    # names /boot by UUID, which the whole disk also carries (a Sun label's slice 1 starts at sector 0), and
    # the mount may hit /dev/sda (README.md, "Debian 13 on sun4u"); fixed for new installs, so a reinstall
    # (--reinstall debian13-sun4u --export) ends it, not a LEMU change
    ("debian13-sun4u", "install-debian13-sun4u.raw", "debian", {"MEM": "1024", "TIMEOUT": "1800"},
     {"SETTLE": "120"}, r"Linux( 3\.2)?"),
    ("debian7-sun4u", "install-debian7-sun4u.raw", "debian", {}, {}, r"Linux 3\.2"),
    ("sol10-sun4u", "install-sol10-sun4u.raw", "solaris10", {"MEM": "1024", "TIMEOUT": "1800"}, {}, "Solaris"),
    ("sol9-sun4u", "install-sol9-sun4u.raw", "solaris", {"MEM": "1024", "TIMEOUT": "1800"}, {}, "Solaris"),
]


def lemu_sun4u_cases(guests):
    """The boot, idle and noidle case of each guest (a list like LEMU_SUN4U)."""
    return [
        case
        for guest, disk, kind, every, idle, kernel in guests
        for case in [
            (f"{guest}-boot", "sparc64-boot-disk.py", disk, None, {"GUEST": kind, **LEMU_PW, **LEMU_FAIL, **every}),
            (f"{guest}-idle", "sparc64-idle.py", disk, None,
             {"GUEST": kind, **LEMU_PW, **LEMU_FAIL, **every, **idle, "CPU_BELOW": "10", "TRACE": "sparc64_idle_match",
              "TRACE_EXPECT": f"{kernel} idle loop"}),
            (f"{guest}-noidle", "sparc64-idle.py", disk, None,
             {"GUEST": kind, **LEMU_PW, **LEMU_FAIL, **every, **idle, "MACHINE": "sun4u,idle-halt=off", "CPU_ABOVE": "80"}),
        ]
    ]


MATRICES["lemu-sun4u"] = lemu_sun4u_cases(LEMU_SUN4U)
# SS-5 with OpenBIOS (LEMU's stock one, no Sun PROM): boot to the login prompt, log in, power off.
# Solaris 2.5.1 (installed under ss5.bin, boots under OpenBIOS as in the sound matrix), 2.6, 7, 8 (the
# OpenBIOS install, not -prom) and 9, 256 MB, no CD. None of them needs one of our sparc32 OpenBIOS
# patches on an SS-5 with a serial console (0001: prom_boot types the disk's path; 0018/0034: the
# codec's interrupt, sound only; 0019-0022: Solaris 2.1-2.4; 0040: more than 512 MB; the rest: Stop-A,
# framebuffers, other machines), so none is in LEMU_NEEDS. The login wait is cut from 30 to 5 min (a
# stored disk has no first-boot questions; 1-2 min on the lab host), so a guest that a branch stops
# before its login prompt costs ~16 min (kernel banner 10, login 5), not ~41: with all five stuck
# there, both refs of a sun4u run still fit the lab job's 240 min.
LEMU_SOL_SS5 = {"ROOT_PASSWORD": LEMU_PW["PASSWORD"], "LOGIN_TIMEOUT": "300"}
LEMU_SUN4M_BOOTS = [
    (f"{guest}-ss5-boot", "solaris-boot-disk.py", f"install-{guest}-ss5.raw", None, LEMU_SOL_SS5)
    for guest in ("sol26", "sol251", "sol7", "sol8", "sol9")
]
# Solaris 2.6 also halted in its idle loop by solaris-idle (on by default) and spinning with it off,
# NetBSD 11.1 (idles through the APC: no option, so no -noidle case; its idle case is also its boot
# and login) and Red Hat 6.2 (the boot only: LEMU has no idle halt for Linux 2.2 on sun4m, which
# wsh-pve's pve-qemu wsh/0215-0217 add as the linux-idle option)
MATRICES["lemu-sun4m"] = [
    LEMU_SUN4M_BOOTS[0],
    ("sol26-ss5-idle", "idle.py", "install-sol26-ss5.raw", None,
     {**SOLARIS_IDLE, **LEMU_PW, "TRACE_EXPECT": r"Solaris idle loop \(2\.6"}),
    ("sol26-ss5-noidle", "idle.py", "install-sol26-ss5.raw", None,
     {**LEMU_PW, "MACHINE": "SS-5,solaris-idle=off", "CPU_ABOVE": "80"}),
    *LEMU_SUN4M_BOOTS[1:],
    ("netbsd111-ss5-idle", "idle.py", "install-netbsd111-sparc.raw", None,
     {**LEMU_PW, "PROMPT": "login:", "CHECK": "dmesg | grep apc", "CHECK_EXPECT": "apc0 at", "CPU_BELOW": "10"}),
    ("redhat62-ss5-boot", "redhat-boot-disk.py", "install-redhat62-ss5.raw", None, {"ROOT_PASSWORD": "wshlab"}),
]
# More sparc32 CPU paths for branches that change every sparc32 CPU (fp exceptions, instruction
# fetch across a context switch): SunOS 4.1.4 on the SS-5 (sunos-boot-disk.py on the stored disk of
# sunos414-ss5: login prompt, login, halt), and Solaris 2.6 on the SuperSPARC machines, 256 MB, one
# CPU: the stored disks of sol26-ss10 and sol26-ss20 (installed under our OpenBIOS) with LEMU's, and
# the hand-made SS-20 PROM install (SOL26SS20PROM, no install target; its pending first boot, a
# reconfiguration and the root password screen, runs in every case) with the Sun SS-20 PROM from the
# lab image (LAB_FIRMWARE: lemu.Dockerfile keeps the package's Sun PROMs). Whether LEMU's stock
# OpenBIOS boots the SS-10/SS-20 disks (installed under our firmware's device tree, as sol10-sun4u)
# is open: none is in LEMU_NEEDS until a first run shows it. The same 5 min login wait as the SS-5
# Solaris boots (SunOS: 3 min, it reaches its login prompt within a minute), so a stuck guest costs
# ~13-16 min. A sun4m pass with these: ~22 + ~1.5 (SunOS) + 3 x ~2.5 min (the SS-20 PROM disk's first
# boot ~2 more), ~33 min a ref; with all three SS-10/SS-20 boots stuck on both refs ~2 x (26 + 3 x 16)
# = ~150 min, inside the lab job's 240. Not in the sun4u suite's regression group: its worst case,
# all five SS-5 Solaris boots stuck on both refs, is ~2 x (25 + 5 x 16) = ~210 min already, and a
# stuck SunOS boot (~13 min a ref) would leave no room for the image builds.
LEMU_SUN4M_MORE = [
    ("sunos414-ss5-boot", "sunos-boot-disk.py", "install-sunos414-ss5.raw", None,
     {**LEMU_SOL_SS5, "LOGIN_TIMEOUT": "180"}),
    ("sol26-ss10-boot", "solaris-boot-disk.py", "install-sol26-ss10.raw", None, {**LEMU_SOL_SS5, "MACHINE": "SS-10"}),
    ("sol26-ss20-boot", "solaris-boot-disk.py", "install-sol26-ss20.raw", None, {**LEMU_SOL_SS5, "MACHINE": "SS-20"}),
    ("sol26-ss20prom-boot", "solaris-boot-disk.py", SOL26SS20PROM, None, {**LEMU_SOL_SS5, **SS20PROM}),
]
MATRICES["lemu-sun4m"] += LEMU_SUN4M_MORE
# A sun4u branch can break sun4m by accident (shared target/sparc, hw, the build): its suite ends with
# the Solaris boots on the SS-5 as a "sun4m regression" group (~12 min a ref; lemu_summary.py labels it)
LEMU_REGRESSION = {"sun4u": ("sun4m regression", LEMU_SUN4M_BOOTS)}
MATRICES["lemu-sun4u"] += LEMU_SUN4M_BOOTS
# The older Solaris kernels whose idle loops LEMU master doesn't know (suite idle-old, for branches with
# pve-qemu wsh/0273 and wsh/0387): Solaris 2.6 5/98 and 2.5.1 11/97 on sun4u (32-bit kernels, the stored
# disks of sol26-sun4u and sol251-sun4u) and the `idle` matrix's two cases of Solaris 2.2 Generic on the
# SS-10. A suite of its own: the idle cases fail on master, at ~100% of a core, and lemu-sun4u is long
# already. The trace must name the kernel's own layout ("Solaris 2.6", "Solaris 2.5.1", "2.2 Generic"; the
# layouts LEMU has log "Solaris" and "Solaris 7/8"). OpenBIOS patches 0036-0039, which the two sun4u
# kernels need, are in LEMU master's machines/openbios/patches, so neither is in LEMU_NEEDS. Linux 2.4
# and 2.6 on sun4u, which wsh/0388 halts, are in lemu-linux-cd (Debian's install CDs).
LEMU_SUN4U_OLD = [
    ("sol26-sun4u", "install-sol26-sun4u.raw", "solaris", {"MEM": "1024"}, {}, r"Solaris 2\.6"),
    ("sol251-sun4u", "install-sol251-sun4u.raw", "solaris", {"MEM": "1024"}, {}, r"Solaris 2\.5\.1"),
]
LEMU_SOL22_IDLE = {"sol22-idle-ss10": "sol22-ss10-idle", "sol22-noidle-spins-ss10": "sol22-ss10-noidle"}
MATRICES["lemu-idle-old"] = lemu_sun4u_cases(LEMU_SUN4U_OLD) + [
    (LEMU_SOL22_IDLE[name], *rest) for name, *rest in MATRICES["idle"] if name in LEMU_SOL22_IDLE
]

# Sun's OpenBoot 3.31 on sun4u (bios: ultra5-obp-3.31.bin, pve-qemu wsh/0254-0255; the image comes in
# pve-qemu-kvm from submodules/sparc): the install targets' stored disks (installed under OpenBIOS)
# booted under OpenBoot and, for the times, under OpenBIOS with the same memory (1024 MB, OpenBoot's
# most), each to the login prompt, a login, the guest's commands and its power-off; the install CDs to
# their first prompt (`-boot d`: OpenBoot's boot-device `cdrom`); 256, 512 and 768 MB; the `ok` prompt
# and its commands (`auto-boot?` false through -prom-env) on ttya and, with the Sun keyboard, on the
# Rage Pro, with Stop-A back into OpenBoot and `go`. The stored disks are in --disks (/mnt/os/disks),
# the CDs in --iso. openboot-known holds what doesn't work under OpenBoot yet. See submodules/SPARC.md,
# "Sun's OpenBoot 3.31 on sun4u".
OBP = {"BIOS": "ultra5-obp-3.31.bin", "MEM": "1024"}
SOL10_FFB = {**LEMU_PW, **OBP, "GUEST": "solaris10",
             "PRODUCT": "Solaris_10/Product", "PKGS": "SUNWffb.u SUNWffbcf SUNWffbw",
             "GL_PRODUCT": "Solaris_10/Product", "GL_PKGS": "SUNWglrt SUNWglh"}
OBP_FAIL = {"FAIL": r"(^|\] )panic(\[cpu| - kernel|: )|Kernel panic|BOP_ALLOC failed|Fast Data Access MMU Miss|"
                    r"Unhandled Exception|Can't open boot device|The file just loaded does not appear to be "
                    r"executable|Boot load failed|No valid state has been set|Memory Address not Aligned"}
# (case prefix, stored disk, GUEST of _sparc64.GUESTS, variables for both firmware). Debian 13 joins once
# its stored disk is reinstalled with the /boot fstab fix (README.md, "Debian 13 on sun4u").
# FreeBSD 12.4 needs the ebus' BAR0 at 0xf0000000 from reset (pve-qemu wsh/0266).
OBP_DISKS = [
    ("sol7", "install-sol7-sun4u.raw", "solaris", {"TIMEOUT": "1800"}),
    ("sol8", "install-sol8-sun4u.raw", "solaris", {"TIMEOUT": "1800"}),
    ("sol9", "install-sol9-sun4u.raw", "solaris", {"TIMEOUT": "1800"}),
    ("sol10", "install-sol10-sun4u.raw", "solaris10", {"TIMEOUT": "1800"}),
    ("debian7", "install-debian7-sun4u.raw", "debian", {}),
    ("freebsd124", "install-freebsd124-sun4u.raw", "freebsd", {"TIMEOUT": "600"}),
]
SOL7_CD = "Sol7.399InstallationSparc.iso"
SOL9_DVD = "SOL_9_SPARC_DVD.iso"
SOL8_SW1 = "Solaris_8_0202_Bonus/Sol8.0202.Sparc-Software_1of2.iso"
# (openboot-disks and openboot-features can run side by side: the pairs that are compared stay in one)
MATRICES["openboot-disks"] = [
    case
    for name, disk, kind, every in OBP_DISKS
    for case in [
        (f"{name}-obp", "sparc64-boot-disk.py", disk, None, {"GUEST": kind, **LEMU_PW, **OBP_FAIL, **OBP, **every}),
        (f"{name}-openbios", "sparc64-boot-disk.py", disk, None,
         {"GUEST": kind, **LEMU_PW, **OBP_FAIL, "MEM": "1024", **every}),
    ]
]
MATRICES["openboot-features"] = [
    # memory: what OpenBoot's banner and Solaris see (1024 MB is every case above)
    *[(f"sol9-obp-{mem}m", "sparc64-boot-disk.py", "install-sol9-sun4u.raw", None,
       {"GUEST": "solaris", **LEMU_PW, **OBP_FAIL, **OBP, "MEM": mem, "TIMEOUT": "1800",
        "CHECK": rf"SunOS ;; Memory size: {mem} Megabytes"})
      for mem in ("256", "512", "768")],
    # the board's sunhme (-net nic, network@1,1) in Solaris 9: a new instance (hme1: the OpenBIOS
    # install's path_to_inst has hme0 at network@0), configured by hand, and a ping of the gateway
    ("sol9-obp-net", "sparc64-boot-disk.py", "install-sol9-sun4u.raw", None,
     {"GUEST": "solaris", **LEMU_PW, **OBP_FAIL, **OBP, "NET": "user", "TIMEOUT": "1800",
      "COMMANDS": "ifconfig hme1 plumb 10.0.2.15 netmask 255.255.255.0 up 2>&1; sleep 3; ping 10.0.2.2 5",
      "CHECK": r"10\.0\.2\.2 is alive"}),
    # a second sunhme, on pciB as qemu-server puts it: its FCode (pve-qemu wsh/0470, QEMU,hme.bin) gives
    # it a driver and, with local-mac-address? true (wsh/0471), its own address; a ping of its gateway
    ("sol9-obp-net2", "sparc64-boot-disk.py", "install-sol9-sun4u.raw", None,
     {"GUEST": "solaris", **LEMU_PW, **OBP_FAIL, **OBP, "NET": "user", "TIMEOUT": "1800",
      "PROM_ENV": "local-mac-address?=true",
      "EXTRA": "-netdev user,id=net1,net=10.0.3.0/24 -device sunhme,mac=52:54:00:aa:bb:02,netdev=net1,bus=pciB",
      "COMMANDS": "ifconfig hme2 plumb 10.0.3.15 netmask 255.255.255.0 up 2>&1; sleep 4; ifconfig hme2"
                  " ;; ping 10.0.3.2 5",
      "CHECK": r"ether 52:54:0:aa:bb:2 ;; 10\.0\.3\.2 is alive"}),
    # the same under OpenBIOS (patch 0057 with pve-qemu wsh/0522), both cards on pciB
    ("sol9-openbios-net2", "sparc64-boot-disk.py", "install-sol9-sun4u.raw", None,
     {"GUEST": "solaris", **LEMU_PW, **OBP_FAIL, "MEM": "1024", "NET": "user", "TIMEOUT": "1800",
      "PROM_ENV": "local-mac-address?=true",
      "EXTRA": "-netdev user,id=net1,net=10.0.3.0/24 -device sunhme,mac=52:54:00:aa:bb:02,netdev=net1,bus=pciB",
      "COMMANDS": "ifconfig hme1 plumb 10.0.3.15 netmask 255.255.255.0 up 2>&1; sleep 4; ifconfig hme1"
                  " ;; ping 10.0.3.2 5",
      "CHECK": r"ether 52:54:0:aa:bb:2 ;; 10\.0\.3\.2 is alive"}),
    # FreeBSD 12.4 with no NIC: the board's hme is there all the same (pve-qemu wsh/0267; without it
    # the loader stops at `Memory Address not Aligned`, OpenBoot's net alias naming a missing device)
    ("freebsd124-obp-nonic", "sparc64-boot-disk.py", "install-freebsd124-sun4u.raw", None,
     {"GUEST": "freebsd", **LEMU_PW, **OBP_FAIL, **OBP, "NIC": "none", "TIMEOUT": "600",
      "COMMANDS": "uname -a ;; ifconfig -l", "CHECK": ";; hme0"}),
    # the install CDs with -boot d (to suninstall's first question, past the kernel banner the solaris
    # default stops at), and NetBSD's on the Rage Pro
    ("sol7-cd-obp", "sparc64-boot-cd.py", None, SOL7_CD,
     {"GUEST": "solaris", **OBP, "EXPECT": r"Select a Language|What type of terminal"}),
    ("deb12-cd-obp", "sparc64-boot-cd.py", None, DEB12_CD64, {"GUEST": "debian", **OBP}),
    ("nb111-cd-obp-ati", "sparc64-boot-cd.py", None, NB111_CD64,
     {"GUEST": "netbsd", **OBP, "VGA": "ati", "CONSOLE": "fb", "EXPECT": r"menu-driven tool|Installation.messages"}),
    # the same on the Creator3D (pve-qemu wsh/0333-0334, OpenBoot runs its FCode from the UPA slot)
    ("nb111-cd-obp-ffb", "sparc64-boot-cd.py", None, NB111_CD64,
     {"GUEST": "netbsd", **OBP, "VGA": "ffb", "CONSOLE": "fb", "EXPECT": r"menu-driven tool|Installation.messages"}),
    # and at the card's largest mode (pve-qemu wsh/0351: 1920x1200 at 75 Hz, high resolution)
    ("nb111-cd-obp-ffb-max", "sparc64-boot-cd.py", None, NB111_CD64,
     {"GUEST": "netbsd", **OBP, "VGA": "ffb", "CONSOLE": "fb", "FFB_RES": "1920x1200x75",
      "EXPECT": r"menu-driven tool|Installation.messages"}),
    # Solaris 9's own ffb driver and X on it (pve-qemu wsh/0347): the FFB packages from the Solaris 9 DVD
    # (pkgadd), the driver attached (modinfo, prtconf -D, /dev/fbs/ffb0), Xsun with xsetroot, xlogo and
    # an xterm checked by pixels and OCR, then a CDE session (solaris-ffb-x.py)
    ("sol9-obp-ffb-x", "solaris-ffb-x.py", "install-sol9-sun4u.raw", SOL9_DVD,
     {**LEMU_PW, **OBP_FAIL, **OBP, "X": "cde"}),
    # Solaris 8 2/02 with its own FFB packages (Software 1 of 2): it maps the retrace interrupt
    # with the card's UPA port id as the interrupt group (pve-qemu wsh/0480); without it
    # the vectors found no handler ("invalid vector intr: number 0x7f3") and the 8 1/01 driver's Xsun hung
    ("sol8-obp-ffb-x", "solaris-ffb-x.py", "install-sol8-sun4u.raw", SOL8_SW1,
     {**LEMU_PW, **OBP_FAIL, **OBP, "PRODUCT": "Solaris_8/Product"}),
    # the same at 1920x1200 (wsh/0351): high resolution, window mode combined, the window address mask
    ("sol9-obp-ffb-x-max", "solaris-ffb-x.py", "install-sol9-sun4u.raw", SOL9_DVD,
     {**LEMU_PW, **OBP_FAIL, **OBP, "X": "cde", "FFB_RES": "1920x1200x75"}),
    # Sun OpenGL 1.2.2 on it (pve-qemu wsh/0349): the FFB and OpenGL packages from the DVD, Xsun, then
    # ogl_install_check: a direct context, double buffering, the 28-bit depth buffer, its Gouraud-shaded
    # torus drawn as the card's triangles and lines (checked by pixels), its frame rate (solaris-ffb-gl.py)
    ("sol9-obp-ffb-gl", "solaris-ffb-gl.py", "install-sol9-sun4u.raw", SOL9_DVD, {**LEMU_PW, **OBP_FAIL, **OBP}),
    ("sol10-obp-ffb-gl", "solaris-ffb-gl.py", "install-sol10-sun4u.raw", SOL10_DVD,
     {**SOL10_FFB, **OBP_FAIL, "X": "cde"}),
    ("sol10-obp-ffb-demo", "solaris-ffb-gl.py", "install-sol10-sun4u.raw", SOL10_DVD,
     {**SOL10_FFB, **OBP_FAIL, "GLX_PROBES": "demo", "AUDIO": "wav"}),
    # Wafer Deep (ffb/waferdeep), the voxel game, built in the guest with Solaris 10's GCC: fixed-camera
    # pictures (fog must change the picture: Sun OpenGL's fog is the card's depth cueing), then play
    # from the keyboard alone (stats while the view distance settles, place, dig, turn, fly, save)
    ("sol10-obp-ffb-waferdeep", "solaris-ffb-waferdeep.py", "install-sol10-sun4u.raw", SOL10_DVD,
     {**LEMU_PW, **OBP_FAIL, **OBP, "GUEST": "solaris10", "AUDIO": "wav",
      "PRODUCT": "Solaris_10/Product", "PKGS": "SUNWffb.u SUNWffbcf SUNWffbw",
      "GL_PRODUCT": "Solaris_10/Product", "GL_PKGS": "SUNWglrt SUNWglh"}),
    # the same two under OpenBIOS, which runs the card's FCode since its patch 0054, with the Sun
    # keyboard and mouse as qemu-server gives them there (sun-keyboard=on): Solaris 9's console on the
    # card to the login prompt with root typed on the keyboard, and its driver and X
    ("sol9-openbios-ffb", "sparc64-boot-cd.py", "install-sol9-sun4u.raw", None,
     {"GUEST": "solaris", **OBP_FAIL, "BOOT": "c", "MEM": "1024", "VGA": "ffb", "CONSOLE": "fb",
      "MACHINE": "sun4u,sun-keyboard=on", "TIMEOUT": "1800", "EXPECT": "console login", "TYPE": "root\r",
      "TYPE_EXPECT": "Password"}),
    ("sol9-openbios-ffb-x", "solaris-ffb-x.py", "install-sol9-sun4u.raw", SOL9_DVD,
     {**LEMU_PW, **OBP_FAIL, "BIOS": "openbios-sparc64", "MEM": "1024", "MACHINE": "sun4u,sun-keyboard=on",
      "X": "cde"}),
    # the ok prompt: banner, probe-ide, show-devs, devalias and boot-device on ttya, then `boot disk`
    ("obp-ok-ttya", "openboot-prompt.py", "install-sol9-sun4u.raw", None,
     {**OBP, "GUEST": "solaris", "BOOT_CMD": "boot disk"}),
    # the same on the Rage Pro with the Sun keyboard, and Stop-A at the login prompt, then go
    ("obp-ok-ati", "openboot-prompt.py", "install-sol9-sun4u.raw", None,
     {**OBP, "GUEST": "solaris", "VGA": "ati", "CONSOLE": "fb", "COMMANDS": "banner ;; probe-ide",
      "CHECK": r"OpenBoot 3\.31 ;; Primary Master", "BOOT_CMD": "boot disk", "EXPECT": "console login",
      "STOPA": "keys"}),
    # the BSDs on ttya, whose console is the SAB 82532 there (interrupt-driven output: pve-qemu wsh/0264),
    # and a BREAK on ttya at Solaris 9's login (the SAB's BRK/BRKT, wsh/0264) back into OpenBoot, then go.
    # OpenBSD without a NIC (the board's spare hme, wsh/0267) and with the board's sunhme: it reads the
    # NIC's address from the ebus' flash through the ebus' BAR0 (data error at hme0 before wsh/0266),
    # configured by hand, and a ping of the gateway
    ("netbsd111-obp", "sparc64-boot-disk.py", "install-netbsd111-sparc64.raw", None,
     {"GUEST": "netbsd", **LEMU_PW, **OBP_FAIL, **OBP, "TIMEOUT": "600"}),
    # NetBSD's ddb from a BREAK, its lines and `c` pasted in one write each: the SAB's receiver takes one
    # character per character time (pve-qemu wsh/0468; without it ddb keeps only the first)
    ("netbsd111-obp-ddb", "netbsd-ddb-paste.py", "install-netbsd111-sparc64.raw", None, {**LEMU_PW, **OBP}),
    ("openbsd80-obp", "sparc64-boot-disk.py", "install-openbsd80-sun4u.raw", None,
     {"GUEST": "openbsd", **LEMU_PW, **OBP_FAIL, **OBP, "NIC": "none", "TIMEOUT": "600"}),
    ("nb111-cd-obp", "sparc64-boot-cd.py", None, NB111_CD64, {"GUEST": "netbsd", **OBP, "TIMEOUT": "600"}),
    ("ob80-cd-obp", "sparc64-boot-cd.py", None, OB80_CD64,
     {"GUEST": "openbsd", **OBP, "NIC": "none", "TIMEOUT": "600"}),
    ("openbsd80-obp-hme", "sparc64-boot-disk.py", "install-openbsd80-sun4u.raw", None,
     {"GUEST": "openbsd", **LEMU_PW, **OBP, "NET": "user", "TIMEOUT": "600",
      "FAIL": OBP_FAIL["FAIL"] + r"|data_access_error",
      "COMMANDS": "ifconfig hme0 inet 10.0.2.15 netmask 255.255.255.0 up ;; sleep 3; ping -c 3 10.0.2.2",
      "CHECK": r";; 3 packets transmitted, [1-3] packets received"}),
    ("obp-break-ttya", "openboot-prompt.py", "install-sol9-sun4u.raw", None,
     {**OBP, "GUEST": "solaris", "COMMANDS": "banner", "CHECK": r"OpenBoot 3\.31", "BOOT_CMD": "boot disk",
      "STOPA": "break"}),
]
MATRICES["openboot"] = MATRICES["openboot-disks"] + MATRICES["openboot-features"]
# What doesn't work under OpenBoot yet, each failing until its cause is fixed (submodules/SPARC.md,
# "Sun's OpenBoot 3.31 on sun4u"). Empty since pve-qemu wsh/0264-0267: the BSDs on ttya, a BREAK on
# ttya, FreeBSD's loader and console, and OpenBSD with the board's sunhme all pass (openboot-disks,
# openboot-features).
MATRICES["openboot-known"] = []
# The Ultra 5/10's CS4231 on sun4u (pve-qemu wsh/0331, OpenBIOS 0051; submodules/SPARC.md, "Sound on
# sun4u"): the `sound` cases' tone played (SOUND=1) and recorded (RECORD=1) on the stored disks of
# NetBSD 11.1 and Solaris 10, under OpenBoot 3.31 and OpenBIOS. The disks were installed with no sound
# node, so Solaris makes its /dev/audio links first (devfsadm -i audiocs). Solaris 10's audioplay
# ended 1.6-3.0 s after the tone until the codec reported PUR (pve-qemu wsh/0335); it now has the
# default SOUND_LATE_S. Needs --disks /mnt/os/disks.
SOL10_AUDIO = {"GUEST": "solaris10", **LEMU_PW, "TIMEOUT": "1800",
               "COMMANDS": "devfsadm -i audiocs ;; ls -lL /dev/audio ;; prtconf -D | grep -i cs4231",
               "CHECK": " ;; /dev/audio ;; audiocs"}
SOL9_AUDIO = {"GUEST": "solaris", "PASSWORD": "wshlab", "TIMEOUT": "1800",
              "COMMANDS": "devfsadm -i audiocs ;; ls -lL /dev/audio ;; prtconf -D | grep -i cs4231",
              "CHECK": " ;; /dev/audio ;; audiocs"}
MATRICES["sound-sun4u"] = [
    case
    for fw, bios in (("obp", OBP), ("openbios", {"MEM": "1024"}))
    for what, var in (("sound", SOUND), ("record", RECORD))
    for case in [
        (f"{what}-nb111-{fw}-sun4u", "netbsd-boot-disk.py", "install-netbsd111-sparc64.raw", None,
         {**var, **bios}),
        (f"{what}-sol10-{fw}-sun4u", "sparc64-boot-disk.py", "install-sol10-sun4u.raw", None,
         {**var, **SOL10_AUDIO, **OBP_FAIL, **bios}),
        # Solaris 9's audiocs on the Ultra 5's CS4231 (its disk has no /dev/audio until devfsadm)
        (f"{what}-sol9-{fw}-sun4u", "sparc64-boot-disk.py", "install-sol9-sun4u.raw", None,
         {**var, **SOL9_AUDIO, **bios}),
        # Linux's snd-sun-cs4231 (its ebus_dma side) through the OSS emulation: Debian 7 (3.2)
        (f"{what}-debian7-{fw}-sun4u", "sparc64-boot-disk.py", "install-debian7-sun4u.raw", None,
         {**var, "GUEST": "debian", **LEMU_PW, **bios}),
    ]
] + [
    # and Debian 13 (7.0), installed under OpenBIOS, booted under both
    (f"{what}-debian13-{fw}-sun4u", "sparc64-boot-disk.py", "install-debian13-sun4u.raw", None,
     {**var, "GUEST": "debian", **LEMU_PW, **bios, "TIMEOUT": "1800"})
    for fw, bios in (("obp", OBP), ("openbios", {"MEM": "1024"}))
    for what, var in (("sound", SOUND), ("record", RECORD))
] + [
    # The codec's input gain (I0, I1; pve-qemu wsh/0345) under OpenBoot: Solaris 10's audiorecord -v
    # goes to the codec only with its audio mixer off (mixerctl -o; with the mixer on it is a gain in
    # software and the codec stays at gain 7, 10.5 dB). -v 0 records the tone at gain 0 (-11.9 dBFS in
    # the lab, 2026-12-19), -v 100 at 22.5 dB, clipped (-0.2 dBFS); without the gain both read -11.9
    (f"record-sol10-obp-sun4u-v{vol}", "sparc64-boot-disk.py", "install-sol10-sun4u.raw", None,
     {**RECORD, **SOL10_AUDIO, **OBP_FAIL, **OBP,
      "COMMANDS": SOL10_AUDIO["COMMANDS"] + " ;; mixerctl -o ;; mixerctl -i",
      "CHECK": SOL10_AUDIO["CHECK"] + " ;; is disabled ;; is disabled", "RECORD_VOLUME": vol, **peaks})
    for vol, peaks in (("0", {"RECORD_MIN_PEAK": "-14", "RECORD_MAX_PEAK": "-10"}), ("100", {"RECORD_MIN_PEAK": "-1.5"}))
]
# The same on a LEMU branch (suites openboot-disks and openboot-features of sparc-lab-lemu.yml, chosen by
# hand): the ref's qemu-system-sparc64, its openbios-sparc64 for the -openbios cases and its own copy of
# ultra5-obp-3.31.bin (LEMU's pc-bios, the same image as the package's: lemu.sh, lemu.Dockerfile). Only
# the stored-disk cases: the lab job mounts only the disks, so the CD cases are left out. LEMU has
# OpenBoot (wsh/0254-0255, e4822c91a6) and, since tenox7/lemu#124, wsh/0264-0268 (the SAB 82532's held
# interrupts and BREAK, the Ultra 5's ebus BAR0 and on-board hme); on an older ref the BSDs on ttya,
# FreeBSD 12.4, OpenBSD with the board's hme and the BREAK on ttya fail. netbsd111-obp-ddb needs wsh/0468 and
# sol9-obp-net2 wsh/0470-0471, which LEMU does not have (0468 has a suite of its own, sun4u-simba-sab, below).
# lemu_summary.py shows a row per case and ref (LEMU_PER_CASE).
MATRICES["lemu-openboot-disks"] = list(MATRICES["openboot-disks"])
MATRICES["lemu-openboot-features"] = [c for c in MATRICES["openboot-features"] if c[3] is None]
# The SS-5's CS4231 on a LEMU branch (suite sun4m-audio, for CS4231 branches such as the one of
# tenox7/lemu#33): Solaris 8 and 9 log `audiocs0:Couldn't set value (... 0x00 0x88)` at the
# first open of /dev/audio when I3 doesn't read back what was written (pve-qemu wsh/0194). Each case
# boots, logs in, opens the device once (`cat /dev/null > /dev/audio`, no samples) and fails when the
# console has the message (SERIAL_FAIL). Solaris 8 and 9 on LEMU's stock OpenBIOS (its SUNW,CS4231
# node) and Solaris 8 on Sun's ss5.bin (its own disk, installed under it; the PROM from the lab image).
# No tone: on LEMU master (03fc1045ab90, 2026-12-08) `audioplay` hangs with no audio interrupt with
# either firmware, so a play would only time out; the open needs no interrupt and the guest goes on
# (`vmstat -i`: audiocs 0) and powers off. Lab by hand: master logs the message with both firmwares,
# the branch of tenox7/lemu#33 (820c1e231baf, merged since) doesn't. ~2 min a case.
LEMU_AUDIO_OPEN = {"MORE_COMMANDS": "cat /dev/null > /dev/audio; sleep 2; echo AUDIO-''OPENED",
                   "MORE_EXPECT": "AUDIO-OPENED", "SERIAL_FAIL": "Couldn't set value"}
MATRICES["lemu-sun4m-audio"] = [
    ("sol8-ss5-audio", "solaris-boot-disk.py", "install-sol8-ss5.raw", None, {**LEMU_SOL_SS5, **LEMU_AUDIO_OPEN}),
    ("sol9-ss5-audio", "solaris-boot-disk.py", "install-sol9-ss5.raw", None, {**LEMU_SOL_SS5, **LEMU_AUDIO_OPEN}),
    ("sol8-ss5prom-audio", "solaris-boot-disk.py", "install-sol8-ss5-prom.raw", None,
     {**LEMU_SOL_SS5, **LEMU_AUDIO_OPEN, "BIOS": "ss5.bin"}),
]
# Playback and Stop-A on a LEMU branch (suites sun4m-sound and sun4m-stopa, chosen by hand), for
# branches that change the CS4231's interrupt (its SBus level, OpenBIOS 0018/0034) or carry OpenBIOS
# 0008. sun4m-sound: the serial-console playback cases of the `sound` matrix above (the tone into a
# wav file, checked after the power-off), with the shorter login wait of the other LEMU suites; on LEMU
# master (03fc1045ab90, 2026-12-08) `audioplay` hung with no audio interrupt, so such a play fails
# after the scenario's 120 s wait. Left out: its framebuffer cases (they boot the install CD to
# prepare a ttya login; the lab job mounts only the disks). sun4m-stopa: the whole `stopa` matrix,
# unchanged: Stop-A on the keyboard needs OpenBIOS 0008 (without it Stop-A powers the machine off), a
# break on ttya also pve-qemu wsh/0141 in the ESCC (LEMU master has it: 6dedf64c45). lemu_summary.py
# shows these two suites as one row per case and ref (LEMU_PER_CASE: the text above the table).
LEMU_LOGIN_WAIT = {"sunos-boot-disk.py": {"LOGIN_TIMEOUT": "180"},
                   "solaris-boot-disk.py": {"LOGIN_TIMEOUT": LEMU_SOL_SS5["LOGIN_TIMEOUT"]}}
MATRICES["lemu-sun4m-sound"] = [
    (name, scenario, disk, None, {**variables, **LEMU_LOGIN_WAIT[scenario]})
    for name, scenario, disk, cd, variables in MATRICES["sound"]
    # playback only: LEMU's APC doesn't record; and the SunOS and Solaris ones (Red Hat 6.2's close
    # needs pve-qemu wsh/0339, the zero next pair)
    if cd is None and not variables.get("RECORD") and scenario in LEMU_LOGIN_WAIT
]
MATRICES["lemu-sun4m-stopa"] = list(MATRICES["stopa"])
# Linux's idle loop on sun4m on a LEMU branch (suite sun4m-linux-idle, for branches with wsh-pve's
# pve-qemu wsh/0215-0217, 0315-0316 and 0320-0321 as LEMU's `-M <sun4m>,linux-idle=on|off`, on by
# default): one stored disk per matcher, each booted to `login:` on ttya, logged in and measured idle
# (idle.py, 60 s after 30 s to settle) with the option on (<guest>-idle: below 10% of a core, the match
# in trace.log) and off (<guest>-noidle: above 80%, the loop spins). Red Hat 5.2's 2.0.35 (the 2.0
# matcher: need_resched a global), Red Hat 6.0's 2.2.5 (2.2's matcher with 2.2.5's schedule(), wsh/0315),
# Red Hat 6.2's 2.2.14 (the 2.2 to 2.6 matcher) and Debian 4.0's 2.6.18 (pm_idle stays NULL: its
# need_resched wait, traced as sparc_linux_idle_match_resched "Linux 2.6.18 idle loop") on the SS-20
# with `Linux apc=noidle` typed at SILO's `boot:` (SILO): 2.4 and 2.6 idle through the APC by themselves,
# which QEMU gives the SS-10 and SS-20 too (1.5% of a core there with linux-idle off), so only with
# apc=noidle does pm_idle stay NULL and the loop spin (submodules/SPARC.md, "Linux 2.4 and 2.6 idle
# loops": 2.0% / 100.4%). The 5.2 and 6.0 disks are
# redhat-old-install.py's (installed under OpenBIOS on an SS-5, root wshlab). All four with
# -nographic (NOGRAPHIC=1, qemu-server's `vga: serial0`, as they were installed): with the keyboard's
# ESCC there, Linux 2.0's keyboard interrupt oopses at boot (it dereferences the VT a serial console
# never allocates; redhat-old-installer.py). On a ref
# without the option (LEMU master ca1051ba43) the idle cases fail at ~100% of a core and the noidle
# cases at QEMU's start (no linux-idle property): that is the baseline, not a fault of the branch.
LINUX_LEMU = {"PROMPT": "login:", "PASSWORD": "wshlab", "NOGRAPHIC": "1"}
LINUX_IDLE_LEMU = {**LINUX_LEMU, "TRACE": "sparc_linux_idle_match*", "CPU_BELOW": "10"}
# (guest, stored disk, machine, the trace line of its match, more variables for both cases)
LEMU_LINUX_IDLE_GUESTS = [
    ("redhat52-ss5", "install-redhat52-ss5.raw", "SS-5", "Linux 2.0 idle loop", {}),
    ("redhat60-ss5", "install-redhat60-ss5.raw", "SS-5", "Linux 2.2 idle loop", {}),
    ("redhat62-ss5", "install-redhat62-ss5.raw", "SS-5", "Linux 2.2 idle loop", {}),
    ("debian40-ss20", "install-debian40-ss20.raw", "SS-20", r"Linux 2\.6\.18 idle loop", {"SILO": "Linux apc=noidle"}),
]
MATRICES["lemu-sun4m-linux-idle"] = [
    case
    for guest, disk, machine, loop, more in LEMU_LINUX_IDLE_GUESTS
    for case in [
        (f"{guest}-idle", "idle.py", disk, None,
         {**LINUX_IDLE_LEMU, **more, "MACHINE": machine, "TRACE_EXPECT": loop}),
        (f"{guest}-noidle", "idle.py", disk, None,
         {**LINUX_LEMU, **more, "MACHINE": f"{machine},linux-idle=off", "CPU_ABOVE": "80"}),
    ]
]
# The ESCC's transmit pacing on a LEMU branch (suite sun4m-escc-pace, for branches with wsh-pve's pve-qemu
# wsh/0279-0280 as `-global escc.tx-pace-ns=N`, default 0): the Red Hat 5.1 and 5.2 installers on ttya
# (redhat-old-installer.py from the tree ISO: --iso, kernel and ramdisk with -kernel/-initrd) walked to
# their disk screens with the pacing at 100 us a character (`-paced`), and without it (`-unpaced`, EXTRA
# empty, TX_PACE_NS 0), where Linux 2.0's zs driver nests one Tx interrupt per character until QEMU stops
# with "Trap 0x29 (Data Access Error) while interrupts disabled": that case passes only when it fails so
# (XFAIL). On a ref without the property the `-paced` cases fail at QEMU's start.
ESCC_TRAP = r"Trap 0x29 \(Data Access Error\) while interrupts disabled"
MATRICES["lemu-sun4m-escc-pace"] = [
    case
    for rel in ("5.1", "5.2")
    for case in [
        (f"redhat{rel.replace('.', '')}-installer-paced", "redhat-old-installer.py", None, RHTREE.format(rel),
         {"RELEASE": rel, "TX_PACE_NS": "0", "EXTRA": "-global escc.tx-pace-ns=100000"}),
        (f"redhat{rel.replace('.', '')}-installer-unpaced", "redhat-old-installer.py", None, RHTREE.format(rel),
         {"RELEASE": rel, "TX_PACE_NS": "0", "XFAIL": ESCC_TRAP}),
    ]
]
# The hang after a NIC link change on sun4u on a LEMU branch (suite sun4u-linktoggle, for branches with
# wsh-pve's pve-qemu wsh/0196-0199 and 0263: MIFIRQ in the sunhme's global status, the sabre's interrupt
# state per INO): the solaris10 matrix's sol10-linktoggle-sparc64 (sparc64-link-toggle.py: the Solaris 10
# DVD from --iso, which the job mounts read only, to the installer's language menu on ttya, then eight QMP
# set_link off/on rounds, the console answering after each) under both firmwares, since the NIC's INO comes
# from each one's interrupt map: `-obp` under Sun's OpenBoot 3.31 (the ref's ultra5-obp-3.31.bin; the
# board's own sunhme, bus A 01.1, INO 0x10 through ultra5-irqs, wsh/0248 and 0263's qtest) and `-openbios`
# under the ref's OpenBIOS (a sunhme on pciB). A ref without the fixes (LEMU master 2f96e53af1) hangs after
# the first link change: the scenario fails that case after ANSWER (60 s) with no prompt, and the next case
# runs; only the language menu's TIMEOUT (900 s) and matrix.py's --timeout (3600 s) bound a case that
# never gets there. ~5 min a case.
MATRICES["lemu-sun4u-linktoggle"] = [
    (f"sol10-linktoggle-{fw}", "sparc64-link-toggle.py", None, SOL10_DVD, {"MEM": "1024", **bios})
    for fw, bios in (("obp", OBP), ("openbios", {}))
]


def lemu_login_wait(scenario, variables):
    """variables with LEMU_LOGIN_WAIT's shorter login wait where the scenario takes one (SunOS 3 min,
    Solaris 5 min; 10 min for a Solaris reconfiguration boot, BOOT_ARGS=-r, which builds /devices
    first). NetBSD and Red Hat keep their scenarios' own waits."""
    wait = dict(LEMU_LOGIN_WAIT.get(scenario, {}))
    if wait and "-r" in variables.get("BOOT_ARGS", "").split():
        wait["LOGIN_TIMEOUT"] = "600"
    return {**variables, **wait}


# Sun's sparc32 boot PROMs, from the lab image (pve-qemu-kvm; lemu.Dockerfile keeps them): the cases of
# the four suites below that run under one need none of our OpenBIOS patches that LEMU lacks
SUN_PROMS = ("ss10_v2.25_rom", "ss20_v2.25_rom")
# Recording through the SS-5's CS4231 on a LEMU branch (suite sun4m-record, for branches with the APC's
# capture DMA, pve-qemu wsh/0323, the zero next pair, wsh/0339, and the codec's input gain, wsh/0345):
# all the record-* cases of the `sound` matrix (SunOS 4.1.4, Solaris 2.6 under OpenBIOS and ss5.bin, 8,
# 9, NetBSD 11.1; A-law and 16-bit linear on Solaris 9 and NetBSD; Solaris 2.6 at audiorecord -v 0 and
# -v 100, whose peaks check the input gain), and Red Hat 6.2's play and record (its close waits for the
# APC's PI of the zero next pair, wsh/0339). The lab feeds its 400 Hz tone into QEMU's input through the
# D-Bus display (AUDIO=dbus: lemu.sh builds with --enable-dbus-display) and the guest measures what it
# recorded. With the login waits of sun4m-sound. On LEMU master the APC has no capture DMA, so the
# record cases get no tone (or hang: the scenario's command waits 120 s) and Red Hat 6.2's close never
# returns. ~3 min a case.
MATRICES["lemu-sun4m-record"] = [
    (name, scenario, disk, None, lemu_login_wait(scenario, variables))
    for name, scenario, disk, cd, variables in MATRICES["sound"]
    if cd is None and (variables.get("RECORD") or name == "sound-redhat62-openbios-ss5")
]
# The DBRI on a LEMU branch (suite sun4m-dbri, for branches with the SS-10's DBRI in slot f and its
# SpeakerBox codec, pve-qemu wsh/0285-0286, recording, wsh/0288, and the CS4215's input gain and select,
# wsh/0341 and 0343): the cases of `sound-dbri` under Sun's SS-10 and SS-20 PROMs, played and recorded
# (Solaris 2.6, 8 and 9, SunOS 4.1.3 and 4.1.3_U1B, NetBSD 11.1; the SS-20's line and microphone inputs
# at -v 0 and -v 100, and `-global sun-DBRI.mic-in=off`). Left out: every -openbios- case (Solaris, NetBSD,
# SunOS, and Red Hat 6.2's dbri.o, the matrix's only Linux cases), since OpenBIOS makes the DBRI's node
# only with our patch 0052, which LEMU's OpenBIOS lacks; Debian 4.0 isn't in the matrix (its ALSA driver
# plays silence after 4096 frames, a guest bug). On LEMU master the SS-10 has no DBRI (no /dev/audio,
# so the play and record fail at once), the SS-20 records silence, and the mic-in cases fail at QEMU's
# start (no such property). ~4 min a case (the PROMs' self test, reconfiguration boots).
MATRICES["lemu-sun4m-dbri"] = [
    (name, scenario, disk, None, lemu_login_wait(scenario, variables))
    for name, scenario, disk, cd, variables in MATRICES["sound-dbri"]
    if cd is None and variables.get("BIOS") in SUN_PROMS
]
# The SS-10's parallel port on a LEMU branch (suite ss10-bpp): the two boots of the `machines` matrix
# under Sun's SS-10 PROM whose device tree has the bpp, NetBSD 11.1 (the stored disk of
# netbsd111-sparc-ss20) and Solaris 2.6 (the End User disk of the SS-10, BOOT_ARGS=-r). On LEMU master,
# with no bpp behind the PROM's node, NetBSD panics in bppattach (its login wait, 15 min, then fails the
# case). ~4 min a case.
LEMU_BPP_CASES = ("netbsd111-disk-ss10prom-ss10", "sol26-disk-ss10prom-ss10")
MATRICES["lemu-ss10-bpp"] = [
    (name, scenario, disk, cd, lemu_login_wait(scenario, variables))
    for name, scenario, disk, cd, variables in MATRICES["machines"]
    if name in LEMU_BPP_CASES
]
# Plan 9 2nd Edition on a LEMU branch (suite plan9): the `plan9` matrix's SS-10 cases on ttya, the
# kernel by `boot net` from the lab's RARP and TFTP server (the lab job gives this suite's container
# NET_ADMIN and /dev/net/tun), root from the CD (--iso) or the kfs disk (--disks), and awk with
# floating point (one-operand FPops with rs1 set, pve-qemu wsh/0283). LEMU master has the IOMMU's
# enable bit; it lacks the FPop1 fix, so its awk case gets an illegal instruction. Left out: the cg3's
# 8 1/2 (the kernel finds the card by "cgthree" in its FCode ROM, which only our OpenBIOS patch 0050
# puts there), and the cg6's: LEMU's own QEMU,cgsix.bin (master ef5efa4f07) has "cgsix" at byte 390,
# not in the first 32 bytes the kernel reads, and lemu.sh doesn't take it, so the case would run on the
# lab image's openbios/cgsix and test the lab's FCode, not the ref's. And the SS-20 case: the same
# kernel and fix as on the SS-10. ~2 min a case (the plan9 matrix's six cases took ~2-5 min on the lab
# host, 2026-12-18); a case that hangs waits its TIMEOUT, 15 min.
LEMU_PLAN9_CASES = ("plan9-2e-cd-ss10prom-ss10", "plan9-2e-disk-ss10prom-ss10", "plan9-2e-cd-awk-ss10prom-ss10")
MATRICES["lemu-plan9"] = [c for c in MATRICES["plan9"] if c[0] in LEMU_PLAN9_CASES]
# The cg3 under Plan 9 on a LEMU branch (suite plan9-cg3, for branches with the cg3 FCode ROM's name
# first, openbios patch 0050, which LEMU keeps in its own cgthree.fs and QEMU,cgthree.bin, and the cg3's
# colour map read back, pve-qemu wsh/0300): 8 1/2 on the cg3 at 1152x900 under Sun's SS-10 PROM, which
# runs the ref's cg3 FCode, and the same on the cg6 as a control. Without the name the kernel doesn't find
# the cg3 (no 8 1/2); without the read-back 8 1/2 is inverted (its OCR fails). Booted by `boot net` as
# plan9's. ~4 min a case.
LEMU_PLAN9_CG3_CASES = ("plan9-2e-cd-8half-cg3-ss10prom-ss10", "plan9-2e-cd-8half-cg6-ss10prom-ss10")
MATRICES["lemu-plan9-cg3"] = [c for c in MATRICES["plan9"] if c[0] in LEMU_PLAN9_CG3_CASES]
# The DBRI under OpenBIOS on a LEMU branch (suite sun4m-dbri-openbios, for branches with openbios patch
# 0052, the SUNW,DBRIe node on the SS-10 and SS-20, and the DBRI of sun4m-dbri): the -openbios- cases of
# `sound-dbri` (Solaris 2.6, 8, 9 and NetBSD 11.1 played on the SS-20, Solaris 2.6 on the SS-10, Solaris
# 2.6 and NetBSD recorded on the SS-20), each disk's first boot with the node a reconfiguration boot
# (BOOT_ARGS=-r, typed at OpenBIOS's prompt). On LEMU master OpenBIOS makes no node, so the guest finds
# no /dev/audio and each case fails at its play or record. ~4 min a case.
MATRICES["lemu-sun4m-dbri-openbios"] = [
    (name, scenario, disk, None, lemu_login_wait(scenario, variables))
    for name, scenario, disk, cd, variables in MATRICES["sound-dbri"]
    if cd is None and "-openbios-ss" in name and variables.get("BIOS") not in SUN_PROMS
]
# OpenBIOS's stale tick compare on a LEMU branch (suite sun4u-tick, for branches with openbios patch
# 0049, which disables the compare in SUNW,set-trap-table): NetBSD 11.1 on sun4u under the ref's
# OpenBIOS booted LEMU_TICK_BOOTS times, with the workflow keeping other CPUs of the host busy. Since
# QEMU re-arms the tick compare on a %tick write (LEMU a671b6d1, pve-qemu wsh/0246), the compare
# OpenBIOS left armed fires ~13 ms after NetBSD zeroes %tick, before NetBSD set its handler, and NetBSD
# panics (`cpu0: data fault: pc=1011984 ... addr=0`, `kernel trap 30`) when the host stalls the guest
# in that window: 6-8 of 20 loaded boots without 0049, 0 of 30 with it (SPARC.md, "NetBSD's early tick
# panic on sun4u"). A boot passes at the login prompt. ~2 min a boot.
LEMU_TICK_BOOTS = 20
LEMU_TICK_FAIL = {"FAIL": LEMU_FAIL["FAIL"] + r"|data fault: pc=|kernel trap 30"}
MATRICES["lemu-sun4u-tick"] = [
    (f"netbsd111-sun4u-tick-{n:02d}", "sparc64-boot-disk.py", "install-netbsd111-sparc64.raw", None,
     {"GUEST": "netbsd", **LEMU_PW, **LEMU_TICK_FAIL})
    for n in range(1, LEMU_TICK_BOOTS + 1)
]
# The Sun mouse on a LEMU branch (suite sun-mouse, for branches with pve-qemu wsh/0429 and the sun4u half
# of wsh/0480; LEMU master has the sun4m half). The first two are the `display` matrix's cases (Solaris 2.6
# at dtlogin on the SS-20 under its PROM, cg3 and cg6): their 56 wake-up packets hide the 48 that Solaris
# throws away from a mouse with clean bytes at any rate, and Solaris adds up the two pairs of a packet, so
# they pass with or without the patches and only show that the mouse still works. The -nowake case shows
# wsh/0429 on the escc: no wake-up packets, and the pointer must follow from the fourth round of 10 packets
# on (the 49th packet is in the fifth round on LEMU master, the 15th in the second with the patch). The
# pairs case shows wsh/0480 on sun4u: Debian 7's kernel reports no step back in a movement down. Nothing
# here shows wsh/0429 on sun4u; the qtests of wsh/0430 and 0481 cover the rest.
LEMU_MOUSE = {name: rest for name, *rest in MATRICES["display"] if rest[0] == "sun-mouse.py"}
MATRICES["lemu-sun-mouse"] = [
    *[(name, *rest) for name, rest in LEMU_MOUSE.items()],
    ("sol26-disk-cg3-ss20prom-ss20-mouse-nowake", *LEMU_MOUSE["sol26-disk-cg3-ss20prom-ss20-mouse"][:3],
     {**LEMU_MOUSE["sol26-disk-cg3-ss20prom-ss20-mouse"][3], "WAKE": "0", "LOST_FIRST": "3"}),
    ("debian7-sun4u-mouse-pairs", "sparc64-mouse-pairs.py", "install-debian7-sun4u.raw", None,
     {"GUEST": "debian", "MACHINE": "sun4u,sun-keyboard=on", **LEMU_PW, **LEMU_FAIL}),
]
# Linux 2.4 and 2.6 on sun4u on a LEMU branch (suite linux-cd, for branches with pve-qemu wsh/0388 and
# 0408), from Debian's install CDs, without a disk: 3.1r8 (2.4.27) and 4.0r9 (2.6.18) at the installer's
# first question, with the idle halt on and off
LEMU_LINUX_CDS = [("debian31", "other-os/debian-31r8-sparc-netinst.iso", "2.4.27", "Linux 2.4"),
                  ("debian40", "other-os/debian-40r9-sparc-netinst.iso", "2.6.18", "Linux 2.6.18")]
MATRICES["lemu-linux-cd"] = [
    case
    for guest, iso, kernel, loop in LEMU_LINUX_CDS
    for case in [
        (f"{guest}-sun4u-cd-idle", "sparc64-linux-cd.py", None, iso,
         {"KERNEL": kernel, "CPU_BELOW": "10", "TRACE": "sparc64_idle_match",
          "TRACE_EXPECT": re.escape(loop) + " idle loop"}),
        (f"{guest}-sun4u-cd-noidle", "sparc64-linux-cd.py", None, iso,
         {"KERNEL": kernel, "MACHINE": "sun4u,idle-halt=off", "CPU_ABOVE": "80"}),
    ]
] + [
    ("debian31-sun4u-cd-ide1", "sparc64-linux-cd.py", None, LEMU_LINUX_CDS[0][1],
     {"KERNEL": "2.4.27", "SECONDS": "0", "FIND_CD": "1"}),
]
# The Ultra 5/10's CS4231 on a LEMU branch (suite sun4u-sound, for branches with LEMU's version of pve-qemu
# wsh/0331 and the late answer fixes after it): six of the `sound-sun4u` cases, played and recorded by the
# three drivers (NetBSD 11.1, Solaris 10, Debian 7's Linux 3.2), under Sun's OpenBoot 3.31 only, whose own
# node the guest finds. LEMU's OpenBIOS lacks our patch 0051, which makes that node, so no -openbios- case.
# Solaris 10 also plays 30 s first and times it (SOUND_RATE_S): its audio mixer plays 48 kHz stereo with one
# 5.7 ms buffer at a time, which at first came out at 57-85% of the rate. On LEMU master sun4u takes no
# audiodev: QEMU doesn't start.
# NetBSD's play has at most one gap of 2-3 samples (0.07 ms) in 3 s, at the start of a 10 ms block, in 6 of
# 11 plays on the branch and 3 of 5 on our QEMU 11.1.3-7+wsh22 (2026-12-31, cause not found). At 3 samples a
# half period is 58 and fails wavcheck's 2.5: SOUND_HALF_TOL 4.5 lets it through, not a lost 8 kHz sample (5.5).
LEMU_SUN4U_SOUND = tuple(f"{what}-{guest}-obp-sun4u" for guest in ("nb111", "sol10", "debian7")
                         for what in ("sound", "record"))
LEMU_SOUND_EXTRA = {"sound-sol10-obp-sun4u": {"SOUND_RATE_S": "30"}, "sound-nb111-obp-sun4u": {"SOUND_HALF_TOL": "4.5"}}
MATRICES["lemu-sun4u-sound"] = [
    (name, scenario, disk, None, {**variables, **LEMU_SOUND_EXTRA.get(name, {})})
    for want in LEMU_SUN4U_SOUND
    for name, scenario, disk, _, variables in MATRICES["sound-sun4u"] if name == want
]
# The Simba bridges and the SAB 82532 on a LEMU branch (suite sun4u-simba-sab, for branches with pve-qemu
# wsh/0419 and 0468), NetBSD 11.1: the running machine saved and loaded in a new QEMU, under OpenBoot (which
# sets the bridges' maps) and under the ref's OpenBIOS (wsh/0419 was found there, with the Browser SPARC
# page's wisp), and the lines pasted into ddb of `openboot-features`
MATRICES["lemu-sun4u-simba-sab"] = [
    ("netbsd111-obp-save-load", "sparc64-save-load.py", "install-netbsd111-sparc64.raw", None,
     {"GUEST": "netbsd", **LEMU_PW, **OBP_FAIL, **OBP}),
    ("netbsd111-openbios-save-load", "sparc64-save-load.py", "install-netbsd111-sparc64.raw", None,
     {"GUEST": "netbsd", **LEMU_PW, **LEMU_FAIL, "MEM": "1024"}),
    *[c for c in MATRICES["openboot-features"] if c[0] == "netbsd111-obp-ddb"],
]
# sun4v-ldom's virtual disk server on a LEMU branch (suite sun4v-vds, for branches with pve-qemu wsh/0558):
# Solaris 10 with 4 CPUs, the disk read by two dd while prtvtoc runs in a loop, 5 minutes. Without the fix
# QEMU crashed 4 and 5 s into the load, 2 runs of 2; LEMU master 13 s into it. The firmware is the ref's openbios-sun4v.
MATRICES["lemu-sun4v-vds"] = [
    ("sol10-sun4v-ldom-label-load", "sun4v-vds-stress.py", SOL10_LDOM, None, {"SECONDS": "300", **LEMU_FAIL}),
]
# More than one CPU under Sun's PROMs on a LEMU branch (suite sun4m-smp, for branches that start or schedule
# sun4m CPUs, tenox7/lemu#178 first): smp-soak.py on Solaris 2.6 as in the `smp` matrix, but under the PROM, whose
# banner must list the CPUs before psrinfo does; and the SS-20 PROM started again and again on a busy host. On
# LEMU master the PROMs find one CPU, so all but the 1-CPU case fail at the banner. SOAK=120 is the shortest that
# gives mpstat a sample; with one CPU only the timed jobs run.
LEMU_SMP = {**BENCH, "SOAK": "120", "BOOT_TIMEOUT": "600"}
MATRICES["lemu-sun4m-smp"] = [
    ("smp-sol26-ss20prom-1cpu", "smp-soak.py", SOL26SS20PROM, None, {**LEMU_SMP, **SS20PROM, "SMP": "1", "SOAK": "0"}),
    ("smp-sol26-ss20prom-2cpu", "smp-soak.py", SOL26SS20PROM, None, {**LEMU_SMP, **SS20PROM, "SMP": "2"}),
    ("smp-sol26-ss20prom-4cpu", "smp-soak.py", SOL26SS20PROM, None, {**LEMU_SMP, **SS20PROM, "SMP": "4"}),
    ("smp-sol26-ss10prom-2cpu", "smp-soak.py", SOL26SS10, None,
     {**LEMU_SMP, **SS10PROM, "SMP": "2", "BOOT_ARGS": "-r"}),
    ("ss20prom-4cpu-busy-host", "sun-prom-cpus.py", None, None, {**SS20PROM, "SMP": "4"}),
]
# Solaris 9 on the Ultra 2 with one and two CPUs on a LEMU branch (suite ultra2-smp, tenox7/lemu#176 first):
# sparc64-smp.py as in the `smp-ultra2` matrix, with less work and load. The idle limits: one CPU took 4 to 10% of
# a core on the lab host (pve-qemu, the same halt; LEMU master 3.3%), and #176's author measured about 5% with two
# against under 3% with one, so 20% at most is expected here with two. A CPU that spins costs 100%; on LEMU master
# both do (199.1%). With one CPU only the timed jobs run.
# NetBSD 11.1 with two CPUs is the system that #176 must leave alone: it halts only Solaris's loop, so NetBSD should
# keep both host cores busy on every ref (200.4% on LEMU master and on #176, 201% on pve-qemu). That is measured, not
# judged: a halt that caught NetBSD's loop by mistake would show in the CPUs, the two jobs, the load or the power-off.
# TIMEOUT: the login prompt came after 58 to 110 s; one boot of #176 never got there (README, "ultra2-smp").
LEMU_ULTRA2_SMP = {"GUEST": "solaris", **LEMU_PW, **LEMU_FAIL, "MEM": "1024", "NIC": "hme", "WORK": "1500000"}
MATRICES["lemu-ultra2-smp"] = [
    (f"smp-sol9-ultra2-{n}cpu", "sparc64-smp.py", "install-sol9-ultra2.raw", None,
     {**LEMU_ULTRA2_SMP, "SMP": n, "CPU_BELOW": below, "SOAK": soak})
    for n, below, soak in (("1", "20", "0"), ("2", "30", "180"))
] + [
    ("smp-netbsd111-ultra2-2cpu", "sparc64-smp.py", "install-netbsd111-ultra2.raw", None,
     {**LEMU_ULTRA2_SMP, "GUEST": "netbsd", "SMP": "2", "SETTLE": "10", "SECONDS": "30",
      "WORK": "1000000", "SOAK": "180", "TIMEOUT": "300"}),
]
# The Creator3D on sun4u on a LEMU branch (suite sun4u-ffb, for branches that change hw/display/sun_ffb.c or bring
# `-M sun4u -vga ffb`, tenox7/lemu#185 first), under the ref's OpenBoot 3.31 and its own FCode (QEMU,ffb.bin): LEMU's
# OpenBIOS lacks our patch 0054, which finds the card. One boot per guest, each with Sun's own driver from its CD:
# Solaris 10 with the X checks that need a compiler, Solaris 9 with Sun OpenGL 1.2.2 (ogl_install_check counts its
# frames), and Solaris 7, whose Xsun hung when the retrace interrupt came with another number than the driver had
# written (pve-qemu wsh/0538, LEMU since tenox7/lemu#159). TIMEOUT: the login prompt came after 40-300 s. On a ref
# without the card on sun4u QEMU doesn't start.
LEMU_FFB = {**LEMU_PW, **OBP_FAIL, **OBP, "TIMEOUT": "900", "X_WAIT": "20"}
MATRICES["lemu-sun4u-ffb"] = [
    ("sol10-ffb-x", "solaris-ffb-x.py", "install-sol10-sun4u.raw", SOL10_DVD,
     {**LEMU_FFB, "GUEST": "solaris10", "PRODUCT": SOL10_FFB["PRODUCT"], "PKGS": SOL10_FFB["PKGS"],
      "X": "cde", "XTESTS": "poly move"}),
    ("sol9-ffb-opengl", "solaris-ffb-gl.py", "install-sol9-sun4u.raw", SOL9_DVD,
     {**LEMU_FFB, "X": "cde", "OIC_SECONDS": "40", "OIC_FPS_ABOVE": "5", "OIC_BUFFERS": "hardware"}),
    ("sol7-ffb-x", "solaris-ffb-x.py", "install-sol7-sun4u.raw", SOL7_CD,
     # the 64-bit driver (SUNWffbx) first: SUNWffb's postinstall attaches the driver and fails without it
     {**LEMU_FFB, "PRODUCT": "Solaris_2.7/Product", "PKGS": "SUNWffbx.u SUNWffb.u SUNWffbcf SUNWffbw"}),
]
# What a suite shown per guest expects of LEMU master, added to the text above its table
LEMU_EXPECT = {
    "idle-old": ("Expected on a ref without wsh-pve's pve-qemu `wsh/0273` (Solaris 2.2 Generic, SS-10) and "
                 "`wsh/0387` (Solaris 2.6 and 2.5.1 on sun4u), LEMU master among them: the guest boots and logs in, "
                 "but its loop isn't recognised, so its idle case fails at about 100% of a core. The trace must name "
                 "the kernel's own loop (`Solaris 2.6`, `Solaris 2.5.1`; `Solaris 2.2 Generic` in "
                 "`sparc_solaris_early_idle_match`), not just `Solaris`. "
                 "The cases with the halt off pass on every ref."),
}
LEMU_PER_CASE = {
    "sun4u-ffb": ("The Creator3D on sun4u (`-M sun4u -vga ffb`, 1152x900, 1024 MB, serial console) under the ref's own "
                  "OpenBoot `ultra5-obp-3.31.bin` and FCode `QEMU,ffb.bin`. In each guest Sun's `ffb` driver is added "
                  "from its CD and attaches, and Xsun starts on the card. `sol10-ffb-x`: X clients by pixels; 314 "
                  "polygons at depths 8 and 24, each drawn by the card and by the X server in software, none may "
                  "differ; the CDE desktop; a 24-bit window moved over it, at most 2 of about 200 pictures with "
                  "wrong colours. `sol9-ffb-opengl`: Sun OpenGL 1.2.2's `ogl_install_check`, whose frame count is in "
                  "the Notes (more than 5 a second; about 1 without the retrace interrupt), drawn by the card's "
                  "triangles with its Z and double buffers; the CDE desktop. `sol7-ffb-x`: X clients by pixels. "
                  "Known and not a failure: zero-width lines differ from the X server's own in 46 of 314 cases "
                  "on wsh-pve's model. Expected on a ref without `-vga ffb` on sun4u, LEMU master among them: QEMU "
                  "doesn't start (`unknown vga type: ffb`), so every case fails at once. That shows that the card is "
                  "new there, not that a fault is fixed."),
    "ultra2-smp": ("Solaris 9 on the Ultra 2 (`-M ultra2`, 1024 MB, serial console) under the ref's own OpenBoot "
                   "`ultra2-obp-3.25.bin`, with one and two CPUs. Each case: `psrinfo` lists the CPUs; QEMU's host CPU "
                   "over 60 s of an idle guest (Notes, in % of one core; the limit is 20% with one CPU and 30% with "
                   "two); one job against two at once, with two CPUs at least 1.5 times as fast; with two CPUs "
                   "3 minutes of load with every result compared; the power-off. The idle limit is checked last, so \"the rest "
                   "passed\" means all of that did. Expected on a ref that doesn't halt idle CPUs with `-smp 2` "
                   "(without tenox7/lemu#176), LEMU master among them: `smp-sol9-ultra2-2cpu` fails at about 200%. "
                   "`smp-sol9-ultra2-1cpu` is a regression case and passes on every ref. So is "
                   "`smp-netbsd111-ultra2-2cpu`: NetBSD 11.1 (`hw.ncpuonline`, idle over 30 s, the same load and "
                   "power-off). Its idle use is in the Notes but isn't judged: about 200% is expected with and "
                   "without tenox7/lemu#176, which halts only Solaris's loop (200.4% on both on 2027-01-01). Its boot "
                   "can stall, on LEMU master too: one of 8 boots with #176 never reached the login prompt, and 2 of 7 "
                   "on master stood still for 50 s. So run the case again before blaming a branch for a missing prompt."),
    "sun4m-smp": ("Sun's SS-20 and SS-10 PROMs (from the lab image) with 1, 2 and 4 CPUs. `smp-sol26-*`: the PROM's "
                  "banner and then Solaris 2.6's `psrinfo` must list every CPU; one and N copies of two jobs are "
                  "timed; with more than one CPU, 2 minutes of load, in which every CPU must be busy and no checksum "
                  "wrong. `ss20prom-4cpu-busy-host`: the PROM started 6 times to its banner, QEMU and 8 busy loops on "
                  "4 host CPUs. Expected on a ref that leaves the other CPUs off under Sun's PROM (without "
                  "tenox7/lemu#178), LEMU master among them: the PROM lists one CPU, so every case but "
                  "`smp-sol26-ss20prom-1cpu` fails at the banner. That one is a regression case and passes on every "
                  "ref. tenox7/lemu#178 was not tried with an SS-10 PROM or with Solaris 2.6 by its author."),
    "sun4u-sound": ("NetBSD 11.1, Solaris 10 and Debian 7 (Linux 3.2) on sun4u under Sun's OpenBoot 3.31, 1024 MB, "
                    "serial console. `sound-*` plays a 3 s 400 Hz tone through the Ultra 5/10's CS4231 into a `wav` "
                    "audiodev, checked after the power-off: 400 Hz, no sample lost or repeated and no gap. "
                    "`record-*` records 3 s of the lab's tone fed through the D-Bus display and measures it in the "
                    "guest. `sound-sol10` first plays 30 s and compares that with the guest's clock (\"rate\", at "
                    "least 90%; a busy host lowers it). A ref whose sun4u has no CS4231, LEMU master among them, is "
                    "expected to fail every case at QEMU's start (`Property 'sun4u-machine.audiodev' not found`): "
                    "the device is missing there, not broken. Not run under OpenBIOS, which makes no node for the "
                    "chip without wsh-pve's OpenBIOS patch 0051."),
    "sun4u-simba-sab": ("NetBSD 11.1 on sun4u, 1024 MB, serial console. `-save-load`: the running machine is saved to "
                        "a file and loaded in a new QEMU, where the same shell must answer, `sleep 2` take its time "
                        "and raw reads of the disk give the same checksums. Expected to fail on a ref without "
                        "wsh-pve's pve-qemu `wsh/0419`, LEMU master among them: the load stops at `Bad config data: "
                        "i=0x24` (the Simba's prefetchable range). `-ddb`: a BREAK into ddb, three commands each sent "
                        "in one write, then a 200-character line pasted into the shell. Expected to fail on a ref "
                        "without `wsh/0468`, LEMU master among them: ddb gets only the first character of a line."),
    "sun4v-vds": ("Solaris 10 on `sun4v-ldom` with 4 CPUs and 2048 MB under the ref's `openbios-sun4v`: two `dd` "
                  "readers of the raw disk and `prtvtoc` in a loop for 5 minutes, with a checksum of an area of the "
                  "disk taken again and again. Expected on a ref without wsh-pve's pve-qemu `wsh/0558`, LEMU master "
                  "among them: QEMU ends with a segmentation fault (`QEMU exited with -11`) within seconds of the "
                  "load's start. It is a race, so a pass there is possible and says nothing about the fix."),
    "linux-cd": ("Debian 3.1r8 (Linux 2.4.27) and 4.0r9 (2.6.18) from their netinst CDs on sun4u, 512 MB, no disk, the "
                 "ref's own OpenBIOS. `-idle` and `-noidle`: QEMU's host CPU over 30 s at the installer's first "
                 "question with the idle halt on (below 10% of a core, the kernel's own loop traced) and off (above "
                 "80%). `-ide1`: the installer goes on until it has read its CD on `ide.1`. Expected to fail: the "
                 "`-idle` cases at about 100% on a ref without wsh-pve's pve-qemu `wsh/0388`, and `-ide1` on a ref "
                 "without `wsh/0408` (2.4.27 never probes the cmd646's secondary channel and the installer can't "
                 "mount the CD); LEMU master has neither. All `debian31` cases need `wsh/0370`, in LEMU master since "
                 "tenox7/lemu#160: without it Linux 2.4 stops before the first question."),
    "sun-mouse": ("Solaris 2.6 at dtlogin on the SS-20 under Sun's SS-20 PROM (from the lab image), the pointer moved "
                  "40 pixels right and left in 8 rounds of 10 packets and checked on the screen. The cg3 and cg6 "
                  "`-mouse` cases send 56 small packets first, so they pass on LEMU master too and only show that "
                  "the mouse works. `-mouse-nowake` sends none and wants the pointer to follow from the fourth "
                  "round on: Solaris throws away the first 48 packets of a mouse that sends clean bytes at any "
                  "rate, about 14 of one at 1200 baud (wsh-pve's pve-qemu `wsh/0429`), so it is expected to fail on "
                  "a ref without that, LEMU master among them. `debian7-sun4u-mouse-pairs`: Debian 7 on "
                  "`sun4u,sun-keyboard=on` gets five movements of 30 straight down and reads its event device; an "
                  "event the other way fails it. It is expected to fail on a ref whose sun4u mouse sends all motion "
                  "in a packet's first pair (without the sun4u half of `wsh/0480`), LEMU master among them. No case "
                  "shows the 1200 baud line on sun4u."),
    "plan9-cg3": ("Each case boots Plan 9 2nd Edition on the SS-10 under Sun's PROM (kernel by `boot net`, root from "
                  "the CD) and starts 8 1/2 on the frame buffer at 1152x900: the console and login on the screen, a "
                  "window swept with the mouse, a command typed into it and read back by OCR. The cg3 case needs the "
                  "ref's cg3 FCode to start with its name (openbios patch 0050) and the cg3's colour map to read back "
                  "(pve-qemu wsh/0300); the cg6 case is the control."),
    "sun4m-dbri-openbios": ("Each case boots its stored disk under the ref's OpenBIOS on the SS-10 or SS-20 (a "
                            "reconfiguration boot), logs in and plays a 3 s 400 Hz tone through the DBRI (or records "
                            "the lab's tone, record-*). The guest finds the chip only by the SUNW,DBRIe node of "
                            "openbios patch 0052; without it there is no /dev/audio."),
    "sun4u-tick": ("NetBSD 11.1 on sun4u under the ref's OpenBIOS, booted 20 times to the login prompt while the "
                   "workflow keeps other host CPUs busy. A boot fails on NetBSD's early panic (`data fault: pc=`, "
                   "`kernel trap 30`): the tick compare OpenBIOS left armed fires before NetBSD set its handler. "
                   "Openbios patch 0049 disables it; without it 6-8 of 20 loaded boots panicked in wsh-pve's lab."),
    "sun4m-sound": ("Each case boots its stored disk (SS-5, serial console, no framebuffer), logs in, makes a 3 s "
                    "400 Hz u-law tone and plays it (SunOS 4.1.4: `cat` to `/dev/audio`; Solaris: `audioplay -v "
                    "100`) into a `wav` audiodev, then powers off; it passes when the file has one burst of 3 s at "
                    "400 Hz with no sample lost or repeated and no gap, and the command came back when the sound "
                    "had played. `sound-abort-sunos414` first interrupts a 12 s play with Ctrl-C. `-ss5bin` cases "
                    "boot Sun's ss5.bin from the lab image, the others the ref's stock OpenBIOS. A play that hangs "
                    "(no audio interrupt) fails after 120 s. Solaris 8 and 9 play through their mixer and end ~1 s "
                    "late; Solaris 8 under OpenBIOS lost samples in one of five runs on the lab's own build, so one "
                    "failure there alone is not conclusive."),
    "sun4m-stopa": ("Each case boots its disk with the ref's stock OpenBIOS and presses Stop-A (L1-A) on the Sun "
                    "keyboard twice: the guest must stop at the firmware prompt with QEMU still running, and `go` "
                    "must resume it (`-boot`: `boot` resets and boots again). Solaris 2.6 at the console login "
                    "(SS-5, SS-10, SS-20) and at dtlogin, SunOS 4.1.4, NetBSD 11.1 (its debugger, `c`), the "
                    "firmware's own prompt, and the chord the wrong way round (ignored). `-break` cases send a break "
                    "on a ttya console (QMP `chardev-send-break`) instead, which needs the ESCC fix of wsh-pve's "
                    "pve-qemu `wsh/0141` (in LEMU since 6dedf64c45). Needs OpenBIOS patch 0008; without it Stop-A "
                    "powers the machine off."),
    "openboot-disks": ("Each install target's stored disk (installed under OpenBIOS) boots to the login prompt, "
                       "logs in, runs its commands and powers off, 1024 MB: `-obp` under Sun's OpenBoot 3.31 "
                       "(`ultra5-obp-3.31.bin`, the ref's own copy), `-openbios` under the ref's OpenBIOS for "
                       "the comparison. FreeBSD 12.4 under OpenBoot needs the Ultra 5's ebus BAR0 at "
                       "0xf0000000 from reset (wsh-pve's pve-qemu `wsh/0266`), so it fails without it."),
    "openboot-features": ("Each case boots under Sun's OpenBoot 3.31 (`ultra5-obp-3.31.bin`, the ref's own copy): "
                          "Solaris 9 with 256, 512 and 768 MB (`Memory size`) and a ping over the board's sunhme "
                          "(`hme1`); FreeBSD 12.4 with no NIC (the board's hme all the same, `wsh/0267`); NetBSD "
                          "11.1 and OpenBSD 8.0 on ttya, whose console is the SAB 82532 (`wsh/0264`), and OpenBSD "
                          "with a ping over the board's hme (`wsh/0266`-`0267`); the `ok` prompt on ttya and on "
                          "the Rage Pro with Stop-A, and a BREAK on ttya back into OpenBoot, then `go` "
                          "(`wsh/0264`). The `wsh/` numbers are wsh-pve's pve-qemu patches; a ref without them "
                          "fails those cases. The CD cases of the lab's own matrix are left out (the job mounts "
                          "only the disks)."),
    "sun4m-escc-pace": ("Each case starts the Red Hat 5.1 or 5.2 installer from the lab's tree ISO on ttya (SS-5, "
                        "the ref's OpenBIOS, kernel and ramdisk by -kernel/-initrd) and walks it to the disk screens. "
                        "`-paced`: with `-global escc.tx-pace-ns=100000` (wsh-pve's pve-qemu `wsh/0279`-`0280`); a "
                        "ref without the property fails at QEMU's start. `-unpaced`: without it, expected to fail "
                        "with `Trap 0x29 (Data Access Error) while interrupts disabled` (Linux 2.0's zs driver "
                        "nests a Tx interrupt per character); it passes only when it fails so."),
    "sun4u-linktoggle": ("Each case boots the Solaris 10 1/13 DVD on sun4u (1024 MB, the sunhme, ttya) to the "
                         "installer's language menu, then takes the NIC's link down and up eight times with QMP "
                         "`set_link` (what Proxmox VE does when a running VM's bridge or VLAN tag changes); the "
                         "console must answer after each. `-obp` under Sun's OpenBoot 3.31 (the board's hme, INO "
                         "0x10), `-openbios` under the ref's OpenBIOS. A ref without wsh-pve's pve-qemu "
                         "`wsh/0196`-`0199` and `0263` (MIFIRQ in the sunhme's global status, the sabre's "
                         "interrupt state per INO) is expected to hang after the first link change, so the case "
                         "fails there with no prompt within 60 s."),
    "sun4m-record": ("Each case boots its stored disk on the SS-5 (serial console, 256 MB), logs in and records "
                     "3 s of 8 kHz audio through the CS4231 and the APC's capture DMA (`audiorecord` on Solaris "
                     "and NetBSD, `dd` from `/dev/audio` on SunOS and Red Hat 6.2) while the lab feeds a 400 Hz "
                     "tone into QEMU's input through the D-Bus display; the guest measures the recording itself "
                     "(the tone's length, frequency and level). `-alaw` and `-linear` record in those encodings, "
                     "`-v0` and `-v100` check the codec's input gain by the tone's peak level. "
                     "`sound-redhat62` plays the tone with `cat` and passes when the close returns (the APC's "
                     "zero next pair, wsh-pve's pve-qemu `wsh/0339`). `-ss5bin` boots Sun's ss5.bin from the "
                     "lab image, the others the ref's stock OpenBIOS. A ref without capture records nothing."),
    "sun4m-dbri": ("Each case boots its stored disk under Sun's boot PROM from the lab image (`-ss10prom-ss10`: "
                   "the SS-10 with its DBRI in slot f and the codec in the SpeakerBox, 448 MB; `-ss20prom-ss20`: "
                   "the SS-20 with the codec on the board, a SuperSPARC-50), serial console, and plays the 3 s "
                   "400 Hz tone into a `wav` audiodev (`sound-*`, checked after the power-off) or records 3 s of "
                   "the lab's tone fed through the D-Bus display (`record-*`, measured in the guest). `-line-` "
                   "and `-mic-` record from that input of the CS4215 at `audiorecord -v 0` or `-v 100` (the "
                   "input gain and select); `-mic-unplugged` runs with `-global sun-DBRI.mic-in=off` and expects "
                   "silence from the microphone. Disks installed under OpenBIOS boot with `-r`. The `-openbios-` "
                   "cases of the lab's matrix are left out: they need our OpenBIOS patch 0052 (the DBRI's "
                   "node). A ref without the SS-10's DBRI fails its SS-10 cases (no `/dev/audio`), one without "
                   "DBRI recording records silence, one without `mic-in` fails those cases at QEMU's start."),
    "ss10-bpp": ("Each case boots a stored disk on the SS-10 under Sun's SS-10 PROM (from the lab image, 448 MB, "
                 "serial console), whose device tree has the parallel port (bpp), to the login prompt, logs in "
                 "and powers off: NetBSD 11.1 and Solaris 2.6 (a reconfiguration boot, `-r`). A ref without the "
                 "bpp behind the PROM's node is expected to panic NetBSD in `bppattach`."),
    "plan9": ("Each case boots Plan 9 from Bell Labs, 2nd Edition, on the SS-10 under Sun's SS-10 PROM (from the "
              "lab image, 448 MB, the IOMMU's enable bit on), its kernel by `boot net` from the lab's RARP and "
              "TFTP server, logs in on ttya and runs commands: root from the CD (`-cd-`) or from the kfs disk "
              "the install made (`-disk-`); `-awk-` prints `1+1.5` with awk, whose floating point uses "
              "one-operand FPops with rs1 set (wsh-pve's pve-qemu `wsh/0283`), so a ref without that fix "
              "gets an illegal instruction there. The framebuffer cases of the lab's matrix are left out: "
              "the kernel finds the card by its name in the first 32 bytes of the FCode ROM, which LEMU's "
              "cg3 and cg6 ROMs don't have."),
}
# Cases not run, with the reason in the summary: the idle cases of the LEMU_NEEDS guests
SKIP = {f"{g}-{kind}": reason for g, reason in LEMU_NEEDS.items() for kind in ("idle", "noidle")}

# Left behind by a run but not evidence: the guest disk, QEMU's sockets, the display refresh buffer,
# the frames of the framebuffer video (lab.py removes them once fb.webm is encoded), and the Red Hat
# kernel and ramdisk redhat-old-installer.py takes out of the tree ISO and fpu.py's CD (media, not evidence). The
# recordings (serial.cast, serial.fast.cast, fb.webm, fb.vtt) are evidence and stay.
LEFTOVERS = ("disk.raw", "*.sock", "_refresh.ppm", "_fb_poll.png", "_fb_ocr.png", "_frames", "redhat-kernel",
             "redhat-initrd", "redhat-tftp", "fpu.iso", "fpu-cd", "machine.state")

# A failure of these scenarios that matches gets one more run, its evidence in <case>-retry1/.
# solaris-boot-cd.py: the boot that never reaches the installer's first question. In Solaris 2.6
# (and likely the other 2.x releases) init waits for the installer's rcS with an unguarded check and
# pause(); when rcS's SIGCLD comes in between, init sleeps for good and nothing else runs
# (submodules/SPARC.md, "The CD boot that stops after Configuring devices"). A guest race, about 1 in
# 100 boots in the lab; a second boot of the same CD goes through.
RETRY = {"solaris-boot-cd.py": r"no 'Select a Language"}

# bench-disk.py metrics that aren't benchmark results (they stay in the Status column)
BENCH_META = ("boot_s", "run_s", "run_cpu_pct", "cpus", "mem_mb", "load1_start", "load1_end")


def expected_failure(res, xfail):
    """A case with XFAIL (a regex) passes only when it fails with a status that matches it."""
    first = res["status"].splitlines()[0][:100] if res.get("status") else ""
    if res["code"] != 0 and re.search(xfail, res.get("status", "")):
        return {**res, "code": 0, "status": f"failed as expected ({xfail}): {res['status']}"}
    if res["code"] == 0:
        return {**res, "code": 1, "status": f"expected to fail with {xfail!r}, but passed: {res['status']}"}
    return {**res, "status": f"expected to fail with {xfail!r}, failed otherwise: {first}\n{res['status']}"}


def start_error(out):
    """QEMU's last message (`Property ... not found`) of a case that ended before it had a result, or ""."""
    try:
        with open(os.path.join(out, "qemu.stderr"), encoding="utf-8", errors="replace") as f:
            lines = [line.strip() for line in f if line.strip() and "info: QEMU waiting for connection" not in line]
    except OSError:
        return ""
    return re.sub(r"^\S*qemu-system-\S+: ", "", lines[-1]) if lines else ""


def run_case(name, scenario, disk, iso, variables, a):
    xfail = variables.get("XFAIL")
    variables = {k: val for k, val in variables.items() if k != "XFAIL"}
    out = os.path.join(a.runs, name)
    os.makedirs(out, exist_ok=True)
    if variables.get("DISK2") == "@bench":
        variables = {**variables, "DISK2": a.bench}
        if not os.path.isfile(a.bench):
            res = {"code": 1, "status": f"bench disk {a.bench} doesn't exist (--bench)", "elapsed": 0}
            print(f"=== {name}: {res['status']}", flush=True)
            return res
    cmd = [sys.executable, os.path.join(HERE, "lab.py"), "run", os.path.join(HERE, "scenarios", scenario),
           "--out", out]
    if disk:
        copy = os.path.join(out, "disk.raw")
        subprocess.run(["cp", "--sparse=always", os.path.join(a.disks, disk), copy], check=True)
        cmd += ["--var", f"DISK={copy}"]
    if iso:
        cmd += ["--var", f"ISO={os.path.join(a.iso, iso)}"]
    cmd += [x for k, val in variables.items() for x in ("--var", f"{k}={val}")]
    print(f"=== {name}: {' '.join(cmd)}", flush=True)
    t0, code = time.time(), 3
    try:
        with open(os.path.join(out, "lab.log"), "w", encoding="utf-8") as log:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=a.timeout).returncode
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    except subprocess.TimeoutExpired:
        res = {"code": 1, "status": f"case timed out after {a.timeout}s"}
    except (OSError, ValueError) as e:
        why = start_error(out)
        res = {"code": code or 3, "status": f"no result, QEMU said: {why}" if why else f"no result.json ({e})"}
    finally:
        for pattern in LEFTOVERS:
            for p in glob.glob(os.path.join(out, pattern)):
                shutil.rmtree(p) if os.path.isdir(p) else os.unlink(p)
    res.setdefault("elapsed", round(time.time() - t0, 1))
    if xfail:
        res = expected_failure(res, xfail)
    print(f"=== {name}: {res['status'].splitlines()[0]} ({res['elapsed']}s)", flush=True)
    return res


def run_retrying(name, scenario, disk, iso, variables, a, run=run_case):
    """run_case, and once more as <name>-retry1 when the scenario's failure matches RETRY."""
    res = run(name, scenario, disk, iso, variables, a)
    rx = RETRY.get(scenario)
    if res["code"] == 0 or not rx or not re.search(rx, res["status"]):
        return res
    first = res["status"].splitlines()[0][:80]
    again = run(f"{name}-retry1", scenario, disk, iso, variables, a)
    again["status"] = f"retried after: {first}; " + again["status"]
    again["elapsed"] = round(res["elapsed"] + again["elapsed"], 1)
    return again


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("matrix", choices=sorted(MATRICES))
    p.add_argument("--runs", required=True, help="output directory, one subdirectory per case")
    p.add_argument("--disks", default="/mnt/os/disks", help="installed disk images (read only)")
    p.add_argument("--iso", default="/mnt/os/iso", help="install CDs (read only)")
    p.add_argument("--bench", default="/mnt/os/disks/bench-sol26.raw", help="the bench disk (read only)")
    p.add_argument("--timeout", type=int, default=3600, help="seconds per case")
    a = p.parse_args()
    os.makedirs(a.runs, exist_ok=True)  # an empty matrix (openboot-known) still writes its summary

    rows, failed, skipped, bench = [], 0, 0, {}
    for name, scenario, disk, iso, variables in MATRICES[a.matrix]:
        if name in SKIP:
            print(f"=== {name}: skipped: {SKIP[name]}", flush=True)
            rows.append(f"| {name} | `{scenario}` | skip | 0s | {SKIP[name].replace('|', chr(92) + '|')} |")
            skipped += 1
            continue
        res = run_retrying(name, scenario, disk, iso, variables, a)
        failed += res["code"] != 0
        vs = " ".join(f"{k}={v}" for k, v in variables.items()).replace("|", "\\|")
        status = res["status"].splitlines()[0][:120].replace("|", "\\|")
        metrics = res.get("metrics") or {}
        if scenario == "bench-disk.py":  # the BENCH values go to the comparison table below
            bench[name] = {k: val for k, val in metrics.items() if k not in BENCH_META}
            metrics = {k: val for k, val in metrics.items() if k in BENCH_META}
        if metrics:
            status += " (" + ", ".join(f"{k} {val}" for k, val in metrics.items()) + ")"
        rows.append(f"| {name} | {f'`{scenario}` {vs}'.strip()} | {'pass' if res['code'] == 0 else 'FAIL'} | "
                    f"{res['elapsed']:.0f}s | {status} |")
    ran = len(rows) - skipped
    head = f"### sparc lab: {a.matrix} ({ran - failed}/{ran} passed" + (f", {skipped} skipped)" if skipped else ")")
    table = "\n".join([head, "",
                       "| Case | Scenario | Result | Time | Status |",
                       "| --- | --- | --- | --- | --- |", *rows])
    if any(bench.values()):  # one row per benchmark, one column per case
        names = list(dict.fromkeys(k for m in bench.values() for k in m))
        table += "\n\n| Benchmark | " + " | ".join(bench) + " |\n|" + " --- |" * (len(bench) + 1)
        for k in names:
            table += f"\n| {k} | " + " | ".join(f"{m[k]:g}" if k in m else "" for m in bench.values()) + " |"
    print("\n" + table)
    with open(os.path.join(a.runs, "summary.md"), "w", encoding="utf-8") as f:
        f.write(table + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
