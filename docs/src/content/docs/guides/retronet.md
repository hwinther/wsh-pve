---
title: Retro net
description: An isolated network for retro guests with the web of 1999 and period services, served by one gateway container
---

The retro net is an isolated network segment for retro guests. One gateway container on it hands
out addresses, answers DNS, and gives the guests the web as it was in 1999 (from the Internet
Archive's Wayback Machine and from [ProtoWeb](https://protoweb.org/)) and the services of the time:
instant messaging, FTP, a telnet BBS, news. A guest needs no proxy settings if its browser sends a
`Host:` header. Guests with a modem on a serial port dial in and land in the same network (see
"Dial-up"). The guests reach neither the Proxmox VE node nor the LAN through the gateway.

The gateway needs none of the patched WSH packages. On a Proxmox VE node the optional package
`wsh-retronet` creates its container from the released template and connects VMs' serial ports to
its modem (see "On a Proxmox VE node"). The design and its decisions are in `RETRONET.md` in the
repository; the image and the template are built from `retronet/`.

:::caution
The gateway is tested in CI in containers: under Docker (`retronet/test.sh`), dial-up included (a
Linux client with `pppd`, and a small Linux guest in QEMU that dials on its serial port), and its
template in unprivileged LXC set up as Proxmox VE sets up a container (`retronet/test/ct-lxc.sh`).
The package `wsh-retronet` is tested in Debian 13 against stand-ins for `pct` and `qm`. The template
and the package have also run on a Proxmox VE node (see "On a Proxmox VE node"). Not run yet: a
container created from an OCI image, a macvlan network, and a real retro browser, messaging client
or Windows dialer. The sections that describe those are marked untested. The image with WRP is
tested the same way under Docker against a page server on a fake internet (`retronet/test-wrp.sh`).
:::

## What the gateway does

| Guest does | Gateway does |
| --- | --- |
| Asks for an address (DHCP) | Hands one out from `.100`–`.199` of its subnet, with itself as router and DNS server. Fixed leases in `/var/lib/retronet/dhcp-hosts` (dnsmasq `dhcp-host` syntax). |
| Looks up a name | Answers `hive.com` and the sign-on servers of period messaging clients with its own address; forwards everything else to the configured upstream DNS. A DNS server set by hand in the guest is answered by the gateway too. |
| Opens `http://` to any address | Redirects it to the archive proxy, which uses the `Host:` header to fetch the 1999 copy of the page through the gateway's archive cache. |
| Sets a proxy by hand | The same proxy at `gateway:1990` or `gateway:80`. |
| Connects to port 21, 23, 79, 119, 5190, 1863 or 5050 anywhere | Redirects it to the gateway's FTP server, telnet BBS, finger, news server or instant-messaging servers (OSCAR, MSNP, YMSG). |
| Anything else beyond the gateway, HTTPS included | Refuses it at once (TCP reset, ICMP unreachable). No packet from the segment is ever routed. |

The services come from [VintageHive](https://github.com/FoxCouncil/VintageHive), built from a pinned
commit. The portal is at `http://hive.com/`.

### Browsers

- **Browsers that send `Host:`** (Netscape Navigator 2 and later, Internet Explorer 3 and later,
  Opera, Lynx, most browsers from 1996 on): nothing to set. They connect to the site's real address,
  the gateway redirects the connection, the proxy reads the host name from the request.
- **Browsers that send no `Host:`** (early Mosaic, Cello, MacWeb and other browsers from before
  1996): set the HTTP proxy to the gateway's address, port 1990. Without it the gateway cannot know
  which site was meant: the connection is closed without a response, which these browsers show as
  "document contains no data" or a similar error.
- **HTTPS:** not available in this stage. A connection to port 443 is refused at once, so a browser
  fails quickly instead of hanging. Old browsers stay on `http://`; most 1999 pages are plain HTTP.
  VintageHive's HTTPS proxy ("DialNine") is off.
- **Today's web:** not reachable through the archive proxy. Requests go to the Wayback Machine for
  the configured year, or to ProtoWeb. VintageHive's features that use today's internet (news and
  weather on the portal, search, radio, its list of retro-friendly live sites such as 68k.news) answer
  with an error page. The gateway with WRP offers today's web as pictures instead (see "Today's web:
  WRP").

### Instant messaging

Accounts are VintageHive accounts: 3–8 letters or digits, a password of 3–8 characters. Create them
in the admin pages, from a client that registers in-band, or on the gateway:

```sh
docker exec <gateway> retronet-user add alice secret1
docker exec <gateway> retronet-user list
```

Clients find the server by their built-in sign-on host names, which resolve to the gateway, or by any
address on port 5190, 1863 or 5050. The test signs on two OSCAR sessions with the MD5 method and
passes a message between them; no messaging client software is shipped or downloaded by the tests.

### Admin pages

From a guest with the proxy set, `http://localhost/` through the proxy opens VintageHive's admin
pages (user `admin`). The password comes from `RETRONET_ADMIN_PASSWORD`, `admin_password_file` or,
if neither is given, is generated on the first start and kept in `/var/lib/retronet/admin-password`.
VintageHive's default password is refused. Settings that matter for isolation and the year are
written again on every start (see "Configuration"), so a change to them in the admin pages lasts
until the next restart.

## Today's web: WRP

[WRP](https://github.com/tenox7/wrp), the Web Rendering Proxy by Antoni Sawicki, opens a page in a
headless Chromium on the gateway and sends the guest a picture of it (GIF, PNG or JPEG) as a
clickable image map, or the page as simple HTML. Scripts, CSS and HTTPS run in Chromium; the guest
needs nothing newer than `ISMAP` and forms (Mosaic 2.0 and later, by WRP's README).
It is the live counterpart of the archive proxy: `year`, `archive_mode` and ProtoWeb do not apply to
it.

WRP and Chromium add about 590 MB to the image (381 MB without, 968 MB with; the template is 292 MB
instead of 116 MB, 936 MB unpacked, which fits the default 2 GiB root disk), so they are in a
variant of their own: the image's `<version>-wrp` tag (the Dockerfile's stage `gateway-wrp`) and the
template `retronet-gateway-wrp_<version>_amd64.tar.zst`. In that variant WRP is still off until
`wrp = yes`. Give the container 2048 MiB instead of 1024: under Docker the gateway used 581 MiB with
WRP off, 727 MiB with WRP on and idle, and 918 MiB after eight pages (Hacker News, Wikipedia, BBC
News, GitHub); in a Proxmox VE container with 2048 MiB, 720–770 MiB were in use after a few pages.

| Guest does | Gateway does |
| --- | --- |
| Opens `http://wrp.retro.lan:8080/` (the link "Today's web (WRP)" on the `hive.com` portal) | WRP's own page: a URL or search box, **Go**, and the page as a picture. A click on the picture is a click in Chromium. |
| Sets the HTTP proxy to `gateway:8080` instead of `gateway:1990` | Every `http://` address comes back as a picture of the page, a click follows its links. `https://` pages: type `http://` and WRP upgrades them. |
| Anything else | As without WRP: port 80 to any address is the archive proxy, for the web of `year`. |

The port is `wrp_port` and the name `wrp_name` (in the gateway's domain). WRP's page works with no
proxy set (the default of DHCP and dial-up guests) and for browsers without `Host:`. A guest whose
browser uses the archive proxy (`gateway:1990`) cannot reach WRP's page through it: add
`wrp.retro.lan` to the browser's "No proxy for" list (Netscape 3 and later, Internet Explorer 3 and
later), or switch the proxy to `gateway:8080`, which gives today's web for every address. Choosing
the proxy chooses the web: `gateway:1990` for the archived year, `gateway:8080` for today's.

In the guest:

- **Netscape Navigator 3 or 4, Windows 9x or a Sun:** *Options → Network Preferences → Proxies*
  (3) or *Edit → Preferences → Advanced → Proxies* (4), *Manual proxy configuration*: *HTTP Proxy*
  the gateway's address, port `8080` for today's web. Or no proxy and `http://wrp.retro.lan:8080/`
  as the home page.
- **Internet Explorer 3 to 5:** *View → Options → Connection* (3), *View → Internet Options →
  Connection* (4) or *Tools → Internet Options → Connections* (5, *LAN Settings*, or *Settings* of a
  Dial-Up Networking connection): *Access the Internet using a proxy server*, address and port as
  above.
- **Mosaic and other browsers without `Host:`:** open `http://<gateway address>:8080/` (or the
  name), type the address in the box. ISMAP has worked since Mosaic 0.6; the box needs forms.
- **Dial-up:** the same, over PPP. The pictures at the default 1152×600 in 216 colours were 16 kB
  (example.com) to 43 kB (a Wikipedia article): up to 4 s at 115200 bit/s, 15 s at 28800. Make the
  picture smaller in WRP's form (**W**, **H**, **C**: e.g. 640×400 in 16 colours) or for everyone
  with `wrp_geometry`; simple HTML mode (**M** `html`) is smaller still.

WRP's own buttons: **Bk** back (not the browser's Back), **St** a new picture without reloading,
**Re** reload, **Up**/**Dn** scroll, **K** types text into the page (search boxes, logins), with
**Bs** and **Rt** for backspace and enter.

Things to know:

- **One browser for every guest.** WRP drives one Chromium; all guests share its page, history,
  cookies and logins, and two guests at once take turns. Do not log in to accounts of your own
  through it on a shared retro net.
- **Any guest can stop it.** WRP's page has a *Shutdown* link; the gateway's supervisor starts WRP
  again after 3 s, with an empty browser.
- **Sites that refuse headless browsers** (bot checks, Cloudflare) may show their check page.
- **Downloads** go to the guest as files: WRP relays what Chromium downloads.
- **No update checks.** WRP's check for a newer release and its Archaic downloads (both to GitHub)
  are switched off; the program is the image's pinned commit.

Settings: `wrp`, `wrp_port`, `wrp_name`, `wrp_geometry`, `wrp_image`, `wrp_mode` (see
"Configuration"). With Docker:

```sh
docker run ... -e RETRONET_WRP=yes ghcr.io/hwinther/wsh-pve/retronet-gateway:<version>-wrp
```

On a Proxmox VE node, create the gateway from the `-wrp` template with `--memory 2048` (a gateway
made from the plain template moves to the `-wrp` template as to a newer one, with its state volume,
and `pct set <ctid> --memory 2048`), turn on nesting so that Chromium gets its sandbox (`pct set <ctid> --features nesting=1`;
without it Chromium runs with `--no-sandbox`), then add `wrp = yes` to
`/var/lib/retronet/retronet.conf` in the container and restart it:

```sh
wsh-retronet create <ctid> --template local:vztmpl/retronet-gateway-wrp_<version>_amd64.tar.zst \
  --bridge <retro bridge> --address 10.0.99.1/24 --memory 2048 ...
pct set <ctid> --features nesting=1
pct mount <ctid>
echo 'wrp = yes' >> /var/lib/lxc/<ctid>/rootfs/var/lib/retronet/retronet.conf
pct unmount <ctid>
pct start <ctid>
```

:::note[Tested on a node]
2026-12-25, a Proxmox VE 9.3 node with `wsh-retronet` 0.6: a throwaway container from a `-wrp`
template built from the branch, made by `wsh-retronet create --memory 2048`, `wrp = yes` added as
above. An HTTP/1.0 client in the container (on the gateway's retro address) got WRP's form page
without `Host:`, and through WRP as its proxy example.com, Hacker News, a Wikipedia article and BBC
News as GIF image maps (16–43 kB, 0.7–1.9 s for a page); `file:///etc/passwd` got 403. Without
nesting Chromium ran with `--no-sandbox`; with `nesting=1` with its sandbox. Not tried yet: a retro
browser in a VM guest, and a dial-up guest.
:::

## Archive cache

Every Wayback Machine lookup VintageHive makes goes to the gateway's archive cache, a small service
on the gateway's loopback (`retronet/services/archive-cache/`). It answers from a store on the state
volume, `/var/lib/retronet/archive-cache`, and only on a miss asks web.archive.org, then keeps the
answer. A page that was visited once, or warmed beforehand, never goes to archive.org again.

VintageHive caches as well (in `vfs/data/cache.db`: the chosen capture per URL and year, and the
rewritten pages for a year), but it cannot replay without archive.org, its entries are tied to its
own rewriting, and images are not kept when it uses an archive endpoint like this one. The archive
cache keeps what archive.org sent, unchanged, so it survives VintageHive upgrades and can be moved
between gateways.

| Mode (`archive_mode`) | Behaviour |
| --- | --- |
| `online` (default) | Answers from the store; a miss is fetched from `archive_upstream`, stored and served. Misses are fetched one at a time, at most one every `archive_min_interval` seconds (5), with a descriptive User-Agent. A 429 or 503 with `Retry-After` is waited out (up to 15 s) and retried once. When archive.org refuses connections (here it did after about 15 requests, whether 1 or 5 s apart, and let go within a few minutes), the cache stops asking for a minute, doubling up to an hour, and answers "unreachable" meanwhile; `retronet-warm` waits that out. |
| `offline` | Replays the store only. Anything not stored is "not archived" for the guest; nothing leaves the gateway. |

"Not archived" answers are stored too. Online they are asked again after 30 days. Above
`archive_max_mb` (4096) the least recently used entries are removed.

The store is plain files you can look into:

```text
/var/lib/retronet/archive-cache/v1/cdx/<host>/<hash>.json   the lookup (URL, year) and when it was made
/var/lib/retronet/archive-cache/v1/cdx/<host>/<hash>.body   archive.org's answer
/var/lib/retronet/archive-cache/v1/web/<host>/<hash>.json   the capture asked for, its type and status
/var/lib/retronet/archive-cache/v1/web/<host>/<hash>.body   the capture exactly as archive.org sent it
```

Lookups are kept per year (the year is part of the lookup), and a capture by its timestamp, so a
later network with another year shares the captures and has its own lookups.

### Warming up and moving a store

```sh
docker exec <gateway> retronet-warm --requisites                  # the sites VintageHive features
docker exec <gateway> retronet-warm --requisites http://www.netscape.com/ http://www.geocities.com/
docker exec <gateway> retronet-warm -f /path/in/container/urls.txt
docker exec <gateway> retronet-archive stats --server             # entries, size, hits, misses
docker exec <gateway> retronet-archive export - > archive.tgz     # the whole store
docker exec -i <gateway> retronet-archive import - < archive.tgz  # into another gateway
docker exec <gateway> retronet-archive purge --yes
```

`retronet-warm` asks for each URL what a guest's browser would cause: the lookup for the configured
year, the capture VintageHive would pick (the largest of the year), and with `--requisites` the
page's images and frames (up to `--max-requisites`, 20). It prints one line per URL (archived, not
archived, or error) and a summary, which is the coverage report. Without URLs it warms
`/etc/retronet/services.d/archive-cache/default-urls.txt`: the portal's link list and the sites in
VintageHive's live-site list, made from VintageHive's source by `make-default-urls.py`. At the
default pace a page with three images takes about 25 s, and archive.org's refusals add pauses; let
a long list run overnight.

:::caution[What is redistributed]
A warmed store is a collection of third-party web pages as archived by the Internet Archive. It
stays on your gateway's volume. Export and import are for moving it between your own gateways. The
image and the repository carry no archived pages: only the tool, the list of URLs, and a small
synthetic dataset with made-up pages that the tests replay (`retronet/test/dataset`).
:::

## Dial-up

A guest with a modem on its serial port dials the gateway and lands in the same network as the NIC
guests: an address in the retro subnet, the gateway as its DNS server, the same redirects and the
same refusals. The modem is [atduck](https://github.com/nandhp/atduck), a Hayes modem emulator, in
the gateway, and every call gets its own `pppd` there, without slirp or NAT: the gateway sees each
dial-up guest's own address. Off by default; `modem = yes` (or `RETRONET_MODEM=yes`) turns it on.

Every connection to the modem is a modem of its own: it answers `AT` commands, and `ATDT<number>`
places a call.

| Number | What | Login |
| --- | --- | --- |
| 5555 (`modem_number`) | PPP into the retro net | Any user name and password (PAP). Period dialers work without setup. |
| 5557 (`modem_pap_number`) | PPP into the retro net | PAP, a user of the logins (below) |
| 5559 (`modem_mschap_number`) | PPP into the retro net | MS-CHAPv2, a user of the logins |
| 5560 (`modem_mppe_number`) | PPP into the retro net, encrypted | MS-CHAPv2 and 128-bit MPPE, a user of the logins. The dialer must ask for encryption (Windows: "Require data encryption"; Linux `pppd`: `require-mppe-128`), or the call ends. |
| 5552 (`modem_bbs_number`) | The gateway's telnet BBS (VintageHive) | |
| `modem_telnet` | Telnet to a fixed host and port, e.g. `5553=bbs.example.org:23` | |
| `modem_lines` | A dial-in machine on the retro net (an ISP guest), e.g. `5570`: rings its first idle line (see "Answering lines: a dial-in ISP") | The ISP's own |

Any other number gets `NO DIALTONE`: there is no shell number, no telnet to a host of the caller's
choice and no dial-out, unlike atduck's own dial plan. An empty key switches its number off.

A PPP call gets the first free address of `modem_range` (default `.200`–`.219` of the gateway's
subnet, outside the DHCP pool), with the gateway as its peer and DNS server. The address is free
again the moment the call ends: the guest hangs up, the line goes away (the relay or the VM stops),
or `modem_idle` (3600 s) passes without traffic. A call when every address is taken gets `CONNECT`
and then `NO CARRIER`. `pppd` publishes each address on the retro segment (proxy ARP).

Dial-up and NIC guests reach each other, and so do two calls (`guest_forwarding = yes`, the
default): the gateway forwards between the segment and the calls for the retro subnet only, so
games, NetMeeting or file sharing work between a dial-up guest and a NIC guest. Nothing is forwarded
to or from the uplink, and the egress filter is the same. With `guest_forwarding = no` a call reaches
the gateway only.

### Logins and fixed addresses

5557, 5559 and 5560 take the same logins, from two places: the file named by `modem_pap_secrets`,
and the gateway's own list on the state volume, kept with `retronet-dialup` in the gateway (changes
apply at once; no restart). A login is `user password [address]`; with an address the guest always
gets that address, on any of the three numbers, so settings per guest address (in VintageHive, or a
game server's) follow the VM.

```sh
retronet-dialup add alice --address 10.0.99.60   # prints the password it made
retronet-dialup add bob --password secret12      # an address from modem_range per call
retronet-dialup list
retronet-dialup del bob
```

An address must be in the retro subnet, not the gateway's, outside the DHCP pool and `modem_range`,
and not taken by another login; a user name is taken once across both places. A login with an
address dials once at a time: a second call with it is hung up. Every call, with or without a fixed
address, takes one of `modem_range`'s slots, so the range bounds the number of calls.

On a node, `wsh-retronet line <vmid> --address 10.0.99.60` (or `--login` for a pool address, with
`--user`, default `vm<vmid>`, and `--password`) makes the login for the VM in the gateway and prints
what to dial; `unline` removes it.

### How a line reaches the modem

| Machine | Way in |
| --- | --- |
| A VM on the node that runs the gateway | The VM's serial socket, relayed on the node into the modem's UNIX socket, `/run/wsh-retro/modem/modem.sock`. The directory is shared with the gateway (a bind mount); `/var/run/qemu-server` itself never is, because it also holds every VM's QMP socket. |
| A VM on another node | The same relay, to the modem's TCP port (`modem_tcp`) instead. |
| Another container on the node (an ISDN exchange) | A socket in a directory the container mounts, relayed on the node into the modem's socket: `wsh-retronet line <ctid>` (see "The relay on the node"). |
| A real PC, or an emulator elsewhere | A serial-to-TCP adapter in "TCP client" mode, `socat` on a small computer with a USB serial adapter (`socat /dev/ttyUSB0,raw,echo=0,b115200 TCP:192.0.2.10:2323`), or an emulator's serial port over TCP (DOSBox: `serial1=nullmodem server:192.0.2.10 port:2323 transparent:1`, not tried). ser2net, in its usual set-up, listens instead of connecting, so it does not fit as it is. |

So one gateway can serve the whole cluster for dial-up: the TCP relay works from any node. A gateway
per node needs no TCP listener.

### The relay on the node

:::note[Tested on a node]
Ran on a Proxmox VE 9.3 node on 2026-12-18 (see "On a Proxmox VE node"): `line` gave a VM
`serial0: socket` and started the relay, which connected both sockets; after `qm stop` the unit
kept retrying, and after `qm start` it connected again; `unline` removed it. The same day a
Windows 98 SE VM dialled 5555 with Dial-Up Networking through `line` and browsed the archived web
(see "In the guest"); before that, the dial-up was tested on the node with `pppd` connected straight
to the modem's socket.
:::

With the package `wsh-retronet` (see "On a Proxmox VE node"):

```sh
wsh-retronet line 102                            # serial0: socket,modemctl=1 if unset, and the relay
wsh-retronet line 103 --serial serial1           # VM 103's console is serial0
wsh-retronet line 104 --tcp 192.0.2.10:2323      # a gateway on another node (its modem_tcp)
wsh-retronet line 105 --no-modemctl              # a plain serial0: socket
wsh-retronet line 106 --address 10.0.99.60       # and a login with that address (5557, 5559, 5560)
wsh-retronet line 940 --dir /var/lib/wsh-isdn    # container 940: its own socket to the modem
wsh-retronet unline 102
```

For a container, `line` runs `wsh-retronet-ctline@<ctid>`: a `socat` that listens on
`retro-modem.sock` in a directory the container mounts and connects each caller to the modem.
`--dir` names a mount point the container already has (its node side); without it `line` creates
`/var/lib/wsh-retro/ct-<ctid>` and mounts it at `/var/lib/wsh-retro` (the container sees it at its
next start). The socket belongs to the container's root, mode 0600, and lives outside `/run` in the
container, where systemd would mount over it. This rather than `modem_tcp` with an allow list: no
listener on the LAN, no trust in an address on a segment where guests choose their own, and the
same file permissions as a VM's line.

`line` gives the VM `serial0: socket,modemctl=1` when the port is unset or a plain `socket` (the VM
sees it at its next start; COM1 of VM 102 becomes `/var/run/qemu-server/102.serial0`) and enables
`wsh-retronet-modem@102`. `modemctl=1` needs the WSH `qemu-server` and `pve-qemu-kvm`; with stock
ones `line` sets a plain `socket` and says so. The unit runs
`/usr/lib/wsh-retronet/modem-relay /var/run/qemu-server/102.serial0 UNIX-CONNECT:/run/wsh-retro/modem/modem.sock`,
which connects to the VM's port, waits for the guest's first byte and only then calls the modem; the
unit restarts it every 5 s when it fails (the gateway restarted). For a gateway on
another node, or another serial port, put `MODEM=TCP:<gateway>:<port>` or `SERIAL=serial1` in
`/etc/wsh-retro/modem-102.env` (`line` writes it for `--serial` and `--tcp`). While the relay holds the serial socket, `qm terminal` cannot use
that port; if the VM uses `vga: serial0`, give the modem `serial1: socket`.

The gateway needs the directory: for a container, a mount point from the node (`wsh-retronet
modem <ctid>`, or by hand as in "As a Proxmox VE container from the OCI image"); under Docker, `-v /run/wsh-retro/modem:/run/wsh-retro/modem`. The
gateway sets the directory's group to its modem user and mode 0770; the node's root connects
anyway.

### The TCP listener

`modem_tcp = 2323` (or `address:port`) opens atduck's TCP listener. The filter accepts it only from
the addresses in `modem_tcp_allow`, which is required, and never from the retro segment or over PPP.
The line is plain TCP, as a serial cable would be: no login and no encryption. Keep it on a network
you trust, and list single addresses rather than whole subnets.

### In the guest

The settings in [Dial-up modem, "In the guest"](/guides/dialup/#in-the-guest) apply: a standard modem on
the COM port, number 5555, PPP, the address and the DNS server from the server. Any user name and
password work on 5555. The guest needs no proxy; its browser is redirected like a NIC guest's.

What differs from the node recipe there: no slirp, so nothing on the node's 127.0.0.1 is reachable;
there is one address per call, so settings per guest address in VintageHive follow the call, not the
VM; and when the guest's PPP ends the call, the modem hangs up by itself (the hang-up script with
`+++` and `ATH0` still does no harm).

Tested on 2026-12-18 with Windows 98 SE on a Proxmox VE node: Windows' own modem detection found a
"Standard Modem" on COM1, and a Dial-Up Networking connection to 5555 with every setting left at its
default connected in under 10 s (PPP at 115,200 bps, PAP, TCP/IP, an address from `modem_range`).
Internet Explorer showed the archived Netscape Netcenter, and Disconnect ended the call on the
gateway within about 2 s; the next call connected again. HyperTerminal on 5552 reached the BBS.

:::caution[Hanging up a terminal call]
A terminal program hangs up by dropping DTR. With `serial0: socket,modemctl=1` (the WSH
`qemu-server` and `pve-qemu-kvm`, which `line` uses when they are installed) QEMU closes the relay's
connection when DTR drops, and the modem ends the call; the next call starts in command mode. This was
tested with a Linux guest in QEMU that dials the BBS, closes the port and gets `OK` on the next open;
HyperTerminal's **Disconnect** has not been tried yet.

With a plain `socket` the modem control lines do not cross: after **Disconnect** on a 5552 or
`modem_telnet` call the modem stays connected to the BBS, and the next call fails (Windows error 630,
"modem not responding"). Type `+++`, wait a second, then `ATH` before disconnecting, or restart the
VM's relay on the node (`systemctl restart wsh-retronet-modem@<vmid>`). PPP calls are not affected
either way: the modem hangs up when PPP ends. The BBS also shows nothing until the first Enter.

The other way round, the modem's carrier, needs `carrier=1` as well (`line` sets it when
`qemu-server` knows it; the VM sees it at its next start): DCD is then on only during a call, and
when the far end ends it the modem says `NO CARRIER` and DCD drops, so the terminal program shows
the call as ended. Without it DCD stays on while the relay is connected. With the carrier, a program
that opens the port without "local" mode waits for a call's carrier, as with a real modem; the
tiny Linux guest's pppd (its default `modem`) and terminal calls were tested, Windows not yet.
:::

### Answering lines: a dial-in ISP

Stage 5 of the retro net (RETRONET.md, "The ISP era") puts a period ISP on the retro net: a guest
with modems on its serial ports that callers dial, as a small ISP of the late 1990s answered its
modem bank. Each of its ports is one more modem of the gateway, on an answering line: a call to the
line's number rings the first port not in a call (`RING` in the ISP guest), and both sides get
`CONNECT` when the guest answers with `ATA`. `BUSY` when every port is in a call, or when the ISP is
not running.

1. On the gateway, name the number: `modem_lines = 5570` (several numbers separated by spaces), then
   restart the gateway. It listens on `line-5570.sock` in the modem's directory.
2. On the node, make the ISP VM's ports the line's modems (the gateway on the same node):

   ```sh
   wsh-retronet answer 120 5570 --serial serial0,serial1
   ```

   Each port gets `socket,modemctl=1,carrier=1` (with the WSH `qemu-server`; `--no-carrier`
   leaves out `carrier=1`) and a relay,
   `wsh-retronet-answer@120.serial0` and `@120.serial1`; the VM sees new ports at its next start.
   `wsh-retronet unanswer 120` removes the relays.
3. In the ISP guest: a getty that answers a modem on each port (mgetty with `rings 1`, or a getty
   with an answer chat), with `login:` for shell accounts and PPP for dial-up (mgetty's AutoPPP, or
   a PPP login shell), an address pool from the retro subnet published with proxy ARP, and the
   gateway as the default route. The ISP's callers then reach the 1999 web through the gateway like
   any guest, and the ISP's own services directly.

A caller dials the number like any other: `ATDT5570`, then a terminal login or PPP with the ISP's
own account.

For a FreeBSD 4.x ISP, use `serial0` and `serial1` (COM1 and COM2, `sio0` and `sio1` in the GENERIC
kernel) with a VGA console: QEMU's PCI serial cards are unknown to period FreeBSD, and COM3/COM4
share their IRQs with COM1/COM2 in QEMU. The modem's DCD and RI reach the ISP's ports with `carrier=1`
(DCD on at `CONNECT`, off at `NO CARRIER`; RI with each `RING`); use the call-out devices (`cuaa0`,
`cuaa1`), which do not wait for DCD when the getty opens them. Without `carrier=1` the ISP's
getty reads `RING` and `CONNECT` as text, and a caller's hang-up reaches it as `NO CARRIER` (and PPP's LCP echo).

Tested in the hermetic test (`retronet/test.sh`) with a stand-in ISP (Debian's mgetty and pppd,
two lines): a terminal login to a shell account, PPP with the ISP's PAP login, its home page and the
archived web through it, two calls at once, `BUSY` for a third. The FreeBSD ISP
below passed the same checks as a VM on a node.

**A ready-made ISP.** With the FreeBSD 4.11 media in the media storage, the lab tool installs the ISP
([Lab install targets](/guides/lab-install/)):

```sh
wsh-lab install freebsd411-isp --vmid 120 --bridge vmbr99 --check \
  --ip 10.0.99.70 --gateway 10.0.99.1      # default: 192.168.99.70 and 192.168.99.1
wsh-retronet answer 120 5570 --serial serial0,serial1
```

It has two lines, a shell and PPP for its users (`alice` / `alice-isp`, `bob` / `bob-isp`), mail (SMTP
and POP3), home pages at `http://www.retro-isp.lan/~alice/` with FTP to publish them, news, its own
name server, a web proxy (`proxy.retro-isp.lan:3128`) and chat (`irc.retro-isp.lan`). Its callers get the two
addresses after its own. Everything is in `/etc/isp.conf`; after a change run `isp-setup config` and
restart it. The passwords are public defaults: for an isolated retro net only. It was
installed and called on a Proxmox VE node, by a Linux caller in a container; a VM or a period dialer has
not called it yet.

## Requirements of every form

- **Layer 2 next to the guests.** DHCP and the redirects only work when the gateway sits on the
  guests' segment itself. The retro bridge or VNet must have no address on the node: an address
  there would let guests reach the node directly, past the gateway.
- **Two interfaces:** one on the retro segment with the gateway's address, one uplink. The interface
  that has `RETRONET_ADDRESS` is the retro side; every other interface is uplink.
- **`NET_ADMIN`** for nftables and dnsmasq's DHCP.
- **For the modem only: the device `/dev/ppp`** (and `NET_ADMIN`, which `pppd` needs too). The host
  must have the device node and the modules `ppp_generic` and `ppp_async`; the kernel often loads
  them on demand, but load them on the host to be sure (`modprobe ppp_generic ppp_async`). Without
  `modem = yes` the device is not used, and `modem = yes` without it stops the container at start.
- **State** in one directory, `/var/lib/retronet` (leases, the archive cache, VintageHive's databases
  and hosted files, the generated admin password). Make it a volume or a mount point.
- **Configuration** by environment variables or one mounted file, `/etc/retronet/retronet.conf`.
- **amd64 only.**

## Configuration

Keys in `/etc/retronet/retronet.conf` (mount your own copy) or as environment variables
`RETRONET_<KEY>`; the environment wins.

| Key | Default | Meaning |
| --- | --- | --- |
| `address` | (required) | The gateway's address and prefix on the retro segment, e.g. `10.0.99.1/24` |
| `year` | `1999` | The Wayback Machine year for the whole network (1997–2021) |
| `upstream_dns` | from `/etc/resolv.conf` | DNS servers to forward to. Set it under Docker: Docker's `127.0.0.11` cannot pass the egress filter. |
| `uplink_gateway` | | The uplink's default gateway, if the runtime did not set one. A default route through the retro side is always removed. |
| `retro_interface` | | Adds `address` to this interface if no interface has it yet (a container with `ip=manual`) |
| `dhcp_range`, `dhcp_lease`, `domain` | `.100`–`.199`, `12h`, `retro.lan` | DHCP pool, lease time, local domain |
| `archive_mode` | `online` | `online` (store, fetch misses) or `offline` (replay the store only) |
| `archive_upstream` | `https://web.archive.org` | Where misses are fetched; a VintageHive archive worker speaks the same protocol |
| `archive_min_interval` | `5` | Seconds between two upstream requests |
| `archive_max_mb` | `4096` | Store size; least recently used entries go first above it (0: no limit) |
| `protoweb` | `yes` | ProtoWeb ahead of the Wayback Machine |
| `admin_password`, `admin_password_file` | generated | VintageHive's admin password (at least 8 characters) |
| `modem` | `no` | The modem for dial-up guests (see "Dial-up") |
| `modem_range` | `.200`–`.219` | Addresses for PPP calls (first,last), in the retro subnet, outside the DHCP pool |
| `modem_number` | `5555` | PPP with any user name and password |
| `modem_pap_number`, `modem_mschap_number`, `modem_mppe_number` | `5557`, `5559`, `5560` | PPP with a login: PAP, MS-CHAPv2, MS-CHAPv2 with MPPE |
| `modem_pap_secrets` | none | A file of logins, `user password [address]` per line, beside the gateway's own list (`retronet-dialup`) |
| `guest_forwarding` | `yes` | Dial-up and NIC guests reach each other (forwarding within the retro subnet only) |
| `modem_bbs_number` | `5552` | The gateway's telnet BBS |
| `modem_telnet` | | More telnet numbers to fixed hosts, `number=host:port`; a name is resolved once, at start |
| `modem_tcp`, `modem_tcp_allow` | off | A TCP listener, `[address:]port`, and the addresses or prefixes allowed to connect |
| `modem_lines` | none | Answering lines: numbers that ring a dial-in machine's modems (`line-<number>.sock` in the modem's directory) |
| `modem_idle` | `3600` | Seconds without traffic before a call is hung up (0: never) |
| `wrp` | `no` | WRP, today's web as pictures (see "Today's web: WRP"); only in the image with WRP |
| `wrp_port`, `wrp_name` | `8080`, `wrp` | WRP's port on the gateway, and its name in the gateway's domain |
| `wrp_geometry` | `1152x600x216` | The picture: width, height, colours (2, 16, 64, 216, 256; GIF only) |
| `wrp_image`, `wrp_mode` | `gip`, `ismap` | Image type (`gip`, a fast GIF; `gif`, `png`, `jpg`) and mode (`ismap` a picture, `html` simple HTML) |

Written into VintageHive on every start: its address, the admin password, the year, the archive
settings, the ports, and these services off: SOCKS, the HTTPS proxy, VintageHive's own DNS server,
the gopher relay, radio (MMS, PNA), mail (SMTP, POP3, IMAP), IRC, printing, NetMeeting and the
file-transfer relay. Written once, then up to the owner: the portal, FTP, telnet, OSCAR, MSNP, YMSG,
news and finger (on).

## On a Docker host

The container must be on the retro segment at layer 2, so the Docker host needs an interface on the
retro VLAN or VNet (a VLAN sub-interface of its NIC, for example), and the gateway uses macvlan (or
ipvlan in L2 mode) on it. A Docker bridge network is not enough: it only reaches other containers on
the same host. This also works with a remote Docker host (`DOCKER_HOST`), as long as that host has
the retro VLAN.

:::note[Tested by hand]
The compose file below was run on a Docker host (Docker 27.5) with a dummy interface as the VLAN's
parent, by `retronet/test/macvlan.sh`, which also checks it: Docker made the VLAN interface; a
client container on the same macvlan network got a lease, DNS, the gateway's pages and the
archived web; it could not reach the internet or the Docker host; and the Docker host could not
reach the gateway on the segment. CI tests Docker bridge networks only.
:::

```yaml
# retro VLAN 99 on the Docker host's eth0; the uplink is an ordinary bridge network with NAT
services:
  gateway:
    image: ghcr.io/hwinther/wsh-pve/retronet-gateway:latest
    cap_add: [NET_ADMIN]
    restart: unless-stopped
    environment:
      RETRONET_ADDRESS: 10.0.99.1/24
      RETRONET_UPSTREAM_DNS: 9.9.9.9 149.112.112.112
      RETRONET_ADMIN_PASSWORD_FILE: /run/secrets/retronet_admin_password
      RETRONET_UPLINK_GATEWAY: 172.31.99.1   # the uplink's gateway (below)
    secrets: [retronet_admin_password]
    networks:
      retro:
        ipv4_address: 10.0.99.1
      uplink: {}
    volumes:
      - state:/var/lib/retronet
networks:
  retro:
    driver: macvlan
    driver_opts:
      parent: eth0.99           # created by the macvlan driver if it does not exist
    ipam:
      config:
        - subnet: 10.0.99.0/24
          ip_range: 10.0.99.240/29   # Docker's own allocations, outside the DHCP pool
          gateway: 10.0.99.254       # required by Docker; nothing on the segment should use it
  uplink:
    ipam:
      config:
        - subnet: 172.31.99.0/24     # any free subnet; its gateway is RETRONET_UPLINK_GATEWAY
          gateway: 172.31.99.1
secrets:
  retronet_admin_password:
    file: ./admin-password
volumes:
  state:
```

Notes: with macvlan the Docker host itself cannot talk to the gateway's retro address (a macvlan
property), which is what you want here. Docker gives a container one default route, and with these
two networks it picked the retro one (Docker 27.5); the gateway removes a default route through the
retro side at start, so without `RETRONET_UPLINK_GATEWAY` it had none, and the archived web failed
while everything on the segment worked. Hence the uplink's fixed subnet and gateway above (Docker
28 and later can also prefer the uplink with `gw_priority`). For dial-up add `devices: [/dev/ppp]`
and `RETRONET_MODEM: "yes"` (the host needs `modprobe ppp_generic`); callers then reach the modem
through `RETRONET_MODEM_TCP` or the modem's socket in a volume, as `retronet/compose.test.yml`
does (the modem was not tried with macvlan).

## On a Proxmox VE node

:::note[Tested on a node]
First run on 2026-12-18 on a Proxmox VE 9.3 node (pve-manager 9.3.1+wsh6, qemu-server
9.2.24+wsh10, pve-qemu-kvm 11.1.3-4+wsh55) with `wsh-retronet` 0.1+gcee7ce9 and the template
`retronet-gateway_0.8-gcee7ce9` (its checksum matched the release notes), following this section:

- `wsh-retronet create ... --storage local --modem --start` made and started the gateway (that node
  has no `local-lvm`; a directory storage gives raw volumes, which is fine).
- The modem: `AT`, then `ATDT5552` gave `CONNECT 115200` and VintageHive's telnet BBS. PPP on 5555
  with `pppd` on the node, through `socat` to `/run/wsh-retro/modem/modem.sock`, got an address from
  the pool with the gateway as peer and DNS server, and HTTP through the gateway served the archived
  Netscape Netcenter. On hang-up the gateway's `pppd` ended and the address was free again.
- A NIC guest (an Alpine container on the retro bridge, DHCP) got a lease, DNS and the archived web
  through VintageHive; a direct address (1.1.1.1) and HTTPS were refused, as designed.
- `line`, `unline` and `status` on a VM (see "The relay on the node").
- The retro bridge as a Linux bridge and as an Open vSwitch bridge (see below).

- A Windows 98 SE VM: Dial-Up Networking on 5555 through `line`, and by NIC (`rtl8139`) on an
  Open vSwitch retro bridge with DHCP (see "In the guest").

Run on 2026-12-23 with `wsh-retronet` from the branch and a template and OCI image built from it:
a VM with `line --address` dialled 5555, 5557, 5559 and 5560 (a Linux guest; MPPE 128-bit) and got
its fixed address; a NIC guest and a call reached each other; a newer template ran on an older
container's state volume; `bridge` let a container guest's DHCP pass Docker's `FORWARD` drop and the
rule came back after Docker restarted; a container line worked from inside an ISDN exchange's
container (and on 2026-12-25 carried an ISDN guest's PPP call through the exchange); FreeDOS by NIC (Crynwr `PCNTPK` on `pcnet`, mTCP) got a lease and fetched pages.

Not tested yet: Windows 95, NT 4 or XP guests, and Windows dialers on 5557, 5559 and 5560.
:::

The package `wsh-retronet` (from the wsh-pve apt repository; it works with stock `pve-container`
and `qemu-server`) is the node's side: the command `wsh-retronet`, the relay unit, and the PPP
modules at boot. The gateway itself comes as a container template, a release of the repository
(`retronet-gateway-<version>`, the file `retronet-gateway_<version>_amd64.tar.zst`); the release
notes have the download and its checksum.

The retro bridge is a bridge with no ports and no address on the node (or a VLAN or an SDN VNet),
in `/etc/network/interfaces`, applied with `ifreload -a`. Either kind of bridge works; both were
tested. A Linux bridge:

```
auto vmbr99
iface vmbr99 inet manual
	bridge-ports none
	bridge-stp off
	bridge-fd 0
```

Or an Open vSwitch bridge (`apt install openvswitch-switch` first):

```
auto vmbr99
iface vmbr99 inet manual
	ovs_type OVSBridge
```

On a node with Docker, a Linux bridge needs one more rule, which `create` adds as a unit: see
"Known issue: Docker on the node drops traffic on a Linux bridge" below. An Open vSwitch bridge is
not affected.

Then:

```sh
apt install wsh-retronet
cd /var/lib/vz/template/cache                    # the template directory of storage "local"
curl -fLO https://github.com/hwinther/wsh-pve/releases/download/retronet-gateway-<version>/retronet-gateway_<version>_amd64.tar.zst
# compare `sha256sum retronet-gateway_<version>_amd64.tar.zst` with the release notes

wsh-retronet create 150 --template local:vztmpl/retronet-gateway_<version>_amd64.tar.zst \
  --bridge vmbr99 --address 10.0.99.1/24 --modem --start
wsh-retronet line 102                            # VM 102 dials 5555 on COM1
wsh-retronet status
```

`create` makes an unprivileged container, started at boot, with `net0` named `retro` on the retro
bridge (the gateway's address, no gateway), `net1` named `uplink` on `vmbr0` by DHCP (`--uplink`,
`--uplink-ip` and `--uplink-gw` change that), and a state mount point at `/var/lib/retronet`
(`--state-size`, default 4 GiB, on `--storage`, default `local-lvm`; on a node without
`local-lvm`, give another storage, e.g. `--storage local`). When the uplink bridge is VLAN-aware or
a trunk whose untagged traffic is not the network the uplink belongs on (no DHCP there: the uplink
gets only a link-local address), `--uplink-tag <vlan>` puts `tag=` on `net1`; `--tag <vlan>` does
the same for `net0` when the retro net is a VLAN on a VLAN-aware bridge. It refuses a retro bridge
that has an address on the node. The settings go into `/var/lib/retronet/retronet.conf` on the
state volume, with the keys of "Configuration"; the template's `/sbin/init` makes the gateway read
that file instead of `/etc/retronet/retronet.conf`. Edit it in the container (`pct enter 150`) and
restart the container. `--modem` sets `modem = yes` and does what `wsh-retronet modem 150` does for
an existing container: loads `ppp_generic` and `ppp_async`, creates `/run/wsh-retro/modem` owned by
the container's root (a `tmpfiles.d` entry keeps it across reboots), and adds it as a mount point
and `/dev/ppp` as a device. One container per node can have the modem's directory.

The template is the gateway image with `ifupdown` and `dhcpcd` added and an `/sbin/init` that
brings up the addresses Proxmox VE writes into `/etc/network/interfaces`, runs the image's entry
point under `tini`, and turns the `SIGPWR` that `pct shutdown` sends into the `SIGTERM` the gateway
stops on. There is no systemd in it, so `pct console` shows no login; use `pct enter`. Give it at
least the default 1024 MiB: with 512 MiB VintageHive alone fills it and the container thrashes.

To upgrade, make a new container from a newer template and give it the old state volume; nothing
else in the container holds state (tried from the 0.8 template to a newer one: the settings and the
dial-up logins were kept). With the gateway in 150 and the new one in 151:

```sh
pct shutdown 150
pct set 150 --delete mp1                         # the modem's directory: one container per node
wsh-retronet create 151 --template local:vztmpl/retronet-gateway_<new>_amd64.tar.zst \
  --bridge vmbr99 --address 10.0.99.1/24 --modem
pct set 151 --delete mp0                         # its new, empty state volume (then unused0)
pct move-volume 150 mp0 --target-vmid 151 --target-volume mp0
pct start 151
```

Remove `unused0` from 151 and container 150 when the new one works.

### Known issue: Docker on the node drops traffic on a Linux bridge

**Symptom:** guests on the retro bridge get no DHCP lease. `tcpdump -ni vmbr99` shows their
requests on the bridge, but they never reach the gateway's interface (`veth<ctid>i0`).

**Cause:** Docker sets the iptables `FORWARD` policy to `DROP`, and with `br_netfilter` loaded
(Docker loads it) `net.bridge.bridge-nf-call-iptables = 1` sends frames between the ports of a Linux
bridge through that chain, so they are dropped. Open vSwitch bridges bypass `br_netfilter`. Any other
firewall on the node with a `FORWARD` policy of `DROP` does the same.

**Check:**

```sh
sysctl net.bridge.bridge-nf-call-iptables        # 1
iptables -S FORWARD | head -1                    # -P FORWARD DROP
```

**Fix**, either of:

- Use an Open vSwitch bridge as the retro bridge (above). Our test node does that, so it never
  needed the rule below; the issue still applies to every node with Docker and a Linux bridge.
- Keep the Linux bridge and let its frames pass, in Docker's `DOCKER-USER` chain (Docker's default
  iptables backend): `wsh-retronet bridge vmbr99` (`--off` to undo). It enables
  `wsh-retronet-docker-bridge@vmbr99`, which inserts `-i vmbr99 -o vmbr99 -j ACCEPT` into
  `DOCKER-USER` after Docker starts, again whenever Docker restarts, and removes it when stopped.
  `create` does this by itself for a Linux bridge on a node where Docker runs. By hand, the same
  rule lasts until Docker or the node restarts. The rule passes only frames that stay on the retro
  bridge, so the guests' isolation is unchanged: the gateway still refuses everything past it.
  Tested on a node: without the rule a container guest got no lease, with it one did, and the rule
  was back after `systemctl restart docker`.

The Proxmox VE firewall (`firewall=1` on a guest's NIC) puts a Linux firewall bridge in front of the
NIC, even on an Open vSwitch bridge; that combination with Docker on the node was not tried.

## As a Proxmox VE container from the OCI image

:::note[Tried on a node]
Run once on 2026-12-23 on Proxmox VE 9.3 (pve-container 6.1.30) with an archive of the image made
by `docker save` (an OCI layout) placed in the template directory, not a registry pull. `pct
create` took the entry point from the image (`/usr/bin/tini -g -- /usr/local/sbin/retronet-entrypoint`)
and turned on host-managed networking for both devices. Unprivileged, with `dev0: /dev/ppp`, the
gateway ran its modem and PPP calls. The settings came from the environment: `retronet.conf` on the
state volume is read only when `RETRONET_CONFIG=/var/lib/retronet/retronet.conf` is set (the
template's init does that; the image's entry point does not). Proxmox VE calls application
containers a technology preview.
:::

Proxmox VE 9.1 and later can create a container from an OCI image: on a storage's container
template view, **Pull from OCI registry** with `ghcr.io/hwinther/wsh-pve/retronet-gateway:latest`
(the image is public once the workflow on `main` has pushed it), then create the container from that
template with the wizard or `pct create`. The documentation says the image is converted to Proxmox
VE's LXC layout; it does not say how layers, `ENTRYPOINT`, `ENV`, `VOLUME` or `HEALTHCHECK` map,
nor whether the pull can be done from the command line or with registry credentials.

What the image needs there, and how it is built for it:

- **PID 1:** the entry point is `tini`, which reaps orphans and forwards signals to
  `retronet-supervise`; there is no systemd. If the container's `entrypoint` option does not come
  from the image, set it to `/usr/bin/tini -g -- /usr/local/sbin/retronet-entrypoint` (the default
  is `/sbin/init`, which this image does not have).
- **Environment:** the container's `env` option (a NUL-separated list) can carry the `RETRONET_*`
  keys, at least `RETRONET_ADDRESS`, and `RETRONET_CONFIG=/var/lib/retronet/retronet.conf` to read
  the settings from the state volume. The separators must be real NUL bytes (the API, or the web
  interface); on the command line `pct set --env 'A=1\0B=2'` stores one variable `A=1\0B=2`. In
  the container's file each variable is a line `lxc.environment.runtime: KEY=value`.
- **Network:** two devices. `net0` on the retro bridge (e.g. `vmbr99`, no address on the node) with
  the static address `ip=10.0.99.1/24` and no gateway; `net1` on the LAN bridge with `ip=dhcp` or a
  static address and `gw=`. For application containers Proxmox VE enables `host-managed` network
  configuration, so the node sets the addresses; the image only reads them (or, with `ip=manual` on
  `net0`, adds `RETRONET_ADDRESS` to `retro_interface` itself) and runs no DHCP client of its own.
- **Capabilities:** an unprivileged container has `CAP_NET_ADMIN` inside its own network namespace,
  which is what nftables, dnsmasq and the forwarding settings need (confirmed).
- **The modem** (optional): pass the device through with `pct set <ctid> --dev0 /dev/ppp` after
  loading the modules on the node (`wsh-retronet` loads them at boot). An unprivileged container
  opens it (confirmed: calls from the node got PPP). Proxy ARP for a call's address answers only with
  `guest_forwarding = yes`; with `no` the kernel does not answer it. For VMs on the same node, share the modem's
  directory: on the node, `/etc/tmpfiles.d/wsh-retro.conf` with
  `d /run/wsh-retro/modem 0770 100000 100000 -` (root of an unprivileged container is uid 100000 on
  the node), `systemd-tmpfiles --create`, then
  `pct set <ctid> --mp1 /run/wsh-retro/modem,mp=/run/wsh-retro/modem`. The relay unit is in "Dial-up".
- **State:** add a mount point at `/var/lib/retronet` (`mp0`). An upgrade means pulling the new
  image and creating a new container from it (no in-place update of an OCI-based container is
  described), with the same mount point and settings.

## Trial by hand on a node (stage 0)

:::caution[Untested]
These steps have not been run on a node.
:::

1. Create a bridge with no address and no ports, e.g. `vmbr99` in `/etc/network/interfaces`:
   `auto vmbr99` / `iface vmbr99 inet manual` / `bridge-ports none` / `bridge-stp off` /
   `bridge-fd 0`, then `ifreload -a`. Only VMs and the gateway attach to it.
2. Create the gateway with `net0` on `vmbr99` (10.0.99.1/24) and `net1` on the LAN bridge: either
   a container from the OCI image (above), or a small Debian VM dedicated to it that runs the image
   with host networking, so the VM's two NICs are the gateway's:
   `docker run -d --name retronet --network host --cap-add NET_ADMIN -e RETRONET_ADDRESS=10.0.99.1/24
   -e RETRONET_UPSTREAM_DNS=9.9.9.9 -e RETRONET_ADMIN_PASSWORD=... -v retronet:/var/lib/retronet
   ghcr.io/hwinther/wsh-pve/retronet-gateway:latest` (the gateway's filter then applies to the VM).
3. Attach one retro VM's NIC (ne2k_pci, pcnet, rtl8139, e1000) to `vmbr99`. A guest with a DHCP
   client gets an address in 10.0.99.100–199; a guest without one takes a fixed address in the
   subnet with 10.0.99.1 as router and DNS server.
4. In the guest, open `http://www.netscape.com/` (no proxy), or set the proxy to 10.0.99.1:1990 in a
   browser older than 1996. From the gateway, `curl -0 -x http://10.0.99.1:1990 http://www.netscape.com/`
   is the smoke test.
5. Check isolation from the guest: the node's and the LAN's addresses must not answer (ping,
   `telnet <node> 8006`).

## Security notes

- Guests never route through the gateway: every connection from the segment ends at the gateway
  (a redirected service, or a refusal). The nftables `forward` chain drops anything that would be
  forwarded in any case.
- The gateway's own traffic is filtered by owner: only dnsmasq may send DNS, and only to the
  configured upstream servers; only the archive cache may open ports 80 and 443, and it only ever
  connects to its one configured upstream (it never uses a host name from a guest's request);
  VintageHive may reach ProtoWeb's proxy (port 7851) and nothing else outside. Private, loopback, link-local, CGNAT, multicast and reserved
  addresses are refused for everyone, so a name that resolves into the LAN (DNS rebinding, a crafted
  host name) leads nowhere. dnsmasq also drops upstream answers that point into private space. IPv6
  is not forwarded upstream at all.
- Nothing listens on the uplink side.
- VintageHive's admin pages are reachable from guests (through the proxy, `http://localhost/`),
  protected by the admin password.
- VintageHive's FTP server lets any guest upload to its hosting area (`ftp.<name>` hosts, served
  again as `http://www.<name>/`): there is no FTP authentication upstream yet. Disk use is bounded
  only by the state volume.
- VintageHive is alpha software with one maintainer. The image builds a pinned commit and applies one
  patch (`retronet/gateway/patches/`).
- The modem (when on): atduck runs as its own user without privileges and answers only the numbers
  in the configuration. `pppd` is setuid root and reads every option of a call from root-owned files
  in `/etc/ppp/peers`; atduck's user can only name one. Dial-up guests (`ppp*`) get the same
  redirects and refusals as the retro segment, and `pppd` is told not to change kernel settings
  (`noktune`: no IP forwarding for proxy ARP). The only connections atduck itself may open are the
  telnet numbers: the gateway's BBS and exactly the hosts and ports in `modem_telnet` (the filter
  allows these even in private address space, since you listed them). The TCP listener is plain TCP
  for the addresses in `modem_tcp_allow`; on the default number anyone who reaches the modem gets on
  the retro net.
- WRP (when on): the one service that reaches today's web. WRP and its Chromium run as their own
  user; the filter lets that user open ports 80 and 443 on the internet (private and other reserved
  addresses refused, as for everyone), DNS through dnsmasq and the browser's own debugging port on
  loopback, and nothing else: not the LAN, not the guests, not the gateway's other services, not
  QUIC. WRP's proxy refuses addresses that are not `http://` or `https://` (a patch in
  `retronet/gateway/patches/`; WRP alone would have shown `file:///` pages, and Debian's headless
  Chromium ignores Chromium's URL policies). The state of the other services is not readable by
  WRP's user (VintageHive's databases, the archive cache, the leases). Chromium's own sandbox needs
  user namespaces: under Docker's default seccomp profile and in an unprivileged Proxmox VE
  container without nesting there are none, and Chromium then runs without it (the log says so);
  `nesting=1` gives them to a Proxmox VE container.
  Every guest shares WRP's one browser and can stop WRP (see "Today's web: WRP").

## Licences

The image redistributes, in binary form:

- VintageHive (MIT, `LICENSE.VintageHive` in `/opt/vintagehive`), its NuGet dependencies (MIT,
  Apache-2.0, and the Six Labors Split License for ImageSharp, Fonts and Drawing), and the
  `geonames.db` it ships (GeoNames data, CC BY 4.0). Removed from the image: VintageHive's bundled
  ffmpeg, Ghostscript and Windows DLLs, and its bundled OpenSSL 1.0.2a.
- The .NET runtime (MIT), published self-contained with VintageHive.
- atduck (GPL-2.0-or-later), as source (Perl) in `/opt/atduck` with its licence `COPYING.atduck` and
  the commit it was taken from; two small changes are in `retronet/gateway/patches/`.
- Debian 13 packages: dnsmasq (GPL-2.0/GPL-3.0), nftables (GPL-2.0), Python 3 (PSF-2.0), sqlite3
  (public domain), tini (MIT), iproute2 (GPL-2.0), ppp (BSD-style licences, some parts
  GPL-2.0-or-later), Perl and IO::Pty (GPL-1.0-or-later or Artistic), with Debian's copyright files in
  `/usr/share/doc`.
- The gateway's own scripts (GPL-3.0, like the rest of this repository).

The image with WRP also redistributes:

- WRP (Apache-2.0, `LICENSE.wrp` in `/opt/wrp`, with the commit it was built from and one change in
  `retronet/gateway/patches/`), statically linked with its Go modules (MIT, BSD-style, ISC, and
  Mozilla's CA list under MPL-2.0 in `breml/rootcerts`), whose licence files are in
  `/opt/wrp/licenses`. `tenox7/gip` has no licence file; its README says "Same as Go's standard
  library (BSD-style)", and the README is what is kept. Apache-2.0 allows redistribution in binary
  form with the licence; WRP has no `NOTICE` file.
- The Go runtime and standard library (BSD-3-Clause), linked into WRP.
- Debian 13's `chromium-headless-shell` (BSD-3-Clause and the licences of its third-party parts, in
  `/usr/share/doc/chromium-common`), with the fonts `fonts-liberation` (OFL-1.1) and
  `fonts-dejavu-core` (Bitstream Vera licence and public domain).

Pages that WRP renders are fetched for the guest at that moment and kept only in WRP's memory and
Chromium's temporary profile.

Pages fetched from the Wayback Machine and ProtoWeb are not part of the image or the repository;
they are fetched for the guest and cached in the state directory (see "Archive cache").
