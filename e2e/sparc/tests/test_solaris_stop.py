"""solaris-stop.py's settings for recorded runs and stop_runs.py's refusals, with fakes (no VM, no QEMU):

    cd e2e/sparc && python3 -m unittest -v tests/test_solaris_stop.py
"""
import datetime
import hashlib
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402
import stop_runs  # noqa: E402

sys.modules.setdefault("lab", lab)
SC = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris-stop.py"))


def stop_vars(**kw):
    return {**SC.DEFAULTS, "STEP": "stop", "METHOD": "stop-a", "PRE": "pre.raw", **kw}


class Settings(unittest.TestCase):
    def test_defaults_are_all_off(self):
        s = SC.settings(stop_vars())
        self.assertEqual((s["openwin"], s["writes"], s["load_stop"], s["frames_before"], s["snapshots"],
                          s["end_at_reset"], s["free_floor_gb"], s["run_data"], s["recorded"]),
                         (False, False, None, None, False, False, None, False, False))
        self.assertEqual(s["frames_limit"], 900)

    def test_load_is_openwin_and_writes_as_before(self):
        s = SC.settings(stop_vars(LOAD="1"))
        self.assertTrue(s["openwin"] and s["writes"])
        self.assertFalse(s["recorded"])  # an old command records nothing new

    def test_one_part_alone(self):
        self.assertEqual([(s["openwin"], s["writes"]) for s in (
            SC.settings(stop_vars(OPENWIN="1")), SC.settings(stop_vars(WRITES="1")),
            SC.settings(stop_vars(LOAD="1", OPENWIN="0")), SC.settings(stop_vars(LOAD="1", WRITES="0")))],
            [(True, False), (False, True), (False, True), (True, False)])

    def test_load_stop(self):
        s = SC.settings(stop_vars(LOAD="1", LOAD_STOP="10"))
        self.assertEqual(s["load_stop"], 10.0)
        self.assertTrue(s["recorded"])
        for bad in (dict(LOAD_STOP="10"), dict(OPENWIN="1", LOAD_STOP="10"),  # no write loop
                    dict(WRITES="1", LOAD_STOP="60"), dict(WRITES="1", LOAD_STOP="0"),
                    dict(WRITES="1", LOAD_STOP="-1"), dict(WRITES="1", LOAD_STOP="soon")):
            with self.assertRaises(SystemExit, msg=bad):
                SC.settings(stop_vars(**bad))

    def test_frames(self):
        s = SC.settings(stop_vars(FRAMES_BEFORE="5", FRAMES_LIMIT="2000"))
        self.assertEqual((s["frames_before"], s["frames_limit"]), (5.0, 2000))
        for bad in (dict(FRAMES_BEFORE="61"), dict(FRAMES_LIMIT="0"), dict(FRAMES_LIMIT="1.5")):
            with self.assertRaises(SystemExit, msg=bad):
                SC.settings(stop_vars(**bad))

    def test_flags_and_where_they_apply(self):
        s = SC.settings(stop_vars(SNAPSHOTS="1", END_AT_RESET="1", FREE_FLOOR_GB="15", RUN_ID="r01"))
        self.assertEqual((s["snapshots"], s["end_at_reset"], s["free_floor_gb"], s["run_data"]),
                         (True, True, 15.0, True))
        for bad in (stop_vars(SNAPSHOTS="yes"), stop_vars(OPENWIN="2"), stop_vars(END_AT_RESET="1", METHOD="init0"),
                    stop_vars(FREE_FLOOR_GB="0"), {**stop_vars(SNAPSHOTS="1"), "STEP": "check"},
                    {**stop_vars(LOAD_STOP="5"), "STEP": "audit"}):
            with self.assertRaises(SystemExit, msg=bad):
                SC.settings(bad)
        self.assertTrue(SC.settings({**SC.DEFAULTS, "STEP": "audit", "RUN_ID": "b0"})["run_data"])

    def test_load_progress(self):
        self.assertEqual(SC.load_progress("f123\nf122\nf121\n"), 123)
        self.assertEqual(SC.load_progress("f293\nf294\nf288\n"), 294)  # mtime ties: any order (lab pilot)
        self.assertEqual(SC.load_progress("f183  f184  f185  f192  f190\n"), 192)  # ls in columns (pilot-e2)
        self.assertIsNone(SC.load_progress("/wshload/f12: No such file\n"))
        self.assertIsNone(SC.load_progress("wshload: No such file or directory\n"))


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeMachine:
    def __init__(self, out):
        self.out, self.metrics, self.t = out, {}, 0.0

    def elapsed(self):
        return self.t


class LoadStop(unittest.TestCase):
    """stop_load() against a scripted guest: the commands it sends and when it gives up."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = FakeMachine(self.tmp.name)
        self.sent, self.clock = [], FakeClock()
        self.fb = sys.modules["_solaris_fb"]  # ask() calls its own sh()
        self.saved = SC.sh, SC.time, self.fb.sh
        SC.time = self.clock
        self.addCleanup(self.restore)

    def restore(self):
        SC.sh, SC.time, self.fb.sh = self.saved
        self.tmp.cleanup()

    def guest(self, ps_answers):
        answers = iter(ps_answers)

        def sh(m, command, timeout=300):
            self.sent.append(command)
            if command == SC.PS_LOAD:
                return 0, next(answers, "root 412 1 0 sh /wshload.sh\n")
            return 0, ""
        SC.sh = self.fb.sh = sh

    def test_stops_after_term_and_sends_no_sync(self):
        self.guest(["root 412 1 0 sh /wshload.sh\n", "root 412 1 0 sh /wshload.sh\n",
                    "root 980 1 0 cat /usr/bin/vi /usr/bin/ksh\n", ""])
        SC.stop_load(self.m, self.clock.time() + 10)
        self.assertEqual(self.m.metrics["load_stop"]["signal"], "TERM")
        self.assertFalse(any("kill -9" in c for c in self.sent))
        self.assertFalse(any("sync" in c for c in self.sent))
        with open(os.path.join(self.tmp.name, "guest-load-stop.txt"), encoding="utf-8") as f:
            self.assertIn("(nothing)", f.read())

    def test_kill_after_15_s_then_fails(self):
        self.guest([])  # the loop never goes away
        with self.assertRaises(AssertionError):
            SC.stop_load(self.m, self.clock.time() + 100)
        self.assertEqual(self.m.metrics["load_stop"]["signal"], "KILL")
        self.assertTrue(any("kill -9" in c for c in self.sent))
        self.assertFalse(any("sync" in c for c in self.sent))

    def test_fails_when_it_stops_after_the_stop(self):
        self.guest(["root 412 1 0 sh /wshload.sh\n"] * 5 + [""])
        with self.assertRaises(AssertionError):
            SC.stop_load(self.m, self.clock.time() + 2)


class FakeQemu(FakeMachine):
    """stop_a()'s side of a machine: keys, the monitor, pause and quit; RESET comes `reset_after` s after
    `sync`."""

    def __init__(self, out, clock, events, reset_after):
        super().__init__(out)
        self.clock, self.events, self.reset_after = clock, events, reset_after
        self.calls, self.typed_at = [], None
        self.qmp = types.SimpleNamespace(cmd=lambda name, **a: self.calls.append(("qmp", name)))

    def elapsed(self):
        return self.clock.t - 1000.0

    def fb_key(self, *keys):
        self.calls.append(("key",) + keys)

    def fb_type(self, text, **kw):
        self.calls.append(("type", text))
        self.typed_at = self.clock.t

    def hmp(self, command):
        self.calls.append(("hmp", command))
        return "pc: f0041234 npc: f0041238" if command == "info registers" else "(view)"

    def snap(self, title):
        self.calls.append(("snap", title))

    def log(self, msg):
        pass

    def _check_alive(self):
        if self.typed_at is not None and self.clock.t >= self.typed_at + self.reset_after and not self.events:
            self.events.append({"event": "RESET", "data": {}})

    def stop(self):
        self.calls.append(("quit",))


class StopA(unittest.TestCase):
    """stop_a() with SNAPSHOTS=1 and END_AT_RESET=1 against FakeQemu: the snapshot points and no boot."""

    def run_stop_a(self, reset_after):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        clock, events = FakeClock(), __import__("collections").deque()
        m = FakeQemu(tmp.name, clock, events, reset_after)
        saved = SC.time, SC.copy_image
        SC.time = clock
        SC.copy_image = lambda m, v, what: m.calls.append(("copy", what))
        try:
            v = stop_vars(SNAPSHOTS="1", END_AT_RESET="1")
            self.assertIsNone(SC.stop_a(m, v, events, SC.settings(v), None))
        finally:
            SC.time, SC.copy_image = saved
        return m

    def test_slow_reset(self):
        m = self.run_stop_a(60)
        self.assertEqual(list(m.metrics["snapshots"]), ["at ok", "20 s after sync", "paused at the reset"])
        order = [m.calls.index(c) for c in (("qmp", "stop"), ("copy", "reset after sync"), ("quit",))]
        self.assertEqual(order, sorted(order))  # paused, copied, then QEMU quits
        self.assertEqual(m.calls[-1], ("quit",))
        self.assertNotIn(("qmp", "cont"), m.calls)  # no boot after the reset
        self.assertFalse(any(c[0] == "type" and "sync" not in c[1] for c in m.calls))  # only `sync` typed
        self.assertAlmostEqual(m.metrics["reset_after_sync_s"], 60, delta=1)
        self.assertEqual(m.metrics["prom_pc"], "f0041234")
        with open(os.path.join(m.out, "monitor.txt"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count("## info qtree"), 3)

    def test_reset_before_20_s(self):
        m = self.run_stop_a(4)
        self.assertEqual(m.metrics["snapshots"]["20 s after sync"], "left out: the reset came first")


class Timeline(unittest.TestCase):
    """plan_stop(): the steps before the stop count back from it, and none of them delays it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = FakeClock()
        self.m = FakeQemu(tmp.name, self.clock, [], 99)
        self.m.metrics = {}
        self.later, self.console = [], []
        saved = SC.time, SC.at, SC.guest_before, SC.stop_load, SC.ufs_states
        self.addCleanup(lambda: setattr(SC, "time", saved[0]) or setattr(SC, "at", saved[1])
                        or setattr(SC, "guest_before", saved[2]) or setattr(SC, "stop_load", saved[3])
                        or setattr(SC, "ufs_states", saved[4]))
        SC.time = self.clock
        SC.at = lambda t, fn: self.later.append((t, fn)) or types.SimpleNamespace(is_alive=lambda: False)
        SC.ufs_states = lambda image: {"s0": "active"}

    def plan(self, guest_s, kill_s, **kw):
        def guest(m, mounts, writes, deadline=None):
            self.console.append(("guest", self.clock.t, deadline))
            self.clock.t += guest_s

        def kill(m, deadline):
            self.console.append(("kill", self.clock.t, deadline))
            self.clock.t += kill_s
        SC.guest_before, SC.stop_load = guest, kill
        v = stop_vars(SNAPSHOTS="1", WRITES="1", LOAD_STOP="10", FRAMES_BEFORE="5", DISK="d.raw", **kw)
        t_stop = self.clock.t + 60
        SC.plan_stop(self.m, v, SC.settings(v), ["/"], t_stop)
        return t_stop

    def test_steps_at_their_planned_times(self):
        t_stop = self.plan(guest_s=8, kill_s=9.4)  # the pilot's durations
        self.assertEqual(self.console, [("guest", t_stop - 25, t_stop - 10 - SC.GUEST_MARGIN),
                                        ("kill", t_stop - 10, t_stop)])
        self.assertLessEqual(self.clock.t, t_stop)  # the console is free again before the stop
        self.assertEqual(sorted(t for t, _ in self.later), [t_stop - 5, t_stop - SC.MONITOR_LEAD])
        tl = self.m.metrics["timeline"]
        self.assertEqual((tl["guest before"]["planned_s"], tl["load stop"]["start_s"]), (35.0, 50.0))

    def test_monitor_views_after_the_stop_are_left_out(self):
        t_stop = self.plan(guest_s=1, kill_s=1)
        before = [fn for t, fn in self.later if t == t_stop - SC.MONITOR_LEAD][0]
        self.clock.t = t_stop + 1  # its thread started late
        before()
        self.assertEqual(len(self.m.metrics["snapshot_skipped"]), 3)
        self.assertNotIn(("hmp", "info qtree"), self.m.calls)
        self.assertIn("ufs_before_stop", self.m.metrics)  # the screenshot and superblocks still come

    def test_snap_lead_checks(self):
        for bad in ({"SNAP_LEAD": "10"}, {"SNAP_LEAD": "61"}, {"SNAPSHOTS": "", "SNAP_LEAD": "20"}):
            with self.assertRaises(SystemExit, msg=bad):
                SC.settings(stop_vars(**{"SNAPSHOTS": "1", "WRITES": "1", "LOAD_STOP": "10", **bad}))
        self.assertEqual(SC.settings(stop_vars(SNAPSHOTS="1"))["snap_lead"], 25)
        self.assertIsNone(SC.settings(stop_vars())["snap_lead"])


class GuestBefore(unittest.TestCase):
    def test_commands_past_the_deadline_are_left_out(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        clock, sent = FakeClock(), []
        m = FakeMachine(tmp.name)
        fb = sys.modules["_solaris_fb"]
        saved = SC.time, fb.sh
        self.addCleanup(lambda: setattr(SC, "time", saved[0]) or setattr(fb, "sh", saved[1]))
        SC.time = clock

        def sh(m, command, timeout=300):
            sent.append(command)
            clock.t += 2
            return 0, "f7\nf9\nf8\n" if command.startswith("ls") else "ps"
        fb.sh = sh
        SC.guest_before(m, ["/", "/usr"], True, deadline=clock.t + 3)
        self.assertEqual(sent, ["ps -ef", "ls /wshload"])  # the third would start past the deadline
        self.assertEqual(m.metrics["load_progress"], {"/": 9, "/usr": None})
        self.assertEqual(m.metrics["snapshot_skipped"], ["guest: ls /usr/wshload"])


class RunData(unittest.TestCase):
    def test_hashes_and_what_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            base, disk = os.path.join(d, "base.raw"), os.path.join(d, "disk.raw")
            for p in (base, disk):
                with open(p, "wb") as f:
                    f.write(b"\0" * 4096 + b"label")
            v = stop_vars(BASE=base, DISK=disk, RUN_ID="r07", ARM="C", QEMU="no-such-qemu-binary",
                          BIOS=os.path.join(d, "no-prom.bin"))
            data = SC.pre_boot_data(v)
            want = hashlib.sha256(b"\0" * 4096 + b"label").hexdigest()
            self.assertEqual((data["run_id"], data["arm"], data["base_sha256"], data["disk_is_base"]),
                             ("r07", "C", want, True))
            self.assertTrue(any(x.startswith("qemu_sha256") for x in data["missing"]))
            self.assertTrue(any(x.startswith("prom_sha256") for x in data["missing"]))
            self.assertIn("solaris-stop.py", data["files_sha256"])
            host = SC.host_data(v)
            self.assertIn(d, " ".join(host["free_bytes"]) if host["free_bytes"] else d)
            self.assertTrue(host["not_visible"])  # always says what it can't see

    def test_copy_refused_below_the_floor(self):
        with tempfile.TemporaryDirectory() as d:
            m = FakeMachine(d)
            m.log = lambda msg: None
            v = stop_vars(DISK=os.path.join(d, "disk.raw"), PRE=os.path.join(d, "pre.raw"), FREE_FLOOR_GB="1e9")
            with self.assertRaises(AssertionError):
                SC.copy_image(m, v, "test")
            self.assertFalse(os.path.exists(v["PRE"]))
            self.assertIn("free_bytes_before_copy", m.metrics)


EVENTS = "esp_raise_irq,esp_lower_irq,scsi_req_alloc"


def trace_vars(**kw):
    return stop_vars(**{"WRITES": "1", "TRACE_EVENTS": EVENTS, "TRACE_ON": "1", "TRACE_LEAD": "10", **kw})


class TraceSettings(unittest.TestCase):
    """TRACE_EVENTS, TRACE_ON, TRACE_LEAD and TRACE_CAP_MB: off by default, checked when set."""

    def test_off_by_default(self):
        s = SC.settings(stop_vars())
        self.assertIsNone(s["trace"])
        self.assertFalse(s["recorded"])
        self.assertIsNone(SC.settings(stop_vars(LOAD="1"))["trace"])  # the earlier commands are unchanged

    def test_traced_and_untraced(self):
        on, off = SC.settings(trace_vars()), SC.settings(trace_vars(TRACE_ON="0"))
        self.assertEqual(on["trace"], {"events": ["esp_raise_irq", "esp_lower_irq", "scsi_req_alloc"],
                                       "on": True, "lead": 10.0, "cap": 1000e6})
        self.assertEqual({**off["trace"], "on": True}, on["trace"])  # only the switch differs
        self.assertFalse(off["trace"]["on"])
        self.assertTrue(on["recorded"] and off["recorded"])
        self.assertEqual(SC.settings(trace_vars(TRACE_CAP_MB="2.5"))["trace"]["cap"], 2.5e6)
        self.assertEqual(SC.settings(trace_vars(TRACE_EVENTS="esp_raise_irq,,"))["trace"]["events"],
                         ["esp_raise_irq"])

    def test_refusals(self):
        for bad in (dict(TRACE_EVENTS="esp_*"), dict(TRACE_EVENTS="ESP_RAISE_IRQ"),  # exact names only
                    dict(TRACE_EVENTS="esp_raise_irq off"), dict(TRACE="esp_raise_irq"),
                    dict(TRACE_ON=""), dict(TRACE_ON="yes"), dict(TRACE_ON="2"),
                    dict(TRACE_LEAD=""), dict(TRACE_LEAD="0"), dict(TRACE_LEAD="-5"), dict(TRACE_LEAD="61"),
                    dict(TRACE_LEAD="soon"), dict(TRACE_CAP_MB="0"), dict(TRACE_CAP_MB="-1")):
            with self.assertRaises(SystemExit, msg=bad):
                SC.settings(trace_vars(**bad))
        for bad in (dict(TRACE_ON="1"), dict(TRACE_LEAD="10"), dict(TRACE_CAP_MB="100")):  # no TRACE_EVENTS
            with self.assertRaises(SystemExit, msg=bad):
                SC.settings(stop_vars(**bad))
        for step in ("check", "audit"):  # STEP=stop only
            with self.assertRaises(SystemExit, msg=step):
                SC.settings({**trace_vars(), "STEP": step})

    def test_qemu_args(self):
        saved = SC.sparc32_args, dict(SC.PRE_BOOT)
        self.addCleanup(lambda: setattr(SC, "sparc32_args", saved[0]) or SC.PRE_BOOT.update(saved[1]))
        SC.sparc32_args = lambda v, out: ["-M", "SS-600MP"]
        out = os.path.join("runs", "t01")
        for v in (trace_vars(), trace_vars(TRACE_ON="0")):  # the same command line in both groups
            self.assertEqual(SC.qemu_args(v, out)[2:], ["-msg", "timestamp=on", "-D", os.path.join(out, "trace.log")])
        self.assertEqual(SC.qemu_args(stop_vars(), out), ["-M", "SS-600MP"])


class StartTrace(unittest.TestCase):
    """start_trace() against FakeQemu: the monitor commands, their time, errors and the size cap."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = FakeClock()
        self.m = FakeQemu(tmp.name, self.clock, [], 99)
        self.marks, self.later = [], []
        saved = SC.time, SC.at
        self.addCleanup(lambda: setattr(SC, "time", saved[0]) or setattr(SC, "at", saved[1]))
        SC.time = self.clock
        SC.at = lambda t, fn: self.later.append((t, fn))

    def start(self, log_bytes=None, cap=None, exited=False, **kw):
        tr = SC.settings(trace_vars(**kw))["trace"]
        if cap is not None:
            tr["cap"] = cap
        if log_bytes is not None:
            with open(os.path.join(self.m.out, "trace.log"), "wb") as f:
                f.write(b"x" * log_bytes)
        if exited:
            self.m.proc = types.SimpleNamespace(poll=lambda: 0)
        t_stop = self.clock.t + 60
        SC.start_trace(self.m, tr, t_stop, lambda *a: self.marks.append(a))
        (t, go), = self.later
        self.assertEqual(t, t_stop - 10)  # TRACE_LEAD before the stop
        self.clock.t = t
        go()
        return [c[1] for c in self.m.calls if c[0] == "hmp"]

    def test_traced_and_untraced_send_the_same_commands(self):
        on = self.start(log_bytes=0, exited=True)
        self.assertEqual(on, [f"trace-event {e} on" for e in EVENTS.split(",")])
        info = self.m.metrics["trace"]
        self.assertEqual((info["on"], info["events"], info["lead_s"], info["cap_bytes"]), (True, 3, 10.0, 10**9))
        self.assertEqual(self.marks[0][0], "trace")
        self.setUp()
        off = self.start(log_bytes=0, exited=True, TRACE_ON="0")
        self.assertEqual(off, [c.replace(" on", " off") for c in on])
        self.assertFalse(self.m.metrics["trace"]["on"])

    def test_monitor_answers_are_errors(self):
        def hmp(command):
            self.m.calls.append(("hmp", command))
            if "esp_lower_irq" in command:
                return "Error: no such event"
            if "scsi_req_alloc" in command:
                raise OSError("monitor gone")
            return ""
        self.m.hmp = hmp
        self.start(log_bytes=0, exited=True)
        errors = self.m.metrics["trace"]["errors"]
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith("esp_lower_irq: Error"))
        self.assertIn("OSError", errors[1])

    def test_cap_turns_every_event_off(self):
        sent = self.start(log_bytes=64, cap=64)
        self.assertEqual(sent[-1], "trace-event * off")
        self.assertIn("capped_at_s", self.m.metrics["trace"])

    def test_below_the_cap_nothing_more(self):
        sent = self.start(log_bytes=63, cap=64, exited=True)  # QEMU has ended: the watcher stops
        self.assertNotIn("trace-event * off", sent)
        self.assertNotIn("capped_at_s", self.m.metrics["trace"])

    def test_no_log_no_watcher(self):
        self.assertEqual(len(self.start()), 3)
        self.assertNotIn("capped_at_s", self.m.metrics["trace"])

    def test_plan_stop_schedules_it(self):
        later = []
        saved = SC.at, SC.ufs_states
        self.addCleanup(lambda: setattr(SC, "at", saved[0]) or setattr(SC, "ufs_states", saved[1]))
        SC.at = lambda t, fn: later.append(t) or types.SimpleNamespace(is_alive=lambda: False)
        SC.ufs_states = lambda image: {}
        v = trace_vars(DISK="d.raw")
        t_stop = self.clock.t + 60
        SC.plan_stop(self.m, v, SC.settings(v), ["/"], t_stop)
        self.assertEqual(sorted(later), [t_stop - 10, t_stop - SC.MONITOR_LEAD])
        self.assertEqual([c for c in self.m.calls if c[0] == "hmp"], [])  # nothing sent before its time


def read_json(name):
    with open(name, encoding="utf-8") as f:
        return json.load(f)


def utc(h, mi):
    return datetime.datetime(2026, 12, 3, h, mi, tzinfo=datetime.timezone.utc)


class DriverChecks(unittest.TestCase):
    a = stop_runs.parser().parse_args(["--order", "o.json", "--base", "b.raw", "--runs", "r"])

    def test_defaults(self):
        self.assertEqual((f"{self.a.quiet_start:%H:%M}", f"{self.a.quiet_end:%H:%M}", f"{self.a.last_start:%H:%M}",
                          self.a.free_floor_gb, self.a.hard_stop_hours), ("04:15", "04:45", "03:55", 15.0, 9.0))

    def test_windows(self):
        t = stop_runs.hhmm
        self.assertTrue(stop_runs.in_window(t("23:30"), t("23:00"), t("01:00")))  # past midnight
        self.assertTrue(stop_runs.in_window(t("00:30"), t("23:00"), t("01:00")))
        self.assertFalse(stop_runs.in_window(t("01:00"), t("23:00"), t("01:00")))
        refused = [bool(stop_runs.start_refusal(utc(h, mi), self.a)) for h, mi in
                   ((4, 14), (4, 15), (4, 44), (4, 45), (3, 56), (12, 0))]
        self.assertEqual(refused, [False, True, True, False, False, False])
        refused = [bool(stop_runs.run_refusal(utc(h, mi), self.a)) for h, mi in
                   ((3, 54), (3, 55), (4, 20), (4, 44), (4, 45), (22, 0))]
        self.assertEqual(refused, [False, True, True, True, False, False])
        with self.assertRaises(Exception):
            stop_runs.hhmm("4:15")

    def test_floor(self):
        self.assertIsNotNone(stop_runs.floor_refusal(14_900_000_000, 15))
        self.assertIsNone(stop_runs.floor_refusal(15_000_000_000, 15))

    def test_hard_stop_only_between_blocks(self):
        r1, r2, r3 = {"id": "a", "block": 1}, {"id": "b", "block": 1}, {"id": "c", "block": 2}
        self.assertIsNone(stop_runs.hard_stop_refusal(r2, r1, 10 * 3600, 9))  # inside a block
        self.assertIsNotNone(stop_runs.hard_stop_refusal(r3, r2, 10 * 3600, 9))
        self.assertIsNone(stop_runs.hard_stop_refusal(r3, r2, 8 * 3600, 9))
        self.assertIsNone(stop_runs.hard_stop_refusal(r1, None, 10 * 3600, 9))


ORDER = {"vars": {"STEP": "stop", "METHOD": "stop-a"},
         "arms": {"A": {}, "C": {"WRITES": "1"}, "E": {"LOAD": "1", "LOAD_STOP": "10"}},
         "runs": [{"id": "r01", "arm": "C", "block": 1}, {"id": "r02", "arm": "A", "block": 1},
                  {"id": "r03", "arm": "E", "block": 1}]}


class Driver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = self.tmp.name
        self.base = os.path.join(self.d, "base.raw")
        with open(self.base, "wb") as f:
            f.write(b"base")
        self.runs = os.path.join(self.d, "runs")
        self.ran, self.logs = [], []

    def order(self, data=None):
        p = os.path.join(self.d, "order.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data or ORDER, f)
        return p

    def args(self, *extra, order=None):
        return stop_runs.parser().parse_args(["--order", order or self.order(), "--base", self.base,
                                              "--runs", self.runs, *extra])

    def runner(self, cmd, out, timeout):
        self.ran.append((os.path.basename(out), cmd))
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"status": "passed", "code": 0}, f)
        return 0

    def drive(self, a, times, free=100e9):
        clock = iter(times)
        last = [times[-1]]

        def now():
            last[0] = next(clock, last[0])
            return last[0]
        return stop_runs.drive(a, clock=now, free=lambda _: free, runner=self.runner,
                               copier=lambda s, d: open(d, "wb").close(), log=self.logs.append)

    def test_runs_in_order_with_the_drivers_variables(self):
        self.assertEqual(self.drive(self.args(), [utc(22, 0)]), 0)
        self.assertEqual([r for r, _ in self.ran], ["r01", "r02", "r03"])
        cmd = self.ran[2][1]
        for want in ("RUN_ID=r03", "ARM=E", "LOAD_STOP=10", "FREE_FLOOR_GB=15", f"BASE={self.base}"):
            self.assertIn(want, cmd)
        info = read_json(os.path.join(self.runs, "r01", "driver.json"))
        self.assertEqual((info["lab_exit"], info["working_copy"]), (0, "removed"))
        self.assertFalse(os.path.exists(os.path.join(self.runs, "r01", "disk.raw")))

    def test_refuses_runs_not_listed_done_or_out_of_order(self):
        self.assertEqual(self.drive(self.args("--only", "r09"), [utc(22, 0)]), 2)
        self.assertEqual(self.drive(self.args("--only", "r02"), [utc(22, 0)]), 2)  # r01 is next
        self.assertEqual(self.drive(self.args("--only", "r01"), [utc(22, 0)]), 0)
        self.assertEqual(self.drive(self.args("--only", "r01"), [utc(22, 0)]), 2)  # never repeated
        self.assertEqual([r for r, _ in self.ran], ["r01"])
        self.assertIn("isn't in the order file", self.logs[0])

    def test_refuses_to_start_in_the_quiet_window_and_writes_nothing(self):
        for t in (utc(4, 20), utc(4, 0)):
            self.assertEqual(self.drive(self.args(), [t]), 2)
        self.assertEqual(self.drive(self.args(), [utc(22, 0)], free=14e9), 2)
        self.assertEqual(self.ran, [])
        self.assertFalse(os.path.exists(self.runs))

    def test_no_new_run_after_the_last_start(self):
        self.assertEqual(self.drive(self.args(), [utc(3, 50), utc(3, 50), utc(3, 51), utc(3, 56)]), 1)
        self.assertEqual([r for r, _ in self.ran], ["r01"])
        res = read_json(os.path.join(self.runs, "r02", "result.json"))
        self.assertEqual(res["code"], stop_runs.INTERRUPTED)
        self.assertIn("03:55", res["status"])
        self.assertFalse(os.path.exists(os.path.join(self.runs, "r03")))  # left alone, listed in the log
        self.assertIn("r03", self.logs[-1])

    def test_floor_before_each_copy(self):
        frees = iter([100e9, 100e9, 10e9])
        a = self.args()
        rc = stop_runs.drive(a, clock=lambda: utc(22, 0), free=lambda _: next(frees), runner=self.runner,
                             copier=lambda s, d: open(d, "wb").close(), log=self.logs.append)
        self.assertEqual(rc, 1)
        self.assertEqual([r for r, _ in self.ran], ["r01"])
        res = read_json(os.path.join(self.runs, "r02", "result.json"))
        self.assertIn("below the floor", res["status"])

    def test_bad_order_files(self):
        bad = [{**ORDER, "runs": ORDER["runs"] + [{"id": "r01", "arm": "A"}]},  # listed twice
               {**ORDER, "runs": [{"id": "r01", "arm": "Z"}]},  # no such arm
               {**ORDER, "vars": {"DISK": "/x"}},  # set by the driver
               {**ORDER, "arms": {**ORDER["arms"], "A": {"RUN_ID": "x"}}},
               {**ORDER, "runs": [{"id": "../r01", "arm": "A"}]},
               {**ORDER, "extra": 1}]
        for data in bad:
            with self.assertRaises(stop_runs.Refused, msg=data):
                stop_runs.load_order(self.order(data))

    def test_secrets_come_from_the_environment_and_are_not_written(self):
        with self.assertRaises(stop_runs.Refused):
            stop_runs.load_order(self.order({**ORDER, "vars": {**ORDER["vars"], "ROOT_PASSWORD": "x"}}))
        os.environ.pop("ROOT_PASSWORD", None)
        self.assertEqual(self.drive(self.args("--secret-env", "ROOT_PASSWORD"), [utc(22, 0)]), 2)  # unset
        self.assertEqual(self.drive(self.args("--secret-env", "SETTLE"), [utc(22, 0)]), 2)  # not a secret
        os.environ["ROOT_PASSWORD"] = "hunter2"
        self.addCleanup(os.environ.pop, "ROOT_PASSWORD", None)
        self.assertEqual(self.drive(self.args("--secret-env", "ROOT_PASSWORD", "--dry-run"), [utc(22, 0)]), 0)
        self.assertEqual(self.drive(self.args("--secret-env", "ROOT_PASSWORD", "--only", "r01"), [utc(22, 0)]), 0)
        self.assertIn("ROOT_PASSWORD=hunter2", self.ran[0][1])  # lab.py gets it
        with open(os.path.join(self.runs, "r01", "driver.json"), encoding="utf-8") as f:
            written = f.read()
        self.assertNotIn("hunter2", written)
        self.assertIn("ROOT_PASSWORD=***", written)
        self.assertFalse(any("hunter2" in x for x in self.logs))

    def test_order_sha256(self):
        p = self.order()
        _, digest = stop_runs.load_order(p)
        self.assertEqual(self.drive(self.args("--order-sha256", "0" * 64, order=p), [utc(22, 0)]), 2)
        self.assertEqual(self.drive(self.args("--order-sha256", digest, "--dry-run", order=p), [utc(22, 0)]), 0)
        self.assertEqual(self.ran, [])  # dry run
        self.assertFalse(os.path.exists(self.runs))


if __name__ == "__main__":
    unittest.main()
