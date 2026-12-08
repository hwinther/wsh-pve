"""lemu_summary.py: the per-guest table from lemu-* matrix runs of a branch and master, and the report
around it with the drift warning, on made-up case directories (no QEMU)."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import lemu_summary  # noqa: E402
import matrix  # noqa: E402

LOGIN = "[  10.0s] step 1: login prompt\n"


def case(runs, name, code, status="passed", metrics=None, steps=""):
    d = os.path.join(runs, name)
    os.makedirs(d)
    with open(os.path.join(d, "result.json"), "w", encoding="utf-8") as f:
        json.dump({"code": code, "status": status, "metrics": metrics or {}}, f)
    with open(os.path.join(d, "steps.log"), "w", encoding="utf-8") as f:
        f.write(steps)


def versions(role, ref, commit, drift="identical", fork="1" * 40, upstream="1" * 40):
    return (f"role: {role}\nref: {ref}\ncommit: {commit}\nfirmware: aa  openbios-sparc64\n"
            f"fork master: {fork} (hwinther/lemu)\nupstream master: {upstream} (tenox7/lemu)\n"
            f"fork vs upstream: {drift}\n")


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

    def test_sun4m_solaris_boots(self):
        sun4m = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4m"]}
        for g in ("sol26", "sol251", "sol7", "sol8", "sol9"):
            scenario, disk, iso, variables = sun4m[f"{g}-ss5-boot"]
            self.assertEqual((scenario, disk, iso), ("solaris-boot-disk.py", f"install-{g}-ss5.raw", None))
            self.assertEqual(variables["ROOT_PASSWORD"], matrix.LEMU_PW["PASSWORD"])
            self.assertNotIn("BIOS", variables)  # LEMU's own OpenBIOS: no Sun PROM

    def test_sun4m_more_boots(self):
        """SunOS 4.1.4 and the SuperSPARC machines: only in lemu-sun4m, each with the short login wait."""
        sun4m = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4m"]}
        want = {"sunos414-ss5-boot": ("sunos-boot-disk.py", "install-sunos414-ss5.raw", "SS-5", "openbios-sparc32"),
                "sol26-ss10-boot": ("solaris-boot-disk.py", "install-sol26-ss10.raw", "SS-10", "openbios-sparc32"),
                "sol26-ss20-boot": ("solaris-boot-disk.py", "install-sol26-ss20.raw", "SS-20", "openbios-sparc32"),
                "sol26-ss20prom-boot": ("solaris-boot-disk.py", matrix.SOL26SS20PROM, "SS-20", "ss20_v2.25_rom")}
        sun4u = {name for name, *_ in matrix.MATRICES["lemu-sun4u"]}
        for name, (scenario, disk, machine, bios) in want.items():
            got, d, iso, variables = sun4m[name]
            self.assertEqual((got, d, iso), (scenario, disk, None))
            self.assertEqual(variables.get("MACHINE", "SS-5"), machine)
            self.assertEqual(variables.get("BIOS", "openbios-sparc32"), bios)
            self.assertEqual(variables["ROOT_PASSWORD"], matrix.LEMU_PW["PASSWORD"])
            self.assertLessEqual(int(variables["LOGIN_TIMEOUT"]), 300)
            self.assertNotIn(name, sun4u)
        self.assertEqual(sun4m["sol26-ss20prom-boot"][3]["CPU"], "TI-SuperSparc-50")
        self.assertEqual([g for g in lemu_summary.guests("sun4m") if g in ("sunos414-ss5", "sol26-ss10", "sol26-ss20",
                                                                           "sol26-ss20prom")],
                         ["sunos414-ss5", "sol26-ss10", "sol26-ss20", "sol26-ss20prom"])
        with tempfile.TemporaryDirectory() as d:
            case(d, "sunos414-ss5-boot", 0, steps=LOGIN)
            case(d, "sol26-ss10-boot", 1, "error: TimeoutError: no 'console login:' within 300s\nscreen")
            table = lemu_summary.lab_table("sun4m", [("feat/x", d)])
        self.assertIn("| sunos414-ss5 | `feat/x` | yes | yes | - | n/a |  |", table)
        self.assertIn("| sol26-ss10 | `feat/x` | **no** | **no** | - | n/a | boot: error: TimeoutError: no 'console "
                      "login:' within 300s |", table)
        self.assertIn("| sol26-ss20prom | `feat/x` | - | - | - | n/a |  |", table)

    def test_sun4m_regression_in_sun4u(self):
        group, cases = matrix.LEMU_REGRESSION["sun4u"]
        self.assertEqual(group, "sun4m regression")
        sun4u = matrix.MATRICES["lemu-sun4u"]
        self.assertEqual(sun4u[-len(cases):], cases)  # the group last
        self.assertEqual({c[0] for c in cases}, {n for n, *_ in matrix.MATRICES["lemu-sun4m"]
                                                 if n.endswith("-ss5-boot") and n.startswith("sol")})
        self.assertEqual(lemu_summary.regression("sun4m"), {})
        with tempfile.TemporaryDirectory() as d:
            case(d, "sol8-ss5-boot", 0, steps=LOGIN)
            table = lemu_summary.lab_table("sun4u", [("feat/x", d)])
        rows = table.splitlines()[2:]
        self.assertIn("| sol8-ss5 (sun4m regression) | `feat/x` | yes | yes | - | n/a |  |", rows)
        self.assertTrue(rows[-1].startswith("| sol9-ss5 (sun4m regression) |"))
        self.assertTrue(rows[0].startswith("| netbsd111-sun4u | `feat/x` |"))


class LabTable(unittest.TestCase):
    def test_rows_per_ref(self):
        with tempfile.TemporaryDirectory() as d:
            branch, master = os.path.join(d, "branch"), os.path.join(d, "master")
            case(branch, "netbsd111-sun4u-boot", 0, steps=LOGIN)
            case(branch, "netbsd111-sun4u-idle", 0, metrics={"cpu_pct": 4.2}, steps=LOGIN)
            case(branch, "netbsd111-sun4u-noidle", 1, "error: AssertionError: host CPU use 50%\nscreen",
                 {"cpu_pct": 50.0}, LOGIN)
            case(branch, "sol9-sun4u-boot", 3, "error: AssertionError: before the login prompt: panic")
            case(master, "netbsd111-sun4u-boot", 0, steps=LOGIN)
            case(master, "netbsd111-sun4u-idle", 1, "error: AssertionError: no 'NetBSD idle loop' in trace.log",
                 {"cpu_pct": 99.0}, LOGIN)
            table = lemu_summary.lab_table("sun4u", [("feat/x", branch), ("master", master)])
        lines = table.splitlines()
        self.assertIn("| Guest | Ref | Boot | Login |", lines[0])
        body = lines[2:]
        # each guest's rows together, the branch first
        self.assertTrue(body[0].startswith("| netbsd111-sun4u | `feat/x` |"))
        self.assertTrue(body[1].startswith("| netbsd111-sun4u | `master` |"))
        self.assertIn("| yes | yes | 4.2% | 50.0% (**FAIL**) | noidle: error: AssertionError: host CPU use 50% |", body[0])
        self.assertIn("| yes | yes | 99.0% (**FAIL**) | - |", body[1])
        self.assertNotIn("screen", table)
        sol9 = [r for r in body if r.startswith("| sol9-sun4u | `feat/x`")][0]
        self.assertIn("| **no** | **no** | skipped | skipped | needs OpenBIOS patch 0003", sol9)
        deb7 = [r for r in body if r.startswith("| debian7-sun4u | `master`")][0]
        self.assertIn("| - | - | - | - |", deb7)  # didn't run
        self.assertEqual(len(body), 2 * len(lemu_summary.guests("sun4u")))

    def test_login_retried_note(self):
        with tempfile.TemporaryDirectory() as d:
            runs = os.path.join(d, "branch")
            case(runs, "netbsd111-sun4u-boot", 0, metrics={"login_retried": 1}, steps=LOGIN)
            case(runs, "netbsd111-sun4u-idle", 0, metrics={"cpu_pct": 4.2}, steps=LOGIN)
            case(runs, "netbsd111-sun4u-noidle", 1, "error: AssertionError: host CPU use 50%",
                 {"cpu_pct": 50.0, "login_retried": 1}, LOGIN)
            table = lemu_summary.lab_table("sun4u", [("feat/x", runs)])
        row = [r for r in table.splitlines() if r.startswith("| netbsd111-sun4u |")][0]
        # still a pass; only passed cases count as retried (a failed one has its status)
        self.assertIn("| yes | yes | 4.2% | 50.0% (**FAIL**) | noidle: error: AssertionError: host CPU use 50%; "
                      "login retried once: boot |", row)


class Report(unittest.TestCase):
    def report(self, files, lab=True):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for name, text in files.items():
                paths.append(os.path.join(d, name))
                with open(paths[-1], "w", encoding="utf-8") as f:
                    f.write(text)
            with open(os.path.join(d, "lab.md"), "w", encoding="utf-8") as f:
                f.write("| Guest |\n")
            os.makedirs(os.path.join(d, "free"))
            for role in ("master", "branch"):
                with open(os.path.join(d, "free", f"{role}-netbsd93-sparc.json"), "w", encoding="utf-8") as f:
                    json.dump({"guest": "netbsd93-sparc", "role": role, "test": "install", "result": "success",
                               "status": ""}, f)
            a = type("A", (), {"branch": "feat/x", "versions": paths, "suite": "sun4u",
                               "lab": os.path.join(d, "lab.md") if lab else None, "free": os.path.join(d, "free")})
            return lemu_summary.report(a)

    def test_in_sync(self):
        out = self.report({"versions-branch.txt": versions("branch", "feat/x", "0123456789abcdef"),
                           "versions-master.txt": versions("master", "master", "1" * 40)})
        self.assertNotIn("WARNING", out)
        self.assertTrue(out.startswith("## hwinther/lemu `feat/x` at 0123456789ab"))
        self.assertIn("(the same commit)", out)
        self.assertIn("stock OpenBIOS", out)
        free = out.split("### Free guests")[1]
        self.assertLess(free.index("| netbsd93-sparc | `feat/x` |"), free.index("| netbsd93-sparc | `master` |"))
        builds = out.split("### Builds")[1]
        self.assertLess(builds.index("ref: feat/x"), builds.index("ref: master"))

    def test_drift_warning_first(self):
        drift = dict(drift="behind 233, ahead 0", fork="3" * 40, upstream="7" * 40)
        out = self.report({"versions-branch.txt": versions("branch", "feat/x", "0" * 40, **drift),
                           "versions-master.txt": versions("master", "master", "3" * 40, **drift)})
        first = out.splitlines()[:2]
        self.assertEqual(first[0], "> [!WARNING]")
        self.assertIn("233 commits behind and 0 ahead of tenox7/lemu master (777777777777): sync the fork before "
                      "quoting this table", first[1])

    def test_drift_not_counted(self):
        out = self.report({"versions-master.txt": versions(
            "master", "master", "3" * 40, drift="differs (not counted: the compare API failed)")}, lab=False)
        self.assertTrue(out.startswith("> [!WARNING]"))
        self.assertIn("different from (differs (not counted", out)
        self.assertIn("## hwinther/lemu `feat/x` at 333333333333", out)


    def test_no_build(self):
        # Both builds failed: no versions.txt, and the workflow passes its glob unexpanded
        with tempfile.TemporaryDirectory() as d:
            a = type("A", (), {"branch": "feat/x", "suite": "sun4u", "lab": None,
                               "versions": [os.path.join(d, "versions-*.txt")], "free": os.path.join(d, "free")})
            out = lemu_summary.report(a)
        self.assertTrue(out.startswith("## hwinther/lemu `feat/x` in the wsh-pve sparc lab"))
        self.assertIn("no build finished", out)
        self.assertIn("(no results)", out)

if __name__ == "__main__":
    unittest.main()
