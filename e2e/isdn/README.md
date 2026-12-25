# An ISDN exchange for the DBRI

The DBRI of the SPARCstation 10 has an ISDN S/T interface (pve-qemu `wsh/0382`-`0386`, `0390`-`0393`). Its TE jack
can be plugged into an exchange: [osmo-cc-misdn-endpoint](https://gitea.osmocom.org/cc/osmo-cc-misdn-endpoint)
in NT mode, reached over Osmocom's PH-socket. This directory has what it takes to run that exchange
next to Proxmox VE and join it to a VM. The results and the model are in `submodules/SPARC.md`
("ISDN activation on the DBRI", "LAPD on the DBRI's D channel" and "The DBRI's B channels").

What works (stage 4): layer 1 activation, TEI assignment, layer 2, calls both ways, and IP over
PPP. The exchange hands each call to an Osmo-CC peer, `cc-echo.py`, which answers it and sends the
B channel back. A data call (`isdns -s data64`) gets its own HDLC frames back, and a voice call hears
itself. Data calls to the PPP number go to `pppd` instead, in the container or in the retro net's
gateway, so SunISDN's `ispppd` gets an IP link (see "PPP over a B channel"), on one B channel or
on both with PPP Multilink (see "PPP Multilink over both B channels"). `cc-call.py` makes
calls the other way, from the exchange to the guest (see "Calls to the guest"). Calls between
two lines go from one endpoint to the other, so two VMs can call each other (see "Calls between
lines").

x86 guests get an ISDN card of their own, the Cologne Chip HFC-S PCI A (pve-qemu `wsh/0463`-`0465`),
on the same exchange: see "x86 guests: the HFC-S PCI A".

## Why a relay

- The endpoint's PH-socket (`--socket <name>`) is a Linux **abstract** UNIX socket: `\0<name>`,
  padded with NULs to the full `sun_path`. The endpoint is the **client** and retries every 2 s.
- Abstract sockets belong to a network namespace. The endpoint runs in a container with its own
  namespace, and QEMU runs on the host, so the two can't meet directly.
- `phsock-relay.py` runs in the container. It listens on a path socket in a directory the host and
  the container share, and binds the abstract name once QEMU connects: the endpoint sees no line
  before there is a VM behind it. When the endpoint goes away, the relay closes QEMU too, and
  QEMU's DBRI takes the line down.
- When QEMU goes away (the VM stops, crashes or restarts), the relay keeps the endpoint, as an
  exchange keeps its port when a terminal is unplugged. It tells the endpoint that the channels
  that were up went down (`DACT_IND`, the B channels first), answers each `ACT_REQ` with
  `DACT_IND` 1 s later (an NT's timer T1 running out with no terminal there) and each `DACT_REQ`
  at once, and drops the endpoint's frames. A call on the line is cleared as on a real line: the
  endpoint's layer 3 gives up after T309, 90 s. When QEMU comes back, the line is QEMU's again,
  after a TEI audit. The relay used to close the endpoint here, which hangs the endpoint (a021ee4)
  for good if a call is up: its PH-socket driver answers each `ACT_REQ` of a closed socket with a
  deactivation in the same call, layer 2 asks again at once, and the loop fills the endpoint's
  own wake-up pipe until `write()` blocks. Such an endpoint ignores `SIGTERM`; the exchange unit
  is therefore `PartOf` the relay's, so that restarting the relay stops the endpoint first.
- QEMU is the **client** of the path socket (`server=off,reconnect-ms=...`). In an unprivileged
  container, root is uid 100000 on the host. A socket that host root creates can only be opened by
  the container if the socket file is world-writable. A socket the container creates can be opened by
  host root. So the relay owns the socket file (mode 0600) and QEMU connects to it.
- The relay copies bytes, with one addition: the TEI audit below. With `-v` it also logs each
  message and decodes LAPD. It uses only the Python standard library.
- **TEI audit.** A terminal keeps its automatic TEI (64-126) while the line is down, as Q.921 says.
  A restarted endpoint has no layer 2 for it and ignores the terminal's SABME (libmisdn creates a
  layer 2 on SABME only for fixed TEIs), so the first call after a restart used to fail. A real
  network audits its TEIs after a restart; the endpoint doesn't, so the relay does: each time an
  endpoint connects, it brings the line up (ACT_REQ), waits 0.2 s, sends Identity remove for all
  TEIs (Ai 127) twice, and takes the line down again. Only then does it pass the endpoint's
  messages on (any it sent meanwhile are held). If no terminal answers within 2 s, it gives up
  quietly. `--no-tei-audit` turns it off.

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
   install -D -m 0755 cc-call.py /usr/local/lib/wsh-isdn/cc-call.py   # calls to the guest
   install -m 0644 systemd/wsh-isdn-relay@.service systemd/wsh-isdn-exchange@.service \
     systemd/wsh-isdn-echo.service /etc/systemd/system/
   systemctl daemon-reload
   systemctl enable --now wsh-isdn-exchange@<line>     # pulls in the relay and the echo peer
   ```

   `<line>` names one ISDN line, for example the VM ID. The relay serves
   `/var/lib/wsh-isdn/<line>-te.sock`, and the endpoint uses the abstract name `wsh-isdn-<line>`.
   Run one pair of units for each VM. For calls between the lines, also install `isdn-lines.py`
   (see "Calls between lines").

The endpoint runs point-to-multipoint, the usual ETSI BRI to a terminal. Its log
(`journalctl -u wsh-isdn-exchange@<line>`) shows `layer 1 becomes active` and
`layer 2 becomes active (tei = 64)` when a guest's stack comes up. To see every frame, run the
relay with `-v`.

Each exchange sends its calls to the Osmo-CC peer at 127.0.0.1:4201 (`--cc "remote ..."`) and takes
the first free local port from 4200 on, unless its line's config (`/etc/wsh-isdn/<line>.conf`, read
with `--config` when it exists) gives one. The unit also sets the data-call jitter buffer to 0.1 s:
the endpoint's defaults (a021ee4) are meant as 100 and 200 ms but are read as seconds, so without
`--jitter-data-target`/`--jitter-data-max` the peer's B-channel data never reaches the line during a
call (the log shows `Failed to get frame from jitter buffer`).

## The VM

The DBRI's TE jack takes a chardev. For a PVE VM of machine type SS-10, SS-20 or LX, the
qemu-server option `isdn0` plugs it into a line:

```text
isdn0: line=<line>
```

qemu-server then adds the chardev and the `-global`:

```text
-chardev socket,id=isdn0,path=/var/lib/wsh-isdn/<line>-te.sock,server=off,reconnect-ms=2000 -global sun-DBRI.isdn=isdn0
```

On another sparc32 machine (the SS-5 has no DBRI) the VM doesn't start and the API refuses the
option. Before the option, the same went into `args`, which still works.

The VM and the exchange can start in either order. Until the relay is there, QEMU keeps trying to
connect. When the exchange restarts, the VM's line drops and comes back by itself. The exchange is
its own service, like retronet.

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
line until something dials, except the relay's TEI audit when the exchange starts: the trace shows
the line come up, two `Identity Remove Ai=127` and the line go down. The next call then asks for a
TEI (`Identity Request`) before its SABME.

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

A second call while the first is up gets B2 (`channel_id [2]`; the DBRI's trace says `TE B2,
pipe 6` and `pipe 7`, and the relay `channel 2`).

`isdns -s voice` makes a speech call: the guest's B1 pipes are transparent (memory mode) and the
octets are A-law. It sends its file in 80-byte blocks and prints each block it reads back, so a
tone sent as the file can be measured on the way back. `alaw_tone.py` makes the tone and measures
it, in `isdns`' output or in the echo peer's dump:

```sh
python3 alaw_tone.py --make t1k.al --hz 1000 --dbfs -6 --seconds 2      # then copy it to the guest
# guest: isdns -a 2000 -i isdn_0 -p A -s voice -t 15 -f t1k.al > v.out 2>&1
python3 alaw_tone.py --isdns v.out --hz 1000 --dbfs -6
#   tone 1000.0 Hz, -6.0 dBFS, 8456 octets (1.06 s) and 16400 idle or flat; 200 blocks read back, ...
python3 alaw_tone.py --raw /var/log/wsh-isdn/call-5.raw --hz 1000 --dbfs -6
```

It exits non-zero when there is no tone or it is off by more than the tolerance (`--tolerance`,
2 % of the frequency and 2 dB). The idle line (0xff) and the exchange's fill while its jitter
buffer runs dry (runs of 8 or more equal octets) are left out. `isdns` stops reading once its file
is sent, so it sees only the first part of the echo.

## PPP over a B channel

SunISDN's `ispppd` runs IP over a B channel: synchronous PPP in the chip's HDLC frames (RFC 1662
section 4), on demand when a packet is routed to its `ifppp` interface. The echo peer gives data
calls to one number (`--ppp <number>`) to PPP instead of echoing them. It takes the HDLC frames out
of the RTP octets, checks their FCS and passes them on in PPP's asynchronous framing, to one of two
far ends:

- **pppd in the exchange's container** (the default): each call gets a pty with `pppd` on it,
  started with `--pppd-options` (default: `nodetach local noauth nocrtscts noccp novj nodeflate
  nobsdcomp lcp-echo-interval 0 192.0.2.1:192.0.2.2`, which gives the guest 192.0.2.2). The
  container needs `apt install ppp` and the device `/dev/ppp` (`pct set <ctid> -dev0
  /dev/ppp,mode=0600`, then restart it; the node must have `ppp_generic`). For the unit, put the
  options in `/etc/default/wsh-isdn-echo`:

  ```sh
  CC_ECHO_ARGS="--ppp 2001"
  CC_ECHO_PPPD_OPTIONS="nodetach local noauth nocrtscts noccp novj lcp-echo-interval 0 192.0.2.1:192.0.2.2"
  ```

- **The retro net's dial-up** (`--ppp-modem unix:<path>` or `tcp:<host>:<port>`): each call dials
  the gateway's modem (`ATDT5555`, `--ppp-modem-dial`), and the gateway's own `pppd` takes it as it
  takes a dial-up guest: an address from `modem_range`, PAP with any name, the gateway as DNS
  server, the same redirects and refusals (see the retro net guide, "Dial-up"). The guest is then a
  retro net host like any other. The exchange's container needs a way to the modem; see "To the
  retro net" below.

In the guest (SunISDN 1.0.4 on Solaris 2.6), `/etc/opt/SUNWisdn/isppp.cf` for the retro net:

```text
version 1
use_caller_id off
ifconfig ifppp0 plumb 0.0.0.0 retro-gw up private
isdn_path
	name			retro-gw
	interface		ifppp0
	default_route
	inactivity_timeout	300
	negotiate_address	on
	called_number		2001 1 isdn_0 A data64
	ipcp_compression	off
	lcp_compression		off
	ccp			off
	will_do_authentication	pap
	require_authentication	off
	pap_id			isdn
	pap_password		isdn
	lcp_encapsulation	PPP
	encapsulate_cp		off
```

with `10.0.99.1 retro-gw` (the gateway) in `/etc/hosts`, then `/opt/SUNWisdn/bin/isppp start`. For
pppd in the container, use fixed addresses instead: `ifconfig ifppp0 plumb <local> <peer> netmask +
up private`, no `negotiate_address`, no PAP lines, and both names in `/etc/hosts`.

```text
# ping -s retro-gw 56 5                  # the first packet dials; IPCP gives 10.0.99.200
64 bytes from retro-gw (10.0.99.1): icmp_seq=1. time=3095. ms
...
# ifconfig ifppp0 10.0.99.200 10.0.99.1 netmask 255.255.255.0 up     # see below
# telnet retro-gw 80                     # GET / HTTP/1.0, Host: hive.com
HTTP/1.0 200 OK
Server: VintageHive/0.4.0-alpha
```

A 1400-byte ping takes about 0.5 s there and back: 64 kbit/s each way, plus the exchange's jitter
buffer (0.1 s each way). With `negotiate_address`, Solaris 2.6 keeps the source address 0.0.0.0 in
the routes it made while the interface was 0.0.0.0, so after the first ping TCP fails with `Cannot
assign requested address`. Setting the negotiated address again with `ifconfig` (as above) renews
them; the manual's "ping the dial-in server first" is not enough on its own. A fixed address avoids
it.

The peer's log (`-v`) names every frame: `line -> far end: LCP Configure-Request`, `PAP`, `IPCP`,
`IP 84 bytes`, and when the call ends `PPP frames 72 in and 62 out, 0 with a bad FCS`.

### To the retro net

A route to the retro net is not enough: the ISDN guest gets in the way a dial-up guest does,
through the modem, so it gets an address in the retro subnet and the gateway's filter. What the
exchange's container needs is a connection to the modem:

- on the gateway's node, a line of its own: `wsh-retronet line <ctid> --dir /var/lib/wsh-isdn` puts
  `retro-modem.sock` (owned by the container's root, mode 0600) beside the exchange's sockets and
  relays each connection to the modem (`wsh-retronet-ctline@<ctid>`, package `wsh-retronet` 0.4 or
  later); then `--ppp-modem unix:/var/lib/wsh-isdn/retro-modem.sock` here, for the unit in
  `/etc/default/wsh-isdn-echo`:

  ```sh
  CC_ECHO_ARGS="--ppp 2001 --ppp-modem unix:/var/lib/wsh-isdn/retro-modem.sock"
  ```

  Without `--dir`, `line` adds a mount point at `/var/lib/wsh-retro` of its own. On the test node
  the exchange used it for the guest's calls to 2001 (`CONNECT 115200`, 10.0.99.200, HTTP from
  VintageHive), with no `socat` of our own on the node;
- on another node, the modem's TCP listener: `modem_tcp = 2323` and the container's address in
  `modem_tcp_allow` on the gateway, and `--ppp-modem tcp:<gateway>:2323` here. The line is plain
  TCP with no login: keep it on a network you trust.

The numbers with a login (5557, 5559, 5560) take a user of the gateway's logins; a login with an
address gives the ISDN caller a fixed address (`retronet-dialup add <user> --address <ip>` in the
gateway).

## PPP Multilink over both B channels

SunISDN 1.0.4 does PPP Multilink (MP, RFC 1717, now RFC 1990): with `lcp_encapsulation MP`, ispppd
dials a second call on B2 and spreads its packets over both calls, for twice the bandwidth (about
110 kbit/s each way instead of 59). The far end is `pppd` in the container: `cc-echo.py
--ppp-multilink` (or `CC_ECHO_ARGS="--ppp 2001 --ppp-multilink"` for the unit) adds `multilink mrru
1600` to its options. Each call still gets its own pppd on its own pty; pppd keeps a bundle per peer
(its endpoint discriminator, or its PAP/CHAP name), so the first call's pppd makes `ppp0` (`New bundle
ppp0 created`), the second call's pppd joins it (`Link attached to ppp0`), and the kernel's
multilink sends each packet as MP fragments over both. The retro net's modem is one line to one
pppd, so `--ppp-multilink` does not go with `--ppp-modem`.

The guest's `/etc/opt/SUNWisdn/isppp.cf`, with `192.0.2.2 isdn-local` and `192.0.2.1 isdn-peer` in
`/etc/hosts`:

```text
version 1
use_caller_id off
ifconfig ifppp0 plumb isdn-local isdn-peer netmask + up private
isdn_path
	name			isdn-peer
	interface		ifppp0
	inactivity_timeout	300
	called_number		2001 1 isdn_0 A data64
	called_number		2001 1 isdn_0 A data64
	ipcp_compression	off
	lcp_compression		off
	ccp			off
	require_authentication	off
	lcp_encapsulation	MP
	lcp_mrru		1600
	bandwidth_controller	on
	clamp			2
	bandwidth		2
```

One `called_number` line per link (SunISDN's sample config, "Bandwidth On Demand"); with
`bandwidth_controller on` ispppd adds the second call by itself. `lcp_endpoint` may be left out:
ispppd then sends a class 1 (locally assigned) discriminator, and pppd bundles by that. In the lab
the second call came 10 s after the first (twice), and once only 70 s later, under load.

What the peer logs with `-v` (`MP seq <n> <B/E flags>`, and the packet's protocol in a first
fragment) shows the two ways of using a bundle. pppd cuts each full-size packet in two, the first
fragment (B) on one call and the last (E) on the other; ispppd sends whole packets (BE), one call
after the other:

```text
call 2: far end -> line: MP seq 899 E: 748 bytes
call 3: far end -> line: MP seq 900 B: IP 748 bytes
call 2: far end -> line: MP seq 901 E: 748 bytes
call 3: line -> far end: MP seq 599 BE: IP 52 bytes
call 2: line -> far end: MP seq 600 BE: IP 52 bytes
```

Each call's summary counts its MP fragments and their sequence numbers, which run on across both
calls: `MP fragments 696 (seq 0..1352) in and 1124 (seq 0..2169) out` on B1 and `657 (seq
39..1351) in and 1046 (seq 78..2168) out` on B2. The DBRI's trace has the same split: pipes 4/5
(B1) and 6/7 (B2) each carry about half the frames, all with a good CRC.

Transfers (FTP to and from the guest's `in.ftpd`, 300,000 random bytes, Python's `ftplib` in the
container, the data compared after the round trip):

| Link | To the guest | From the guest |
| --- | --- | --- |
| one B channel (`lcp_encapsulation PPP`) | 40.7 s, 59.0 kbit/s | 40.8 s, 58.8 kbit/s |
| MP over B1 and B2 | 21.0 s, 114.5 kbit/s | 22.1 s, 108.5 kbit/s |

The first MP transfer after the second call joined took 23.9 s and 22.0 s (100.6 and 108.9
kbit/s); the later ones 21.0 s and 22.1-22.2 s. A single B channel gives 92 % of its 64 kbit/s to
TCP payload; the bundle 85-89 % of 128.

## Calls to the guest

`cc-call.py` places a call from the exchange to the guest. It runs in the exchange's container and
talks to the endpoint's own Osmo-CC port (`--endpoint`, default 127.0.0.1:4200: each exchange
takes the first free port from 4200 on, so with more than one line check which is whose). The endpoint brings the line up from its side and sends the SETUP to
every terminal on it; the terminal whose number it is answers.

```sh
cc-call.py --to 1001 --send f                  # a data call: f in HDLC frames of 256 octets
cc-call.py --to 1001 --send f --save reply     # and keep what the guest sends back
cc-call.py --to 1001 --echo --hold 30          # send every frame the guest sends back to it
cc-call.py --to 1001 --voice --send t1k.al --save in.al     # a speech call (A-law octets)
cc-call.py --to 1001 --from 2000 --ppp         # PPP: pppd on a pty here (--pppd-options)
```

`--to` is the guest's own number (SunISDN: `cc_calling_nb` in `/etc/opt/SUNWisdn/te/0`), `--from`
the calling number it is shown (default 2000). The call ends when the guest hangs up, `--hold`
seconds after the file is sent, when `pppd` exits, or at `--timeout` (60 s). The exit status is 0
when the guest answered, 1 when it did not (rejected, not answered, the endpoint gone) and 2 when a
frame came with a bad FCS. `-v` logs every Osmo-CC message.

In SunISDN 1.0.4 an incoming data call goes to the program holding the FIFO `/tmp/.isppp.fifo`,
normally `ispppd`:

- **`isdnr`**, SunISDN's test receiver: `isppp stop`, then `isdnr -f /tmp/rx`. It writes every
  frame to the file and answers each with `ACK`:

  ```text
  # isdnr -f /tmp/rx                       (guest)
  [isdns] Received connection indication calling_adddress 2000 channel_id 1 channel_rate 64000
  [isdns] received 24 bytes
  [isdns] Done.
  $ cc-call.py --to 1001 --send f          (exchange)
  answered: CLEARMODE/8000/1, RTP to 127.0.0.1:16384
  call 1: <- line: frame of 3 octets: ACK
  call held 5 s after the file, hanging up
  ```

  20,000 random bytes came through in 79 frames with equal `cksum` on both sides. With the guest's
  own call to the echo peer on B1, a call to the guest gets B2.
- **`ispppd`**: a path whose `called_number` is the caller's number, with `use_caller_id on` (the
  default); ispppd finds the path for an incoming call by the calling number, or by PAP/CHAP with
  `use_caller_id off`. For `cc-call.py --from 2000 --ppp` and its default pppd options:

  ```text
  version 1
  use_caller_id on
  ifconfig ifppp0 plumb isdn-local isdn-peer netmask + up private
  isdn_path
  	name			isdn-peer
  	interface		ifppp0
  	called_number		2000 1 isdn_0 A data64
  	require_authentication	off
  	lcp_encapsulation	PPP
  	ipcp_compression	off
  	lcp_compression		off
  	ccp			off
  ```

  with `192.0.2.2 isdn-local` and `192.0.2.1 isdn-peer` in `/etc/hosts`. Then `ping 192.0.2.2` in
  the container goes over the call (about 150 ms).

A speech call is offered to neither: SunISDN alerts and clears it after about 6 s. The endpoint logs
`unhandled message: cmd(0x11000)` once a call: that is `MT_ASSIGN` (the answering terminal's own
layer 3 process), harmless.
## Calls between lines

Each line has its own endpoint, and each endpoint hands its line's calls to the echo peer. For a
call from one line to another, libosmo-cc routes by itself: a screening rule
`screen-called-in <number> <number>@<host>:<port>` sends a call to that number to another Osmo-CC
peer, here the called line's endpoint. That endpoint takes the call on its own port, brings its
line up and offers the call to its terminal, and the two endpoints send the B channel to each other
as RTP (CLEARMODE for a data call). Nothing sits between them, and each DBRI stays a TE on its
own line. One DBRI fix was needed (pve-qemu `wsh/0459`, below).

`isdn-lines.py` writes the rules from a numbering plan, `/etc/wsh-isdn/lines`, one line per ISDN
line with a fixed Osmo-CC port and the numbers of its terminals:

```text
# line  port  numbers
101     4210  1001
102     4211  1002
```

```sh
install -D -m 0755 isdn-lines.py /usr/local/lib/wsh-isdn/isdn-lines.py
/usr/local/lib/wsh-isdn/isdn-lines.py               # writes /etc/wsh-isdn/101.conf and 102.conf
systemctl restart wsh-isdn-exchange@101 wsh-isdn-exchange@102
```

`101.conf` then has the line's own port, its numbers as the only MSNs a terminal may send as its
own (`msn`; `--no-msn` leaves them out) and a route for each number of every other line:

```text
cc "local 127.0.0.1:4210"
msn 1001
cc "screen-called-in 1002 1002@127.0.0.1:4211"
```

A number that is in no line's list still goes to the echo peer (2000, 2001 for PPP, and so on),
so a plan must not give a line those numbers. Run the tool again and restart the exchanges after
each change to the plan. `--check` only checks the plan, and `--print` shows the configs. With a
plan, each line's Osmo-CC port is the plan's, so `cc-call.py --endpoint 127.0.0.1:4210` calls a
terminal on line 101.

In each guest, the number is SunISDN's `cc_calling_nb` in `/etc/opt/SUNWisdn/te/0` (restart with
`/etc/rc2.d/S91isdn stop` and `start`, or reboot). With 1001 and 1002:

- **A file**, both ways: `isppp stop` and `isdnr -f /tmp/rx` on one guest, `isdns -a 1002 -i isdn_0
  -p A -s data64 -f <file>` on the other. `isdns` waits for `isdnr`'s `ACK` after each 80-byte
  frame, so 20,000 bytes take about a minute: the frame and its `ACK` each wait 0.1 s in a
  jitter buffer (the receiving endpoint's).
- **PPP**: on each guest an `ispppd` path whose `called_number` is the other guest's number, with
  `use_caller_id on`, so the guest answers the other's call on the same path:

  ```text
  version 1
  use_caller_id on
  ifconfig ifppp0 plumb isdn-a isdn-b netmask + up private
  isdn_path
  	name			isdn-b
  	interface		ifppp0
  	inactivity_timeout	120
  	called_number		1002 1 isdn_0 A data64
  	ipcp_compression	off
  	lcp_compression		off
  	ccp			off
  	require_authentication	off
  	lcp_encapsulation	PPP
  	encapsulate_cp		off
  ```

  and the other way round on the second guest (`plumb isdn-b isdn-a`, `name isdn-a`,
  `called_number 1001 ...`), with `192.0.2.11 isdn-a` and `192.0.2.12 isdn-b` in both
  `/etc/hosts`. The first packet either way dials: `ping -s isdn-b 56 5` gives replies after about
  4 s, then 265 ms each, and `rcp` moves 200,000 bytes in 28 s (58 kbit/s).

A guest whose call the network clears (tried with the far guest's `isppp stop`) needs
pve-qemu `wsh/0459`. Before it, the DBRI's B pipes stopped when the exchange took the B channel
back with a transmit descriptor still queued, and SunISDN's stack stalled (by all signs in
`dbri`'s close of the channel, waiting for that descriptor): the PPP path didn't end, and the guest
dialled nothing (its pings went nowhere) until the exchange activated a B channel for it again
with the next incoming call, when it went on at once. Once the D channel stopped answering the
exchange's `RR` polls too, until `/etc/rc2.d/S91isdn stop` and `start`. With 0459 the B channels
run as long as the line is up, as on the S/T bus, and both guests take and make call after call.

## x86 guests: the HFC-S PCI A

The DBRI is a SPARC chip. For x86 guests (Linux now, and later Windows with a CAPI driver and a
dialer) QEMU has `hfc-s-pci`, a model of the Cologne Chip HFC-S PCI A (pve-qemu `wsh/0463`-`0465`, and
`wsh/0466`-`0467` for HDLC on a transparent B channel).
Its TE jack takes the same PH-socket chardev as the DBRI's, so it plugs into the same exchange, relay
and echo peer.

### Why this card

| | HFC-S PCI A | AVM Fritz!Card PCI | Teles 16.3 (ISAC + HSCX) |
|---|---|---|---|
| Bus | PCI (1397:2BD0), bus master | PCI (1244:0A00) | ISA, PnP on later models |
| Register documentation | Cologne Chip's data sheet (1999), public | none: AVM's own ASIC; Linux's driver was reverse-engineered | Siemens' ISAC-S and HSCX data sheets, public |
| Linux driver | mISDN `hfcpci` (in the kernel today) | mISDN `avmfritz` | HiSax only (removed from Linux in 5.x) |
| Windows drivers of the time | CAPI 2.0 drivers from the OEMs (Billion, Asuscom, Sitecom, Digitus, Telekom A1T/T-Concept) | AVM's CAPI 2.0 drivers | Teles' CAPI drivers |
| Cards sold | many OEM cards on one chip | the most common card in Germany | early and mid 1990s |

The Fritz!Card was the most common card, but there is nothing to model it from except a driver.
The Teles cards have documented chips, but they are ISA, two chips each, and their Linux driver is
gone. The HFC-S PCI A is one documented chip on PCI that a current kernel drives, on many cards that
shipped with Windows CAPI drivers.

### What the model does

Everything follows the data sheet. The configuration space is the reference design without an
EEPROM (1397:2BD0 rev 01, class 0280, subsystem 1397:2BD0, a PM capability), the registers are in
BAR 1 and behind the I/O port in BAR 0, and the FIFOs are where the chip keeps them: ring buffers in
a 32 KiB window of guest memory (MWBA, configuration offset 80h), counters included. Modelled: the
soft reset, the timer, the interrupts, the TE's I.430 states (F0-F8), and the D and B FIFOs in HDLC
and transparent mode. Not modelled: NT mode, the GCI/IOM2 bus, the AUX port, S/Q multiframes and
56 kbit/s.

On the PH-socket the card is a TE like the DBRI's: the exchange's NT state machine runs in QEMU
(ACT_REQ, DACT_REQ in; ACT_IND, DACT_IND out), D frames go without their CRC, and a B channel the
exchange activates carries its octets, 64 every 8 ms of virtual time.

The exchange runs every B channel transparent, data calls included, so a driver that opens a B
channel for HDLC (mISDN's `ISDN_P_B_HDLC`, which pppd uses) gets the chip's HDLC on the line bit by
bit (`wsh/0466`): flags between frames, a zero stuffed after five ones, the CRC the chip adds, the
least significant bit of each octet first. Frames from the line with a good CRC go into the receive
FIFO with CRC and STAT, as the chip puts them there; bad ones are dropped (trace
`hfc_s_pci_b_hdlc`). Two things the model does as Linux's `hfcpci` expects: a B transmit FIFO in
HDLC mode is read from one past Z2 up to the next entry's Z1 (the driver starts Z2 one behind Z1 and
writes only the next entry's Z1), and while the receive FIFO holds frames the driver has not read,
each tick raises the receive interrupt again (the driver reads only one frame per interrupt when
just one more is left, and a tick can end two frames).

### The VM

The same option as for the DBRI: on an x86_64 VM (`pc` or `q35`), `isdn0: line=<line>` adds the
chardev and the card at a fixed address behind the second PCI bridge (the guest sees it at 03:19.0
on `pc`):

```text
-chardev socket,id=isdn0,path=/var/lib/wsh-isdn/<line>-te.sock,server=off,reconnect-ms=2000 -device hfc-s-pci,id=isdn0-card,isdn=isdn0,bus=pci.2,addr=0x19
```

`model=hfc-s-pci` or `model=dbri` names the card; each architecture's default is its only one, and
the other is refused.

### Checking a guest

`x86/` has a guest that needs no disk: a busybox initramfs with the kernel's `mISDN_core` and
`hfcpci` modules, `isdn-te-test`, a small program on mISDN's sockets (mISDNuser is no longer
packaged), and pppd. `mkinitrd.sh` builds it from an Ubuntu 24.04 kernel's modules and Debian 13's
pppd, and `run-guest.sh` boots it with the card on a line. `isdn-te-test` opens layer 2 (TEI from
the network), then, with its arguments on the kernel command line (`isdntest=`, commas for spaces):

- `-c <number>`: a speech call; `-s` seconds of a pseudo-random A-law sequence on the B channel,
  looked for in what comes back (the echo peer, 2000).
- `-c <number> -D`: a data call, the B channel in HDLC; numbered 100-byte frames every 20 ms for
  `-s` seconds, which the echo peer sends back.
- `-c <number> -D -P <pppd options>`: pppd on the call (`+` for spaces in its options); the
  initramfs's `/etc/ppp/ip-up` pings the far end, fetches `pppurl=` (with `ppphost=` as the Host
  header), waits `ppphold=` seconds and ends the call.
- `-c <number> -D -f <file>`: the file in 80-byte frames, each answered with `ACK`, as SunISDN's
  `isdns` sends (`isdnfile=<octets>` makes a random `/tmp/f`).
- `-a [-w <s>]`: answer a call from the network: speech and data are echoed back, `-o <file>`
  keeps a data call's frames and answers each with `ACK` (as `isdnr`), `-P` runs pppd on it.

`isdntest2=` runs a second test at the same time, for calls on both B channels (`run-guest.sh`
passes more kernel arguments in `EXTRA`).

On the lab node, a VM that qemu-server starts with `isdn0: lab` and the test initramfs as
`-kernel`/`-initrd` in `args`, against the lab exchange (`lab3.sh start --jitter-data-target 0.1
--jitter-data-max 0.2`, Ubuntu 24.04's kernel 6.8.0), the same with KVM and with TCG (`kvm: 0`),
2026-12-25. A speech call to the echo peer:

```text
mISDN_hfcpci: found adapter CCD/Billion/Asuscom 2BD0 at 0000:03:19.0
HFC_PCI: resetting HFC ChipId(30)
ph_state_te: TE newstate 7
L2: TEI 82
L2: DL_ESTABLISH_CNF (0x5008) id 0x15200 after 126 ms
OK: layer 2 established
Q.931: CONNECT after 7 ms, B1
B1: sent 80000 octets, received 96000; the echo starts at octet 497 (62.1 ms); 2500 of 2500 blocks of 32 octets came back in order, with 0 slips (0 packets refused by the driver, 500 confirmed)
OK: the echo matched
```

The exchange's log has `layer 1 becomes active`, `layer 2 becomes active (tei = 82)`, `SETUP
INDICATION`, and `DISCONNECT`/`RELEASE-COMPLETE` when the test hangs up. 60 s of echo: 15000 of
15000 blocks with no slip under TCG, and one slip under KVM while the node was busy with other VMs.

A data call to the echo peer (`-c 2000 -D -s 30`), KVM and TCG alike:

```text
B1: PH_ACTIVATE_IND (HDLC)
DATA: sent 1250 frames, 1250 came back in order
B1: HDLC frames 1250 out (125000 octets), 1250 in (125000 octets), 0 dropped
OK: the data call
```

PPP into the retro net (`-c 2001 -D -P noauth+user+isdn+password+isdn+local+noipdefault`,
`pppurl=http://10.0.99.1/ ppphost=hive.com`), KVM (TCG: 167 ms):

```text
PAP authentication succeeded
local  IP address 10.0.99.200
remote IP address 10.0.99.1
5 packets transmitted, 5 packets received, 0% packet loss
round-trip min/avg/max = 156.420/159.882/172.984 ms
== GET http://10.0.99.1/ (Host: hive.com)
    <title>Home - VintageHive</title>
PPP: pppd exited, status 5
```

Calls from the exchange (`cc-call.py --to 1001`, the test answering with `-a`): a data call with
20,000 random bytes came back identical (79 frames each way); a speech call was echoed.

Calls between lines, with a SPARCstation 10 (Solaris 2.6, SunISDN 1.0.4) on line `a` (1001) and the
x86 guest on line `b` (1002), both TCG, the exchange as in "Calls between lines":

- PPP, both ways: the SS-10's `ispppd` path to 1002 (`ping -s isdn-b`) to the x86 guest's pppd
  (`-a -P noauth+local+192.0.2.12:192.0.2.11`), and the other way `-c 1001 -D -P ...`: 6 of 6
  and 5 of 5 pings, about 270 ms.
- A file, both ways: `isdns` to the x86 guest's `-o` (4000 bytes, `cksum` equal) and the x86
  guest's `-f` to `isdnr` (8000 bytes, `cksum` equal). Two longer runs from `isdns` (17,440 bytes)
  stopped after 62 and 151 frames: `isdns` timed out waiting for an `ACK`. The relays' logs show
  the missing frame leave one line and never reach the other (once a data frame, once an `ACK`),
  so it went missing in the exchange between the two endpoints, not in a card.

A call from the exchange while the test's own data call held B1 (`isdntest2=-c,2000,-D,-s,25
isdntest=-a`) was offered on B1 as well (`18 01 89` in both the CALL PROCEEDING and the SETUP);
the speech call's echo was garbage while the data call went on unharmed. With SunISDN the second
call got B2 (see "Calls to the guest"); not looked into yet.

When the guest comes up while the exchange is starting, the relay's TEI audit brings the line up and
then down again under the first attempt (`MPH_DEACTIVATE_IND`, `DL_RELEASE_IND`), so the test asks
again, as a dialer would.

**Slips.** The card sends a B channel from its FIFO at the line's 8000 octets a second, and a FIFO
that runs empty repeats its last octet, as the chip does. The first version of the test sent a
packet every 20 ms by its own clock, starting with an empty FIFO; the echo peer's recording of
what came from the card (`cc-echo.py --dump-dir`) had the repeated octets right at the start of the
call (+31 and +32 octets under TCG, +64 under KVM), and those were all the slips the test counted:
the way back through the exchange's jitter buffer added none. A longer run also had the driver
refuse packets (mISDN holds one beyond the one it is sending and refuses a third). The test now
keeps one packet queued in the driver and sends the next on each `PH_DATA_CNF`, so it runs at the
card's clock with about 50 ms in hand. A slip that remains comes from the guest or QEMU being held
up for longer than that.

### Not done yet

- Windows: a CAPI 2.0 driver of the time for an HFC-S PCI card (an OEM's, on Windows 98 or NT 4
  first), then the dialers, and PPP from Windows.
- B2 for a call from the exchange while B1 is busy (above), and two calls of the card's own at
  once.
- The frame lost between two lines' endpoints on long `isdns` transfers (above).

## Tests

The tools here have unit tests that need nothing but Python 3 (the relay's run on Linux only):

```sh
cd e2e/isdn && python3 -m unittest -v
```

`test_cc_call.py` plays the endpoint against the caller (the SETUP's IEs and offer, a file in frames
acknowledged as `isdnr` does, a bad FCS, `--echo`, a speech call, a rejected call, the guest hanging
up, PPP through a stand-in pppd and pppd exiting).

`test_phsock_relay.py` plays QEMU and the endpoint around a real relay (the audit, held messages,
a line that never comes up, `--no-tei-audit`, a reconnect, a VM gone during a call and back
again), `test_isdn_lines.py` checks the numbering plan and the configs, `test_cc_echo.py` plays the endpoint
against the echo peer (attach, a speech call echoed with the peer's SSRC, a wrong number, the 10 s
keepalive; HDLC and async PPP framing; a PPP call through a stand-in pppd and through a stand-in
modem, and a modem that answers `NO CARRIER`; MP headers in both sequence number formats, and two
calls with `--ppp-multilink` carrying fragments of one bundle) and `test_alaw_tone.py` checks the codec and the measurement. The DBRI side is in the
qtest `sun4m-dbri-isdn-test` (pve-qemu), the HFC-S PCI A's in `hfc-s-pci-test`.
