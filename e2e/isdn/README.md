# An ISDN exchange for the DBRI

The DBRI of the SPARCstation 10 has an ISDN S/T interface (pve-qemu `wsh/0382`-`0386` and `0390`-`0391`). Its TE jack
can be plugged into an exchange: [osmo-cc-misdn-endpoint](https://gitea.osmocom.org/cc/osmo-cc-misdn-endpoint)
in NT mode, reached over Osmocom's PH-socket. This directory has what it takes to run that exchange
next to Proxmox VE and join it to a VM. The results and the model are in `submodules/SPARC.md`
("ISDN activation on the DBRI", "LAPD on the DBRI's D channel" and "The DBRI's B channels").

What works (stage 3): layer 1 activation, TEI assignment, layer 2, and calls. The exchange hands
each call to an Osmo-CC peer, `cc-echo.py`, which answers it and sends the B channel back. A data
call (`isdns -s data64`) gets its own HDLC frames back, and a voice call hears itself. There is no
routing between lines yet: every call goes to the echo peer.

## Why a relay

- The endpoint's PH-socket (`--socket <name>`) is a Linux **abstract** UNIX socket: `\0<name>`,
  padded with NULs to the full `sun_path`. The endpoint is the **client** and retries every 2 s.
- Abstract sockets belong to a network namespace. The endpoint runs in a container with its own
  namespace, and QEMU runs on the host, so the two can't meet directly.
- `phsock-relay.py` runs in the container. It listens on a path socket in a directory the host and
  the container share, and binds the abstract name only while QEMU is connected. The endpoint
  sees a line only when there is a VM behind it. When either side goes away, the relay closes the
  other one. QEMU's DBRI then takes the line down, and the endpoint treats the lost connection as
  a deactivation.
- QEMU is the **client** of the path socket (`server=off,reconnect-ms=...`). In an unprivileged
  container, root is uid 100000 on the host. A socket that host root creates can only be opened by
  the container if the socket file is world-writable. A socket the container creates can be opened by
  host root. So the relay owns the socket file (mode 0600) and QEMU connects to it.
- The relay only copies bytes. With `-v` it also logs each message and decodes LAPD. It uses only
  the Python standard library.

```text
 host (PVE)                                 | exchange container (unprivileged)
 qemu-system-sparc                          |
   sun-DBRI.isdn = chardev (client) --------+--> /var/lib/wsh-isdn/<line>-te.sock
                                            |      phsock-relay.py
                                            |      <-- @wsh-isdn-<line> (abstract)
                                            |          osmo-cc-misdn-endpoint --nt
                                            |            <-- Osmo-CC (TCP 4201), RTP
                                            |          cc-echo.py
```

## The container

A Debian 13 LXC container, unprivileged. 1 GB of memory is plenty.

1. Make the shared directory on the host and bind-mount it at the same path (the container's root
   is uid 100000 on the host):

   ```sh
   mkdir -p /var/lib/wsh-isdn
   chown 100000:100000 /var/lib/wsh-isdn
   pct set <ctid> -mp0 /var/lib/wsh-isdn,mp=/var/lib/wsh-isdn
   ```

2. In the container, build the endpoint from source (libosmocore comes from Debian):

   ```sh
   apt install build-essential autoconf automake libtool pkg-config git libosmocore-dev python3
   git clone https://gitea.osmocom.org/cc/libosmo-cc /opt/libosmo-cc
   (cd /opt/libosmo-cc && autoreconf -fi && ./configure && make && make install && ldconfig)
   git clone https://gitea.osmocom.org/cc/osmo-cc-misdn-endpoint /opt/osmo-cc-misdn-endpoint
   (cd /opt/osmo-cc-misdn-endpoint && autoreconf -fi && ./configure && make && make install)
   ```

   Tested with libosmo-cc 89bc8f6, osmo-cc-misdn-endpoint a021ee4 and libosmocore 1.11.0.

3. Install the relay, the echo peer and the units:

   ```sh
   install -D -m 0755 phsock-relay.py /usr/local/lib/wsh-isdn/phsock-relay.py
   install -D -m 0755 cc-echo.py /usr/local/lib/wsh-isdn/cc-echo.py
   install -m 0644 systemd/wsh-isdn-relay@.service systemd/wsh-isdn-exchange@.service \
     systemd/wsh-isdn-echo.service /etc/systemd/system/
   systemctl daemon-reload
   systemctl enable --now wsh-isdn-exchange@<line>     # pulls in the relay and the echo peer
   ```

   `<line>` names one ISDN line, for example the VM ID. The relay serves
   `/var/lib/wsh-isdn/<line>-te.sock`, and the endpoint uses the abstract name `wsh-isdn-<line>`.
   Run one pair of units for each VM.

The endpoint runs point-to-multipoint, the usual ETSI BRI to a terminal. Its log
(`journalctl -u wsh-isdn-exchange@<line>`) shows `layer 1 becomes active` and
`layer 2 becomes active (tei = 64)` when a guest's stack comes up. To see every frame, run the
relay with `-v`.

Each exchange sends its calls to the Osmo-CC peer at 127.0.0.1:4201 (`--cc "remote ..."`) and takes
the first free local port from 4200 on. The unit also sets the data-call jitter buffer to 0.1 s:
the endpoint's defaults (a021ee4) are meant as 100 and 200 ms but are read as seconds, so without
`--jitter-data-target`/`--jitter-data-max` the peer's B-channel data never reaches the line during a
call (the log shows `Failed to get frame from jitter buffer`).

## The VM

The DBRI's TE jack takes a chardev. For a PVE VM of machine type SS-10, add it with `args` (there is
no qemu-server option yet):

```text
args: -chardev socket,id=isdn0,path=/var/lib/wsh-isdn/<line>-te.sock,server=off,reconnect-ms=2000 -global sun-DBRI.isdn=isdn0
```

The VM and the exchange can start in either order. Until the relay is there, QEMU keeps trying to
connect. When the exchange restarts, the VM's line drops and comes back by itself.

A later qemu-server option could do this for each VM, for example `isdn0: line=<line>`: qemu-server
would add the chardev and the `-global` and check that the socket's directory exists. The exchange
would still be its own service, like retronet.

## Checking a guest

Solaris 2.6 with SunISDN 1.0.4 (ETSI profile in `/etc/opt/SUNWisdn/te/0`, `cc_na_country europe`,
`cc_na_operator etsi`):

```sh
PATH=$PATH:/opt/SUNWisdn/bin
isdntrace -n etsi > /tmp/trace.txt &      # layers 1-3 as SunISDN sees them
echo hi > /tmp/f
isdns -a 2000 -i isdn_0 -p A -s data64 -t 20 -f /tmp/f    # a call: line up, TEI, SABME/UA, SETUP
cat /tmp/trace.txt
```

An ETSI terminal brings the line up for a call, not while it is idle. So nothing happens on the
line until something dials. The first call after the exchange restarts may fail with
`get_l4_conn_co: invalid message format` while layer 2 comes back; the next one goes through.

## Calls and the B channels

A data call to the echo peer sends the file as HDLC frames on B1 and gets them back:

```text
# echo hello-b-channel > /tmp/f
# isdns -a 2000 -i isdn_0 -p A -s data64 -t 10 -f /tmp/f
[isdns] Received confirm: channel_id [1], channel_rate [64000]
[isdns] Received B-channel fd 4
[isdns] File transfer in progress ...
[isdns] sending 16 bytes
[isdns] received: hello-b-channel
[isdns] Done.
```

The pieces on the way, with their logs:

- The DBRI (`-trace 'sun_dbri_b_*'`): `exchange activates B1: 1`, then
  `TE B1, pipe 4: sends a frame of 16 bytes 68656c6c...` and
  `TE B1, pipe 5: receives a frame of 16 bytes 68656c6c..., CRC good 1`.
- The relay (`-v`): `ACT_REQ channel 1`, then `DATA_IND` and `DATA_REQ` on channel 1 every 10 ms
  (80 octets each way) for as long as the call lasts.
- The echo peer (`-v`): the SETUP (`from 1001 to 2000, bearer unrestricted digital`), the codec it
  picked (`CLEARMODE/8000/1` for data, the offered law for voice) and, when the call ends, the
  RTP packets and octets it echoed. With `--dump-dir` it writes each call's octets to `call-<n>.raw`
  as RTP carries them: CLEARMODE has each octet's first bit in bit 7, so an HDLC flag is still 0x7e.

`isdns -s voice` makes a speech call: the guest's B1 pipes are transparent (memory mode) and the
octets are A-law. They come back too, but `isdns` prints the first block it reads, the idle line's
0xff, before its own octets have made the round trip.
