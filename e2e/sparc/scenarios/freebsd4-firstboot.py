"""The first boot of a FreeBSD 4.11 that freebsd4-install.py installed, as `lab.py install` runs it: logs
in as root on COM1 (no password yet), sets root's password, turns apm(4) on (`shutdown -p` then
powers the VM off), writes the marker file, the host name and the network, optionally adds a user,
and powers off. With ISP=yes it also makes the machine the retro net's dial-in ISP: the packages disc
into the CD drive, freebsd4-isp.sh as /usr/local/sbin/isp-setup, its settings as /etc/isp.conf, then
`isp-setup packages`, `config` and `console vga`: from the next boot the console is the screen, and
COM1 and COM2 are the dial-in lines.

    lab.py run scenarios/freebsd4-firstboot.py --out /work/first --var DISK=/work/disk.raw \
        --var ROOT_PASSWORD=wshlab --var ISP=yes --var SWAPS=ide2=/work/freebsd-4.11-i386-isp-packages.iso

  ROOT_PASSWORD  root's new password, typed at passwd's prompts            (none: unchanged)
  MARKER         the lines of /etc/wsh-lab-target                         (none: no file)
  HOSTNAME       the host name; NET_DOMAIN its domain                     (freebsd; none)
  USER, USER_PASSWORD  a user to add (group wheel)                        (none)
  NET_MODE       static: NET_IP, NET_NETMASK, NET_GATEWAY, NET_DNS         (none: no network)
  NIC_NAME       the interface                                            (fxp0)
  ISP            yes: the ISP; SWAPS then names the packages disc          (none)
  ISP_CONF       lines for /etc/isp.conf after isp_conf()'s, which they override, `;` between them  (none)
"""
import ipaddress
import os

import _dos
import _freebsd4

DEFAULTS = {**_freebsd4.DEFAULTS, "ROOT_PASSWORD": "", "MARKER": "", "HOSTNAME": "freebsd", "USER": "",
            "USER_PASSWORD": "", "NET_MODE": "", "NET_IP": "", "NET_NETMASK": "", "NET_GATEWAY": "", "NET_DNS": "",
            "NET_DOMAIN": "", "NIC_NAME": "fxp0", "ISP": "", "ISP_CONF": ""}
MARKER_FILE = "/etc/wsh-lab-target"
ISP_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "freebsd4-isp.sh")
# the ISP on the retro net when no --ip says otherwise: the gateway's subnet and address (RETRONET.md)
ISP_IP, ISP_NETMASK, ISP_DOMAIN = "192.168.99.70", "255.255.255.0", "retro-isp.lan"


def qemu_args(v, out):
    return _freebsd4.qemu_args(v, out)


def isp_conf(v):
    """/etc/isp.conf from the network the installer was given: the ISP's address (its callers get the next
    two), the gateway (the subnet's first address when --gateway names none)."""
    addr = v["NET_IP"] or ISP_IP
    mask = v["NET_NETMASK"] or ISP_NETMASK
    net = ipaddress.ip_interface(f"{addr}/{mask}").network
    pool = [ipaddress.ip_address(addr) + n for n in (1, 2)]
    if any(a not in net or a == net.broadcast_address for a in pool):
        raise SystemExit(f"the ISP's callers get the two addresses after {addr}: outside {net}")
    lines = ["# The dial-in ISP's settings, read by isp-setup: after a change run `isp-setup config` and restart",
             'ISP_NAME="Retro ISP"', "# this machine's name and the ISP's domain (its own BIND serves it)",
             "ISP_HOST=isp", f"ISP_DOMAIN={v['NET_DOMAIN'] or ISP_DOMAIN}",
             "# its NIC on the retro net and the way out, the retro net's gateway", f"ISP_NIC={v['NIC_NAME']}",
             f"ISP_ADDR={addr}", f"ISP_NETMASK={mask}", f"ISP_GATEWAY={v['NET_GATEWAY'] or net.network_address + 1}",
             "# the number callers dial (the banner), the lines, and one address of the retro subnet per line",
             "ISP_NUMBER=5570", 'ISP_LINES="cuaa0 cuaa1"', f'ISP_POOL="{pool[0]} {pool[1]}"',
             "# the callers' name server (empty: this machine)", "ISP_CALLER_DNS=",
             "# the users, name:password: public lab defaults, for an isolated network only",
             'ISP_USERS="alice:alice-isp bob:bob-isp"', "# the home page's headline and the local newsgroups",
             "ISP_HOMEPAGE=RETRO-ISP-HOMEPAGE", 'ISP_NEWSGROUPS="retro.general retro.test"']
    return "\n".join(lines + [x for x in v["ISP_CONF"].split(";") if x]) + "\n"


def run(m, v):
    m.expect(_freebsd4.KERNEL, 300)
    _freebsd4.login(m)
    if v["ROOT_PASSWORD"]:
        _freebsd4.passwd(m, "root", v["ROOT_PASSWORD"])
    rc = ['apm_enable="YES"']
    if v["NET_MODE"] == "static" and v["ISP"] != "yes":
        rc.append(f'ifconfig_{v["NIC_NAME"]}="inet {v["NET_IP"]} netmask {v["NET_NETMASK"]}"')
        if v["NET_GATEWAY"]:
            rc.append(f'defaultrouter="{v["NET_GATEWAY"]}"')
    fqdn = v["HOSTNAME"] + (f".{v['NET_DOMAIN']}" if v["NET_DOMAIN"] else "")
    rc.append(f'hostname="{fqdn}"')
    _freebsd4.put(m, "/tmp/rc.add", ("\n".join(rc) + "\n").encode())
    # GENERIC has apm(4) disabled; the loader hands kernel.conf to the kernel's configuration editor
    _freebsd4.script(m, "cat /tmp/rc.add >> /etc/rc.conf && rm /tmp/rc.add && (echo enable apm0; echo quit)"
                        " > /boot/kernel.conf && grep userconfig /boot/loader.conf")
    if v["NET_DNS"]:
        dns = ([f"domain {v['NET_DOMAIN']}"] if v["NET_DOMAIN"] else []) + [f"nameserver {s}" for s in v["NET_DNS"].split()]
        _freebsd4.put(m, "/etc/resolv.conf", ("\n".join(dns) + "\n").encode())
    if v["MARKER"]:
        _freebsd4.put(m, MARKER_FILE, (v["MARKER"].rstrip("\n") + "\n").encode())
        m.snap("marker file")
    if v["USER"]:
        _freebsd4.script(m, "[ -e /home ] || { mkdir -p /usr/home && ln -s usr/home /home; }")
        _freebsd4.script(m, f"pw useradd {v['USER']} -m -s /bin/sh -G wheel")
        if v["USER_PASSWORD"]:
            _freebsd4.passwd(m, v["USER"], v["USER_PASSWORD"])
    if v["ISP"] == "yes":
        isp(m, v)
    _freebsd4.power_off(m)


def isp(m, v):
    swaps = _dos.swaps(v)
    if len(swaps) != 1:
        raise SystemExit("set SWAPS=ide2=<the ISP packages disc>")
    m.change_medium(*swaps[0])
    with open(ISP_SCRIPT, "rb") as f:
        setup = f.read()
    _freebsd4.script(m, "mkdir -p /usr/local/sbin")
    _freebsd4.put(m, "/usr/local/sbin/isp-setup", setup, "755")
    _freebsd4.put(m, "/etc/isp.conf", isp_conf(v).encode(), "600")
    _freebsd4.script(m, "mount -t cd9660 -o ro /dev/acd0c /cdrom")
    _freebsd4.script(m, "/usr/local/sbin/isp-setup packages /cdrom/packages/All", 600)
    m.snap("ISP packages")
    _freebsd4.script(m, "umount /cdrom", fail=False)
    m.change_medium(swaps[0][0], "none")
    _freebsd4.script(m, "/usr/local/sbin/isp-setup config")
    _freebsd4.script(m, "/usr/local/sbin/isp-setup console vga")
    m.snap("ISP configured")
