"""The DOS (x86 retro) parts that need no PVE node and no guest: the DOS targets' profiles and media,
the VM options install.py makes for them, the media swapper on the VGA text screen, the tools disk's
partition table and option ROMs (dos_tools.py), and the parsers of the first-megabyte matrix
(dos_mem.py) against output retyped from the measurements. Standard library only:

    cd e2e/sparc && python3 -m unittest -v tests/test_dos.py
"""
import os
import re
import sys
import threading
import time
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import dos_mem  # noqa: E402
import dos_tools  # noqa: E402
import install  # noqa: E402
import targets  # noqa: E402
import targets_dos  # noqa: E402
import vgatext  # noqa: E402

# What qemu-server accepts for an x86 VM, as far as the DOS profile uses it (upstream PVE 9).
PVE_X86_CPUS = {"486", "pentium", "pentium2", "pentium3", "qemu32", "kvm32", "qemu64", "kvm64", "host"}
PVE_NICS = {"e1000", "ne2k_isa", "ne2k_pci", "pcnet", "rtl8139", "virtio", "vmxnet3"}


class Targets(unittest.TestCase):
    def dos(self):
        # the DOS targets (floppies); ReactOS, the CD target in targets_dos.py, has tests/test_reactos.py
        return {n: t for n, t in targets.TARGETS.items()
                if n in targets_dos.TARGETS and targets.MEDIA[t["media"][0]["name"]]["content"] == "floppy"}

    def test_merged_into_the_catalogue(self):
        self.assertEqual(targets.problems(), [])
        self.assertIn("msdos622", targets.automated())
        self.assertIn("freedos14", targets.TARGETS)

    def test_profile(self):
        for name, t in self.dos().items():
            p = t["profile"]
            with self.subTest(target=name):
                self.assertNotIn("arch", p)  # x86_64, the default
                self.assertEqual(p["machine"], "pc")  # i440fx; isapc isn't accepted by qemu-server
                self.assertIn(p["cpu"], PVE_X86_CPUS)
                self.assertLessEqual(int(p["memory"]), 64)  # HIMEM.SYS of DOS 6.22 handles 64 MB
                # no USB tablet (DOS has no USB), except with the retro driver pack, whose WINUSB drives it
                self.assertEqual((p["balloon"], p["tablet"]), (0, 1 if name.endswith(("-modern", "-audio")) else 0))
                # a sound device only with WINAUDIO, recorded by QEMU's wav backend for the check
                self.assertEqual(p.get("audio0"), "device=intel-hda,driver=wav" if name.endswith("-audio") else None)
                self.assertIn(p["net0"], PVE_NICS)
                self.assertNotEqual(p["net0"], "ne2k_isa")  # qemu-server puts it on the PCI bus: no start
                self.assertTrue(p["boot"].startswith("order=floppy0;"))
                self.assertEqual(p["boot"], f"order=floppy0;{t['disk']['bus']}")
                self.assertEqual(t["boot"], t["disk"]["bus"])
                self.assertRegex(t["disk"]["bus"], r"^ide[0-3]$")
                self.assertNotIn("serial0", p)  # the console is the VGA text screen
                self.assertEqual(t["login"]["password"], False)
                self.assertEqual(t["marker"], "C:\\WSHLAB.TXT")

    def test_media(self):
        for name, t in self.dos().items():
            with self.subTest(target=name):
                self.assertEqual(t["media"][0].get("at", "start"), "start")
                for med in t["media"]:
                    m = targets.MEDIA[med["name"]]
                    self.assertEqual(m["content"], "floppy")
                    self.assertIn(m["size"], (737280, 1474560))  # 720 KB (MS-DOS 5.00a) or 1.44 MB
                    self.assertEqual(med["drive"], "floppy0")
        names = [m["name"] for m in targets.TARGETS["msdos622"]["media"]]
        self.assertEqual(names, ["msdos622-disk1.img", "msdos622-disk2.img", "msdos622-disk3.img"])

    def test_other_msdos_versions(self):
        t5, t3, t7 = (targets.TARGETS[n] for n in ("msdos500a", "msdos331", "msdos71"))
        for t in (t5, t3, t7):
            self.assertEqual(t["status"], "automated")
            self.assertEqual(t["firstboot"]["scenario"], "dos-firstboot.py")
            self.assertEqual(t["check"]["scenario"], "dos-boot-disk.py")
            self.assertEqual(t["check"]["vars"]["IDLE_BELOW"], targets_dos.IDLE_BELOW)
        self.assertEqual([m.get("at") for m in t5["media"]],
                         [None, r"MS-DOS 5\.0\s+Disk 2", r"MS-DOS 5\.0\s+Disk 3", "firstboot"])
        self.assertEqual(targets.MEDIA["msdos500a-disk1.img"]["size"], 737280)
        # the CD-ROM drivers: an empty CD drive, the driver floppy at the first boot, D: in the check
        for t in (t5, t3):
            self.assertEqual(t["profile"]["ide2"], "none,media=cdrom")
            self.assertEqual(t["media"][-1], {"name": "freedos14-cdrom.img", "drive": "floppy0", "at": "firstboot"})
            self.assertEqual(t["firstboot"]["vars"]["CD_DRIVERS"], "yes")
            self.assertRegex("  Drives Assigned\nDrive  Driver   Unit\n  D:   CDROM1     0\n",
                             t["check"]["vars"]["EXTRA_CHECK"])
        self.assertNotIn("ide2", targets.TARGETS["msdos622"]["profile"])  # msdos622 and Windows 3.x unchanged
        cd = targets.MEDIA["freedos14-cdrom.img"]
        self.assertEqual(cd["from"]["convert"], "freedos-cdrom")
        self.assertIn(cd["from"]["convert"], targets.FILE_CONVERSIONS)
        self.assertEqual(sorted(cd["from"]["files"]), [f"x86DSK{n:02d}.img" for n in range(1, 7)])
        # MS-DOS 3.31: FAT16 up to 512 MB (FDISK makes a larger partition that 3.31 can't use), no HIMEM, no MEM
        self.assertEqual(t3["disk"]["size"], 0.5)
        self.assertEqual(t3["firstboot"]["vars"]["CONFIG"], "plain")
        self.assertEqual(t3["check"]["vars"]["MEM_COMMAND"], "CHKDSK")
        # MS-DOS 7.1: from its CD on ide2, 4 GiB (FAT32), the setup's config kept, FAT32 and MSCDEX checked
        self.assertEqual(t7["media"], [{"name": "msdos71-cd.iso", "drive": "ide2"}])
        self.assertEqual(targets.MEDIA["msdos71-cd.iso"]["lab_dir"], "floppy")
        self.assertEqual(t7["profile"]["boot"], "order=ide2;ide0")
        self.assertEqual(t7["boot"], "ide0")
        self.assertEqual(t7["disk"]["size"], 4)
        self.assertEqual(t7["firstboot"]["vars"], {"FLAVOUR": "msdos", "KEEP_CONFIG": "yes", "DOSDIR": "C:\\DOS71"})
        self.assertRegex("  Checking FAT32 drive freespace...\n    4,184,740 kilobytes total disk space\n"
                         "MSCDEX is using the following memory:", t7["check"]["vars"]["EXTRA_CHECK"])
        self.assertNotRegex("    1,048,000 kilobytes total disk space\nMSCDEX", t7["check"]["vars"]["EXTRA_CHECK"])

    def test_marker_lines_fit_the_command_line(self):
        # the first boot types the marker as `ECHO line>>C:\WSHLAB.TXT`; DOS's command line takes 127
        # characters (the title is the longest line), and a longer one is cut off as it is typed
        for name, t in targets.TARGETS.items():
            if name in targets_dos.TARGETS and t["profile"].get("ostype") == "other":
                with self.subTest(target=name):
                    self.assertLessEqual(len(f"ECHO title={t['title']}>>C:\\WSHLAB.TXT"), 126)

    def test_vm_params_cd_and_half_gib_disk(self):
        a = types.SimpleNamespace(bridge="vmbr0", storage="local", vmid="130", name=None, target="msdos71")
        t = targets.TARGETS["msdos71"]
        p = install.vm_params(t, a, {"msdos71-cd.iso": "local:iso/msdos71-cd.iso"}, None)
        self.assertEqual(p["ide2"], "local:iso/msdos71-cd.iso,media=cdrom")
        self.assertEqual(p["ide0"], "local:4,format=raw")
        self.assertNotIn("floppy0", p)
        t = targets.TARGETS["msdos331"]
        p = install.vm_params(t, a, {"msdos331-disk1.img": "local:floppy/msdos331-disk1.img"}, None)
        self.assertEqual(p["ide0"], "local:0.5,format=raw")

    def test_vm_params_floppies_read_only(self):
        t = targets.TARGETS["msdos622"]
        vols = {m["name"]: f"local:floppy/{m['name']}" for m in t["media"]}
        a = types.SimpleNamespace(bridge="vmbr0", storage="local", vmid="130", name=None, target="msdos622")
        p = install.vm_params(t, a, vols, None)
        self.assertEqual(p["floppy0"], "local:floppy/msdos622-disk1.img,ro=1")
        self.assertEqual(p["ide0"], "local:1,format=raw")
        self.assertEqual(p["net0"], "ne2k_pci,bridge=vmbr0")
        self.assertEqual(p["boot"], "order=floppy0;ide0")

    def test_description_has_no_password(self):
        a = types.SimpleNamespace(target="msdos622", vmid="130", user=None, ip=None, out="/x", root_password=None,
                                  user_password=None, hostname=None, data_disk=None, bridge="vmbr0", vlan=None,
                                  netmask=None, gateway=None, dns=None, domain=None, disk_size=None)
        job = install.Job.__new__(install.Job)
        job.a, job.target, job.root_password, job.hostname = a, targets.TARGETS["msdos622"], "wshlab", "-"
        job.started = __import__("datetime").datetime(2026, 11, 17)
        job.media = []
        job.net = install.network_choice(job.target, a)
        job.disk = install.disk_choice(job.target, None)
        d = job.description()
        self.assertIn("Login: none", d)
        self.assertNotIn("wshlab", d)
        self.assertIn("Marker: C:\\WSHLAB.TXT", d)
        self.assertIn("Network: none configured in the guest (the NIC is on bridge vmbr0)", d)

    def test_network_none(self):
        base = dict(target="msdos622", bridge="vmbr0", vlan=None, ip=None, netmask=None, gateway=None, dns=None,
                    domain=None)
        t = targets.TARGETS["msdos622"]
        self.assertEqual(install.network_choice(t, types.SimpleNamespace(**{**base, "vlan": 20}))["mode"], "none")
        for opt, val in (("ip", "dhcp"), ("ip", "10.0.0.5"), ("dns", "1.1.1.1")):
            with self.assertRaises(SystemExit) as e:
                install.network_choice(t, types.SimpleNamespace(**{**base, opt: val}))
            self.assertIn("configures no network", str(e.exception))


def text_screen(text):
    lines = text.splitlines()
    buf = b"".join(x.encode("cp437").ljust(80)[:80] for x in lines + [""] * (25 - len(lines)))
    raw = bytes(b for ch in buf for b in (ch, 7))
    info = vgatext.parse_bda(b"\x00" * 0x49 + b"\x03" + b"\x50\x00" + b"\x00" * 0x38 + b"\x18" + bytes(0x7B))
    return vgatext.Screen(info, raw, True, 0xB8000)


class FakeVga:
    """What MediaSwapper uses of a DOS VM: vga_screen() and change_medium(); no serial console."""
    ser = None

    def __init__(self):
        self.screen, self.changes = text_screen(""), []

    def vga_screen(self):
        return self.screen

    def change_medium(self, drive, volume):
        self.changes.append((drive, volume))


class VgaSwapper(unittest.TestCase):
    def test_prompts_on_the_screen(self):
        c = FakeVga()
        s = install.MediaSwapper(c, [(r"Setup Disk #2", "floppy0", "local:floppy/d2.img,ro=1"),
                                     (r"Setup Disk #3", "floppy0", "local:floppy/d3.img,ro=1")])
        self.assertEqual(s.screen, "vga")
        c.screen = text_screen("Please insert the following disk in drive A:\n\n   Setup Disk #2")
        time.sleep(1.2)
        self.assertEqual(c.changes, [("floppy0", "local:floppy/d2.img,ro=1")])  # once, though still shown
        c.screen = text_screen("copying ... 58%")
        time.sleep(0.8)
        c.screen = text_screen("Please insert the following disk in drive A:\n\n   Setup Disk #3")
        s.thread.join(5)
        s.stop.set()
        self.assertEqual([v for _, v in c.changes], ["local:floppy/d2.img,ro=1", "local:floppy/d3.img,ro=1"])

    def test_same_prompt_twice_needs_it_gone_in_between(self):
        c = FakeVga()
        s = install.MediaSwapper(c, [(r"Insert diskette", "floppy0", "a"), (r"Insert diskette", "floppy0", "b")])
        c.screen = text_screen("Insert diskette #2")
        time.sleep(1.2)
        self.assertEqual(len(c.changes), 1)
        c.screen = text_screen("reading")
        time.sleep(0.8)
        c.screen = text_screen("Insert diskette containing file A:\\FREEDOS.024")
        s.thread.join(5)
        s.stop.set()
        self.assertEqual([v for _, v in c.changes], ["a", "b"])

    def test_serial_machines_keep_the_serial_swapper(self):
        m = types.SimpleNamespace(ser=object(), serial_cursor=lambda: 0, vga_screen=lambda: None,
                                  serial_wait=lambda *a, **k: {"matched": False, "cursor": 0})
        s = install.MediaSwapper(m, [])
        s.stop.set()
        self.assertEqual(s.screen, "serial")


class Tools(unittest.TestCase):
    def test_option_rom(self):
        for kb in (4, 32, 100):
            rom = dos_tools.option_rom(kb)
            self.assertEqual(len(rom), kb * 1024)
            self.assertEqual(rom[:4], b"\x55\xaa" + bytes([kb * 2]) + b"\xcb")
            self.assertEqual(sum(rom) & 0xFF, 0)
            self.assertEqual(dos_tools.rom_info(rom), {"bytes": kb * 1024, "signature": True,
                                                       "declared": kb * 1024, "checksum_ok": True})
        self.assertRaises(ValueError, dos_tools.option_rom, 128)

    def test_the_owners_line_writes_no_rom(self):
        rom = dos_tools.owner_rom()
        self.assertEqual(len(rom), 102403)
        self.assertEqual(rom[:8], bytes.fromhex("55c2aac388c38b6e"))
        self.assertFalse(dos_tools.rom_info(rom)["signature"])
        # the bytes it meant: valid, 200 blocks, the 0x6E fixes the checksum
        meant = b"\x55\xaa\xc8\xcb\x6e" + bytes(100 * 1024 - 5)
        self.assertEqual(dos_tools.rom_info(meant)["checksum_ok"], True)

    def test_mbr(self):
        total = 32 * 1024 * 1024 // 512
        total -= total % (16 * 63)
        mbr, n = dos_tools.mbr(total)
        self.assertEqual(len(mbr), 512)
        self.assertEqual(mbr[510:], b"\x55\xaa")
        e = mbr[446:462]
        self.assertEqual((e[0], e[4]), (0x80, 0x06))
        self.assertEqual(int.from_bytes(e[8:12], "little"), 63)
        self.assertEqual(int.from_bytes(e[12:16], "little"), n)
        self.assertEqual(e[1:4], bytes([1, 1, 0]))  # CHS 0/1/1: head 1, sector 1

    def test_assembler(self):
        code, labels = dos_tools.assemble(["top", b"\x90", ("rel8", 0xEB, "top"), ("rel16", 0xE8, "end"),
                                           ("imm16", b"\xba", lambda lb: lb["end"]), ("dd",), "end"])
        self.assertEqual(code, bytes.fromhex("90 ebfd e80700 ba0d01 00000000"))
        self.assertEqual(labels, {"top": 0x100, "end": 0x10D})
        self.assertRaises(ValueError, dos_tools.assemble, ["a", b"\x90" * 200, ("rel8", 0xEB, "a")])

    def test_idle_tsr(self):
        com = dos_tools.idle_tsr()
        self.assertEqual(com[:3], b"\xe9\x1e\x00")  # jmp to the installer at 0x121
        # INT 28h: sti, hlt, jmp far [cs:old28]; INT 2Fh 1680h: sti, hlt, AL=0, iret
        self.assertEqual(com[3:8], b"\xfb\xf4\x2e\xff\x2e")
        self.assertEqual(com[0x0A:0x14], bytes.fromhex("3d8016 7505 fb f4 30c0 cf"))
        self.assertIn(bytes.fromhex("ba1300 b80031 cd21"), com)  # TSR with 19 paragraphs (to 0x121)
        self.assertIn(bytes.fromhex("b82825 cd21"), com)
        self.assertIn(bytes.fromhex("b82f25 cd21"), com)
        self.assertTrue(com.endswith(b"\r\n$"))
        self.assertLess(len(com), 256)

    def test_busy(self):
        busy, busyk = dos_tools.busy_com(), dos_tools.busy_com(poll=True)
        self.assertEqual(len(busyk), len(busy) + 4)
        self.assertNotIn(b"\xcd\x16", busy)
        self.assertIn(bytes.fromhex("b401 cd16 83c601 83d700"), busyk)  # INT 16h AH=01h each iteration
        self.assertIn(bytes.fromhex("83c35b"), busy)  # 91 ticks: five seconds
        self.assertNotIn(b"\xf4", busy + busyk)  # never halts
        self.assertEqual(sorted(dos_tools.COMS), ["busy", "busyk", "emschk", "sndchk", "vgaar", "vgartrc", "wshidle"])

    def test_iso_names(self):
        """The tools are found on the CD with long names and on the one with 8.3 names, where an exact
        name wins over a shortened one."""
        self.assertEqual([dos_tools.short_name(n) for n in ("himemx338", "ctmouse.exe", "readme.html")],
                         ["HIMEMX33", "CTMOUSE.EXE", "README.HTM"])

        def iso(tree):
            i = dos_tools.Iso.__new__(dos_tools.Iso)
            i.root, i.listdir = tree, lambda d: [{"name": k, "node": v} | (v if isinstance(v, dict) else {})
                                                 for k, v in d.get("sub", {}).items()]
            return i

        def folder(**sub):
            return {"sub": sub}

        long = iso(folder(CUTEMOUSE=folder(BIN={"sub": {"CTMOUSE.EXE": "long"}})))
        short = iso(folder(CUTEMOUS=folder(BIN={"sub": {"CTMOUSE.EXE": "short"}})))
        both = iso(folder(CUTEMOUS=folder(), CUTEMOUSE=folder(BIN={"sub": {"CTMOUSE.EXE": "exact"}})))
        for i, want in ((long, "long"), (short, "short"), (both, "exact")):
            self.assertEqual(i.find("cutemouse/bin/ctmouse.exe")["node"], want)
        self.assertRaises(FileNotFoundError, short.find, "cutemouse/bin/nothere.exe")

    def test_tool_list(self):
        self.assertIn("UMASCAN.COM", dos_tools.TOOLS)
        for name in dos_tools.TOOLS:
            base, ext = name.split(".")
            self.assertTrue(len(base) <= 8 and len(ext) <= 3 and name == name.upper())


class Idle(unittest.TestCase):
    """The idle driver: what the first boot writes, DEBUG's typing, and the check's bound."""

    @classmethod
    def setUpClass(cls):
        import lab

        sys.path.insert(0, os.path.join(HERE, "scenarios"))
        cls.fb = lab.load_scenario(os.path.join(HERE, "scenarios", "dos-firstboot.py"))
        import _dos

        cls.dos = _dos

    def test_firstboot_loads_wshidle_by_default(self):
        v = dict(self.fb.DEFAULTS)
        self.assertEqual(v["IDLE"], "wshidle")
        self.assertEqual(self.fb.autoexec(v)[-1], "C:\\DOS\\WSHIDLE.COM")
        self.assertNotIn("DEVICE=C:\\DOS\\POWER.EXE", self.fb.config(v))
        v["KEYBOARD"] = "no"  # KEYB first, the TSR last
        self.assertEqual(self.fb.autoexec(v)[-2:], ["KEYB NO,,C:\\DOS\\KEYBOARD.SYS", "C:\\DOS\\WSHIDLE.COM"])

    def test_firstboot_power_or_none(self):
        v = {**self.fb.DEFAULTS, "IDLE": "power"}
        self.assertEqual(self.fb.config(v)[-1], "DEVICE=C:\\DOS\\POWER.EXE")
        self.assertNotIn("C:\\DOS\\WSHIDLE.COM", self.fb.autoexec(v))
        v["IDLE"] = "none"
        self.assertNotIn("C:\\DOS\\WSHIDLE.COM", self.fb.autoexec(v))
        self.assertEqual(self.fb.config(v), ["DEVICE=C:\\DOS\\HIMEM.SYS", "DOS=HIGH", "FILES=30", "BUFFERS=20"])

    def test_firstboot_other_versions(self):
        # MS-DOS 3.31: no HIMEM.SYS; MS-DOS 7.1: its files in C:\DOS71
        v = {**self.fb.DEFAULTS, "CONFIG": "plain"}
        self.assertEqual(self.fb.config(v), ["FILES=30", "BUFFERS=20"])
        v = {**self.fb.DEFAULTS, "DOSDIR": "C:\\DOS71", "KEYBOARD": "no"}
        self.assertEqual(self.fb.config(v)[0], "DEVICE=C:\\DOS71\\HIMEM.SYS")
        self.assertEqual(self.fb.autoexec(v)[2:], ["PATH C:\\DOS71", "SET TEMP=C:\\DOS71",
                                                   "KEYB NO,,C:\\DOS71\\KEYBOARD.SYS", "C:\\DOS71\\WSHIDLE.COM"])

    def test_debug_write(self):
        typed = []
        replies = {"W": "Writing 0008E bytes", "DIR C:\\DOS\\WSHIDLE.COM": "WSHIDLE  COM       142 11-20-26  1:40a"}

        def run(m, command, timeout=120, prompt=self.dos.PROMPT):
            typed.append((command, prompt))
            return replies.get(command, "")

        orig, self.dos.run = self.dos.run, run
        try:
            self.dos.debug_write(None, "C:\\DOS\\WSHIDLE.COM", dos_tools.idle_tsr())
        finally:
            self.dos.run = orig
        cmds = [c for c, _ in typed]
        self.assertEqual(cmds[0], "DEBUG")
        es = [c for c in cmds if c.startswith("E ")]
        self.assertEqual(len(es), 9)  # 142 bytes, 16 per line
        self.assertEqual(es[0], "E 0100 E9 1E 00 FB F4 2E FF 2E 19 01 3D 80 16 75 05 FB")
        self.assertTrue(all(len(c) < 100 for c in es))  # one line each
        self.assertEqual(cmds[-6:], ["RCX", "8E", "N C:\\DOS\\WSHIDLE.COM", "W", "Q", "DIR C:\\DOS\\WSHIDLE.COM"])
        self.assertEqual(dict(typed)["RCX"], r"^:$")
        self.assertEqual(dict(typed)["Q"], self.dos.PROMPT)
        written = bytes(int(x, 16) for c in es for x in c.split()[2:])
        self.assertEqual(written, dos_tools.idle_tsr())

        replies["W"] = "Writing 00000 bytes"
        self.dos.run = run
        try:
            self.assertRaises(AssertionError, self.dos.debug_write, None, "C:\\X.COM", dos_tools.idle_tsr())
        finally:
            self.dos.run = orig

    def test_checks_idle(self):
        for name, t in targets_dos.TARGETS.items():
            with self.subTest(target=name):
                if name.endswith("-audio"):  # WINAUDIO polls its core: the host CPU use is recorded only
                    self.assertEqual((t["check"]["vars"]["IDLE_BELOW"], t["check"]["vars"]["WIN_IDLE_BELOW"]), ("", ""))
                    continue
                self.assertLess(float(t["check"]["vars"]["IDLE_BELOW"]), 50)


SEABIOS_LOG ="""SeaBIOS (version rel-1.17.0-0-gb52ca86e094d-prebuilt.qemu.org)
Running option rom at c000:0003
Running option rom at ca00:0003
Searching bootorder for: /rom@genroms/kvmvapic.bin
Running option rom at cb00:0003
Space available for UMB: cd800-e9000, f4e20-f51d0
"""

# MEM /D of MS-DOS 6.22 with EMM386 NOEMS and DOS=HIGH,UMB, retyped (the parts the parser reads)
MEM_D = """Upper Memory Detail:

  Segment  Region       Total        Name         Type
  -------  ------  ----------------  -----------  --------
   0CE00       1      5,232    (5K)  IO           System Data
   0CF4A       1    101,216   (99K)  MSDOS        -- Free --

Memory Summary:

  Type of Memory       Total   =    Used    +    Free
  ----------------  ----------   ----------   ----------
  Conventional         654,336       22,000      632,336
  Upper                106,448        5,232      101,216
  Reserved                   0            0            0
  Extended (XMS)    32,366,592    2,162,688   30,203,904

  Largest executable program size        632,240   (617K)
  Largest free upper memory block        101,216    (99K)
  MS-DOS is resident in the high memory area.
"""

EMM386 = """  Available expanded memory  . . . . . . . .   256 KB
  Page frame segment . . . . . . . . . . . . D000 H
EMM386 Active.
"""


def umascan(c, d, e):
    return "\n".join([
        "│    F000 RRRRRRRR RRRRRRRR RRRRRRRR RRRRRRRR                                  │",
        f"│    E000 {e[:8]} {e[8:16]} {e[16:24]} {e[24:]}        RRRR  ROM                 │",
        f"│    D000 {d[:8]} {d[8:16]} {d[16:24]} {d[24:]}        ++++  RAM                 │",
        f"│    C000 {c[:8]} {c[8:16]} {c[16:24]} {c[24:]}        VVVV  Video Buffer        │",
        "│    B000 VVVVVVVV VVVVVVVV VVVVVVVV VVVVVVVV        EEEE  EMS Page Frame      │"])


class Matrix(unittest.TestCase):
    def test_seabios(self):
        sb = dos_mem.parse_seabios("SeaBIOS (version x)\nRunning option rom at c000:0003\n" + SEABIOS_LOG)
        self.assertEqual(sb["roms"], ["C0000", "CA000", "CB000"])  # the last boot only
        self.assertEqual((sb["umb_gap"], sb["gap_kb"]), ("cd800-e9000", 110))
        self.assertEqual(sb["genroms"], ["kvmvapic.bin"])

    def test_seabios_two_boots(self):
        boot = ("Scan for VGA option rom\nRunning option rom at c000:0003\nSeaBIOS (version x)\n"
                "Scan for option roms\nRunning option rom at {nic}:0003\n"
                "Space available for UMB: {gap}, f4e20-f51d0\n")
        sb = dos_mem.parse_seabios(boot.format(nic="ca00", gap="cd800-e9000")
                                   + boot.format(nic="cb00", gap="ce800-e9000"))
        self.assertEqual(sb["roms"], ["C0000", "CB000"])  # the banner after the VGA ROM doesn't cut it off
        self.assertEqual(sb["umb_gap"], "ce800-e9000")

    def test_gap_to_emm386_range(self):
        self.assertEqual(dos_mem.gap_range("cd800-e9000"), ("CE00", "E8FF"))
        self.assertEqual(dos_mem.config_lines("emm-noems-gap", "cd800-e9000")[1],
                         "DEVICE=C:\\DOS\\EMM386.EXE NOEMS I=CE00-E8FF")
        self.assertEqual(dos_mem.config_lines("emm-noems-e", "cd800-e9000")[1],
                         "DEVICE=C:\\DOS\\EMM386.EXE NOEMS I=CE00-EFFF")
        self.assertRaises(ValueError, dos_mem.config_lines, "emm-ram-gap", "")

    def test_mem(self):
        m = dos_mem.parse_mem(MEM_D)
        self.assertEqual((m["conv_free"], m["largest_exe"], m["largest_umb"]), (632336, 632240, 101216))
        self.assertEqual((m["upper_total"], m["upper_used"], m["upper_free"]), (106448, 5232, 101216))
        self.assertEqual(m["umb_free_blocks"], [("0CF4A", 101216)])
        self.assertEqual(m["umb_blocks"][0], ("0CE00", 5232, "IO", "System Data"))
        self.assertTrue(m["high"])

    def test_emm386(self):
        e = dos_mem.parse_emm386(EMM386)
        self.assertEqual((e["active"], e["page_frame"], e["ems_kb"]), (True, "D000", 256))
        self.assertIsNone(dos_mem.parse_emm386("Expanded memory services unavailable.\nEMM386 Active.")["page_frame"])

    def test_umascan(self):
        c = "R" * 22 + "+" * 6 + " " * 4
        u = dos_mem.parse_umascan(umascan(c, " " * 32, " " * 16 + "+" * 16))
        self.assertEqual([(r["kind"], r["start"], r["kb"]) for r in u["runs"]],
                         [("R", "C0000", 44), ("+", "CB000", 12), (".", "CE000", 104), ("+", "E8000", 32)])
        self.assertEqual((u["largest_unused_kb"], u["largest_ram_kb"]), (104, 32))


def attr_screen(rows):
    """A text screen from (text, attribute) runs per row: [[("text", 0x17), ...], ...]."""
    cells = []
    for runs in rows + [[]] * (25 - len(rows)):
        row = [(ch, a) for text, a in runs for ch in text.encode("cp437")]
        row += [(0x20, 0x17)] * (80 - len(row))
        cells += row[:80]
    raw = bytes(b for ch, a in cells for b in (ch, a))
    info = vgatext.parse_bda(b"\x00" * 0x49 + b"\x03" + b"\x50\x00" + b"\x00" * 0x38 + b"\x18" + bytes(0x7B))
    return vgatext.Screen(info, raw, True, 0xB8000)


class OtherVersions(unittest.TestCase):
    """What MS-DOS 5.00a, 3.31 and 7.1 need of the DOS helpers: SETUP's menu bar, DOS 3.x's prompt and
    date/time questions, and the MS-DOS 7.1 setup's dialogue table."""

    @classmethod
    def setUpClass(cls):
        import lab

        sys.path.insert(0, os.path.join(HERE, "scenarios"))
        import _dos

        cls.dos = _dos
        cls.dos71 = lab.load_scenario(os.path.join(HERE, "scenarios", "dos71-install.py"))

    def test_menu_bar(self):
        # MS-DOS 5's SETUP: the bar (0x70) and the key help on the last row share their colours
        rows = [[("Microsoft(R) MS-DOS(R) Version 5.00", 0x17)]] + [[]] * 11
        rows += [[("  | Install to   : C:\\DOS |", 0x17)], [("  | Run Shell on startup : YES |", 0x17)], [],
                 [("  |", 0x17), (" The listed options are correct. ", 0x70), ("|", 0x17)]]
        rows += [[]] * (24 - len(rows)) + [[("ENTER=Continue  F1=Help  F3=Exit", 0x70)]]
        self.assertEqual(self.dos.selected(attr_screen(rows)), "The listed options are correct.")
        self.assertIsNone(self.dos.selected(text_screen("C:\\>")))

    def test_prompts(self):
        rx = re.compile(self.dos.PROMPT)
        for line in ("C:\\>", "A:\\>", "C:\\DOS>", "A>", "C>"):
            self.assertRegex(line, rx)
        for line in ("Press any key when ready . . .", "C:\\>DIR", "Enter choice: [1]"):
            self.assertNotRegex(line, rx)
        dt = re.compile(self.dos.DATE_TIME)
        self.assertRegex("Enter new date (mm-dd-yy):", dt)
        self.assertRegex("Enter new time:", dt)
        self.assertNotRegex("Current date is Sat 11-28-2026", dt)

    def test_dos71_dialogues(self):
        names = [d[0] for d in self.dos71.DIALOGUES]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(names[-1], "reboot")
        self.assertIn("eject", self.dos71.DIALOGUES[-1][2])
        for name, rx, keys in self.dos71.DIALOGUES:
            re.compile(rx)
            for k in keys:
                with self.subTest(dialogue=name, key=k):
                    self.assertRegex(k, r"^(ret|tab|1|eject|alt-[a-z])$")
        # the batch file's own line behind later dialogues is not the partition check dialogue
        first = next((n for n, rx, _ in self.dos71.DIALOGUES
                      if re.search(rx, "   Setup will now check the partitions on your hard drives.")), None)
        self.assertNotEqual(first, "check partitions")

    def test_cdrom_config(self):
        fb = __import__("lab").load_scenario(os.path.join(HERE, "scenarios", "dos-firstboot.py"))
        v = {**fb.DEFAULTS, "CD_DRIVERS": "yes"}
        self.assertEqual(fb.config(v)[-1], "DEVICE=C:\\DOS\\UDVD2.SYS /D:CDROM1")
        self.assertEqual(fb.autoexec(v)[-2:], ["C:\\DOS\\SHSUCDX /D:CDROM1", "C:\\DOS\\WSHIDLE.COM"])
        self.assertEqual(fb.cd_files(v), ["UDVD2.SYS", "SHSUCDX.COM"])
        # MS-DOS 3.31: HimemX first, UDVD2 needs XMS
        v["CONFIG"] = "plain"
        self.assertEqual(fb.config(v), ["FILES=30", "BUFFERS=20", "DEVICE=C:\\DOS\\HIMEMX.EXE",
                                        "DEVICE=C:\\DOS\\UDVD2.SYS /D:CDROM1"])
        self.assertEqual(fb.cd_files(v), ["UDVD2.SYS", "SHSUCDX.COM", "HIMEMX.EXE"])
        self.assertNotIn("UDVD2", " ".join(fb.config(fb.DEFAULTS)))


class CdromFloppy(unittest.TestCase):
    """answer_media's FAT12 floppy (written and read back), the SLICER archive search, and the CD-ROM
    driver floppy's refusal of anything but FreeDOS's files, without FreeDOS's disks."""

    def setUp(self):
        import answer_media

        self.am = answer_media

    def test_fat12_round_trip(self):
        files = {"A.TXT": b"hello\r\n", "BIG.BIN": bytes(range(256)) * 9, "EMPTY": b""}
        img = self.am.fat12_image(files)
        self.assertEqual(len(img), 1474560)
        self.assertEqual(img, self.am.fat12_image(files))  # the same bytes every time
        self.assertEqual(img[510:512], b"\x55\xaa")
        self.assertEqual(self.am.fat12_files(img), files)
        self.assertRaises(ValueError, self.am.fat12_image, {"lower.txt": b"x"})
        self.assertRaises(ValueError, self.am.fat12_image, {"HUGE.BIN": bytes(1474560)})

    def test_slicer_members(self):
        import gzip
        body = b"MZ" + bytes(range(200)) * 30
        member = b"\x00\x05UDVD2.SYS\x00" + gzip.compress(body)
        readme = b"README.TXT\x00" + gzip.compress(b"one") + b"README.TXT\x00" + gzip.compress(b"two")
        # split across two parts, each with its header (01 00, length 8)
        blob = member + readme
        parts = [b"\x01\x00\x08\x00\x00\x00\x00\x00" + blob[:500], b"\x01\x00\x08\x00\x00\x00\x01\x00" + blob[500:]]
        found = self.am.slicer_members(parts, ["UDVD2.SYS", "README.TXT", "MISSING.COM"])
        self.assertEqual(found["UDVD2.SYS"], [body])
        self.assertEqual(found["README.TXT"], [b"one", b"two"])
        self.assertEqual(found["MISSING.COM"], [])

    def test_freedos_cdrom_checks_the_files(self):
        disk = self.am.fat12_image({"FREEDOS.SAF": b"\x01\x00\x08\x00\x00\x00\x00\x00nothing here"})
        with self.assertRaises(ValueError) as e:
            self.am.freedos_cdrom({"x86DSK01.img": disk})
        self.assertIn("isn't in the FreeDOS archive", str(e.exception))
        self.assertIn("UDVD2.SYS", self.am.FREEDOS_CDROM_FILES)
        self.assertNotIn("\n\n\n", self.am.FREEDOS_CDROM_README)


class MsDos4(unittest.TestCase):
    """msdos4.py without Microsoft's source: the repair of the UTF-8-damaged files on lines like theirs,
    CRLF, the build disk's partition table, the bootable floppy, and the msdos400 target."""

    def setUp(self):
        import answer_media
        import msdos4

        self.am, self.m4 = answer_media, msdos4

    def test_comment_start(self):
        self.assertEqual(self.m4._comment_start("\tDB 'a;b' ; c"), 10)
        self.assertEqual(self.m4._comment_start("X DB \"'\",';' ;AN000;"), 13)
        self.assertIsNone(self.m4._comment_start("\tMOV AX,BX"))

    def test_repair_frames_and_comments(self):
        L = "�"
        lines = ["PANEL36 LABEL BYTE ;AN000;",
                 f"\tDB   '{L}{L}{L}{L}Ŀ';AN000;",
                 f"\tDB   '{L}   {L}';AN000;",
                 f"\tDB   '{L}{L}{L}{L}Ĵ';AN000;",
                 f"\tDB   '{L}{L}{L}{L}{L}';AN000;",
                 f";\t{L}{L}{L}Ŀ a frame in a comment"]
        rules = [r for r in self.m4.REPAIRS if r[0] == "SELECT/USA.INF"][:4]
        saved = self.m4.REPAIRS
        try:
            self.m4.REPAIRS = [(n, p, f, c) for (n, p, f, _), c in zip(rules, (1, 1, 1, 1))]
            out = self.m4.repair("SELECT/USA.INF", "\n".join(lines).encode("utf-8")).split(b"\n")
        finally:
            self.m4.REPAIRS = saved
        self.assertEqual(out[1], b"\tDB   '\xda\xc4\xc4\xc4\xc4\xbf';AN000;")
        self.assertEqual(out[2], b"\tDB   '\xb3   \xb3';AN000;")
        self.assertEqual(out[3], b"\tDB   '\xc3\xc4\xc4\xc4\xc4\xb4';AN000;")
        self.assertEqual(out[4], b"\tDB   '\xc0\xc4\xc4\xc4\xd9';AN000;")
        # a lost byte in a comment: "?"; a character that did decode: its bytes again (C4 BF)
        self.assertEqual(out[5], b";\t???\xc4\xbf a frame in a comment")
        # a lost byte in code that no rule covers is an error, and so is a rule that doesn't match
        self.assertRaises(ValueError, self.m4.repair, "SELECT/X.ASM", f"\tDB '{L}'".encode("utf-8"))
        self.assertRaises(ValueError, self.m4.repair, "SELECT/SCROLL.ASM", b"; nothing here")

    def test_make_steps_and_cpy(self):
        tree = {"src/MAKEFILE": b"make\t=nmake\r\n\r\nall:\r\n\tcd messages\r\n\t$(make)\r\n\tcd ..\\cmd\r\n"
                                b"\t$(make)\r\n        cd ..\\select\r\n        $(make)\r\n\tcd ..\r\n",
                "src/MESSAGES/MAKEFILE": b"all: usa-ms.idx\r\n\r\nusa-ms.idx: usa-ms.msg\r\n",
                "src/CMD/MAKEFILE": b"all:\r\n\tcd command\r\n\t$(make)\r\n\tcd ..\\fdisk\r\n\t$(make)\r\n\tcd ..\r\n",
                "src/CMD/COMMAND/MAKEFILE": b"all: command.com\r\n",
                "src/CMD/FDISK/MAKEFILE": b"all: fdisk.exe\r\n\r\nfdisk.ctl: fdisk.skl \\\r\n\tmakefile\r\n",
                # a rule with a nested make among other commands is run as it is
                "src/SELECT/MAKEFILE": b"all: select.exe\r\n\r\nx.obj:\r\n\tcd ..\\cmd\\fdisk\r\n\t$(make) b.obj\r\n",
                "src/CPY.BAT": b"echo off\r\ncopy .\\bios\\io.sys %1\r\ncopy .\\cmd\\fdisk\\fdisk.exe %1\r\n"}
        self.assertEqual(self.m4.make_steps(tree), ["MESSAGES", "CMD/COMMAND", "CMD/FDISK", "SELECT"])
        bat = self.m4.build_bat(tree, "C", r"A:\FREEDOS\BIN")
        self.assertEqual(self.m4.message_targets(tree, "CMD/FDISK"), ["fdisk.ctl"])  # made from a .skl
        self.assertEqual(self.m4.message_targets(tree, "CMD/COMMAND"), [])
        # the message includes first, then the directory's commands, both through batch files
        self.assertIn("CD \\SRC\\CMD\\FDISK\nIF EXIST fdisk.ctl GOTO MSG2_0\n"
                      "ECHO @ECHO ON>C:\\STEP.BAT\nNMAKE -n fdisk.ctl >>C:\\STEP.BAT\n"
                      "IF ERRORLEVEL 1 GOTO MSG2_0\nCALL C:\\STEP.BAT\n:MSG2_0\nCD \\SRC\\CMD\\FDISK\n"
                      "ECHO @ECHO ON>C:\\STEP.BAT\nNMAKE -n >>C:\\STEP.BAT\n", bat)
        self.assertIn("PROMPT $P$G\n", bat)  # the directory in front of each echoed command
        self.assertLess(bat.index("CD \\SRC\nIF NOT EXIST BIOS\\IO.SYS"), bat.index("CALL CPY.BAT C:\\OUT"))
        self.assertEqual(self.m4.cpy_files(tree), ["IO.SYS", "FDISK.EXE"])

    def test_culprit_and_errors(self):
        log = ("C:\\SRC\\DOS>masm -Mx -t  -I. -I..\\inc -I. fcb.asm,fcb.obj;\r\n ok\r\n"
               "C:\\SRC\\DOS>masm -Mx -t  -I. -I..\\inc -I. mknode.asm,mknode.obj;\r\n"
               "End of file encountered on input file\r\n")
        self.assertEqual(self.m4.culprit(log), "SRC/DOS/mknode.obj")
        self.assertRegex(log, self.m4.BUILD_ERRORS)
        cl = "C:\\SRC\\CMD\\FC>cl -c -AS -Os -Zp  -I. -I..\\..\\h -Fofc.obj fc.c\r\n"
        self.assertEqual(self.m4.culprit(cl), "SRC/CMD/FC/fc.obj")
        self.assertIsNone(self.m4.culprit("C:\\SRC>link @msdos.lnk\r\n"))
        # `NMAKE -n` on a directory it can't list is expected, a real NMAKE failure is not
        self.assertNotRegex("NMAKE : fatal error U1073: don't know how to make 'x.cla'", self.m4.BUILD_ERRORS)
        self.assertRegex("NMAKE : fatal error U1077: 'MASM' : return code 255", self.m4.BUILD_ERRORS)

    def test_target(self):
        t = targets.TARGETS["msdos400"]
        self.assertEqual(t["status"], "automated")
        self.assertEqual(t["install"]["scenario"], "dos4-install.py")
        self.assertEqual(t["disk"]["size"], 1)  # DOS 4.00's FAT16 takes the whole 1 GiB
        self.assertEqual(t["firstboot"]["vars"]["CONFIG"], "plain")  # no HIMEM.SYS in DOS 4.00
        self.assertEqual(t["media"][0], {"name": "msdos400-disk1.img", "drive": "floppy0"})
        med = targets.MEDIA["msdos400-disk1.img"]
        self.assertEqual(med["from"]["convert"], "msdos400-build")
        self.assertIn(med["from"]["convert"], targets.FILE_CONVERSIONS)
        files = med["from"]["files"]
        self.assertEqual(files[self.m4.SOURCE["name"]], (self.m4.SOURCE["size"], self.m4.SOURCE["sha256"]))
        self.assertEqual(sorted(files), sorted([self.m4.SOURCE["name"]] + self.m4.FREEDOS_IMAGES))
        self.assertEqual(files["x86BOOT.img"][1], targets.MEDIA["freedos14-boot.img"]["sha256"])

    def test_boot_sector(self):
        sector = b"\xeb\x3c\x90MSDOS4.0" + bytes(499) + b"\x55\xaa"
        self.assertEqual(self.m4.boot_sector(bytes(0x7C00) + sector), sector)  # EXE2BIN's ORG 7C00h image
        self.assertRaises(ValueError, self.m4.boot_sector, sector)

    def test_crlf(self):
        self.assertEqual(self.m4.crlf(b"a\nb\r\nc\n"), b"a\r\nb\r\nc\r\n")

    def test_mbr(self):
        import struct
        mbr = self.m4.mbr(128 * 2048)
        self.assertEqual(len(mbr), 512)
        self.assertEqual(mbr[510:], b"\x55\xaa")
        self.assertEqual((mbr[446], mbr[450]), (0x80, 0x06))  # active, FAT16
        self.assertEqual(struct.unpack_from("<II", mbr, 454), (63, 260 * 16 * 63 - 63))  # whole cylinders
        self.assertEqual(mbr[451:454], bytes([15, (259 >> 2 & 0xC0) | 63, 259 & 0xFF]))  # ends at 259/15/63

    def test_floppy(self):
        boot = bytearray(512)
        boot[0:3], boot[3:11], boot[62:64], boot[510:] = b"\xeb\x3c\x90", b"MSDOS4.0", b"\xfa\x33", b"\x55\xaa"
        bins = {"IO.SYS": b"io" * 3000, "MSDOS.SYS": b"dos" * 3000, "COMMAND.COM": b"c" * 100, "FDISK.EXE": b"f"}
        img = self.m4.floppy(bins, bytes(boot), b"MIT License\n")
        self.assertEqual(img, self.m4.floppy(bins, bytes(boot), b"MIT License\n"))
        self.assertEqual(img[3:11], b"MSDOS4.0")  # the boot sector's OEM name and code are kept
        self.assertEqual(img[62:64], b"\xfa\x33")
        self.assertEqual(img[19:21], (2880).to_bytes(2, "little"))  # its BPB is the 1.44 MB disk's
        root = 512 * 19
        self.assertEqual(img[root:root + 11], b"IO      SYS")  # first, then MSDOS.SYS (the boot sector wants that)
        self.assertEqual(img[root + 26:root + 28], b"\x02\x00")  # from cluster 2
        self.assertEqual(img[root + 11], 0x07)
        self.assertEqual(img[root + 32:root + 43], b"MSDOS   SYS")
        files = self.am.fat12_files(img)
        self.assertEqual(files["LICENSE.TXT"], b"MIT License\r\n")
        self.assertIn(self.m4.COMMIT.encode(), files["README.TXT"])
        self.assertEqual(list(files)[:4], ["IO.SYS", "MSDOS.SYS", "COMMAND.COM", "FDISK.EXE"])


class DiskGuests(unittest.TestCase):
    """--dos-disk of the DOS Glide harness and the audio matrix (msdos400.yml): what they write onto an
    installed MS-DOS's C: instead of the FreeDOS floppy's start-up files."""

    @staticmethod
    def harness(directory, module):
        sys.path.insert(0, os.path.join(HERE, "..", *directory))
        try:
            return __import__(module)
        finally:
            sys.path.pop(0)

    def test_glide_files(self):
        dos_test = self.harness(("3dfx", "dos"), "dos_test")
        args = types.SimpleNamespace(dos_disk="/out/c.raw", hold=5, bench=300, glide3=True, demo_bench=300,
                                     demo_res=None, space_audio=True)
        cfg = dos_test.disk_config("emm386", args).split("\r\n")
        self.assertEqual(cfg, ["FILES=20", "DEVICE=C:\\GLIDE\\HIMEMX.EXE",
                               "DEVICE=C:\\GLIDE\\JEMM386.EXE X=TEST NOVME NOINVLPG",
                               "SHELL=C:\\COMMAND.COM C:\\ /E:1024 /P", ""])
        bat = dos_test.glide_bat(args, "emm386").split("\r\n")
        self.assertEqual(bat[:7], ["@ECHO OFF", "CTTY COM1", "ECHO glide.bat: start", "VER", "C:\\DOS\\MEM.EXE",
                                   "C:\\GLIDE\\JEMM386.EXE", "C:"])
        self.assertIn("SET LD_LIBRARY_PATH=C:/GLIDE", bat)
        self.assertEqual(bat[-2:], ["C:\\GLIDE\\FDAPM.COM POWEROFF", ""])
        self.assertFalse([x for x in bat if "A:" in x], bat)
        # the FreeDOS floppy keeps its own paths
        args.dos_disk = None
        bat = dos_test.glide_bat(args, "none").split("\r\n")
        self.assertIn("A:\\FREEDOS\\BIN\\MEM.EXE", bat)
        self.assertNotIn("VER", bat)
        self.assertEqual(bat[-2], "A:\\FREEDOS\\BIN\\FDAPM.COM POWEROFF")
        self.assertEqual(dos_test.profile_lines("xms", args), ["DEVICE=A:\\GLIDE\\HIMEMX.EXE"])

    def test_audio_files(self):
        audio_matrix = self.harness(("audio",), "audio_matrix")
        self.assertEqual(audio_matrix.DISK_CONFIG.split("\r\n"), ["FILES=20", "SHELL=C:\\COMMAND.COM C:\\ /E:1024 /P", ""])
        self.assertIn("C:\\AUDTEST SAPGC", audio_matrix.DISK_AUTOEXEC.split("\r\n"))
        self.assertIn("SET BLASTER=A220 I5 D1 H5 T6", audio_matrix.DISK_AUTOEXEC.split("\r\n"))


if __name__ == "__main__":
    unittest.main()
