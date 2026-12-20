"""Unit tests for wolf-config.py's app titles, VM names and host name (no bus, no Wolf):
python3 -m unittest discover -s e2e/streaming/tests"""

import contextlib
import errno
import importlib.util
import os
import struct
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("wolf_config", os.path.join(HERE, "..", "wolf-config.py"))
wc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wc)


def reply(serial, reply_to, body=b"", signature="", kind=2, error=None):
    """a message as the bus sends it: a method return (or an error) for serial reply_to"""
    fields = [(5, "u", reply_to)] + ([(4, "s", error)] if error else [])
    return wc.dbus_message(serial, fields, signature, body, kind)


def variant_s(value):
    """a body of one variant holding a string, as Properties.Get answers"""
    v = value.encode()
    return b"\1s\0\0" + struct.pack("<I", len(v)) + v + b"\0"


HELLO_REPLY = reply(1, 1, wc.dbus_strings(":1.7"), "s")
NAME_ACQUIRED = wc.dbus_message(2, [(1, "o", "/org/freedesktop/DBus"),
                                    (2, "s", "org.freedesktop.DBus"), (3, "s", "NameAcquired")],
                                "s", wc.dbus_strings(":1.7"), kind=4)


class FakeSocket:
    """a connected bus: answers the authentication, then sends its scripted messages"""

    def __init__(self, messages=(), auth=b"OK 1234deadbeef\r\n", error=None):
        self.chunks = [auth] + list(messages)
        self.sent = b""
        self.error = error
        self.closed = False

    def sendall(self, data):
        self.sent += data

    def recv(self, n):
        if self.error:
            raise self.error
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        # in small pieces, as a socket may deliver them
        if len(chunk) > 7:
            self.chunks.insert(0, chunk[7:])
            chunk = chunk[:7]
        return chunk

    def close(self):
        self.closed = True


def fake_bus(*sockets):
    """bus_connect for the given sockets in turn"""
    it = iter(sockets)

    def connect(path, timeout):
        s = next(it)
        if isinstance(s, OSError):
            raise s
        return s
    return connect


class Messages(unittest.TestCase):

    def test_hello_unchanged(self):
        # the bytes the earlier hand-written dbus_hello() sent
        self.assertEqual(wc.dbus_hello().hex(),
                         "6c01000100000000010000006d00000001016f00150000002f6f72672f667265656465"
                         "736b746f702f4442757300000002017300140000006f72672e667265656465736b746f"
                         "702e4442757300000000030173000500000048656c6c6f00000006017300140000006f"
                         "72672e667265656465736b746f702e4442757300000000")

    def test_get_name_round_trip(self):
        kind, fields, body, endian, length = wc.parse_message(wc.get_vm_name())
        self.assertEqual(kind, 1)
        self.assertEqual(length, len(wc.get_vm_name()))
        self.assertEqual(fields, {1: "/org/qemu/Display1/VM", 2: "org.freedesktop.DBus.Properties",
                                  3: "Get", 6: "org.qemu", 8: "ss"})
        self.assertEqual(body, b"\x14\0\0\0org.qemu.Display1.VM\0\0\0\0\x04\0\0\0Name\0")
        self.assertEqual(len(wc.get_vm_name()) % 8, len(body) % 8)

    def test_partial_message(self):
        msg = reply(3, 2, variant_s("win98"), "v")
        self.assertIsNone(wc.parse_message(msg[:-1]))
        self.assertEqual(wc.parse_message(msg + b"next")[4], len(msg))

    def test_variant_string(self):
        self.assertEqual(wc.variant_string(variant_s("win98"), "<"), "win98")
        self.assertIsNone(wc.variant_string(b"\1u\0\0\5\0\0\0", "<"))

    def test_big_endian_reply(self):
        body = b"\1s\0\0" + struct.pack(">I", 5) + b"win98\0"
        head = bytes([5, 1]) + b"u\0" + struct.pack(">I", 2) + bytes([8, 1]) + b"g\0\1v\0"
        msg = b"B\2\0\1" + struct.pack(">III", len(body), 9, len(head)) + head
        msg += b"\0" * (-len(msg) % 8) + body
        kind, fields, got, endian, _ = wc.parse_message(msg)
        self.assertEqual((kind, fields[5], fields[8]), (2, 2, "v"))
        self.assertEqual(wc.variant_string(got, endian), "win98")


class VmName(unittest.TestCase):

    def name(self, *sockets, **kw):
        with mock.patch.object(wc, "bus_connect", fake_bus(*sockets)), \
                mock.patch.object(wc.time, "sleep"):
            return wc.vm_name("/srv/wsh-dbus-display/101.sock", **kw)

    def test_name(self):
        s = FakeSocket([HELLO_REPLY, NAME_ACQUIRED, reply(3, 2, variant_s("win98"), "v")])
        self.assertEqual(self.name(s), ("win98", ""))
        self.assertTrue(s.sent.startswith(b"\0AUTH EXTERNAL\r\n"))
        self.assertIn(b"BEGIN\r\n" + wc.dbus_hello() + wc.get_vm_name(), s.sent)
        self.assertTrue(s.closed)

    def test_not_running(self):
        self.assertEqual(self.name(OSError(errno.ENOENT, "No such file or directory")),
                         (None, "the VM isn't running (no bus)"))

    def test_refused(self):
        name, why = self.name(FakeSocket([b""]))
        self.assertIsNone(name)
        self.assertIn("closed the connection after authenticating", why)

    def test_name_not_owned_yet_then_owned(self):
        early = FakeSocket([HELLO_REPLY, reply(3, 2, wc.dbus_strings("no owner"), "s", kind=3,
                                               error="org.freedesktop.DBus.Error.ServiceUnknown")])
        later = FakeSocket([HELLO_REPLY, reply(3, 2, variant_s("pve-guest.lan"), "v")])
        self.assertEqual(self.name(early, later), ("pve-guest.lan", ""))

    def test_error_gives_up(self):
        err = "org.freedesktop.DBus.Error.AccessDenied"
        s = FakeSocket([HELLO_REPLY, reply(3, 2, kind=3, error=err)])
        self.assertEqual(self.name(s), (None, f"Properties.Get answered {err}"))

    def test_closed_before_answer(self):
        self.assertEqual(self.name(FakeSocket([HELLO_REPLY])), (None, "no answer to Properties.Get"))

    def test_timeout(self):
        name, why = self.name(FakeSocket(error=TimeoutError("timed out")))
        self.assertIsNone(name)
        self.assertIn("no answer within", why)


class BusAdmits(unittest.TestCase):
    """--check's join keeps its answers on the reader that vm_name shares"""

    def admits(self, sock):
        with mock.patch.object(wc, "bus_connect", fake_bus(sock)):
            return wc.bus_admits("/srv/wsh-dbus-display/101.sock")

    def test_ok(self):
        self.assertEqual(self.admits(FakeSocket([HELLO_REPLY])), ("ok", ""))

    def test_data_then_ok(self):
        s = FakeSocket([b"OK 1234\r\n", HELLO_REPLY], auth=b"DATA\r\n")
        self.assertEqual(self.admits(s), ("ok", ""))
        self.assertIn(b"DATA\r\n", s.sent)

    def test_rejected(self):
        state, detail = self.admits(FakeSocket(auth=b"REJECTED EXTERNAL\r\n"))
        self.assertEqual(state, "refused")
        self.assertIn("REJECTED EXTERNAL", detail)

    def test_closed_while_authenticating(self):
        self.assertEqual(self.admits(FakeSocket(auth=b""))[0], "refused")

    def test_reset(self):
        s = FakeSocket(error=ConnectionResetError(errno.ECONNRESET, "reset"))
        self.assertEqual(self.admits(s), ("refused", "the bus closed the connection"))

    def test_hello_error(self):
        s = FakeSocket([reply(1, 1, kind=3, error="org.freedesktop.DBus.Error.Failed")])
        self.assertEqual(self.admits(s)[0], "unknown")

    def test_socket_closed_to_us(self):
        with mock.patch.object(wc, "bus_connect", fake_bus(OSError(errno.EACCES, "Permission denied"))):
            self.assertEqual(wc.bus_admits("/x.sock")[0], "refused")


class Titles(unittest.TestCase):

    def test_title(self):
        self.assertEqual(wc.vm_title("101", "win98"), "101 win98")

    def test_no_name(self):
        for name in (None, "", "vm101", "QEMU 11.1.3", "QEMU 11.1.3 (pve-qemu-kvm)"):
            self.assertEqual(wc.vm_title("101", name), "101", name)

    def test_other_vms_default_name_is_a_name(self):
        self.assertEqual(wc.vm_title("101", "vm102"), "101 vm102")

    def test_sanitized(self):
        self.assertEqual(wc.vm_title("101", 'a"b\\c\n<d>&e\tf'), "101 a_b_c__d__e_f")
        self.assertEqual(wc.vm_title("101", "  two   words "), "101 two words")
        self.assertEqual(wc.vm_title("101", "x" * 100), "101 " + "x" * wc.NAME_MAX)
        self.assertEqual(wc.vm_title("101", "\x01\x02"), "101 __")

    def test_app_title(self):
        def name_of(path):
            self.assertEqual(path, "/srv/wsh-dbus-display/101.sock")
            return "win98", ""
        addr = "unix:path=/srv/wsh-dbus-display/101.sock"
        self.assertEqual(wc.app_title("101", addr, name_of), ("101 win98", ""))
        self.assertEqual(wc.app_title("wsh-vm-101", addr, name_of), ("wsh-vm-101", ""))
        self.assertEqual(wc.app_title("101", addr, lambda p: (None, "the VM isn't running")),
                         ("101", "the VM isn't running"))
        self.assertEqual(wc.app_title("101", addr, lambda p: ("vm101", "")),
                         ("101", "no name (QEMU's Name is 'vm101')"))
        self.assertEqual(wc.app_title("101", "tcp:host=x,port=1", name_of),
                         ("101", "not a socket address"))
        # an address with options after the path
        self.assertEqual(wc.app_title("101", addr + ",guid=00", name_of), ("101 win98", ""))


class Hostname(unittest.TestCase):

    def test_default(self):
        self.assertEqual(wc.wolf_hostname({}), ("wsh-pve", ""))
        self.assertEqual(wc.wolf_hostname({"WOLF_HOSTNAME": ""}), ("wsh-pve", ""))

    def test_set(self):
        self.assertEqual(wc.wolf_hostname({"WOLF_HOSTNAME": "pve1"}), ("pve1", ""))

    def test_cleaned(self):
        name, warning = wc.wolf_hostname({"WOLF_HOSTNAME": "pve1\n\x07"})
        self.assertEqual(name, "pve1")
        self.assertIn("using 'pve1'", warning)
        self.assertEqual(wc.wolf_hostname({"WOLF_HOSTNAME": "\n\t"})[0], "wsh-pve")

    def test_cut_to_63_bytes(self):
        self.assertEqual(wc.wolf_hostname({"WOLF_HOSTNAME": "p" * 80})[0], "p" * 63)
        # not inside a character: 31 two-byte characters fit, the 32nd doesn't
        self.assertEqual(wc.wolf_hostname({"WOLF_HOSTNAME": "æ" * 40})[0], "æ" * 31)


class Config(unittest.TestCase):
    """main() with Wolf's defaults stood in: the TOML parses, titles and host name are there"""

    def write(self, env, apps, name_of, existing=None, directory=None):
        work = tempfile.TemporaryDirectory() if directory is None else contextlib.nullcontext(directory)
        with work as d:
            defaults = os.path.join(d, "defaults.toml")
            out = os.path.join(d, "config.toml")
            with open(defaults, "w") as f:
                f.write('[gstreamer]\n[gstreamer.video]\ndefault_source = "x"\n')
            if existing is not None:
                with open(out, "w") as f:
                    f.write(existing)
            argv = ["wolf-config.py", defaults, out, *apps]
            with mock.patch.object(sys, "argv", argv), mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(wc, "vm_name", name_of), \
                    mock.patch.object(wc, "has_reconnect", lambda: True), \
                    mock.patch("sys.stderr") as err:
                self.assertEqual(wc.main(), 0)
            with open(out, "rb") as f:
                return tomllib.load(f), "".join(c.args[0] for c in err.write.call_args_list)

    def test_names_and_host(self):
        names = {"/srv/wsh-dbus-display/101.sock": ("win98", ""),
                 "/srv/wsh-dbus-display/102.sock": (None, "the VM isn't running (no bus)")}
        cfg, log = self.write({"WOLF_HOSTNAME": 'pve"1'},
                              ["101=unix:path=/srv/wsh-dbus-display/101.sock",
                               "102=unix:path=/srv/wsh-dbus-display/102.sock",
                               "wsh-vm-100=unix:path=/run/x.sock"],
                              lambda p: names[p])
        self.assertEqual(cfg["hostname"], 'pve"1')
        self.assertEqual([a["title"] for a in cfg["profiles"][0]["apps"]],
                         ["101 win98", "102", "wsh-vm-100"])
        self.assertIn("VM 102: titled '102', without its name: the VM isn't running", log)
        self.assertNotIn("VM 101:", log)

    def test_names_survive_stops_and_refresh_after_rename(self):
        with tempfile.TemporaryDirectory() as d:
            name_dir = os.path.join(d, "vm-names")
            env = {"WOLF_VM_NAME_DIR": name_dir}
            apps = ["101=101", "102=102", "103 custom=103"]
            for live, expected in (("guest", "guest"), (None, "guest"), ("vm101", "guest"),
                                   ("", "guest"), ("renamed", "renamed"), (None, "renamed")):
                with self.subTest(live=live):
                    cfg, _ = self.write(
                        env, apps, lambda p: (live, "") if p.endswith("/101.sock") else (None, "off"),
                        directory=d)
                    self.assertEqual([a["title"] for a in cfg["profiles"][0]["apps"]],
                                     [f"101 {expected}", "102", "103 custom"])
                    self.assertEqual(os.listdir(name_dir), ["101"])

    def test_saved_name_before_first_start(self):
        with tempfile.TemporaryDirectory() as d:
            name_dir = os.path.join(d, "vm-names")
            wc.remember_name(name_dir, 101, "guest")
            cfg, _ = self.write({"WOLF_VM_NAME_DIR": name_dir}, ["101=101"],
                                lambda p: (None, "off"))
            self.assertEqual(cfg["profiles"][0]["apps"][0]["title"], "101 guest")

    def test_existing_title_without_saved_name(self):
        existing = ('uuid = "old-uuid"\n[[paired_clients]]\nclient_cert = "CERT"\n'
                    '[[profiles]]\nid = "moonlight-profile-id"\n'
                    '[[profiles.apps]]\ntitle = "101 guest"\n')
        with tempfile.TemporaryDirectory() as d:
            cfg, _ = self.write({"WOLF_VM_NAME_DIR": os.path.join(d, "vm-names")}, ["101=101"],
                                lambda p: (None, "off"), existing=existing)
            self.assertEqual(cfg["profiles"][0]["apps"][0]["title"], "101 guest")
            self.assertEqual(cfg["uuid"], "old-uuid")
            self.assertEqual(cfg["paired_clients"][0]["client_cert"], "CERT")

    def test_default_host(self):
        cfg, _ = self.write({}, ["101=101"], lambda p: ("win98", ""))
        self.assertEqual(cfg["hostname"], "wsh-pve")
        self.assertEqual(cfg["profiles"][0]["apps"][0]["title"], "101 win98")

    def test_no_uuid_as_before(self):
        cfg, _ = self.write({}, ["101=101"], lambda p: ("win98", ""))
        self.assertNotIn("uuid", cfg)

    def test_uuid_from_env(self):
        cfg, _ = self.write({"WOLF_UUID": "0b6b1f4e-8d4c-4f43-9d1e-3c0f1f2a5b6c\n"}, ["101=101"],
                            lambda p: ("win98", ""))
        self.assertEqual(cfg["uuid"], "0b6b1f4e-8d4c-4f43-9d1e-3c0f1f2a5b6c")

    def test_empty_uuid_from_env_is_kept_empty(self):
        cfg, _ = self.write({"WOLF_UUID": ""}, ["101=101"], lambda p: ("win98", ""),
                            existing='uuid = "something-else"\n')
        self.assertEqual(cfg["uuid"], "")

    def test_uuid_and_pairings_of_existing_config_kept(self):
        existing = ('hostname = "old"\nuuid = "1d2c3b4a-0000-4000-8000-000000000001"\n'
                    '[[paired_clients]]\nclient_cert = "CERT"\napp_state_folder = "1234"\n'
                    '[paired_clients.settings]\nrun_uid = 1000\n')
        cfg, _ = self.write({}, ["101=101"], lambda p: ("win98", ""), existing=existing)
        self.assertEqual(cfg["uuid"], "1d2c3b4a-0000-4000-8000-000000000001")
        self.assertEqual(cfg["paired_clients"][0]["client_cert"], "CERT")
        self.assertEqual(cfg["paired_clients"][0]["settings"]["run_uid"], 1000)

    def test_bridge_command(self):
        cfg, _ = self.write({}, ["101=101"], lambda p: ("win98", ""))
        self.assertTrue(cfg["profiles"][0]["apps"][0]["runner"]["run_cmd"].startswith(
            "wolf-input-bridge --address unix:path=/run/wsh-dbus-display/101.sock"))
        cfg, _ = self.write({"WOLF_INPUT_BRIDGE": "/usr/lib/wsh-wolf/wolf-input-bridge"}, ["101=101"],
                            lambda p: ("win98", ""))
        self.assertTrue(cfg["profiles"][0]["apps"][0]["runner"]["run_cmd"].startswith(
            "/usr/lib/wsh-wolf/wolf-input-bridge --address "))


class CudaPipeline(unittest.TestCase):
    # GStreamer 1.26's cudacompositor has no background property; naming one leaves the
    # parsed source unlinked and the client sees a black picture
    def test_no_background_on_cudacompositor(self):
        self.assertIn("cudacompositor ", wc.REPEAT_CUDA)
        self.assertNotIn("background", wc.REPEAT_CUDA)


if __name__ == "__main__":
    unittest.main()
