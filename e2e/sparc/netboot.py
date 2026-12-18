# Copyright (c) 2026 Hans Christian Winther-Sorensen <hc@wsh.no>
# SPDX-License-Identifier: GPL-3.0-only
"""A boot server for a Sun PROM's `boot net` on the lab's tap interface: a RARP reply with the
guest's address and a TFTP server that hands every read request the one file it was started with.

The Sun PROM (ss5.bin, ss10_v2.25_rom, ss20_v2.25_rom) broadcasts a RARP request, then asks the
RARP server by TFTP for a file named after its address (0A00020F.SUN4M for 10.0.2.15), loads it at
0x4000 and jumps to it: an a.out kernel such as Plan 9's 9ss10cd boots this way, without a disk
boot block. QEMU's user networking answers no RARP, so this needs NET=tap (_sparc32.py) and runs in
the lab container next to QEMU (`docker run --cap-add NET_ADMIN --device /dev/net/tun`, for the
tap and the raw socket). Standard library only; threads that end with the lab process.
"""
import socket
import struct
import threading

ETH_P_RARP = 0x8035
RARP_REQUEST, RARP_REPLY = 3, 4
TFTP_RRQ, TFTP_DATA, TFTP_ACK = 1, 3, 4
BLOCK = 512


def interface_mac(iface):
    with open(f"/sys/class/net/{iface}/address") as f:
        return bytes.fromhex(f.read().strip().replace(":", ""))


def rarp_reply(request, server_mac, server_ip, client_ip):
    """The Ethernet frame answering a RARP request frame, or None for anything else."""
    if len(request) < 42 or struct.unpack(">H", request[12:14])[0] != ETH_P_RARP:
        return None
    if struct.unpack(">H", request[20:22])[0] != RARP_REQUEST:
        return None
    client_mac = request[32:38]  # the target hardware address: whose IP address is asked for
    body = struct.pack(">HHBBH", 1, 0x0800, 6, 4, RARP_REPLY)
    body += server_mac + socket.inet_aton(server_ip) + client_mac + socket.inet_aton(client_ip)
    return client_mac + server_mac + struct.pack(">H", ETH_P_RARP) + body


def tftp_blocks(data):
    """The DATA packets for `data`: 512-byte blocks numbered from 1, ending with a short one."""
    n = len(data) // BLOCK + 1
    return [struct.pack(">HH", TFTP_DATA, (i + 1) & 0xFFFF) + data[i * BLOCK:(i + 1) * BLOCK] for i in range(n)]


class NetBoot:
    def __init__(self, iface, server_ip, client_ip, path, log=None):
        self.iface, self.server_ip, self.client_ip = iface, server_ip, client_ip
        with open(path, "rb") as f:
            self.data = f.read()
        self.log = log or (lambda msg: None)
        self.requests = []  # the file names the guest asked for

    def start(self):
        rarp = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_RARP))
        rarp.bind((self.iface, 0))
        tftp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tftp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        tftp.bind((self.server_ip, 69))
        threading.Thread(target=self._rarp, args=(rarp,), daemon=True).start()
        threading.Thread(target=self._tftp, args=(tftp,), daemon=True).start()
        return self

    def _rarp(self, s):
        mac = interface_mac(self.iface)
        while True:
            reply = rarp_reply(s.recv(2048), mac, self.server_ip, self.client_ip)
            if reply:
                self.log(f"netboot: RARP reply {self.client_ip} to {reply[:6].hex(':')}")
                s.send(reply)

    def _tftp(self, s):
        while True:
            pkt, peer = s.recvfrom(1500)
            if len(pkt) < 4 or struct.unpack(">H", pkt[:2])[0] != TFTP_RRQ:
                continue
            name = pkt[2:].split(b"\0")[0].decode(errors="replace")
            self.requests.append(name)
            self.log(f"netboot: TFTP read {name!r} from {peer[0]}, sending {len(self.data)} bytes")
            threading.Thread(target=self._send, args=(peer,), daemon=True).start()

    def _send(self, peer):
        t = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t.bind((self.server_ip, 0))
        t.settimeout(2)
        for n, pkt in enumerate(tftp_blocks(self.data), 1):
            for _ in range(10):
                t.sendto(pkt, peer)
                try:
                    ack = t.recvfrom(64)[0]
                except socket.timeout:
                    continue
                if ack[:4] == struct.pack(">HH", TFTP_ACK, n & 0xFFFF):
                    break
            else:
                self.log(f"netboot: TFTP gave up at block {n}")
                return
        self.log("netboot: TFTP done")
