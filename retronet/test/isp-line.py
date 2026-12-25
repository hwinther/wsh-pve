#!/usr/bin/env python3
"""isp-line.py SOCKET LINK: one dial-in line of the stand-in ISP (isp.sh). A pty, whose slave LINK
names, with its master connected to the gateway's answering line SOCKET, as the node's relay
(modem-relay) connects a VM's serial port: at the first byte the getty sends (its modem init), so
that the line's modem rings only once a getty is there to answer. A pty has no modem control lines, so this plays DCD's part: when the modem says
NO CARRIER after CONNECT (the caller hung up), it closes the master, which hangs up the pty, and the
session on it (login, a shell, pppd) gets SIGHUP, as on a real line when the modem drops DCD. Exits
then, or when either side goes away."""
import os
import select
import socket
import sys
import tty

sock_path, link = sys.argv[1], sys.argv[2]
master, slave = os.openpty()
tty.setraw(slave)
tmp = link + ".new"
if os.path.lexists(tmp):
    os.unlink(tmp)
os.symlink(os.ttyname(slave), tmp)
os.rename(tmp, link)
# the slave stays open here, so the master reads nothing (not EIO) while no getty has the line open
first = os.read(master, 4096)
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sock_path)
s.sendall(first)
connected, tail = False, b""
while True:
    r, _, _ = select.select([master, s], [], [])
    if master in r:
        try:
            data = os.read(master, 4096)
        except OSError:
            break
        if not data:
            break
        s.sendall(data)
    if s in r:
        data = s.recv(4096)
        if not data:
            break
        os.write(master, data)
        tail = (tail + data)[-64:]
        if not connected and b"CONNECT" in tail:
            connected, tail = True, tail[tail.rfind(b"CONNECT") + 7:]
        if connected and b"NO CARRIER" in tail:
            break
os.close(master)
