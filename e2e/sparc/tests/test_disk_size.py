"""`lab.py install --disk-size` with a free size (100G): the labels and what an installer makes of a blank
disk, the limits per target, the room on the node, and that the tested sizes are what they were.

    python3 -m unittest discover -s e2e/sparc/tests
"""
import contextlib
import io
import os
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [HERE, os.path.join(HERE, "scenarios")]

import install  # noqa: E402
import sunlabel  # noqa: E402
import targets  # noqa: E402

T = targets.TARGETS
LABELS = sorted({*range(1, 140), 255, 256, 257, 258, 500, 511, 512, 513, 600, 1000, 1022, 1023})


class Label(unittest.TestCase):
    def test_every_size(self):
        for gib in LABELS:
            with self.subTest(size=gib):
                g = sunlabel.disk_geometry(gib)
                cyl = g["heads"] * g["sectors"]
                d = sunlabel.label(**g)
                self.assertEqual(len(d), 512)
                ck = 0
                for (w,) in struct.iter_unpack(">H", d):
                    ck ^= w
                self.assertEqual((ck, d[508:510]), (0, b"\xda\xbe"))
                pcyl, ncyl, acyl, heads, sectors = (struct.unpack_from(">H", d, o)[0] for o in (422, 432, 434, 436, 438))
                self.assertEqual((ncyl, acyl, heads, sectors), (g["ncyl"], 2, g["heads"], g["sectors"]))
                self.assertEqual(pcyl, ncyl + 2)  # not wrapped at 16 bits
                self.assertEqual(pcyl * cyl * 512, gib << 30)  # the whole image, no more
                self.assertLess(pcyl * cyl, 1 << 31)
                self.assertEqual(cyl & (cyl - 1), 0)
                slices = [struct.unpack_from(">II", d, 444 + 8 * i) for i in range(8)]
                self.assertEqual(slices[2], (0, ncyl * cyl))
                at = 0
                for i in (0, 1, 6):  # one after the other, up to the last data cylinder
                    self.assertEqual(slices[i][0], at)
                    self.assertEqual(slices[i][1] % cyl, 0)
                    at += slices[i][1] // cyl
                self.assertEqual(at, ncyl)
                backups = sunlabel.backup_sectors(**g)
                self.assertTrue(all((ncyl + 1) * cyl < s < gib << 21 for s in backups), backups)

    def test_cylinders(self):
        for gib, cylinders, mib in ((1, 1024, 1), (32, 32768, 1), (33, 16896, 2), (64, 32768, 2), (65, 16640, 4),
                                    (100, 25600, 4), (128, 32768, 4), (129, 16512, 8), (256, 32768, 8),
                                    (511, 65408, 8), (512, 32768, 16), (1023, 65472, 16)):
            g = sunlabel.disk_geometry(gib)
            self.assertEqual((g["ncyl"] + 2, g["heads"] * g["sectors"] >> 11), (cylinders, mib), gib)

    def test_refused(self):
        for gib in (0, -1, 1024, 5000):
            with self.assertRaises(ValueError):
                sunlabel.disk_geometry(gib)

    def test_images_are_sparse(self):
        with tempfile.TemporaryDirectory() as d:
            for gib in (31, 100, 1023):
                path = os.path.join(d, f"{gib}.raw")
                g = sunlabel.disk_geometry(gib)
                sunlabel.write_disk(path, gib, g)
                self.assertEqual(os.path.getsize(path), gib << 30)
                self.assertLess(os.stat(path).st_blocks * 512, 1 << 20)
                with open(path, "rb") as f:
                    for s in [0] + sunlabel.backup_sectors(**g):
                        f.seek(s * 512)
                        self.assertEqual(f.read(512), sunlabel.label(**g))

    def test_command(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            path = os.path.join(d, "x.raw")
            sunlabel.main(["disk", "100G", path])
            self.assertEqual(os.path.getsize(path), 100 << 30)
            sunlabel.main(["disk", "9G", path])  # the template, not 9 GiB
            self.assertEqual(os.path.getsize(path), 8 << 30)
            self.assertIn("WSH100G label", out.getvalue())
            for bad in ("0G", "1024G", "big"):
                with self.assertRaises(SystemExit):
                    sunlabel.main(["disk", bad, path])


class BlankDisk(unittest.TestCase):
    """What the installer's own label leaves on a blank image."""

    def test_as_measured(self):
        # the labels of the lab's stored disks: `cyl 16642 alt 2 hd 16 sec 63`, `cyl 33286 alt 2 hd 16 sec 63`
        self.assertEqual(sunlabel.installer_mib(8, "ide"), 16642 * 16 * 63 >> 11)
        self.assertEqual(sunlabel.installer_mib(16, "ide"), 33286 * 16 * 63 >> 11)
        self.assertEqual(sunlabel.installer_mib(16, "vdisk"), T["sol10-sun4v-ldom"]["layout"]["disk"])

    def test_cylinders_fit_the_label(self):
        for gib in range(8, targets.FREE_IDE["max"] + 1):
            sectors = 255 if gib << 21 > sunlabel.IDE_63 else 63
            self.assertLess((gib << 21) // (16 * sectors), 65535, gib)
            self.assertLessEqual((gib << 10) - 6, sunlabel.installer_mib(gib, "ide"))
        for gib in range(16, targets.FREE_VDISK["max"] + 1):
            self.assertLess((gib << 21) // (96 * 768), 65535)


class Choice(unittest.TestCase):
    def refused(self, target, size, why):
        with self.assertRaisesRegex(SystemExit, why):
            install.disk_choice(T[target], size)

    def test_defaults_are_unchanged(self):
        for name, t in T.items():
            disk = install.disk_choice(t, None)
            self.assertNotIn("free_size", disk, name)
            self.assertEqual((disk["size"], disk.get("geometry")), (t["disk"]["size"], t["disk"].get("geometry")), name)
            self.assertEqual(install.install_time(disk, t), 0)
            self.assertEqual(install.disk_choice(t, disk["name"]), disk)
            for size in t["disk"].get("sizes", []):
                disk = install.disk_choice(t, size)
                self.assertNotIn("free_size", disk, name)
                self.assertEqual((disk["size"], disk["geometry"]),
                                 (targets.DISKS[size]["size"], targets.DISKS[size]["geometry"]), name)

    def test_which_targets(self):
        free = {n for n, t in T.items() if t["disk"].get("free")}
        self.assertEqual(free, {n for n in T if n.startswith(("sol7-", "sol8-", "sol9-", "sol10-"))})
        self.assertLessEqual(free, {n for n, t in T.items() if t.get("layout")})  # written_mib() reads it
        self.refused("sol26-ss5", "100G", "tested with 3G, 9G")
        self.refused("sunos414-ss5", "100G", "its one disk only")
        self.refused("netbsd111-sparc64", "100G", "its one disk only")

    def test_tested_sizes(self):
        """Every size called tested is one of the target's free ones."""
        for name, t in T.items():
            for size in (t["disk"].get("free") or {}).get("tested", []):
                self.assertEqual(install.disk_choice(t, size)["name"], size, name)
                self.assertTrue(install.disk_choice(t, size)["free_size"], name)

    def test_free_sizes(self):
        disk = install.disk_choice(T["sol9-ultra2"], "100g")
        self.assertEqual((disk["name"], disk["size"], disk["free_size"], disk["bus"]), ("100G", 100, True, "scsi0"))
        self.assertEqual(disk["geometry"], sunlabel.disk_geometry(100))
        disk = install.disk_choice(T["sol10-sun4v-ldom"], "100G")  # stays blank
        self.assertEqual((disk["size"], disk["label"], disk.get("geometry")), (100, None, None))
        # a template's name is the template where the target has a Sun label, and a size elsewhere
        self.assertEqual(install.disk_choice(T["sol7-ss10"], "9G")["geometry"], targets.QEMU8G)
        self.assertEqual(install.disk_choice(T["sol9-sun4u"], "9G")["size"], 9)

    def test_limits(self):
        for target, low, high, why in (("sol9-ultra2", 8, 1023, "1 TB"), ("sol10-sun4v-ldom", 16, 1023, "1 TB"),
                                       ("sol7-ss5", 3, 1023, "1 TB"), ("sol9-sun4u", 8, 127, "28-bit"),
                                       ("sol10-sun4u", 16, 127, "28-bit"), ("sol7-sun4u", 3, 31, "32 GB")):
            with self.subTest(target=target):
                self.assertEqual(install.disk_choice(T[target], f"{high}G")["size"], high)
                self.refused(target, f"{high + 1}G", f"takes {high}G at most .*{why}")
                self.refused(target, f"{low - 1}G", f"needs {low}G or more")
        self.refused("sol9-ultra2", "3G", "needs 8G or more")
        for bad in ("100", "1.5G", "1T", "-5G", "100GB", ""):
            self.refused("sol9-ultra2", bad, "a whole number of GiB")

    def test_layout(self):
        def layout(target, size, text):
            t = T[target]
            a = types.SimpleNamespace(target=target, layout=text, data_disk=None)
            return install.layout_choice(t, a, install.disk_choice(t, size))

        self.assertEqual(layout("sol9-ultra2", "100G", "/=rest,swap=2G"), {"/": None, "swap": 2048})
        self.assertEqual(layout("sol9-ultra2", "100G", "/=20G,swap=2G,/var=10G,/opt=30G,/export/home=rest")["/opt"], 30720)
        self.assertEqual(layout("sol10-sun4v-ldom", "100G", "/=90G,swap=2G,/var=4G")["/"], 92160)
        with self.assertRaisesRegex(SystemExit, "the disk has 102312 MB"):
            layout("sol10-sun4v-ldom", "100G", "/=99G,swap=2G")
        with self.assertRaisesRegex(SystemExit, "the disk has 130042 MB"):
            layout("sol9-sun4u", "127G", "/=127G")
        with self.assertRaisesRegex(SystemExit, "within the first 4096 MB"):
            layout("sol9-ss5", "100G", "single")
        self.assertEqual(layout("sol9-ss5", "100G", "/=4G,/export/home=rest")["/export/home"], None)

    def test_time(self):
        t = T["sol9-ultra2"]
        self.assertEqual(install.install_time(install.disk_choice(t, "100G"), t), 92 * 20)

    def test_boot_test(self):
        t = T["sol9-ultra2"]
        self.assertEqual(install.stored_size(t, {"disk_size": "100G"}), "100G")
        for meta in ({"disk_size": "9G"}, {}, {"disk_size": "5000G"}):
            self.assertIsNone(install.stored_size(t, meta))
        self.assertIsNone(install.stored_size(T["netbsd111-sparc64"], {"disk_size": "7G"}))

    def test_targets_command(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            install.cmd_targets(types.SimpleNamespace(json=False))
        self.assertIn("--disk-size 9G (tested; default 9G)\n" + " " * 21 + "--disk-size 8G to 1023G, any whole number",
                      out.getvalue())


class Room(unittest.TestCase):
    """The storage's room before a VM is made."""

    def check(self, conf, avail_gib, target="sol9-ultra2", size=100):
        log = []
        replies = {"/storage/lab": conf, "/nodes/pve/storage/lab/status": {"avail": int(avail_gib * 2**30)}}
        with mock.patch.object(install, "pvesh_get", lambda path: replies[path]), \
                mock.patch.object(install, "node", lambda: "pve"):
            install.check_space(T[target], types.SimpleNamespace(storage="lab"), size, log.append)
        return log[0]

    def test_thin(self):
        for conf in ({"type": "dir"}, {"type": "dir", "preallocation": "metadata"}, {"type": "nfs"}, {"type": "btrfs"},
                     {"type": "lvmthin"}, {"type": "rbd"}, {"type": "zfspool", "sparse": 1}, {"type": "zfspool", "sparse": "1"}):
            with self.subTest(conf=conf):
                self.assertIsNone(install.storage_thick(conf))
                self.assertIn("thin disk, 20.0 GiB free; the install writes about 3.6 GiB", self.check(conf, 20))
                with self.assertRaisesRegex(install.InstallFailed, "needs about 3.6 GiB for this install and has 3.0"):
                    self.check(conf, 3)

    def test_thick(self):
        for conf, why in (({"type": "lvm"}, "without a thin pool"), ({"type": "zfspool"}, "sparse"),
                          ({"type": "zfspool", "sparse": 0}, "sparse"), ({"type": "dir", "preallocation": "full"}, "=full"),
                          ({"type": "nfs", "preallocation": "falloc"}, "=falloc"), ({"type": "other"}, "type other")):
            with self.subTest(conf=conf):
                self.assertRegex(self.check(conf, 101), "WARNING.*sets the whole 100G aside now.*" + why)
                with self.assertRaisesRegex(install.InstallFailed, "takes a 100G disk in full .*has 55.0 GiB free; use"):
                    self.check(conf, 55)

    def test_export_directory(self):
        a = types.SimpleNamespace(target="sol9-ultra2", check=True, disk_size="100G")
        with tempfile.TemporaryDirectory() as a.export:
            for free, problems in ((20 << 30, 0), (3 << 30, 1)):
                with mock.patch.object(install.shutil, "disk_usage", lambda _: types.SimpleNamespace(free=free)):
                    self.assertEqual(len(install.export_problems(a)), problems)


class SparseCopy(unittest.TestCase):
    def test_a_large_disk(self):
        """A 100 GiB image with a little data every 50 MB, as newfs leaves it, and data at the very end."""
        with tempfile.TemporaryDirectory() as d:
            src, dest = os.path.join(d, "a"), os.path.join(d, "b")
            spots = [0, 70000, *range(50 << 20, 100 << 30, 5000 << 20), (100 << 30) - 100]
            with open(src, "wb") as f:
                for at in spots:
                    f.seek(at)
                    f.write(at.to_bytes(8, "big") + b"x" * 92)
                f.seek(1 << 30)
                f.write(bytes(1 << 20))  # zeros that the source has on its disk
            install.sparse_copy(src, dest)
            self.assertEqual(os.path.getsize(dest), 100 << 30)
            self.assertLessEqual(os.stat(dest).st_blocks * 512, (len(spots) + 1) << 16)
            with open(dest, "rb") as f:
                for at in spots:
                    f.seek(at)
                    self.assertEqual(f.read(100), at.to_bytes(8, "big") + b"x" * 92)

    def test_without_seek_data(self):
        """A block device: every byte is read, the result is the same."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(install, "next_data", lambda fd, at: at):
            src, dest = os.path.join(d, "a"), os.path.join(d, "b")
            data = bytes(3 << 20) + b"x" * 70000 + bytes(1 << 20) + b"end"
            with open(src, "wb") as f:
                f.write(data)
            install.sparse_copy(src, dest)
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), data)


if __name__ == "__main__":
    unittest.main()
