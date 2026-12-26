"""toolchain/mkpkg.py: the SVR4 package datastream of a directory."""
import importlib.util
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("mkpkg", os.path.join(HERE, "toolchain", "mkpkg.py"))
mkpkg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mkpkg)


def read_cpio(data, off):
    """[(name, mode, contents)] of the SVR4 cpio archive at off, and the offset of the block after it."""
    out = []
    while True:
        head = data[off:off + 110]
        assert head[:6] == b"070701", head
        f = [int(head[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        name = data[off + 110:off + 110 + f[11] - 1].decode("ascii")
        body = off + 110 + f[11] + -(110 + f[11]) % 4
        if name == "TRAILER!!!":
            return out, body + -body % 512
        out.append((name, f[1], data[body:body + f[6]]))
        off = body + f[6] + -f[6] % 4


class Datastream(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        os.makedirs(f"{self.root}/g/bin")
        os.makedirs(f"{self.root}/g/t/bin")
        for path, data, mode in (("g/bin/a", b"hello\n", 0o755), ("g/limits.h", b"x" * 1000, 0o644)):
            with open(f"{self.root}/{path}", "wb") as f:
                f.write(data)
            os.chmod(f"{self.root}/{path}", mode)
            os.utime(f"{self.root}/{path}", (1000000000, 1000000000))
        os.link(f"{self.root}/g/bin/a", f"{self.root}/g/t/bin/a")
        os.symlink("a", f"{self.root}/g/bin/b")
        for d in ("g/bin", "g/t/bin", "g/t", "g"):
            os.chmod(f"{self.root}/{d}", 0o755)

    def make(self, **kw):
        return mkpkg.datastream(self.root, "WSHx", "a test", "1.0", **kw)

    def test_contents(self):
        data = self.make()
        self.assertEqual(len(data) % 512, 0)
        head = data[:512].rstrip(b"\0").decode().split("\n")
        self.assertEqual((head[0], head[2:]), ("# PaCkAgE DaTaStReAm", ["# end of header", ""]))
        self.assertRegex(head[1], r"^WSHx 1 \d+$")
        meta, off = read_cpio(data, 512)
        self.assertEqual([n for n, *_ in meta], ["WSHx/pkginfo", "WSHx/pkgmap"])
        part, off = read_cpio(data, off)
        self.assertEqual(off, len(data))
        files = {n: c for n, _, c in part}
        self.assertEqual((files["pkginfo"], files["pkgmap"]), (meta[0][2], meta[1][2]))
        self.assertIn(b"BASEDIR=/usr/local\n", files["pkginfo"])
        self.assertEqual(files["reloc/g/bin/a"], b"hello\n")
        self.assertFalse({"reloc/g/bin/b", "reloc/g/t/bin/a"} & set(files))  # links are in pkgmap only
        lines = files["pkgmap"].decode().splitlines()
        self.assertEqual(lines[0], ": 1 " + head[1].split()[2])
        self.assertEqual(lines[1:-1], [
            "1 d none g 0755 bin bin", "1 d none g/bin 0755 bin bin", "1 f none g/bin/a 0755 bin bin 6 542 1000000000",
            "1 s none g/bin/b=a", f"1 f none g/limits.h 0644 bin bin 1000 {(120 * 1000) % 65536 + (120 * 1000 >> 16)} 1000000000",
            "1 d none g/t 0755 bin bin", "1 d none g/t/bin 0755 bin bin", "1 s none g/t/bin/a=../../bin/a"])
        self.assertEqual(lines[-1].split()[:4], ["1", "i", "pkginfo", str(len(files["pkginfo"]))])

    def test_checksum_is_sum(self):
        data = bytes(range(256)) * 700
        r = subprocess.run(["sum", "-s"], input=data, capture_output=True, check=True)
        self.assertEqual(mkpkg.checksum(data), int(r.stdout.split()[0]))

    def test_repeatable(self):
        self.assertEqual(self.make(), self.make())

    def test_refusals(self):
        with self.assertRaises(ValueError):
            mkpkg.datastream(self.root, "TOOLONGNAME", "x", "1")
        with open(f"{self.root}/a b", "w"):
            pass
        with self.assertRaises(ValueError):
            self.make()


if __name__ == "__main__":
    unittest.main()
