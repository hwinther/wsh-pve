"""The MCP server (mcp_server.py) against a real guest, driven by the MCP Python SDK's own client over stdio.

Boots an Alpine Linux CD (x86_64, no Sun software) under `lab.py serve`, starts the server with that lab
VM as its only allowed VM and checks what an assistant would do: list the VMs, wait for the login prompt
on the serial console, log in, run a command and read its output, type on the display keyboard, take
screenshots (a valid PNG of the size reported, scaled on request), read the screen as text, and that a
VM not on the allow-list is refused and the power/monitor tools are absent unless enabled.

Runs in the MCP image (mcp.Dockerfile on top of the lab image):

    docker run --rm -v /srv/iso:/iso:ro -e MCP_TEST_ISO=/iso/alpine-virt-3.24.4-x86_64.iso \
      --entrypoint /opt/wsh-lab-mcp/bin/python wsh-lab-mcp -m unittest -v tests/test_mcp_server.py

  MCP_TEST_ISO    an Alpine x86_64 CD (standard or virt); without it the pinned one below is downloaded
                  and its sha256 checked, into MCP_TEST_CACHE (default /tmp/wsh-lab-mcp-test)
  MCP_TEST_ACCEL  kvm or tcg (default: kvm when /dev/kvm can be opened, else tcg)
"""
import asyncio
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

ISO_URL = "https://dl-cdn.alpinelinux.org/alpine/v3.24/releases/x86_64/alpine-virt-3.24.4-x86_64.iso"
ISO_SHA256 = "157d353f8e54252cad2d9812a0d56bb7fa2231fc154a110e1d180d7480ef8b4f"
BOOT_TIMEOUT = 600  # TCG on a shared runner: Alpine reaches its login prompt in ~30-90 s


def alpine_iso():
    if os.environ.get("MCP_TEST_ISO"):
        return os.environ["MCP_TEST_ISO"]
    cache = os.environ.get("MCP_TEST_CACHE", "/tmp/wsh-lab-mcp-test")
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, os.path.basename(ISO_URL))
    for attempt in (1, 2):
        if os.path.exists(path):
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            if h.hexdigest() == ISO_SHA256:
                return path
            os.unlink(path)
        if attempt == 1:
            with urllib.request.urlopen(ISO_URL, timeout=300) as r, open(path + ".part", "wb") as f:
                shutil.copyfileobj(r, f)
            os.replace(path + ".part", path)
    raise RuntimeError(f"{ISO_URL}: sha256 isn't {ISO_SHA256}")


def accel():
    if os.environ.get("MCP_TEST_ACCEL"):
        return os.environ["MCP_TEST_ACCEL"]
    try:
        os.close(os.open("/dev/kvm", os.O_RDWR))
        return "kvm"
    except OSError:
        return "tcg"


class Keys(unittest.TestCase):
    """Key names and chords, without a guest."""

    def test_display_chords(self):
        import mcp_server as s

        self.assertEqual(s.display_chord("ctrl-alt-delete"), ["ctrl", "alt", "delete"])
        self.assertEqual(s.display_chord("Ctrl+Alt+Del"), ["ctrl", "alt", "delete"])
        self.assertEqual(s.display_chord("Stop-A"), ["stop", "a"])
        self.assertEqual(s.display_chord("L1-A"), ["stop", "a"])
        self.assertEqual(s.display_chord("ret"), ["ret"])
        self.assertEqual(s.display_chord("A"), ["shift", "a"])
        self.assertEqual(s.display_chord("-"), ["minus"])
        self.assertEqual(s.display_chord("shift-f1"), ["shift", "f1"])
        with self.assertRaises(ValueError):
            s.display_chord("ctrl-$(reboot)")

    def test_serial_keys(self):
        import mcp_server as s

        self.assertEqual(s.serial_key("ctrl-c"), ("key", "ctrl-c"))
        self.assertEqual(s.serial_key("ctrl-z"), ("text", "\x1a"))
        self.assertEqual(s.serial_key("Return"), ("key", "enter"))
        self.assertEqual(s.serial_key("f2"), ("key", "f2"))
        with self.assertRaises(ValueError):
            s.serial_key("Stop-A")

    def test_disabled_tools_are_absent(self):
        out = subprocess.run([sys.executable, os.path.join(HERE, "mcp_server.py"), "--lab", "x=/nonexistent",
                              "--check"], capture_output=True, text=True, check=True).stdout
        tools = set(json.loads(out)["tools"])
        self.assertEqual(tools, {"list_vms", "vm_status", "screenshot", "screen_text", "serial_read", "wait_for",
                                 "audio_capture", "audio_feed", "audio_feed_status", "send_keys", "type_text",
                                 "serial_release", "mouse", "cpu_sample"})
        out = subprocess.run([sys.executable, os.path.join(HERE, "mcp_server.py"), "--lab", "x=/nonexistent",
                              "--allow-reset", "--allow-hmp", "--check"], capture_output=True, text=True,
                             check=True).stdout
        self.assertTrue({"reset_vm", "hmp"} <= set(json.loads(out)["tools"]))
        self.assertNotIn("stop_vm", json.loads(out)["tools"])

    def test_audio_bus(self):
        """audio_capture's checks of a PVE VM's QEMU, with a made-up command line and config (no VM)."""
        from unittest import mock

        import mcp_server as s

        t = s.PveTarget("9001", None)
        t.conf = (time.time() + 60, {"vga": "cg3,display=dbus,mesa=0", "audio0": "device=cs4231,driver=none"})
        with mock.patch.object(t, "pid", return_value=None):
            with self.assertRaisesRegex(s.ToolError, "not running"):
                t.audio_bus()
        with mock.patch.object(t, "pid", return_value=4321):
            bus = "unix:path=/run/wsh-dbus-display/9001.sock"
            with mock.patch.object(s.dbus_audio, "qemu_audio_bus", return_value=(bus, True)):
                self.assertEqual(t.audio_bus(), bus)
            with mock.patch.object(s.dbus_audio, "qemu_audio_bus", return_value=(bus, False)):
                with self.assertRaisesRegex(s.ToolError, r"no audio on its D-Bus display.*`qm set 9001 --audio0 "
                                                         r"device=cs4231,driver=dbus`"):
                    t.audio_bus()
            with mock.patch.object(s.dbus_audio, "qemu_audio_bus", return_value=(None, False)):
                with self.assertRaisesRegex(s.ToolError, r"`qm set 9001 --vga cg3,display=dbus --audio0 "
                                                         r"device=cs4231,driver=dbus`"):
                    t.audio_bus()

    def test_nothing_allowed_refuses_to_start(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "mcp_server.py")], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nothing allowed", r.stderr)


SUN_MOUSE = [{"name": "QEMU Sun Mouse", "index": 0, "current": True, "absolute": False}]
PC_TABLET = [{"name": "QEMU PS/2 Mouse", "index": 0, "current": False, "absolute": False},
             {"name": "QEMU HID Tablet", "index": 1, "current": True, "absolute": True}]


class FakeQmp:
    """What lab.Machine sends over QMP, recorded; query-mice and query-status answered."""

    def __init__(self, mice):
        self.mice, self.sent = mice, []

    def cmd(self, name, /, **args):
        self.sent.append((name, args))
        return {"query-mice": self.mice, "query-status": {"status": "running"}}.get(name, {})

    def pointer_events(self):
        return [a["events"] for n, a in self.sent if n == "input-send-event"]


class FakeProc:
    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        return None


class FakeTarget:
    """A VM as the tools see it (PveTarget/LabTarget): `call` goes to a real lab.Machine whose QMP is fake."""
    kind = "pve"

    def __init__(self, mice, screen=(1024, 768), display=True):
        import lab
        from PIL import Image

        self.id, self.display, self.work = "9001", display, tempfile.mkdtemp(prefix="mcp-fake-")
        self.m = lab.Machine.__new__(lab.Machine)
        self.m.qmp, self.m.proc = FakeQmp(mice), FakeProc(4242)
        self.png = os.path.join(self.work, "screen.png")
        Image.new("RGB", screen).save(self.png)

    def call(self, op, *args, **kw):
        import mcp_server as s

        if op not in s.OPS:
            raise AssertionError(f"{op} isn't in OPS")
        return getattr(self.m, op)(*args, **kw)

    def has_display(self):
        return self.display

    def screendump(self):
        return self.png


def call_tool(target, name, **args):
    """A tool called through the MCP server's own tool manager (argument validation included), with a fake
    server whose only VM is `target`. Returns the structured result; a tool error raises ToolError."""
    from types import SimpleNamespace

    import mcp_server as s

    srv = SimpleNamespace(a=SimpleNamespace(allow_reset=False, allow_stop=False, allow_hmp=False),
                          target=lambda vm: target)
    res = asyncio.run(s.build(srv).call_tool(name, args))
    if getattr(res, "is_error", False):
        raise s.ToolError(" ".join(getattr(c, "text", "") for c in res.content))
    return res.structured_content


class Pointer(unittest.TestCase):
    """The mouse tool against fake QMP: the events it sends for a relative Sun mouse and an absolute tablet."""

    def setUp(self):
        self.addCleanup(lambda: [shutil.rmtree(t.work, ignore_errors=True) for t in getattr(self, "made", [])])
        self.made = []

    def vm(self, mice, **kw):
        t = FakeTarget(mice, **kw)
        self.made.append(t)
        return t

    def test_rel_steps(self):
        import mcp_server as s

        self.assertEqual(s.rel_steps(0, 0, 4), [])
        for dx, dy, step in ((10, -6, 4), (-300, 7, 4), (127, 127, 127), (5, 0, 1)):
            steps = s.rel_steps(dx, dy, step)
            self.assertEqual((sum(a for a, _ in steps), sum(b for _, b in steps)), (dx, dy))
            self.assertTrue(all(abs(a) <= step and abs(b) <= step for a, b in steps))

    def test_abs_value(self):
        import mcp_server as s

        self.assertEqual(s.abs_value(0, 1024), 15)
        self.assertEqual(s.abs_value(1023, 1024), 32751)
        self.assertEqual(s.abs_value(512, 1024), 16399)

    def test_sun_mouse_moves_in_small_relative_steps(self):
        t = self.vm(SUN_MOUSE)
        r = call_tool(t, "mouse", vm="9001", dx=10, dy=-6, step_ms=0, wake=False)
        self.assertEqual((r["mode"], r["pointer"], r["moved"], r["events"]), ("rel", "QEMU Sun Mouse", [10, -6], 3))
        evs = t.m.qmp.pointer_events()
        self.assertEqual(len(evs), 3)  # one input-send-event per step: the Sun mouse clips a packet to +-127
        self.assertTrue(all(e["type"] == "rel" and abs(e["data"]["value"]) <= 4 for batch in evs for e in batch))
        self.assertEqual(sum(e["data"]["value"] for b in evs for e in b if e["data"]["axis"] == "x"), 10)
        self.assertEqual(sum(e["data"]["value"] for b in evs for e in b if e["data"]["axis"] == "y"), -6)

    def test_sun_mouse_click_and_refusals(self):
        t = self.vm(SUN_MOUSE)
        r = call_tool(t, "mouse", vm="9001", action="click", button="middle", hold_ms=20, wake=False)
        self.assertEqual((r["clicks"], r["button"], r["events"]), (1, "middle", 2))
        self.assertEqual(t.m.qmp.pointer_events(),
                         [[{"type": "btn", "data": {"down": True, "button": "middle"}}],
                          [{"type": "btn", "data": {"down": False, "button": "middle"}}]])
        import mcp_server as s

        with self.assertRaisesRegex(s.ToolError, "relative"):
            call_tool(t, "mouse", vm="9001", x=10, y=10)
        with self.assertRaisesRegex(s.ToolError, "no absolute pointer"):
            call_tool(t, "mouse", vm="9001", x=10, y=10, mode="abs")
        with self.assertRaisesRegex(s.ToolError, "needs dx/dy"):
            call_tool(t, "mouse", vm="9001", action="drag")
        with self.assertRaises(s.ToolError):  # outside the schema's range
            call_tool(t, "mouse", vm="9001", dx=5000)
        self.assertEqual(len(t.m.qmp.pointer_events()), 2)  # the refusals sent nothing

    def test_drag_presses_moves_releases(self):
        t = self.vm(SUN_MOUSE)
        r = call_tool(t, "mouse", vm="9001", action="drag", dx=-8, step=4, step_ms=0, hold_ms=10,
                      wake=False)
        evs = t.m.qmp.pointer_events()
        self.assertEqual(r["events"], 4)
        self.assertEqual(evs[0], [{"type": "btn", "data": {"down": True, "button": "left"}}])
        self.assertEqual(evs[1:3], [[{"type": "rel", "data": {"axis": "x", "value": -4}}]] * 2)
        self.assertEqual(evs[3], [{"type": "btn", "data": {"down": False, "button": "left"}}])

    def test_sun_mouse_wakes_solaris_first(self):
        """By default a Sun mouse gets the wake burst before the motion: a one-pixel wiggle that ends where
        it started, which Solaris's ms module counts off the 48 packets it throws away."""
        import lab

        t = self.vm(SUN_MOUSE)
        r = call_tool(t, "mouse", vm="9001", dx=8, step_ms=0)
        evs = t.m.qmp.pointer_events()
        self.assertEqual((r["wake_packets"], r["events"]), (lab.SUN_MOUSE_WAKE, 2))
        self.assertEqual(len(evs), lab.SUN_MOUSE_WAKE + 2)
        wiggle = [[{"type": "rel", "data": {"axis": "x", "value": v}}] for v in (1, -1)] * (lab.SUN_MOUSE_WAKE // 2)
        self.assertEqual(evs[:lab.SUN_MOUSE_WAKE], wiggle)
        self.assertEqual(evs[lab.SUN_MOUSE_WAKE:], [[{"type": "rel", "data": {"axis": "x", "value": 4}}]] * 2)
        # a tablet (or the PS/2 mouse of a PC) gets none
        t = self.vm(PC_TABLET)
        r = call_tool(t, "mouse", vm="9001", dx=3, mode="rel")
        self.assertNotIn("wake_packets", r)
        self.assertEqual(len(t.m.qmp.pointer_events()), 1)

    def test_tablet_absolute_double_click(self):
        t = self.vm(PC_TABLET)
        r = call_tool(t, "mouse", vm="9001", action="click", x=1023, y=0, button="right", count=2, hold_ms=10)
        self.assertEqual((r["mode"], r["pointer"], r["at"], r["events"]), ("abs", "QEMU HID Tablet", [1023, 0], 5))
        evs = t.m.qmp.pointer_events()
        self.assertEqual(evs[0], [{"type": "abs", "data": {"axis": "x", "value": 32751}},
                                  {"type": "abs", "data": {"axis": "y", "value": 21}}])
        self.assertEqual([b[0]["data"]["down"] for b in evs[1:]], [True, False, True, False])
        import mcp_server as s

        with self.assertRaisesRegex(s.ToolError, "outside the 1024x768"):
            call_tool(t, "mouse", vm="9001", x=1024, y=0)
        with self.assertRaisesRegex(s.ToolError, "absolute"):
            call_tool(t, "mouse", vm="9001", dx=5)

    def test_tablet_vm_can_use_its_relative_mouse(self):
        t = self.vm(PC_TABLET)
        r = call_tool(t, "mouse", vm="9001", dx=3, mode="rel")
        self.assertEqual((r["mode"], r["events"]), ("rel", 1))
        self.assertEqual(t.m.qmp.pointer_events(), [[{"type": "rel", "data": {"axis": "x", "value": 3}}]])

    def test_no_display_or_no_mouse(self):
        import mcp_server as s

        with self.assertRaisesRegex(s.ToolError, "no display"):
            call_tool(self.vm(SUN_MOUSE, display=False), "mouse", vm="9001", dx=1)
        with self.assertRaisesRegex(s.ToolError, "no pointing device"):
            call_tool(self.vm([]), "mouse", vm="9001", dx=1)

    def test_machine_pointer_takes_pointer_events_only(self):
        t = self.vm(SUN_MOUSE)
        for bad in (["key", "a", True], ["abs", "x", 40000], ["btn", "back", True], ["rel", "z", 1],
                    ["rel", "x", "1"], ["btn", "left", 1]):
            with self.assertRaises(ValueError):
                t.m.pointer([bad])
        self.assertEqual(t.m.qmp.sent, [])
        self.assertEqual(t.m.mice(), SUN_MOUSE)


class CpuSample(unittest.TestCase):
    """cpu_sample against a fake QEMU process that uses half a core."""

    def target(self):
        t = FakeTarget(SUN_MOUSE)
        self.addCleanup(shutil.rmtree, t.work, True)
        t0 = time.monotonic()
        t.m.cpu_seconds = lambda: 0.5 * (time.monotonic() - t0)
        return t

    def test_mean_and_samples(self):
        r = call_tool(self.target(), "cpu_sample", vm="9001", seconds=1, samples=4)
        self.assertEqual((len(r["samples_pct"]), r["interval_s"], r["state"], r["pid"]), (4, 0.25, "running", 4242))
        self.assertAlmostEqual(r["mean_pct"], 50, delta=5)
        self.assertTrue(r["min_pct"] <= r["mean_pct"] <= r["max_pct"])
        self.assertAlmostEqual(r["seconds"], 1, delta=0.3)

    def test_short_intervals_are_merged(self):
        r = call_tool(self.target(), "cpu_sample", vm="9001", seconds=1, samples=24)
        self.assertEqual(len(r["samples_pct"]), 4)  # at most one per 0.25 s

    def test_limits_and_restart(self):
        import mcp_server as s

        t = self.target()
        with self.assertRaises(s.ToolError):
            call_tool(t, "cpu_sample", vm="9001", seconds=121)
        pids = iter([1, 2])
        t.m.status = lambda sample=0.5: {"running": True, "pid": next(pids), "state": "running"}
        with self.assertRaisesRegex(s.ToolError, "restarted"):
            call_tool(t, "cpu_sample", vm="9001", seconds=1, samples=1)


class FeedTarget:
    """A VM whose audio input is a fake QEMU that records (tests/test_dbus_audio.py's FakeQemuIn, peer to
    peer): each feed_source() starts a new one."""
    kind = "lab"

    def __init__(self, reads=40):
        self.id, self.reads, self.qemus = "9001", reads, []

    def feed_source(self, **kw):
        import socket

        import dbus_audio
        from tests.test_dbus_audio import FakeQemuIn

        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        q = FakeQemuIn("read", sock=theirs, reads=self.reads)
        q.start()
        self.qemus.append(q)
        return dbus_audio.ToneSource(ours, **kw)


@unittest.skipUnless(sys.platform.startswith("linux"), "Unix sockets with fd passing (Linux)")
class AudioFeed(unittest.TestCase):
    """audio_feed and audio_feed_status through the server's tool manager, against a fake QEMU that records."""

    def setUp(self):
        from types import SimpleNamespace

        import mcp_server as s

        self.dir = tempfile.mkdtemp(prefix="mcp-feed-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.t = FeedTarget()
        self.srv = SimpleNamespace(a=SimpleNamespace(allow_reset=False, allow_stop=False, allow_hmp=False,
                                                     audio_dir=None), feeds={}, target=lambda vm: self.t)
        self.mcp = s.build(self.srv)
        self.addCleanup(lambda: [f.stop() for f in self.srv.feeds.values()])

    def call(self, name, **args):
        import mcp_server as s

        res = asyncio.run(self.mcp.call_tool(name, args))
        if getattr(res, "is_error", False):
            raise s.ToolError(" ".join(getattr(c, "text", "") for c in res.content))
        return res.structured_content

    def test_tone_waits_for_the_end(self):
        t0 = time.monotonic()
        r = self.call("audio_feed", vm="9001", seconds=1, hz=400)
        self.assertGreaterEqual(time.monotonic() - t0, 1)
        self.assertEqual((r["source"], r["running"], r["stopped_early"], r["reads"], r["format"], r["input_enabled"]),
                         ("square 400 Hz -12 dBFS", False, False, 40, "16-bit signed 44100 Hz 2 ch", True))
        self.assertEqual(r["sent_s"], 0.4)
        self.assertNotIn("notes", r)
        self.assertIsNone(self.t.qemus[0].error)

    def test_background_feed_status_and_stop(self):
        import mcp_server as s

        r = self.call("audio_feed", vm="9001", seconds=20, waveform="sine", level_dbfs=-6, wait=False)
        self.assertTrue(r["running"])
        self.assertGreater(r["left_s"], 15)
        self.assertEqual(r["source"], "sine 400 Hz -6 dBFS")
        with self.assertRaisesRegex(s.ToolError, "a feed is running"):
            self.call("audio_feed", vm="9001", seconds=1)
        r = self.call("audio_feed_status", vm="9001", wait_s=1)
        self.assertTrue(r["running"])
        self.assertEqual(r["reads"], 40)
        r = self.call("audio_feed_status", vm="9001", stop=True)
        self.assertEqual((r["running"], r["stopped_early"]), (False, True))
        r = self.call("audio_feed", vm="9001", seconds=0.5, source="silence")  # the next one may start
        self.assertEqual((r["source"], r["reads"]), ("silence", 40))
        self.assertEqual(set(b"".join(self.t.qemus[1].got)), {0})

    def test_never_read(self):
        self.t.reads = 0
        r = self.call("audio_feed", vm="9001", seconds=1.2)
        self.assertEqual(r["reads"], 0)
        self.assertIn("QEMU never read", r["notes"][0])
        self.assertEqual(self.call("audio_feed_status", vm="9001")["reads"], 0)

    def test_wav_only_from_the_audio_dir(self):
        import struct

        import mcp_server as s

        with self.assertRaisesRegex(s.ToolError, "--audio-dir"):
            self.call("audio_feed", vm="9001", source="wav", wav="/etc/passwd")
        self.srv.a.audio_dir = self.dir
        with self.assertRaisesRegex(s.ToolError, "not in the --audio-dir"):
            self.call("audio_feed", vm="9001", source="wav", wav="../../etc/passwd")
        data = struct.pack("<4000h", *([8000] * 2000 + [-8000] * 2000))  # 0.5 s at 8 kHz mono
        with open(os.path.join(self.dir, "x.wav"), "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE")
            f.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16))
            f.write(b"data" + struct.pack("<I", len(data)) + data)
        r = self.call("audio_feed", vm="9001", source="wav", wav="x.wav", seconds=1)
        self.assertEqual((r["source"], r["reads"], r["padded_s"]), ("wav x.wav (8000 Hz, 1 ch, 0.5 s)", 40, 0.0))
        left = struct.unpack("<" + "h" * (40 * 882), b"".join(self.t.qemus[0].got))[::2]
        self.assertEqual((left[0], left[-1]), (7999, -7999))  # 0.4 s of it, the change at 0.25 s; scaled by 32767/32768

    def test_lab_vm_without_the_dbus_display(self):
        import mcp_server as s

        out = tempfile.mkdtemp(dir=self.dir)
        with open(os.path.join(out, "qemu.cmd"), "w", encoding="utf-8") as f:
            f.write("qemu-system-sparc -M SS-5 -audiodev wav,id=snd0 -display none\n")
        with self.assertRaisesRegex(s.ToolError, "peer-to-peer D-Bus display"):
            s.LabTarget("x", out, None).feed_source()


class AlpineGuest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.mkdtemp(prefix="mcp-test-")
        cls.run_dir = os.path.join(cls.work, "run")
        qemu = ["qemu-system-x86_64", "-accel", accel(), "-m", "512", "-cdrom", alpine_iso(), "-boot", "d",
                "-vga", "std", "-nic", "none"]
        with open(os.path.join(cls.work, "serve.log"), "wb") as log:
            cls.serve = subprocess.Popen([sys.executable, os.path.join(HERE, "lab.py"), "serve", "--out",
                                          cls.run_dir, "--no-ocr", "--", *qemu], stdout=log, stderr=subprocess.STDOUT)
        end = time.time() + 60
        while not os.path.exists(os.path.join(cls.run_dir, "ctl.sock")):
            if cls.serve.poll() is not None or time.time() > end:
                raise RuntimeError("lab.py serve didn't start:\n" + open(os.path.join(cls.work, "serve.log")).read())
            time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        subprocess.run([sys.executable, os.path.join(HERE, "lab.py"), "ctl", "--out", cls.run_dir, "stop"],
                       capture_output=True, timeout=60)
        try:
            cls.serve.wait(30)
        except subprocess.TimeoutExpired:
            cls.serve.kill()
        if os.environ.get("MCP_TEST_KEEP"):
            print(f"kept {cls.work}", file=sys.stderr)
        else:
            shutil.rmtree(cls.work, ignore_errors=True)

    def test_drive_the_guest(self):
        asyncio.run(self.drive())

    def test_exits_when_the_client_is_gone(self):
        """A client that goes away during a long wait_for: the server exits at once, not when the wait ends."""
        srv = subprocess.Popen([sys.executable, os.path.join(HERE, "mcp_server.py"), "--lab",
                                f"alpine={self.run_dir}"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        for msg in ({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                        "protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "test", "version": "0"}}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                        "name": "wait_for",
                        "arguments": {"vm": "alpine", "pattern": "never-printed", "timeout_s": 300}}}):
            srv.stdin.write((json.dumps(msg) + "\n").encode())
            srv.stdin.flush()
        self.assertIn(b'"id":1', srv.stdout.readline().replace(b" ", b""))
        time.sleep(3)  # the wait is running
        self.assertIsNone(srv.poll())
        t0 = time.time()
        srv.stdin.close()
        srv.wait(30)
        self.assertLess(time.time() - t0, 10)
        srv.stdout.close()

    async def drive(self):
        from mcp import ClientSession, StdioServerParameters, stdio_client
        from PIL import Image

        params = StdioServerParameters(command=sys.executable, args=[
            os.path.join(HERE, "mcp_server.py"), "--lab", f"alpine={self.run_dir}"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()

            async def call(name, **args):
                res = await s.call_tool(name, args)
                self.assertFalse(res.is_error, f"{name}: {res.content}")
                return res

            tools = {t.name: t for t in (await s.list_tools()).tools}
            for absent in ("reset_vm", "stop_vm", "hmp"):
                self.assertNotIn(absent, tools)
            self.assertTrue(tools["screenshot"].annotations.read_only_hint)
            self.assertTrue(tools["type_text"].annotations.destructive_hint)
            self.assertTrue(tools["audio_capture"].annotations.read_only_hint)

            vms = (await call("list_vms")).structured_content["vms"]
            self.assertEqual([(v["vm"], v["kind"], v["arch"], v["display"], v["running"]) for v in vms],
                             [("alpine", "lab", "x86_64", "framebuffer", True)])
            st = (await call("vm_status", vm="alpine")).structured_content
            self.assertEqual(st["state"], "running")
            self.assertIsInstance(st["cpu_pct"], float)

            # Alpine's inittab runs a getty on ttyS0, the lab's serial port
            m = (await call("wait_for", vm="alpine", pattern=r"login: $", timeout_s=BOOT_TIMEOUT)).structured_content
            self.assertTrue(m["matched"], m)
            t = (await call("type_text", vm="alpine", text="root\n", to="serial")).structured_content
            self.assertIsInstance(t["serial_cursor"], int)
            m = (await call("wait_for", vm="alpine", pattern=r"# $", cursor=t["serial_cursor"],
                            timeout_s=60)).structured_content
            self.assertTrue(m["matched"], m)
            t = (await call("type_text", vm="alpine", text="echo mcp-$((6*7)); uname -m\n",
                            to="serial")).structured_content
            m = (await call("wait_for", vm="alpine", pattern=r"^mcp-(\d+)\s*$", cursor=t["serial_cursor"],
                            timeout_s=60)).structured_content
            self.assertTrue(m["matched"], m)
            self.assertEqual(m["groups"], ["42"])
            m = (await call("wait_for", vm="alpine", pattern=r"^x86_64\s*$", timeout_s=30)).structured_content
            self.assertTrue(m["matched"], m)
            # a timeout is a result, not an error, and says what it saw
            m = (await call("wait_for", vm="alpine", pattern="never-printed", timeout_s=2)).structured_content
            self.assertFalse(m["matched"])
            rd = (await call("serial_read", vm="alpine", cursor=t["serial_cursor"], max_chars=20)).structured_content
            # max_chars counts the raw console output; escape sequences are removed after the cut, so the
            # text can be shorter (19 when a cut sequence fell inside the 20 characters)
            self.assertTrue(0 < len(rd["text"]) <= 20, rd["text"])
            self.assertTrue(rd["more"])

            # the serial terminal as text; the same screen twice is "unchanged"
            term = (await call("screen_text", vm="alpine", source="terminal")).structured_content
            self.assertIn("mcp-42", term["text"])
            again = (await call("screen_text", vm="alpine", source="terminal",
                                if_changed_since=term["screen_id"])).structured_content
            self.assertTrue(again["unchanged"])

            # the display keyboard: log in on the VGA console, write to the serial port from there
            await call("type_text", vm="alpine", text="root\n", to="display")
            await asyncio.sleep(3)
            t = (await call("type_text", vm="alpine", text="echo from-the-$((1+1))nd-console > /dev/ttyS0\n",
                            to="display")).structured_content
            self.assertEqual(t["to"], "display")
            m = (await call("wait_for", vm="alpine", pattern=r"from-the-2nd-console", cursor=t["serial_cursor"],
                            timeout_s=60)).structured_content
            self.assertTrue(m["matched"], m)
            k = (await call("send_keys", vm="alpine", keys=["ctrl-l", "shift-tab", "ret"],
                            to="display")).structured_content
            self.assertEqual(k["sent"], 3)

            # screenshots: a PNG of the size reported, scaled on request
            res = await call("screenshot", vm="alpine", max_width=0)
            meta = res.structured_content
            img = [c for c in res.content if c.type == "image"]
            self.assertEqual(len(img), 1)
            self.assertEqual(img[0].mime_type, "image/png")
            data =base64.b64decode(img[0].data)
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.size, (meta["width"], meta["height"]))
                self.assertGreaterEqual(im.width, 640)
                lo, hi = im.convert("L").getextrema()
                self.assertLess(lo, hi, "the screenshot is blank")
            small = await call("screenshot", vm="alpine", max_width=320)
            png = base64.b64decode([c for c in small.content if c.type == "image"][0].data)
            with Image.open(io.BytesIO(png)) as im:
                self.assertEqual(im.width, 320)

            # the display as text (OCR), when the image has tesseract
            if shutil.which("tesseract"):
                txt = (await call("screen_text", vm="alpine", source="display")).structured_content
                self.assertRegex(txt["text"], r"(?i)login|alpine|localhost")
                self.assertIn(txt["method"], ("vga-text", "ocr"))  # the text buffer while in a text mode

            # refused: a VM that isn't on the allow-list, PVE VMID or name
            for vm in ("100", "other"):
                res = await s.call_tool("screenshot", {"vm": vm})
                self.assertTrue(res.is_error)
                self.assertIn("isn't one this server may touch", res.content[0].text)
            res = await s.call_tool("hmp", {"vm": "alpine", "command": "info status"})
            self.assertTrue(res.is_error)
            # audio_capture is for PVE VMs (the D-Bus display); a lab VM records into audio.wav
            res = await s.call_tool("audio_capture", {"vm": "alpine", "seconds": 1})
            self.assertTrue(res.is_error)
            self.assertIn("audio.wav", res.content[0].text)


if __name__ == "__main__":
    unittest.main()
