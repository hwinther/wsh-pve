"""media_mounts.py: the extra read-only mounts for media that are symlinks out of the mounted media
directories, on temporary directories with symlinks (no docker). Standard library only, Linux:

    cd e2e/sparc && python3 -m unittest -v tests/test_media_mounts.py
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import media_mounts  # noqa: E402


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb"):
        pass
    return path


class MediaMounts(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = os.path.realpath(t.name)
        self.iso = os.path.join(self.root, "os", "iso")
        self.disks = os.path.join(self.root, "os", "disks")
        os.makedirs(self.iso)
        os.makedirs(self.disks)
        # "archive": another filesystem's mount point on the host (made up: mounts are injected)
        self.archive = os.path.join(self.root, "archive")
        self.mounts = ["/", self.root, self.archive]

    def run_quiet(self, dirs, mounts):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = media_mounts.media_mounts(dirs, mounts)
        return out, err.getvalue()

    def test_no_links_no_mounts(self):
        touch(os.path.join(self.iso, "a.iso"))
        out, err = self.run_quiet([self.iso, self.disks], self.mounts)
        self.assertEqual(out, [])
        self.assertEqual(err, "")
        self.assertEqual(media_mounts.docker_args(out), [])

    def test_link_inside_the_dirs_is_covered(self):
        target = touch(os.path.join(self.disks, "d.raw"))
        os.symlink(target, os.path.join(self.iso, "d.raw"))
        os.symlink("../disks/d.raw", os.path.join(self.iso, "rel.raw"))
        out, _ = self.run_quiet([self.iso, self.disks], self.mounts)
        self.assertEqual(out, [])

    def test_target_maps_to_its_mount_point(self):
        target = touch(os.path.join(self.archive, "Solaris", "2.6", "sol.iso"))
        os.symlink(target, os.path.join(self.iso, "sol.iso"))
        out, _ = self.run_quiet([self.iso, self.disks], self.mounts)
        self.assertEqual(out, [self.archive])
        self.assertEqual(media_mounts.docker_args(out), ["-v", f"{self.archive}:{self.archive}:ro"])

    def test_dedup_across_links_and_dirs(self):
        a = touch(os.path.join(self.archive, "x", "a.iso"))
        b = touch(os.path.join(self.archive, "y", "z", "b.raw"))
        os.symlink(a, os.path.join(self.iso, "a.iso"))
        os.symlink(a, os.path.join(self.iso, "a-again.iso"))
        os.symlink(b, os.path.join(self.disks, "b.raw"))
        out, _ = self.run_quiet([self.iso, self.disks], self.mounts)
        self.assertEqual(out, [self.archive])

    def test_nested_mounts_keep_the_outer(self):
        inner = os.path.join(self.archive, "deep")
        a = touch(os.path.join(inner, "a.iso"))
        b = touch(os.path.join(self.archive, "b.iso"))
        os.symlink(a, os.path.join(self.iso, "a.iso"))
        os.symlink(b, os.path.join(self.iso, "b.iso"))
        out, _ = self.run_quiet([self.iso], self.mounts + [inner])
        self.assertEqual(out, [self.archive])

    def test_mount_inside_a_given_dir_is_skipped(self):
        # a dir that docker binds recursively already holds the target's mount
        sub = os.path.join(self.disks, "sub")
        target = touch(os.path.join(sub, "s.raw"))
        os.symlink(target, os.path.join(self.iso, "s.raw"))
        out, _ = self.run_quiet([self.iso, self.disks], self.mounts + [sub])
        self.assertEqual(out, [])

    def test_root_filesystem_binds_the_target_dir(self):
        target = touch(os.path.join(self.root, "loose", "l.iso"))
        os.symlink(target, os.path.join(self.iso, "l.iso"))
        out, _ = self.run_quiet([self.iso], ["/"])
        self.assertEqual(out, [os.path.dirname(target)])

    def test_broken_link_warns(self):
        os.symlink(os.path.join(self.archive, "gone.iso"), os.path.join(self.iso, "gone.iso"))
        good = touch(os.path.join(self.archive, "ok.iso"))
        os.symlink(good, os.path.join(self.iso, "ok.iso"))
        out, err = self.run_quiet([self.iso], self.mounts)
        self.assertEqual(out, [self.archive])
        self.assertIn("broken link", err)
        self.assertIn("gone.iso", err)

    def test_symlinked_dir_not_followed_but_mounted(self):
        other = os.path.join(self.archive, "tree")
        touch(os.path.join(other, "inner", "i.iso"))
        os.symlink(other, os.path.join(self.iso, "tree"))
        out, _ = self.run_quiet([self.iso], self.mounts)
        self.assertEqual(out, [self.archive])

    def test_missing_dir_skipped(self):
        out, err = self.run_quiet([os.path.join(self.root, "nope"), self.iso], self.mounts)
        self.assertEqual((out, err), ([], ""))

    def test_same_fs_without_mountinfo(self):
        # st_dev walk: the result is a mount point (or /) holding the target, on the target's device
        target = touch(os.path.join(self.root, "fs", "f.iso"))
        mp = media_mounts.mount_point(target, None)
        self.assertTrue(media_mounts.inside(target, mp))
        self.assertTrue(os.path.ismount(mp), mp)
        self.assertEqual(os.stat(mp).st_dev, os.stat(target).st_dev)

    def test_mountinfo_parsing(self):
        info = os.path.join(self.root, "mountinfo")
        with open(info, "w", encoding="utf-8") as f:
            f.write("22 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw\n"
                    "40 22 0:50 / /mnt/with\\040space ro - nfs4 srv:/x ro\n")
        self.assertEqual(media_mounts.read_mountinfo(info), ["/", "/mnt/with space"])
        self.assertIsNone(media_mounts.read_mountinfo(os.path.join(self.root, "none")))

    def test_main_prints_one_arg_per_line(self):
        target = touch(os.path.join(self.archive, "m.iso"))
        os.symlink(target, os.path.join(self.iso, "m.iso"))
        orig = media_mounts.read_mountinfo
        media_mounts.read_mountinfo = lambda: self.mounts
        self.addCleanup(setattr, media_mounts, "read_mountinfo", orig)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(media_mounts.main([self.iso]), 0)
        self.assertEqual(out.getvalue(), f"-v\n{self.archive}:{self.archive}:ro\n")


if __name__ == "__main__":
    unittest.main()
