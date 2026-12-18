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
import sunlabel  # noqa: E402
import targets  # noqa: E402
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

    def test_5x(self):
        for rel in ("5.1", "5.2"):
            ks = answer_media.kickstart_old(rel, "10.0.2.15", "255.255.255.0")
            lines = ks.splitlines()
            # only commands 5.x's kickstart.c knows (anything else stops at "Kickstart Error")
            known = {"lang", "cdrom", "zerombr", "clearpart", "part", "install", "timezone", "rootpw", "network",
                     "nfs", "upgrade", "lilo", "silo", "keyboard", "mouse", "xconfig", "device"}
            commands = lines[1:lines.index("%packages")]
            self.assertTrue(commands)
            for line in commands:
                self.assertIn(line.split()[0], known, line)
            self.assertIn("part swap --size 100", lines)  # libfdisk's swap limit is 127.7 MB
            self.assertNotIn("part /boot --size 32", lines)
            self.assertIn("IPADDR=10.0.2.15", ks)
            self.assertIn("BROADCAST=10.0.2.255", ks)
            self.assertIn("GATEWAY=10.0.2.2", ks)
            self.assertNotIn("getty", ks)  # the installer's setconsole adds one on cua0

    def test_root_password_empty(self):
        for rel in ("5.1", "5.2", "6.0", "6.1"):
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


class Loopback(unittest.TestCase):
    """5.1's installer asks its own 127.0.0.1:111 (lo down) through eth0: kickstart_nfs answers."""

    def frame(self, dst="127.0.0.1", dport=111, prog=100007):
        cred = kn.xdr_u32(0) + kn.xdr_opaque(b"lab") + kn.xdr_u32(0, 0, 0)
        rpc = kn.xdr_u32(9, 0, 2, kn.PMAP_PROG, 2, 3, 1) + kn.xdr_opaque(cred) + kn.xdr_u32(0, 0)
        rpc += kn.xdr_u32(prog, 2, 6, 0)  # GETPORT(ypbind, 2, TCP)
        udp = struct.pack(">HHHH", 708, dport, 8 + len(rpc), 0) + rpc
        ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 1, 0, 64, 17, 0,
                         socket.inet_aton("10.0.2.15"), socket.inet_aton(dst)) + udp
        return bytes.fromhex("aabbccddeeff" "525400123456") + b"\x08\x00" + ip

    def test_getport_answered_from_loopback(self):
        srv = kn.KickstartNfs({"ks.cfg": b""}, "/ks/ks.cfg")
        out = kn.loopback_reply(self.frame(), {111: lambda d: srv.handle(kn.PMAP_PROG, d)})
        self.assertEqual(out[:12], bytes.fromhex("525400123456" "aabbccddeeff"))
        ip = out[14:]
        self.assertEqual((socket.inet_ntoa(ip[12:16]), socket.inet_ntoa(ip[16:20])), ("127.0.0.1", "10.0.2.15"))
        ck = sum(struct.unpack(">10H", ip[:20]))
        self.assertEqual((ck & 0xFFFF) + (ck >> 16), 0xFFFF)  # header checksum
        self.assertEqual(struct.unpack(">HH", ip[20:24]), (111, 708))
        x = kn.Xdr(ip[28:])
        self.assertEqual([x.u32() for _ in range(6)], [9, 1, 0, 0, 0, 0])
        self.assertEqual(x.u32(), 0)  # ypbind: not registered

    def test_others_ignored(self):
        answers = {111: lambda d: b"x"}
        self.assertIsNone(kn.loopback_reply(self.frame(dst="10.0.2.2"), answers))
        self.assertIsNone(kn.loopback_reply(self.frame(dport=53), answers))
        self.assertIsNone(kn.loopback_reply(b"\0" * 60, answers))

    def test_dns_no_such_name(self):
        q = bytes.fromhex("123401000001000000000000") + b"\x09localhost\x00\x00\x01\x00\x01"
        r = kn.dns_nxdomain(q)
        self.assertEqual(r[:2], b"\x12\x34")
        self.assertEqual((r[2] & 0x80, r[3] & 0x0F), (0x80, 3))
        self.assertEqual(r[4:12], bytes.fromhex("0001000000000000"))
        self.assertEqual(r[12:], q[12:])
        self.assertIsNone(kn.dns_nxdomain(r))  # a reply isn't answered


class Label(unittest.TestCase):
    def test_linux_slices(self):
        g = sunlabel.linux_slices(targets.SUN29G, 100)
        cyl = g["heads"] * g["sectors"]
        (t0, _, c0, b0), (t1, _, c1, b1), (t2, _, c2, b2) = g["parts"][:3]
        self.assertEqual((t0, t1, t2), (0x83, 0x82, 5))
        self.assertEqual((c0, c1 * cyl), (0, b0))  # swap right after /
        self.assertEqual(c1 * cyl + b1, g["ncyl"] * cyl)  # to the end of the data cylinders
        self.assertLess(b1 * 512, (4096 - 10) * 8 * 4096)  # libfdisk's swap limit
        self.assertEqual((c2, b2), (0, g["ncyl"] * cyl))
        self.assertEqual(g["parts"][3:], [(0, 0, 0, 0)] * 5)
        sector = sunlabel.label(**g)
        ck = 0
        for (w,) in struct.iter_unpack(">H", sector):
            ck ^= w
        self.assertEqual(ck, 0)  # the installer's fdiskOpenDevice() checks it
        self.assertEqual(sector[142:144], b"\x00\x83")  # the id byte Linux reads


class Scenario(unittest.TestCase):
    def test_releases(self):
        self.assertEqual(set(SC.RELEASES), {"5.1", "5.2", "6.0", "6.1"})
        for rel in ("5.1", "5.2"):
            self.assertEqual(SC.RELEASES[rel]["KS_FROM"], "nfs")
            self.assertEqual(SC.RELEASES[rel]["APPEND"], "ks")
            self.assertEqual(SC.RELEASES[rel]["TX_PACE_NS"], "100000")  # 2.0's zs driver (wsh/0279)
            self.assertEqual(SC.RELEASES[rel]["CONSOLE"], "serial")
        self.assertEqual(SC.RELEASES["5.1"]["INITRD"], "piggyback")
        self.assertEqual(SC.RELEASES["6.0"]["KS_FROM"], "nfs")
        self.assertEqual(SC.RELEASES["6.0"]["NET"], "tap")
        self.assertEqual(SC.RELEASES["6.1"]["KS_FROM"], "floppy")
        self.assertEqual(SC.RELEASES["6.1"]["METHOD"], "http")

    def test_matrix(self):
        cases = [c for c in matrix.MATRICES["redhat"] if c[1] == "redhat-old-install.py"]
        self.assertEqual({c[4]["RELEASE"] for c in cases}, {"5.1", "5.2", "6.0", "6.1"})
        for _name, _scenario, disk, iso, variables in cases:
            self.assertIsNone(disk)  # the scenario writes its own Sun-labelled disk
            self.assertEqual(iso, f"other-os/redhat-{variables['RELEASE']}-sparc-tree.iso")
            if variables["RELEASE"].startswith("5."):  # linux-idle doesn't match 2.0.3x's idle loop
                self.assertEqual(variables.get("IDLE_BELOW"), "")
            else:  # 2.2.5 is matched since pve-qemu wsh/0315, 2.2.12 before it
                self.assertNotIn("IDLE_BELOW", variables)


if __name__ == "__main__":
    unittest.main()
