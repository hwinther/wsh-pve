"""The fpu matrix (scenarios/fpu.py): its sources are pinned where fetch_media.py finds them, its cases
point at the scenario and the stored NetBSD disks, the CD it makes holds the checked files, and the
result parsing fails on what it should. Offline, standard library only:

    cd e2e/sparc && python3 -m unittest -v tests/test_fpu.py
"""
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import fetch_media  # noqa: E402
import fpu_sources  # noqa: E402
import lab  # noqa: E402
import matrix  # noqa: E402

fpu = lab.load_scenario(os.path.join(HERE, "scenarios", "fpu.py"))


class FakeMachine:
    def __init__(self):
        self.metrics = {}

    def log(self, _msg):
        pass


class Pins(unittest.TestCase):
    def test_sources_are_pinned_for_fetch_media(self):
        for name, pin in fpu_sources.SOURCES.items():
            self.assertIs(fetch_media.medium(name), pin)
            self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(pin["sha512"], r"^[0-9a-f]{128}$")
            self.assertTrue(pin["url"].startswith("https://"), name)
            self.assertGreater(pin["size"], 0)

    def test_guest_files_exist(self):
        for name in ("fpu.sh", "fpq.c"):
            self.assertTrue(os.path.isfile(os.path.join(HERE, "fpu", name)), name)


class Matrix(unittest.TestCase):
    def test_cases(self):
        cases = matrix.MATRICES["fpu"]
        self.assertEqual({c[1] for c in cases}, {"fpu.py"})
        archs = {c[4].get("ARCH", "sparc"): c for c in cases}
        self.assertEqual(set(archs), {"sparc", "sparc64"})
        self.assertIn("NetBSD-11.1-sparc.iso", archs["sparc"][3])
        self.assertIn("NetBSD-11.1-sparc64.iso", archs["sparc64"][3])
        self.assertIn("fpu.iso", matrix.LEFTOVERS)

    def test_workflow_schedules_fpu(self):
        wf = open(os.path.join(HERE, "..", "..", ".github", "workflows", "sparc-lab.yml"), encoding="utf-8").read()
        self.assertIn('- cron: "17 1 * * 3"', wf)
        self.assertIn("(github.event.schedule == '17 1 * * 3' && 'fpu')", wf)
        self.assertIn("          - fpu\n", wf)


class Cd(unittest.TestCase):
    def test_make_cd_checks_comp_and_sources(self):
        comp = b"comp set"
        sums = f"SHA512 (comp.tgz) = {hashlib.sha512(comp).hexdigest()}\n".encode()
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "other-os", "src")  # the default: src next to ISO
            os.makedirs(src)
            for name in fpu_sources.SOURCES:
                open(os.path.join(src, name), "wb").close()
            v = {"ARCH": "sparc", "ISO": os.path.join(d, "other-os", "x.iso"), "SRC": ""}
            files = {"/sparc/binary/sets/SHA512": sums, "/sparc/binary/sets/comp.tgz": comp}
            made = []
            with mock.patch.object(fpu, "isoinfo", lambda iso, path: files[path]), \
                    mock.patch.object(fpu.fetch_media, "checked", lambda path, name: made.append(name)), \
                    mock.patch.object(fpu.subprocess, "run",
                                      lambda cmd, check: made.append(sorted(os.listdir(cmd[-1])))):
                self.assertEqual(fpu.make_cd(v, d), os.path.join(d, "fpu.iso"))
            self.assertEqual(made[:len(fpu_sources.SOURCES)], list(fpu_sources.SOURCES))
            self.assertEqual(made[-1], sorted(["comp.tgz", "fpu.sh", "fpq.c", *fpu_sources.SOURCES]))
            files["/sparc/binary/sets/comp.tgz"] = b"another"
            with mock.patch.object(fpu, "isoinfo", lambda iso, path: files[path]):
                with self.assertRaises(SystemExit):
                    fpu.make_cd(v, d)


class Counts(unittest.TestCase):
    V = {"GMP_TESTS": "177", "MPFR_TESTS": "190"}

    def test_pass(self):
        m = FakeMachine()
        fpu.check_counts(m, self.V, "gmp", "FPU-COUNT gmp PASS=177 SKIP=1 XFAIL=0 FAIL=0 XPASS=0 ERROR=0\n", 0)
        self.assertEqual(m.metrics["gmp"]["PASS"], 177)

    def test_fail_skipped_or_missing(self):
        for out, rc in (("FPU-COUNT gmp PASS=176 SKIP=1 XFAIL=0 FAIL=1 XPASS=0 ERROR=0\nFPU-BAD FAIL t-x.trs\n", 0),
                        ("FPU-COUNT gmp PASS=170 SKIP=1 XFAIL=0 FAIL=0 XPASS=0 ERROR=0\n", 0),
                        ("FPU-COUNT gmp PASS=177 SKIP=1 XFAIL=0 FAIL=0 XPASS=0 ERROR=0\n", 2),
                        ("no counts\n", 0)):
            with self.assertRaises(AssertionError):
                fpu.check_counts(FakeMachine(), self.V, "gmp", out, rc)


if __name__ == "__main__":
    unittest.main()
