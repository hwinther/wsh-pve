"""sparc64-save-load.py and sun4v-vds-stress.py against a scripted guest and monitor (no QEMU): what fails a
run and with which words, since a LEMU summary shows only the first line."""
import importlib
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "scenarios")]

import lab  # noqa: E402
import matrix  # noqa: E402

SL = importlib.import_module("sparc64-save-load")
VDS = importlib.import_module("sun4v-vds-stress")
CPUS = importlib.import_module("sun-prom-cpus")
SMP = importlib.import_module("sparc64-smp")
FFBX = importlib.import_module("solaris-ffb-x")
SUM, OTHER = "3f6d52a10effdecc43f280ec96b789f3", "0" * 32
SUM8 = [f"{n:032x}" for n in range(8)]
# What QEMU printed at the load without pve-qemu wsh/0419 (the patch's message)
STDERR = """qemu-system-sparc64: get_pci_config_device: Bad config data: i=0x24 read: f0 device: 1 cmask: f wmask: f0 w1cmask:0
qemu-system-sparc64: error while loading state for instance 0x0 of device 'pci:01.0/PCIDevice'
"""


class Qmp:
    """query-migrate gives `states` one after another; the save writes the file."""
    def __init__(self, states):
        self.states, self.ran = list(states), []

    def cmd(self, name, **args):
        self.ran.append((name, args))
        if name == "migrate":
            with open(args["uri"].removeprefix("file:"), "wb") as f:
                f.write(bytes(3 << 20))
        return self.states.pop(0) if name == "query-migrate" else {"status": "running"}


class Machine:
    """A Machine without QEMU: its arguments as lab.Machine leaves them."""
    def __init__(self, out, args, ocr=True, states=({"status": "completed"},), stderr=""):
        self.out, self.args, self.ocr, self.t0 = out, [*args, *["x"] * 8], ocr, 0
        self.qmp, self.steps, self.metrics, self.stopped = Qmp(states), [], {}, False
        self.raw = open(os.path.join(out, "serial.raw"), "wb")
        with open(os.path.join(out, "qemu.stderr"), "w", encoding="utf-8") as f:
            f.write(stderr)
        self.proc = mock.Mock(poll=lambda: 0 if self.stopped else None)

    def stop(self):
        self.stopped = True

    def log(self, *_):
        pass

    snap = send = _check_alive = log


class SaveLoad(unittest.TestCase):
    def go(self, load, stderr="", after=SUM8, slept=2.1):
        """A whole run: the save completes, the new machine's load gives `load`."""
        made, loaded = [], []

        def new(out, args, ocr):
            made.append(Machine(out, args, states=load, stderr=stderr))
            return made[-1]

        def shell(m, command, timeout=0):
            loaded[:] = made
            if command == "sleep 2":
                return "", slept
            if "MARK" in command:
                return SL.MARK + "\n", 0.1
            return "\n".join(after if loaded else SUM8) + "\n", 0.1

        with tempfile.TemporaryDirectory() as d, mock.patch.object(lab, "Machine", new), \
                mock.patch.object(SL, "shell", shell), mock.patch.object(SL, "login"), \
                mock.patch.object(SL, "power_off", lambda m, v: 5), mock.patch.object(SL.time, "sleep"):
            m = Machine(d, ["qemu", "-M", "sun4u"])
            try:
                SL.run(m, dict(SL.DEFAULTS))
            finally:
                self.new = made[0]
                self.new.raw.close()
                self.assertTrue(m.stopped)  # before the new one opens the same disk
                self.assertTrue(self.new.stopped)
                self.assertFalse(os.path.exists(os.path.join(d, "machine.state")))
            return m.metrics

    def test_loaded(self):
        metrics = self.go([{"status": "active"}, {"status": "completed"}])
        self.assertEqual((metrics["state_mb"], metrics["sleep_s"]), (3, 2.1))
        self.assertEqual(self.new.args[:5], ["qemu", "-M", "sun4u", "-incoming", "defer"])
        self.assertIn(("migrate-incoming", mock.ANY), self.new.qmp.ran)

    def test_refused_state(self):
        """LEMU master: the first line of the status names the register."""
        with self.assertRaisesRegex(AssertionError, r"^load failed: get_pci_config_device: Bad config data: i=0x24"):
            self.go([{"status": "failed", "error-desc": "load of migration failed: Invalid argument"}], STDERR)

    def test_guest_that_does_not_go_on(self):
        with self.assertRaisesRegex(AssertionError, "only 0 of 8 places"):
            self.go([{"status": "completed"}], after=SUM8[::-1])
        with self.assertRaisesRegex(AssertionError, "no different checksums"):
            self.go([{"status": "completed"}], after=[OTHER] * 8)
        # a file system in use: a log written between the two reads is no fault
        self.assertEqual(self.go([{"status": "completed"}], after=[OTHER[:-1] + "f", *SUM8[1:]])["disk_same"], "7 of 8")
        with self.assertRaisesRegex(AssertionError, "sleep 2 took 40.0 s"):
            self.go([{"status": "completed"}], slept=40.0)

    def test_load_error(self):
        self.assertEqual(SL.load_error("", "load of migration failed:\n Invalid argument"),
                         "load of migration failed: Invalid argument")
        self.assertEqual(SL.load_error("one\ntwo\n"), "two")
        self.assertEqual(SL.load_error(""), "no message")


class LabelLoad(unittest.TestCase):
    def test_labels(self):
        """The first command's echo and the shell's prompts can be in the output (seen on 2026-12-30)."""
        self.assertEqual(VDS.labels("# cat /tmp/n; cat /tmp/bad\n1234\n"), (1234, False))
        self.assertEqual(VDS.labels("17\nprtvtoc\n"), (17, True))
        self.assertEqual(VDS.labels(""), (0, False))

    def test_lines_fit_the_console(self):
        for line in VDS.LOAD:
            self.assertLess(len(f"echo '{line}' >>/tmp/load.sh; echo END-OF-COMMAND"), 250)
            self.assertNotIn("'", line)

    def go(self, count, sums=(SUM,), send_error=None):
        """run() with a clock that goes on 100 s a checksum."""
        clock, given = [0.0], list(sums)

        def shell(m, command, timeout=0):
            if send_error and "load.sh; " not in command and command.startswith("cat"):
                raise send_error
            if "digest" in command:
                clock[0] += 100
                return (given.pop(0) if len(given) > 1 else given[0]) + "\n", 1
            return (f"{count}\n" if command.startswith("cat /tmp/n") else ""), 0.1

        m = mock.Mock(metrics={}, t0=0)
        m._check_alive.side_effect = lab.QemuDied("QEMU exited with -11: ") if send_error else None
        with mock.patch.object(VDS, "shell", shell), mock.patch.object(VDS, "login"), \
                mock.patch.object(VDS, "power_off", lambda m, v: 60), \
                mock.patch.object(VDS, "time", mock.Mock(time=lambda: clock[0])):
            VDS.run(m, dict(VDS.DEFAULTS))
        return m.metrics

    def test_passes(self):
        metrics = self.go(3000)
        self.assertEqual((metrics["checksums"], metrics["labels"], metrics["load_s"]), (3, 3000, 300.0))

    def test_no_load(self):
        with self.assertRaisesRegex(AssertionError, "only 3 prtvtoc"):
            self.go(3)

    def test_wrong_data(self):
        with self.assertRaisesRegex(AssertionError, "under the load"):
            self.go(3000, (SUM, OTHER))

    def test_qemu_died_while_typing(self):
        """The crash shows as a broken pipe at the next key: the status must say that QEMU died."""
        with self.assertRaisesRegex(lab.QemuDied, "exited with -11"):
            self.go(3000, send_error=BrokenPipeError(32, "Broken pipe"))


class NoStart(unittest.TestCase):
    def test_reason(self):
        """sun4u-sound on LEMU master (its qemu.stderr of 2026-12-31): the property, not a missing file."""
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(matrix.start_error(d), "")
            path = os.path.join(d, "qemu.stderr")
            wait = "qemu-system-sparc64: -chardev socket,id=ttya: info: QEMU waiting for connection on: unix:x\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(wait)
            self.assertEqual(matrix.start_error(d), "")
            with open(path, "w", encoding="utf-8") as f:
                f.write(wait + "qemu-system-sparc64: Property 'sun4u-machine.audiodev' not found\n")
            self.assertEqual(matrix.start_error(d), "Property 'sun4u-machine.audiodev' not found")


class PromCpus(unittest.TestCase):
    def go(self, banners):
        """run() with a QEMU per banner; None: the PROM hangs."""
        def machine(n):
            m = mock.Mock(out="/x", metrics={}, elapsed=lambda: 1.0)
            m.expect.side_effect = [CPUS.lab.Timeout("no banner") if n is None else mock.Mock(group=lambda _: str(n))]
            return m

        ms = [machine(n) for n in banners]
        v = {**CPUS.DEFAULTS, "SMP": "4", "STARTS": str(len(ms)), "LOAD": "2"}
        with mock.patch.object(CPUS.lab, "Machine", side_effect=ms[1:]) as new, \
                mock.patch.object(CPUS, "qemu_args", return_value=[]), \
                mock.patch.object(CPUS.subprocess, "Popen", side_effect=lambda *a: mock.Mock()) as popen:
            try:
                CPUS.run(ms[0], v)
            finally:
                self.assertEqual((new.call_count, popen.call_count), (len(ms) - 1, 2))
                self.assertTrue(all(m.stop.called for m in ms))
        return ms[0].metrics["starts"]

    def test_starts(self):
        self.assertEqual(self.go([4, 4, 4]), [4, 4, 4])
        with self.assertRaisesRegex(AssertionError, r"^1 of 3 starts listed 4 CPUs: \[4, None, 1\]"):
            self.go([4, None, 1])


class IdleLimit(unittest.TestCase):
    """sparc64-smp.py: the idle limit fails the run, but only after the load and the power-off."""
    def go(self, pct, below):
        m, did = mock.Mock(metrics={}, elapsed=lambda: 1.0), []
        m.cpu_use.side_effect = lambda *_: m.metrics.update(cpu_pct=pct)
        stubs = {n: mock.Mock(side_effect=lambda *_, n=n: did.append(n)) for n in ("login", "check_cpus", "shell", "put",
                                                                                   "speedup", "soak")}
        v = {**SMP.DEFAULTS, "GUEST": "solaris", "CPU_BELOW": below, "SETTLE": "0"}
        with mock.patch.multiple(SMP, serve=lambda: 1, power_off=lambda *_: did.append("off") or 2.0, **stubs):
            try:
                SMP.run(m, v)
            finally:
                self.assertEqual(did[-4:], ["speedup", "soak", "check_cpus", "off"])
                self.assertEqual(m.metrics["poweroff_s"], 2.0)

    def test_limit(self):
        self.go(5.1, "30")
        self.go(200.4, "")
        with self.assertRaisesRegex(AssertionError, r"^idle host CPU use 200.4% of a core, expected below 30%; the rest passed"):
            self.go(200.4, "30")


class Creator3D(unittest.TestCase):
    """solaris-ffb-x.py's XTESTS: what fails them, and that the rest of the run comes first."""
    STILL, WRONG = (10, 20, 30), (200, 0, 0)

    def polygons(self, differ):
        def shell(_m, command, _timeout=0):
            what, n = command.split()[1:3]
            return "".join(f"XCHECK {what} depth {d}: {int(n) + 14} shapes, {k} differ ({k} pixels)\n"
                           for d, k in zip((8, 24), differ[what])), 1.0
        m = mock.Mock(metrics={})
        with mock.patch.object(FFBX, "shell", shell):
            return FFBX.polygons(m), m.metrics

    def test_polygons(self):
        faults, metrics = self.polygons({"poly": (0, 0), "lines": (46, 46)})
        self.assertEqual(faults, [])
        self.assertEqual(metrics, {"poly_differ_8": 0, "poly_differ_24": 0, "lines_differ_8": 46, "lines_differ_24": 46})
        faults, _ = self.polygons({"poly": (0, 146), "lines": (0, 0)})
        self.assertEqual(faults, ["146 of 314 polygons differ at depth 24"])

    def moving(self, wrong, pictures=20):
        """A screen of two pixels: one counts the screendumps, the other is wrong in `wrong` of them."""
        count = 0

        def dump(_name, filename):
            nonlocal count
            frame = os.path.basename(filename)[:4].isdigit()
            pixels = bytes((10, 20, 30)) + (bytes(self.WRONG) if frame and count < wrong else bytes(self.STILL))
            count += frame
            with open(filename, "wb") as f:
                f.write(b"P6\n%d 1\n255\n" % (2 + count % pictures) + pixels + bytes(self.STILL) * (count % pictures))
        with tempfile.TemporaryDirectory() as out:
            m = mock.Mock(metrics={}, out=out)
            m.qmp.cmd.side_effect = dump
            with mock.patch.multiple(FFBX, MOVE_S=1, shell=lambda *_: ("XCHECK moved 26 times\n", 1.0)), \
                    mock.patch.object(FFBX.time, "sleep"):
                return FFBX.moving(m, FFBX.DEFAULTS), m.metrics, os.listdir(out)

    def test_moving(self):
        faults, metrics, left = self.moving(0)
        self.assertEqual((faults, metrics["move_bad"], left), ([], 0, []))
        self.assertEqual(self.moving(2)[0], [])
        faults, metrics, left = self.moving(3)
        self.assertEqual(faults, [f"wrong colours in 3 of {metrics['move_frames']} pictures of a moved window"])
        self.assertEqual(left, ["move-wrong-colours.ppm"])
        self.assertEqual(self.moving(0, pictures=1)[0], ["the moved window gave only 1 different pictures"])

    def test_faults_last(self):
        did = []
        names = ("login", "add_packages", "attach", "build_xcheck", "start_x", "x_clients", "check_pixels", "cde", "shell",
                 "power_off")
        stubs = {n: mock.Mock(side_effect=lambda *_, n=n: did.append(n)) for n in names}
        with mock.patch.multiple(FFBX, polygons=lambda *_: ["1 polygon"], moving=lambda *_: [], **stubs):
            with self.assertRaisesRegex(AssertionError, "^1 polygon; the rest passed$"):
                FFBX.run(mock.Mock(), {**FFBX.DEFAULTS, "X": "cde", "XTESTS": "poly move"})
            self.assertEqual(did[-3:], ["cde", "shell", "power_off"])
            for x, tests in (("x", "move"), ("", "poly"), ("cde", "lines")):
                with self.assertRaises(ValueError):
                    FFBX.run(mock.Mock(), {**FFBX.DEFAULTS, "X": x, "XTESTS": tests})
            FFBX.run(mock.Mock(), {**FFBX.DEFAULTS, "X": "x"})  # without XTESTS nothing is compiled
            self.assertEqual(did.count("build_xcheck"), 1)

    def test_old_driver_name(self):
        """modinfo names Solaris 7's driver after its source file."""
        said = {"modinfo": " 93 102a5eb0   3723  54   1  ffb (ffb.c 6.42 Aug 11 1998 11:20:45)\n",
                "prtconf": "    SUNW,ffb, instance #0 (driver name: ffb)\n",
                "ls": "lrwxrwxrwx 1 root other 32 ffb0 -> ../../devices/SUNW,ffb@1e,0:ffb0\n"}
        with mock.patch.object(FFBX, "shell", lambda _m, c, *_: (said.get(c.split()[0], ""), 1.0)):
            FFBX.attach(mock.Mock())


if __name__ == "__main__":
    unittest.main()
