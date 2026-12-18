# Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
# SPDX-License-Identifier: GPL-3.0-only
"""A BOOTP server and a read-only NFS server for one directory of small files, both over UDP on the lab's
tap (_sparc32.py NET=tap: labtap0, 10.0.2.2): BOOTP hands the guest its address and a file name, and
the portmapper (100000 v2), MOUNT (100005 v1/v2) and NFS (100003 v2) do just enough for a Linux 2.2
guest to mount the file's directory and read it.

Red Hat Linux 6.0's installer on SPARC reads a kickstart file only from a FAT floppy, which its
kernel can't mount (no vfat, and no vfat module on the boot ramdisk), or with `ks` alone: a BOOTP
reply names the server and file, and it NFS-mounts the file's directory from that server. QEMU's
user networking can't stand in: the installer got no reply from it ("No BOOTP reply received"; it
sends a plain 300-byte BOOTP request, which libslirp likely drops as shorter than its DHCP packet
structure, not checked further). Hence the tap
(`docker run --cap-add NET_ADMIN --device /dev/net/tun`, as for netboot.py) and this server.
scenarios/redhat-old-install.py starts it; README.md, "Red Hat Linux 6.0 and 6.1 installs".

    KickstartNfs({"ks.cfg": b"..."}, bootfile="/ks/ks.cfg", log=print).start()

Any path mounts the one directory. Standard library only; threads that end with the lab process.
Every write procedure answers NFSERR_ROFS, anything else PROC_UNAVAIL.
"""
import socket
import struct
import threading

BOOTP_SERVER, BOOTP_CLIENT = 67, 68
PMAP_PROG, MOUNT_PROG, NFS_PROG = 100000, 100005, 100003
PMAP_PORT, NFS_PORT, MOUNT_PORT = 111, 2049, 20048
MSG_ACCEPTED, SUCCESS, PROG_UNAVAIL, PROG_MISMATCH, PROC_UNAVAIL, GARBAGE_ARGS = 0, 0, 1, 2, 3, 4
NFS_OK, NFSERR_NOENT, NFSERR_ROFS, NFSERR_STALE = 0, 2, 30, 70
NFREG, NFDIR = 1, 2
FHSIZE = 32
ROOT_FH = b"WSHLAB-KS-ROOT".ljust(FHSIZE, b"\0")
_TIME = 946684800  # 2000-01-01, fixed


def bootp_reply(request, client_ip, server_ip, netmask, bootfile, hostname="wshlab", domain="localdomain"):
    """The BOOTP reply (RFC 951, RFC 1497 vendor area) to a BOOTREQUEST, or None for anything else: the
    address, netmask, gateway (the server), host and domain name (without both the 6.0 installer stops
    at "Hostname Lookup") and the file."""
    if len(request) < 236 or request[0] != 1:
        return None
    vend = bytes([99, 130, 83, 99, 1, 4]) + socket.inet_aton(netmask) + bytes([3, 4]) + socket.inet_aton(server_ip)
    for code, text in ((12, hostname), (15, domain)):
        vend += bytes([code, len(text)]) + text.encode()
    vend = (vend + b"\xff").ljust(64, b"\0")
    return (bytes([2, request[1], request[2], 0]) + request[4:12] + bytes(4) + socket.inet_aton(client_ip)
            + socket.inet_aton(server_ip) + bytes(4) + request[28:44] + bytes(64)
            + bootfile.encode().ljust(128, b"\0") + vend)


class Xdr:
    """Read XDR values from a datagram."""

    def __init__(self, data, pos=0):
        self.data, self.pos = data, pos

    def u32(self):
        v = struct.unpack_from(">I", self.data, self.pos)[0]
        self.pos += 4
        return v

    def opaque(self, n=None):
        if n is None:
            n = self.u32()
        v = self.data[self.pos:self.pos + n]
        if len(v) != n:
            raise ValueError("short XDR opaque")
        self.pos += (n + 3) & ~3
        return v


def xdr_u32(*vals):
    return b"".join(struct.pack(">I", v & 0xFFFFFFFF) for v in vals)


def xdr_opaque(data, fixed=False):
    pad = b"\0" * (-len(data) % 4)
    return (b"" if fixed else xdr_u32(len(data))) + data + pad


def parse_call(data):
    """(xid, prog, vers, proc, the argument reader) of an RPC CALL, or None for anything else."""
    x = Xdr(data)
    xid, mtype, rpcvers = x.u32(), x.u32(), x.u32()
    if mtype != 0 or rpcvers != 2:
        return None
    prog, vers, proc = x.u32(), x.u32(), x.u32()
    x.u32(); x.opaque()  # credentials (AUTH_UNIX from the kernel; ignored)
    x.u32(); x.opaque()  # verifier
    return xid, prog, vers, proc, x


def reply(xid, stat=SUCCESS, body=b"", low_high=None):
    head = xdr_u32(xid, 1, MSG_ACCEPTED, 0, 0, stat)  # REPLY, accepted, AUTH_NULL verifier
    if stat == PROG_MISMATCH:
        return head + xdr_u32(*low_high)
    return head + body


class KickstartNfs:
    def __init__(self, files, bootfile, iface="labtap0", host="10.0.2.2", client="10.0.2.15",
                 netmask="255.255.255.0", log=None):
        self.names = sorted(files)
        self.files = files
        self.bootfile, self.iface, self.host, self.client, self.netmask = bootfile, iface, host, client, netmask
        self.log = log or (lambda msg: None)
        self.fh = {name: f"WSHLAB-KS-{i:04d}".encode().ljust(FHSIZE, b"\0") for i, name in enumerate(self.names)}
        self.by_fh = {fh: name for name, fh in self.fh.items()}
        self.socks = []

    # --- the three programs -------------------------------------------------------------------

    def fattr(self, fh):
        if fh == ROOT_FH:
            return xdr_u32(NFDIR, 0o40755, 2, 0, 0, 512, 512, 0, 1, 1, 1, _TIME, 0, _TIME, 0, _TIME, 0)
        name = self.by_fh[fh]
        size = len(self.files[name])
        return xdr_u32(NFREG, 0o100644, 1, 0, 0, size, 512, 0, (size + 511) // 512, 1,
                       2 + self.names.index(name), _TIME, 0, _TIME, 0, _TIME, 0)

    def pmap(self, proc, x):
        if proc == 0:
            return b""
        if proc == 3:  # GETPORT(prog, vers, prot, port)
            prog, _vers, prot, _ = x.u32(), x.u32(), x.u32(), x.u32()
            port = {MOUNT_PROG: MOUNT_PORT, NFS_PROG: NFS_PORT}.get(prog, 0) if prot == 17 else 0
            return xdr_u32(port)
        return None

    def mount(self, proc, x):
        if proc in (0, 3, 4):  # NULL, UMNT, UMNTALL
            return b""
        if proc == 1:  # MNT(dirpath): any path is the export
            path = x.opaque().decode(errors="replace")
            self.log(f"MNT {path}")
            return xdr_u32(0) + xdr_opaque(ROOT_FH, fixed=True)
        return None

    def nfs(self, proc, x):
        if proc == 0:
            return b""
        if proc in (2, 5, 8, 9, 10, 11, 12, 13, 14, 15):  # SETATTR, READLINK... and every write
            return xdr_u32(NFSERR_ROFS) if proc != 5 else xdr_u32(NFSERR_NOENT)
        fh = x.opaque(FHSIZE)
        if fh != ROOT_FH and fh not in self.by_fh:
            return xdr_u32(NFSERR_STALE)
        if proc == 1:  # GETATTR
            return xdr_u32(NFS_OK) + self.fattr(fh)
        if proc == 4:  # LOOKUP(dir, name)
            name = x.opaque().decode(errors="replace")
            self.log(f"LOOKUP {name}")
            if fh != ROOT_FH or name not in self.fh:
                return xdr_u32(NFSERR_NOENT)
            return xdr_u32(NFS_OK) + xdr_opaque(self.fh[name], fixed=True) + self.fattr(self.fh[name])
        if proc == 6:  # READ(file, offset, count, totalcount)
            offset, count = x.u32(), x.u32()
            if fh == ROOT_FH:
                return xdr_u32(21)  # NFSERR_ISDIR
            data = self.files[self.by_fh[fh]][offset:offset + min(count, 8192)]
            self.log(f"READ {self.by_fh[fh]} {offset}+{len(data)}")
            return xdr_u32(NFS_OK) + self.fattr(fh) + xdr_opaque(data)
        if proc == 16:  # READDIR(dir, cookie, count): every name in one reply
            cookie = struct.unpack(">I", x.opaque(4))[0]
            out = xdr_u32(NFS_OK)
            names = [".", ".."] + self.names
            for i, name in enumerate(names[cookie:], cookie):
                out += xdr_u32(1, 1 if i < 2 else 2 + self.names.index(name)) + xdr_opaque(name.encode())
                out += xdr_u32(i + 1)
            return out + xdr_u32(0, 1)
        if proc == 17:  # STATFS
            return xdr_u32(NFS_OK, 8192, 512, 1440, 0, 0)
        return None

    # --- serving -------------------------------------------------------------------------------

    def handle(self, prog_of_port, data):
        call = parse_call(data)
        if not call:
            return None
        xid, prog, vers, proc, x = call
        versions = {PMAP_PROG: (2, 2), MOUNT_PROG: (1, 2), NFS_PROG: (2, 2)}
        if prog not in versions or prog != prog_of_port:
            return reply(xid, PROG_UNAVAIL)
        low, high = versions[prog]
        if not low <= vers <= high:
            return reply(xid, PROG_MISMATCH, low_high=(low, high))
        try:
            body = {PMAP_PROG: self.pmap, MOUNT_PROG: self.mount, NFS_PROG: self.nfs}[prog](proc, x)
        except (ValueError, struct.error):
            return reply(xid, GARBAGE_ARGS)
        return reply(xid, PROC_UNAVAIL) if body is None else reply(xid, SUCCESS, body)

    def _serve(self, sock, prog):
        while True:
            data, peer = sock.recvfrom(65536)
            out = self.handle(prog, data)
            if out is not None:
                sock.sendto(out, peer)

    def _bootp(self, sock):
        while True:
            data, _peer = sock.recvfrom(2048)
            out = bootp_reply(data, self.client, self.host, self.netmask, self.bootfile)
            if out:
                self.log(f"BOOTP reply to {data[28:34].hex(':')}: {self.client}, {self.host}:{self.bootfile}")
                sock.sendto(out, ("255.255.255.255", BOOTP_CLIENT))

    def start(self):
        b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        b.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        b.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        b.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, self.iface.encode())
        b.bind(("0.0.0.0", BOOTP_SERVER))
        self.socks.append(b)
        threading.Thread(target=self._bootp, args=(b,), daemon=True).start()
        for port, prog in ((PMAP_PORT, PMAP_PROG), (MOUNT_PORT, MOUNT_PROG), (NFS_PORT, NFS_PROG)):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((self.host, port))
            self.socks.append(s)
            threading.Thread(target=self._serve, args=(s, prog), daemon=True).start()
        self.log(f"BOOTP on {self.iface}; NFS (UDP) on {self.host}: portmap {PMAP_PORT}, mount {MOUNT_PORT}, nfs {NFS_PORT}: "
                 + ", ".join(self.names))
        return self
