"""Boot an installed sparc64 disk with more than one CPU (pve-qemu's Sun Ultra 2, `-smp 2`), check that the
guest has them all, measure what they cost idle and what they gain on parallel work, load them, and
power off. The sparc64 counterpart of smp-soak.py and netbsd-smp-soak.py.

    lab.py run scenarios/sparc64-smp.py --out /mnt/runs/u2smp --var GUEST=solaris \
        --var DISK=/mnt/runs/u2smp/disk.raw --var PASSWORD=wshlab

The disk is changed: give it a copy. It must be one installed on the Ultra 2 (install targets sol9-ultra2,
netbsd111-ultra2) and have a kernel for more than one CPU: OpenBSD's bsd.mp, Debian's -smp kernel;
NetBSD's GENERIC and Solaris do as installed. SMP=1 runs the same steps on one CPU, to compare.

  GUEST       netbsd | openbsd | debian | solaris (_sparc64.GUESTS)
  SMP         CPUs                                               (2)
  SETTLE      seconds after login before measuring               (40)
  SECONDS     seconds the idle host CPU use is measured over     (60)
  CPU_BELOW   fail unless that is below this % of a core; only at the end, so the work and the
              load run on a QEMU without the idle halt too       (none)
  WORK        rounds of the awk loop that is timed               (3000000)
  SPEEDUP     fail unless two of them at once are this many times faster than one after the other
              (none with SMP=1)                                  (1.5)
  SOAK        seconds of load, 0 = none                          (600)

The soak: SMP + 1 shell loops, each round an awk loop, a tar of the guest's programs through gzip and
gunzip, a 4 MB file fetched from the lab over the guest's own network, the same file written, synced and
read back, and 40 `expr` processes. Every result is compared with the first; the console must answer all
the time, and the CPUs must all still be there afterwards.

Metrics (result.json): cpus, boot_s, cpu_pct (idle), one_s, two_s, speedup, rounds, errors,
answer_max_s, soak_cpu_pct (QEMU's host CPU use during the soak, % of one core), poweroff_s.
"""
import http.server
import random
import re
import threading
import time

from _sparc64 import DEFAULTS as BASE, guest_defaults, login, power_off, qemu_args as sparc64_args, shell

DEFAULTS = {**BASE, "MACHINE": "ultra2", "BOOT": "c", "SMP": "2", "NET": "user", "GUEST": "", "PROMPT": "", "USER": "",
            "PASSWORD": "", "POWEROFF": "", "COMMANDS": "", "TIMEOUT": "900", "SETTLE": "40", "SECONDS": "60",
            "CPU_BELOW": "", "WORK": "3000000", "SPEEDUP": "1.5", "SOAK": "600"}

BSD_NET = "ifconfig hme0 inet 10.0.2.15 netmask 255.255.255.0 up; route add default 10.0.2.2"
FTP = "ftp -V -o - http://10.0.2.2:PORT/blob 2>/dev/null"
# per guest: how many CPUs are on, the network, awk, the programs to pack, a file over HTTP to stdout, and
# what the guest still does after its boot
SYSTEMS = {
    "netbsd": {"cpus": "sysctl -n hw.ncpuonline", "net": BSD_NET, "awk": "awk", "pack": "tar cf - bin", "get": FTP,
               "wait": "pkill makemandb; sleep 1; pkill makemandb"},
    # not tar: OpenBSD's writes the access times into its archive, so no two are the same
    "openbsd": {"cpus": "sysctl -n hw.ncpuonline", "net": BSD_NET, "awk": "awk", "pack": "cat bin/*", "get": FTP,
                "wait": "true"},
    "solaris": {"cpus": "psrinfo | grep -c on-line", "awk": "nawk", "pack": "tar cf - usr/sbin", "get": "perl /tmp/get",
                "net": "ifconfig hme0 plumb; ifconfig hme0 10.0.2.15 netmask 255.255.255.0 up; route add default 10.0.2.2",
                "wait": "true"},
    "debian": {"cpus": "nproc", "awk": "awk", "pack": "tar cf - usr/sbin", "get": "perl /tmp/get", "wait": "true",
               "net": "ip addr add 10.0.2.15/24 dev eth0; ip link set eth0 up; ip route add default via 10.0.2.2"},
}
# Solaris 9 and Debian have no HTTP client in a small install, but perl
GET = r"""use Socket; socket(S,PF_INET,SOCK_STREAM,6);
connect(S,sockaddr_in(PORT,inet_aton("10.0.2.2"))) or die;
select(S);$|=1;select(STDOUT); print S "GET /blob HTTP/1.0\r\n\r\n";
while(<S>){last if /^\r/} while(read(S,$b,65536)){print $b}"""
BLOB = 4 << 20
# one shell per copy, $1 = its number; short lines, for the tty, and no more than Solaris's /bin/sh knows
LOOP = r"""n=0
while [ -f /tmp/soak ]; do
a=`sh /tmp/sum 200000`
[ "$a" = "`cat /tmp/ref.sum`" ] || echo "$1 $n sum $a" >> /tmp/err
c=`cd /; PACK | gzip -1 | gunzip | cksum`
[ "$c" = "`cat /tmp/ref.tar`" ] || echo "$1 $n tar $c" >> /tmp/err
c=`GET | cksum`
[ "$c" = "`cat /tmp/ref.net`" ] || echo "$1 $n net $c" >> /tmp/err
cp /var/tmp/blob /var/tmp/s$1; sync; c=`cksum < /var/tmp/s$1`
[ "$c" = "`cat /tmp/ref.net`" ] || echo "$1 $n disk $c" >> /tmp/err
i=0; while [ $i -lt 40 ]; do i=`expr $i + 1`; done
n=`expr $n + 1`; echo $n > /tmp/n$1
done"""


def qemu_args(v, out):
    if v["GUEST"] not in SYSTEMS:
        raise SystemExit(f"set GUEST to one of {', '.join(SYSTEMS)}")
    guest_defaults(v)
    return sparc64_args(v, out)


def serve():
    """A web server on the host's loopback (the guest's 10.0.2.2) with one file; returns its port."""
    blob = random.Random(2).randbytes(BLOB)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def put(m, path, text):
    """Write text into a guest file with a here-document and wait for the shell."""
    m.send(f"cat > {path} <<'EOF'\r")
    for line in text.split("\n"):
        m.send(line + "\r")
        time.sleep(0.05)  # the serial line has no flow control
    m.send("EOF\recho WRITTEN-''DONE\r")
    m.expect(r"^WRITTEN-DONE", 120)


def last(m, command, timeout=300):
    """The last line a command prints."""
    lines = [x.strip() for x in shell(m, command, timeout)[0].split("\n") if x.strip()]
    return lines[-1] if lines else ""


def check_cpus(m, guest, want):
    n = last(m, guest["cpus"])
    if n != want:
        raise AssertionError(f"the guest has {n} CPUs, expected {want}")
    m.metrics["cpus"] = int(n)


def speedup(m, v):
    def best(command):
        return min(shell(m, command, 900)[1] for _ in range(3))
    job = f"sh /tmp/sum {v['WORK']} >/dev/null"
    one, two = best(job), best(f"{job} & {job} & wait")
    gain = 2 * one / two
    m.metrics.update(one_s=round(one, 1), two_s=round(two, 1), speedup=round(gain, 2))
    m.log(f"one job {one:.1f}s, two at once {two:.1f}s: {gain:.2f} times as fast as one after the other")
    if int(v["SMP"]) > 1 and gain < float(v["SPEEDUP"]):
        raise AssertionError(f"two jobs at once are only {gain:.2f} times as fast, expected {v['SPEEDUP']}")


def soak(m, v, guest, get):
    shell(m, f"cd /; {guest['pack']} | gzip -1 | gunzip | cksum > /tmp/ref.tar; sh /tmp/sum 200000 > /tmp/ref.sum")
    shell(m, f"{get} > /var/tmp/blob; cksum < /var/tmp/blob > /tmp/ref.net")
    size = last(m, "cat /tmp/ref.net")
    if str(BLOB) not in size:
        raise AssertionError(f"the file over the network has the wrong size: {size!r}")
    put(m, "/tmp/loop", LOOP.replace("PACK", guest["pack"]).replace("GET", get))
    shell(m, "rm -f /tmp/n[0-9]; cp /dev/null /tmp/err; touch /tmp/soak")
    start, used = time.time(), m.cpu_seconds()
    shell(m, " ".join(f"sh /tmp/loop {i} &" for i in range(int(v["SMP"]) + 1)) + " true")
    slowest = 0
    while time.time() - start < int(v["SOAK"]):
        time.sleep(30)
        out, t = shell(m, "cat /tmp/n[0-9] /tmp/err 2>/dev/null; date", 180)
        slowest = max(slowest, t)
        m.log(f"soak {time.time() - start:.0f}s, answer after {t:.1f}s: {' '.join(out.split())[-200:]}")
    pct = 100 * (m.cpu_seconds() - used) / (time.time() - start)
    m.metrics.update(soak_cpu_pct=round(pct), answer_max_s=round(slowest, 1))
    shell(m, "rm /tmp/soak; wait", 900)
    errors, _ = shell(m, "cat /tmp/err")
    rounds = [int(x) for x in re.findall(r"^(\d+)\s*$", shell(m, "cat /tmp/n[0-9]")[0], re.M)]
    bad = re.findall(r"^\d+ \d+ (?:sum|tar|net|disk) .*$", errors, re.M)
    m.metrics.update(rounds=sum(rounds), errors=len(bad))
    m.snap("after the soak")
    if bad:
        raise AssertionError("wrong results in the soak:\n" + "\n".join(bad))
    if len(rounds) != int(v["SMP"]) + 1:
        raise AssertionError(f"only {len(rounds)} of the loops finished a round")


def run(m, v):
    guest = SYSTEMS[v["GUEST"]]
    port = str(serve())
    login(m, v, int(v["TIMEOUT"]))
    m.metrics["boot_s"] = round(m.elapsed(), 1)
    check_cpus(m, guest, v["SMP"])
    shell(m, guest["wait"])
    shell(m, guest["net"])
    put(m, "/tmp/get", GET.replace("PORT", port))
    put(m, "/tmp/sum", f"{guest['awk']} \"BEGIN{{for(i=0;i<$1;i++)s=(s+i*i)%9973;print s}}\" </dev/null")
    time.sleep(int(v["SETTLE"]))
    m.cpu_use(int(v["SECONDS"]))
    speedup(m, v)
    if int(v["SOAK"]):
        soak(m, v, guest, guest["get"].replace("PORT", port))
        check_cpus(m, guest, v["SMP"])
    m.metrics["poweroff_s"] = round(power_off(m, v), 1)
    pct = m.metrics["cpu_pct"]
    if v["CPU_BELOW"] and pct >= float(v["CPU_BELOW"]):
        raise AssertionError(f"idle host CPU use {pct}% of a core, expected below {v['CPU_BELOW']}%; the rest passed")
