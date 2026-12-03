"""What a way of stopping Solaris does to its disk: `init 0`, Stop-A and the PROM's `sync`, or QEMU
stopped with Solaris running. Two runs per stop, the second on a copy of the image the stop left:

    # on the cg3 (with the ttya login of solaris-fb-attach.py STEP=serial LOGIN=1 on the disk)
    lab.py run scenarios/solaris-stop.py --out <out> --var STEP=stop --var METHOD=stop-a \
        --var VGA=cg3 --var DISK=<disk copy> --var PRE=<image to make> ...
    # on ttya, the next boot from a copy of that image
    lab.py run scenarios/solaris-stop.py --out <out2> --var STEP=check \
        --var DISK=<copy of PRE> --var KNOWN=<out>/known.txt ...

STEP=stop boots, logs in on ttya, with OPENWIN=1 starts openwin, writes and syncs KNOWN_FILES files on
every UFS file system (their cksums: known.txt), waits SETTLE s, with WRITES=1 starts a loop that writes
and removes files on every UFS file system, waits SETTLE s more and stops the machine. LOAD=1 is both
(OPENWIN=0 or WRITES=0 leaves one of them out):
  init0   `init 0`, the PROM prompt, QEMU quits
  stop-a  Stop-A on the Sun keyboard (QMP send-key), `sync` at the PROM. Solaris panics and resets the
          machine; at that reset the VM is paused, the image copied to PRE, and it goes on into the next
          boot (`boot disk` typed when the PROM stops at `ok`)
  hard    QEMU quits (as `qm stop` does)
PRE gets the image as the stop left it. STEP=check boots a copy of PRE and records what the boot says
about the file systems, or, when it asks for a manual fsck, gives the maintenance shell `fsck -n` and
then `fsck -y` (on this copy) and stops; after a boot it compares the known files with KNOWN and lists
lost+found and the files of the loop.

A file system marked clean or stable isn't checked at a boot, so inconsistencies can stay hidden until
a stop leaves it active. STEP=audit checks for that: it boots DISK (any installed disk) on ttya with
the image to check as DISK2 (read only, target 4) and runs a full `fsck -n` on each of its file
systems, none mounted; INODES (comma separated) are then looked up in its root file system.
REPAIR=1 (with DISK2_RO=0, on a copy) runs `fsck -y` twice first, and fails unless the `fsck -n`
after it finds nothing.

  ROOT_PASSWORD  root's password                              (none)
  SETTLE         seconds                                      (60)
  KNOWN_FILES    per file system (/usr is nearly full)        (15)

For repeated, recorded runs of STEP=stop (stop_runs.py runs them in a fixed order); all off by default:
  OPENWIN        1 = openwin before the known files (needs a working /dev/fb)   (LOAD)
  WRITES         1 = the write loop                                              (LOAD)
  LOAD_STOP      seconds: the write loop is killed that long before the stop (its start stays SETTLE s
                 before the stop), and `ps -ef` must show neither it nor its `cat` before the stop, or
                 the run fails; no `sync` is sent. Needs WRITES, less than SETTLE         (none)
  FRAMES_BEFORE  seconds: frames/ starts that long before the stop instead of at the boot, and with
                 METHOD=stop-a ends at the reset with one more frame (`-reset`)          (none)
  FRAMES_LIMIT   frames/ keeps at most this many                                  (900)
  SNAPSHOTS      1 = `info registers`, `info blockstats` and `info qtree` into monitor.txt 3 s before
                 the stop and, with METHOD=stop-a, at `ok`, 20 s after `sync` (left out when the reset
                 came first) and paused at the reset; SNAP_LEAD s before the stop also `ps -ef` and the
                 loop's newest file on each file system into guest-before.txt
  SNAP_LEAD      seconds before the stop that guest-before.txt starts: more than LOAD_STOP, at most
                 SETTLE                                                            (25, with SNAPSHOTS)
In a recorded run (any setting above) the stop comes at its planned time (SETTLE s after the loop's
start): LOAD_STOP, FRAMES_BEFORE and the leads count back from it, and nothing delays it. The guest's
commands that would start less than 3 s before the next step (the loop's kill, or the stop) and the
monitor views that would start after the stop are left out and listed in the metrics
(`snapshot_skipped`); `timeline` has each step's planned and actual time, `stop_a_late_s` the stop's.
  END_AT_RESET   1 = METHOD=stop-a ends at the reset: the image copied to PRE, then QEMU quits without
                 the next boot. With no reset within 900 s of `sync`: paused, `info registers` three
                 times (monitor.txt), the image copied to PRE, and the run fails
  FREE_FLOOR_GB  GB (10^9 bytes) that must be free where PRE goes before it is copied   (none)
  RUN_ID, ARM    go into result.json (metrics.run). RUN_ID also turns on the run data there: the sha256
                 of BASE, of DISK before the boot and of PRE, the pve-qemu-kvm version (`dpkg-query`,
                 `dpkg -V`), QEMU's and the PROM's sha256, the scenario's commit and its files' sha256,
                 and the host at the start and at the end (load average, free space, the QEMU processes
                 and containers it can see, and what it can't)                           (none)
  BASE           the base image DISK was copied from (only read)                  (none)
  TRACE_EVENTS   QEMU trace events (exact names, comma separated) for a traced/untraced pair of groups:
                 QEMU gets `-msg timestamp=on -D <out>/trace.log`, and TRACE_LEAD s before the stop
                 every event gets an HMP `trace-event <name> on` (TRACE_ON=1) or `... off` (TRACE_ON=0,
                 the untraced group: the same monitor commands, nothing logged)                 (none)
  TRACE_ON       1 = traced, 0 = untraced (needs TRACE_EVENTS)                                  (none)
  TRACE_LEAD     seconds before the stop the trace-event commands start (needs TRACE_EVENTS)    (none)
  TRACE_CAP_MB   MB (10^6 bytes) of trace.log after which every event is turned off      (1000)
Evidence: files.txt, known.txt, boot.txt, fsck.txt, frames/ and fb-console.txt, result.json metrics;
with the settings above also monitor.txt, guest-before.txt and guest-load-stop.txt.
"""
import collections
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

from _sparc32 import DEFAULTS as BASE_DEFAULTS, power_off, prom_boot, qemu_args as sparc32_args
from _solaris_fb import (MAINTENANCE, Frames, ask, prom_type, record, serial_login, sh, ttya_login,
                         ufs_states)

DEFAULTS = {**BASE_DEFAULTS, "VGA": "none", "BOOT": "c", "NO_CD": "1", "STEP": "", "METHOD": "", "LOAD": "",
            "ROOT_PASSWORD": "", "SETTLE": "60", "KNOWN_FILES": "15", "KNOWN": "", "PRE": "", "INODES": "", "REPAIR": "",
            "OPENWIN": "", "WRITES": "", "LOAD_STOP": "", "FRAMES_BEFORE": "", "FRAMES_LIMIT": "", "SNAPSHOTS": "",
            "END_AT_RESET": "", "FREE_FLOOR_GB": "", "RUN_ID": "", "ARM": "", "BASE": "", "SNAP_LEAD": "",
            "TRACE_EVENTS": "", "TRACE_ON": "", "TRACE_LEAD": "", "TRACE_CAP_MB": ""}
LOAD_PARTS = "/usr/bin/vi /usr/bin/ksh"  # what each file of the write loop holds
# the write loop and the cat it runs, in `ps -ef` (the brackets keep the grep itself out)
PS_LOAD = "ps -ef | egrep '[w]shload|[c]at /usr/bin/vi'"
STOP_ONLY = ("OPENWIN", "WRITES", "LOAD_STOP", "FRAMES_BEFORE", "FRAMES_LIMIT", "SNAPSHOTS", "END_AT_RESET",
             "SNAP_LEAD", "TRACE_EVENTS", "TRACE_ON", "TRACE_LEAD", "TRACE_CAP_MB")
PRE_BOOT = {}  # run data taken in qemu_args, before QEMU starts; run() puts it into the metrics
SNAP_LEAD = 25  # default: guest-before.txt starts this long before the stop
MONITOR_LEAD = 3  # the "before the stop" monitor views, screenshot and superblocks start this long before it
GUEST_MARGIN = 3  # a guest command isn't started less than this before the next step (one takes ~1-3 s)


def _flag(v, name, default=False):
    x = v.get(name, "")
    if x == "":
        return default
    if x not in ("0", "1"):
        raise SystemExit(f"{name}={x}: 1 or 0")
    return x == "1"


def _number(v, name, minimum, kind=float, above=False):
    """None when unset; else a number of at least `minimum` (`above`: more than it)."""
    x = v.get(name, "")
    if x == "":
        return None
    try:
        n = kind(x)
    except ValueError:
        raise SystemExit(f"{name}={x}: a number") from None
    if n < minimum or (above and n == minimum):
        raise SystemExit(f"{name}={x}: {'more than' if above else 'at least'} {minimum}")
    return n


def settings(v):
    """The variables of STEP=stop as values, checked; SystemExit names the first wrong one."""
    load = bool(v.get("LOAD"))
    s = {"openwin": _flag(v, "OPENWIN", load), "writes": _flag(v, "WRITES", load),
         "load_stop": _number(v, "LOAD_STOP", 0, above=True), "frames_before": _number(v, "FRAMES_BEFORE", 0),
         "frames_limit": _number(v, "FRAMES_LIMIT", 1, int), "snapshots": _flag(v, "SNAPSHOTS"),
         "end_at_reset": _flag(v, "END_AT_RESET"), "free_floor_gb": _number(v, "FREE_FLOOR_GB", 0, above=True),
         "run_data": bool(v.get("RUN_ID"))}
    settle = int(v.get("SETTLE") or 60)
    if v.get("STEP") != "stop":
        given = [k for k in STOP_ONLY if v.get(k)]
        if given:
            raise SystemExit(f"{', '.join(given)}: only with STEP=stop")
    if s["load_stop"] is not None:
        if not s["writes"]:
            raise SystemExit("LOAD_STOP needs the write loop (WRITES=1 or LOAD=1)")
        if s["load_stop"] >= settle:
            raise SystemExit(f"LOAD_STOP={v['LOAD_STOP']} must be less than SETTLE={settle}")
    if s["frames_before"] is not None and s["frames_before"] > settle:
        raise SystemExit(f"FRAMES_BEFORE={v['FRAMES_BEFORE']} can't be more than SETTLE={settle}")
    if s["end_at_reset"] and v.get("METHOD") != "stop-a":
        raise SystemExit("END_AT_RESET=1 needs METHOD=stop-a")
    if s["frames_limit"] is None:
        s["frames_limit"] = 900
    lead = _number(v, "SNAP_LEAD", 0, above=True)
    if lead is not None and not s["snapshots"]:
        raise SystemExit("SNAP_LEAD needs SNAPSHOTS=1")
    s["snap_lead"] = (SNAP_LEAD if lead is None else lead) if s["snapshots"] else None
    if s["snap_lead"] is not None:
        if s["snap_lead"] > settle:
            raise SystemExit(f"SNAP_LEAD={s['snap_lead']:g} can't be more than SETTLE={settle}")
        if s["load_stop"] is not None and s["snap_lead"] <= s["load_stop"]:
            raise SystemExit(f"SNAP_LEAD={s['snap_lead']:g} must be more than LOAD_STOP={v['LOAD_STOP']}")
    events = [e for e in v.get("TRACE_EVENTS", "").split(",") if e]
    if events:
        bad = [e for e in events if not re.fullmatch(r"[a-z0-9_]+", e)]
        if bad:
            raise SystemExit(f"TRACE_EVENTS: exact event names only: {', '.join(bad)}")
        if v.get("TRACE"):
            raise SystemExit("TRACE_EVENTS and TRACE: one or the other")
        if v.get("TRACE_ON", "") not in ("0", "1"):
            raise SystemExit("TRACE_EVENTS needs TRACE_ON=1 (traced) or 0 (untraced)")
        lead = _number(v, "TRACE_LEAD", 0, above=True)
        if lead is None or lead > settle:
            raise SystemExit("TRACE_EVENTS needs TRACE_LEAD, more than 0 and at most SETTLE")
        s["trace"] = {"events": events, "on": v["TRACE_ON"] == "1", "lead": lead,
                      "cap": (_number(v, "TRACE_CAP_MB", 0, above=True) or 1000) * 1e6}
    elif v.get("TRACE_ON") or v.get("TRACE_LEAD") or v.get("TRACE_CAP_MB"):
        raise SystemExit("TRACE_ON, TRACE_LEAD and TRACE_CAP_MB need TRACE_EVENTS")
    else:
        s["trace"] = None
    s["recorded"] = bool(s["trace"] or s["load_stop"] is not None or s["frames_before"] is not None or v.get("FRAMES_LIMIT")
                         or s["snapshots"] or s["end_at_reset"] or s["run_data"])
    return s


def qemu_args(v, out):
    if v["STEP"] == "stop" and (v["METHOD"] not in ("init0", "stop-a", "hard") or not v["PRE"]):
        raise SystemExit("STEP=stop: METHOD=init0, stop-a or hard, and PRE=<image to make>")
    if v["STEP"] not in ("stop", "check", "audit"):
        raise SystemExit("set STEP=stop, check or audit")
    if v["STEP"] == "audit" and not v.get("DISK2"):
        raise SystemExit("STEP=audit: set DISK2=<image to check>")
    s = settings(v)
    v["CONSOLE"] = "fb" if v["STEP"] == "stop" else "serial"
    args = sparc32_args(v, out)
    if s["trace"]:
        args += ["-msg", "timestamp=on", "-D", os.path.join(out, "trace.log")]
    if s["run_data"]:
        PRE_BOOT.clear()
        PRE_BOOT.update(pre_boot_data(v))
    return args


# --- run data (RUN_ID) -------------------------------------------------------------------------------

def sha256_file(name):
    h = hashlib.sha256()
    with open(name, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _command(args, timeout=60):
    """(output, None) or (None, why it couldn't run)."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"{args[0]}: {type(e).__name__}: {e}"
    if r.returncode:
        return None, f"{' '.join(args)}: exit {r.returncode}: {(r.stderr or r.stdout).strip()[:300]}"
    return r.stdout, None


def pre_boot_data(v):
    """What RUN_ID records before QEMU starts: the images' and binaries' sha256, the package, the commit."""
    here = os.path.dirname(os.path.abspath(__file__))
    d = {"run_id": v.get("RUN_ID"), "arm": v.get("ARM"), "base": v.get("BASE") or None, "missing": []}
    if v.get("BASE"):
        d["base_sha256"] = sha256_file(v["BASE"])
    else:
        d["missing"].append("base_sha256: no BASE given")
    d["disk_sha256_before_boot"] = sha256_file(v["DISK"])
    if v.get("BASE"):
        d["disk_is_base"] = d["disk_sha256_before_boot"] == d["base_sha256"]
    qemu = shutil.which(v["QEMU"])
    if qemu:
        d["qemu"] = qemu
        d["qemu_sha256"] = sha256_file(qemu)
        out, why = _command([qemu, "--version"])
        d["qemu_version"] = out.splitlines()[0] if out else why
    else:
        d["missing"].append(f"qemu_sha256: {v['QEMU']} isn't in PATH")
    bios = os.path.join(os.environ.get("LAB_FIRMWARE", "/usr/share/kvm"), v["BIOS"])  # as _sparc32's -L
    if os.path.isfile(bios):
        d["prom"], d["prom_sha256"] = bios, sha256_file(bios)
    else:
        d["missing"].append(f"prom_sha256: {bios} isn't a file")
    out, why = _command(["dpkg-query", "-W", "-f", "${Version}", "pve-qemu-kvm"])
    d["pve_qemu_kvm"] = out
    if why:
        d["missing"].append(f"pve_qemu_kvm: {why}")
    else:
        out, why = _command(["dpkg", "-V", "pve-qemu-kvm"], 300)
        d["dpkg_verify"] = out.strip() if out is not None else why  # empty: no file differs from the package
    out, why = _command(["git", "-C", here, "rev-parse", "HEAD"])
    d["commit"] = out.strip() if out else None
    if why:
        d["missing"].append(f"commit: {why}")
    else:
        out, why = _command(["git", "-C", here, "status", "--porcelain", "--", "."])
        d["commit_dirty"] = bool(out.strip()) if out is not None else why
    d["files_sha256"] = {n: sha256_file(os.path.join(here, n)) for n in
                         ("solaris-stop.py", "_solaris_fb.py", "_sparc32.py") if os.path.isfile(os.path.join(here, n))}
    lab_py = os.path.join(os.path.dirname(here), "lab.py")
    if os.path.isfile(lab_py):
        d["files_sha256"]["lab.py"] = sha256_file(lab_py)
    return d


def host_data(v, own_pid=None):
    """The host as far as this process can see it; `not_visible` says what it can't."""
    d = {"utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "not_visible": []}
    try:
        with open("/proc/loadavg", encoding="ascii") as f:
            d["loadavg"] = [float(x) for x in f.read().split()[:3]]
        d["not_visible"].append("loadavg is the kernel's, for the whole host, also in a container")
    except OSError as e:
        d["loadavg"] = None
        d["not_visible"].append(f"loadavg: {e}")
    d["free_bytes"] = {}
    for name in ("DISK", "PRE", "BASE"):
        if v.get(name):
            where = os.path.dirname(os.path.abspath(v[name]))
            try:
                d["free_bytes"][where] = shutil.disk_usage(where).free
            except OSError as e:
                d["not_visible"].append(f"free space of {where}: {e}")
    if os.path.isdir("/proc"):
        qemus = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    argv0 = f.read().split(b"\0")[0].decode("utf-8", "replace")
            except OSError:
                continue
            if "qemu-system" in os.path.basename(argv0) and int(pid) != own_pid:
                qemus.append(os.path.basename(argv0))
        d["other_qemu_processes"] = qemus
        d["not_visible"].append("processes outside this PID namespace (other containers, the host)")
    else:
        d["other_qemu_processes"] = None
        d["not_visible"].append("processes: no /proc")
    out, why = _command(["docker", "ps", "--format", "{{.Names}} {{.Image}} {{.Status}}"], 20)
    d["containers"] = out.splitlines() if out is not None else None
    if why:
        d["not_visible"].append(f"containers: {why}")
    return d


# --- the guest ---------------------------------------------------------------------------------------

def ufs_mounts(m):
    _, out = sh(m, "mount")
    return re.findall(r"^(/\S*) on /dev/dsk/\S+ ", out, re.M)


def path(mount, name):
    return mount.rstrip("/") + "/" + name


def copy_image(m, v, what):
    floor = v.get("FREE_FLOOR_GB")
    if floor:
        where = os.path.dirname(os.path.abspath(v["PRE"]))
        free = shutil.disk_usage(where).free
        m.metrics["free_bytes_before_copy"] = free
        if free < float(floor) * 1e9:
            raise AssertionError(f"{what}: {free / 1e9:.1f} GB free in {where}, below FREE_FLOOR_GB={floor}: "
                                 "the image wasn't copied")
    subprocess.run(["cp", "--sparse=always", v["DISK"], v["PRE"]], check=True)
    m.metrics["ufs_after_stop"] = ufs_states(v["PRE"])
    m.log(f"{what}: image copied to PRE: {m.metrics['ufs_after_stop']}")


def catch_events(m):
    """Keep the QMP events lab.Qmp drops; any command (the display refresh sends them) reads them."""
    events = collections.deque()

    def read():
        while True:
            line = m.qmp.file.readline()
            if not line:
                from lab import QemuDied
                raise QemuDied("QMP connection closed")
            msg = json.loads(line)
            if "event" not in msg:
                return msg
            events.append(msg)
    m.qmp._read = read
    return events


def skipped(m, what):
    m.metrics.setdefault("snapshot_skipped", []).append(what)


def monitor(m, label, commands=("info registers", "info blockstats", "info qtree"), deadline=None):
    """The monitor's read-only views into monitor.txt under `label`; the time goes to the metrics. A view
    that would start after `deadline` (time.time()) is left out and listed."""
    t = m.elapsed()
    parts = []
    for c in commands:
        if deadline is not None and time.time() >= deadline:
            parts.append(f"## {c}\n(left out: it would start after the stop)")
            skipped(m, f"{label}: {c}")
            continue
        try:
            out = m.hmp(c)
        except Exception as e:  # keep going: a missing view is recorded, not fatal
            out = f"error: {type(e).__name__}: {e}"
        parts.append(f"## {c}\n{out.rstrip()}")
    record(m, "monitor.txt", f"=== {label} at {t:.1f} s\n" + "\n".join(parts))
    m.metrics.setdefault("snapshots", {})[label] = round(t, 1)


def start_openwin(m):
    sh(m, "HOME=/ OPENWINHOME=/usr/openwin PATH=/usr/openwin/bin:$PATH; export HOME OPENWINHOME PATH")
    sh(m, "(nohup /usr/openwin/bin/openwin < /dev/null > /tmp/openwin.log 2>&1 &)")
    end = time.time() + 300
    while time.time() < end:
        time.sleep(10)
        _, out = sh(m, "DISPLAY=:0 xdpyinfo | grep dimensions", 120)
        if "pixels" in out:
            m.fb_stable(5, 300, 1)
            return
    raise AssertionError("openwin didn't come up")


def write_known(m, v, mounts):
    n = int(v["KNOWN_FILES"])
    for mnt in mounts:
        d = path(mnt, "wshknown")
        sh(m, f"mkdir {d}; i=0; while [ $i -lt {n} ]; do i=`expr $i + 1`; (echo $i; cat /usr/bin/vi) > {d}/f$i; done")
    m.metrics["known"] = cksums(m, mounts, "known.txt")
    sh(m, "sync; sync")


def cksums(m, mounts, log):
    found = 0
    for mnt in mounts:
        _, out = sh(m, f"cksum {path(mnt, 'wshknown')}/f*")
        lines = re.findall(r"^\d+\s+\d+\s+/\S+$", out, re.M)
        found += len(lines)
        record(m, log, "\n".join(lines))
    return found


def read_cksums(name):
    """{path: "cksum size"} from a file of cksum's output."""
    with open(name, encoding="utf-8") as f:
        return {line.split(None, 2)[2].strip(): " ".join(line.split()[:2]) for line in f if line.strip()}


def start_load(m, mounts):
    sh(m, "rm -f /wshload.sh")
    for line in ("n=0", "while :; do n=`expr $n + 1`", f"for d in {' '.join(path(x, 'wshload') for x in mounts)}; do",
                 "[ -d $d ] || mkdir $d", f"cat {LOAD_PARTS} > $d/f$n; rm -f $d/f`expr $n - 10`", "done", "done"):
        sh(m, f"echo '{line}' >> /wshload.sh")
    sh(m, "(nohup sh /wshload.sh < /dev/null > /tmp/load.log 2>&1 &)")


def wait_until(t):
    left = t - time.time()
    if left > 0:
        time.sleep(left)


def stop_load(m, deadline):
    """Kill the write loop and wait until `ps -ef` shows neither it nor its cat (TERM, then KILL after
    15 s). Fails when that takes past `deadline` (the stop). Sends no sync."""
    info = {"kill_sent_s": round(m.elapsed(), 1), "signal": "TERM", "polls": 0}
    m.metrics["load_stop"] = info
    ask(m, "guest-load-stop.txt", [PS_LOAD, "kill `ps -ef | grep '[w]shload.sh' | awk '{print $2}'`"])
    for signal in ("TERM", "KILL"):
        end = time.time() + 15
        while time.time() < end:
            rc, out = sh(m, PS_LOAD)
            info["polls"] += 1
            if not out.strip():
                record(m, "guest-load-stop.txt", f"# {PS_LOAD}\n(nothing)\n[exit {rc}]")
                info["stopped_s"] = round(m.elapsed(), 1)
                if time.time() > deadline:
                    raise AssertionError(f"the write loop stopped only after the time of the stop ({info})")
                return
            time.sleep(1)
        if signal == "TERM":
            info["signal"] = "KILL"
            ask(m, "guest-load-stop.txt", [PS_LOAD, f"kill -9 `{PS_LOAD} | awk '{{print $2}}'`"])
    ask(m, "guest-load-stop.txt", [PS_LOAD])
    raise AssertionError("the write loop still runs 30 s after kill (guest-load-stop.txt)")


def load_progress(out):
    """The loop's counter: the highest f<n> in the listing, or None. Not `ls -t`'s first line: the
    loop writes several files a second and the mtimes have 1 s resolution, so ties come out in any order.
    `ls` on the ttya login prints several names a line, so every f<n> word counts."""
    ns = [int(n) for n in re.findall(r"(?<!\S)f(\d+)(?!\S)", out)]
    return max(ns) if ns else None


def guest_before(m, mounts, writes, deadline=None):
    """`ps -ef` and the loop's files per file system (the highest counter is the loop's progress). A
    command that would start after `deadline` (time.time()) is left out and listed."""
    commands = [("ps -ef", None)] + ([(f"ls {path(mnt, 'wshload')}", mnt) for mnt in mounts] if writes else [])
    progress = {}
    for c, mnt in commands:
        if deadline is not None and time.time() >= deadline:
            record(m, "guest-before.txt", f"# {c}\n(left out: too close to the next step)")
            skipped(m, f"guest: {c}")
            if mnt:
                progress[mnt] = None
            continue
        out = ask(m, "guest-before.txt", [c])
        if mnt:
            progress[mnt] = load_progress(out)
    if writes:
        m.metrics["load_progress"] = progress


def at(t, fn):
    """fn() in a thread of its own from the time t (time.time()), so a busy console can't delay it."""
    def go():
        wait_until(t)
        fn()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    return th


def plan_stop(m, v, s, mounts, t_stop):
    """A recorded run's steps before the stop, counted back from t_stop: guest-before.txt at SNAP_LEAD
    (console), the loop's kill at LOAD_STOP (console), frames/ at FRAMES_BEFORE and the monitor views,
    screenshot and superblocks at MONITOR_LEAD (each in a thread, `at`). Returns (frames holder, the
    before-thread); the caller presses Stop-A at t_stop without waiting for anything."""
    tl = m.metrics.setdefault("timeline", {})
    t0 = time.time() - m.elapsed()  # time.time() of elapsed 0

    def mark(step, planned, start, end=None):
        tl[step] = {"planned_s": round(planned - t0, 1), "start_s": round(start - t0, 1)}
        if end is not None:
            tl[step]["end_s"] = round(end - t0, 1)

    holder = {}
    if s["frames_before"] is not None:
        tf = t_stop - s["frames_before"]

        def start_frames():
            holder["frames"] = Frames(m, every=0.5, limit=s["frames_limit"])
            mark("frames", tf, time.time())
            m.metrics["frames_start_s"] = tl["frames"]["start_s"]
        at(tf, start_frames)
    if s["trace"]:
        start_trace(m, s["trace"], t_stop, mark)
    tb = t_stop - MONITOR_LEAD

    def before():
        start = time.time()
        try:
            if s["snapshots"]:
                monitor(m, "before the stop", deadline=t_stop)
            m.snap(f"before the stop ({v['METHOD']})")
            m.metrics["ufs_before_stop"] = ufs_states(v["DISK"])
        except Exception as e:  # recorded; the stop goes on
            m.metrics["before_error"] = f"{type(e).__name__}: {e}"
        mark("before the stop", tb, start, time.time())
    before_thread = at(tb, before)
    console = []
    if s["snap_lead"] is not None:
        nxt = t_stop - (s["load_stop"] if s["load_stop"] is not None else 0)
        console.append((t_stop - s["snap_lead"], "guest before",
                        lambda: guest_before(m, mounts, s["writes"], deadline=nxt - GUEST_MARGIN)))
    if s["load_stop"] is not None:
        console.append((t_stop - s["load_stop"], "load stop", lambda: stop_load(m, t_stop)))
    for planned, step, fn in sorted(console, key=lambda x: x[0]):
        wait_until(planned)
        start = time.time()
        fn()
        mark(step, planned, start, time.time())
    return holder, before_thread


def start_trace(m, tr, t_stop, mark):
    """At TRACE_LEAD before the stop: `trace-event <name> on` (or off, untraced) for every event, then a
    watcher that turns every event off once trace.log reaches the cap. Both groups send the same commands."""
    tt = t_stop - tr["lead"]
    word = "on" if tr["on"] else "off"
    info = m.metrics["trace"] = {"on": tr["on"], "events": len(tr["events"]), "lead_s": tr["lead"],
                                 "cap_bytes": int(tr["cap"])}
    log = os.path.join(m.out, "trace.log")

    def go():
        start = time.time()
        errors = []
        for ev in tr["events"]:
            try:
                out = m.hmp(f"trace-event {ev} {word}")
                if out.strip():
                    errors.append(f"{ev}: {out.strip()[:200]}")
            except Exception as e:  # recorded; the stop goes on
                errors.append(f"{ev}: {type(e).__name__}: {e}")
        mark("trace", tt, start, time.time())
        info["commands_s"] = round(time.time() - start, 2)
        if errors:
            info["errors"] = errors
        while True:
            time.sleep(0.5)
            try:
                size = os.path.getsize(log)
            except OSError:
                return
            if size >= tr["cap"]:
                try:
                    m.hmp("trace-event * off")
                    info["capped_at_s"] = round(m.elapsed(), 1)
                except Exception as e:
                    info["cap_error"] = f"{type(e).__name__}: {e}"
                return
            if getattr(m, "proc", None) is not None and m.proc.poll() is not None:
                return
    at(tt, go)


def stop_a(m, v, events, s, frames, before=None):
    m.fb_key("stop", "a")
    if s["recorded"]:
        m.metrics["stop_a_s"] = round(m.elapsed(), 1)
        if "stop_planned_s" in m.metrics:
            m.metrics["stop_a_late_s"] = round(m.metrics["stop_a_s"] - m.metrics["stop_planned_s"], 1)
    time.sleep(5)
    if before is not None:
        before.join(30)  # the "before the stop" views are written before the ones at `ok`
    m.metrics["prom_pc"] = re.search(r"pc: ([0-9a-f]+)", m.hmp("info registers")).group(1)
    if s["snapshots"]:
        monitor(m, "at ok")
    m.snap("Stop-A: the PROM prompt")
    events.clear()
    m.fb_type("sync\r", hold=100, delay=0.3)
    t_sync = time.time()
    m.log("sync typed")
    end = t_sync + 900
    later = s["snapshots"]
    while not any(e["event"] == "RESET" for e in events):
        m._check_alive()
        if later and time.time() >= t_sync + 20:
            later = False
            monitor(m, "20 s after sync")
        if time.time() > end:
            if s["end_at_reset"]:
                m.qmp.cmd("stop")
                for i in range(3):
                    monitor(m, f"no reset, paused ({i + 1} of 3)", ("info registers",))
                    time.sleep(1)
                copy_image(m, v, "no reset after sync")
            m.snap("no reset after sync")
            raise AssertionError("no reset within 900 s of `sync` (see frames/)")
        time.sleep(0.2)
    m.qmp.cmd("stop")  # the PROM's self test takes seconds: nothing is on its way to the disk yet
    if s["recorded"]:
        m.metrics["reset_after_sync_s"] = round(time.time() - t_sync, 1)
    if later:
        m.metrics.setdefault("snapshots", {})["20 s after sync"] = "left out: the reset came first"
    m.log("guest reset: " + json.dumps([e for e in events if e["event"] == "RESET"][0]))
    if s["snapshots"]:
        monitor(m, "paused at the reset")
    if s["frames_before"] is not None and frames:
        frames.stop()
        frames.save_now("reset")
    m.snap("paused at the reset")
    copy_image(m, v, "reset after sync")
    if s["end_at_reset"]:
        m.metrics["boot_after"] = "not booted (END_AT_RESET=1)"
        m.log("END_AT_RESET: QEMU quits at the reset")
        m.stop()
        return None
    m.qmp.cmd("cont")
    typed = False
    end = time.time() + 1800
    while time.time() < end:  # the boot after the panic, on the framebuffer
        m._check_alive()
        if re.search(r"ttya login:", m.text[m.pos:]):
            m.metrics["boot_after"] = "multiuser"
            return True
        text = [x for x in m.fb_text(m.screendump("_fb_poll")).splitlines() if x.strip()]
        tail = "\n".join(text[-6:])
        if re.search(r"(?i)system\s+maintenance", tail):
            m.metrics["boot_after"] = "manual fsck"
            m.snap("the boot asks for a manual fsck")
            return False
        if re.search(r"(?i)Enter\s+filename", tail):
            m.metrics["boot_after"] = "boot program asks for a file name"
            m.snap("the boot program asks for a file name")
            return False
        if not typed and text and re.fullmatch(r"\s*ok\W*", text[-1]):
            typed = True
            m.metrics["stopped_at_ok_after_reset"] = True
            m.snap("the PROM stops at ok after the reset")
            m.fb_type("boot disk\r", hold=100, delay=0.3)
        time.sleep(5)
    m.snap("no login after the reset")
    m.metrics["boot_after"] = "neither in 1800 s"
    return False


def stop(m, v):
    s = settings(v)
    frames = None if s["frames_before"] is not None else Frames(m, every=0.5, limit=s["frames_limit"])
    events = catch_events(m)
    prom_type(m, "boot disk")
    ttya_login(m, v)
    mounts = ufs_mounts(m)
    m.metrics["mounts"] = mounts
    m.metrics["ufs_running"] = ufs_states(v["DISK"])
    if s["openwin"]:
        start_openwin(m)
    write_known(m, v, mounts)
    time.sleep(int(v["SETTLE"]))
    if s["writes"]:
        start_load(m, mounts)
        if s["recorded"]:
            m.metrics["load_start_s"] = round(m.elapsed(), 1)
    t_stop = time.time() + int(v["SETTLE"])
    before = None
    if s["recorded"]:  # everything before the stop counts back from t_stop, and nothing delays it
        m.metrics["stop_planned_s"] = round(m.elapsed() + int(v["SETTLE"]), 1)
        holder, before = plan_stop(m, v, s, mounts, t_stop)
        wait_until(t_stop)
        frames = holder.get("frames", frames)
        if before.is_alive():
            m.metrics["before_still_running_at_stop"] = True
    else:
        wait_until(t_stop)
        m.snap(f"before the stop ({v['METHOD']})")
        m.metrics["ufs_before_stop"] = ufs_states(v["DISK"])
    try:
        if v["METHOD"] == "init0":
            m.send("sync; init 0\r")
            m.fb_expect(r"Program\s+terminated", 600, 5)
            m.snap("init 0: the PROM prompt")
            m.stop()
            copy_image(m, v, "init 0")
        elif v["METHOD"] == "hard":
            m.log("QEMU quits with the guest running")
            m.stop()
            copy_image(m, v, "hard stop")
        elif stop_a(m, v, events, s, frames, before):
            ttya_login(m, v)
            ask(m, "files.txt", ["grep -n 'panic\\|syncing\\|dump\\|fsck' /var/adm/messages | tail -20"])
            m.metrics["ufs_rebooted"] = ufs_states(v["DISK"])
            check_files(m, v, mounts)
            m.send("sync; init 0\r")
            m.fb_expect(r"Program\s+terminated", 600, 5)
    finally:
        if frames:
            frames.text()
            if s["frames_before"] is not None or v.get("FRAMES_LIMIT"):
                m.metrics["frames"] = {"saved": len(frames.files), "limit": frames.limit,
                                       "limit_reached": len(frames.files) >= frames.limit}
    m.stop()


def check_files(m, v, mounts):
    """The known files against KNOWN, lost+found and the loop's files; the counts go to the metrics."""
    cksums(m, mounts, "known-after.txt")
    want = read_cksums(v["KNOWN"] or os.path.join(m.out, "known.txt"))
    have = read_cksums(os.path.join(m.out, "known-after.txt"))
    m.metrics["known_ok"] = sum(have.get(p) == c for p, c in want.items())
    m.metrics["known_missing"] = sorted(p for p in want if p not in have)
    m.metrics["known_changed"] = sorted(p for p, c in want.items() if p in have and have[p] != c)
    ask(m, "files.txt", [f"cat {LOAD_PARTS} | cksum"])
    for mnt in mounts:
        ask(m, "files.txt", [f"ls -laR {path(mnt, 'lost+found')}",
                             f"ls -l {path(mnt, 'wshload')}; cksum {path(mnt, 'wshload')}/f*"])


def check(m, v):
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 600)
    i = m.expect_any([r"console login:", MAINTENANCE, r"panic\[cpu"], 1800)
    record(m, "boot.txt", m.text)
    m.metrics["boot"] = ["multiuser", "manual fsck", "panic"][i]
    for line in re.findall(r"^.*(?:is clean|is stable|being checked|fsck|FILE SYSTEM|files, |INCONSISTENC"
                           r"|SALVAGED|FIXED|UNREF|REMOVED|UNEXPECTED).*$", m.text, re.M):
        m.log("boot: " + line.strip())
    if i == 2:
        raise AssertionError("the boot after the stop panicked")
    if i == 0:
        m.send("root\r")
        if v["ROOT_PASSWORD"]:
            m.expect(r"[Pp]assword:", 60)
            m.send(v["ROOT_PASSWORD"] + "\r")
        m.expect(r"#\s*$", 120)
        sh(m, "PS1='# '; export PS1")
        ask(m, "files.txt", ["grep -n 'panic\\|syncing\\|dump\\|fsck' /var/adm/messages | tail -20"])
        check_files(m, v, ufs_mounts(m))
        power_off(m, "init 0")
        return
    m.snap("the boot asks for a manual fsck")
    m.send(v["ROOT_PASSWORD"] + "\r")
    m.expect(r"#\s*$", 120)
    sh(m, "PS1='# '; export PS1")
    raw = [f"/dev/rdsk/c0t3d0{s}" for s in ufs_states(v["DISK"])]
    ask(m, "fsck.txt", ["mount"] + [f"fsck -n -F ufs {d}" for d in raw], 900)
    ask(m, "fsck.txt", [f"fsck -y -F ufs {d}" for d in raw], 900)
    ask(m, "fsck.txt", [f"fsck -n -F ufs {d}" for d in raw], 900)
    m.metrics["ufs_after_fsck"] = ufs_states(v["DISK"])
    m.send("halt -n\r")  # the root file system changed under the kernel: no write-back
    m.expect(r"Program terminated|\nok ", 300)
    m.stop()


def audit(m, v):
    serial_login(m, v)
    sh(m, "drvconfig; disks", 300)
    states = ufs_states(v["DISK2"])
    m.metrics["ufs_audited"] = states
    if v["REPAIR"]:
        for s in list(states) * 2:  # a second pass fixes what the first changed (lost+found's link count)
            ask(m, "audit.txt", [f"fsck -y -F ufs /dev/rdsk/c0t4d0{s}"], 900)
    for s in states:
        rc, out = sh(m, f"fsck -n -F ufs /dev/rdsk/c0t4d0{s}", 900)
        record(m, "audit.txt", f"# fsck -n -F ufs /dev/rdsk/c0t4d0{s}\n{out.rstrip()}\n[exit {rc}]")
        m.metrics.setdefault("fsck_n_exit", {})[s] = rc
        m.metrics.setdefault("fsck_n_findings", {})[s] = len(re.findall(
            r"UNREF|INCORRECT|LINK COUNT|WRONG IN SUPERBLK|DUP|BAD|MISSING|UNALLOCATED", out))
    if v["REPAIR"] and any(m.metrics["fsck_n_exit"].values()):
        raise AssertionError("fsck -n still finds something after the repair (audit.txt)")
    ids = [i for i in v["INODES"].split(",") if i]
    if ids:
        match = " -o ".join(f"-inum {int(i)}" for i in ids)
        ask(m, "audit.txt", ["mount -F ufs -o ro /dev/dsk/c0t4d0s0 /mnt",
                             f"find /mnt -mount \\( {match} \\) -exec ls -lid {{}} \\;",
                             "ls -lai /mnt/lost+found; umount /mnt"], 900)
    power_off(m, "init 0")


def run(m, v):
    run_data = bool(v.get("RUN_ID"))
    if run_data:
        m.metrics["run"] = {**PRE_BOOT, "host_start": host_data(v, getattr(getattr(m, "proc", None), "pid", None))}
    m.metrics["ufs_start"] = ufs_states(v["DISK"])
    try:
        {"stop": stop, "check": check, "audit": audit}[v["STEP"]](m, v)
    finally:
        if run_data:
            r = m.metrics["run"]
            if v.get("PRE") and os.path.isfile(v["PRE"]):
                r["pre_sha256"] = sha256_file(v["PRE"])
                r["pre_superblocks"] = ufs_states(v["PRE"])
            else:
                r.setdefault("missing", []).append("pre_sha256: no PRE image")
            r["host_end"] = host_data(v)
    m.metrics["ufs_end"] = ufs_states(v["DISK"])
    if v.get("TRACE_EVENTS") and "trace" in m.metrics:
        log = os.path.join(m.out, "trace.log")
        m.metrics["trace"]["bytes"] = os.path.getsize(log) if os.path.isfile(log) else None
