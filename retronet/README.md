# Retro net gateway

One container image that is the gateway of an isolated "retro" network: DHCP and DNS for the guests,
the web of 1999 (Wayback Machine, ProtoWeb) through [VintageHive](https://github.com/FoxCouncil/VintageHive),
period services (instant messaging, FTP, a telnet BBS, news), a modem for guests that dial in on a
serial port (off by default), and an egress filter so the guests reach neither the node nor the LAN. The design is in `../RETRONET.md`; the user guide is
`docs/src/content/docs/guides/retronet.md`.

| Path | What |
| --- | --- |
| `gateway/Dockerfile` | The image: Debian 13, dnsmasq, nftables, Python for the archive cache, VintageHive (pinned commit, one patch), atduck (pinned commit, two patches) and `pppd` for the modem, tini; the patches are in `gateway/patches/` |
| `gateway/rootfs/` | `retronet-init` (configuration, filter, generated configs), `retronet-supervise`, `retronet-health`, `retronet-user`, `retronet-archive`, `retronet-warm`, the default `retronet.conf` |
| `services/` | One directory per service: run script, init hook, redirects, DNS names (see `services/README.md`); `services/archive-cache/` is the archive cache, its default warm-up list and the script that makes it; `services/modem/` is the modem |
| `gateway/ct.Dockerfile`, `gateway/ct/` | The container template for Proxmox VE: the image with ifupdown, dhcpcd and an `/sbin/init` (`ct/init`); `ct/build.sh` writes the vztmpl file |
| `version.sh` | The gateway's version (image tag and template), from git |
| `../packages/wsh-retronet/` | The node's side: the `wsh-retronet` command and `wsh-retronet-modem@.service`, the relay from a VM's serial port to the modem. Run on a Proxmox VE node with the template on 2026-12-18 (Linux and Open vSwitch retro bridges; with Docker on the node a Linux bridge needs a rule, see the guide's "Known issue") |
| `compose.yml` | The gateway between a retro network and an uplink, for a trial by hand |
| `compose.online.yml` | Adds the real internet to the trial |
| `compose.test.yml`, `test/`, `test.sh` | The hermetic test |
| `compose.freebsd-isp.yml`, `test/freebsd-isp/`, `test/isp-services.*`, `test-freebsd-isp.sh` | The ISP caller's checks against the FreeBSD ISP in QEMU, by hand |
| `compose.wrp-test.yml`, `test/wrp-client.py`, `test/wrp/`, `test-wrp.sh` | WRP's hermetic test, with the image with WRP (the Dockerfile's stage `gateway-wrp`) |

## Test

```sh
retronet/test.sh          # exit code 0 when every check passes; KEEP=1 keeps the stack running
```

No internet is needed after the images are built. The gateway's archive cache replays a synthetic
dataset (`test/dataset`, made-up pages) in offline mode; a DNS server and a small upstream stub
(`test/fakenet.py`) sit on a fake internet (192.88.99.0/24) for the cache's miss path; a canary
(`test/canary.py`) stands for the LAN; a client on the retro network takes a DHCP lease and runs
`test/client-tests.sh` (web, transparent and through the proxy; instant messaging with
`test/oscar_client.py`; isolation) and `test/cache-tests.sh`. A dial-up client runs
`test/dialup-tests.sh`: it reaches the modem over the TCP listener (from a network of its own) and
over the UNIX socket (a shared volume), speaks AT commands with `test/modem.py`, and dials with
`pppd` and `chat` (address, DNS, the web, isolation over PPP, two calls, a full pool, hang-up and
redial). A QEMU guest (`test/guest/`, built with `e2e/dialup`'s `build-guest.sh`) dials on its serial
port through the node relay's command. Then the gateway is recreated with the cache online and the
modem off: misses, the store, `retronet-warm`, export and import. The workflow
`.github/workflows/retronet.yml` runs it on pull requests that touch `retronet/`.

WRP, today's web as pictures, is in the image's stage `gateway-wrp` only (Chromium makes it 968 MB
instead of 381 MB) and off until `wrp = yes`. Its test builds that stage and checks it against a page
server on the same fake internet (`live.example.net`, `test/wrp/`):

```sh
retronet/test-wrp.sh      # KEEP=1 keeps the stack running
```

The FreeBSD ISP (RETRONET.md, "Stage 5: the FreeBSD ISP") in the stand-in ISP's place, with its services
used over a call: not in CI, since it needs the installed disk (raw, an absolute path on the
Docker host), the lab image (`e2e/sparc/Dockerfile`) and `/dev/kvm`. The disk is not changed.

```sh
ISP_DISK=/path/isp.raw LAB_IMAGE=wsh-sparc-lab retronet/test-freebsd-isp.sh
```

The Docker host needs `/dev/ppp` (`modprobe ppp_generic ppp_async`); so does `compose.yml`.
`RETRONET_TAG` sets the tag of the images it builds (default `local`).

With a remote Docker host, everything stays inside the compose networks; nothing is published.

## Trial by hand

```sh
RETRONET_ADMIN_PASSWORD=change-me-please docker compose -f retronet/compose.yml -f retronet/compose.online.yml up -d --build
docker compose -f retronet/compose.yml -f retronet/compose.online.yml run --rm guest
#   (in the guest) curl -0 http://www.netscape.com/ | head
```

With `RETRONET_MODEM=yes`, `RETRONET_MODEM_TCP=2323` and `RETRONET_MODEM_TCP_ALLOW=<your address>`
the gateway also answers as a modem on the uplink address 192.168.98.2, port 2323, for an emulator
or `socat` on the Docker host's network (the uplink is internal unless `compose.online.yml` is
added).
