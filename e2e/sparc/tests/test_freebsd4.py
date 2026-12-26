"""The FreeBSD 4.11 targets (targets_dos.py "freebsd411" and the retro net's ISP, "freebsd411-isp"): the
profile, the answer floppy, the ISP's settings file and the setup script. Standard library only; no
guest is started.

    python3 -m unittest -v tests/test_freebsd4.py     (in e2e/sparc)
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import answer_media  # noqa: E402
import install  # noqa: E402
import lab  # noqa: E402
import pve_matrix  # noqa: E402
import targets  # noqa: E402

ISP = targets.TARGETS["freebsd411-isp"]


def scenario(name):
    return lab.load_scenario(os.path.join(HERE, "scenarios", name))


class Targets(unittest.TestCase):
    def test_catalogue(self):
        self.assertEqual(targets.problems(), [])
        for name in ("freebsd411", "freebsd411-isp"):
            t = targets.TARGETS[name]
            for phase in ("install", "firstboot", "check"):
                self.assertTrue(os.path.isfile(os.path.join(HERE, "scenarios", t[phase]["scenario"])), phase)
            self.assertEqual((t["profile"]["scsihw"], t["disk"]["bus"], t["boot"]), ("lsi", "scsi0", "scsi0"))
        self.assertNotIn("serial1", targets.TARGETS["freebsd411"]["profile"])
        self.assertEqual(ISP["profile"]["serial1"], "socket")

    def test_isp_network(self):
        args = dict(target="freebsd411-isp", vlan=None, bridge="vmbr9", ip=None, netmask=None, gateway=None, dns=None,
                    domain=None)
        net = install.network_choice(ISP, argparse.Namespace(**args))
        self.assertEqual((net["ip"], net["gateway"]), ("192.168.99.70", "192.168.99.1"))
        net = install.network_choice(ISP, argparse.Namespace(**{**args, "ip": "10.1.2.3"}))
        self.assertEqual((net["ip"], net["gateway"]), ("10.1.2.3", None))
        net = install.network_choice(targets.TARGETS["freebsd411"], argparse.Namespace(**args))
        self.assertEqual((net["ip"], net["gateway"]), (install.DEFAULT_IP, None))


class Matrix(unittest.TestCase):
    """Both targets are in the weekly install matrix (sparc-lab.yml, pve_matrix.py install)."""
    def test_in_the_matrix(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("freebsd411", "freebsd411-isp"):
                t = targets.TARGETS[name]
                self.assertNotIn("matrix_skip", t)
                self.assertNotIn("matrix_needs", t)
                self.assertEqual(pve_matrix.plan(name, d), ("install", "no stored disk"))
                self.assertEqual([targets.MEDIA[m["name"]]["lab"] for m in t["media"]],
                                 [f"other-os/freebsd4.11/{m['name']}" for m in t["media"]])

    def test_floppy_content_for_the_answers(self):
        """The media are CDs, but the answers go on a floppy in the node's `local` storage."""
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(iso=os.path.join(d, "iso"), floppy=os.path.join(d, "floppy"))
            for name, times in (("freebsd411", 1), ("freebsd411-isp", 1), ("netbsd111-sparc64", 0)):
                with mock.patch.object(pve_matrix, "enable_floppy_content") as enable, \
                        mock.patch.object(pve_matrix, "ISO_DIR", os.path.join(d, "template", "iso")):
                    pve_matrix.link_media(name, a)
                self.assertEqual(enable.call_count, times, name)


class AnswerFloppy(unittest.TestCase):
    def test_install_cfg(self):
        img = answer_media.image("sysinstall4", "10.0.2.15", "255.255.255.0")
        self.assertEqual(len(img), 1474560)
        cfg = answer_media.fat12_files(img)["INSTALL.CFG"].decode("ascii").splitlines()
        self.assertEqual(cfg[-1], "shutdown")
        for before, after in (("mediaSetCDROM", "installCommit"), ("diskPartitionEditor", "diskLabelEditor"),
                              ("diskLabelEditor", "installCommit")):
            self.assertLess(cfg.index(before), cfg.index(after))
        self.assertIn(r"""command=/usr/bin/perl -pi -e 's/^(ttyd0\s+"[^"]+"\s+)\S+\s+off/${1}vt100 on/' /etc/ttys""", cfg)

    def test_in_the_floppy_drive_for_the_install_only(self):
        calls, tmp = [], tempfile.mkdtemp(prefix="test-freebsd4-")
        path = os.path.join(tmp, "a.img")

        def fake_run(*cmd, check=True):
            calls.append(cmd)
            return path if cmd[:2] == ("pvesm", "path") else ""

        def phase(name, sc, v, timeout, swaps=()):
            with open(path, "rb") as f:
                self.assertEqual(f.read(), answer_media.sysinstall4())
            calls.append((name, sc))

        job = types.SimpleNamespace(
            target=targets.TARGETS["freebsd411"], volids={}, net={"ip": "10.0.2.15", "netmask": "255.255.255.0"},
            hostname="x", root_password="x", log=lambda msg: None, phase=phase,
            a=types.SimpleNamespace(timeout=None, vmid="9700", media_storage="local", out=tmp))
        saved = install.run, install.storage_content, install.save_config
        install.run, install.save_config = fake_run, lambda vmid, work: None
        try:
            install.storage_content = lambda s: {"iso", "floppy"}
            install.Unattended().install(job)
            self.assertIn(("pvesm", "path", "local:floppy/wsh-lab-answers-9700.img"), calls)
            self.assertIn(("qm", "set", "9700", "--floppy0", "local:floppy/wsh-lab-answers-9700.img,ro=1"), calls)
            self.assertIn(("install", "freebsd4-install.py"), calls)
            self.assertEqual(calls[-1], ("qm", "set", "9700", "--delete", "floppy0"))
            install.storage_content = lambda s: {"iso"}
            with self.assertRaises(install.InstallFailed):
                install.Unattended().install(job)
        finally:
            install.run, install.storage_content, install.save_config = saved
            shutil.rmtree(tmp)


class Isp(unittest.TestCase):
    def setUp(self):
        self.sc = scenario("freebsd4-firstboot.py")

    def conf(self, **v):
        """The settings as a shell reads them."""
        text = self.sc.isp_conf({**self.sc.DEFAULTS, **v})
        out = subprocess.run(["sh", "-c", text + "set | grep ^ISP_"], capture_output=True, text=True, check=True).stdout
        return {k: val.strip("'") for k, _, val in (line.partition("=") for line in out.splitlines())}

    def test_defaults(self):
        c = self.conf()
        self.assertEqual((c["ISP_ADDR"], c["ISP_GATEWAY"], c["ISP_POOL"]),
                         ("192.168.99.70", "192.168.99.1", "192.168.99.71 192.168.99.72"))
        self.assertEqual(c["ISP_LINES"], "cuaa0 cuaa1")

    def test_another_subnet(self):
        c = self.conf(NET_IP="10.9.8.20", NET_NETMASK="255.255.255.0", ISP_CONF="ISP_NUMBER=5571;ISP_HOST=dial")
        self.assertEqual((c["ISP_ADDR"], c["ISP_GATEWAY"], c["ISP_POOL"]), ("10.9.8.20", "10.9.8.1", "10.9.8.21 10.9.8.22"))
        self.assertEqual((c["ISP_NUMBER"], c["ISP_HOST"]), ("5571", "dial"))
        with self.assertRaises(SystemExit):
            self.conf(NET_IP="10.9.8.253", NET_NETMASK="255.255.255.0")

    def test_setup_script_parses(self):
        subprocess.run(["sh", "-n", self.sc.ISP_SCRIPT], check=True)

    def test_cksum(self):
        import _freebsd4
        self.assertEqual(_freebsd4.cksum(b"123456789"), 930766865)  # cksum(1)'s
        self.assertEqual(_freebsd4.cksum(b""), 4294967295)


if __name__ == "__main__":
    unittest.main()
