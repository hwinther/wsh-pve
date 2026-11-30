"""Load a multiprocessor NetBSD sparc guest for a while and check that it stays up with every CPU
attached, the NetBSD counterpart of smp-soak.py. Boots an installed NetBSD 11.1 disk (SS-20, OpenBIOS)
with the install CD on target 6; while the disk still runs the GENERIC kernel (one CPU), it puts the
CD's GENERIC.MP kernel in place as /netbsd (the old one stays as /netbsd.generic), reboots into it,
and ends with `halt -p`.

    lab.py run scenarios/netbsd-smp-soak.py --out /mnt/runs/nbs --var DISK=<copy of an installed disk> \
        --var ISO=/mnt/os/iso/other-os/NetBSD-11.1-sparc.iso --var MACHINE=SS-20 --var SMP=2 \
        --var ROOT_PASSWORD=wshlab --var SOAK=600

Steps: `sysctl hw.ncpu` must equal SMP and dmesg must show the secondary CPUs started; QEMU's host CPU
use at the idle shell over SECONDS (below CPU_BELOW); the soak: SMP + 1 shell loops for SOAK
seconds, each round running an `awk` loop, a tar of /bin through gzip/gunzip (its cksum checked
against a reference), a 10 MB write with `sync` and a fork loop of `expr`; every 300 s a WRITE_MB
write with `sync` from the console and `hw.ncpu` again, which must answer within 120 s (600 s for the
write). Afterwards the round counts, no cksum mismatch, `hw.ncpu` unchanged, and in the CPU time
counters (`kern.cp_time`, every CPU's user + nice + sys over the soak) every CPU at least BUSY % busy.

  SMP           CPUs (SS-20: up to 4)                                         (2)
  KERNEL        the kernel from the CD's sparc/binary/kernel/ to boot          (GENERIC.MP)
  ROOT_PASSWORD root's password (the stored install disks: wshlab)            (none)
  SETTLE        seconds after login before the idle measurement               (30)
  SECONDS       seconds the idle host CPU use is measured over                (60)
  CPU_BELOW     fail unless that is below this % of a core                    (none)
  SOAK          seconds of load, 0 = the CPU count and the idle measurement only  (600)
  WRITE_MB      the console's write every 300 s, MB                           (64)
  BUSY          the % of the soak each CPU must be busy (cp_time)              (50)

Metrics: cpus, boot_s (QEMU start to the shell in the MP kernel), cpu_pct (idle), soak_s, rounds (all
loops), cksum_errors, writes, cpu_busy (per CPU %), cpu_busy_min, soak_cpu_pct (QEMU's host CPU use
during the soak, % of one core), soak_cpu_per_vcpu.
"""
import re
import time

import _netbsd

DEFAULTS = {**_netbsd.defaults("sparc"), "MACHINE": "SS-20", "SMP": "2", "BOOT": "c", "KERNEL": "GENERIC.MP",
            "ROOT_PASSWORD": "", "SETTLE": "30", "SECONDS": "60", "CPU_BELOW": "", "SOAK": "600",
            "WRITE_MB": "64", "BUSY": "50"}

# The soak's loop, one shell per copy: $1 = its number. Lines short enough for the tty.
LOOP = r"""n=0
while [ -f /tmp/soak ]; do
awk 'BEGIN{for(i=0;i<200000;i++)s=(s+i*i)%9973;print s}' >/dev/null
c=`cd /; tar cf - bin | gzip -1 | gunzip | cksum`
[ "$c" = "`cat /tmp/ref`" ] || echo "$1 $n $c" >> /tmp/soak.err
dd if=/dev/zero of=/var/tmp/soak$1 bs=64k count=160 2>/dev/null; sync
rm -f /var/tmp/soak$1
i=0; while [ $i -lt 20 ]; do i=`expr $i + 1`; done
n=`expr $n + 1`; echo $n > /tmp/soak.n$1
done"""


def qemu_args(v, out):
    if not v.get("ISO"):
        raise SystemExit("set ISO=<the NetBSD sparc CD> (its kernel goes onto the disk)")
    return _netbsd.qemu_args(v, out)


def timed(m, command, timeout=600):
    """Run a command at root's prompt; its output and the host seconds it took."""
    t0 = time.time()
    out = _netbsd.shell(m, command, timeout)
    return out, time.time() - t0


def heredoc(m, path, lines, timeout=600):
    """Write lines into a guest file with a here-document and wait for the shell."""
    m.send(f"cat > {path} <<'EOF'\r")
    for line in lines:
        m.send(line + "\r")
    m.send("EOF\recho WRITTEN-''DONE\r")
    m.expect(r"^WRITTEN-DONE", timeout)


def ncpu(m, timeout=120):
    out = _netbsd.shell(m, "sysctl -n hw.ncpu", timeout)
    found = re.findall(r"^(\d+)\s*$", out, re.M)
    return int(found[-1]) if found else 0, out


def cp_time(m):
    """Every CPU's (busy, total) ticks from kern.cp_time.N (user nice sys intr idle)."""
    out = _netbsd.shell(m, "for c in `jot $(sysctl -n hw.ncpu) 0`; do echo CPT$c `sysctl -n kern.cp_time.$c`; done")
    ticks = {}
    for cpu, rest in re.findall(r"^CPT(\d+) (.*)$", out, re.M):
        vals = [int(x) for x in re.findall(r"= (\d+)", rest)]
        if len(vals) == 5:
            ticks[int(cpu)] = (vals[0] + vals[1] + vals[2], sum(vals))
    return ticks, out


def boot_kernel(m, v):
    """Boot the disk to root's shell; the first time on GENERIC, put the CD's KERNEL in place and
    reboot into it. Returns the kernel banner's config name."""
    _netbsd.boot_disk(m, v)
    kernel = m.expect(r"NetBSD [\d.]+ \((\S+)\)", 600).group(1)
    m.snap(f"kernel {kernel}")
    _netbsd.login(m, v["ROOT_PASSWORD"])
    if kernel == v["KERNEL"]:
        return kernel
    gz = f"/mnt/sparc/binary/kernel/netbsd-{v['KERNEL']}.gz"
    out = _netbsd.shell(m, f"mount -t cd9660 -o ro /dev/cd0a /mnt && gunzip -c {gz} > /netbsd.new && "
                           "mv /netbsd /netbsd.generic && mv /netbsd.new /netbsd && umount /mnt && "
                           "ls -l /netbsd* && echo KERNEL-''INSTALLED", 600)
    if "KERNEL-INSTALLED" not in out:
        raise AssertionError(f"installing the {v['KERNEL']} kernel failed:\n{out}")
    m.log(f"{v['KERNEL']} installed as /netbsd; rebooting")
    m.send("sync; reboot\r")
    _netbsd.boot_disk(m, v)
    kernel = m.expect(r"NetBSD [\d.]+ \((\S+)\)", 900).group(1)
    m.snap(f"kernel {kernel}")
    if kernel != v["KERNEL"]:
        raise AssertionError(f"after the reboot the kernel is {kernel}, expected {v['KERNEL']}")
    _netbsd.login(m, v["ROOT_PASSWORD"])
    return kernel


def run(m, v):
    smp = int(v["SMP"])
    boot_kernel(m, v)
    m.metrics["boot_s"] = round(m.elapsed(), 1)
    out = _netbsd.shell(m, "uname -a; dmesg | grep -E 'cpu[0-9]'")
    m.log(out)
    n, nout = ncpu(m)
    m.metrics["cpus"] = n
    m.snap("CPUs")
    if n != smp:
        raise AssertionError(f"hw.ncpu = {n}, expected {smp}:\n{nout}\n{out}")
    if smp > 1 and not re.search(r"booting secondary processors", out):
        raise AssertionError(f"no 'booting secondary processors' in dmesg:\n{out}")

    _netbsd.shell(m, "pkill makemandb; true")
    time.sleep(int(v["SETTLE"]))
    m.cpu_use(int(v["SECONDS"]), v["CPU_BELOW"] or None)
    soak = int(v["SOAK"])
    if not soak:
        _netbsd.power_off(m, v)
        return

    timed(m, "cd /; tar cf - bin | gzip -1 | gunzip | cksum > /tmp/ref; cat /tmp/ref")
    heredoc(m, "/tmp/loop.sh", LOOP.split("\n"))
    _netbsd.shell(m, "rm -f /tmp/soak.err /tmp/soak.n*; touch /tmp/soak")
    t_before, cpout = cp_time(m)
    m.log(f"cp_time before: {cpout.strip()}")
    c0, t0 = m.cpu_seconds(), time.time()
    jobs = " ".join(f"sh /tmp/loop.sh {i} &" for i in range(smp + 1))
    _netbsd.shell(m, f"{jobs} echo started")
    writes = 0
    while time.time() - t0 < soak:
        time.sleep(min(300, max(0, soak - (time.time() - t0))))
        mb = int(v["WRITE_MB"])
        _, took = timed(m, f"dd if=/dev/zero of=/var/tmp/big bs=1m count={mb} 2>/dev/null; sync; rm -f /var/tmp/big", 600)
        writes += 1
        n, out = ncpu(m)  # the guest must still answer
        m.log(f"{int(time.time() - t0)} s: {mb} MB write + sync {took:.1f} s, hw.ncpu {n}")
        if n != smp:
            raise AssertionError(f"during the soak hw.ncpu = {n}:\n{out}")
    _netbsd.shell(m, "rm /tmp/soak; wait", 900)
    m.metrics["soak_s"] = round(time.time() - t0)
    cpu = 100 * (m.cpu_seconds() - c0) / (time.time() - t0)
    m.metrics["soak_cpu_pct"] = round(cpu, 1)
    m.metrics["soak_cpu_per_vcpu"] = round(cpu / smp, 1)
    m.metrics["writes"] = writes
    t_after, cpout = cp_time(m)
    m.log(f"cp_time after: {cpout.strip()}")

    # the markers are split in the command, so that its echo doesn't contain them
    out = _netbsd.shell(m, "cat /tmp/soak.n*; echo ERR''ORS; cat /tmp/soak.err 2>/dev/null; echo UP''TIME; uptime")
    out = out[out.find("\n") + 1:]  # the command's echo
    m.snap("after the soak")
    with open(f"{m.out}/soak.txt", "w", encoding="utf-8") as f:
        f.write(out + "\ncp_time before: " + repr(t_before) + "\ncp_time after: " + repr(t_after) + "\n")
    head, _, rest = out.partition("ERRORS")
    errors, _, _ = rest.partition("UPTIME")
    m.metrics["rounds"] = sum(int(x) for x in re.findall(r"^(\d+)\s*$", head, re.M))
    m.metrics["cksum_errors"] = len([x for x in errors.splitlines() if x.strip()])
    busy = {c: round(100 * (t_after[c][0] - t_before[c][0]) / max(1, t_after[c][1] - t_before[c][1]), 1)
            for c in t_after if c in t_before}
    m.metrics["cpu_busy"] = busy
    m.metrics["cpu_busy_min"] = min(busy.values()) if busy else None
    m.log(f"metrics: {m.metrics}")
    if m.metrics["rounds"] == 0 or m.metrics["cksum_errors"]:
        raise AssertionError(f"soak: {m.metrics['rounds']} rounds, {m.metrics['cksum_errors']} cksum errors")
    if len(busy) != smp or m.metrics["cpu_busy_min"] < int(v["BUSY"]):
        raise AssertionError(f"kern.cp_time: not every CPU busy: {busy}")
    n, out = ncpu(m)
    if n != smp:
        raise AssertionError(f"after the soak hw.ncpu = {n}:\n{out}")
    _netbsd.power_off(m, v)
