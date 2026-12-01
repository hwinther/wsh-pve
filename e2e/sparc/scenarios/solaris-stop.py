"""What a way of stopping Solaris does to its disk: `init 0`, Stop-A and the PROM's `sync`, or QEMU
stopped with Solaris running. Two runs per stop, the second on a copy of the image the stop left:

    # on the cg3 (with the ttya login of solaris-fb-attach.py STEP=serial LOGIN=1 on the disk)
    lab.py run scenarios/solaris-stop.py --out <out> --var STEP=stop --var METHOD=stop-a \
        --var VGA=cg3 --var DISK=<disk copy> --var PRE=<image to make> ...
    # on ttya, the next boot from a copy of that image
    lab.py run scenarios/solaris-stop.py --out <out2> --var STEP=check \
        --var DISK=<copy of PRE> --var KNOWN=<out>/known.txt ...

STEP=stop boots, logs in on ttya, with LOAD=1 starts openwin, writes and syncs KNOWN_FILES files on
every UFS file system (their cksums: known.txt), waits SETTLE s, with LOAD=1 starts a loop that writes
and removes files on every UFS file system, waits SETTLE s more and stops the machine:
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
Evidence: files.txt, known.txt, boot.txt, fsck.txt, frames/ and fb-console.txt, result.json metrics.
"""
import collections
import json
import os
import re
import subprocess
import time

from _sparc32 import DEFAULTS as BASE, power_off, prom_boot, qemu_args as sparc32_args
from _solaris_fb import (MAINTENANCE, Frames, ask, prom_type, record, serial_login, sh, ttya_login,
                         ufs_states)

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "STEP": "", "METHOD": "", "LOAD": "",
            "ROOT_PASSWORD": "", "SETTLE": "60", "KNOWN_FILES": "15", "KNOWN": "", "PRE": "", "INODES": "", "REPAIR": ""}
LOAD_PARTS = "/usr/bin/vi /usr/bin/ksh"  # what each file of the write loop holds


def qemu_args(v, out):
    if v["STEP"] == "stop" and (v["METHOD"] not in ("init0", "stop-a", "hard") or not v["PRE"]):
        raise SystemExit("STEP=stop: METHOD=init0, stop-a or hard, and PRE=<image to make>")
    if v["STEP"] not in ("stop", "check", "audit"):
        raise SystemExit("set STEP=stop, check or audit")
    if v["STEP"] == "audit" and not v.get("DISK2"):
        raise SystemExit("STEP=audit: set DISK2=<image to check>")
    v["CONSOLE"] = "fb" if v["STEP"] == "stop" else "serial"
    return sparc32_args(v, out)


def ufs_mounts(m):
    _, out = sh(m, "mount")
    return re.findall(r"^(/\S*) on /dev/dsk/\S+ ", out, re.M)


def path(mount, name):
    return mount.rstrip("/") + "/" + name


def copy_image(m, v, what):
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


def stop_a(m, v, events):
    m.fb_key("stop", "a")
    time.sleep(5)
    m.metrics["prom_pc"] = re.search(r"pc: ([0-9a-f]+)", m.hmp("info registers")).group(1)
    m.snap("Stop-A: the PROM prompt")
    events.clear()
    m.fb_type("sync\r", hold=100, delay=0.3)
    m.log("sync typed")
    end = time.time() + 900
    while not any(e["event"] == "RESET" for e in events):
        m._check_alive()
        if time.time() > end:
            m.snap("no reset after sync")
            raise AssertionError("no reset within 900 s of `sync` (see frames/)")
        time.sleep(0.2)
    m.qmp.cmd("stop")  # the PROM's self test takes seconds: nothing is on its way to the disk yet
    m.log("guest reset: " + json.dumps([e for e in events if e["event"] == "RESET"][0]))
    m.snap("paused at the reset")
    copy_image(m, v, "reset after sync")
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
    frames = Frames(m, every=0.5)
    events = catch_events(m)
    prom_type(m, "boot disk")
    ttya_login(m, v)
    mounts = ufs_mounts(m)
    m.metrics["mounts"] = mounts
    m.metrics["ufs_running"] = ufs_states(v["DISK"])
    if v["LOAD"]:
        start_openwin(m)
    write_known(m, v, mounts)
    time.sleep(int(v["SETTLE"]))
    if v["LOAD"]:
        start_load(m, mounts)
    time.sleep(int(v["SETTLE"]))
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
        elif stop_a(m, v, events):
            ttya_login(m, v)
            ask(m, "files.txt", ["grep -n 'panic\\|syncing\\|dump\\|fsck' /var/adm/messages | tail -20"])
            m.metrics["ufs_rebooted"] = ufs_states(v["DISK"])
            check_files(m, v, mounts)
            m.send("sync; init 0\r")
            m.fb_expect(r"Program\s+terminated", 600, 5)
    finally:
        frames.text()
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
    m.metrics["ufs_start"] = ufs_states(v["DISK"])
    {"stop": stop, "check": check, "audit": audit}[v["STEP"]](m, v)
    m.metrics["ufs_end"] = ufs_states(v["DISK"])
