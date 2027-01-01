"""lemu_summary.py: the per-guest table from lemu-* matrix runs of a branch and master, and the report
around it with the drift warning, on made-up case directories (no QEMU)."""
import json
import os
import re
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
        for name, *_ in matrix.MATRICES["lemu-sun4m-audio"]:
            self.assertRegex(name, r"^.+-audio$")

    def test_audio_suite(self):
        """Solaris 8 and 9 on stock OpenBIOS and Solaris 8 on ss5.bin, each opening /dev/audio once with the
        console check; the audio cases are only in this suite, and the other cases have no SERIAL_FAIL."""
        audio = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4m-audio"]}
        want = {"sol8-ss5-audio": ("install-sol8-ss5.raw", "openbios-sparc32"),
                "sol9-ss5-audio": ("install-sol9-ss5.raw", "openbios-sparc32"),
                "sol8-ss5prom-audio": ("install-sol8-ss5-prom.raw", "ss5.bin")}
        self.assertEqual(list(audio), list(want))
        for name, (disk, bios) in want.items():
            scenario, d, iso, variables = audio[name]
            self.assertEqual((scenario, d, iso), ("solaris-boot-disk.py", disk, None))
            self.assertEqual(variables.get("BIOS", "openbios-sparc32"), bios)
            self.assertEqual(variables["SERIAL_FAIL"], "Couldn't set value")
            self.assertIn("> /dev/audio", variables["MORE_COMMANDS"])
            self.assertNotIn("SOUND", variables)  # no tone: it hangs on LEMU master
            self.assertEqual(variables["ROOT_PASSWORD"], matrix.LEMU_PW["PASSWORD"])
        for suite in ("sun4u", "sun4m"):
            for name, _, _, _, variables in matrix.MATRICES[f"lemu-{suite}"]:
                self.assertNotIn("SERIAL_FAIL", variables, name)
        self.assertTrue(lemu_summary.audio("sun4m-audio"))
        self.assertFalse(lemu_summary.audio("sun4m"))
        self.assertFalse(lemu_summary.audio(""))

    def test_sound_and_stopa_suites(self):
        """The serial-console playback cases with the short login wait (no CD: the lab job mounts only the
        disks; no record-* case: LEMU's APC doesn't record; only the SunOS and Solaris guests: Red Hat 6.2's
        close needs pve-qemu wsh/0339), and all the Stop-A cases (LEMU has wsh/0141 for the serial breaks); a
        row per case."""
        sound = matrix.MATRICES["lemu-sun4m-sound"]
        self.assertEqual([c[0] for c in sound],
                         [c[0] for c in matrix.MATRICES["sound"]
                          if c[3] is None and not c[4].get("RECORD") and c[1] in matrix.LEMU_LOGIN_WAIT])
        self.assertIn("sound-redhat62-openbios-ss5", [c[0] for c in matrix.MATRICES["sound"]])
        self.assertNotIn("sound-redhat62-openbios-ss5", [c[0] for c in sound])
        self.assertTrue(any(c[0].startswith("record-") for c in matrix.MATRICES["sound"]))
        self.assertIn("sound-sol8-openbios-ss5", [c[0] for c in sound])
        for name, scenario, disk, iso, variables in sound:
            self.assertIsNone(iso, name)
            self.assertEqual(variables["SOUND"], "1")
            self.assertIn("LOGIN_TIMEOUT", variables)
        stopa = matrix.MATRICES["lemu-sun4m-stopa"]
        self.assertIn("stopa-sol26-console-openbios-ss5", [c[0] for c in stopa])
        self.assertEqual(stopa, matrix.MATRICES["stopa"])
        self.assertIn("stopa-sol26-break-openbios-ss5", [c[0] for c in stopa])
        for name, scenario, disk, iso, variables in stopa:
            self.assertIsNone(iso, name)
        for suite in ("sun4m-sound", "sun4m-stopa"):
            self.assertTrue(lemu_summary.per_case(suite))
            self.assertFalse(lemu_summary.audio(suite))
        self.assertFalse(lemu_summary.per_case("sun4m-audio"))

    def test_linux_idle_suite(self):
        """One stored disk per Linux idle matcher on the SS-5, each idle with linux-idle on (traced, below 10%)
        and off (above 80%); the guest table with the option named in the off column."""
        guests = lemu_summary.guests("sun4m-linux-idle")
        self.assertEqual(list(guests), ["redhat52-ss5", "redhat60-ss5", "redhat62-ss5", "debian40-ss20"])
        for g, cases in guests.items():
            self.assertEqual(set(cases), {"idle", "noidle"}, g)
        loops = {}
        for name, scenario, disk, iso, variables in matrix.MATRICES["lemu-sun4m-linux-idle"]:
            self.assertEqual((scenario, iso), ("idle.py", None), name)
            machine = "SS-20" if name.startswith("debian40") else "SS-5"
            self.assertEqual(disk, f"install-{name.rsplit('-', 1)[0]}.raw")
            self.assertEqual(variables["NOGRAPHIC"], "1")
            # 2.6.18 idles through the APC unless told not to: pm_idle NULL only with apc=noidle
            self.assertEqual(variables.get("SILO", ""), "Linux apc=noidle" if machine == "SS-20" else "")
            if name.endswith("-noidle"):
                self.assertEqual((variables["MACHINE"], variables["CPU_ABOVE"]), (f"{machine},linux-idle=off", "80"))
                self.assertNotIn("TRACE_EXPECT", variables)
            else:
                self.assertEqual((variables["TRACE"], variables["CPU_BELOW"]), ("sparc_linux_idle_match*", "10"))
                self.assertEqual(variables["MACHINE"], machine)  # the option's default: on
                loops[name] = variables["TRACE_EXPECT"]
        self.assertEqual(loops["redhat52-ss5-idle"], "Linux 2.0 idle loop")
        self.assertRegex("Linux 2.6.18 idle loop: need_resched wait at 0xf0014a5c", loops["debian40-ss20-idle"])
        self.assertFalse(lemu_summary.per_case("sun4m-linux-idle"))
        self.assertIn("linux-idle=off", lemu_summary.IDLE_OFF["sun4m-linux-idle"])

    def test_escc_pace_suite(self):
        """The Red Hat 5.1 and 5.2 installers from the tree ISOs, paced through EXTRA and unpaced with the trap
        as the expected failure; a row per case."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4m-escc-pace"]}
        self.assertEqual(list(cases), ["redhat51-installer-paced", "redhat51-installer-unpaced",
                                       "redhat52-installer-paced", "redhat52-installer-unpaced"])
        for name, (scenario, disk, iso, variables) in cases.items():
            rel = variables["RELEASE"]
            self.assertEqual((scenario, disk, iso), ("redhat-old-installer.py", None, matrix.RHTREE.format(rel)))
            self.assertEqual(variables["TX_PACE_NS"], "0")  # not the scenario's default for 5.x
            if name.endswith("-paced"):
                self.assertEqual(variables["EXTRA"], "-global escc.tx-pace-ns=100000")
                self.assertNotIn("XFAIL", variables)
            else:
                self.assertNotIn("EXTRA", variables)
                self.assertRegex("qemu: fatal: Trap 0x29 (Data Access Error) while interrupts disabled",
                                 variables["XFAIL"])
        self.assertTrue(lemu_summary.per_case("sun4m-escc-pace"))
        self.assertFalse(lemu_summary.audio("sun4m-escc-pace"))

    def test_linktoggle_suite(self):
        """The solaris10 matrix's link-toggle case from the DVD, under OpenBoot 3.31 and under OpenBIOS; a row per
        case, and a hang on a ref without the fixes is that case's FAIL with the next case still shown."""
        lab = {name: rest for name, *rest in matrix.MATRICES["solaris10"]}["sol10-linktoggle-sparc64"]
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4u-linktoggle"]}
        self.assertEqual(list(cases), ["sol10-linktoggle-obp", "sol10-linktoggle-openbios"])
        for name, (scenario, disk, iso, variables) in cases.items():
            self.assertEqual((scenario, disk, iso), tuple(lab[:3]))
            self.assertEqual((scenario, iso), ("sparc64-link-toggle.py", matrix.SOL10_DVD))
            self.assertEqual(variables["MEM"], "1024")
            self.assertNotIn("XFAIL", variables)  # master's hang is the baseline, not a pass
            self.assertNotIn("NIC", variables)  # the sunhme, or the test means nothing
        self.assertEqual(cases["sol10-linktoggle-obp"][3]["BIOS"], "ultra5-obp-3.31.bin")
        self.assertNotIn("BIOS", cases["sol10-linktoggle-openbios"][3])  # _sparc64's openbios-sparc64
        self.assertTrue(lemu_summary.per_case("sun4u-linktoggle"))
        self.assertFalse(lemu_summary.audio("sun4u-linktoggle"))
        with tempfile.TemporaryDirectory() as d:
            branch, master = os.path.join(d, "branch"), os.path.join(d, "master")
            for name in cases:
                case(branch, name, 0, metrics={"link_changes": 8})
            case(master, "sol10-linktoggle-obp", 1,
                 "error: AssertionError: the console stopped answering after link change 1 of 8\nlog")
            case(master, "sol10-linktoggle-openbios", 1, "case timed out after 3600s")
            table = lemu_summary.lab_table("sun4u-linktoggle",
                                           [("feat/sun4u-sabre-ino", branch), ("master", master)])
        body = table.splitlines()[2:]
        self.assertEqual([r.split(" | ")[0] for r in body], ["| sol10-linktoggle-obp"] * 2
                         + ["| sol10-linktoggle-openbios"] * 2)
        self.assertIn("| sol10-linktoggle-obp | `feat/sun4u-sabre-ino` | pass |", table)
        self.assertIn("| sol10-linktoggle-obp | `master` | **FAIL** | error: AssertionError: the console stopped "
                      "answering after link change 1 of 8 |", table)
        self.assertIn("| sol10-linktoggle-openbios | `master` | **FAIL** | case timed out after 3600s |", table)

    def test_record_dbri_bpp_plan9_suites(self):
        """The four suites for the CS4231 capture, DBRI, SS-10 bpp and FPop1 branches: each a non-empty subset of
        the lab's own matrix (same scenario, disk and CD), stored disks or the Plan 9 CD only, a row per case, and
        no case that needs one of our OpenBIOS patches LEMU lacks (0052's DBRI node, 0050's cg3 name)."""
        sources = {"sun4m-record": "sound", "sun4m-dbri": "sound-dbri", "ss10-bpp": "machines", "plan9": "plan9"}
        for suite, source in sources.items():
            cases = matrix.MATRICES[f"lemu-{suite}"]
            self.assertTrue(cases, suite)
            lab = {name: rest for name, *rest in matrix.MATRICES[source]}
            self.assertEqual(len({c[0] for c in cases}), len(cases), suite)
            for name, scenario, disk, iso, variables in cases:
                self.assertIn(name, lab, suite)
                self.assertEqual((scenario, disk, iso), tuple(lab[name][:3]), name)
                # the lab's variables, with at most a shorter login wait
                self.assertEqual({k: v for k, v in variables.items() if k != "LOGIN_TIMEOUT"},
                                 {k: v for k, v in lab[name][3].items() if k != "LOGIN_TIMEOUT"}, name)
                self.assertNotIn("openbios-ss10", name)
                self.assertNotIn("openbios-ss20", name)
                self.assertNotIn(variables.get("VGA"), ("cg3", "cg6"), name)
                if suite != "sun4m-record":
                    self.assertIn(variables.get("BIOS", "ss10_v2.25_rom" if suite == "plan9" else None),
                                  matrix.SUN_PROMS, name)
            self.assertTrue(lemu_summary.per_case(suite), suite)
            self.assertFalse(lemu_summary.audio(suite), suite)
        record = [c[0] for c in matrix.MATRICES["lemu-sun4m-record"]]
        self.assertEqual(set(record), {c[0] for c in matrix.MATRICES["sound"] if c[4].get("RECORD")}
                         | {"sound-redhat62-openbios-ss5"})
        self.assertIn("record-sol26-openbios-ss5-v100", record)
        for name, scenario, _, _, variables in matrix.MATRICES["lemu-sun4m-record"]:
            self.assertEqual(variables.get("LOGIN_TIMEOUT"),
                             matrix.LEMU_LOGIN_WAIT.get(scenario, {}).get("LOGIN_TIMEOUT"), name)
        dbri = {name: variables for name, _, _, _, variables in matrix.MATRICES["lemu-sun4m-dbri"]}
        self.assertEqual(set(dbri), {c[0] for c in matrix.MATRICES["sound-dbri"]
                                     if re.search(r"-ss(10prom-ss10|20prom-ss20)(-|$)", c[0])})
        self.assertIn("record-sol26-ss10prom-ss10", dbri)
        self.assertIn("record-sol26-ss20prom-ss20-mic-unplugged", dbri)
        self.assertEqual(dbri["sound-sol8-ss10prom-ss10"]["LOGIN_TIMEOUT"], "600")  # a reconfiguration boot
        self.assertEqual(dbri["sound-sol26-ss20prom-ss20"]["LOGIN_TIMEOUT"], "300")
        self.assertEqual([c[0] for c in matrix.MATRICES["lemu-ss10-bpp"]],
                         ["sol26-disk-ss10prom-ss10", "netbsd111-disk-ss10prom-ss10"])
        self.assertEqual([c[0] for c in matrix.MATRICES["lemu-plan9"]],
                         ["plan9-2e-cd-ss10prom-ss10", "plan9-2e-disk-ss10prom-ss10", "plan9-2e-cd-awk-ss10prom-ss10"])
        self.assertEqual(matrix.MATRICES["lemu-plan9"],
                         [c for c in matrix.MATRICES["plan9"] if c[0] in matrix.LEMU_PLAN9_CASES])

    def test_openbios_patch_suites(self):
        """The suites for LEMU branches with our OpenBIOS patches: plan9-cg3 (0050, the cg3 and the cg6 control
        under the SS-10 PROM), sun4m-dbri-openbios (0052, the -openbios- cases of sound-dbri) and sun4u-tick
        (0049, 20 NetBSD sun4u boots under OpenBIOS that fail on the early tick panic); a row per case."""
        plan9 = {name: rest for name, *rest in matrix.MATRICES["plan9"]}
        cg3 = matrix.MATRICES["lemu-plan9-cg3"]
        self.assertEqual(sorted(c[0] for c in cg3),
                         ["plan9-2e-cd-8half-cg3-ss10prom-ss10", "plan9-2e-cd-8half-cg6-ss10prom-ss10"])
        for name, *rest in cg3:
            self.assertEqual(rest, plan9[name], name)
        sound = {name: rest for name, *rest in matrix.MATRICES["sound-dbri"]}
        dbri = matrix.MATRICES["lemu-sun4m-dbri-openbios"]
        self.assertEqual({c[0] for c in dbri}, {n for n, r in sound.items() if "-openbios-ss" in n and r[2] is None})
        self.assertIn("sound-sol26-openbios-ss10", {c[0] for c in dbri})
        self.assertIn("record-netbsd111-openbios-ss20", {c[0] for c in dbri})
        for name, scenario, disk, iso, variables in dbri:
            self.assertEqual((scenario, disk, iso), tuple(sound[name][:3]), name)
            self.assertNotIn(variables.get("BIOS"), matrix.SUN_PROMS, name)
        tick = matrix.MATRICES["lemu-sun4u-tick"]
        self.assertEqual(len(tick), matrix.LEMU_TICK_BOOTS)
        self.assertEqual(len({c[0] for c in tick}), len(tick))
        for name, scenario, disk, iso, variables in tick:
            self.assertEqual((scenario, disk, iso), ("sparc64-boot-disk.py", "install-netbsd111-sparc64.raw", None))
            self.assertNotIn("BIOS", variables, name)
            self.assertRegex("cpu0: data fault: pc=1011984 rpc=1 addr=0", variables["FAIL"])
            self.assertRegex("kernel trap 30", variables["FAIL"])
        for suite in ("plan9-cg3", "sun4m-dbri-openbios", "sun4u-tick"):
            self.assertTrue(lemu_summary.per_case(suite), suite)
            self.assertFalse(lemu_summary.audio(suite), suite)

    def test_idle_old_suite(self):
        """Solaris 2.6 and 2.5.1 on sun4u and 2.2 Generic on the SS-10, idle with the halt on and off, on the ref's
        own firmware; the trace must name the kernel's own loop. The summary says what master is expected to do,
        and the sun4u and sun4m suites don't have these guests."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-idle-old"]}
        self.assertEqual(list(cases), ["sol26-sun4u-boot", "sol26-sun4u-idle", "sol26-sun4u-noidle",
                                       "sol251-sun4u-boot", "sol251-sun4u-idle", "sol251-sun4u-noidle",
                                       "sol22-ss10-idle", "sol22-ss10-noidle"])
        traced = {"sol26-sun4u": "Solaris 2.6", "sol251-sun4u": "Solaris 2.5.1", "sol22-ss10": "Solaris 2.2 Generic"}
        for guest, kernel in traced.items():
            scenario, disk, iso, on = cases[f"{guest}-idle"]
            self.assertEqual((disk, iso), (f"install-{guest}.raw", None))
            self.assertEqual(on["CPU_BELOW"], "10")
            self.assertRegex(f"{kernel} idle loop: call at 0x100378f4", on["TRACE_EXPECT"])
            for other in ("Solaris", "Solaris 7/8", "Solaris 2.2", "Solaris 2x6", *(set(traced.values()) - {kernel})):
                self.assertNotRegex(f"{other} idle loop: call at 0x100378f4", on["TRACE_EXPECT"])
            off = cases[f"{guest}-noidle"][3]
            self.assertIn("-halt=off" if guest.endswith("sun4u") else "solaris-idle=off", off["MACHINE"])
            self.assertEqual(off["CPU_ABOVE"], "80")
        for name, (_, _, _, variables) in cases.items():
            self.assertNotIn("BIOS", variables, name)  # the ref's OpenBIOS
            self.assertNotIn("XFAIL", variables, name)  # master's failure is the baseline, not a pass
        lab = {name: rest for name, *rest in matrix.MATRICES["idle"]}
        self.assertEqual(cases["sol22-ss10-idle"], lab["sol22-idle-ss10"])
        self.assertEqual(cases["sol22-ss10-noidle"], lab["sol22-noidle-spins-ss10"])
        others = {name for suite in ("sun4u", "sun4m") for name, *_ in matrix.MATRICES[f"lemu-{suite}"]}
        self.assertFalse(others & set(cases))
        self.assertFalse(lemu_summary.per_case("idle-old"))
        with tempfile.TemporaryDirectory() as d:
            case(d, "sol22-ss10-idle", 0, metrics={"cpu_pct": 3.1}, steps=LOGIN)
            table = lemu_summary.lab_table("idle-old", [("feat/x", d)])
        self.assertIn("`-M sun4u,idle-halt=off` or `-M SS-10,solaris-idle=off`", table.splitlines()[0])
        self.assertIn("| sol22-ss10 | `feat/x` | yes | yes | 3.1% | - |  |", table)

    def test_sun_mouse_suite(self):
        """The display matrix's two Sun mouse cases unchanged, one without the wake-up packets that must follow
        from the fourth round on, and the two pairs on sun4u; a row per case."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun-mouse"]}
        lab = {name: rest for name, *rest in matrix.MATRICES["display"] if rest[0] == "sun-mouse.py"}
        self.assertEqual(list(cases), ["sol26-disk-cg3-ss20prom-ss20-mouse", "sol26-disk-cg6-ss20prom-ss20-mouse",
                                       "sol26-disk-cg3-ss20prom-ss20-mouse-nowake", "debian7-sun4u-mouse-pairs"])
        for name, rest in lab.items():
            self.assertEqual(cases[name], rest)
        nowake = cases["sol26-disk-cg3-ss20prom-ss20-mouse-nowake"]
        self.assertEqual(nowake[:3], lab["sol26-disk-cg3-ss20prom-ss20-mouse"][:3])
        self.assertEqual((nowake[3]["WAKE"], nowake[3]["LOST_FIRST"], nowake[3]["ROUNDS"]), ("0", "3", "8"))
        scenario, disk, iso, variables = cases["debian7-sun4u-mouse-pairs"]
        self.assertEqual((scenario, disk, iso), ("sparc64-mouse-pairs.py", "install-debian7-sun4u.raw", None))
        self.assertIn("sun-keyboard=on", variables["MACHINE"])
        self.assertTrue(lemu_summary.per_case("sun-mouse"))
        self.assertIn("expected to fail", matrix.LEMU_PER_CASE["sun-mouse"])

    def test_linux_cd_suite(self):
        """Debian 3.1's and 4.0's CDs idle with the halt on (its own loop traced) and off, and 3.1's CD on ide.1."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-linux-cd"]}
        self.assertEqual(list(cases), ["debian31-sun4u-cd-idle", "debian31-sun4u-cd-noidle", "debian40-sun4u-cd-idle",
                                       "debian40-sun4u-cd-noidle", "debian31-sun4u-cd-ide1"])
        for name, (scenario, disk, iso, variables) in cases.items():
            self.assertEqual((scenario, disk), ("sparc64-linux-cd.py", None))
            self.assertIn({"debian31": "debian-31r8", "debian40": "debian-40r9"}[name.split("-")[0]], iso)
            self.assertNotIn("CD_BUS", variables)  # _sparc64's default: ide.1
        for guest, loop, other in (("debian31", "Linux 2.4", "Linux 2.6.18"), ("debian40", "Linux 2.6.18", "Linux 2.4")):
            idle, noidle = (cases[f"{guest}-sun4u-cd-{k}"][3] for k in ("idle", "noidle"))
            self.assertRegex(loop + " idle loop: call at", idle["TRACE_EXPECT"])
            self.assertNotRegex(other + " idle loop: call at", idle["TRACE_EXPECT"])
            self.assertIn("idle-halt=off", noidle["MACHINE"])
        self.assertEqual(cases["debian31-sun4u-cd-ide1"][3]["FIND_CD"], "1")
        self.assertTrue(lemu_summary.per_case("linux-cd"))

    def test_sun4u_sound_suite(self):
        """Three guests play and record under OpenBoot, as in the lab's matrix; Solaris 10 also for the rate."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4u-sound"]}
        lab = {name: rest for name, *rest in matrix.MATRICES["sound-sun4u"]}
        self.assertEqual(list(cases), [f"{what}-{guest}-obp-sun4u" for guest in ("nb111", "sol10", "debian7")
                                       for what in ("sound", "record")])
        for name, (scenario, disk, iso, variables) in cases.items():
            self.assertEqual((scenario, disk, iso), tuple(lab[name][:3]))
            self.assertIsNone(iso)
            self.assertEqual(variables["BIOS"], "ultra5-obp-3.31.bin")
            extra = {k: val for k, val in variables.items() if k not in lab[name][3]}
            self.assertEqual({**lab[name][3], **extra}, variables)
            self.assertEqual(extra, {"sound-sol10-obp-sun4u": {"SOUND_RATE_S": "30"},
                                     "sound-nb111-obp-sun4u": {"SOUND_HALF_TOL": "4.5"}}.get(name, {}))
        self.assertTrue(lemu_summary.per_case("sun4u-sound"))
        self.assertIn("missing there, not broken", matrix.LEMU_PER_CASE["sun4u-sound"])

    def test_simba_sab_suite(self):
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4u-simba-sab"]}
        self.assertEqual(list(cases), ["netbsd111-obp-save-load", "netbsd111-openbios-save-load", "netbsd111-obp-ddb"])
        self.assertEqual(cases["netbsd111-obp-save-load"][3]["BIOS"], "ultra5-obp-3.31.bin")
        self.assertNotIn("BIOS", cases["netbsd111-openbios-save-load"][3])  # _sparc64's default, the ref's OpenBIOS
        lab = {name: rest for name, *rest in matrix.MATRICES["openboot-features"]}
        self.assertEqual(cases["netbsd111-obp-ddb"], lab["netbsd111-obp-ddb"])
        self.assertTrue(lemu_summary.per_case("sun4u-simba-sab"))

    def test_sun4v_vds_suite(self):
        """The disk's own password is the scenario's default (solaris10-install-sparc64.py's), not the lab's."""
        (_, scenario, disk, iso, variables), = matrix.MATRICES["lemu-sun4v-vds"]
        self.assertEqual((scenario, disk, iso), ("sun4v-vds-stress.py", matrix.SOL10_LDOM, None))
        self.assertNotIn("PASSWORD", variables)
        with open(os.path.join(HERE, "lemu.sh"), encoding="utf-8") as f:
            self.assertRegex(f.read(), r'FIRMWARE_OPTIONAL="[^"]*\bopenbios-sun4v\b')
        self.assertIn("race", matrix.LEMU_PER_CASE["sun4v-vds"])

    def test_sun4m_smp_suite(self):
        """Every case under a Sun PROM; the soaks long enough for mpstat's second sample."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4m-smp"]}
        self.assertEqual([v["SMP"] for *_, v in cases.values()], ["1", "2", "4", "2", "4"])
        for scenario, _, _, v in cases.values():
            self.assertIn(v["BIOS"], matrix.SUN_PROMS)
            if scenario == "smp-soak.py" and v["SMP"] != "1":
                self.assertGreaterEqual(int(v["SOAK"]), 120)
        self.assertTrue(lemu_summary.per_case("sun4m-smp"))

    def test_ultra2_smp_suite(self):
        """One and two CPUs on the stored disk, the ref's own OpenBoot, LEMU's NIC name; the idle number in the row."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-ultra2-smp"]}
        scenario, disk, iso, v = cases.pop("smp-netbsd111-ultra2-2cpu")
        self.assertEqual((scenario, disk, iso), ("sparc64-smp.py", "install-netbsd111-ultra2.raw", None))
        self.assertEqual((v["GUEST"], v["SMP"], v["NIC"], v["SOAK"]), ("netbsd", "2", "hme", "180"))
        self.assertLessEqual(int(v["TIMEOUT"]), 300)  # a boot that stalls mustn't take the default 900 s
        self.assertNotIn("CPU_BELOW", v)  # NetBSD spins with two CPUs: measured, not judged
        self.assertEqual(list(cases), ["smp-sol9-ultra2-1cpu", "smp-sol9-ultra2-2cpu"])
        for name, (scenario, disk, iso, v) in cases.items():
            self.assertEqual((scenario, disk, iso), ("sparc64-smp.py", "install-sol9-ultra2.raw", None))
            self.assertEqual((name[-4], v["NIC"]), (v["SMP"], "hme"))
            self.assertLess(float(v["CPU_BELOW"]), 100)  # one CPU that spins
        with open(os.path.join(HERE, "lemu.sh"), encoding="utf-8") as f:
            self.assertRegex(f.read(), r'FIRMWARE_OPTIONAL="[^"]*\bultra2-obp-3\.25\.bin\b')
        self.assertTrue(lemu_summary.per_case("ultra2-smp"))
        with tempfile.TemporaryDirectory() as d:
            for name, res in (("smp-sol9-ultra2-1cpu", {"code": 0, "status": "passed", "metrics": {"cpu_pct": 4.4}}),
                              ("smp-sol9-ultra2-2cpu", {"code": 1, "status": "idle host CPU use 200.4% of a core",
                                                        "metrics": {"cpu_pct": 200.4, "rounds": 34, "errors": 0,
                                                                    "poweroff_s": 31.0}}),
                              ("smp-netbsd111-ultra2-2cpu", {"code": 0, "status": "passed", "metrics": {
                                  "cpus": 2, "cpu_pct": 200.1, "rounds": 80, "errors": 0, "poweroff_s": 8.5}})):
                os.makedirs(os.path.join(d, name))
                with open(os.path.join(d, name, "result.json"), "w", encoding="utf-8") as f:
                    json.dump(res, f)
            table = lemu_summary.lab_table("ultra2-smp", [("master", d)])
        self.assertIn("| smp-sol9-ultra2-1cpu | `master` | pass | idle 4.4% of a core |", table)
        self.assertIn("| smp-sol9-ultra2-2cpu | `master` | **FAIL** | idle host CPU use 200.4% of a core; load: 34 rounds, "
                      "0 wrong results; off in 31.0 s |", table)
        self.assertIn("| smp-netbsd111-ultra2-2cpu | `master` | pass | idle 200.1% of a core; CPUs: 2; load: 80 rounds, "
                      "0 wrong results; off in 8.5 s |", table)

    def test_sun4u_ffb_suite(self):
        """Three guests on the Creator3D with Sun's driver, each from its own CD, the ref's OpenBoot and FCode."""
        cases = {name: rest for name, *rest in matrix.MATRICES["lemu-sun4u-ffb"]}
        self.assertEqual({name: (scenario, disk, iso, v["PRODUCT"] if "PRODUCT" in v else None)
                          for name, (scenario, disk, iso, v) in cases.items()}, {
            "sol10-ffb-x": ("solaris-ffb-x.py", "install-sol10-sun4u.raw", matrix.SOL10_DVD, "Solaris_10/Product"),
            "sol9-ffb-opengl": ("solaris-ffb-gl.py", "install-sol9-sun4u.raw", matrix.SOL9_DVD, None),
            "sol7-ffb-x": ("solaris-ffb-x.py", "install-sol7-sun4u.raw", matrix.SOL7_CD, "Solaris_2.7/Product")})
        for _, _, _, v in cases.values():
            self.assertEqual((v["BIOS"], v["MEM"]), ("ultra5-obp-3.31.bin", "1024"))
            self.assertIn("FAIL", v)
            self.assertLessEqual(int(v["TIMEOUT"]), 900)
        self.assertEqual(cases["sol10-ffb-x"][3]["XTESTS"], "poly move")
        self.assertTrue(lemu_summary.per_case("sun4u-ffb"))

    def test_device_fcode_is_the_refs(self):
        """The ref's FCode of the Creator3D and the sunhme, or none: the lab image's copies go before the COPY."""
        with open(os.path.join(HERE, "lemu.sh"), encoding="utf-8") as f:
            names = re.search(r'FIRMWARE_OWN="([^"]*)"', f.read()).group(1).split()
        self.assertEqual(names, ["QEMU,ffb.bin", "QEMU,hme.bin"])
        with open(os.path.join(HERE, "lemu.Dockerfile"), encoding="utf-8") as f:
            dockerfile = f.read()
        removed = dockerfile.index("RUN rm -f " + " ".join(f"/usr/share/kvm/{n}" for n in names))
        self.assertLess(removed, dockerfile.index("COPY firmware/"))

    def test_sun4u_ffb_rows(self):
        """What each case counted, and a ref whose sun4u has no such card."""
        with tempfile.TemporaryDirectory() as d:
            branch, master = os.path.join(d, "branch"), os.path.join(d, "master")
            case(branch, "sol10-ffb-x", 0, metrics={
                "poly_differ_8": 0, "poly_differ_24": 0, "lines_differ_8": 46, "lines_differ_24": 46,
                "move_frames": 200, "move_bad": 1})
            case(branch, "sol9-ffb-opengl", 0, metrics={"oic_frames": 160, "oic_seconds": 4.71, "oic_fps": 33.96})
            case(branch, "sol7-ffb-x", 1, "timed out: no Xsun")
            for name, *_ in matrix.MATRICES["lemu-sun4u-ffb"]:
                os.makedirs(os.path.join(master, name))
                with open(os.path.join(master, name, "qemu.stderr"), "w", encoding="utf-8") as f:
                    f.write("qemu-system-sparc64: unknown vga type: ffb\n")
            table = lemu_summary.lab_table("sun4u-ffb", [("feat/ffb", branch), ("master", master)])
        self.assertIn("| sol10-ffb-x | `feat/ffb` | pass | polygons that differ: 0 and 0; lines (known) that differ: "
                      "46 and 46; window moved: 1 of 200 pictures wrong |", table)
        self.assertIn("| sol9-ffb-opengl | `feat/ffb` | pass | OpenGL: 160 frames in 4.71 s (33.96 a second) |", table)
        self.assertIn("| sol7-ffb-x | `feat/ffb` | **FAIL** | timed out: no Xsun |", table)
        self.assertEqual(table.count("| `master` | **FAIL** | unknown vga type: ffb |"), 3)

    def test_workflow_options(self):
        """Every lemu-* matrix is a choice of the workflow's suite input, and nothing else is."""
        path = os.path.join(HERE, "..", "..", ".github", "workflows", "sparc-lab-lemu.yml")
        if not os.path.exists(path):
            self.skipTest("no .github next to e2e (the lab image)")
        with open(path, encoding="utf-8") as f:
            options = re.search(r"\n +options:\n((?: +- \S+\n)+)", f.read()).group(1)
        self.assertEqual(set(re.findall(r"- (\S+)", options)),
                         {m[len("lemu-"):] for m in matrix.MATRICES if m.startswith("lemu-")})

    def test_expected_failure(self):
        xfail = matrix.ESCC_TRAP
        trap = {"code": 1, "status": "QEMU exited with 1: Trap 0x29 (Data Access Error) while interrupts disabled"}
        self.assertEqual(matrix.expected_failure(trap, xfail)["code"], 0)
        self.assertTrue(matrix.expected_failure(trap, xfail)["status"].startswith("failed as expected"))
        passed = matrix.expected_failure({"code": 0, "status": "passed"}, xfail)
        self.assertEqual(passed["code"], 1)
        self.assertIn("but passed", passed["status"])
        other = matrix.expected_failure({"code": 1, "status": "timed out"}, xfail)
        self.assertEqual(other["code"], 1)
        self.assertIn("failed otherwise: timed out", other["status"])

    def test_needs_are_guests(self):
        guests = lemu_summary.guests("sun4u")
        for g in matrix.LEMU_NEEDS:
            self.assertIn(g, guests)
            self.assertIn("needs OpenBIOS patch", matrix.LEMU_NEEDS[g])
            self.assertIn(f"{g}-idle", matrix.SKIP)

    def test_no_needs_since_lemu_has_the_patches(self):
        """LEMU master carries our OpenBIOS patches: Debian 13, Solaris 10 and 9 have their idle cases again,
        and systemd's emergency mode (Debian 13 on master) ends a case at once."""
        self.assertEqual(matrix.LEMU_NEEDS, {})
        self.assertEqual(matrix.SKIP, {})
        names = {n for n, *_ in matrix.MATRICES["lemu-sun4u"]}
        for g in ("debian13-sun4u", "sol10-sun4u", "sol9-sun4u"):
            self.assertLessEqual({f"{g}-boot", f"{g}-idle", f"{g}-noidle"}, names)
        self.assertRegex("You are in emergency mode. After logging in, type", matrix.LEMU_FAIL["FAIL"])
        for name, _, _, _, variables in matrix.MATRICES["lemu-sun4u"]:
            if name.endswith("-sun4u-boot"):
                self.assertEqual(variables["FAIL"], matrix.LEMU_FAIL["FAIL"], name)
        self.assertIsNone(re.search(matrix.LEMU_FAIL["FAIL"], "debian13-sun4u login: "))

    def test_openboot_suites(self):
        """The lab's OpenBoot matrices on a LEMU ref: all of openboot-disks, openboot-features without the CD
        cases (the job mounts only the disks), a row per case."""
        self.assertEqual(matrix.MATRICES["lemu-openboot-disks"], matrix.MATRICES["openboot-disks"])
        features = [c[0] for c in matrix.MATRICES["lemu-openboot-features"]]
        self.assertEqual(features, [c[0] for c in matrix.MATRICES["openboot-features"] if c[3] is None])
        for name in ("freebsd124-obp-nonic", "openbsd80-obp", "openbsd80-obp-hme", "netbsd111-obp",
                     "obp-break-ttya", "sol9-obp-512m"):
            self.assertIn(name, features)
        self.assertNotIn("sol7-cd-obp", features)
        for suite in ("openboot-disks", "openboot-features"):
            cases = matrix.MATRICES[f"lemu-{suite}"]
            for name, scenario, disk, iso, variables in cases:
                self.assertIsNone(iso, name)
                self.assertTrue(disk, name)
            self.assertTrue(lemu_summary.per_case(suite))
            self.assertFalse(lemu_summary.audio(suite))
            obp = [v for _, _, _, _, v in cases if v.get("BIOS") == "ultra5-obp-3.31.bin"]
            self.assertTrue(obp)
        with tempfile.TemporaryDirectory() as d:
            branch, master = os.path.join(d, "branch"), os.path.join(d, "master")
            case(branch, "netbsd111-obp", 0, steps=LOGIN)
            case(master, "netbsd111-obp", 1, "timed out: no 'login: ?$' within 600s\nscreen")
            table = lemu_summary.lab_table("openboot-features", [("feat/sun4u-openboot-bsd", branch),
                                                                 ("master", master)])
        body = table.splitlines()[2:]
        self.assertEqual(len(body), 2 * len(features))
        self.assertIn("| netbsd111-obp | `feat/sun4u-openboot-bsd` | pass |  |", body)
        self.assertIn("| netbsd111-obp | `master` | **FAIL** | timed out: no 'login: ?$' within 600s |", body)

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
        # no guest needs a patch LEMU lacks (matrix.LEMU_NEEDS empty): the idle cases didn't run, not skipped
        self.assertIn("| **no** | **no** | - | - | boot: error: AssertionError: before the login prompt: panic |", sol9)
        deb7 = [r for r in body if r.startswith("| debian7-sun4u | `master`")][0]
        self.assertIn("| - | - | - | - |", deb7)  # didn't run
        self.assertEqual(len(body), 2 * len(lemu_summary.guests("sun4u")))

    def test_audio_table(self):
        msg = ("Dec  9 00:07:49 sol8-ss5 audiosup: NOTICE: audiocs0:Couldn't set value (../../sun/io/audio/sada/drv/"
               "audiocs/audio_4231.c, Line #1738 0x00 0x88)")
        with tempfile.TemporaryDirectory() as d:
            branch, master = os.path.join(d, "branch"), os.path.join(d, "master")
            case(branch, "sol8-ss5-audio", 0, metrics={"serial_fail": ""}, steps=LOGIN)
            case(branch, "sol9-ss5-audio", 1, "timed out: no 'console login:' within 300s\nscreen")
            case(master, "sol8-ss5-audio", 3, "error: RuntimeError: on the console: " + msg[msg.index("Couldn't"):],
                 {"serial_fail": msg}, LOGIN)
            case(master, "sol8-ss5prom-audio", 0, metrics={"serial_fail": ""}, steps=LOGIN)
            table = lemu_summary.lab_table("sun4m-audio", [("fix/example-cs4231", branch), ("master", master)])
        lines = table.splitlines()
        self.assertEqual(lines[0], "| Guest | Ref | Boot | Login | Audio open: `Couldn't set value` | Notes |")
        body = lines[2:]
        self.assertEqual(len(body), 6)
        self.assertEqual(body[0], "| sol8-ss5 | `fix/example-cs4231` | yes | yes | none |  |")
        self.assertEqual(body[1], "| sol8-ss5 | `master` | yes | yes | **logged** | audio: error: RuntimeError: on the "
                                  "console: Couldn't set value (../../sun/io/audio/sada/drv/audiocs/audio_4... |")
        self.assertEqual(body[2], "| sol9-ss5 | `fix/example-cs4231` | **no** | **no** | - | audio: timed out: no "
                                  "'console login:' within 300s |")
        self.assertEqual(body[3], "| sol9-ss5 | `master` | - | - | - |  |")  # didn't run
        self.assertEqual(body[5], "| sol8-ss5prom | `master` | yes | yes | none |  |")
        self.assertNotIn("screen", table)

    def test_per_case_table(self):
        with tempfile.TemporaryDirectory() as d:
            branch, master = os.path.join(d, "branch"), os.path.join(d, "master")
            case(branch, "sound-sol8-openbios-ss5", 0, metrics={"sound_cmd_s": 4.1}, steps=LOGIN)
            case(master, "sound-sol8-openbios-ss5", 1, "timed out: no prompt within 120s\nscreen", steps=LOGIN)
            case(master, "sound-sunos414-openbios-ss5", 0, steps=LOGIN)
            table = lemu_summary.lab_table("sun4m-sound", [("feat/example-openbios", branch), ("master", master)])
        lines = table.splitlines()
        self.assertEqual(lines[0], "| Case | Ref | Result | Notes |")
        body = lines[2:]
        self.assertEqual(len(body), 2 * len(matrix.MATRICES["lemu-sun4m-sound"]))
        self.assertEqual(body[0], "| sound-sunos414-openbios-ss5 | `feat/example-openbios` | - |  |")
        self.assertEqual(body[1], "| sound-sunos414-openbios-ss5 | `master` | pass |  |")
        self.assertIn("| sound-sol8-openbios-ss5 | `feat/example-openbios` | pass | play 4.1 s |", body)
        self.assertIn("| sound-sol8-openbios-ss5 | `master` | **FAIL** | timed out: no prompt within 120s |", body)
        self.assertNotIn("screen", table)

    def test_rate_note(self):
        with tempfile.TemporaryDirectory() as d:
            case(d, "sound-sol10-obp-sun4u", 0, metrics={"sound_cmd_s": 3.3, "sound_rate_pct": 98.9}, steps=LOGIN)
            table = lemu_summary.lab_table("sun4u-sound", [("feat/x", d)])
        self.assertIn("| sound-sol10-obp-sun4u | `feat/x` | pass | play 3.3 s, rate 98.9% |", table)

    def test_qemu_that_did_not_start(self):
        """sun4u-sound on LEMU master: no result.json, only QEMU's message (seen on 2026-12-31)."""
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "sound-nb111-obp-sun4u"))
            with open(os.path.join(d, "sound-nb111-obp-sun4u", "qemu.stderr"), "w", encoding="utf-8") as f:
                f.write("qemu-system-sparc64: Property 'sun4u-machine.audiodev' not found\n")
            table = lemu_summary.lab_table("sun4u-sound", [("master", d)])
        self.assertIn("| sound-nb111-obp-sun4u | `master` | **FAIL** | Property 'sun4u-machine.audiodev' not found |", table)
        self.assertIn("| record-nb111-obp-sun4u | `master` | - |  |", table)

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
    def report(self, files, lab=True, suite="sun4u"):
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
            a = type("A", (), {"branch": "feat/x", "versions": paths, "suite": suite,
                               "lab": os.path.join(d, "lab.md") if lab else None, "free": os.path.join(d, "free")})
            return lemu_summary.report(a)

    def test_in_sync(self):
        out = self.report({"versions-branch.txt": versions("branch", "feat/x", "0123456789abcdef"),
                           "versions-master.txt": versions("master", "master", "1" * 40)})
        self.assertNotIn("WARNING", out)
        self.assertTrue(out.startswith("## hwinther/lemu `feat/x` at 0123456789ab"))
        self.assertIn("(the same commit)", out)
        self.assertIn("the ref's own `pc-bios` images", out)
        self.assertNotIn("stock OpenBIOS", out)
        free = out.split("### Free guests")[1]
        self.assertLess(free.index("| netbsd93-sparc | `feat/x` |"), free.index("| netbsd93-sparc | `master` |"))
        builds = out.split("### Builds")[1]
        self.assertLess(builds.index("ref: feat/x"), builds.index("ref: master"))

    def test_audio_text(self):
        files = {"versions-master.txt": versions("master", "master", "1" * 40)}
        out = self.report(files, suite="sun4m-audio")
        self.assertIn("### Installed guests (sun4m-audio, stored disks, TCG)", out)
        self.assertIn("Audio open: the case opened `/dev/audio` once", out)
        self.assertNotIn("Idle: QEMU's host CPU", out)
        self.assertIn("Idle: QEMU's host CPU", self.report(files, suite="sun4m"))

    def test_expected_on_master_text(self):
        files = {"versions-master.txt": versions("master", "master", "1" * 40)}
        out = self.report(files, suite="idle-old")
        self.assertIn("Idle: QEMU's host CPU", out)
        self.assertIn("LEMU master among them", out)
        self.assertNotIn("LEMU master among them", self.report(files, suite="sun4u"))

    def test_per_case_text(self):
        files = {"versions-master.txt": versions("master", "master", "1" * 40)}
        self.assertIn(matrix.LEMU_PER_CASE["sun4m-stopa"], self.report(files, suite="sun4m-stopa"))
        out = self.report(files, suite="sun4m-sound")
        self.assertIn("audioplay -v 100", out)
        self.assertNotIn("Audio open:", out)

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
