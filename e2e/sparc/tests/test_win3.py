"""The Windows 3.x targets on MS-DOS 6.22 (targets_dos.py "wfw311", "win31"): their media and how
install.py hands the Windows floppies to the first boot (`at: "firstboot"`), and the scenarios' own
parts that need no guest (_win3.py: the batch setup's settings file, CONFIG.SYS / AUTOEXEC.BAT, the
probe). Standard library only:

    cd e2e/sparc && python3 -m unittest -v tests/test_win3.py
"""
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import _win3  # noqa: E402
import install  # noqa: E402
import lab  # noqa: E402
import targets  # noqa: E402

WINDOWS = {"wfw311": 8, "win31": 6}


def job(name):
    t = targets.TARGETS[name]
    j = types.SimpleNamespace(target=t)
    j.volids = {m["name"]: f"local:floppy/{m['name']}" for m in t["media"]}
    return j


class Targets(unittest.TestCase):
    def test_catalogue(self):
        self.assertEqual(targets.problems(), [])
        for name in WINDOWS:
            with self.subTest(target=name):
                self.assertIn(name, targets.automated())

    def test_msdos622_underneath(self):
        dos = targets.TARGETS["msdos622"]
        for name in WINDOWS:
            t = targets.TARGETS[name]
            with self.subTest(target=name):
                self.assertEqual(t["profile"], dos["profile"])
                self.assertEqual(t["install"], dos["install"])
                self.assertEqual(t["media"][:3], dos["media"])
                self.assertEqual(t["firstboot"]["scenario"], "win3-firstboot.py")
                self.assertEqual(t["firstboot"]["vars"], {"FLAVOUR": "msdos", "WINDOWS": name})
                self.assertEqual(t["check"]["scenario"], "win3-boot-disk.py")
                self.assertEqual(t["check"]["vars"]["WIN_IDLE_BELOW"], t["check"]["vars"]["IDLE_BELOW"])
        self.assertEqual(dos["firstboot"]["scenario"], "dos-firstboot.py")  # msdos622 itself unchanged

    def test_windows_media(self):
        for name, disks in WINDOWS.items():
            win = targets.TARGETS[name]["media"][3:]
            with self.subTest(target=name):
                self.assertEqual([m["name"] for m in win], [f"{name}-disk{n}.img" for n in range(1, disks + 1)])
                for n, med in enumerate(win, 1):
                    m = targets.MEDIA[med["name"]]
                    self.assertEqual((med["drive"], med["at"]), ("floppy0", "firstboot"))
                    self.assertEqual((m["content"], m["size"]), ("floppy", 1474560))
                    self.assertRegex(m["sha256"], r"^[0-9a-f]{64}$")
                    self.assertTrue(m["lab"].startswith("windows/Microsoft Windows "))
                    self.assertTrue(m["lab"].endswith(f"/Disk{n:02d}.img"))
        shas = [m["sha256"] for m in targets.MEDIA.values()]
        self.assertEqual(len(shas), len(set(shas)))

    def test_vm_starts_with_dos_disk1_only(self):
        t = targets.TARGETS["wfw311"]
        a = types.SimpleNamespace(bridge="vmbr0", storage="local", vmid="130", name=None, target="wfw311")
        p = install.vm_params(t, a, job("wfw311").volids, None)
        self.assertEqual(p["floppy0"], "local:floppy/msdos622-disk1.img,ro=1")
        self.assertEqual(p["boot"], "order=floppy0;ide0")

    def test_install_and_firstboot_swaps(self):
        later = install.later_media(job("wfw311"))
        # the MS-DOS disks go to the media swapper (prompts on the screen); nothing to the install
        # scenario; the Windows disks to the first boot, read only, in order
        self.assertEqual([(at, vol) for at, _, vol in later if at not in ("scenario", "firstboot")],
                         [(r"Setup Disk #2", "local:floppy/msdos622-disk2.img,ro=1"),
                          (r"Setup Disk #3", "local:floppy/msdos622-disk3.img,ro=1")])
        self.assertEqual(install.scenario_swaps(later, "scenario"), "")
        fb = install.scenario_swaps(later, "firstboot").split()
        self.assertEqual(fb, [f"floppy0=local:floppy/wfw311-disk{n}.img,ro=1" for n in range(1, 9)])
        # msdos622 hands its first boot nothing
        self.assertEqual(install.scenario_swaps(install.later_media(job("msdos622")), "firstboot"), "")

    def test_freedos_scenario_swaps_unchanged(self):
        later = install.later_media(job("freedos14"))
        self.assertEqual(len(install.scenario_swaps(later, "scenario").split()), 6)


class Scenarios(unittest.TestCase):
    def test_settings_file(self):
        for flavour in WINDOWS:
            lines = _win3.settings(flavour)
            with self.subTest(flavour=flavour):
                for key in ("showsysinfo=no", "display=vga", "mouse=ps2mouse", "network=nonet", "c:\\windows",
                            "configfiles=save", "endopt=exit"):
                    self.assertIn(key, lines)
                for line in lines:  # each line typed with ECHO line>>file
                    self.assertNotRegex(line, r"[<>|]")
                    self.assertTrue(line.strip())
                    self.assertNotIn(line.strip().upper(), ("ON", "OFF"))
                sections = [x for x in lines if x.startswith("[")]
                self.assertEqual(sections[:4], ["[sysinfo]", "[configuration]", "[windir]", "[userinfo]"])
                self.assertEqual(sections[-1], "[endinstall]")
                self.assertNotIn("[options]", sections)  # no tutorial, nothing set up from the disk
                self.assertNotIn("[printers]", sections)
        self.assertIn("[network]", _win3.settings("wfw311"))
        self.assertNotIn("[network]", _win3.settings("win31"))
        with self.assertRaises(ValueError):
            _win3.settings("win95")

    def test_config_files(self):
        fb = lab.load_scenario(os.path.join(HERE, "scenarios", "dos-firstboot.py"))
        v = dict(fb.DEFAULTS)
        config = _win3.config_sys(fb.config(v))
        self.assertEqual(config[0], "DEVICE=C:\\DOS\\HIMEM.SYS")
        self.assertIn("DEVICE=C:\\WINDOWS\\IFSHLP.SYS", config)
        self.assertNotIn("DEVICE=C:\\WINDOWS\\IFSHLP.SYS", _win3.config_sys(fb.config(v), wfw=False))
        self.assertFalse(any("SMARTDRV" in x.upper() for x in config))
        auto = _win3.autoexec_bat(fb.autoexec(v))
        self.assertIn("PATH C:\\DOS;C:\\WINDOWS", auto)
        self.assertEqual(auto[-1], "C:\\DOS\\WSHIDLE.COM")  # the idle TSR stays, loaded before WIN

    def test_probe(self):
        self.assertEqual(_win3.probe_bat(), b"@ECHO OFF\r\nSET>C:\\WSHWIN.TXT\r\n")
        out = "COMSPEC=C:\\COMMAND.COM\nPROMPT=$P$G\nPATH=C:\\DOS;C:\\WINDOWS\nTEMP=C:\\DOS\nwindir=C:\\WINDOWS"
        self.assertTrue(_win3.probe_ok(out))
        self.assertFalse(_win3.probe_ok(out.replace("windir=C:\\WINDOWS", "")))  # run from DOS: no windir
        self.assertFalse(_win3.probe_ok("PATH=C:\\DOS;C:\\WINDOWS"))

    def test_long_marker_readback(self):
        import _dos

        # the marker with eleven media: TYPE scrolls its start off the 25-line screen
        want = [f"target=wfw311", "title=" + "x" * 90] + [f"medium=m{n}.img sha256={'ab' * 32}" for n in range(11)]
        rows = [r[i:i + 80] for r in want for i in range(0, max(len(r), 1), 80)]
        self.assertGreater(len(rows), 23)
        screen = rows[-23:]
        self.assertTrue(_dos.readback_scrolled(screen, want))
        bad = screen[:-1] + [screen[-1].replace("ab", "aa")]
        self.assertFalse(_dos.readback_scrolled(bad, want))
        self.assertFalse(_dos.readback_scrolled(screen[-3:], want))  # too little to go on
        ck = targets.TARGETS["wfw311"]["check"]["vars"]["MARKER_COMMAND"]
        self.assertEqual(ck, 'FIND /V "medium=" C:\\WSHLAB.TXT')

    def test_scenarios_load(self):
        for name in ("win3-firstboot.py", "win3-boot-disk.py"):
            sc = lab.load_scenario(os.path.join(HERE, "scenarios", name))
            with self.subTest(scenario=name):
                self.assertTrue(callable(sc.run))
                self.assertIn("IDLE", sc.DEFAULTS)
        ck = lab.load_scenario(os.path.join(HERE, "scenarios", "win3-boot-disk.py"))
        self.assertTrue(re.search(ck.DEFAULTS["PROGMAN"], "Program Manager"))
        self.assertTrue(re.search(ck.DEFAULTS["VERSION"], "MS-DOS Version 6.22"))


MODERN = {"wfw311-modern": "wfw311", "win31-modern": "win31"}


class Modern(unittest.TestCase):
    """The `-modern` targets: Windows 3.x with the retro driver pack (WINVBE, WINUSB) on a USB tablet."""

    def test_targets(self):
        import targets_dos

        drivers = [targets_dos.RETRO_DRIVERS[k]["name"] for k in ("winvbe", "winusb")]
        for name, base in MODERN.items():
            t, b = targets.TARGETS[name], targets.TARGETS[base]
            with self.subTest(target=name):
                self.assertIn(name, targets.automated())
                self.assertEqual(t["profile"], {**b["profile"], "tablet": 1})
                self.assertEqual(t["profile"]["vga"], "std")  # not bochs-display: DOS needs a VGA core
                self.assertEqual(t["media"][:-2], b["media"])
                self.assertEqual([(m["name"], m["drive"], m["at"]) for m in t["media"][-2:]],
                                 [(n, "floppy0", "firstboot") for n in drivers])
                self.assertEqual(t["firstboot"]["vars"], {**b["firstboot"]["vars"], "DRIVERS": " ".join(drivers),
                                                          "MODE": "1024x768x16"})
                self.assertEqual(t["check"]["vars"], {**b["check"]["vars"], "WIN_SIZE": "1024x768", "WIN_BPP": "16",
                                                      "POINTER": "tablet"})
                # the floppies are in the media release, so the weekly matrix installs these like the base targets
                self.assertNotIn("matrix_skip", t)
                self.assertNotIn("matrix_skip", b)
        for key, d in targets_dos.RETRO_DRIVERS.items():
            m = targets.MEDIA[d["name"]]
            with self.subTest(medium=d["name"]):
                self.assertRegex(d["commit"], r"^[0-9a-f]{40}$")
                self.assertEqual(d["name"], f"{key}-{d['commit'][:7]}.img")
                self.assertEqual((m["content"], m["size"], m["lab"]), ("floppy", 1474560, d["name"]))
                self.assertEqual(m["url"], "https://github.com/hwinther/wsh-pve/releases/download/media/" + d["name"])

    def test_pins_match_the_build(self):
        import targets_dos

        env = {}
        with open(os.path.join(HERE, "..", "..", "retro-drivers", "upstream.env"), encoding="ascii") as f:
            for line in f:
                k, eq, val = line.strip().partition("=")
                if eq and not k.startswith("#"):
                    env[k] = val.strip('"')
        self.assertEqual(sorted(targets_dos.RETRO_DRIVERS), sorted(_win3.DRIVER_KEYS))
        for key in _win3.DRIVER_KEYS:
            d = targets_dos.RETRO_DRIVERS[key]
            with self.subTest(driver=key):
                self.assertEqual(d["commit"], env[f"{key.upper()}_COMMIT"])
                self.assertEqual(d["version"], env[f"{key.upper()}_VERSION"])
        self.assertRegex(env["OW_SHA256"], r"^[0-9a-f]{64}$")

    def test_firstboot_swaps(self):
        later = install.later_media(job("win31-modern"))
        fb = install.scenario_swaps(later, "firstboot").split()
        self.assertEqual(len(fb), 8)
        windows, drivers = _win3.split_swaps(_dos_swaps(fb), targets.TARGETS["win31-modern"]["firstboot"]["vars"]["DRIVERS"])
        self.assertEqual([v for _, v in windows], [f"local:floppy/win31-disk{n}.img,ro=1" for n in range(1, 7)])
        self.assertEqual([v.split("/")[-1] for _, v in drivers], ["winvbe-aca0a2c.img,ro=1", "winusb-931b07f.img,ro=1"])
        self.assertEqual(_win3.split_swaps(_dos_swaps(fb[:6]), ""), (_dos_swaps(fb[:6]), []))

    def test_driver_commands(self):
        self.assertEqual(_win3.parse_mode("1024x768x16"), (1024, 768, 16))
        self.assertEqual(_win3.parse_mode("800x600"), (800, 600, None))
        with self.assertRaises(ValueError):
            _win3.parse_mode("1024*768")
        self.assertEqual(_win3.driver_command("local:floppy/winvbe-aca0a2c.img,ro=1", "1280x1024x32"),
                         "A:\\INSTALL /W:1280 /H:1024 /D:32 /DIR:C:\\WINDOWS")
        self.assertEqual(_win3.driver_command("/mnt/runs/x/winusb-931b07f.img", "1024x768x16"),
                         "A:\\DOS\\INSTUSB /W:C:\\WINDOWS /NOSOUND")
        with self.assertRaises(ValueError):
            _win3.driver_command("win31-disk1.img", "1024x768x16")
        for cmd in (_win3.driver_command("winvbe-x.img", "1024x768x16"), _win3.driver_command("winusb-x.img", "")):
            self.assertLessEqual(len(cmd), 126)  # COMMAND.COM's line
        sysini = "[boot]\r\ndisplay.drv=winvbe.drv\r\nmouse.drv=winmouse.drv\r\n[WINVBE]\r\nWidth=1024\r\n"
        for key in ("winvbe", "winusb"):
            for command, rx in _win3.DRIVER_CHECKS[key]:
                with self.subTest(check=command):
                    text = sysini if "SYSTEM.INI" in command else "DEVICE=C:\\WINDOWS\\WINUSB.SYS\r\n"
                    self.assertRegex(text, rx)

    def test_winvbe_settings(self):
        import _dos

        typed = []

        def run(m, command, **kw):
            typed.append(command)
            if command.startswith('FIND /N "["'):
                return "---------- C:\\WINDOWS\\SYSTEM.INI\n[1][boot]\n[35][386Enh]\n[85][WINVBE]\n"
            if command.startswith('FIND /N "="'):
                return "[86]Width=1024\n[90]VddMode=1\n"
            return ""

        m = types.SimpleNamespace(metrics={})
        orig, _dos.run = _dos.run, run
        try:
            _win3.winvbe_settings(m, {"VddMode": "1"})
            self.assertIn("ECHO VddMode=1>>C:\\WINDOWS\\SYSTEM.INI", typed)
            self.assertEqual(m.metrics["winvbe_settings"], {"VddMode": "1"})
            # another section after [WINVBE]: an append would land there
            _dos.run = lambda m, c, **kw: "[1][boot]\n[85][WINVBE]\n[90][extra]\n" if "[" in c else ""
            with self.assertRaises(AssertionError):
                _win3.winvbe_settings(m, {"VddMode": "1"})
        finally:
            _dos.run = orig
        self.assertEqual(_win3.WINVBE_SETTINGS, {"VddMode": "1"})

    def test_move_abs(self):
        sent = []
        m = types.SimpleNamespace(qmp=types.SimpleNamespace(cmd=lambda c, **kw: sent.append((c, kw))))
        _win3.move_abs(m, 0, 0, (1024, 768))
        _win3.move_abs(m, 1023, 767, (1024, 768))
        _win3.move_abs(m, 512, 384, (1024, 768))
        vals = [[e["data"]["value"] for e in kw["events"]] for c, kw in sent]
        self.assertTrue(all(c == "input-send-event" for c, _ in sent))
        self.assertEqual(vals[0], [16, 21])
        # the device maps the value back to the pixel it was made from
        for (x, y), (ax, ay) in zip([(0, 0), (1023, 767), (512, 384)], vals):
            self.assertEqual((ax * 1024 // 0x8000, ay * 768 // 0x8000), (x, y))

    def test_pointer_geometry(self):
        from PIL import Image, ImageDraw

        diff = Image.new("L", (1024, 768), 0)
        draw = ImageDraw.Draw(diff)
        for x, y in ((307, 499), (716, 230)):  # an arrow: its tip top-left, 12 x 19 pixels
            draw.polygon([(x, y), (x, y + 18), (x + 11, y + 11)], fill=255)
        self.assertEqual(_win3.pointer_tip(diff, 307, 499), (307, 499))
        self.assertEqual(_win3.pointer_tip(diff, 716, 230), (716, 230))
        self.assertIsNone(_win3.pointer_tip(diff, 100, 100))
        self.assertIsNone(_win3.changed_outside(diff, [(307, 499), (716, 230)]))
        draw.point((900, 50), fill=255)
        self.assertEqual(_win3.changed_outside(diff, [(307, 499), (716, 230)]), (900, 50, 901, 51))

    def test_dispi(self):
        import struct

        regs = struct.pack("<10H", 0xB0C5, 1024, 768, 16, 0x41, 0, 0, 0, 0, 0)
        reads = []

        def pmem(addr, size):
            reads.append((addr, size))
            return regs[:size]
        pci = [{"devices": [{"id": {"vendor": 0x8086, "device": 0x7000}, "regions": []},
                            {"id": {"vendor": 0x1234, "device": 0x1111},
                             "regions": [{"bar": 0, "type": "memory", "address": 0xFD000000},
                                         {"bar": 2, "type": "memory", "address": 0xFEBF0000}]}]}]
        m = types.SimpleNamespace(qmp=types.SimpleNamespace(cmd=lambda c, **kw: pci), pmem=pmem)
        self.assertEqual(_win3.dispi(m), {"id": 0xB0C5, "xres": 1024, "yres": 768, "bpp": 16, "enable": 0x41})
        self.assertEqual(reads, [(0xFEBF0500, 20)])

    def test_tablet_qemu_args(self):
        import _dos

        args = _dos.qemu_args({"DISK": os.devnull, "TABLET": "1", "SWAPS": "floppy0=a.img"}, ".")
        self.assertIn("usb-tablet,id=tablet,bus=uhci.0,port=1", args)
        self.assertIn("piix3-usb-uhci,id=uhci", args)
        self.assertIn("if=floppy,index=0", args)  # an empty drive for the scenario's media
        # a caller that brings its own floppy drive in EXTRA (test_msdos4.py) gets no second one
        own = _dos.qemu_args({"DISK": os.devnull, "SWAPS": "floppy0=a.img",
                              "EXTRA": "-drive if=floppy,index=0,readonly=on"}, ".")
        self.assertEqual(sum("if=floppy" in a for a in own), 1)
        self.assertNotIn("usb-tablet,id=tablet,bus=uhci.0,port=1", _dos.qemu_args({"DISK": os.devnull}, "."))

    def test_modern_scenarios(self):
        fb = lab.load_scenario(os.path.join(HERE, "scenarios", "win3-firstboot.py"))
        self.assertEqual((fb.DEFAULTS["DRIVERS"], fb.DEFAULTS["SETUP"], fb.DEFAULTS["MODE"]), ("", "yes", "1024x768x16"))
        ck = lab.load_scenario(os.path.join(HERE, "scenarios", "win3-boot-disk.py"))
        self.assertEqual((ck.DEFAULTS["WIN_SIZE"], ck.DEFAULTS["WIN_BPP"], ck.DEFAULTS["POINTER"]), ("640x480", "", ""))


AUDIO = {"wfw311-audio": "wfw311-modern", "win31-audio": "win31-modern"}


class Audio(unittest.TestCase):
    """The `-audio` targets: the `-modern` ones with WINAUDIO (HD Audio, recorded by QEMU's wav backend)
    as well."""

    def test_targets(self):
        import targets_dos

        d = targets_dos.RETRO_DRIVERS["winaudio"]
        for name, base in AUDIO.items():
            t, b = targets.TARGETS[name], targets.TARGETS[base]
            with self.subTest(target=name):
                self.assertIn(name, targets.automated())
                self.assertEqual(t["profile"], {**b["profile"], "audio0": "device=intel-hda,driver=wav"})
                self.assertEqual(t["media"][:-1], b["media"])
                self.assertEqual(t["media"][-1], {"name": d["name"], "drive": "floppy0", "at": "firstboot"})
                self.assertEqual(t["firstboot"]["vars"]["DRIVERS"].split(),
                                 b["firstboot"]["vars"]["DRIVERS"].split() + [d["name"]])
                # the idle checks have no limit (WINAUDIO polls its core): recorded only
                self.assertEqual(t["check"]["vars"], {**b["check"]["vars"], "SOUND": "yes", "IDLE_BELOW": "",
                                                      "WIN_IDLE_BELOW": ""})
                # the floppy is in the media release, so the weekly matrix installs these too
                self.assertNotIn("matrix_skip", t)
                self.assertGreater(t["minutes"], b["minutes"])
        self.assertRegex(d["sha256"], r"^[0-9a-f]{64}$")
        self.assertIn("WINAUDIO", targets.MEDIA[d["name"]]["title"])

    def test_firstboot_swaps(self):
        later = install.later_media(job("wfw311-audio"))
        fb = install.scenario_swaps(later, "firstboot").split()
        self.assertEqual(len(fb), 11)
        windows, drivers = _win3.split_swaps(_dos_swaps(fb), targets.TARGETS["wfw311-audio"]["firstboot"]["vars"]["DRIVERS"])
        self.assertEqual(len(windows), 8)
        self.assertEqual([_win3.driver_key(v) for _, v in drivers], ["winvbe", "winusb", "winaudio"])

    def test_driver_commands(self):
        self.assertEqual(_win3.driver_command("local:floppy/winaudio-458786f.img,ro=1", ""),
                         "A:\DOS\INSTAUD /W:C:\WINDOWS")
        self.assertEqual(_win3.driver_key("local:floppy/winusb-931b07f.img,ro=1"), "winusb")
        for volume in ("winaudiox.img", "/mnt/runs/x/windisk-e102549.img"):  # not <key>-<commit>.img of the pack
            with self.assertRaises(ValueError):
                _win3.driver_key(volume)
        sysini = "[boot]\r\n[drivers]\r\nwave=winsound.drv\r\nmidi=winsound.drv\r\n"
        config = "DEVICE=C:\DOS\HIMEM.SYS\r\nDEVICE=C:\WINDOWS\WINAUDIO.SYS\r\n"
        for command, rx in _win3.DRIVER_CHECKS["winaudio"]:
            with self.subTest(check=command):
                self.assertRegex(sysini if "SYSTEM.INI" in command else config, rx)
                self.assertLessEqual(len(command), 126)
        self.assertNotRegex("wave=mmsound.drv\r\n", _win3.DRIVER_CHECKS["winaudio"][0][1])

    def test_win_sounds(self):
        import _dos

        typed = []
        wini = {"text": "[windows]\r\nBeep=yes\r\n"}

        def run(m, command, **kw):
            typed.append(command)
            if command.startswith('FIND /I "[sounds]"'):
                return "---------- C:\\WINDOWS\\WIN.INI\n" + ("[sounds]\n" if "[sounds]" in wini["text"] else "")
            if command.startswith('FIND /I "System"'):
                return "---------- C:\\WINDOWS\\WIN.INI\n" + "\n".join(
                    x for x in wini["text"].splitlines() if x.lower().startswith("system"))
            if command.startswith("ECHO "):
                wini["text"] += command[5:].split(">>")[0] + "\r\n"
            return ""

        m = types.SimpleNamespace(metrics={}, log=lambda *a: None)
        orig, _dos.run = _dos.run, run
        try:
            self.assertTrue(_win3.win_sounds(m, _win3.WIN_SOUNDS))
            self.assertIn("ECHO [sounds]>>C:\\WINDOWS\\WIN.INI", typed)
            self.assertIn("SystemStart=tada.wav,Windows Start", wini["text"])
            self.assertFalse(_win3.win_sounds(m, _win3.WIN_SOUNDS))  # a second time: left alone
            self.assertEqual(wini["text"].count("[sounds]"), 1)
        finally:
            _dos.run = orig
        for line in [f"{k}={v}" for k, v in _win3.WIN_SOUNDS.items()]:
            self.assertNotRegex(line, r"[<>|]")  # typed with ECHO

    def test_audio0_args(self):
        import _dos

        hda = _dos.audio0_args("intel-hda", "/out/audio.wav")
        self.assertIn("pci-bridge,id=pci.2,chassis_nr=2,bus=pci.0,addr=0x1f", hda)
        self.assertIn("intel-hda,id=audiodev0,bus=pci.2,addr=0xc", hda)
        self.assertIn("hda-micro,id=audiodev0-codec0,bus=audiodev0.0,cad=0,audiodev=wav-backend0", hda)
        self.assertIn("hda-duplex,id=audiodev0-codec1,bus=audiodev0.0,cad=1,audiodev=wav-backend0", hda)
        self.assertEqual(hda[-2:], ["-audiodev", "wav,id=wav-backend0,path=/out/audio.wav"])
        self.assertIn("AC97,id=audiodev0,bus=pci.2,addr=0xc,audiodev=wav-backend0", _dos.audio0_args("AC97", "a.wav"))
        with self.assertRaises(ValueError):
            _dos.audio0_args("sb16", "a.wav")
        args = _dos.qemu_args({"DISK": os.devnull, "AUDIO0": "intel-hda"}, "/runs/x")
        self.assertIn("wav,id=wav-backend0,path=" + os.path.join("/runs/x", "audio.wav"), args)
        self.assertFalse(any("audiodev" in a for a in _dos.qemu_args({"DISK": os.devnull}, ".")))

    def test_wav_path(self):
        m = types.SimpleNamespace(out="/runs/x")
        self.assertEqual(_win3.wav_path(m, {"PVE_VMID": "131"}), "/var/run/qemu-server/131-audio0.wav")
        self.assertEqual(_win3.wav_path(m, {}), os.path.join("/runs/x", "audio.wav"))

    def test_sound_check(self):
        import math
        import struct
        import tempfile

        def wav(path, frames):
            header = (b"RIFF" + bytes(4) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 44100 * 4, 4, 16)
                      + b"data" + bytes(4))
            with open(path, "wb") as f:
                f.write(header + b"".join(struct.pack("<hh", l, r) for l, r in frames))

        silence = [(0, 0)] * 44100
        # AUDTEST TONE: one second on the left alone, then one on both channels
        tone = [(int(12000 * math.sin(2 * math.pi * 1000 * i / 44100)), 0 if i < 44100 else
                 int(12000 * math.sin(2 * math.pi * 1000 * i / 44100))) for i in range(2 * 44100)]
        with tempfile.TemporaryDirectory() as d:
            m = types.SimpleNamespace(out=d, metrics={}, log=lambda *a: None)
            path = os.path.join(d, "audio.wav")
            wav(path, silence)
            mark = _win3.wav_mark(path)
            self.assertEqual(mark, 44 + 44100 * 4)
            wav(path, silence + tone + silence[:4410])
            r = _win3.sound_check(m, path, mark, "tone", tone=1000)
            self.assertEqual([round(t["freq_hz"]) for t in r["tones"]], [1000])
            self.assertEqual(m.metrics["sound"]["tone"]["recorded_s"], 2.1)
            with self.assertRaises(AssertionError):  # the silence before the mark alone
                _win3.sound_check(m, path, 44 + len(tone) * 4 + 44100 * 4, "after", tone=1000)
            with self.assertRaises(AssertionError):
                _win3.sound_check(m, path, mark + 4 * 44100 * 1, "half", tone=1000)  # 1.1 s: too short
            self.assertGreaterEqual(_win3.sound_check(m, path, 0, "all", min_sound_s=1.5)["loud_s"], 1.5)
            with self.assertRaises(AssertionError):
                _win3.sound_check(m, path, 0, "all", min_sound_s=3)
            self.assertEqual(_win3.wav_mark(os.path.join(d, "none.wav")), 0)

    def test_scenario_defaults(self):
        ck = lab.load_scenario(os.path.join(HERE, "scenarios", "win3-boot-disk.py"))
        self.assertEqual(ck.DEFAULTS["SOUND"], "")


def _dos_swaps(items):
    return [tuple(x.split("=", 1)) for x in items]


if __name__ == "__main__":
    unittest.main()
