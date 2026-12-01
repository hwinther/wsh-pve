"""Swap the CD of a running Solaris guest the way PVE does it, and record what the guest makes of it.

PVE changes a CD (PVE/QemuServer/Blockdev.pm, blockdev_change_medium(), machine version 10.0 and
later) with these QMP commands right after each other: blockdev-open-tray (force), blockdev-
remove-medium, blockdev-del of the throttle, format and file nodes and object-del of the throttle
group, then for a new file object-add, blockdev-add, blockdev-insert-medium and blockdev-close-tray.
pve_swap() does the same on a drive with the same node graph. The tray is open for milliseconds.

    lab.py run scenarios/solaris-cd-swap.py --out /mnt/runs/boot --var DISK=<copy of a 2.6 disk> \
        --var ROOT_PASSWORD=... --var CD_A=a.iso --var CD_B=b.iso \
        --var "STEPS=wait 20; look; swap B; wait 20; look; volcheck; look"

It's a diagnostic: it records and asserts nothing about the guest's answer, so a pass says only that
the steps ran; a command that didn't return in time is in result.json's metrics (`hung`), with what
it was (below). Each command goes to swap.jsonl, with every
QMP command, event and the drive's state (tray, lock, node) before and after a swap. STEPS,
separated by `;`:

  wait N            N seconds without touching the guest
  swap X [hold=N] [soft=N]
                    PVE's sequence to the CD in CD_X, or `none`. hold: seconds between the remove and
                    the insert with the tray open; soft: open the tray without force first and wait up
                    to that long for the guest to open it, then as usual (comparisons, PVE does neither)
  look              /etc/mnttab, ls -l /cdrom, /cdrom/cdrom0 and its id.txt, the last console messages
  volcheck          volcheck -v cdrom, then wait 5 seconds
  eject             eject cdrom in the guest
  alive LABEL       whether the vold that ran at the login still exists (`kill -0` of its PID in the
                    shell: no process is started)
  raw               the volume label at sector 16 read through /dev/rdsk (stop vold first)
  sh COMMAND        a command at the root prompt (no `;` in it)
  bg COMMAND        the same, not waited for
  trace EVENTS      turn trace events on (with a leading -, off) from here on, to trace.log
  regs              `info registers` 8 times, a second apart
  hmp COMMAND       a monitor command
  tn COMMAND        a command as root through telnet (HOSTFWD)

Variables: CD_A, CD_B, ... (the files; CD_A is in the drive at boot), ROOT_PASSWORD, STEPS,
BOOT_STEPS (steps between the kernel's banner and the login: no shell yet), and _sparc32.py's. A
command that doesn't return within SH_TIMEOUT seconds (60) gets SLOW_TIMEOUT (60) more, then a telnet
login (HOSTFWD) looks for its process. `hung` says what it was:
  slow         it returned within SLOW_TIMEOUT
  lost login   the console is at its login prompt again (the scenario logs in again)
  blocked      it didn't return, and ps in the telnet session still lists it
  no telnet    it didn't return, and the telnet login failed or ps didn't answer
  unclear      it didn't return, and ps doesn't list it (or there is no HOSTFWD)
A command that returns without any output is none of these. After the last three the scenario
records the registers, `info block` and what telnet logins see, without touching the console: one
login per command (HANG_COMMANDS), each with a time limit. Then it waits HANG_HOLD seconds (0), or
until <out>/go exists, and runs the steps of a file <out>/do when one turns up (renamed to do.N
first; the console is taken, so use `tn`, `hmp` and the swaps), and goes on after a Control-C.
HOSTFWD=<port> with NET=user forwards that port of the container's localhost to the guest's telnet
(root's login there needs CONSOLE commented out in the guest's /etc/default/login). PERSIST=1 shuts
the guest down at the end instead of stopping QEMU.
"""
import hashlib
import json
import os
import re
import socket
import time

from _sparc32 import DEFAULTS as BASE, login, power_off, prom_boot, qemu_args as sparc32_args
from lab import Timeout

DEFAULTS = {**BASE, "VGA": "none", "BOOT": "c", "NO_CD": "1", "ROOT_PASSWORD": "", "STEPS": "",
            "BOOT_STEPS": "", "SH_TIMEOUT": "60", "SLOW_TIMEOUT": "60", "PERSIST": "", "HOSTFWD": "",
            "HANG_HOLD": "0"}
DRIVE = "scsi6"
TOP, GROUP = f"drive-{DRIVE}", f"throttle-drive-{DRIVE}"


def blockdev(path):
    """The drive's blockdev as qemu-server generates it: throttle above raw above file, read only. The
    aio is `threads`: Docker's seccomp profile refuses PVE's io_uring."""
    digest = hashlib.sha256(f"drive={DRIVE},volid={path}".encode()).hexdigest()[:30]
    common = {"cache": {"direct": False, "no-flush": False}, "read-only": True}
    return {"driver": "throttle", "node-name": TOP, "throttle-group": GROUP, "read-only": True,
            "file": {"driver": "raw", "node-name": f"f{digest}", **common,
                     "file": {"driver": "file", "filename": path, "aio": "threads",
                              "node-name": f"e{digest}", **common}}}


def throttle_group():
    return {"id": GROUP, "limits": {}, "qom-type": "throttle-group"}


def qemu_args(v, out):
    args = sparc32_args({**v, "ISO": "", "NO_CD": "1"}, out)
    if v["HOSTFWD"]:
        args[args.index("user")] = f"user,hostfwd=tcp:127.0.0.1:{v['HOSTFWD']}-10.0.2.15:23"
    drive = ""
    if v.get("CD_A"):
        args += ["-object", json.dumps(throttle_group()), "-blockdev", json.dumps(blockdev(v["CD_A"]))]
        drive = f"drive={TOP},"
    args += ["-device", f"scsi-cd,channel=0,scsi-id=6,lun=0,{drive}id={DRIVE},device_id={TOP},"
                        "physical_block_size=512", "-msg", "timestamp=on"]
    if "-D" not in args:
        args += ["-D", os.path.join(out, "trace.log")]
    return args


class QmpFile:
    """The lab's QMP stream, with the events handed to `on_event` (Qmp itself drops them; they are
    read with the next command's reply, so their time is the one QEMU put in them)."""

    def __init__(self, f, on_event):
        self.f, self.on_event = f, on_event

    def readline(self):
        line = self.f.readline()
        if line:
            msg = json.loads(line)
            if "event" in msg:
                self.on_event(msg)
        return line

    def __getattr__(self, name):
        return getattr(self.f, name)


class Log:
    """swap.jsonl: one line per QMP command, event, drive state and guest command, with the times."""

    def __init__(self, m):
        self.m = m
        self.f = open(os.path.join(m.out, "swap.jsonl"), "a", encoding="utf-8")
        m.qmp.file = QmpFile(m.qmp.file, lambda msg: self.write(event=msg))

    def write(self, **what):
        self.f.write(json.dumps({"t": round(self.m.elapsed(), 3), "wall": round(time.time(), 3), **what}) + "\n")
        self.f.flush()

    def qmp(self, name, **args):
        t = time.time()
        error = None
        try:
            return self.m.qmp.cmd(name, **args)
        except RuntimeError as e:
            error = str(e)
            raise
        finally:
            if not name.startswith("query-"):
                self.write(qmp=name, args=args, error=error, ms=round((time.time() - t) * 1000, 1))

    def hmp(self, command):
        return self.m.qmp.cmd("human-monitor-command", **{"command-line": command})

    def drive(self, when):
        """The CD drive in query-block and `info block`."""
        for b in self.qmp("query-block"):
            if re.search(rf"(^|/){DRIVE}$", b.get("qdev", "")):
                ins = b.get("inserted") or {}
                d = {"when": when, "locked": b.get("locked"), "tray_open": b.get("tray_open"),
                     "node": ins.get("node-name"), "file": ins.get("file")}
                self.write(drive=d, info_block=self.hmp("info block"))
                self.m.log(f"drive {when}: locked={d['locked']} tray_open={d['tray_open']} {d['file']}")
                return d
        raise RuntimeError(f"no {DRIVE} in query-block")


def detach(log):
    """Blockdev.pm's detach(): the top node, its file children, then the throttle group."""
    nodes = {n["node-name"]: n for n in log.qmp("query-named-block-nodes")}
    queue = [TOP]
    while queue:
        name = queue.pop(0)
        if name in nodes:
            try:
                log.qmp("blockdev-del", **{"node-name": name})
            except RuntimeError as e:  # the inline children go with the top node, as with PVE
                if "Failed to find node" not in str(e):
                    raise
                continue
            queue += [c["node-name"] for c in nodes[name].get("children", []) if c["child"] == "file"]
    if TOP in nodes:
        log.qmp("object-del", id=GROUP)


def pve_swap(log, path, hold=0.0, soft=0.0):
    """Blockdev.pm's blockdev_change_medium() to `path` (None: PVE's `none`)."""
    log.drive("before the swap")
    if soft:
        log.qmp("blockdev-open-tray", id=DRIVE)
        end = time.time() + soft
        while not log.drive("asked to open")["tray_open"] and time.time() < end:
            time.sleep(1)
    log.qmp("blockdev-open-tray", force=True, id=DRIVE)
    log.qmp("blockdev-remove-medium", id=DRIVE)
    detach(log)
    if path:
        if hold:
            log.drive("tray open")
            time.sleep(hold)
        try:  # attach() removes a left-over group first
            log.qmp("object-del", id=GROUP)
        except RuntimeError:
            pass
        log.qmp("object-add", **throttle_group())
        log.qmp("blockdev-add", **blockdev(path))
        log.qmp("blockdev-insert-medium", **{"id": DRIVE, "node-name": TOP})
        log.qmp("blockdev-close-tray", id=DRIVE)
    log.drive("after the swap")


LOOK = ["grep cdrom /etc/mnttab", "ls -l /cdrom", "ls /cdrom/cdrom0/ | head -6",
        "cat /cdrom/cdrom0/id.txt", "tail -4 /var/adm/messages"]


def telnet(port, password, commands, timeout=40):
    """Log in as root through telnet and run the commands. Returns the session's text, the output of
    each command that returned, and why it ended early: None, `no login: ...` or `no reply: ...`
    (`closed` when the guest ended the session)."""
    text, replies, state = bytearray(), [], "no login"

    def until(s, pattern, end):
        start = len(text)
        while pattern not in text[start:]:
            if time.time() >= end:
                raise OSError("timed out")
            s.settimeout(max(0.1, end - time.time()))
            data = s.recv(4096)
            if not data:
                raise OSError("closed")
            for m in re.finditer(rb"\xff([\xfb\xfd])(.)", data, re.S):  # WILL -> DONT, DO -> WONT
                s.sendall(b"\xff" + (b"\xfe" if m.group(1) == b"\xfb" else b"\xfc") + m.group(2))
            text.extend(re.sub(rb"\xff[\xfb-\xfe].", b"", data, flags=re.S))
        return bytes(text[start:])

    error = None
    try:
        with socket.create_connection(("127.0.0.1", int(port)), 10) as s:
            until(s, b"login: ", time.time() + timeout)
            s.sendall(b"root\r\0")
            until(s, b"assword:", time.time() + timeout)
            s.sendall(password.encode() + b"\r\0")
            until(s, b"# ", time.time() + timeout)
            state = "no reply"
            for i, c in enumerate(commands):  # the quotes keep an echo of the line from matching
                text.extend(f"\n$ {c}\n".encode())
                s.sendall(f"{c}; echo O''K-{i}".encode() + b"\r\0")
                out = until(s, f"OK-{i}".encode(), time.time() + timeout)
                replies.append(out.decode("latin-1").replace("\r", "").rsplit(f"OK-{i}", 1)[0])
    except OSError as e:
        error = f"{state}: {e or type(e).__name__}"
        text.extend(f"\n[telnet: {error}]".encode())
    return text.decode("latin-1").replace("\r", ""), replies, error


# `lim SECONDS COMMAND` runs the command in the background and prints its output and RC= when it is
# done, or what there is after that time; `end PATTERN` then says `still running` and sends a SIGTERM
# to the processes with PATTERN in ps. No line may be longer than the pty takes (256).
LIM = ["PATH=/usr/sbin:/usr/bin:/usr/proc/bin; export PATH; f=/tmp/lim.$$",
       "V=`ps -e | awk '$NF == \"vold\" {print $1}'`",
       "lim() { t=$1; shift; (sh -c \"$*\" >$f 2>&1; echo RC=$? >>$f) & n=0; while [ $n -lt $t ]; do sleep 1; "
       "grep RC= $f >/dev/null && break; n=`expr $n + 1`; done; cat $f; }",
       "pids() { ps -ef | grep \"$1\" | grep -v grep | awk '{print $2}'; }",
       "end() { grep RC= $f >/dev/null && return; echo still running: `pids $1`; kill `pids $1`; sleep 2; "
       "echo after SIGTERM: `pids $1`; }"]
# Each in its own login; {p}: the PID of the command that didn't return. The least disturbing first:
# then reads of the disk on target 3 and the CD, then the proc tools, which stop a process for a
# moment and can wait for one that is stuck in the kernel, and truss last.
HANG_COMMANDS = [
    ["ps -ef"], ["ps -elf"], ["echo vold is $V", "kill -0 $V"],
    ["cat /etc/mnttab", "lim 10 mount", "end /usr/sbin/mount"],
    ["tail -20 /var/adm/messages", "tail -5 /var/adm/vold.log"],
    ["lim 20 dd if=/dev/rdsk/c0t3d0s2 of=/dev/null bs=64k count=20", "end c0t3d0s2"],
    ["lim 20 dd if=/dev/rdsk/c0t6d0s2 of=/dev/null bs=64k count=20", "end c0t6d0s2"],
    ["lim 10 pstack {p}", "end pstack"], ["lim 10 pflags $V", "end pflags"],
    ["lim 10 pstack $V", "end pstack"], ["lim 10 pfiles $V", "end pfiles"],
    ["lim 10 truss -f -p {p}", "end truss"], ["lim 10 truss -f -p $V", "end truss"]]


class Guest:
    def __init__(self, m, v, log):
        self.m, self.v, self.log, self.n = m, v, log, 0
        self.timeout = float(v["SH_TIMEOUT"])
        m.metrics["hung"] = []  # in result.json: "passed" says only that the steps ran

    def probe(self, command):
        """What a command that isn't back is (the module's docstring), and its PID."""
        m = self.m

        def seen(pattern):
            with m.cond:
                return re.search(pattern, m.text[m.pos:])

        done = rf"DONE-{self.n}-\d"
        end = time.time() + float(self.v["SLOW_TIMEOUT"])
        while time.time() < end:
            if seen(done):
                return "slow", None
            if seen(r"console login:\s*$"):
                return "lost login", None
            time.sleep(1)
        if not self.v["HOSTFWD"]:
            return "unclear", None
        text, replies, error = telnet(self.v["HOSTFWD"], self.v["ROOT_PASSWORD"], ["PATH=/usr/bin:$PATH", "ps -ef"])
        self.log.write(probe=text, error=error)
        if seen(done):  # in the meantime
            return "slow", None
        if error:
            return "no telnet", None
        for line in replies[1].splitlines():  # UID PID PPID C STIME TTY TIME CMD
            found = re.match(r"\s*\S+\s+(\d+)\s.*\sconsole\s+\d+:\d\d\s+(.*)", line)
            if found and found.group(2).strip() == command:
                return "blocked", found.group(1)
        return "unclear", None

    def hang(self, pid):
        """Evidence of a command that didn't return, before anything is done to it."""
        m, log = self.m, self.log
        log.drive("hung")
        log.write(status=log.qmp("query-status"), block=log.qmp("query-block"))
        step(m, self.v, log, self, "regs")
        for commands in HANG_COMMANDS if self.v["HOSTFWD"] else []:
            if any("{p}" in c for c in commands) and not pid:
                continue
            commands = [c.replace("{p}", pid or "") for c in commands]
            text, _, error = telnet(self.v["HOSTFWD"], self.v["ROOT_PASSWORD"], LIM + commands)
            log.write(telnet=text, commands=commands, error=error)
            m.log(f"telnet, {commands[0]}:\n    " + text.replace("\n", "\n    "))
        log.drive("after the checks")
        m.log("HANG: the evidence is taken, holding")
        end, n, do = time.time() + float(self.v["HANG_HOLD"]), 0, os.path.join(m.out, "do")
        while time.time() < end and not os.path.exists(os.path.join(m.out, "go")):
            if os.path.exists(do):
                n += 1
                os.rename(do, f"{do}.{n}")
                with open(f"{do}.{n}", encoding="utf-8") as f:
                    for text in steps(f.read()):
                        step(m, self.v, log, self, text)
            time.sleep(1)
        log.drive("still hung")

    def login(self):
        login(self.m, password=self.v["ROOT_PASSWORD"])
        self.m.snap("logged in")
        self.sh("PATH=$PATH:/usr/sbin:/usr/bin")
        self.sh("""VPID=`ps -e | awk '$NF == "vold" {print $1}'`""")
        self.sh("echo vold is $VPID")

    def sh(self, command):
        """Run a command at the prompt; returns its output, or None when it didn't return in time."""
        self.n += 1
        t = time.time()
        # the quotes keep the echo of the command line from matching
        self.m.send(f"{command}; echo DO''NE-{self.n}-$?\r", delay=0.02)
        done = rf"([\s\S]*?)DONE-{self.n}-(\d+)"
        try:
            out = self.m.expect(done, self.timeout)
        except Timeout:
            self.m.log(f"{command!r} did not return in {time.time() - t:.0f}s")
            what, pid = self.probe(command)
            self.log.write(sh=command, hung=what, pid=pid, s=round(time.time() - t, 1))
            self.m.log(f"NOT BACK: {command!r}: {what}, PID {pid}, after {time.time() - t:.0f}s")
            self.m.metrics["hung"].append({"command": command, "what": what, "pid": pid})
            self.m.snap(f"{what}: {command[:40]}")
            if what == "lost login":
                self.login()
                return None
            if what != "slow":
                self.hang(pid)
                self.m.key("ctrl-c")
                return None
            out = self.m.expect(done, 5)
        text = out.group(1).split("-$?", 1)[-1].strip()
        self.log.write(sh=command, out=text, rc=int(out.group(2)), s=round(time.time() - t, 1))
        self.m.log(f"$ {command} -> {out.group(2)} ({time.time() - t:.1f}s)\n    " + text.replace("\n", "\n    "))
        return text


def step(m, v, log, guest, text):
    word, _, rest = text.partition(" ")
    rest = rest.strip()
    log.write(step=text)
    m.log(f"--- {text}")
    if word == "wait":
        time.sleep(float(rest))
    elif word == "swap":
        cd, *options = rest.split()
        opt = {k: float(x) for k, x in (o.split("=") for o in options)}
        pve_swap(log, None if cd == "none" else v[f"CD_{cd}"], **opt)
    elif word == "look":
        for command in LOOK:
            guest.sh(command)
        log.drive("look")
    elif word == "volcheck":
        guest.sh("volcheck -v cdrom")
        time.sleep(5)
    elif word == "eject":
        guest.sh("eject cdrom")
        log.drive("after eject")
    elif word == "alive":
        guest.sh("kill -0 $VPID")
    elif word == "raw":
        guest.sh("dd if=/dev/rdsk/c0t6d0s2 bs=2048 skip=16 count=1 | strings | head -4")
    elif word == "sh":
        guest.sh(rest)
    elif word == "tn":
        text, _, error = telnet(v["HOSTFWD"], v["ROOT_PASSWORD"], [rest])
        log.write(telnet=text, error=error)
        m.log("telnet:\n    " + text.replace("\n", "\n    "))
    elif word == "hmp":
        log.write(hmp=rest, out=log.hmp(rest))
    elif word == "bg":
        m.send(rest + "\r")
        time.sleep(1)
    elif word == "trace":
        for event in rest.lstrip("-").split(","):
            # HMP: QMP's command takes an argument called `name`, as Qmp.cmd() does
            log.hmp(f"trace-event {event} {'off' if rest.startswith('-') else 'on'}")
    elif word == "regs":
        for _ in range(8):
            log.write(regs=log.hmp("info registers"))
            time.sleep(1)
    else:
        raise ValueError(f"unknown step {text!r}")


def steps(text):
    return [s.strip() for s in text.split(";") if s.strip()]


def run(m, v):
    log = Log(m)
    guest = Guest(m, v, log)
    log.drive("start")
    prom_boot(m, v, "disk")
    m.expect(r"SunOS Release", 600)
    for text in steps(v["BOOT_STEPS"]):
        step(m, v, log, guest, text)
    guest.login()
    for text in steps(v["STEPS"]):
        step(m, v, log, guest, text)
    m.snap("end")
    log.drive("end")
    if v["PERSIST"]:
        power_off(m, "init 5")
