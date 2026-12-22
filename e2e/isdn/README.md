# An ISDN exchange for the DBRI

The DBRI of the SPARCstation 10 has an ISDN S/T interface (pve-qemu `wsh/0382`-`0386`). Its TE jack
can be plugged into an exchange: [osmo-cc-misdn-endpoint](https://gitea.osmocom.org/cc/osmo-cc-misdn-endpoint)
in NT mode, reached over Osmocom's PH-socket. This directory has what it takes to run that exchange
next to Proxmox VE and join it to a VM. The results and the model are in `submodules/SPARC.md`
("ISDN activation on the DBRI" and "LAPD on the DBRI's D channel").

What works so far (stage 2): layer 1 activation, TEI assignment, layer 2 (SABME/UA, RR polls) and
the first Q.931 messages. The B channels carry nothing yet, and the exchange has no Osmo-CC peer to
route calls to, so it rejects every SETUP (cause 41).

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

3. Install the relay and the units:

   ```sh
   install -D -m 0755 phsock-relay.py /usr/local/lib/wsh-isdn/phsock-relay.py
   install -m 0644 systemd/wsh-isdn-relay@.service systemd/wsh-isdn-exchange@.service /etc/systemd/system/
   systemctl daemon-reload
   systemctl enable --now wsh-isdn-exchange@<line>     # pulls in wsh-isdn-relay@<line>
   ```

   `<line>` names one ISDN line, for example the VM ID. The relay serves
   `/var/lib/wsh-isdn/<line>-te.sock`, and the endpoint uses the abstract name `wsh-isdn-<line>`.
   Run one pair of units for each VM.

The endpoint runs point-to-multipoint, the usual ETSI BRI to a terminal. Its log
(`journalctl -u wsh-isdn-exchange@<line>`) shows `layer 1 becomes active` and
`layer 2 becomes active (tei = 64)` when a guest's stack comes up. To see every frame, run the
relay with `-v`.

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
line until something dials.
