# Retro net

A design note, written 2026-11-16 from a study of existing projects. Built so far: the dial-up part
(`docs/src/content/docs/guides/dialup.md`, `e2e/dialup`), stages 0 and 1, the gateway image
(`retronet/`, `docs/src/content/docs/guides/retronet.md`; see "Stages 0 and 1: built"), and stage 2,
dial-up into the gateway (see "Stage 2: built"), and the line side of stage 5, the ISP era (see
"Stage 5: the line side"). "Read" below means read in the project's source or
documentation.

The aim: a retro guest reaches a period "ISP" through its network card or through a modem on its
serial port, and gets a web it can display and the services of its time, without settings in the
guest where that can be avoided. The guest must not reach the node or the LAN through it.

## Decided

- **One network first, and it is the web of 1999.** One isolated segment and one service
  container. Later, other years or other kinds of page conversion can be chosen by the number
  dialled or by the proxy address.
- **No GUI for now.** Documentation and tests first. A GUI, if it comes, is one "Modem" checkbox
  that stores its state in settings that already exist (`serialN: socket`, a VM tag, the bridge).
- **No new keys in VM configs.** qemu-server refuses a config with a key it does not know, so a VM
  with a `modem0:` line would not start once an optional package is removed.
- **Optional.** Everything is a separate package or container that cannot break the core packages.

## Topology

```
 PVE node (no address on the retro segment)
   VM, NIC (ne2k, pcnet, lance, sunhme ...) ──┐
   VM, NIC ───────────────────────────────────┼── retro segment (layer 2 only)
                                              │
   VM, serial port as a modem                 │ eth0, the gateway address
     /var/run/qemu-server/<vmid>.serialN      │
       │ relay on the node (socat)       ┌────┴───────────────────────────┐
       └──► /run/wsh-retro/modem/ ──────►│ service container (LXC)        │
            (the only directory shared   │  modem emulator, pppd          │
             with the container)         │  DHCP, DNS overrides           │
                                         │  redirects for 80 and IM ports │
                                         │  proxies, period services      │
                                         └────┬───────────────────────────┘
                                              │ eth1, uplink
                                              ▼ only DNS and 80/443 to the internet; the LAN is denied
```

- The segment is a bridge or an SDN VNet used as layer 2 only, with no gateway address on the node:
  a gateway there would let guests reach the node's own services.
- The service container is the only way out. Its uplink is filtered so the proxies cannot be used
  to reach the node or the LAN, both by the node's firewall and inside the container.
- Dial-up guests land in the same subnet as NIC guests: the modem emulator and `pppd` (with
  `proxyarp`) run in the container, and the node only relays the VM's serial socket into one shared
  directory. The directory `/var/run/qemu-server` itself must never be shared with the container: it
  also holds every VM's QMP socket.
- slirp is not used on this network: it would hide every dial-up guest behind the container's own
  address, and settings per guest address would stop working.

## Services

| Part | Candidate | Why | To know |
| --- | --- | --- | --- |
| Archive web, portal, period services | [VintageHive](https://github.com/FoxCouncil/VintageHive) (MIT, .NET) | Wayback Machine for a chosen year (1997–2021, per client address) and ProtoWeb; AIM/ICQ, Yahoo, MSN, FTP, a telnet BBS, news, Gopher, radio in one process | Alpha, one maintainer, last tagged release 2023: pin a commit and build it. No PPP, DHCP or NTP. Default admin password, an open SOCKS proxy, an HTTPS proxy that fetches any address, and Wayback lookups through the author's own relay by default: all to be changed or switched off. Its HTTPS side loads a bundled x86-64 OpenSSL 1.0.2a |
| Today's web for old browsers | [WebOne](https://github.com/atauenis/webone) | HTTPS fetched upstream and served as HTTP, image conversion, PAC and WPAD, SSL 3 and TLS 1.0 on Linux | Not for the first network (1999 only). Its licence asks that users are told their traffic is changed |
| AIM/ICQ, if VintageHive's is not enough | [Open OSCAR Server](https://github.com/mk6i/open-oscar-server) (MIT) | The more mature implementation; TOC and old ICQ over UDP | Uses the same port as VintageHive's: one of them per network. Creates users without a password by default |
| Pages that need JavaScript | [WRP](https://github.com/tenox7/wrp) (Apache-2.0) | Renders the page to an image map | Built as an optional image variant with Chromium (see "Today's web: WRP") |
| Fallback archive proxy | [WaybackProxy](https://github.com/richardg867/WaybackProxy) (GPL-3.0) | Simple, has an image | |

Later additions the owner has material for: a Battle.net-compatible server for StarCraft, and a
period IRC network (server, services, eggdrop bots, mIRC set-ups).

## What the guest must still do itself

- A browser from before 1996 sends no `Host:` header and needs the proxy typed in.
- HTTPS: a transparent proxy cannot work for SSL 2 and SSL 3 clients (they do not name the host).
  Old browsers stay on `http://` and the proxy fetches HTTPS for them. A guest that must speak HTTPS
  to the proxy needs the proxy's CA installed.
- Guests without a DHCP client (Windows 3.x with Trumpet, SunOS 4) get a fixed address by hand.

## Stages

| Stage | What | Tested by |
| --- | --- | --- |
| 0 | By hand: a VM on an isolated bridge running VintageHive, the proxy typed into one guest | a smoke test with `curl`. **Written** (guide, "Trial by hand on a node"), not run on a node; the same image ran by hand under Docker against the real archive.org |
| 1 | The service container as gateway for NIC guests: DHCP, DNS overrides, redirect of port 80 and the IM ports, uplink filter | a compose stack in CI: an HTTP/1.0 client gets the archived fixture (a fake Wayback server, no internet), an OSCAR login from a small script, and negative tests that the node and private ranges are unreachable directly and through the proxies. **Built**: `retronet/test.sh`, workflow `retronet.yml` |
| 2 | Dial-up into the same network: modem emulator and `pppd` in the container, the relay on the node | the same compose stack: a client dials over TCP and over the UNIX socket with `pppd` and `chat` (address, DNS, the fixture, isolation, two calls, a full pool, hang-up and redial, the allow-list), and `e2e/dialup`'s tiny guest in QEMU dials through the node relay's command and fetches the fixture. **Built**: `retronet/test.sh`; the relay unit has not run on a node |
| 3 | Packaging: an optional package for the node (relay unit, a small command), the container as a template | install tests in containers. **Built**: `packages/wsh-retronet/test.sh` (the package in Debian 13 with stock pve-container and qemu-server) and `retronet/test/ct-lxc.sh` (the template in unprivileged LXC as Proxmox VE runs it). **Run on a node** 2026-12-18 (see "Stage 3: on a node"); a guest dialer through `line` end to end not yet |
| 4 | GUI, if still wanted | Playwright |
| 5 | A period ISP machine behind the gateway: FreeBSD 3.x/4.x in QEMU with dial-in lines and its own services ("The ISP era", below) | **started** 2026-12-25: the line side (the modem's answering lines, `wsh-retronet answer`) with a stand-in ISP (mgetty, PPP, a shell account, a home page) in the hermetic test; the FreeBSD guest itself not yet (no install media in the archive) |
| 6 | ISDN dial-in to that ISP through an emulated exchange, and a Sun variant (SS-20 with an SPC/S) | planned, not started; needs the DBRI's ISDN side |
| 7 | Several ISPs with their own AS numbers, peering with BGP over a shared exchange LAN, upstream links with period bandwidth | planned, not started |

Not worth doing: transparent HTTPS for old clients, Docker inside an LXC container, an SDN plug-in,
running any of these services on the node.

## Stages 0 and 1: built

The gateway is one OCI image (`retronet/gateway/Dockerfile`), used three ways: under Docker on a
host that has the retro VLAN (macvlan, or host networking in a dedicated VM), pulled by Proxmox VE
9.1+ as a container from an OCI image (two network devices: the retro bridge and the uplink), and in
CI. This replaces "service container (LXC)" above: the same image is the LXC container. Debian 13;
dnsmasq, nftables, the archive cache and VintageHive run under `tini` and a small supervisor script, no
systemd; all state in `/var/lib/retronet`; configuration by `RETRONET_*` variables or one mounted
`retronet.conf`, so a container recreated from a new image loses nothing else. Services sit in
`retronet/services/<name>/` (run script, init hook, redirects, DNS names), which leaves room
for the later ones (a Battle.net-compatible server, an IRC network) without touching the core; the
year is one key, `year`.

Decisions taken while building (they fill in or change what is above):

- **Today's internet: no** (the first open question). Guests get the 1999 web and the local services
  only. DNS is a walled garden with real names: dnsmasq answers the portal and the period sign-on
  names with the gateway's address and forwards the rest upstream, but every connection from the
  segment ends at the gateway, redirected to a local service or refused (TCP reset; 443 included). No
  packet from the segment is routed. What breaks: everything that is not plain HTTP or one of the
  redirected services (ping beyond the gateway, NTP, POP/SMTP/IRC/FTP to real servers, games, HTTPS).
- **Archive lookups go straight to web.archive.org** (the third open question), through the
  gateway's own archive cache (below). VintageHive's relay to its author's Cloudflare cache is not
  used; `archive_upstream` can point the cache at a relay that speaks the same protocol.
- **Egress is enforced outside VintageHive.** VintageHive reaches today's web in several places: a
  built-in list of live sites it passes through (68k.news, FrogFind and others), the portal's news,
  weather and search, radio, the gopher relay, and its archive path, which fetches any URL whose host
  merely *contains* `web.archive.org`. Its own "walled garden" switch refuses to start with the
  archive on, so it does not help here. Instead the nftables `output` chain, by process owner, lets
  only the archive cache open ports 80 and 443 (and the cache only asks its one upstream, never a host
  from a guest's request), only dnsmasq send DNS (to the configured servers), and VintageHive reach
  ProtoWeb's proxy port 7851 and nothing else; private, loopback, link-local, CGNAT and reserved
  addresses are refused for everyone. Nothing listens on the uplink. (Stage 1 first had an
  allowlisting tinyproxy for VintageHive's web requests; the archive cache made it unnecessary.)
- **Instant messaging stays with VintageHive's OSCAR server.** The test's own client signs on with
  the MD5 method (auth key, hashed password, BOS redirect with a cookie) and passes a message between
  two sessions; Open OSCAR Server was not needed. MSNP and YMSG are on as well, untested.
- **Switched off in this stage** (and written back on every start): SOCKS, the HTTPS "DialNine"
  proxy, VintageHive's DNS server (dnsmasq answers), gopher, radio (MMS, PNA), mail, IRC, printing,
  NetMeeting, the file-transfer relay. VintageHive's default admin password is never left in place.
- **One VintageHive patch.** Its HTTPS listener loaded the bundled OpenSSL 1.0.2a in its constructor
  even with HTTPS off, so the image could not drop that library. The patch builds the listener only
  when the service is on (`retronet/gateway/patches/`); the image ships no OpenSSL 1.0.2a, ffmpeg or
  Ghostscript.

Learned:

- VintageHive is active (commits into August 2026, .NET 10), unlike what its last release (2023)
  suggests. Its configuration is the `config` table of `vfs/data/hive.db` (key and value;
  per-address overrides in `config_local`), seeded with `sqlite3` before it starts. Its direct
  archive path has `http://web.archive.org` built in; only the relay URL is configurable, so the test
  points the name `web.archive.org` at its stand-in through the gateway's own DNS.
- A request without `Host:` is dropped by VintageHive without a response (the connection closes);
  browsers that old need the proxy set by hand.
- VintageHive's admin pages are served for loopback URLs through the proxy (`http://localhost/`), so
  every guest can reach the login page.
- VintageHive's FTP server has no active mode (so no FTP bounce) and no authentication: any guest can
  upload to its hosting area.
- dnsmasq's rebind protection also refuses the documentation ranges (192.0.2.0/24, 198.51.100.0/24,
  203.0.113.0/24), so the test's fake internet uses 192.88.99.0/24.
- Some sites have no captures any more: `www.cnn.com` returns nothing for any year (excluded from the
  Wayback Machine); `www.netscape.com` for 1999 came back in 3 s with its links rewritten.
- Under Docker, `ip_forward` is read-only in the container, and Docker may put the default route on
  the retro network; the gateway removes that route.

## Stage 2: built

The gateway image has the modem: [atduck](https://github.com/nandhp/atduck) at the commit
`e2e/dialup` tests, and `pppd`, as the service `retronet/services/modem/`, off unless `modem = yes`
(guide, "Dial-up"). The node relays a VM's serial socket into the modem; nothing else runs there.

Decided:

- **Two ways in, one modem.** atduck listens on a UNIX socket in `/run/wsh-retro/modem/` (the
  directory shared with the node, as in "Topology") and, if configured, on a TCP port. Every
  connection gets a modem of its own (checked in atduck's source: a listener's `accept` makes a new
  `ATduck::Modem`; and in the test: two connections answer independently). The node relay is one
  `socat` per VM (`wsh-retronet-modem@.service`, in the package `wsh-retronet` since stage 3), to the UNIX socket for a gateway on the
  same node or to the TCP port for a gateway elsewhere. This answers the open question "one gateway
  per node or shared" for dial-up: both work.
- **The TCP listener** is off by default, and only accepted on the uplink side from the addresses in
  `modem_tcp_allow`, which is required with it; never from the retro segment or over PPP. It is
  plain TCP like a serial cable (no login, no encryption). It also serves real machines (a
  serial-to-TCP adapter in client mode, `socat` on a Raspberry Pi) and emulators.
- **Addresses: a pool and lock files.** `modem_range` (default `.200`–`.219`, checked to be in the
  subnet and outside the DHCP pool) has one `pppd` peers file per address. The number's script
  takes the first address whose lock file it can `flock`, on a descriptor that `pppd` inherits by
  `exec`, so the address is free the moment `pppd` exits, whatever the cause; there is no state to
  clean up after a crash. An address derived from the VM id was not used: a TCP caller has no VM id,
  and a fixed address per caller would need a login per VM.
- **Login.** The default number (5555) takes PAP with any user name and password (an empty secret
  for client `*` in `pap-secrets`), which period Windows dialers send without setup. 5557 takes the
  users of a file (`modem_pap_secrets`). The two use different `pppd` names (`retronet-open`,
  `retronet-pap`), so their `pap-secrets` lines cannot be mixed up. 5559 (MS-CHAPv2) and 5560
  (MS-CHAPv2 and MPPE) came later (see "Guests reach each other, logins and the node's pieces").
- **Privileges.** atduck runs as user `modem` (group `dip`); `pppd` is Debian's setuid binary and
  reads every option of a call from root-owned peers files, which the modem user can only name with
  `call`. `/etc/ppp/options` is empty in the image. `noktune` keeps `pppd` from turning on IP
  forwarding for proxy ARP.
- **Same treatment as the segment.** In nftables, `ppp*` jumps to the same chains as the retro
  interface (redirects, DNS, refusals, no forwarding); replies go out over `ppp*` only to the retro
  subnet. Each `pppd` has the gateway's own address as its local end, so the services, which listen
  on that address, need no change, and dnsmasq answers queries arriving over PPP as it is.
- **Telnet numbers are fixed.** The dial plan is written from the configuration: the gateway's own
  BBS (the port that guests' port 23 is redirected to) and `modem_telnet` entries (`number=host:port`,
  a name resolved once at start). The filter lets the modem user open exactly those destinations,
  and the gateway's BBS through loopback; nothing else. atduck's own plan (a shell number, telnet and
  dial-out by prefix) is never installed.
- **Tests without QEMU first.** The dial-up client is `pppd` and `chat` on a `socat` pty, as a Linux
  guest dials on its serial port; a small Python client speaks AT commands for the numbers without
  PPP (`NO DIALTONE`, the BBS numbers, `+++` and `ATH0` in a PPP call). Then `e2e/dialup`'s tiny guest
  (its `build-guest.sh`, our own `/init`) dials in QEMU through the relay's command.

Learned:

- **atduck with two calls at once spun forever.** Its zombie reaper looped while `waitpid(-1,
  WNOHANG)` was not -1, and that call returns 0 while another child (the other call's `pppd`) still
  runs; atduck then answered nothing. Patched (`retronet/gateway/patches/atduck-reap-loop.patch`).
  `e2e/dialup` never had two calls. A second patch drops a Perl warning per unknown number.
- When a guest's `pppd` ends the call (LCP terminate), the gateway's `pppd` exits and atduck hangs up
  by itself (`NO CARRIER`). The guide's hang-up script (`+++`, `ATH0`) then gets no `OK` and fails
  harmlessly; it matters only when the line stays up, as with slirp.
- A wrong PAP password ends the call (`NO CARRIER`); the same line can dial again.
- With `proxyarp`, `pppd` publishes the caller's address on the retro interface ("found interface
  eth0 for proxy arp"; `ip neigh show proxy`). Under Docker, where the container has forwarding on,
  the gateway then answers ARP for that address with its own MAC (checked by hand with `arping` from
  the retro network). The kernel answers for a published address only on an interface with
  forwarding on (`arp_process` in `net/ipv4/arp.c`). Confirmed later in a Proxmox VE container: with
  forwarding off it does not answer, so `guest_forwarding` (below) turns forwarding on for the retro
  side and the calls' interfaces.
- `/dev/ppp`: the Docker host used for development (Ubuntu 24.04, kernel 6.8) has `ppp_generic`
  built in; `ppp_async` and `ppp_deflate` were loaded on demand when `pppd` in a container set the
  line discipline and negotiated compression. The workflow loads the modules with `modprobe` on the
  hosted runner first.

## Stage 3: built

The node's side is the optional package `wsh-retronet` (`packages/wsh-retronet`), and the gateway
is also released as a container template. Guide: "On a Proxmox VE node".

Decided:

- **A template next to the OCI image, not instead of it.** Proxmox VE's OCI path is a technology
  preview whose mapping of `ENTRYPOINT`, `ENV` and volumes is not documented, and it needs 9.1. A
  vztmpl file works with `pct create` on any current release. It is the image's file system written
  by BuildKit's tar exporter (owners, modes and pppd's setuid bit as in the image, nothing that
  Docker adds to a container), plus ifupdown and dhcpcd for the addresses Proxmox VE writes into
  `/etc/network/interfaces`, and an `/sbin/init` (`retronet/gateway/ct/init`). No systemd: init brings
  up the interfaces, runs the image's entry point under `tini -s` (a subreaper, since init stays PID
  1), and turns `SIGPWR`, which `pct shutdown` sends (`lxc.signal.halt`), into the `SIGTERM` that the
  supervisor stops on.
- **Settings on the state volume.** `wsh-retronet create` writes `/var/lib/retronet/retronet.conf`,
  and init points `RETRONET_CONFIG` at it when it exists, so a container made from a newer template
  with the same volume keeps them. The file belongs to the container's root on the node (uid 100000
  by default, or the container's `lxc.idmap`), mode 0640.
- **A version for the gateway.** `retronet/version.sh` counts the commits touching
  `retronet/gateway` and `retronet/services`: `0.<N>-g<sha7>` (a hyphen: it is also an image tag).
  The release `retronet-gateway-<version>` holds the template; the image gets the same tag.
- **The package depends on stock packages only** (`pve-container`, `qemu-server`, `socat`), like
  `wsh-lab`. The command is shell; it calls `pct` and `qm`, so it changes nothing that a user could
  not change by hand, and it refuses: a retro bridge with an address on the node, a second container
  with the modem's directory, a VM port that is not a socket, and the port that is the VM's console.
- **The relay unit moved into the package** as `wsh-retronet-modem@.service` (was
  `retronet/node/retronet-modem@.service`, never installed by anything). `line` enables an instance
  per VM; the package's prerm stops them, its purge removes their links and settings. The modem
  directory's owner is a `tmpfiles.d` entry written by `modem`, since only that command knows the
  container's uid.
- **The uplink renews its DHCP lease.** The egress filter refused every new connection from the
  gateway except its services' own, which would have stopped `dhcpcd` renewing (unicast to a server
  in private space) once the first lease ran out. Root's UDP from port 68 to 67 is allowed; under
  Docker nothing uses it.

Learned:

- `docker export` adds `/.dockerenv` and needs a container; BuildKit's `--output type=tar` writes the
  image's file system as it is, with numeric owners, which is what `pct` unpacks (shifted into the
  container's uid range by `lxc-usernsexec`).
- The template is about 116 MB compressed (zstd -19).

### Stage 3: on a node

First run on 2026-12-18, on a Proxmox VE 9.3 node (pve-manager 9.3.1+wsh6, qemu-server 9.2.24+wsh10,
pve-qemu-kvm 11.1.3-4+wsh55), `wsh-retronet` 0.1+gcee7ce9, template `retronet-gateway_0.8-gcee7ce9`
(checksum as in the release notes), by the guide's "On a Proxmox VE node":

- `create --modem --start` worked, with `--storage local` (the node has no `local-lvm`).
- The modem answered `AT`; 5552 gave VintageHive's BBS; PPP on 5555 with `pppd` on the node through
  `socat` to the modem's socket got a pool address, the gateway as peer and DNS server, and the
  archived web; hang-up ended the gateway's `pppd` and freed the address.
- A NIC guest (an Alpine container, DHCP) got a lease, DNS and the archived web; a direct address
  and HTTPS were refused.
- `line` on a VM: `serial0: socket`, the relay active with both sockets connected, retrying while the
  VM was stopped and reconnecting at its start; `unline` and `status` correct.

Found and fixed or documented:

- **Docker on the node drops frames on a Linux bridge.** Docker sets the `FORWARD` policy to `DROP`
  and `br_netfilter` (`bridge-nf-call-iptables = 1`) sends bridged frames through it, so guests'
  DHCP requests never reached the gateway. Both bridge kinds stay supported: a Linux bridge with an
  `ACCEPT` rule for the bridge in `DOCKER-USER` (kept by a small unit after `docker.service`), or an
  Open vSwitch bridge, which bypasses `br_netfilter` and needs no rule (the gateway and a container
  guest worked on one; a VM guest on it was not tried). The guide has it as a known issue. `create`
  checks the bridge with `ip link` and `ip addr`, which see an OVS bridge like a Linux one.
- **The uplink on a VLAN trunk.** A node whose `vmbr0` carries no DHCP untagged left the uplink with a
  link-local address only; `create` now takes `--uplink-tag` (and `--tag` for the retro side).


Asked for by the owner: a persistent cache so guests do not go to archive.org for every page, a
warm-up from what VintageHive features, and the same data as the test's fake. Built as the service
`retronet/services/archive-cache/` (guide, "Archive cache").

What existed: VintageHive caches in its own `cache.db` (the capture chosen per URL and year, kept
without expiry up to 50 000 rows, negative answers included; the rewritten page per capture for 365
days, under a key that changes with its rewriting version; in relay mode only pages, not images), and
its archive requests are plain HTTP (`http://web.archive.org/cdx/...` and `/web/<ts><flag>/<url>`),
so a forward proxy could have seen them, but tinyproxy does not cache and Squid would be a large
addition for one client. WaybackProxy keeps only two in-memory LRU tables (1024 entries, one day):
the date a redirect led to and Availability API answers; it stores no pages. VintageHive's relay
setting ("worker") is the natural hook: the relay speaks web.archive.org's own URLs
(`<base>/cdx/search/cdx?url=&from=&to=&fl=original,timestamp,mimetype,length` and
`<base>/web/<ts><flag>/<url>`), and in relay mode every archive request, images included, goes there
with the host name dropped.

Decided:

- **Our own cache as VintageHive's relay**, on the gateway's loopback, Python standard library only.
  It is the only process that may reach the web; VintageHive needs no archive egress at all, which
  also closes the old "host contains web.archive.org" path for good.
- **Store: plain files**, one JSON sidecar and one body per answer under `v1/<cdx|web>/<host>/`,
  named by a hash of the request; bodies are archive.org's bytes, unchanged. Inspectable with `ls`
  and `cat`, easy to export as a tarball, and independent of VintageHive's rewriting. WARC was
  considered: it would need a library (warcio) or a hand-written writer and an index for lookups,
  and gains nothing for a cache whose only reader is itself.
- **Modes `online` and `offline`.** A `refresh` mode was left out: deleting an entry, or purging, does
  the same.
- **Politeness:** misses one at a time, 5 s apart by default, a descriptive User-Agent, `Retry-After`
  honoured once, and a backoff of a minute (doubling to an hour) when archive.org refuses
  connections, which it did here after about 15 requests, both 1 s and 5 s apart, for a few
  minutes each time. A first real warm-up of the 28 default URLs (three images each at most) got
  through 13 before the refusals: 5 archived for 1999 (vlib.org, bigeye.com, blooberry.com,
  gatewaytothenet.com, hotsheet.com; 197 kB with 11 of 13 images), 8 not archived for 1999.
- **Lookups per year, captures by timestamp.** A later network for another year (or another
  conversion) gets its own lookups and shares captures; a separate store per year is not needed.
- **No archived pages in the repository or the image.** The repository carries the tool, the warm-up
  list (`default-urls.txt`, generated from VintageHive's source by `make-default-urls.py`) and a
  synthetic dataset of made-up pages, which the test replays with the cache offline. A real warmed
  store stays on the owner's gateways and moves between them with `export` and `import`.

## Modem control lines: the guest's hang-up

Found on the node (2026-12-18): a terminal call survived the guest's hang-up, because a terminal
program hangs up by dropping DTR and the modem control lines did not cross the relay's socket; the
next call failed with Windows error 630. Fixed 2026-12-22:

- **QEMU: `modemctl` on socket chardevs**, LEMU's port of Darrin M. Gorski's unmerged qemu-devel
  patch (pve-qemu `wsh/0398`, author kept, `Origin:` the LEMU commit). With `modemctl=on` the guest
  lowering DTR hangs up the connected peer, QEMU refuses new peers while DTR stays low, and DCD
  shows whether a peer is connected. It is LEMU code: it may go back to LEMU, never to QEMU.
- **QEMU: `modemctl-wait`** (ours, `wsh/0399`): a peer that connects while DTR is low stays and
  waits for the guest instead of being hung up. Without it a relay can only poll, and what the guest
  sends right after raising DTR (pppd's and Windows' `ATZ`) is lost until the next poll connects.
  DTR going from high to low still hangs up; other writes to the modem control register while DTR
  stays low do not (LEMU hangs up on each of them, and Linux's 8250 driver makes several while it
  opens the port: with those hang-ups the tiny guest's calls failed). qtest `serial-modemctl-test`
  (`wsh/0400`) covers both.
- **qemu-server: `serialN: socket,modemctl=1`** (`PVE::QemuServer::Serial`, with the `bbs` value
  below) starts QEMU with `modemctl=on,modemctl-wait=on`: the socket's peer is a program on the node
  (the relay, or `qm terminal`). Everything that treated `socket` specially (`qm terminal`, migration, the permission
  checks) takes `socket,modemctl=1` as a socket.
- **The relay waits for the guest.** `wsh-retronet-modem@.service` runs
  `/usr/lib/wsh-retronet/modem-relay` instead of a bare `socat`: it connects to the VM's port and
  connects the modem only when the guest's first byte comes. When the guest drops DTR during a call,
  QEMU closes the connection, the relay closes the modem's, atduck ends the call, and the relay
  connects again (after 0.25 s) to wait for the next one. Without modemctl (stock qemu-server) the
  line behaves as before.
- **`line` sets `socket,modemctl=1`** when qemu-server knows it (the wsh-pve qemu-server), also on a
  port that was plain `socket`; `--no-modemctl` keeps a plain socket. The package still depends on
  stock packages only.

Tested: the qtest (DTR low refuses, DTR up connects with DCD, DTR drop hangs up, without modemctl
nothing changes; with modemctl-wait the waiting peer gets the guest's first byte and is still hung
up on DTR drop). The gateway's hermetic test: a stand-in for QEMU's socket (DTR low: atduck sees no
call; DTR up: `ATZ` on the waiting connection, a call to the whitelisted BBS, which `ss` in the
gateway sees up; the stand-in's hang-up ends that BBS connection on the gateway), the TCP listener
(a caller that just closes the connection ends its BBS call), and, with `MODEMCTL_QEMU_DIR` set to a
pve-qemu build, the tiny QEMU guest with `modemctl=on,modemctl-wait=on`: PPP and the page, then a
terminal call to the BBS, its port closed (DTR drops) and `OK` on the next open (run by hand
2026-12-22; CI has Debian's QEMU, without modemctl, and skips it). The package test: the relay against fake QEMU and modem sockets, `line` with and without
modemctl. Not verified: a Windows terminal program (HyperTerminal's Disconnect) through a node with
the new packages.

The other way round, the modem's carrier, did not cross: when the BBS ended the call, atduck said
`NO CARRIER` on the line but the guest's DCD stayed on (it showed that the relay was connected).
Built 2026-12-25, see "The modem's carrier" below.

## Guests reach each other, logins and the node's pieces

Built 2026-12-22 on top of the modem control lines.

- **`guest_forwarding = yes` by default.** NIC guests already reach each other at layer 2, so
  dial-up guests get the same: the gateway forwards between the retro interface and `ppp*`, and
  between calls, for the retro subnet only (`ip saddr` and `ip daddr` both in it), and connections
  between guests are not redirected to the proxies. Forwarding is switched on per interface (the
  retro interface and `default`, which new `ppp` interfaces inherit) after `ip_forward = 0`, which
  resets every interface; the uplink keeps forwarding off, the nftables `forward` chain still drops
  everything else, and the egress filter is unchanged (the canary stays unreachable in the tests).
  `no` keeps stage 2's behaviour: a call reaches the gateway only, and the kernel does not answer
  ARP for the call's address. Under Docker, where `/proc/sys/net` is read-only and forwarding is on,
  the nftables chain alone decides.
- **5559 (MS-CHAPv2) and 5560 (MS-CHAPv2 with 128-bit MPPE)** next to 5557 (PAP), as in
  `e2e/dialup`; all three always answer (an empty number key switches one off) and take the same
  logins. A caller on 5560 must ask for MPPE (Linux `pppd`: `require-mppe-128`; Windows: "require
  data encryption"); without it the call ends. The node loads `ppp_mppe` with the other modules.
- **Logins with a fixed address.** A login line is `user password [address|*]`, from
  `modem_pap_secrets` or the gateway's own list on the state volume (`retronet-dialup add|del|list|
  show`, applied at once, no restart). An address must be in the subnet, not the gateway, outside
  the DHCP range and `modem_range`, and unique; user names are unique across both lists. The address
  is the fourth field of `pap-secrets` and `chap-secrets`; with one address there `pppd` replaces
  the peers file's pool address with it. Each call still takes one of `modem_range`'s slots (the
  slot is picked before the login). A second call with the same login is hung up by an
  `ip-pre-up` script holding a lock per address; `ip-down` restores the first call's proxy ARP entry
  when a refused second call removes it.
- **`wsh-retronet line VMID --address IP`** (or `--login`, with `--user`, default `vm<vmid>`, and
  `--password`, else a random one) makes the login in the gateway with `pct exec … retronet-dialup`
  and prints what to dial; `unline` removes it. With `--tcp` or a gateway on another node it prints
  the command to run there.
- **The ISDN exchange (or any container) reaches the modem through a relay unit**, not through
  `modem_tcp` with an allow list: `wsh-retronet line CTID [--dir DIR]` runs
  `wsh-retronet-ctline@<ctid>`, a `socat` that listens on `retro-modem.sock` in a directory the
  container mounts (its own `--dir` mount point, or a new one at `/var/lib/wsh-retro`) and connects
  each caller to the node's modem socket. Chosen because a socket owned by the container's root
  with mode 0600 is the VMs' model (file permissions on the node), nothing listens on the LAN, an
  allow list by address is spoofable on the segment and breaks with DHCP, and it does not depend
  on the gateway's uplink address. `modem_tcp` stays for callers on other nodes.
- **The relay units are hardened** (`systemd-analyze security`: 1.8 for `wsh-retronet-modem@`, 2.2
  for `wsh-retronet-ctline@`): a system call filter, no kernel, proc, device or IPC access, address
  families UNIX and IP only. The relay keeps `CAP_DAC_OVERRIDE` to open QEMU's socket and the
  modem's; the container line also `CAP_CHOWN` and `CAP_FOWNER` to hand its socket to the
  container's root.
- **The Docker bridge rule is a unit:** `wsh-retronet bridge BRIDGE [--off]` enables
  `wsh-retronet-docker-bridge@<bridge>` (`iptables -I DOCKER-USER -i BR -o BR -j ACCEPT`, wanted by
  and part of `docker.service`, so it comes back when Docker restarts). `create` turns it on for a
  Linux bridge on a node where Docker runs; an Open vSwitch bridge needs none and is refused.

Tested: the hermetic test (CI) with a NIC guest (`retrohost`) that the calls ping and fetch from and
that connects back to the call's address (proxy ARP), the same with `guest_forwarding = no`, the
logins (refusals of addresses in the pool, the DHCP range, the gateway and another subnet, and of a
duplicate user), MS-CHAPv2 with a wrong and the right password and the fixed address, MPPE refused
without and accepted with `require-mppe-128`, a second call with the fixed-address login hung up
while the first goes on, and the tiny QEMU guest dialling 5555, 5557, 5559 and 5560. The package
test: the container line's unit command line (socket owner and mode, two callers), the bridge unit
against a stub `iptables`, `line --address|--login`, `line CTID`, `bridge`, `create` on a node with
Docker. `ct-lxc.sh` (CI): forwarding and proxy ARP in unprivileged LXC, on and off.

On a node (the test node, 2026-12-23, `wsh-retronet` 0.5+g1ed55ad, a template and an OCI archive built
from this branch; all removed afterwards):

- A Proxmox VE VM (the tiny guest booted with `-kernel`) on a `line --address` relay, the hardened
  unit: 5555 from the pool and the page from a NIC guest on the segment, then 5557, 5559 and 5560
  (MPPE 128-bit) with its fixed address.
- A new container from the newer template on the state volume of one made from the 0.8 template
  (`pct move-volume`): settings, a hand-written login list and other files kept; forwarding on for
  the retro side, off for the uplink and `ip_forward`.
- **A container from the OCI image** (`docker save` output, which is an OCI layout; Proxmox VE 9.3
  `pct create` takes it, sets `entrypoint` from the image and turns on host-managed networking):
  unprivileged, `dev0: /dev/ppp`, it ran the modem and PPP calls from the node. Proxy ARP: with
  forwarding off no answer and no ping either way; with `guest_forwarding = yes` the gateway answers
  ARP for the call's address, and the call and a NIC guest ping each other and the call fetches the
  guest's page. The image's settings had to come from the container's environment
  (`RETRONET_ADDRESS`, …): `retronet.conf` on the state volume is read only by the template's init
  or with `RETRONET_CONFIG` set. `pct set --env` writes one `lxc.environment.runtime` line per
  variable only when the NUL bytes are real; with a literal `\0` it wrote one line.
- The bridge unit on a transient Linux bridge with Docker running: off, a container guest got no
  DHCP lease; on, it did; the rule came back after `systemctl restart docker`.
- The ISDN exchange container: `line <ctid> --dir /var/lib/wsh-isdn` put `retro-modem.sock` (owner its
  root, 0600) beside its existing socket; from inside, `AT`, `ATI` and a call to 5555 (`CONNECT`,
  then PPP) worked. On 2026-12-25 (package 0.4+g1b490bc) the exchange itself used it
  (`cc-echo.py --ppp-modem unix:/var/lib/wsh-isdn/retro-modem.sock`): an SS-10 guest's ISDN call to
  2001 got `CONNECT 115200`, 10.0.99.200 and VintageHive's page, with no hand-run relay on the node.
- **A DOS guest by NIC:** FreeDOS 1.3 with the Crynwr `PCNTPK` packet driver (QEMU's `pcnet`) and
  mTCP from the FreeDOS packages: `DHCP` got a lease, the gateway as router and DNS server; `HTGET`
  fetched VintageHive's home page and the archived `www.netscape.com` ("Netcenter").

Learned:

- A gateway with 512 MiB thrashed (VintageHive alone near 480 MiB, cgroup `memory.high` hit 1.8
  million times, `pct exec` hung); `create`'s default 1024 MiB is the floor.
- Not verified: Windows GUI dialers on 5557, 5559 and 5560 (Windows 95, NT 4, XP); the owner's
  Windows VMs were not changed for it.

## The modem's carrier, the bridge unit, upgrades and macvlan

Four leftovers of stage 3, done 2026-12-25.

### The modem's carrier: the far end's hang-up reaches the guest

With `modemctl` DCD showed whether a peer was connected, and the relay is connected all the time
(with `modemctl-wait` it waits for the guest's first byte), so the guest saw carrier in command mode
and kept it after the far end hung up. A guest that waits for carrier, or ends a call when it goes
(pppd's `modem`, Windows' modem driver, a terminal program's status), never noticed.

- **QEMU: `modemctl-carrier`** (ours, pve-qemu `wsh/0461`, qtest additions `wsh/0462`): the peer
  acts as the modem and sends the modem's status lines in its data. `0xff` starts a status byte:
  `0xff 0xff` is one `0xff` of data, `0xff` followed by `0x00`-`0x03` sets DCD (bit 0) and RI
  (bit 1), any other byte after `0xff` is dropped with it. DSR is on while a peer is connected (the
  modem is there), every line is off without one, and DCD starts off for each new peer. The
  guest's data to the peer is unchanged (nothing to escape that way). It needs `modemctl` and is
  refused with `telnet`, whose IAC handling uses the same byte. Our code, so a QEMU candidate as
  well as a LEMU one (LEMU's `modemctl` is the base).
- **qemu-server: `serialN: socket,modemctl=1,carrier=1`** adds `modemctl-carrier=on`; `carrier=1`
  without `modemctl=1` is refused. `qm terminal` on such a port works, but the guest sees no carrier.
- **The relay: `modem-carrier`.** For a port with `modemctl-carrier` each call goes through
  `/usr/lib/wsh-retronet/modem-carrier` (Perl, `perl-base` only) instead of `cat`: it doubles each
  `0xff` from the modem and reads atduck's result codes: `CONNECT` turns the carrier on (after the
  line), `NO CARRIER` off, `OK` after the guest's `ATH`, `ATZ` or `AT&F` in online command mode off,
  and `RING` raises RI for a second or two. The relay decides at each connection whether to use it,
  from the running QEMU's command line (the pid file beside the socket and `/proc/<pid>/cmdline`),
  so a VM still running with the old setting keeps working and one restarted with `carrier=1` gets it;
  `CARRIER=0|1` in the unit's environment overrides that. The unit's `ProtectProc=invisible` became
  `default` for it: without `CAP_SYS_PTRACE` the relay could not see QEMU's process.
- **`wsh-retronet line`** sets `socket,modemctl=1,carrier=1` when qemu-server knows `carrier`
  (`--no-carrier` keeps `modemctl=1` alone, `--no-modemctl` a plain socket).

Decided:

- **In-band, escaped with `0xff`, from the peer only.** QEMU's socket chardev has one connection
  and no side channel; telnet's RFC 2217 (`NOTIFY-MODEMSTATE`) would need IAC escaping both ways, and
  QEMU's telnet mode does not escape what it sends, which breaks PPP (every frame starts `0xff
  0x03`). A QMP property set by the relay would need the VM's QMP socket, which Proxmox VE uses
  itself. A second socket per port would need qemu-server and the unit to carry two paths.
- **The relay reads the result codes, not atduck.** atduck has no out-of-band carrier signal; its
  verbal result codes (`ATV1`, the default and what Windows and chat use) are what a terminal
  program reads too. With `ATV0` (numeric codes) DCD stays off; text such as `NO CARRIER` sent by a
  BBS inside a call would end the carrier early.
- **DSR follows the relay**, as a modem that is switched on; CTS stays on (no flow control on the
  socket). RI pulses at `RING`, which the retro net's modem does not send today (no calls into a
  guest); it is there for the ISDN exchange's calls later.

Learned:

- With the carrier, opening the port without `clocal` waits for DCD, as with a real modem: the
  tiny guest's terminal calls set `clocal` with `stty` (which opens without waiting) first. pppd
  with `modem` (its default) waited for DCD after `CONNECT` and then ran as before.
- A Linux guest that redials at once after a hang-up can lose its first command: the hang-up (DTR
  drops, also when a program only opens and closes the port) makes QEMU close the relay's
  connection, and the relay connects again after 0.25 s; what the guest sends before then is
  dropped. The tiny guest waits a second; Windows' dialers wait longer by themselves.
- QEMU applies the status byte when it reads it, before the guest has read the bytes before it from
  its FIFO, so a guest can see DCD drop just before it reads `NO CARRIER`, as with a real modem.

Tested: qtest `serial-modemctl-test` (6/6, three runs; the carrier: no lines without a peer, DSR
with one, DCD and RI on and off, `0xff 0xff` as data, a reserved byte dropped, a status byte split
over two reads, every line off when DTR drops, a new peer without carrier after a half escape;
without the option a `0xff` is data; refused without `modemctl` and with `telnet`); qemu-server's
`run_serial_tests.pl` (45); the package test (96: the relay against a stand-in QEMU with and
without `modemctl-carrier` in its command line, RI for `RING`, DCD at `CONNECT`, `NO CARRIER` and
`ATH`, `0xff` doubled; `line` with and without `carrier` in qemu-server). The gateway's test:
`relay-test.py` against the real atduck (a new whitelisted BBS, 5554, hangs up 3 s after its
banner: `CONNECT`, DCD on, `NO CARRIER`, DCD off, the modem back in command mode), and with
`MODEMCTL_QEMU_DIR` the tiny guest in QEMU with `modemctl-carrier`: pppd with `modem` waited for
DCD, and a call to 5554 ended with `NO CARRIER` and DCD off in `/proc/tty/driver/serial`. On the
test node: the tiny guest in a QEMU built from this branch (run by hand, no Proxmox VE VM: the
node's `pve-qemu-kvm` was not changed) through the hardened `wsh-retronet-modem@` unit, which found
`modemctl-carrier` in QEMU's command line, and the node's gateway container: PPP on 5555 with `modem`
and the page from VintageHive, then a terminal call to VintageHive's BBS (5552): DCD off before the
call, on after `CONNECT`, and when the BBS's connection was cut inside the gateway (`ss -K`) the
guest read `NO CARRIER` and DCD was off. The unit stopped cleanly (not `failed`). Not verified: Windows (HyperTerminal's status,
DUN on a far hang-up), which needs the new `pve-qemu-kvm` on a node.

### The Docker bridge unit, against the real iptables

`wsh-retronet-docker-bridge@<bridge>` came with the container lines (above). New:
`packages/wsh-retronet/bridge-test.sh` runs the helper against the real iptables and a real Linux
bridge with `br_netfilter`, in a network namespace of its own (a privileged container in CI, `ip
netns exec` on a node): two namespaces on the bridge, the `FORWARD` policy `DROP` and the jump to
`DOCKER-USER` as Docker sets them. On the test node (iptables legacy, `br_netfilter`): the guests
did not reach each other, did with the rule (inserted once however often `add` ran), did not after
`del` (every copy removed), and did again after a flush and `add`; without a `DOCKER-USER` chain
`add` fails and `del` does nothing (11 checks). The node's own rules were the same before and
after. On a host without `br_netfilter` (the runner, nftables backend) only the rule handling runs
(7). The units now count exit 143 (socat's and the relay's on a stop's `SIGTERM`) as success, so a
stopped `wsh-retronet-ctline@` or `wsh-retronet-modem@` is no longer `failed`.

### A newer template on the same state volume

Run again 2026-12-25 on the test node, by the guide's steps, with the released templates: a
gateway from `retronet-gateway_0.8-gcee7ce9` on a throwaway bridge, with an extra setting
(`year = 1998`), a login written by hand to `dialup-users` and a file of its own on the state
volume; shut down; a new container from `retronet-gateway_0.10-g1b490bc` (`wsh-retronet create`),
its own state volume removed, the old one moved over (`pct move-volume`), the old container
destroyed, the new one started. Kept: `retronet.conf` (the year in the gateway's environment), the
admin password, the login (`retronet-dialup list`), the file, VintageHive's data (same files;
its databases changed as it ran). Healthy, forwarding on for the retro side and off for the uplink
and `ip_forward`. Nothing to fix.

### Docker with macvlan

The guide's compose file for a Docker host, run by `retronet/test/macvlan.sh` (by hand, as root on
the Docker host: it makes a dummy interface as the VLAN's parent, so never the host's uplink, and
removes everything afterwards). Docker 27.5: Docker made the VLAN interface on the parent; the
gateway was healthy; a client container on the same macvlan network got a lease from the pool, the
gateway as router and DNS server, VintageHive's home page and the archived `www.netscape.com`; it
had no ping to the internet, and TCP to the Docker host's uplink address was refused; the Docker
host had no address on the segment and could not reach the gateway there (13 checks).

Found and fixed (guide): Docker picked the retro network for the container's default route, which
the gateway removes, so the gateway had no default route and the archived web failed while
everything on the segment worked. The compose file now gives the uplink a fixed subnet and the
gateway `RETRONET_UPLINK_GATEWAY`. Not tried: the modem under Docker with macvlan.

## The bbs chardev (not part of the retro net)

LEMU's `bbs` chardev gives the guest's terminal program a `lemu>` command line with ZMODEM, YMODEM,
XMODEM and Kermit to a host folder, telnet out and `ATDT host:port` (pve-qemu `wsh/0401`-`0406`,
author kept; qtest `serial-bbs-test`, `wsh/0407`). qemu-server offers it as
`serialN: bbs[,dir=<storage>][,net=1][,baud=1][,rtscts=0|1][,xonxoff=1]`:

- **`net` is off unless set**, and only root may set it: QEMU's default is on, and its telnet
  connections come from the node itself, outside the VM's network, its firewall and the retro net's
  egress filter.
- **`ssh-keys` is never offered** (qemu-server always passes `ssh-keys=off`; it would use the node
  root's keys). pve-qemu configures with `--disable-libssh`, so `ssh` is compiled out anyway.
- **`dir` is a storage, not a path:** the folder is `bbs/<vmid>` under the path of that storage
  (dir, NFS, CIFS, CephFS ...), made with mode 0700 when the VM starts; a storage without a path
  or a disabled one is refused. A user other than root needs `Datastore.AllocateSpace` on it. With a
  folder on a local storage the VM counts as having a local resource for migration.

## Today's web: WRP (built)

Built 2026-12-25 (the owner's request of 2026-11-21). [WRP](https://github.com/tenox7/wrp), the Web
Rendering Proxy by Antoni Sawicki (Apache-2.0, Go, actively maintained: version 4.16.0 on the day),
drives a headless Chromium and sends old browsers the page as a GIF/PNG/JPEG image map, or as simple
HTML. It is the live counterpart of the archive proxy. Guide: "Today's web: WRP".

Decided:

- **In the gateway, as an image variant, off by default.** WRP and Debian's
  `chromium-headless-shell` add 587 MB to the image (381 to 968 MB; the template 116 to 292 MB
  compressed, 936 MB unpacked), and WRP takes 150 MiB idle and about 340 MiB after a few pages
  (Docker's count; 581 MiB for the gateway with WRP off, 918 MiB after eight real pages). Too much
  for every gateway, so it is the Dockerfile's stage `gateway-wrp` (published as the image's
  `<version>-wrp` and `wrp` tags and the template `retronet-gateway-wrp_<version>_amd64.tar.zst`);
  the default build (no `--target`) stays the image without it. A separate container next to the
  gateway was not chosen: it would be a second way out of the segment with its own uplink and its
  own filter, a second template, and guests would reach it past the gateway's redirects. Inside the
  gateway WRP sits behind the same egress filter as the other services, and its `wrp = yes` is one
  key in the same `retronet.conf`. `wrp = yes` in the image without WRP stops the gateway with a
  clear error.
- **Guests choose by address.** WRP listens on the gateway's address, port 8080 (`wrp_port`), with
  the name `wrp.<domain>` (`wrp_name`). With no proxy set (DHCP and dial-up guests by default) the
  guest opens `http://wrp.retro.lan:8080/`, linked from VintageHive's portal as "Today's web (WRP)"
  (a row in its `links` table, removed again when WRP is off). As an HTTP proxy, `gateway:8080`
  gives today's web for every address, `gateway:1990` stays the web of `year`: "other kinds of page
  conversion can be chosen by the proxy address", as decided at the start. VintageHive cannot pass a
  request on to WRP (it has no pass-through for local hosts), so a guest that uses VintageHive as
  its proxy needs `wrp.retro.lan` in its "No proxy for" list to reach WRP's page.
- **Today's web, for WRP only.** The first stage decided "Today's internet: no"; `wrp = yes` is the
  owner's explicit exception, and nothing else changes: guests still reach nothing beyond the
  gateway. The filter lets the user `wrp` (WRP and its Chromium) open TCP 80 and 443 on the internet
  (the private and reserved ranges stay refused), DNS through dnsmasq and, on loopback, only the
  ephemeral ports (Chromium's debugging port, which WRP drives); not the gateway's services (the
  archive cache, VintageHive, WRP's own pages), not the guests, not QUIC. `year`, `archive_mode` and
  `protoweb` do not apply to it; with `archive_mode = offline` the log says that WRP still goes out.
- **WRP's own calls home are off:** `-vercheck=` and `-archaic=` (both asked GitHub's API at start
  and daily); MCP, VNC and sixel are off by default in WRP.
- **Built from source.** A `golang:1.26-trixie` stage (pinned by digest) builds WRP at commit
  `df6efb1a3b` with `-trimpath`, modules checked against `go.sum`, and copies the licence files of
  every linked module into `/opt/wrp/licenses`; no release binary is downloaded. Chromium is
  Debian's `chromium-headless-shell` (no GTK, 104 packages instead of 170 for `chromium`; WRP's own
  image uses the headless shell too).
- **Licence.** WRP is Apache-2.0, its modules MIT, BSD-style and ISC, Mozilla's CA list in
  `breml/rootcerts` MPL-2.0; all allow shipping in the image with their licence texts.
  `tenox7/gip` has no licence file (its README: "Same as Go's standard library (BSD-style)").

Learned:

- **WRP's proxy showed local files.** A proxy request names a whole URL, and WRP navigated Chromium
  to whatever it was: `GET file:///etc/passwd HTTP/1.0` came back as a picture of the file, and
  every world-readable file in the gateway with it (VintageHive's `hive.db`, with the admin password
  and the members' logins, was mode 0644). Chromium's `URLBlocklist` policy did not help: Debian's
  headless shell reads no policies (checked: `--dump-dom file:///etc/passwd` printed the file with
  the policy in place). Fixed twice: a WRP patch (`retronet/gateway/patches/wrp-proxy-http-only.patch`,
  403 for anything but http and https; WRP's form already took only http(s)), and the state of the
  other services is no longer world-readable (VintageHive's directory and the archive cache 0750,
  the leases 0640). Worth offering to WRP's author through the owner.
- **One browser for all.** WRP is a single-user tool: one Chromium, one page at a time (a mutex),
  shared history, cookies and logins. Fine for a small retro net; documented. Any guest can use the
  *Shutdown* link; the supervisor restarts WRP after 3 s.
- **Chromium's sandbox** needs user namespaces: under Docker's default seccomp profile and in an
  unprivileged Proxmox VE container without nesting they are refused, so the init hook probes with
  `unshare` as `wrp` and adds `--no-sandbox` when it fails (logged). With `nesting=1` the sandbox
  works (tried on a node). Chromium still runs as `wrp`, without capabilities, behind the filter.
- Proxy mode serves the picture and the map under the site's own host name (`/img/…`, `/map/…`);
  WRP routes them by path whatever the host, so a browser that sends every request to the proxy
  works without settings.
- The picture of a page at 1152×600 in 216 colours was 16–43 kB for example.com, Hacker News,
  Wikipedia and BBC News, rendered in 0.6–2 s.

Tested: `retronet/test-wrp.sh` (CI job "Gateway with WRP"): the gateway with WRP between a retro
client, a LAN canary and a fake internet with a page server; the form page without `Host:`, simple
HTML mode with the page's script run, a PNG decoded (the box the script paints is red, the link
green), a click on the image map landing on the linked page (blue), WRP as the proxy with a GIF,
`file://` refused, and nothing reached on the LAN, a public name with a LAN address, the archive
cache, VintageHive or WRP's shutdown page (the canary saw nothing; the filter counted the refusals).
`retronet/test.sh` unchanged (74 checks) with the image without WRP. By hand: real pages through the
image under Docker with internet, and on a Proxmox VE node in a throwaway container made by
`wsh-retronet create` from a `-wrp` template (guide, "Tested on a node").

Not done: a retro browser in a VM guest through WRP (Netscape or IE on Windows 9x, a Sun), and a
dial-up guest using it; the guide's browser settings are from the period manuals, not tried here.

## The ISP era

Written 2026-12-19 as a plan; stage 5 started 2026-12-25 (see "Stage 5: the line side", below).
The aim is to go from "a guest reaches the 1999 web" to "a guest dials a small ISP of its time",
which in turn sits on a network of ISPs, as in the late 1990s.

How a small ISP looked then (from memory, not checked in sources): a PC with Linux, FreeBSD,
BSD/OS or SCO and a multiport serial card (4 to 32 ports) with a stack of external modems, or ISDN
cards (a BRI card is 2 calls, a PRI card 30); larger ones bought a remote access server with a PRI
and digital modems (Ascend MAX, Livingston PortMaster, 3Com Total Control, Cisco AS5200). A Sun
with SunOS or Solaris often held the users, mail and news, sometimes with an SBus multiport card.
Upstream was a leased line (64 kbit/s to 2 Mbit/s); larger ISPs peered with BGP at an exchange
point.

- **Stage 5: the ISP machine.**
  - FreeBSD 3.x or 4.x as a QEMU guest on the retro network, as the ISP its callers dial. FreeBSD
    rather than BSD/OS or SCO, which would be more authentic but need licences.
  - Dial-in lines: QEMU's `pci-serial-2x`/`pci-serial-4x` (generic 16550 cards that the BSDs and
    Linux know), one modem emulator per port (atduck, as in stage 2), `mgetty` and `pppd`, RADIUS
    optional. No new device code.
  - Its own services, of the period: BIND 8, sendmail and a POP3 server, INN, Apache 1.3, Squid,
    wu-ftpd and an ircd built with a raised `FD_SETSIZE`.
  - The gateway container stays the way out to the archived web; the ISP routes its callers to it.
- **Stage 6: ISDN.**
  - Callers dial the ISP over ISDN through an emulated exchange. Chosen after a research round
    (2026-12-19): `osmo-cc-misdn-endpoint` in NT mode, reached from QEMU over Osmocom's PH-socket,
    Euro-ISDN (ETSI) only; B channels carry PPP to the ISP. The DBRI model does audio only today;
    its ISDN side (TE/NT activation, HDLC pipes) comes first.
  - First caller: an SS-10 with SunISDN 1.0.4 through the DBRI. Later an x86 ISDN card model could
    share the same exchange.
  - A Sun variant of the ISP: an SS-20 with Solaris and an emulated SPC/S (SBus, 8 serial ports and
    a parallel port, Solaris driver `stc`) for the modem lines. The SPC/S is not emulated today.
- **Stage 7: a network of ISPs.**
  - Two or three ISPs, each with its own AS number and address block, peering with BGP over a
    shared "exchange LAN" (Zebra or `gated` on the BSDs; a Cisco 7200 in Dynamips is possible if
    the owner provides an IOS image).
  - Upstream links as plain virtual links with a period bandwidth limit (64 kbit/s to 2 Mbit/s).
  - A caller of ISP A reaches the IRC server of ISP B over BGP.

Open for later: where the ISP guests run (on a node as VMs next to the gateway, or in the lab),
whether the exchange container runs with host networking (its socket to QEMU is an abstract UNIX
socket, so the same network namespace) or behind a TCP relay, and how the ISPs' addresses fit
beside the retro subnet.

### Stage 5: the line side

Built 2026-12-25: everything between a caller's modem and the ISP's serial ports, tested with a
stand-in ISP. The FreeBSD guest came after it ("Stage 5: the FreeBSD ISP", below): its media have been
in the owner's software archive since 2026-12-25; tests download no installers.

Decided:

- **The ISP's modems are the gateway's modems.** atduck already has incoming calls (`RING`,
  auto-answer in `S0`, `ATA`) and modem-to-modem calls, so each ISP port is one more atduck modem,
  reached through a relay exactly like a caller's port. A patch (`atduck-answering-lines.patch`)
  adds answering lines: `atduck --line NUMBER=ADDRESS` listens for a line's modems, and the dial
  plan entry `<NUMBER> type=Line line=NUMBER` rings the first one not in a call; `BUSY` when all
  are in calls or none is connected (the ISP is down). The caller's `CONNECT` comes only when the
  ISP answers, as on a real line, and a hang-up on either side ends the call on both (`NO
  CARRIER`). Considered: a second modem emulator on the node per ISP port (tcpser, or our own),
  joined to the gateway by TCP; it would duplicate the AT handling, the relay and the dial plan
  that the gateway already has.
- **The gateway's setting is a list of numbers,** `modem_lines` (e.g. `5570`). Each makes
  `line-<number>.sock` in the modem's directory, beside `modem.sock`; the numbers share the dial
  plan's namespace with the others (a number used twice is refused).
- **The node's side is `wsh-retronet answer VMID NUMBER [--serial serial0,serial1]`:** one relay
  per port, `wsh-retronet-answer@<vmid>.<port>.service`, the same `modem-relay` as a caller's line
  (it connects a modem when the guest first speaks, which mgetty's modem init does; with
  `modemctl` the guest's DTR drop at the end of a call hangs up and the next init gets a fresh
  modem). `unanswer` removes them; `status` lists them. The gateway must be on the same node (no TCP
  answering lines yet).
- **Two lines on COM1 and COM2 first, no new device code.** FreeBSD 4.11's GENERIC kernel has
  `sio0` (COM1, IRQ 4) and `sio1` (COM2, IRQ 3) on, which are qemu-server's `serial0` and
  `serial1`, so an ISP with a VGA console has two dial-in lines as installed. `pci-serial-4x`, the
  plan's card, does not work with a period FreeBSD: its PCI ID (`1b36:0004`, Red Hat's, from 2012)
  is in neither `puc`'s table nor `sio`'s PCI list, and `puc` is not in 4.11's GENERIC (read in
  `sys/dev/puc/pucdata.c`, `sys/isa/sio.c` and `sys/i386/conf/GENERIC` on `releng/4.11`).
  `sio2`/`sio3` are in GENERIC but disabled, at IRQ 5 and 9; QEMU's own COM3/COM4 use IRQ 4 and 3,
  shared with COM1/COM2, which `sio` cannot share.
- **The ISP's callers live in the retro subnet,** from a small pool of the ISP's own, published on
  the segment by proxy ARP, and the ISP routes them to the gateway: they get the 1999 web, DNS and
  the redirects like any NIC guest, with no change to the gateway. A real ISP had its own block;
  that comes with stage 7.

The stand-in ISP (`retronet/test/isp.sh`, in the hermetic test) is Debian's mgetty and pppd as a
Linux ISP of the time ran them: mgetty answers the `RING` with `ATA`, shows a banner and `login:`,
and starts `pppd` when the caller speaks PPP instead (AutoPPP); PAP checks the system's own
accounts (`login`); a call takes the first free address of the pool by a lock file, as the
gateway's own calls do; busybox serves the ISP's home page. Its two "serial ports" are ptys that
`isp-line.py` connects to `line-5570.sock` at mgetty's first byte, as the node's relay does, and
hangs the pty up at `NO CARRIER`, as DCD would (a pty has no modem lines). Connecting before the
getty spoke made a call ring a line whose mgetty was still starting, whose `ATZ` then dropped it.

Tested (`retronet/test.sh`, CI): atduck listens on `line-5570.sock`; a caller with no network but
its modem dials 5570: `CONNECT` after the ISP's `ATA`, the banner, a login to a shell account and a
command there, `NO CARRIER` after `exit`; a wrong password gets no shell; PPP with PAP as the ISP's
user gets an address of the ISP's pool with the ISP as peer and the gateway as DNS server, the
ISP's home page, and the archived web through the ISP's route to the gateway; the LAN canary stays
unreachable; a second call takes the second line, a third gets `BUSY`; a line comes back after a
hang-up; a wrong PAP password is refused. The patch's own cases by hand (a Python caller and line
against atduck): hunting past a line in a call, `BUSY`, both hang-up directions, the ISP's port
closing while it rings (the caller gets `NO CARRIER`), an unknown number. The package test: the
unit's command line, `answer` on two ports, its refusals (the console port, a dial-out port, a bad
number, a container), `status`, `unanswer`.

Found in atduck and fixed in the same patch (none of it showed with one modem per call to a shell):

- Modem IDs, which a modem-to-modem call finds the far modem by, were not unique: the lowest free
  ID was looked for in a list assumed sorted but appended to, so a modem connected after one in
  the middle had gone got an ID already in use, and a call rang the wrong modem.
- A modem whose connection closed during a modem-to-modem call stayed in the call (the two
  carriers refer to each other's modem), and one that closed while ringing killed atduck: its
  `RING` timer kept it alive with its handle still in the event loop. It now hangs up first and
  leaves the event loop at once.
- A lost call said nothing in online command mode, and a call waiting for the far modem to answer
  ended silently when that modem went away; both now end with `NO CARRIER` (a modem's own `ATH`
  still says only `OK`). It mattered at once: a caller's `+++` reaches the ISP as data, the login
  prompt echoes it, and the echo escapes the ISP's own modem (as on a real Hayes modem), so the
  caller's `ATH` that followed left the ISP's getty waiting on a line with nobody on it.
- `-l` became an ambiguous abbreviation with `--line`; `--listen` is now `listen|l`.

Carrier: `answer` sets `serialN: socket,modemctl=1,carrier=1` where qemu-server knows it (as
`line` does; `--no-carrier` leaves it out), so the ISP's ports also get DCD (on at `CONNECT`, off
at `NO CARRIER`) and RI with each `RING`, through `modem-carrier`; the answer unit has
`ProtectProc=default` for the relay's look at QEMU's command line, as the modem unit has. The line side works without it too: mgetty reads `RING` and `CONNECT` as text and the
stand-in watches no modem lines; a FreeBSD ISP without it uses the call-out devices (`cuaa0`,
which do not wait for DCD) and notices a caller's hang-up by `NO CARRIER` and LCP echo instead of
DCD.

Not verified: the relay unit and `answer` with a VM on a node (the hermetic test's line is a pty; the
FreeBSD ISP's test, below, has a QEMU guest behind the same `modem-relay` in a container).

### Stage 5: the FreeBSD ISP

Built 2026-12-26: FreeBSD 4.11-RELEASE i386 as the ISP, installed by scripts into a disk that boots
as a dial-in machine, and tested in the stand-in's place. Two lab targets (`e2e/sparc/targets_dos.py`):
`freebsd411`, the base system with its console on COM1, and `freebsd411-isp`.

- **Media** (the user's own; not in the repository, not in CI): FreeBSD's disc1 (its MD5 is the one
  in the release's `CHECKSUM.MD5`), and a CD made from 46 unmodified packages of the release's
  package tree (FreeBSD published no packages disc for 4.11, and no checksums for the tree).
- **Install:** sysinstall's scripted mode over the serial console. Its Load Config takes
  `install.cfg` from a floppy only, so the answers are a FAT floppy (`answer_media.sysinstall4`). The disk is
  SCSI on an LSI 53C895A (`scsihw: lsi`): 4.11's `ata(4)` finds no bus-master DMA after SeaBIOS and
  runs the IDE disk by PIO (the file systems of a 4 GB disk were not made after 4 minutes; on SCSI the
  whole of sysinstall takes about 20 s).
- **The ISP** is one shell script (`scenarios/freebsd4-isp.sh`), kept in the guest as `isp-setup`,
  and its settings file, `/etc/isp.conf` (addresses, lines, pool, number, users): `isp-setup
  config` writes every service's configuration again after a change, `isp-setup check` tests each.
- **Console and lines:** both serial ports are lines, so the console is the screen. `isp-setup
  console serial` gives COM1 back to the console and turns the lines off.
- **Lines:** mgetty 1.1.31 on `cuaa0` and `cuaa1` from `/etc/ttys`; its AutoPPP starts `ppp -direct`
  (user-level PPP; GENERIC has a single kernel `ppp0`) with PAP against the system's accounts
  (`passwdauth`), one address of the pool per line, proxy ARP, and the ISP's own BIND as the
  callers' name server.
- **Services:** sendmail and qpopper, Apache 1.3 with `~user` pages, BIND 8 (the zone
  `retro-isp.lan`, everything else from the gateway), INN with two local groups, the base system's
  ftpd (users and anonymous), Squid 2.5 with the gateway behind it, and ircd-hybrid 7 (it needs
  the gettext package's `libintl.so.6`, which its package does not say).
- **Power:** 4.11 has no ACPI, so `qm shutdown` does nothing; `apm(4)`, off in GENERIC, is turned on
  through `/boot/kernel.conf`, and `shutdown -p now` powers the VM off.

Found on the way: 4.11's `ppp(8)` and today's Linux `pppd` agree on Deflate, and then `pppd` cannot
decompress what FreeBSD sends (receive errors, no reply to anything after a login that looks
fine). The ISP offers and takes no compression.

Tested with `retronet/test-freebsd-isp.sh` (by hand on a Docker host with KVM, with the installed disk;
not in CI): the guest in QEMU with `modemctl` and the carrier on both ports, each on the gateway's
`line-5570.sock` through the node's `modem-relay`. Passed 2026-12-26: the
stand-in's caller checks (15: the banner and a shell, a wrong password, PPP with PAP on both lines,
the home page and the archived web through the ISP, `BUSY` for a third call, lines that come back,
a wrong PAP password), the services over a PPP call (11: the ISP's names and forwarded ones, pages by
name, mail from one user to another, a refused POP3 password, a page published by FTP, anonymous
FTP, a news article posted and read, the archived web through Squid, two users chatting) and the
tiny QEMU guest's call. The guest serves its home page about 40 s after power-on. In the lab without a gateway,
`freebsd4-isp-check.py` passed too, with the lab as the modem on COM1.

On a node (2026-12-26, pve-manager 9.3.1+wsh20, pve-qemu-kvm 11.1.3-7+wsh1, qemu-server
9.2.26+wsh15, wsh-retronet 0.7): `install freebsd411-isp --check` passed in 6 min (install 77 s,
first boot 161 s, check 100 s), and plain `freebsd411` in 5. With a gateway container of its own
(this tree's template, `modem_lines = 5570`) and `wsh-retronet answer VMID 5570 --serial
serial0,serial1`, the same 15 caller checks and 11 service checks passed against the VM. The caller
was a Linux container with `pppd` on the gateway's `modem.sock`. A second gateway on the node needs
its own modem directory, which the units don't know: a drop-in pointed them at it. wsh-retronet 0.7's
`status` and `unanswer` did not see the two running answering lines, so `unanswer` left them
enabled; this tree's `status` lists them (its `unanswer` was not run). A gateway with 512 MB instead
of the default 1024 lost VintageHive to the memory limit.

#### Stage 5: what is left

1. **A VM that calls the ISP:** the ISP guest answers on a node (see above), called by a container; a
   VM on `wsh-retronet line` has not called it yet, nor has a period dialer (Windows 98).
2. **Later services:** RADIUS (an Ascend/Livingston-style server on the ISP for its own access
   lines) only if a second access server comes; stage 7's IRC network starts at the ISP's ircd.
3. **More lines.** `sio2`/`sio3` at IRQ 5 and 9 (a custom kernel, or 4.x's `boot -c` user
   configuration) with qemu-server placing `serial2`/`serial3` there (qemu-server gives no IRQ per
   port today), or a multiport card that period FreeBSD knows: QEMU's `pci-serial-4x` with the IDs
   of the Oxford OX16PCI954 (`1415:9501`, the same layout: one I/O BAR, ports 8 bytes apart, the
   standard clock), which `puc` attaches in a kernel built with `device puc`, as many ISPs' were.
   That is device code (a new PCI ID for an existing model) and a qemu-server option, so it waits
   for the first two lines working on a node.
4. **Answering lines over TCP** (the ISP on another node than the gateway): a `modem_tcp`-style
   listener per line with its own allow list, or the container line's way (`line CTID`) turned
   round.
5. **Stage 6 and 7** stay as planned above; the answering line is what the ISDN exchange's B
   channels will also ring (an `isdnr` incoming call to the ISP number) once the ISP has an ISDN
   side.

## Open

- A terminal call survives the guest's hang-up on a node without the wsh-pve qemu-server and QEMU
  (no `modemctl`): type `+++` and `ATH` first. Fixed with them (see "Modem control lines"); a Windows
  terminal program through a node with the new packages is not verified yet. The modem's carrier
  reaches the guest's DCD with `carrier=1` (see "The modem's carrier"); not verified with Windows.
- More guest dialers: Windows 95, NT 4 and XP, with their own dialers on 5557, 5559 and 5560
  (Windows 98 SE on 5555, through `line` on a node, and by NIC on an OVS retro bridge, passed
  2026-12-18; the numbers from a Linux guest in a VM on a node, and a DOS guest by NIC, passed
  2026-12-23).
- A DOS dial-up guest (a packet driver over a serial line, e.g. EtherSLIP or a PPP driver).
- One gateway for the cluster or one per node. A shared gateway needs the retro network as a VLAN or
  SDN VNet on every node; dial-up works with either since stage 2 (a TCP relay from the node that runs
  the VM, or the UNIX socket for a gateway on the same node). The image works either way.
- Whether the gateway should offer today's web later (WebOne) on a second network or proxy address.
- Where VintageHive is built from. The image builds a pinned commit of FoxCouncil/VintageHive. A
  fork exists (hwinther/VintageHive) so the source survives if upstream disappears. Later: a
  workflow that keeps the fork equal to upstream, then build from the fork. Not started.
- Whether settings per guest key on the address. A dial-up guest has a fixed address only with its
  own login (`line --address`); NIC guests get theirs from DHCP (a reservation per MAC is not built).
- Names: nothing in a package or the UI is named after AIM, ICQ, MSN or Battle.net. Client software
  for them is the user's own and is neither shipped nor downloaded by tests.
- WRP: a retro browser in a VM guest and a dial-up guest through it; whether `wsh-retronet create`
  should take `--wrp` (memory 2048, `nesting=1`, `wrp = yes`); offering the `file://` fix to WRP's
  author; WRP behind a period-looking start page instead of its own form.
