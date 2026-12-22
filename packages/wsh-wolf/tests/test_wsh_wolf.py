"""Unit tests for the wsh-wolf command (packages/wsh-wolf/scripts/wsh-wolf) against a fake root: the
state made by wsh-wolf-state, fake /proc entries, a stand-in systemctl and a stand-in Wolf API on a
Unix socket (no package, no root, no systemd, no Wolf):

    python3 -m unittest discover -s packages/wsh-wolf/tests -v
"""

import contextlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(PKG))
WORK = tempfile.mkdtemp(prefix="wsh-wolf-test-")
ROOT = os.path.join(WORK, "root")
LIB = os.path.join(WORK, "lib")
SYSTEMCTL_LOG = os.path.join(WORK, "systemctl.log")
# Unix socket paths are short (108 bytes): the API's socket in its own short directory
SOCK_DIR = tempfile.mkdtemp(prefix="ww")
SOCK = os.path.join(SOCK_DIR, "wolf.sock")

os.makedirs(LIB)
shutil.copy(os.path.join(PKG, "scripts", "wsh-wolf-state"), LIB)
shutil.copy(os.path.join(REPO, "e2e", "streaming", "wolf-config.py"), LIB)
with open(os.path.join(WORK, "systemctl"), "w") as f:
    f.write(f'#!/bin/sh\necho "$*" >> "{SYSTEMCTL_LOG}"\n'
            'case $1 in is-active) echo active ;; is-enabled) echo enabled ;; esac\n')
os.chmod(os.path.join(WORK, "systemctl"), 0o755)

os.environ.update(WSH_WOLF_ROOT=ROOT, WSH_WOLF_PROC=os.path.join(ROOT, "proc"), WSH_WOLF_LIB=LIB,
                  WSH_WOLF_SHARE=os.path.join(PKG, "scripts"),
                  WSH_WOLF_SYSTEMCTL=os.path.join(WORK, "systemctl"), WOLF_SOCKET_PATH=SOCK)
# a script without .py: its loader named explicitly
loader = importlib.machinery.SourceFileLoader("wsh_wolf", os.path.join(PKG, "scripts", "wsh-wolf"))
ww = importlib.util.module_from_spec(importlib.util.spec_from_loader("wsh_wolf", loader))
loader.exec_module(ww)

STATE = os.path.join(ROOT, "var/lib/wsh-wolf")
CONF = os.path.join(ROOT, "etc/wsh-wolf/wsh-wolf.conf")
CERT = "-----BEGIN CERTIFICATE-----\nMIIBfixture\n-----END CERTIFICATE-----\n"


def tearDownModule():
    shutil.rmtree(WORK, ignore_errors=True)
    shutil.rmtree(SOCK_DIR, ignore_errors=True)


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def read(path):
    with open(path) as f:
        return f.read()


def state(*args):
    return subprocess.run(["sh", os.path.join(LIB, "wsh-wolf-state"), *args], capture_output=True,
                          text=True, env=dict(os.environ, ROOT=ROOT, PROC=f"{ROOT}/proc",
                                              SHARE=os.path.join(PKG, "scripts")))


def proc(pid, comm, exe, st="S"):
    d = os.path.join(ROOT, "proc", str(pid))
    write(f"{d}/comm", f"{comm}\n")
    write(f"{d}/status", f"Name:\t{comm}\nState:\t{st} (x)\n")
    os.symlink(exe, f"{d}/exe")


def config_toml(titles, clients=0, uuid=None):
    lines = ['hostname = "wsh-pve"'] + ([f'uuid = "{uuid}"'] if uuid is not None else [])
    lines += ["[[profiles]]", 'id = "moonlight-profile-id"']
    for t in titles:
        lines += ["[[profiles.apps]]", f'title = "{t}"']
    for i in range(clients):
        lines += ["[[paired_clients]]", f"client_cert = {json.dumps(CERT)}",
                  f'app_state_folder = "{i}"']
    return "\n".join(lines) + "\n"


def handmade():
    """a hand-made setup as wolf-start leaves it (no uuid in its config, one paired client)"""
    write(f"{ROOT}/etc/wolf/cfg/config.toml", config_toml(["100 wisp"], clients=1))
    write(f"{ROOT}/etc/wolf/cfg/key.pem", "HANDMADE KEY\n", 0o600)
    write(f"{ROOT}/etc/wolf/cfg/cert.pem", "HANDMADE CERT\n")
    write(f"{ROOT}/etc/default/wsh-wolf", 'WOLF_VMIDS="100"\nWOLF_HOSTNAME="pve-handmade"\n')


class FakeWolf:
    """Wolf's API on a Unix socket: GET clients and pair/pending, POST pair/client and
    unpair/client (as Wolf answers them: 404 for a client it hasn't paired)"""

    def __init__(self, clients=(), pending=(), pair_answer=None):
        self.clients, self.pending = list(clients), list(pending)
        self.pair_answer = pair_answer or {"success": True}
        self.posts = []
        wolf = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, obj, status=200):
                data = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/api/v1/clients":
                    self.reply({"success": True, "clients": wolf.clients})
                elif self.path == "/api/v1/pair/pending":
                    self.reply({"success": True, "requests": wolf.pending})
                else:
                    self.reply({"success": False}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                wolf.posts.append((self.path, body))
                if self.path == "/api/v1/unpair/client":
                    left = [c for c in wolf.clients if c["client_id"] != body.get("client_id")]
                    if len(left) == len(wolf.clients):
                        self.reply({"success": False, "error": "Client not found"}, 404)
                    else:
                        wolf.clients = left
                        self.reply({"success": True})
                else:
                    self.reply(wolf.pair_answer)

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

            def get_request(self):
                request, _ = super().get_request()
                return request, ("local", 0)

        if os.path.exists(SOCK):
            os.unlink(SOCK)
        self.server = Server(SOCK, Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        os.unlink(SOCK)


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(ROOT, ignore_errors=True)
        os.makedirs(f"{ROOT}/proc")
        if os.path.exists(SYSTEMCTL_LOG):
            os.unlink(SYSTEMCTL_LOG)
        self.wolf = None

    def tearDown(self):
        if self.wolf:
            self.wolf.close()

    def fresh(self, vmids="100"):
        r = state("init")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(CONF, "a") as f:
            f.write(f'WOLF_VMIDS="{vmids}"\n')

    def run_cli(self, *argv):
        """(exit status, JSON result) of wsh-wolf ARGV --output-format json"""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ww.main([*argv, "--output-format", "json"])
        return rc, json.loads(out.getvalue())

    def systemctl_calls(self):
        return read(SYSTEMCTL_LOG).splitlines() if os.path.exists(SYSTEMCTL_LOG) else []


class Status(Base):
    def checks(self, result):
        return {c["id"]: c for c in result["checks"]}

    def test_fresh_without_wolf(self):
        self.fresh()
        rc, r = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertEqual(r["api-version"], 1)
        self.assertRegex(r["uuid"], r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        self.assertEqual(r["vmids"], [100])
        self.assertEqual(r["unit"], {"name": "wsh-wolf.service", "active": "unknown",
                                     "enabled": "unknown"})
        self.assertIsNone(r["collision"])
        self.assertFalse(r["running"])
        self.assertFalse(r["api"])
        self.assertEqual(r["hostname"], "wsh-pve")
        self.assertIsNone(r["streamed-vmids"])
        self.assertFalse(r["restart-needed"])
        self.assertEqual(r["hand-made"], [])
        c = self.checks(r)
        self.assertEqual(list(c), ["unit", "vms", "wolf", "uinput", "buses"])
        self.assertTrue(c["unit"]["ok"])
        self.assertTrue(c["vms"]["ok"])
        self.assertFalse(c["wolf"]["ok"])
        self.assertIn("systemctl start wsh-wolf.service", c["wolf"]["fix"])
        self.assertFalse(c["uinput"]["ok"])
        self.assertFalse(c["buses"]["ok"])
        self.assertNotIn("fix", c["unit"])
        for i in r["issues"]:
            self.assertIn(i["level"], ("info", "warning", "error"))

    def test_systemd_unit_state(self):
        self.fresh()
        os.makedirs(f"{ROOT}/run/systemd/system")
        rc, r = self.run_cli("status")
        self.assertEqual(r["unit"]["active"], "active")
        self.assertEqual(r["unit"]["enabled"], "enabled")

    def test_no_vms_and_bad_vmids(self):
        self.fresh(vmids="")
        c = self.checks(self.run_cli("status")[1])
        self.assertFalse(c["vms"]["ok"])
        self.assertIn("WOLF_VMIDS", c["vms"]["fix"])
        self.fresh(vmids="100 win98")
        c = self.checks(self.run_cli("status")[1])
        self.assertFalse(c["vms"]["ok"])
        self.assertIn("win98", c["vms"]["text"])

    def test_running_wolf(self):
        self.fresh(vmids="100 101")
        write(f"{STATE}/config.toml", config_toml(["100 wisp"], clients=2), 0o600)
        os.makedirs(f"{ROOT}/dev")
        write(f"{ROOT}/dev/uinput", "")
        os.makedirs(f"{ROOT}/srv/wsh-dbus-display")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        self.wolf = FakeWolf(pending=[{"pair_secret": "s", "client_ip": "192.0.2.5"}])
        rc, r = self.run_cli("status")
        self.assertTrue(r["running"])
        self.assertTrue(r["api"])
        self.assertEqual(r["streamed-vmids"], [100])
        self.assertTrue(r["restart-needed"])
        self.assertEqual(r["paired-clients"], 2)
        self.assertEqual(r["pending-pairings"], 1)
        self.assertTrue(all(c["ok"] for c in r["checks"]), r["checks"])
        self.assertTrue(any(i["level"] == "warning" and "systemctl restart" in i["text"]
                            for i in r["issues"]))

    def test_wolf_without_api(self):
        self.fresh()
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        c = self.checks(self.run_cli("status")[1])
        self.assertFalse(c["wolf"]["ok"])
        self.assertIn("doesn't answer", c["wolf"]["text"])

    def test_handmade_in_the_way(self):
        handmade()
        os.makedirs(f"{ROOT}/etc/systemd/system")
        shutil.copy(os.path.join(REPO, "packages", "wsh-wolf", "tests", "hand-made",
                                 "wsh-wolf.service"),
                    f"{ROOT}/etc/systemd/system/wsh-wolf.service")
        state("init")
        proc(7, "wolf", "/usr/local/bin/wolf")
        rc, r = self.run_cli("status")
        self.assertEqual(r["uuid"], "")
        self.assertIn("hand-made wsh-wolf.service", r["collision"])
        c = self.checks(r)
        self.assertFalse(c["unit"]["ok"])
        self.assertIn("wolf-start --stop", c["unit"]["fix"])
        self.assertFalse(r["running"])  # wolf-start's Wolf isn't the package's
        self.assertEqual(r["hand-made"], ["/etc/wolf/cfg/config.toml", "/etc/wolf/cfg/key.pem",
                                          "/etc/wolf/cfg/cert.pem", "/etc/default/wsh-wolf"])
        self.assertEqual(r["hostname"], "pve-handmade")
        texts = " ".join(i["text"] for i in r["issues"])
        self.assertIn("wsh-wolf new-uuid", texts)
        self.assertIn("wsh-wolf migrate", texts)

    def test_no_state(self):
        rc, r = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertIsNone(r["uuid"])
        self.assertTrue(any(i["level"] == "error" and "dpkg --configure -a" in i["text"]
                            for i in r["issues"]))

    def test_text_output(self):
        self.fresh()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ww.main(["status"]), 0)
        self.assertIn("checks:", out.getvalue())
        self.assertIn("FAIL Wolf isn't running", out.getvalue())

    def test_text_output_no_apps_while_stopped(self):
        # a VM removed while Wolf was stopped (or before it stopped) stays in the config.toml of
        # Wolf's last start: the text doesn't show those as Wolf's apps, the JSON keeps them
        self.fresh(vmids="")
        write(f"{STATE}/config.toml", config_toml(["9302 wisp"]), 0o600)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ww.main(["status"]), 0)
        self.assertNotIn("Wolf's apps", out.getvalue())
        self.assertEqual(self.run_cli("status")[1]["streamed-vmids"], [9302])

    def test_text_output_apps_while_running(self):
        self.fresh(vmids="100")
        write(f"{STATE}/config.toml", config_toml(["100 wisp"]), 0o600)
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        self.wolf = FakeWolf()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ww.main(["status"]), 0)
        self.assertRegex(out.getvalue(), r"(?m)^Wolf's apps:  100$")


    def test_app_without_name_needs_a_restart(self):
        # Wolf started while VM 101 had no bus, so its app is titled "101"; the VM runs now
        self.fresh(vmids="100 101")
        write(f"{STATE}/config.toml", config_toml(["100 wisp", "101"]), 0o600)
        bus = f"{ROOT}/srv/wsh-dbus-display"
        write(f"{bus}/100.sock", "")
        write(f"{bus}/101.sock", "")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        wc = ww.wolf_config()
        with mock.patch.object(wc, "bus_admits", lambda path, timeout=2.0: ("ok", "")),                 mock.patch.object(wc, "vm_name", lambda path: ("win98", "")):
            rc, r = self.run_cli("status")
        self.assertEqual(r["streamed-vmids"], [100, 101])
        self.assertTrue(r["restart-needed"])
        texts = [i["text"] for i in r["issues"]]
        self.assertTrue(any("'101 win98'" in t and "systemctl restart" in t for t in texts), texts)
        self.assertFalse(any("VM 100" in t for t in texts), texts)
        os.unlink(f"{bus}/101.sock")
        rc, r = self.run_cli("status")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restart-needed"])
        self.assertTrue(any("'101 win98'" in i["text"] for i in r["issues"]))
        self.assertEqual(self.systemctl_calls(), [])

    def test_app_without_name_while_its_vm_is_off(self):
        # no bus now either: a restart wouldn't name it, so no restart is asked for
        self.fresh(vmids="100 101")
        write(f"{STATE}/config.toml", config_toml(["100 wisp", "101"]), 0o600)
        os.makedirs(f"{ROOT}/srv/wsh-dbus-display")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_cli("status")
        self.assertFalse(r["restart-needed"])
        self.assertFalse(any("Moonlight shows" in i["text"] for i in r["issues"]))

    def test_app_without_name_when_the_bus_gives_none(self):
        self.fresh(vmids="101")
        write(f"{STATE}/config.toml", config_toml(["101"]), 0o600)
        write(f"{ROOT}/srv/wsh-dbus-display/101.sock", "")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        wc = ww.wolf_config()
        with mock.patch.object(wc, "bus_admits", lambda path, timeout=2.0: ("ok", "")),                 mock.patch.object(wc, "vm_name", lambda path: (None, "no Name")):
            rc, r = self.run_cli("status")
        self.assertFalse(r["restart-needed"])


class Vms(Base):
    def test_name_learned_while_running_is_available_after_stop(self):
        self.fresh(vmids="101")
        wc = ww.wolf_config()
        with mock.patch.object(wc, "bus_admits", return_value=("ok", "")), \
                mock.patch.object(wc, "vm_name", return_value=("guest", "")):
            self.assertEqual(self.run_cli("vms")[0], 0)

        rc, r = self.run_cli("vms")
        self.assertEqual(rc, 0, r)
        vm = r["vms"][0]
        self.assertEqual((vm["bus"], vm["name"], vm["title"]), ("missing", "guest", "101 guest"))

    def test_missing_refused_and_named(self):
        self.fresh(vmids="100 101 102")
        bus = f"{ROOT}/srv/wsh-dbus-display"
        os.makedirs(bus)
        # 101: a bus that closes the connection right away (as dbus-daemon does to a uid its
        # policy doesn't admit)
        refusing = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        short = os.path.join(SOCK_DIR, "101.sock")
        refusing.bind(short)
        refusing.listen(4)
        os.symlink(short, f"{bus}/101.sock")
        stop = threading.Event()

        def refuse():
            refusing.settimeout(0.2)
            while not stop.is_set():
                try:
                    conn, _ = refusing.accept()
                    conn.close()
                except OSError:
                    pass

        t = threading.Thread(target=refuse, daemon=True)
        t.start()
        wc = ww.wolf_config()
        real_admits = wc.bus_admits

        def admits(path, timeout=2.0):
            return ("ok", "") if path.endswith("/102.sock") else real_admits(path, timeout)

        try:
            with mock.patch.object(wc, "bus_admits", admits), \
                    mock.patch.object(wc, "vm_name", lambda path: ("wisp", "")):
                rc, r = self.run_cli("vms")
        finally:
            stop.set()
            t.join()
            refusing.close()
            os.unlink(short)
        self.assertEqual(rc, 0)
        vms = {vm["vmid"]: vm for vm in r["vms"]}
        self.assertEqual(vms[100]["bus"], "missing")
        self.assertEqual(vms[100]["title"], "100")
        self.assertIsNone(vms[100]["name"])
        self.assertEqual(vms[100]["socket"], "/srv/wsh-dbus-display/100.sock")
        self.assertEqual(vms[101]["bus"], "refused")
        self.assertIn("qm set 101 --dbus-display-uids", vms[101]["issues"][0]["text"])
        self.assertEqual(vms[101]["issues"][0]["level"], "error")
        self.assertEqual(vms[102]["bus"], "ok")
        self.assertEqual(vms[102]["name"], "wisp")
        self.assertEqual(vms[102]["title"], "102 wisp")
        self.assertEqual(vms[102]["issues"], [])
        self.assertIsNone(vms[102]["streamed"])  # Wolf doesn't run

    def test_denied_directory_is_not_a_listed_uid_problem(self):
        self.fresh(vmids="100")
        os.makedirs(f"{ROOT}/srv/wsh-dbus-display")
        wc = ww.wolf_config()
        denied = ("refused", "can't reach the socket (Permission denied)")
        with mock.patch.object(wc, "bus_admits", lambda path, timeout=2.0: denied):
            rc, r = self.run_cli("vms")
        self.assertEqual(rc, 0)
        vm = r["vms"][0]
        self.assertEqual(vm["bus"], "refused")  # the JSON value is unchanged
        text = vm["issues"][0]["text"]
        self.assertEqual(vm["issues"][0]["level"], "error")
        self.assertIn("may not be running", text)
        self.assertIn("qm status 100", text)
        self.assertIn("qm set 100 --dbus-display-uids", text)

    def test_streamed(self):
        self.fresh(vmids="100 101")
        write(f"{STATE}/config.toml", config_toml(["100 wisp"]), 0o600)
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_cli("vms")
        vms = {vm["vmid"]: vm for vm in r["vms"]}
        self.assertTrue(vms[100]["streamed"])
        self.assertFalse(vms[101]["streamed"])
        self.assertTrue(any("systemctl restart" in i["text"] for i in vms[101]["issues"]))

    def test_streamed_without_name(self):
        self.fresh(vmids="100 101")
        write(f"{STATE}/config.toml", config_toml(["100 wisp", "101"]), 0o600)
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        wc = ww.wolf_config()
        with mock.patch.object(wc, "bus_admits", lambda path, timeout=2.0: ("ok", "")),                 mock.patch.object(wc, "vm_name", lambda path: ("win98", "")):
            rc, r = self.run_cli("vms")
        vms = {vm["vmid"]: vm for vm in r["vms"]}
        self.assertEqual(vms[101]["title"], "101 win98")
        self.assertTrue(vms[101]["streamed"])
        self.assertEqual(len(vms[101]["issues"]), 1)
        self.assertIn("Moonlight shows its app as '101'", vms[101]["issues"][0]["text"])
        self.assertEqual(vms[100]["issues"], [])  # Wolf has a name for it already

    def test_invalid(self):
        self.fresh(vmids="100 win98")
        rc, r = self.run_cli("vms")
        self.assertEqual([vm["vmid"] for vm in r["vms"]], [100])
        self.assertEqual(r["invalid"], ["win98"])


@contextlib.contextmanager
def refusing_bus(path):
    """a bus at path that closes each connection right away, as dbus-daemon does to a uid its
    policy doesn't admit (the socket in SOCK_DIR, linked from path: socket paths are short)"""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    short = os.path.join(SOCK_DIR, os.path.basename(path))
    sock.bind(short)
    sock.listen(4)
    os.symlink(short, path)
    stop = threading.Event()

    def refuse():
        sock.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = sock.accept()
                conn.close()
            except OSError:
                pass

    t = threading.Thread(target=refuse, daemon=True)
    t.start()
    try:
        yield
    finally:
        stop.set()
        t.join()
        sock.close()
        os.unlink(short)
        os.unlink(path)


class StatusRefusedBuses(Base):
    """status names a listed VM whose bus refuses this container, as vms does (issue #599: all
    checks were OK while one VM's app could only show the offline picture)"""

    def test_refused_missing_and_ok(self):
        self.fresh(vmids="100 101 102")
        bus = f"{ROOT}/srv/wsh-dbus-display"
        os.makedirs(bus)
        write(f"{bus}/102.sock", "")
        wc = ww.wolf_config()
        real_admits = wc.bus_admits
        probed = []

        def admits(path, timeout=2.0):
            probed.append(os.path.basename(path))
            return ("ok", "") if path.endswith("/102.sock") else real_admits(path, timeout)

        with refusing_bus(f"{bus}/101.sock"), mock.patch.object(wc, "bus_admits", admits):
            rc, r = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(probed), ["101.sock", "102.sock"])  # 100 has no socket
        refused = [i for i in r["issues"] if "dbus-display-uids" in i["text"]]
        self.assertEqual(len(refused), 1, r["issues"])
        self.assertEqual(refused[0]["level"], "error")
        self.assertTrue(refused[0]["text"].startswith("VM 101: Its bus refused this container"),
                        refused[0]["text"])
        self.assertIn("qm set 101 --dbus-display-uids", refused[0]["text"])
        # the same text as vms gives, after the VM's id
        with refusing_bus(f"{bus}/101.sock"):
            vms = {vm["vmid"]: vm for vm in self.run_cli("vms")[1]["vms"]}
        self.assertEqual(refused[0]["text"], "VM 101: " + vms[101]["issues"][0]["text"])
        # an issue, not a check: the checks stay as they were
        self.assertTrue({c["id"]: c for c in r["checks"]}["buses"]["ok"])

    def test_denied_socket(self):
        self.fresh(vmids="100")
        write(f"{ROOT}/srv/wsh-dbus-display/100.sock", "")
        wc = ww.wolf_config()
        denied = ("refused", "can't reach the socket (Permission denied)")
        with mock.patch.object(wc, "bus_admits", lambda path, timeout=2.0: denied):
            rc, r = self.run_cli("status")
        texts = [i["text"] for i in r["issues"] if i["level"] == "error"]
        self.assertEqual(len(texts), 1, r["issues"])
        self.assertTrue(texts[0].startswith("VM 100: Access to its bus was denied"), texts[0])
        self.assertIn("qm status 100", texts[0])

    def test_no_socket_no_probe(self):
        self.fresh(vmids="100 101")
        os.makedirs(f"{ROOT}/srv/wsh-dbus-display")
        wc = ww.wolf_config()

        def admits(path, timeout=2.0):
            raise AssertionError(f"probed {path}")

        with mock.patch.object(wc, "bus_admits", admits):
            rc, r = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertFalse(any("dbus-display-uids" in i["text"] for i in r["issues"]), r["issues"])


class Clients(Base):
    def test_clients_and_pending(self):
        self.wolf = FakeWolf(clients=[{"client_id": "123", "app_state_folder": "4242",
                                       "settings": {}}],
                             pending=[{"pair_secret": "secret", "client_ip": "192.0.2.5"}])
        rc, r = self.run_cli("clients")
        self.assertEqual(rc, 0)
        self.assertEqual(r["clients"], [{"client-id": "123", "app-state-folder": "4242"}])
        self.assertEqual(r["pending"], [{"client-ip": "192.0.2.5"}])
        self.assertNotIn("secret", json.dumps(r))

    def test_without_wolf(self):
        rc, r = self.run_cli("clients")
        self.assertEqual(rc, 1)
        self.assertIn("doesn't answer", r["error"])


class Pair(Base):
    def test_pin_checked(self):
        rc, r = self.run_cli("pair", "12a4")
        self.assertEqual(rc, 1)
        self.assertIn("isn't a PIN", r["error"])

    def test_no_request(self):
        self.wolf = FakeWolf()
        rc, r = self.run_cli("pair", "1234", "--timeout", "0.3")
        self.assertEqual(rc, 1)
        self.assertIn("no pair request within", r["error"])
        self.assertEqual(self.wolf.posts, [])

    def test_answers_newest_or_chosen(self):
        self.wolf = FakeWolf(pending=[{"pair_secret": "a", "client_ip": "192.0.2.5"},
                                      {"pair_secret": "b", "client_ip": "192.0.2.6"}])
        rc, r = self.run_cli("pair", "1234")
        self.assertEqual(rc, 0)
        self.assertEqual(r, {"api-version": 1, "paired": True, "client-ip": "192.0.2.6"})
        self.assertEqual(self.wolf.posts, [("/api/v1/pair/client", {"pair_secret": "b",
                                                                    "pin": "1234"})])
        rc, r = self.run_cli("pair", "5678", "--client-ip", "192.0.2.5")
        self.assertEqual(r["client-ip"], "192.0.2.5")
        self.assertEqual(self.wolf.posts[-1][1], {"pair_secret": "a", "pin": "5678"})

    def test_refused_pin(self):
        self.wolf = FakeWolf(pending=[{"pair_secret": "a", "client_ip": "192.0.2.5"}],
                             pair_answer={"success": False})
        rc, r = self.run_cli("pair", "1234")
        self.assertEqual(rc, 1)
        self.assertIn("didn't take the PIN", r["error"])


class Unpair(Base):
    IDS = ("12927186214380532451", "12927007641245510980", "8812674123906421557")

    def wolf_with_clients(self):
        self.wolf = FakeWolf(clients=[{"client_id": i, "app_state_folder": i, "settings": {}}
                                      for i in self.IDS])

    def test_by_id(self):
        self.wolf_with_clients()
        rc, r = self.run_cli("unpair", self.IDS[2])
        self.assertEqual(rc, 0, r)
        self.assertEqual(r, {"api-version": 1, "unpaired": True, "client-id": self.IDS[2],
                             "app-state-folder": self.IDS[2]})
        self.assertEqual(self.wolf.posts, [("/api/v1/unpair/client", {"client_id": self.IDS[2]})])
        self.assertEqual([c["client-id"] for c in self.run_cli("clients")[1]["clients"]],
                         list(self.IDS[:2]))

    def test_by_first_digits(self):
        self.wolf_with_clients()
        rc, r = self.run_cli("unpair", "129270")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["client-id"], self.IDS[1])
        self.assertEqual(self.wolf.posts, [("/api/v1/unpair/client", {"client_id": self.IDS[1]})])

    def test_ambiguous_unknown_and_invalid(self):
        self.wolf_with_clients()
        rc, r = self.run_cli("unpair", "1292")
        self.assertEqual(rc, 1)
        self.assertIn("starts the ids of 2 paired clients", r["error"])
        rc, r = self.run_cli("unpair", "4444")
        self.assertEqual(rc, 1)
        self.assertIn("no paired client 4444", r["error"])
        for bad in ("123", "wisp", "12927186214380532451x"):
            rc, r = self.run_cli("unpair", bad)
            self.assertEqual(rc, 1)
            self.assertIn("isn't a client id", r["error"])
        self.assertEqual(self.wolf.posts, [])

    def test_wolf_error(self):
        # paired when listed, gone when asked (another unpair in between): Wolf's own error
        self.wolf_with_clients()
        real_api = ww.api

        def api(path, body=None, timeout=5.0):
            if path == "unpair/client":
                self.wolf.clients = []
            return real_api(path, body, timeout)

        with mock.patch.object(ww, "api", api):
            rc, r = self.run_cli("unpair", self.IDS[0])
        self.assertEqual(rc, 1)
        self.assertIn("HTTP 404: Client not found", r["error"])

    def test_without_wolf(self):
        rc, r = self.run_cli("unpair", self.IDS[0])
        self.assertEqual(rc, 1)
        self.assertIn("doesn't answer", r["error"])

    def test_text_output(self):
        self.wolf_with_clients()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ww.main(["unpair", self.IDS[0]]), 0)
        self.assertEqual(out.getvalue(), f"unpaired {self.IDS[0]}: that client must pair again\n")


class Migrate(Base):
    def package_state(self):
        """a package state of its own (a fresh install, Wolf ran and a client paired since)"""
        self.fresh(vmids="200")
        write(f"{STATE}/config.toml", config_toml(["200"], clients=2, uuid=read(f"{STATE}/uuid").strip()),
              0o600)
        write(f"{STATE}/key.pem", "PACKAGE KEY\n", 0o600)
        write(f"{STATE}/cert.pem", "PACKAGE CERT\n", 0o600)

    def test_nothing_to_take(self):
        self.package_state()
        rc, r = self.run_cli("migrate")
        self.assertEqual(rc, 1)
        self.assertIn("no hand-made Wolf setup", r["error"])

    def test_takes_it_again(self):
        self.package_state()
        before = {f: read(f"{STATE}/{f}") for f in ("config.toml", "key.pem", "cert.pem", "uuid")}
        before_conf = read(CONF)
        handmade()
        rc, r = self.run_cli("migrate")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["uuid"], "")
        for f in ("config.toml", "key.pem", "cert.pem"):
            self.assertEqual(read(f"{STATE}/{f}"), read(f"{ROOT}/etc/wolf/cfg/{f}"))
        self.assertEqual(oct(os.stat(f"{STATE}/key.pem").st_mode & 0o777), "0o600")
        self.assertIn('WOLF_VMIDS="100"', read(CONF))
        backup = ROOT + r["backup"]
        self.assertTrue(r["backup"].startswith("/var/lib/wsh-wolf/before-migrate-"))
        for f, text in before.items():
            self.assertEqual(read(f"{backup}/{f}"), text)
        self.assertEqual(read(f"{backup}/wsh-wolf.conf"), before_conf)
        self.assertFalse(r["restarted"])
        self.assertTrue(any("took the hand-made Wolf setup again" in line for line in r["log"]))
        self.assertIn("again", read(f"{STATE}/migration.log"))
        self.assertEqual(self.systemctl_calls(), [])

    def test_refused_while_wolf_runs(self):
        self.package_state()
        handmade()
        before = read(f"{STATE}/config.toml")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_cli("migrate")
        self.assertEqual(rc, 1)
        self.assertIn("--restart", r["error"])
        self.assertEqual(read(f"{STATE}/config.toml"), before)

    def test_restart(self):
        self.package_state()
        handmade()
        os.makedirs(f"{ROOT}/run/systemd/system")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_cli("migrate", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restarted"])
        self.assertEqual(self.systemctl_calls(), ["stop wsh-wolf.service", "start wsh-wolf.service"])
        self.assertEqual(read(f"{STATE}/uuid").strip(), "")

    def test_unreadable_handmade_config_changes_nothing(self):
        self.package_state()
        handmade()
        write(f"{ROOT}/etc/wolf/cfg/config.toml", "this is = = not toml\n")
        before = {f: read(f"{STATE}/{f}") for f in ("config.toml", "key.pem", "uuid")}
        rc, r = self.run_cli("migrate")
        self.assertEqual(rc, 1)
        self.assertIn("nothing was changed", r["error"])
        self.assertEqual({f: read(f"{STATE}/{f}") for f in before}, before)


class NewUuid(Base):
    def migrated(self):
        handmade()
        state("init")
        self.assertEqual(read(f"{STATE}/uuid").strip(), "")

    def test_empty_uuid(self):
        self.migrated()
        rc, r = self.run_cli("new-uuid")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["previous"], "")
        self.assertRegex(r["uuid"], r"^[0-9a-f-]{36}$")
        self.assertEqual(read(f"{STATE}/uuid").strip(), r["uuid"])
        self.assertFalse(r["restart-needed"])
        self.assertIn("made a new host uuid", read(f"{STATE}/migration.log"))

    def test_refuses_a_uuid_without_force(self):
        self.fresh()
        old = read(f"{STATE}/uuid").strip()
        rc, r = self.run_cli("new-uuid")
        self.assertEqual(rc, 1)
        self.assertIn("--force", r["error"])
        self.assertEqual(read(f"{STATE}/uuid").strip(), old)
        rc, r = self.run_cli("new-uuid", "--force")
        self.assertEqual(rc, 0)
        self.assertEqual(r["previous"], old)
        self.assertNotEqual(r["uuid"], old)

    def test_running_wolf(self):
        self.migrated()
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_cli("new-uuid")
        self.assertTrue(r["restart-needed"])
        self.assertEqual(self.systemctl_calls(), [])
        rc, r = self.run_cli("new-uuid", "--force", "--restart")
        self.assertEqual(rc, 1)  # no systemd here
        os.makedirs(f"{ROOT}/run/systemd/system")
        rc, r = self.run_cli("new-uuid", "--force", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restarted"])
        self.assertFalse(r["restart-needed"])
        self.assertEqual(self.systemctl_calls(), ["restart wsh-wolf.service"])

    def test_restart_refused_with_handmade_unit(self):
        self.migrated()
        os.makedirs(f"{ROOT}/run/systemd/system")
        write(f"{ROOT}/etc/systemd/system/wsh-wolf.service", "[Service]\nExecStart=/usr/local/bin/wolf-start --exec\n")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_cli("new-uuid", "--restart")
        self.assertEqual(rc, 1)
        self.assertIn("isn't the package's to restart", r["error"])
        self.assertEqual(read(f"{STATE}/uuid").strip(), "")
        self.assertEqual(self.systemctl_calls(), [])


def admits_but(refused=(), ok=()):
    """a stand-in for wolf-config.py's bus_admits: these VMs' buses refuse, these admit, the
    others are missing"""
    def admits(path, timeout=2.0):
        vmid = int(os.path.basename(path).split(".")[0])
        if vmid in refused:
            return "refused", "The connection is closed"
        return ("ok", "") if vmid in ok else ("missing", "")
    return admits


class AddRemoveVm(Base):
    def setUp(self):
        super().setUp()
        self.wc = ww.wolf_config()

    def run_with_buses(self, *argv, refused=(), ok=()):
        with mock.patch.object(self.wc, "bus_admits", admits_but(refused, ok)), \
                mock.patch.object(self.wc, "vm_name", lambda path: ("wisp", "")):
            return self.run_cli(*argv)

    def vmids_lines(self):
        return [line for line in read(CONF).splitlines() if line.startswith("WOLF_VMIDS=")]

    def test_add_keeps_the_rest_of_the_file(self):
        self.fresh(vmids="100")
        before = read(CONF)
        os.chmod(CONF, 0o640)
        rc, r = self.run_with_buses("add-vm", "102", "101", "102", ok=(102,))
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["vmids"], [100, 102, 101])
        self.assertEqual(r["added"], [102, 101])
        self.assertEqual(r["unchanged"], [])
        vms = {vm["vmid"]: vm for vm in r["vms"]}
        self.assertEqual(vms[102]["title"], "102 wisp")
        self.assertEqual(vms[101]["bus"], "missing")
        self.assertFalse(r["restarted"])
        self.assertFalse(r["restart-needed"])  # Wolf doesn't run
        # the template's empty line first, fresh()'s after it: only the last one (systemd's) changes
        self.assertEqual(self.vmids_lines(), ['WOLF_VMIDS=""', 'WOLF_VMIDS="100 102 101"'])
        self.assertEqual(read(CONF).replace('"100 102 101"', '"100"'), before)
        self.assertEqual(oct(os.stat(CONF).st_mode & 0o777), "0o640")
        self.assertEqual([f for f in os.listdir(os.path.dirname(CONF)) if f.startswith(".")], [])
        self.assertEqual(ww.parse_vmids(ww.read_settings()["WOLF_VMIDS"]), ([100, 102, 101], []))
        self.assertEqual(self.systemctl_calls(), [])

    def test_add_stopped_vm_with_name_and_rename_it(self):
        self.fresh(vmids="100")
        rc, r = self.run_with_buses("add-vm", "101=guest", "102")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["vmids"], [100, 101, 102])
        self.assertEqual(r["vms"][0]["title"], "101 guest")
        self.assertEqual(r["vms"][0]["bus"], "missing")
        self.assertEqual(self.systemctl_calls(), [])

        mtime = os.stat(CONF).st_mtime_ns
        os.makedirs(f"{ROOT}/run/systemd/system")
        rc, r = self.run_with_buses("add-vm", "101=renamed", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restarted"])
        self.assertEqual(os.stat(CONF).st_mtime_ns, mtime)
        self.assertEqual(self.systemctl_calls(), ["restart wsh-wolf.service"])
        self.assertEqual(self.run_cli("vms")[1]["vms"][1]["title"], "101 renamed")

    def test_restart_applies_an_already_saved_name(self):
        self.fresh(vmids="101")
        write(f"{STATE}/config.toml", config_toml(["101"]), 0o600)
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        os.makedirs(f"{ROOT}/run/systemd/system")

        rc, r = self.run_with_buses("add-vm", "101=guest")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restart-needed"])
        self.assertEqual(self.systemctl_calls(), [])

        rc, r = self.run_with_buses("add-vm", "101=guest", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restarted"])
        self.assertEqual(self.systemctl_calls(), ["restart wsh-wolf.service"])

    def test_add_rejects_unusable_name_before_changes(self):
        self.fresh(vmids="100")
        before = read(CONF)
        rc, r = self.run_with_buses("add-vm", "101=guest", "102=")
        self.assertEqual(rc, 1, r)
        self.assertIn("give a usable name", r["error"])
        self.assertEqual(read(CONF), before)
        self.assertFalse(os.path.exists(ww.NAME_DIR))

    def test_add_without_a_vmids_line(self):
        self.fresh(vmids="100")
        write(CONF, "# only a comment\nWOLF_HOSTNAME=\"pve1\"")
        rc, r = self.run_with_buses("add-vm", "100")
        self.assertEqual(rc, 0, r)
        self.assertEqual(read(CONF), '# only a comment\nWOLF_HOSTNAME="pve1"\nWOLF_VMIDS="100"\n')

    def test_already_listed_changes_nothing(self):
        self.fresh(vmids="100")
        os.makedirs(f"{ROOT}/run/systemd/system")
        mtime = os.stat(CONF).st_mtime_ns
        rc, r = self.run_with_buses("add-vm", "100", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertEqual((r["added"], r["unchanged"], r["vms"]), ([], [100], []))
        self.assertFalse(r["restarted"])
        self.assertEqual(os.stat(CONF).st_mtime_ns, mtime)
        self.assertEqual(self.systemctl_calls(), [])

    def test_refused_bus(self):
        self.fresh(vmids="100")
        before = read(CONF)
        rc, r = self.run_with_buses("add-vm", "101=guest", "102", refused=(102,))
        self.assertEqual(rc, 1)
        self.assertIn("VM 102: Its bus refused this container", r["error"])
        self.assertIn("qm set 102 --dbus-display-uids", r["error"])
        self.assertIn("--force", r["error"])
        self.assertEqual(read(CONF), before)
        self.assertFalse(os.path.exists(ww.NAME_DIR))
        rc, r = self.run_with_buses("add-vm", "101", "102=guest", "--force", refused=(102,))
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["vmids"], [100, 101, 102])
        self.assertEqual({vm["vmid"]: vm["bus"] for vm in r["vms"]}, {101: "missing", 102: "refused"})
        self.assertEqual(r["vms"][1]["title"], "102 guest")

    def test_bad_input(self):
        self.fresh(vmids="100")
        for word in ("win98", "0", "-1", "1234567890", "10 1"):
            rc, r = self.run_with_buses("add-vm", word)
            self.assertEqual(rc, 1, word)
            self.assertIn("isn't a VM id", r["error"])
        self.fresh(vmids="100 win98")
        before = read(CONF)
        for argv in (("add-vm", "101"), ("remove-vm", "100")):
            rc, r = self.run_with_buses(*argv)
            self.assertEqual(rc, 1)
            self.assertIn("aren't VM ids (win98)", r["error"])
        self.assertEqual(read(CONF), before)
        os.unlink(CONF)
        rc, r = self.run_with_buses("add-vm", "101")
        self.assertEqual(rc, 1)
        self.assertIn("no /etc/wsh-wolf/wsh-wolf.conf", r["error"])

    def test_remove(self):
        self.fresh(vmids="100 101 102")
        rc, r = self.run_cli("remove-vm", "101", "103")
        self.assertEqual(rc, 0, r)
        self.assertEqual((r["vmids"], r["removed"], r["unchanged"]), ([100, 102], [101], [103]))
        self.assertEqual(self.vmids_lines()[-1], 'WOLF_VMIDS="100 102"')
        rc, r = self.run_cli("remove-vm", "100", "102")
        self.assertEqual(r["vmids"], [])
        self.assertEqual(self.vmids_lines()[-1], 'WOLF_VMIDS=""')

    def test_running_wolf_and_restart(self):
        self.fresh(vmids="100")
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        rc, r = self.run_with_buses("add-vm", "101")
        self.assertTrue(r["restart-needed"])
        self.assertEqual(self.systemctl_calls(), [])
        rc, r = self.run_cli("remove-vm", "101", "--restart")
        self.assertEqual(rc, 1)  # no systemd here
        self.assertIn("needs systemd", r["error"])
        self.assertEqual(ww.read_settings()["WOLF_VMIDS"], "100 101")
        os.makedirs(f"{ROOT}/run/systemd/system")
        rc, r = self.run_cli("remove-vm", "101", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertTrue(r["restarted"])
        self.assertFalse(r["restart-needed"])
        self.assertEqual(self.systemctl_calls(), ["restart wsh-wolf.service"])

    def test_restart_refused_with_handmade_unit(self):
        self.fresh(vmids="100")
        os.makedirs(f"{ROOT}/run/systemd/system")
        write(f"{ROOT}/etc/systemd/system/wsh-wolf.service", "[Service]\nExecStart=/usr/local/bin/wolf-start --exec\n")
        before = read(CONF)
        rc, r = self.run_with_buses("add-vm", "101", "--restart")
        self.assertEqual(rc, 1)
        self.assertIn("the package's Wolf isn't used", r["error"])
        self.assertEqual(read(CONF), before)
        self.assertEqual(self.systemctl_calls(), [])

    def test_text_output(self):
        self.fresh(vmids="100")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch.object(self.wc, "bus_admits", admits_but(ok=(101,))), \
                mock.patch.object(self.wc, "vm_name", lambda path: ("wisp", "")):
            self.assertEqual(ww.main(["add-vm", "101", "100"]), 0)
        self.assertEqual(out.getvalue().splitlines(),
                         ["added VM 101 wisp", "VM 100 was already in WOLF_VMIDS",
                          "WOLF_VMIDS: 100 101"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ww.main(["remove-vm", "100", "101", "102"]), 0)
        self.assertEqual(out.getvalue().splitlines(),
                         ["removed VM 100", "removed VM 101", "VM 102 was not in WOLF_VMIDS",
                          "WOLF_VMIDS: (none)"])


class Names(Base):
    """wsh-wolf names: the node passes the VMs' names from their configurations"""

    def test_saves_names_without_changing_the_vm_list(self):
        self.fresh(vmids="931 954")
        before = read(CONF)
        rc, r = self.run_cli("names", "954=sol26-ss10-dbri", "931=rh62-ss5", "960=later")
        self.assertEqual(rc, 0, r)
        self.assertEqual((r["saved"], r["unchanged"]), ([954, 931, 960], []))
        self.assertFalse(r["restarted"])
        self.assertFalse(r["restart-needed"])  # Wolf doesn't run
        self.assertEqual(read(CONF), before)
        wc = ww.wolf_config()
        self.assertEqual(wc.cached_name(ww.NAME_DIR, 954), "sol26-ss10-dbri")
        self.assertEqual(wc.cached_name(ww.NAME_DIR, 960), "later")  # not listed: kept for later
        self.assertEqual(self.systemctl_calls(), [])
        # the stopped VMs (no bus) get their names in vms, as Wolf's next start titles them
        titles = {vm["vmid"]: vm["title"] for vm in self.run_cli("vms")[1]["vms"]}
        self.assertEqual(titles, {931: "931 rh62-ss5", 954: "954 sol26-ss10-dbri"})

        rc, r = self.run_cli("names", "954=sol26-ss10-dbri", "931=renamed")
        self.assertEqual(rc, 0, r)
        self.assertEqual((r["saved"], r["unchanged"]), ([931], [954]))
        self.assertEqual(wc.cached_name(ww.NAME_DIR, 931), "renamed")

    def test_a_listed_app_with_another_title_needs_a_restart(self):
        self.fresh(vmids="101")
        write(f"{STATE}/config.toml", config_toml(["101"]), 0o600)
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")

        rc, r = self.run_cli("names", "102=other")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["stale"], [])
        self.assertFalse(r["restart-needed"])  # 102 isn't listed

        rc, r = self.run_cli("names", "101=guest")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["stale"], [101])
        self.assertTrue(r["restart-needed"])
        self.assertEqual(self.systemctl_calls(), [])

        rc, r = self.run_cli("names", "101=guest", "--restart")
        self.assertEqual(rc, 1)  # no systemd here
        self.assertIn("needs systemd", r["error"])
        os.makedirs(f"{ROOT}/run/systemd/system")
        rc, r = self.run_cli("names", "101=guest", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["unchanged"], [101])  # saved already, but the app still says "101"
        self.assertTrue(r["restarted"])
        self.assertEqual(self.systemctl_calls(), ["restart wsh-wolf.service"])

        write(f"{STATE}/config.toml", config_toml(["101 guest"]), 0o600)
        rc, r = self.run_cli("names", "101=guest", "--restart")
        self.assertEqual(rc, 0, r)
        self.assertEqual(r["stale"], [])
        self.assertFalse(r["restarted"])  # the title is right: no restart
        self.assertEqual(self.systemctl_calls(), ["restart wsh-wolf.service"])

    def test_bad_input_saves_nothing(self):
        self.fresh(vmids="100")
        usable = "give a usable name"
        for argv, error in ((["101"], usable), (["101=guest", "102="], usable),
                            (["101=vm101"], usable), (["win98=x"], "isn't a VM id")):
            rc, r = self.run_cli("names", *argv)
            self.assertEqual(rc, 1, argv)
            self.assertIn(error, r["error"])
        self.assertFalse(os.path.exists(ww.NAME_DIR))

    def test_text_output(self):
        self.fresh(vmids="100")
        write(f"{STATE}/config.toml", config_toml(["100"]), 0o600)
        proc(42, "wolf", "/usr/lib/wsh-wolf/wolf")
        self.run_cli("names", "101=other")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ww.main(["names", "100=win98", "101=other"]), 0)
        self.assertEqual(out.getvalue().splitlines(),
                         ["saved the name of VM 100: win98", "VM 101: name other already saved",
                          "Wolf runs: systemctl restart wsh-wolf.service (or --restart) to use the"
                          " names (VM 100)"])


class Unit(Base):
    def test_start_stop_restart(self):
        self.fresh(vmids="100")
        os.makedirs(f"{ROOT}/run/systemd/system")
        for action in ("start", "stop", "restart"):
            rc, r = self.run_cli(action)
            self.assertEqual(rc, 0, r)
            self.assertEqual(r["action"], action)
            self.assertEqual(r["unit"], {"name": "wsh-wolf.service", "active": "active",
                                         "enabled": "enabled"})
            self.assertEqual(r["vmids"], [100])
            self.assertEqual(r["issues"], [])
        self.assertEqual(self.systemctl_calls(),
                         ["start wsh-wolf.service", "is-active wsh-wolf.service",
                          "is-enabled wsh-wolf.service", "stop wsh-wolf.service",
                          "is-active wsh-wolf.service", "is-enabled wsh-wolf.service",
                          "restart wsh-wolf.service", "is-active wsh-wolf.service",
                          "is-enabled wsh-wolf.service"])

    def test_no_vms(self):
        self.fresh(vmids="")
        os.makedirs(f"{ROOT}/run/systemd/system")
        rc, r = self.run_cli("start")
        self.assertEqual(rc, 0, r)
        self.assertIn("doesn't start Wolf", r["issues"][0]["text"])
        rc, r = self.run_cli("stop")
        self.assertEqual(r["issues"], [])

    def test_refused(self):
        self.fresh()
        rc, r = self.run_cli("start")
        self.assertEqual(rc, 1)
        self.assertIn("needs systemd", r["error"])
        os.makedirs(f"{ROOT}/run/systemd/system")
        proc(42, "wolf", "/usr/local/bin/wolf")  # a hand-made Wolf
        rc, r = self.run_cli("restart")
        self.assertEqual(rc, 1)
        self.assertIn("the package's Wolf isn't used", r["error"])
        self.assertEqual(self.systemctl_calls(), [])

    def test_systemctl_fails(self):
        self.fresh()
        os.makedirs(f"{ROOT}/run/systemd/system")
        failing = os.path.join(WORK, "systemctl-fails")
        write(failing, "#!/bin/sh\necho 'Job for wsh-wolf.service failed.' >&2\nexit 1\n", 0o755)
        with mock.patch.object(ww, "SYSTEMCTL", failing):
            rc, r = self.run_cli("start")
        self.assertEqual(rc, 1)
        self.assertIn("systemctl start wsh-wolf.service failed: Job for wsh-wolf.service failed.",
                      r["error"])


if __name__ == "__main__":
    unittest.main()
