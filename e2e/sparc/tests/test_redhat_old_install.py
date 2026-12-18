# SPDX-License-Identifier: GPL-3.0-only
"""redhat-old-install.py without a VM: the kickstart files of answer_media.kickstart_old, the BOOTP
and NFS server of kickstart_nfs.py (its handlers, no sockets) and the redhat matrix's install cases.

    cd e2e/sparc && python3 -m unittest -v tests/test_redhat_old_install.py
"""
import os
import socket
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import answer_media  # noqa: E402
import kickstart_nfs as kn  # noqa: E402
import lab  # noqa: E402
import matrix  # noqa: E402

sys.modules.setdefault("lab", lab)
SC = lab.load_scenario(os.path.join(HERE, "scenarios", "redhat-old-install.py"))


class Kickstart(unittest.TestCase):
    def test_61(self):
        ks = answer_media.kickstart_old("6.1", "10.0.2.15", "255.255.255.0")
        self.assertIn("network --bootproto static --ip 10.0.2.15 --netmask 255.255.255.0 --gateway 10.0.2.2\n", ks)
        self.assertIn("part /boot --size 32\n", ks)
        self.assertIn("\nskipx\n", ks)
        self.assertNotIn("\nurl", ks)  # the loader asks for the method
        self.assertNotIn("\ncdrom", ks)
        self.assertNotIn("getty", ks)

    def test_60(self):
        ks = answer_media.kickstart_old("6.0", "10.0.2.15", "255.255.255.0")
        lines = ks.splitlines()
        self.assertIn("network --bootproto bootp", lines)
        self.assertIn("cdrom", lines)
        self.assertIn("skipx yes", lines)
        self.assertNotIn("part /boot --size 32", lines)
        self.assertIn("echo 'S0:2345:respawn:/sbin/getty ttyS0 DT9600 vt100' >> /etc/inittab", lines)
        self.assertIn("IPADDR=%s", ks)
        self.assertIn("10.0.2.15 255.255.255.0 > /etc/sysconfig/network-scripts/ifcfg-eth0", ks)
        # the old installer wants its commands in order: lang and network before the method
        self.assertLess(lines.index("lang en"), lines.index("cdrom"))
        self.assertLess(lines.index("%packages"), lines.index("%post"))

    def test_root_password_empty(self):
        for rel in ("6.0", "6.1"):
            ks = answer_media.kickstart_old(rel, "10.0.2.15", "255.255.255.0")
            self.assertIn("rootpw --iscrypted *\n", ks)
            self.assertIn("s/^root:[^:]*:/root::/", ks)

    def test_refused(self):
        with self.assertRaises(ValueError):
            answer_media.kickstart_old("6.2", "10.0.2.15", "255.255.255.0")
        with self.assertRaises(ValueError):
            answer_media.kickstart_old("6.1", "10.0.2.15; reboot", "255.255.255.0")


def call(srv, prog, vers, proc, args=b""):
    """An RPC CALL with AUTH_UNIX credentials, as Linux 2.2 sends, through srv.handle()."""
    cred = kn.xdr_u32(0) + kn.xdr_opaque(b"lab") + kn.xdr_u32(0, 0, 0)
    data = kn.xdr_u32(7, 0, 2, prog, vers, proc, 1) + kn.xdr_opaque(cred) + kn.xdr_u32(0, 0) + args
    out = srv.handle(prog, data)
    x = kn.Xdr(out)
    xid, mtype, stat, _flavor, _len, accept = (x.u32() for _ in range(6))
    return (xid, mtype, stat, accept), x


class Nfs(unittest.TestCase):
    def setUp(self):
        self.srv = kn.KickstartNfs({"ks.cfg": b"lang en\n" * 2000}, "/ks/ks.cfg")

    def test_getport(self):
        head, x = call(self.srv, kn.PMAP_PROG, 2, 3, kn.xdr_u32(kn.MOUNT_PROG, 1, 17, 0))
        self.assertEqual(head, (7, 1, 0, 0))
        self.assertEqual(x.u32(), kn.MOUNT_PORT)
        _, x = call(self.srv, kn.PMAP_PROG, 2, 3, kn.xdr_u32(kn.NFS_PROG, 2, 17, 0))
        self.assertEqual(x.u32(), kn.NFS_PORT)
        _, x = call(self.srv, kn.PMAP_PROG, 2, 3, kn.xdr_u32(kn.NFS_PROG, 2, 6, 0))  # TCP: none
        self.assertEqual(x.u32(), 0)

    def test_mount_lookup_read(self):
        _, x = call(self.srv, kn.MOUNT_PROG, 1, 1, kn.xdr_opaque(b"/ks"))
        self.assertEqual(x.u32(), 0)
        root = x.opaque(kn.FHSIZE)
        _, x = call(self.srv, kn.NFS_PROG, 2, 4, kn.xdr_opaque(root, fixed=True) + kn.xdr_opaque(b"ks.cfg"))
        self.assertEqual(x.u32(), kn.NFS_OK)
        fh = x.opaque(kn.FHSIZE)
        attr = [x.u32() for _ in range(17)]
        self.assertEqual((attr[0], attr[5]), (kn.NFREG, 16000))
        data = b""
        while len(data) < 16000:
            _, x = call(self.srv, kn.NFS_PROG, 2, 6, kn.xdr_opaque(fh, fixed=True) + kn.xdr_u32(len(data), 8192, 0))
            self.assertEqual(x.u32(), kn.NFS_OK)
            [x.u32() for _ in range(17)]
            chunk = x.opaque()
            self.assertTrue(chunk)
            data += chunk
        self.assertEqual(data, b"lang en\n" * 2000)

    def test_missing_and_readonly(self):
        _, x = call(self.srv, kn.NFS_PROG, 2, 4, kn.xdr_opaque(kn.ROOT_FH, fixed=True) + kn.xdr_opaque(b"x"))
        self.assertEqual(x.u32(), kn.NFSERR_NOENT)
        _, x = call(self.srv, kn.NFS_PROG, 2, 8, kn.xdr_opaque(kn.ROOT_FH, fixed=True))  # WRITE
        self.assertEqual(x.u32(), kn.NFSERR_ROFS)
        _, x = call(self.srv, kn.NFS_PROG, 2, 1, kn.xdr_opaque(b"\1" * kn.FHSIZE, fixed=True))
        self.assertEqual(x.u32(), kn.NFSERR_STALE)

    def test_readdir(self):
        _, x = call(self.srv, kn.NFS_PROG, 2, 16, kn.xdr_opaque(kn.ROOT_FH, fixed=True) + kn.xdr_u32(0, 4096))
        self.assertEqual(x.u32(), kn.NFS_OK)
        names = []
        while x.u32():
            x.u32()
            names.append(x.opaque().decode())
            x.u32()
        self.assertEqual(names, [".", "..", "ks.cfg"])

    def test_version_mismatch(self):
        head, x = call(self.srv, kn.NFS_PROG, 3, 1, kn.xdr_opaque(kn.ROOT_FH, fixed=True))
        self.assertEqual(head[3], kn.PROG_MISMATCH)
        self.assertEqual((x.u32(), x.u32()), (2, 2))

    def test_bootp(self):
        mac = bytes.fromhex("525400123456")
        req = bytes([1, 1, 6, 0]) + b"\xde\xad\xbe\xef" + bytes(20) + mac + bytes(10) + bytes(192) + bytes(64)
        rep = kn.bootp_reply(req, "10.0.2.15", "10.0.2.2", "255.255.255.0", "/ks/ks.cfg")
        self.assertEqual(len(rep), 300)
        self.assertEqual(rep[0], 2)
        self.assertEqual(rep[4:8], b"\xde\xad\xbe\xef")
        self.assertEqual(socket.inet_ntoa(rep[16:20]), "10.0.2.15")
        self.assertEqual(socket.inet_ntoa(rep[20:24]), "10.0.2.2")
        self.assertEqual(rep[28:34], mac)
        self.assertEqual(rep[108:236].rstrip(b"\0"), b"/ks/ks.cfg")
        vend = rep[236:]
        self.assertEqual(vend[:4], bytes([99, 130, 83, 99]))
        self.assertIn(b"\x0c\x06wshlab", vend)
        self.assertIn(b"\x0f\x0blocaldomain", vend)
        self.assertIsNone(kn.bootp_reply(bytes([2]) + req[1:], "10.0.2.15", "10.0.2.2", "255.255.255.0", "/x"))
        self.assertIsNone(kn.bootp_reply(req[:200], "10.0.2.15", "10.0.2.2", "255.255.255.0", "/x"))


class Scenario(unittest.TestCase):
    def test_releases(self):
        self.assertEqual(set(SC.RELEASES), {"6.0", "6.1"})
        self.assertEqual(SC.RELEASES["6.0"]["KS_FROM"], "nfs")
        self.assertEqual(SC.RELEASES["6.0"]["NET"], "tap")
        self.assertEqual(SC.RELEASES["6.1"]["KS_FROM"], "floppy")
        self.assertEqual(SC.RELEASES["6.1"]["METHOD"], "http")

    def test_matrix(self):
        cases = [c for c in matrix.MATRICES["redhat"] if c[1] == "redhat-old-install.py"]
        self.assertEqual({c[4]["RELEASE"] for c in cases}, {"6.0", "6.1"})
        for _name, _scenario, disk, iso, variables in cases:
            self.assertIsNone(disk)  # the scenario writes its own Sun-labelled disk
            self.assertEqual(iso, f"other-os/redhat-{variables['RELEASE']}-sparc-tree.iso")


if __name__ == "__main__":
    unittest.main()
