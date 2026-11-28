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


if __name__ == "__main__":
    unittest.main()
