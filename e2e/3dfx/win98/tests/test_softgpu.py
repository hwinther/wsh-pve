"""Unit tests for softgpu.py and the SoftGPU parts of win98_test.py (no QEMU, no Windows, no mtools).

    python3 -m unittest discover -s e2e/3dfx/win98/tests -v
"""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import softgpu  # noqa: E402
import win98_test as w  # noqa: E402


def iso(files):
    """A minimal ISO 9660 image: files {"DIR/NAME.EXT": bytes}, one directory level."""
    sector = 2048
    dirs = sorted({p.split("/")[0] for p in files if "/" in p})
    # layout: 16 system sectors, PVD (16), terminator (17), root dir (18), subdirs (19..), file data
    lba = {"": 18}
    for i, d in enumerate(dirs):
        lba[d] = 19 + i
    nxt = 19 + len(dirs)
    data_lba = {}
    for p in sorted(files):
        data_lba[p] = nxt
        nxt += max(1, -(-len(files[p]) // sector))

    def rec(name, extent, size, is_dir):
        ident = name.encode() if name not in ("\0", "\1") else name.encode()
        n = 33 + len(ident) + (1 - len(ident) % 2)
        r = bytearray(n)
        r[0] = n
        struct.pack_into("<I", r, 2, extent)
        struct.pack_into(">I", r, 6, extent)
        struct.pack_into("<I", r, 10, size)
        struct.pack_into(">I", r, 14, size)
        r[25] = 2 if is_dir else 0
        r[32] = len(ident)
        r[33:33 + len(ident)] = ident
        return bytes(r)

    def dirblock(here, entries):
        b = rec("\0", lba[here], sector, True) + rec("\1", 18, sector, True)
        for name, extent, size, is_dir in entries:
            b += rec(name, extent, size, is_dir)
        return b.ljust(sector, b"\0")

    img = bytearray(nxt * sector)
    root_entries = [(d, lba[d], sector, True) for d in dirs]
    root_entries += [(p + ";1", data_lba[p], len(files[p]), False) for p in sorted(files) if "/" not in p]
    img[18 * sector:19 * sector] = dirblock("", root_entries)
    for d in dirs:
        ents = [(p.split("/")[1] + ";1", data_lba[p], len(files[p]), False) for p in sorted(files)
                if p.startswith(d + "/")]
        img[lba[d] * sector:(lba[d] + 1) * sector] = dirblock(d, ents)
    for p, at in data_lba.items():
        img[at * sector:at * sector + len(files[p])] = files[p]
    pvd = bytearray(sector)
    pvd[0], pvd[1:6], pvd[6] = 1, b"CD001", 1
    pvd[156:156 + 34] = rec("\0", 18, sector, True)
    img[16 * sector:17 * sector] = pvd
    img[17 * sector:17 * sector + 6] = b"\xffCD001"
    return bytes(img)


MEDIA = {"DRIVER/SGINST.EXE": b"MZ sginst", "DRIVER/INSTALL.TXT": b"COPY X\r\n", "DRIVER/VMDISP9X.INF": b"[Version]",
         "DRIVER/WINED9.DLL": b"MZ" + b"9" * 3000, "README.TXT": b"readme", "LICENSES/LGPL21.TXT": b"lgpl"}


class Media(unittest.TestCase):
    def test_iso_files(self):
        got = dict(softgpu.iso_files(iso(MEDIA)))
        self.assertEqual(got, MEDIA)

    def test_iso_rejects_other_names(self):
        with self.assertRaises(ValueError):
            softgpu.iso_files(iso({"DRIVER/lower.txt": b"x"}))
        with self.assertRaises(ValueError):
            softgpu.iso_files(b"\0" * 40000)

    def test_unpack_media_iso_and_pin(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "softgpu-qemu3dfx-1.iso")
            with open(path, "wb") as f:
                f.write(iso(MEDIA))
            names = softgpu.unpack_media(path, os.path.join(d, "a"))
            self.assertEqual(names, ["INSTALL.TXT", "SGINST.EXE", "VMDISP9X.INF", "WINED9.DLL"])
            with open(os.path.join(d, "a", "WINED9.DLL"), "rb") as f:
                self.assertEqual(f.read(), MEDIA["DRIVER/WINED9.DLL"])
            softgpu.unpack_media(path, os.path.join(d, "b"), softgpu.sha256_file(path))
            with self.assertRaises(ValueError):
                softgpu.unpack_media(path, os.path.join(d, "c"), "0" * 64)

    def test_unpack_media_dir_needs_the_installer(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "m", "DRIVER"))
            for name in ("INSTALL.TXT", "VMDISP9X.INF"):
                open(os.path.join(d, "m", "DRIVER", name), "wb").close()
            with self.assertRaises(ValueError):
                softgpu.unpack_media(os.path.join(d, "m"), os.path.join(d, "out"))
            open(os.path.join(d, "m", "DRIVER", "SGINST.EXE"), "wb").close()
            self.assertIn("SGINST.EXE", softgpu.unpack_media(os.path.join(d, "m"), os.path.join(d, "out")))

    def test_pin_is_a_media_release_asset(self):
        m = softgpu.SOFTGPU_MEDIA
        self.assertRegex(m["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(m["url"].endswith("/releases/download/media/" + m["name"]))


class Install(unittest.TestCase):
    def test_install_run_list(self):
        self.assertEqual(softgpu.install_run_list(10, 300).split("\r\n"),
                         ["delay 10", "run 300 SG\\SGINST.EXE /Q /MODE:32,640,480", "shutdown", ""])

    def test_install_status(self):
        self.assertEqual(softgpu.install_status(["START Windows 4.10.2222", "EXIT SG\\SGINST.EXE 0 2140"]), 0)
        self.assertEqual(softgpu.install_status(["EXIT SG\\SGINST.EXE 1 300"]), 1)
        self.assertEqual(softgpu.install_status(["EXIT SG\\SGINST.EXE error 2 0"]), -1)
        self.assertIsNone(softgpu.install_status(["TIMEOUT SG\\SGINST.EXE 300000"]))

    def test_run_list_of_the_tests(self):
        txt = w.run_list(["softgpu-d3d9", "softgpu-opengl"], hold=5, bench=300, timeout=120, delay=10)
        self.assertEqual(txt.split("\r\n"), ["delay 10", "run 120 SG\\D3DTEST.EXE api=d3d9 hold=5 bench=300", "delay 8",
                                             "run 120 SG\\GLTEST.EXE icd=1 hold=5 bench=300", "shutdown", ""])

    def test_serial_tags(self):
        s = w.Serial("/nonexistent")
        got = s.feed(b"D3D9: ADAPTER WineD3D | wined3d.dll\r\nGLICD: PASS\r\nDDRAW7: CLOSED\r\nD3D8: FRAME\r\n")
        self.assertEqual([t for t, _ in got], ["D3D9", "GLICD", "DDRAW7", "D3D8"])

    def test_not_in_auto(self):
        self.assertFalse(any(w.is_softgpu(t) for t in w.select_tests("auto", "sdl", b"")))


class Passthrough(unittest.TestCase):
    def test_check(self):
        mesa = {"device": "mesapt", "swaps": 302}
        ok, text = softgpu.passthrough_check([mesa, mesa], 2)
        self.assertTrue(ok)
        self.assertIn("604 swaps", text)
        ok, _ = softgpu.passthrough_check([mesa, {"device": "glidept", "swaps": 300}], 2)
        self.assertFalse(ok)
        self.assertFalse(softgpu.passthrough_check([{"device": "mesapt", "swaps": 1}], 1)[0])

    def test_evaluate_needs_the_passthrough(self):
        # per test: one test without swaps through qemu-3dfx fails only that test
        ok = {"guest": "PASS", "frame": {"ok": True}, "after": {"ok": True}}
        r = {"tests": {"softgpu-d3d9": dict(ok, passthrough_ok=False, passthrough="0 qemu-3dfx Mesa windows"),
                       "softgpu-opengl": dict(ok, passthrough_ok=True, passthrough="1 qemu-3dfx Mesa window")}}
        self.assertFalse(w.evaluate(r, ["softgpu-d3d9", "softgpu-opengl"]))
        self.assertIn("not through qemu-3dfx", r["tests"]["softgpu-d3d9"]["verdict"])
        self.assertEqual(r["tests"]["softgpu-opengl"]["verdict"], "PASS")
        r["tests"]["softgpu-d3d9"]["passthrough_ok"] = True
        self.assertTrue(w.evaluate(r, ["softgpu-d3d9", "softgpu-opengl"]))


if __name__ == "__main__":
    unittest.main()
