"""Boot the Solaris 10 DVD on sun4u to the installer's language menu, then take the NIC's link down and
up through QMP (`set_link`) TOGGLES times and check after each that the serial console still answers.

    lab.py run scenarios/sparc64-link-toggle.py --out /mnt/runs/linktoggle --var MEM=1024 \
        --var ISO=/mnt/os/iso/sol-10-u11-ga-sparc-dvd.iso

qemu-server runs `set_link <net> off` and `on` when the bridge or the VLAN tag of a running VM's NIC
changes. On sun4u with the sunhme, Solaris 10 hung after the first such change: the link change raised
the NIC's MIF interrupt, the global status register didn't show it, Solaris's handler found no cause and
after a run of them stopped clearing the interrupt, and the sabre, which kept one interrupt request at a
time, held back the serial console's and the IDE controller's interrupts for good (pve-qemu `wsh/0196`
and `wsh/0198`, submodules/SPARC.md "The hang after a NIC link change on sun4u"). Each round sends
POKE while the link goes down (the menu's redraw is a burst of serial interrupts racing the NIC's), waits
OFF seconds, brings the link up, and requires the menu (PROMPT) within ANSWER seconds after POKE again.

  TOGGLES   link down/up rounds                                (8)
  OFF       seconds the link stays down                        (1.5)
  POKE      what is typed at the menu; Solaris redraws it for an invalid choice  (x + Return)
  PROMPT    regex of the menu's prompt                         (Please make a choice)
  ANSWER    seconds to wait for PROMPT after POKE              (60)
  TIMEOUT   seconds to wait for the language menu after the start  (900)

Needs the Sun DVD (sol-10-u11-ga-sparc-dvd.iso, not in the repository) and a package built with
openbios-sparc64, as `sparc64-boot-cd.py GUEST=solaris10`; MEM 1024 recommended. Other variables:
scenarios/_sparc64.py (NIC must stay sunhme for the test to mean anything; NET, MEM, ...).
"""
import time

from _sparc64 import DEFAULTS as BASE, qemu_args as sparc64_args

FAIL = (r"Can't open boot device|No valid state has been set|Unhandled Exception|panic:|Kernel panic|"
        r"Fast Data Access MMU Miss|No bootable|Trap 0x|BOOT: Failed|failed to boot|Boot load failed")

DEFAULTS = {**BASE, "MEM": "1024", "TOGGLES": "8", "OFF": "1.5", "POKE": "x\r", "PROMPT": r"Please make a choice",
            "ANSWER": "60", "TIMEOUT": "900", "FAIL": FAIL}


def qemu_args(v, out):
    return sparc64_args(v, out)


def answers(m, v, what):
    """Type POKE and wait for the menu's prompt after it; True if it came."""
    cursor = m.serial_cursor()
    m.send(v["POKE"])
    r = m.serial_wait(v["PROMPT"], cursor, timeout=float(v["ANSWER"]))
    if not r["matched"]:
        m.log(f"{what}: no {v['PROMPT']!r} within {v['ANSWER']} s; last output: {r['tail'][-300:]!r}")
    return r["matched"]


def run(m, v):
    timeout = int(v["TIMEOUT"])
    i = m.expect_any([r"SunOS Release 5\.10", v["FAIL"]], timeout)
    if i == 1:
        m.snap("failure")
        raise AssertionError("failure text on the console before the kernel")
    i = m.expect_any([r"Please make a choice \(0 - 10\)", r"panic|" + v["FAIL"]], timeout)
    m.quiet(3, 120)
    m.snap("language" if i == 0 else "failure")
    if i == 1:
        raise AssertionError("failure text on the console before the installer")
    if not answers(m, v, "before the first link change"):
        raise AssertionError("the console doesn't answer at the language menu (before any link change)")

    rounds = int(v["TOGGLES"])
    for n in range(1, rounds + 1):
        m.send(v["POKE"])
        m.qmp.cmd("set_link", name="net0", up=False)
        time.sleep(float(v["OFF"]))
        m.qmp.cmd("set_link", name="net0", up=True)
        time.sleep(1)
        m.quiet(1, 60)
        if not answers(m, v, f"after link change {n}"):
            m.snap(f"silent after link change {n}")
            m.log(m.hmp("info registers"))
            raise AssertionError(f"the console stopped answering after link change {n} of {rounds}")
        m.log(f"link change {n}/{rounds}: the console answers")
    m.snap(f"answers after {rounds} link changes")
    m.metrics["link_changes"] = rounds
    m.stop()
