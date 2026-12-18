"""Boot Plan 9 from Bell Labs, 2nd Edition (1995), on a SPARCstation 10 under Sun's PROM, log in on
ttya and run COMMANDS. README.md, "Plan 9".

    lab.py run scenarios/plan9-boot.py --var ISO=/mnt/os/iso/other-os/plan9-2e.iso --out /mnt/runs/p9cd
    lab.py run scenarios/plan9-boot.py --var KERNEL=disk --var DISK=<copy of plan9-2e-ss10.raw> --out ...

The 2nd Edition's SPARC terminals loaded their kernel over the network: the PROM's `boot net` (RARP,
then TFTP) from the lab's boot server (_sparc32.py NETBOOT, netboot.py), so this needs NET=tap
(`docker run --cap-add NET_ADMIN --device /dev/net/tun`). The kernel asks where its root is:
`local` is the CD on SCSI target 6 (9ss10cd, 9660srv built in) or, for a kernel built with kfs, the
kfs partition of the disk on target 3.

  KERNEL    cd: /sparc/9ss10cd from ISO (Joliet name), copied with the bank fix below; disk: the a.out
            in the disk's boot partition (sector 0, where the install puts the kernel it builds);
            or a file                                           (cd with ISO, else disk)
  ROOT      the answer to `root is from`                       (local)
  USER      the user to log in as; the CD has only /usr/tor     (tor)
  COMMANDS  run at the rc prompt                                (see DEFAULTS)
  EXPECT    regex the output must match                         (see DEFAULTS)

Settings the kernel needs (submodules/SPARC.md, "Plan 9"):
- Sun's SS-10 PROM (ss10_v2.25_rom), not OpenBIOS: the kernel reads the ID PROM through the PROM's
  own mapping of the NVRAM (virtual 0xffedc000) and dies on purpose when it isn't machine type 0x72.
- 448 MB: the kernel sizes memory by writing to all eight 64 MB SIMM slots, and QEMU's SS-10 raises a
  Data Access Error for a missing one, where the real machine with ECC turned off (the kernel's first
  write to the EMC) doesn't; with all eight (512 MB) the eighth bank is above what the kernel maps at
  KZERO (7 x 64 MB). So the CD kernel is copied with its sysparam table saying seven banks
  (patch_nbank), and the disk kernel is built with that change.
- IOMMU_BYPASS=1: the kernel leaves the IOMMU off and gives the ESP physical DMA addresses.
"""
import os
import re
import struct
import subprocess

import _sparc32

DEFAULTS = {**_sparc32.DEFAULTS, "MACHINE": "SS-10", "BIOS": "ss10_v2.25_rom", "MEM": "448", "VGA": "none",
            "IOMMU_BYPASS": "1", "KERNEL": "", "ROOT": "local", "USER": "tor",
            # ASCII only: lab.py types Latin-1, Plan 9 reads UTF-8
            "COMMANDS": "cat /dev/user; echo; ls /sparc/bin/kc /sparc/bin/rc; echo PLAN9-''OK",
            "EXPECT": r"/sparc/bin/kc\s+/sparc/bin/rc\s+PLAN9-OK", "TIMEOUT": "900"}

# sysparam[] of the ss10 kernel (sys/src/9/ss10/main.c): {0x72, "SPARCStation 10", ncontext 128,
# ctxalign 0x10000, nbank 8, banksize 64, nfloppy 1}, the name pointer in between
SYSPARAM_SS10 = re.compile(rb"\x00\x00\x00\x72....\x00\x00\x00\x80\x00\x01\x00\x00(\x00\x00\x00\x08)"
                           rb"\x00\x00\x00\x40\x00\x00\x00\x01", re.S)


def patch_nbank(data):
    """The kernel with seven memory banks instead of eight in its SS-10 sysparam entry."""
    hits = list(SYSPARAM_SS10.finditer(data))
    if len(hits) != 1:
        raise SystemExit(f"plan9-boot.py: {len(hits)} SS-10 sysparam entries in the kernel, expected 1")
    i = hits[0].start(1)
    return data[:i] + struct.pack(">I", 7) + data[i + 4:]


def aout_from_disk(disk):
    """The a.out at the start of the disk (the boot partition): header, text, data, symbols and the
    pc/sp tables."""
    with open(disk, "rb") as f:
        head = f.read(32)
        magic, text, data, _bss, syms, _entry, spsz, pcsz = struct.unpack(">8I", head)
        if magic != 0x01030107:
            raise SystemExit(f"plan9-boot.py: no SPARC a.out at the start of {disk} (magic {magic:#x})")
        return head + f.read(text + data + syms + spsz + pcsz)


def kernel(v, out):
    k = v["KERNEL"] or ("cd" if v["ISO"] else "disk")
    if k not in ("cd", "disk"):
        return k
    path = os.path.join(out, f"9ss10{k}")
    if k == "cd":
        data = subprocess.run(["isoinfo", "-J", "-x", "/sparc/9ss10cd", "-i", v["ISO"]],
                              check=True, capture_output=True).stdout
        data = patch_nbank(data)
    else:
        data = aout_from_disk(v["DISK"])
    with open(path, "wb") as f:
        f.write(data)
    return path


def qemu_args(v, out):
    if not v["ISO"]:
        v["NO_CD"] = "1"
    _sparc32.prepare_disk(v, out)
    v["NETBOOT"] = kernel(v, out)
    return _sparc32.qemu_args(v, out)


def run(m, v):
    timeout = int(v["TIMEOUT"])
    m.expect(r"Client IP address", timeout)  # the PROM's `boot net` got its RARP reply
    m.expect(r"Sun Sparcstation SPARCStation 10", 300)
    m.expect(r"root is from \([^)]*\)\[[^]]*\]: $", 300)
    m.snap("root is from")
    m.send(v["ROOT"] + "\n")
    m.expect(r"user\[[^]]*\]: $", 300)
    m.send(v["USER"] + "\n")
    m.expect(r"password: $", 60)
    m.send("\n")  # no authentication server: any password
    m.expect(r"init: starting /bin/rc", 300)
    m.expect(r"term% $", 300)
    m.send(v["COMMANDS"] + "\n")
    m.expect(v["EXPECT"], 300)
    m.expect(r"term% $", 120)
    m.snap("commands")
    if v["ROOT"].startswith("local") and not v["ISO"]:
        m.send("disk/kfscmd sync\n")  # a kfs root: write it out before the power goes
        m.expect(r"term% $", 120)
    m.stop()
