# Gateway services

Each directory here is one service of the gateway image, copied to `/etc/retronet/services.d/<name>/`.
`retronet-init` and `retronet-supervise` read these files; nothing else needs to change to add a
service (a Battle.net-compatible server or a period IRC network later, for example).

| File | Used by | Meaning |
| --- | --- | --- |
| `run` | supervisor | Starts the service in the foreground (`exec`), dropping root itself. Restarted when it exits. |
| `init` | `retronet-init` | Optional. Runs as root before any service starts, after the filter is loaded. Gets `RETRONET_GW`, `RETRONET_STATE`, `RETRONET_CFG_YEAR` and friends. Creating `$RETRONET_RUN/off/<service>` keeps the service from starting this time (a service that is off by configuration). |
| `redirects` | `retronet-init` | `<tcp\|udp> <guest port\|-> <gateway port or range>` per line. A guest connection to the guest port on any address is redirected to the gateway port; `-` only opens the gateway port to guests. |
| `dns-names` | dnsmasq | Names (and their subdomains) answered with the gateway's address. |

The services so far:

- `dns`: dnsmasq, DHCP and DNS on the retro segment.
- `archive-cache`: the archive cache (`archive_cache.py`, Python standard library only). VintageHive
  sends every Wayback lookup and fetch to it; it answers from its store under
  `/var/lib/retronet/archive-cache` and, online, fetches misses from web.archive.org. It is the only
  process the egress filter lets reach ports 80 and 443. `default-urls.txt` is the warm-up list
  (`make-default-urls.py` writes it from a VintageHive checkout).
- `vintagehive`: [VintageHive](https://github.com/FoxCouncil/VintageHive) (MIT), the archive proxy
  for the web of 1999, the portal, instant messaging (OSCAR, MSNP, YMSG), FTP, the telnet BBS, news
  and finger. Built from a pinned commit in `../gateway/Dockerfile`.
- `modem`: [atduck](https://github.com/nandhp/atduck) (GPL-2.0-or-later), a Hayes modem emulator,
  on a UNIX socket in `/run/wsh-retro/modem/` and optionally a TCP port; off unless `modem = yes`.
  `init` writes the dial plan, one `pppd` peers file per dial-up address and `/etc/ppp/pap-secrets`
  from what `retronet-init` checked (`/run/retronet/modem.env`); for a PPP number atduck runs
  `answer`, which takes a free address (a lock file per address, held by `pppd`) and becomes `pppd`.
  Its filter rules (`ppp*` like the retro segment, the TCP listener's allow-list, the telnet numbers'
  destinations) are written by `retronet-init`.

- `wrp`: [WRP](https://github.com/tenox7/wrp) (Apache-2.0), the Web Rendering Proxy, with Debian's
  headless Chromium (`browser` is the wrapper WRP starts, with the flags `init` chose); only in the
  image's stage `gateway-wrp`, off unless `wrp = yes`. Its port (`wrp_port`) and its filter rules
  (today's web on 80 and 443 for the user `wrp`, little on loopback) are written by `retronet-init`,
  not by a `redirects` file, since the port is configurable.

A service that needs the internet needs its own rule in the `output` chain written by
`retronet-init`; keep that the exception.
