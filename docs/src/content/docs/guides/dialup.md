---
title: Dial-up modem
description: Emulated modem dial-up from a guest's serial port, for retro guests that expect a modem
---

A guest that only knows how to reach a network through a modem can dial out over its serial port: a
modem emulator on the Proxmox VE node answers the AT commands, and a PPP server behind it gives the
guest an address. Nothing here needs the WSH packages; it is a recipe for the node.

:::caution
The mechanics were tested end to end in a container (`e2e/dialup` in the repository) with a Linux
guest. The Proxmox VE parts (the per-VM service and the hookscript) and the Windows settings follow
from that but have not been run on a node or in a Windows guest.
:::

## How it fits together

1. The VM gets `serial0: socket`. QEMU exposes the guest's COM1 as the UNIX socket
   `/var/run/qemu-server/<vmid>.serial0`.
2. [atduck](https://github.com/nandhp/atduck), a Hayes modem emulator, connects to that socket and
   answers `ATDT<number>`.
3. Each number in atduck's dial plan starts a program on a pty: slirp for user-mode networking
   without a login, or a real `pppd` server with a user name and password.

Only one program can hold the socket, so `qm terminal <vmid>` and atduck exclude each other. If the VM
uses `vga: serial0`, put the modem on `serial1: socket` (COM2).

This page runs the modem and the PPP server on the node, with the node's network behind them. To
put dial-up guests into the [retro net](/guides/retronet/) instead, with an address in its subnet
and the web of 1999, the gateway container has the modem and `pppd`, and the node only relays the
serial socket to it: see [Retro net, "Dial-up"](/guides/retronet/#dial-up). The settings in the
guest below are the same.

## If PPP hangs while a BBS number works

Debian's `/usr/bin/slirp` exits about a millisecond after it starts on any 64-bit host: a timeout of
-1 is stored through a 32-bit cast, `select()` fails, and slirp quits right after its first packet.
atduck then drops back to command mode with echo on, and the guest sees its own PPP frames come back
(`Serial line is looped back` in pppd; Windows stays on "Verifying user name and password"). Numbers
that do not start slirp, such as telnet targets, are not affected.

Two ways out:

- **No build:** use `slirp-fullbolt` from the same package, which is built without the faulty code.
  It needs the node's host name to resolve to a real address, which is normal on a Proxmox VE node.
- **Patched package:** rebuild `slirp` with the two patches in `e2e/dialup/patches` (the fix, and
  atduck's patch for host names that resolve to loopback). `e2e/dialup/Dockerfile` shows the steps.

## Setup on the node

```sh
qm set 102 --serial0 socket
apt install slirp ppp perl libio-pty-perl git
git clone https://github.com/nandhp/atduck /opt/atduck
ln -sf /usr/bin/slirp-fullbolt /opt/atduck/slirp-nandhp-patch
```

Replace everything after `__DATA__` in `/opt/atduck/lib/ATduck/DialPlan.pm` with
`e2e/dialup/files/dialplan-restricted.txt`. atduck's own plan has a number that gives a shell on the
node as the atduck user, numbers that telnet anywhere, and dial-out; the restricted plan has none of
those.

| Number | ISP side | Login | Needs |
| --- | --- | --- | --- |
| 5555 | slirp, PPP | none (any name and password) | nothing; runs unprivileged |
| 5556 | slirp, SLIP | none | nothing |
| 5557 | `pppd` | PAP | root, NAT |
| 5558 | `pppd` | none | root, NAT |
| 5559 | `pppd` | MS-CHAPv2 | root, NAT |
| 5560 | `pppd` | MS-CHAPv2 with 128-bit MPPE | root, NAT, `ppp_mppe` |
| 5561 | `pppd call dialup-isp` | PAP | group `dip`; runs unprivileged |

For the `pppd` numbers: install `e2e/dialup/files/isp-pppd` to `/usr/local/sbin/`, and
`peers-dialup-isp` to `/etc/ppp/peers/dialup-isp` with `ms-dns` set to your resolver; put a line such
as `dialup * secret *` in `/etc/ppp/pap-secrets` and `/etc/ppp/chap-secrets` (mode 600); enable
`net.ipv4.ip_forward` and masquerade the link addresses (10.0.3.0/24 by default).

Run it by hand with `cd /opt/atduck && ./atduck unix:/var/run/qemu-server/102.serial0`, or per VM
with `e2e/dialup/files/atduck@.service` and the hookscript `dialup-hook.sh`. QEMU creates the socket
as `root:root 0755`, so an unprivileged atduck cannot open it until the hookscript changes its group.
To use the hookscript, copy it to the snippets directory of a storage with the content type
**Snippets** (`/var/lib/vz/snippets` for `local`), make it executable (`chmod +x`), and choose it as
root@pam in the VM's **Options → Hookscript**, or run
`qm set 102 --hookscript local:snippets/dialup-hook.sh`.
atduck exits when the VM stops (the unit restarts it), and its children outlive a plain kill (the
unit kills the whole control group).

## In the guest

**Linux:**

```sh
pppd /dev/ttyS0 115200 connect "chat -v -f /etc/ppp/chat" disconnect "chat -v -f /etc/ppp/hangup" \
  noauth local nocrtscts noipdefault defaultroute usepeerdns
```

`/etc/ppp/chat`:

```text
"" "\rAT"
OK ATZ
OK ATDT5555
CONNECT ""
```

The `\rAT` first ends whatever the modem holds from the last call. When the far end hangs up first
(a refused login), the guest's last PPP frames reach the modem in command mode, and the "at" in
their text ("Failed to authenticate ...") turns the next `ATZ` into a bad command.

`/etc/ppp/hangup`:

```text
"" "\d\d+++\d\d\c"
OK ATH0
OK ""
```

The hang-up script matters: the modem control lines do not cross the socket, so without `+++` and
`ATH0` the modem stays online and the next call fails. For 5557 add `user dialup` and the matching
`pap-secrets` line.

**Windows 9x, NT 4, XP** (with this recipe, not tested; Windows 98 SE worked against the
[retro net gateway](/guides/retronet/#in-the-guest), where automatic detection installed a "Standard
Modem" on COM1 and Dial-Up Networking's defaults were enough):

- Add a "Standard 28800 bps Modem" or "Standard 56000 bps Modem" on COM1 by hand, maximum speed
  115200, "Wait for dial tone" off.
- Number 5557 with the user name and password from `pap-secrets`, or 5555 with anything.
- Server type PPP. Off: "Log on to network", "Require encrypted password", "Require data
  encryption" (or dial 5559 and 5560 for those).
- TCP/IP only. slirp never answers NetBEUI or IPX/SPX, and the connection stalls on them.

## Serial port options

With the WSH `qemu-server` and `pve-qemu-kvm`, `serialN` takes two more values besides a host
device (`/dev/ttyS0`) and `socket`:

- **`socket,modemctl=1`** lets the guest's modem control lines drive the socket, as a modem line
  would. When the guest drops DTR (a terminal program's hang-up), QEMU closes the connection; DCD
  is on while a program is connected. A program that connects while DTR is low waits for the guest.
  The retro net's relay uses it to end a terminal call when the guest hangs up. With the setup on
  this page, atduck holds the socket: after a hang-up it has to connect again, which atduck does not
  do by itself, so keep a plain `socket` here.
- **`socket,modemctl=1,carrier=1`** also lets the program act as the modem: DCD (carrier) and RI
  (ring) follow what it sends instead of the connection, so the guest sees carrier only during a
  call and loses it when the far end hangs up. In its data `0xff` starts a status byte (`0xff 0xff`
  is one `0xff`, `0xff` then `0x00` to `0x03` sets DCD as bit 0 and RI as bit 1); DSR shows that a
  program is connected. The retro net's relay speaks it (`wsh-retronet line` sets it); for
  `qm terminal` leave it off, or the guest sees no carrier.
- **`bbs`** gives the guest's terminal program a command line instead of a modem: at `AT` it answers
  `OK`, and `ATDT bbs` opens a `lemu>` prompt with file transfer to and from a folder on the node
  (ZMODEM `sz`/`rz`, YMODEM, XMODEM, Kermit). It comes from LEMU. Options:
  `bbs[,dir=<storage>][,net=1][,baud=1][,rtscts=0|1][,xonxoff=1]`.

```sh
qm set 102 --serial1 socket,modemctl=1
qm set 103 --serial0 bbs,dir=local                   # files in /var/lib/vz/bbs/103
```

What the `bbs` options do, and the safe defaults:

- **`dir`** is a storage, not a path. The folder is `bbs/<vmid>` under that storage's path (a
  directory, NFS, CIFS or CephFS storage), made with mode 0700 when the VM starts; a storage without
  a path, or a disabled one, is refused. Without `dir` the file commands have no folder. Users other
  than root need `Datastore.AllocateSpace` on the storage, as well as `VM.Config.HWType` on the VM.
  The commands cannot leave the folder.
- **`net`** is off unless set. With `net=1` the guest can `telnet` and `ATDT host:port` out, and those
  connections come from the node itself: outside the VM's network and firewall, and outside the retro
  net's egress filter. Only root may set it.
- **`ssh-keys`** is never offered: it would let the guest use the node root's SSH keys, and the
  WSH `pve-qemu-kvm` is built without libssh, so there is no `ssh` command at all.
- **`baud=1`** sends at the speed the guest set on the port, as a real line would; `rtscts` (on by
  default) and `xonxoff` are the flow control.
- A VM with `bbs,dir=` on a local storage counts as having a local resource for migration; on a
  shared storage, and without `dir`, it migrates.

## What to expect

At 115200, on a busy host: about 11–14 kB/s down and 20 kB/s up, and 3–6 ms round trip through
`pppd` or 12–16 ms through slirp. QEMU's emulated 16550 limits the download rate; a higher port speed
in the guest is accepted and gains nothing. QEMU uses about one host core while the link is busy.

## Security

- With slirp the guest reaches services bound to the node's 127.0.0.1 through 10.0.2.2. Prefer the
  `pppd` numbers with a firewall rule if that matters.
- Use the restricted dial plan.
