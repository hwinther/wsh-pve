# SPDX-License-Identifier: GPL-3.0-only
"""games.py: the ARCH=PATH arguments, the games disk's layout and response files, and that two
builds from the same inputs give the same image (needs squashfs-tools)."""

from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import games
from test_doom import make_demo, make_wad


class Binaries(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(games.parse_binaries(["x86_64=/b/x", "sparc32=/b/s"]),
                         {"sparc32": Path("/b/s"), "x86_64": Path("/b/x")})
        for values, message in ((["i386=/b/i"], "ARCH=PATH"), (["/b/x"], "ARCH=PATH"),
                                (["x86_64=/a", "x86_64=/b"], "twice"), ([], "no fbdoom")):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                games.parse_binaries(values)


class Disk(unittest.TestCase):
    def inputs(self, directory, phase2_tics=2664):
        binaries = {}
        for arch in ("sparc32", "x86_64"):
            binaries[arch] = directory / f"in-{arch}"
            binaries[arch].write_bytes(f"ELF {arch}".encode())
        wads = {}
        for game, tics in (("freedoom1", 7117), ("freedoom2", phase2_tics)):
            wads[game] = directory / f"in-{game}"
            wads[game].write_bytes(make_wad({"DEMO1": make_demo(tics)}))
        licence = directory / "in-copying"
        licence.write_bytes(b"BSD-3-Clause fixture\n")
        return binaries, wads, licence

    def test_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            root = games.stage(directory / "data", *self.inputs(directory))
            self.assertEqual(sorted(p.name for p in root.iterdir()), [
                "COPYING-freedoom.txt", "README.txt", "fbdoom-sparc32", "fbdoom-x86_64",
                "freedoom1-demo.rsp", "freedoom1-sound.rsp", "freedoom1.rsp", "freedoom1.wad",
                "freedoom2-demo.rsp", "freedoom2-sound.rsp", "freedoom2.rsp", "freedoom2.wad", "games.txt"])
            entries = [line.split("\t") for line in (root / "games.txt").read_text().splitlines()
                       if not line.startswith("#")]
            # every response file is a game in the manifest, run by fbdoom-<arch> with it
            self.assertEqual(sorted(e[0] + ".rsp" for e in entries), sorted(p.name for p in root.glob("*.rsp")))
            self.assertEqual({len(e) for e in entries}, {4})
            self.assertEqual({e[1] for e in entries}, {"fbdoom"})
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
            self.assertIn("fbdoom-sparc32 (SS-5), fbdoom-x86_64 (pc)", about)
            self.assertIn(f"{hashlib.sha256(b'ELF x86_64').hexdigest()}  fbdoom-x86_64\n", about)
            self.assertNotIn("README.txt\n", about)
            if os.name == "posix":
                self.assertEqual((root / "fbdoom-x86_64").stat().st_mode & 0o777, 0o755)
                self.assertEqual((root / "freedoom2.wad").stat().st_mode & 0o777, 0o644)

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
