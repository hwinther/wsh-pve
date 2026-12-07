"""lemu_summary.py: the per-guest table from a lemu-* matrix run and the report around it, on made-up
case directories (no QEMU)."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import lemu_summary  # noqa: E402
import matrix  # noqa: E402


def case(runs, name, code, status="passed", metrics=None, steps=""):
    d = os.path.join(runs, name)
    os.makedirs(d)
    with open(os.path.join(d, "result.json"), "w", encoding="utf-8") as f:
        json.dump({"code": code, "status": status, "metrics": metrics or {}}, f)
    with open(os.path.join(d, "steps.log"), "w", encoding="utf-8") as f:
        f.write(steps)


class Matrices(unittest.TestCase):
    def test_case_names(self):
        for suite in ("sun4u", "sun4m"):
            for name, *_ in matrix.MATRICES[f"lemu-{suite}"]:
                self.assertRegex(name, r"^.+-(boot|idle|noidle)$")

    def test_needs_are_guests(self):
        guests = lemu_summary.guests("sun4u")
        for g in matrix.LEMU_NEEDS:
            self.assertIn(g, guests)
            self.assertIn("needs OpenBIOS patch", matrix.LEMU_NEEDS[g])
            self.assertIn(f"{g}-idle", matrix.SKIP)


class LabTable(unittest.TestCase):
    def test_rows(self):
        with tempfile.TemporaryDirectory() as runs:
            login = "[  10.0s] step 1: login prompt\n"
            case(runs, "netbsd111-sun4u-boot", 0, steps=login)
            case(runs, "netbsd111-sun4u-idle", 0, metrics={"cpu_pct": 4.2}, steps=login)
            case(runs, "netbsd111-sun4u-noidle", 1, "error: AssertionError: host CPU use 50%\nscreen", {"cpu_pct": 50.0},
                 login)
            case(runs, "sol9-sun4u-boot", 3, "error: AssertionError: failure text before the login prompt")
            table = lemu_summary.lab_table("sun4u", runs)
        rows = {r.split(" | ")[0].strip("| "): r for r in table.splitlines()[2:]}
        self.assertIn("| netbsd111-sun4u | yes | yes | 4.2% | 50.0% (**FAIL**) | noidle: error: AssertionError: host CPU "
                      "use 50% |", table)
        self.assertNotIn("screen", table)
        self.assertIn("| **no** | **no** | skipped | skipped | needs OpenBIOS patch 0003", rows["sol9-sun4u"])
        self.assertIn("| - | - | - | - |", rows["debian7-sun4u"])  # didn't run

    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "versions.txt"), "w", encoding="utf-8") as f:
                f.write("branch: feat/x\ncommit: 0123456789abcdef\nfirmware: aa  openbios-sparc64\n")
            with open(os.path.join(d, "lab.md"), "w", encoding="utf-8") as f:
                f.write("| Guest |\n")
            os.makedirs(os.path.join(d, "free"))
            with open(os.path.join(d, "free", "netbsd93-sparc.json"), "w", encoding="utf-8") as f:
                json.dump({"guest": "netbsd93-sparc", "test": "install", "result": "success", "status": ""}, f)
            a = type("A", (), {"branch": "feat/x", "versions": os.path.join(d, "versions.txt"), "suite": "sun4u",
                               "lab": os.path.join(d, "lab.md"), "free": os.path.join(d, "free")})
            out = lemu_summary.report(a)
        self.assertIn("`feat/x` at 0123456789ab", out)
        self.assertIn("stock OpenBIOS", out)
        self.assertIn("| netbsd93-sparc | install | pass |", out)
        self.assertIn("firmware: aa  openbios-sparc64", out)


if __name__ == "__main__":
    unittest.main()
