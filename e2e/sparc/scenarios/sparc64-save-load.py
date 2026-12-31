"""Boot an installed sparc64 disk on sun4u, log in, save the running machine to a file, end QEMU, load the
file in a new QEMU and check that the guest goes on: the shell of before the save answers, `sleep 2` takes
its time (the timer interrupt), and raw reads of the disk give what they gave before (DMA, the disk's
interrupt). Then power off.

    lab.py run scenarios/sparc64-save-load.py --out /mnt/runs/saveload \
        --var TEMPLATE=/mnt/os/disks/install-netbsd111-sparc64.raw --var BIOS=ultra5-obp-3.31.bin --var MEM=1024

The new QEMU starts with `-incoming defer` and loads with exit-on-error off, so a state it refuses fails the
run with QEMU's own message. Without pve-qemu wsh/0419 the load stops at `Bad config data: i=0x24`: the
Simba bridges' prefetchable range had lost its read-only type bits when the firmware set their maps.

The guest changes the disk: give it a copy.

  GUEST     _sparc64.GUESTS: login prompt, account, power-off            (netbsd)
  READ      a command that reads places on the raw disk and prints a checksum of each. The guest's file
            system is in use, so a quarter of them may differ after the load (a log, an access time).
  FAIL      a regex that fails the boot when it shows before the login prompt  (none)
  TIMEOUT   seconds from QEMU start to the login prompt                  (600)
  MOVE_TIMEOUT  seconds the save, and the load, may take                 (300)

Metrics (result.json): boot_s, save_s, state_mb, load_s, sleep_s,
disk_same (places on the disk that read the same). The state file is removed at the end.
"""
import os
import re
import time

import lab
from _sparc64 import DEFAULTS as BASE, guest_defaults, login, power_off, qemu_args as sparc64_args, shell

DEFAULTS = {**BASE, "BOOT": "c", "GUEST": "netbsd", "PROMPT": "", "USER": "", "PASSWORD": "", "FIRSTBOOT": "",
            "COMMANDS": "", "POWEROFF": "", "FAIL": "", "TIMEOUT": "600", "MOVE_TIMEOUT": "300",
            "READ": "for n in 2 4 6 8 10 12 14 16; do dd if=/dev/rwd0c bs=64k skip=${n}000 count=16 "
                    "2>/dev/null | md5; done"}
MARK = "still-the-same-shell"
CHECKSUM = r"\b[0-9a-f]{32}\b"


def qemu_args(v, out):
    guest_defaults(v)
    return sparc64_args(v, out)


def load_error(stderr, desc=""):
    """Why a load failed, in one line: QEMU's message about the device's state if it printed one, else what
    query-migrate says, else the last line."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    said = next((line for line in lines if re.search(r"Bad config data|Unknown (section|ramblock)", line)), "")
    said = re.sub(r"^\S*qemu-system-\S+: ", "", said)
    return said or " ".join(desc.split()) or (lines[-1] if lines else "no message")


def wait_moved(m, timeout):
    """Wait for the migration's end; returns its status (completed, failed, cancelled) and message."""
    end = time.time() + timeout
    while time.time() < end:
        info = m.qmp.cmd("query-migrate") or {}
        if info.get("status") in ("completed", "failed", "cancelled"):
            return info["status"], info.get("error-desc", "")
        m._check_alive()
        time.sleep(0.5)
    raise lab.Timeout(f"the migration hasn't ended within {timeout}s: {info.get('status')}")


def read_disk(m, v):
    """The checksums READ prints. All the same (nothing read, or an empty disk) would prove nothing."""
    out, _ = shell(m, v["READ"])
    found = re.findall(CHECKSUM, out)
    if len(set(found)) < 2:
        raise AssertionError(f"no different checksums from {v['READ']!r}: {out.strip()[-200:]}")
    return found


def check_guest(m, v, before):
    """The guest after the load, on the shell that was logged in before the save."""
    m.send("\r")
    out, _ = shell(m, "echo $MARK", 60)
    if MARK not in out:
        raise AssertionError(f"not the shell of before the save: {out.strip()[-200:]}")
    _, took = shell(m, "sleep 2", 60)
    m.metrics["sleep_s"] = round(took, 1)
    if not 1.5 <= took <= 10:
        raise AssertionError(f"sleep 2 took {took:.1f} s after the load")
    now = read_disk(m, v)
    same = sum(a == b for a, b in zip(before, now))
    m.metrics["disk_same"] = f"{same} of {len(before)}"
    if len(now) != len(before) or same < len(before) * 0.75:
        raise AssertionError(f"only {same} of {len(before)} places on the disk read the same after the load")


def run(m, v):
    qemu = m.args[:-8]  # without the serial, QMP and display arguments Machine adds
    state = os.path.join(m.out, "machine.state")
    timeout = int(v["MOVE_TIMEOUT"])
    login(m, v, int(v["TIMEOUT"]))
    m.metrics["boot_s"] = round(time.time() - m.t0, 1)
    shell(m, f"MARK={MARK}; sync")
    before = read_disk(m, v)
    m.snap("before the save")
    nm = None
    try:
        t0 = time.time()
        m.qmp.cmd("migrate-set-parameters", **{"max-bandwidth": 1 << 30})
        m.qmp.cmd("migrate", uri=f"file:{state}")
        status, desc = wait_moved(m, timeout)
        if status != "completed":
            raise AssertionError(f"the machine wasn't saved: {status} {desc}")
        m.metrics.update(save_s=round(time.time() - t0, 1), state_mb=os.path.getsize(state) >> 20)
        m.log(f"saved: {m.metrics['state_mb']} MB in {m.metrics['save_s']} s")
        m.stop()
        m.raw.close()
        for name in ("serial.raw", "qemu.stderr"):
            root, ext = os.path.splitext(name)
            os.replace(os.path.join(m.out, name), os.path.join(m.out, f"{root}-before{ext}"))
        nm = lab.Machine(m.out, [*qemu, "-incoming", "defer"], ocr=m.ocr)
        nm.steps, nm.metrics = m.steps, m.metrics
        t0 = time.time()
        nm.qmp.cmd("migrate-incoming", uri=f"file:{state}", **{"exit-on-error": False})
        status, desc = wait_moved(nm, timeout)
        if status != "completed":
            with open(os.path.join(nm.out, "qemu.stderr"), encoding="utf-8", errors="replace") as f:
                raise AssertionError(f"load {status}: {load_error(f.read(), desc)}")
        nm.metrics["load_s"] = round(time.time() - t0, 1)
        nm.log(f"loaded in {nm.metrics['load_s']} s: {nm.qmp.cmd('query-status')}")
        check_guest(nm, v, before)
        nm.snap("after the load")
        nm.metrics["poweroff_s"] = round(power_off(nm, v), 1)
    finally:
        if nm and nm.proc.poll() is None:
            nm.stop()
        if os.path.exists(state):
            os.unlink(state)
