# SPDX-License-Identifier: GPL-3.0-only
"""games.py and gamesdisk.py: the ARCH=PATH arguments, the games disk's layout, manifest and response
files (with and without wshdemo), gamesdisk's copies of what doom.py, run.py and doom/fetch.py define,
and that two builds from the same inputs give the same image (needs squashfs-tools)."""

from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import doom
import games
import gamesdisk
import run
from test_doom import make_demo, make_wad


class Binaries(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(games.parse_binaries(["x86_64=/b/x", "sparc32=/b/s"]),
                         {"sparc32": Path("/b/s"), "x86_64": Path("/b/x")})
        for values, message in ((["i386=/b/i"], "ARCH=PATH"), (["/b/x"], "ARCH=PATH"),
                                (["x86_64=/a", "x86_64=/b"], "twice"), ([], "no fbdoom")):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                games.parse_binaries(values)
        # wshdemo is optional
        self.assertEqual(games.parse_binaries([], "--wshdemo", "wshdemo", required=False), {})
        with self.assertRaisesRegex(ValueError, "--wshdemo 'mips=/w': expected ARCH=PATH"):
            games.parse_binaries(["mips=/w"], "--wshdemo", "wshdemo", required=False)


class SameAsDoomPy(unittest.TestCase):
    """gamesdisk.py is standard library only (wsh-lab ships it): its copies agree with the sources."""

    def test_games(self):
        self.assertEqual({g: w for g, (w, _) in gamesdisk.GAMES.items()},
                         {g: game.wad for g, game in doom.GAMES.items()})
        self.assertEqual(gamesdisk.FREEDOOM_VERSION, doom.load_fetch().VERSION)

    def test_response_files(self):
        want = {}
        for game in doom.GAMES:
            for suffix, _, sound, demo in gamesdisk.MODES:
                words = {"scale": 1} if demo else {"play": True, "with_sound": sound}
                want[f"{game}{suffix}.rsp"] = doom.response(game=game, **words)
        self.assertEqual(gamesdisk.response_files(), want)
        # doom.py --shell plays <game>-demo, doom.py --disk boots games_payload()'s files
        for game in doom.GAMES:
            for play, sound in ((False, False), (True, False), (True, True)):
                program, rsp = doom.games_payload("x86_64", game, play, sound)
                self.assertEqual(program, "/data/fbdoom-x86_64")
                self.assertIn(rsp, gamesdisk.response_files())

    def test_machines(self):
        self.assertEqual(gamesdisk.MACHINES, {arch: run.ARCHES[arch][1][1] for arch in gamesdisk.MACHINES})

    def test_manifest_limits(self):
        # everything there is fits PID 1's buffer
        self.assertLessEqual(len(gamesdisk.manifest(gamesdisk.entries(wshdemo=True)).encode()), gamesdisk.MANIFEST_MAX)
        with self.assertRaisesRegex(ValueError, "PID 1 reads 2047"):
            gamesdisk.manifest([("x" * 10, "wshdemo", "", "y" * 100)] * 20)
        for bad in (("a\tb", "wshdemo", "", "d"), ("", "wshdemo", "", "d"), ("a", "wshdemo", "", "d\n")):
            with self.subTest(entry=bad), self.assertRaisesRegex(ValueError, "bad entry"):
                gamesdisk.manifest([bad])

    def test_entry(self):
        self.assertEqual(gamesdisk.entry("wshdemo-check"),
                         ("wshdemo-check", "wshdemo", "-check -hold 3", gamesdisk.WSHDEMO_MODES[2][2]))
        self.assertEqual(gamesdisk.entry("freedoom2-sound")[1:3], ("fbdoom", "@/data/freedoom2-sound.rsp"))
        self.assertIsNone(gamesdisk.entry("wshdemo", wshdemo=False))
        self.assertIsNone(gamesdisk.entry("doom2"))


class Disk(unittest.TestCase):
    def inputs(self, directory, phase2_tics=2664, wshdemo=("x86_64",)):
        binaries = {}
        for arch in ("sparc32", "x86_64"):
            binaries[arch] = directory / f"in-{arch}"
            binaries[arch].write_bytes(f"ELF {arch}".encode())
        demos = {}
        for arch in wshdemo:
            demos[arch] = directory / f"in-wshdemo-{arch}"
            demos[arch].write_bytes(f"ELF wshdemo {arch}".encode())
        wads = {}
        for game, tics in (("freedoom1", 7117), ("freedoom2", phase2_tics)):
            wads[game] = directory / f"in-{game}"
            wads[game].write_bytes(make_wad({"DEMO1": make_demo(tics)}))
        licence = directory / "in-copying"
        licence.write_bytes(b"BSD-3-Clause fixture\n")
        return binaries, wads, licence, demos

    def test_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            root = games.stage(directory / "data", *self.inputs(directory))
            self.assertEqual(sorted(p.name for p in root.iterdir()), [
                "COPYING-freedoom.txt", "README.txt", "fbdoom-sparc32", "fbdoom-x86_64",
                "freedoom1-demo.rsp", "freedoom1-sound.rsp", "freedoom1.rsp", "freedoom1.wad",
                "freedoom2-demo.rsp", "freedoom2-sound.rsp", "freedoom2.rsp", "freedoom2.wad", "games.txt",
                "wshdemo-sound.rsp", "wshdemo-x86_64", "wshdemo.rsp"])
            entries = [line.split("\t") for line in (root / "games.txt").read_text().splitlines()
                       if not line.startswith("#")]
            # every response file but wshdemo's is a game in the manifest, run by fbdoom-<arch> with it
            doom_entries = [e for e in entries if e[1] == "fbdoom"]
            self.assertEqual(sorted(e[0] + ".rsp" for e in doom_entries),
                             sorted(p.name for p in root.glob("*.rsp") if not p.name.startswith("wshdemo")))
            # wshdemo.rsp: the wshdemo entry's arguments, for the kernel command line
            self.assertEqual((root / "wshdemo.rsp").read_text(), "-nosound\n")
            self.assertEqual((root / "wshdemo-sound.rsp").read_text(), "-player\n")
            self.assertTrue(all(e[2] == f"@/data/{e[0]}.rsp" for e in doom_entries))
            self.assertEqual({len(e) for e in entries}, {4})
            self.assertEqual({e[1] for e in entries}, {"fbdoom", "wshdemo"})
            # wshdemo's entries after fbDOOM's, with their arguments in the manifest
            self.assertEqual([e[:3] for e in entries[-3:]], [["wshdemo", "wshdemo", "-nosound"],
                                                             ["wshdemo-sound", "wshdemo", ""],
                                                             ["wshdemo-check", "wshdemo", "-check -hold 3"]])
            self.assertLessEqual((root / "games.txt").stat().st_size, gamesdisk.MANIFEST_MAX)
            self.assertIn(["freedoom2-demo", "fbdoom", "@/data/freedoom2-demo.rsp",
                           "Freedoom: Phase 2, the DEMO1 timedemo at 1x, no sound (prints 'timed N gametics')"],
                          entries)
            self.assertTrue(all("\t" not in e[3] and e[3] for e in entries))
            self.assertIn("'play <name>'", (root / "README.txt").read_text())
            self.assertEqual((root / "freedoom2.rsp").read_text().split(), ["-iwad", "/data/freedoom2.wad", "-nosound"])
            self.assertEqual((root / "freedoom2-sound.rsp").read_text().split(),
                             ["-iwad", "/data/freedoom2.wad", "-nomusic"])
            self.assertEqual((root / "freedoom1-demo.rsp").read_text().split(),
                             ["-iwad", "/data/freedoom1.wad", "-nosound", "-scaling", "1", "-timedemo", "demo1"])
            about = (root / "README.txt").read_text()
            self.assertIn("fbdoom-sparc32 (SS-5), fbdoom-x86_64 (pc), wshdemo-x86_64 (pc)", about)
            self.assertIn(f"{hashlib.sha256(b'ELF x86_64').hexdigest()}  fbdoom-x86_64\n", about)
            self.assertIn(f"{hashlib.sha256(b'ELF wshdemo x86_64').hexdigest()}  wshdemo-x86_64\n", about)
            self.assertIn(f"commit {doom.load_fetch().COMMIT} of", about)
            self.assertIn("wshdemo is GPL-3.0", about)
            self.assertIn("    wshdemo-check   -check -hold 3\n", about)
            self.assertNotIn("README.txt\n", about)
            if os.name == "posix":
                self.assertEqual((root / "fbdoom-x86_64").stat().st_mode & 0o777, 0o755)
                self.assertEqual((root / "wshdemo-x86_64").stat().st_mode & 0o777, 0o755)
                self.assertEqual((root / "freedoom2.wad").stat().st_mode & 0o777, 0o644)
                self.assertEqual((root / "games.txt").stat().st_mode & 0o777, 0o644)

    def test_without_wshdemo(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            root = games.stage(directory / "data", *self.inputs(directory, wshdemo=()))
            self.assertFalse(list(root.glob("wshdemo*")))
            text = (root / "games.txt").read_text()
            self.assertNotIn("wshdemo", text)
            self.assertEqual(len(text.splitlines()), 7)
            self.assertNotIn("wshdemo", (root / "README.txt").read_text())

    def test_wrong_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with self.assertRaisesRegex(ValueError, "DEMO1 has 2000 gametics, not 2664"):
                games.stage(directory / "data", *self.inputs(directory, 2000))

    @unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"), "requires squashfs-tools")
    def test_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            inputs = self.inputs(directory)
            digests = []
            for n in range(2):
                root = games.stage(directory / f"data{n}", *inputs)
                # a different staging time and umask must not show
                os.utime(root / "freedoom1.wad", (n * 1000, n * 1000))
                disk = games.squash(root, directory / f"games{n}.squashfs", epoch=0)
                digests.append(hashlib.sha256(disk.read_bytes()).hexdigest())
            self.assertEqual(digests[0], digests[1])
            listing = subprocess.run(["unsquashfs", "-lls", "-n", directory / "games0.squashfs"], check=True,
                                     capture_output=True, text=True).stdout
            self.assertIn("-rwxr-xr-x root/root", listing)
            self.assertIn("1970-01-01 00:00 squashfs-root/freedoom2.wad", listing)


if __name__ == "__main__":
    unittest.main()
