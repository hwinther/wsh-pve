"""The two pairs of a Sun mouse's packet on sun4u: an installed Debian (`sun-keyboard=on`), logged in on ttya,
gets movements straight down by QMP input-send-event and reads what its kernel made of them from
/dev/input/event*. No X, no frame buffer.

A packet of the Sun mouse has two pairs of movements. Linux's sermouse reports half of the first pair again
ahead of the second one and corrects it with the second. With a third of the movement in the second pair
(pve-qemu wsh/0480) a movement of 30 comes as 20 and 10; with all of it in the first pair and 0 in the second
it comes as 30, 15 and -15: the pointer goes too far and back (submodules/SPARC.md, "The Sun mouse's two
pairs"). The scenario fails on any event against the direction of the movement.

    lab.py run scenarios/sparc64-mouse-pairs.py --out /mnt/runs/pairs --var GUEST=debian \
        --var MACHINE=sun4u,sun-keyboard=on --var DISK=/mnt/runs/pairs/disk.raw

The disk is changed (logs): give it a copy.

  GUEST    debian (_sparc64.GUESTS); the stored install-* disks take PASSWORD=wshlab
  TIMEOUT  seconds from QEMU's start to the login prompt                       (900)
  FAIL     a regex that fails the run at once before the login prompt          (none)
  MOVES    movements down                                                      (5)
  DY       counts per movement, one packet each (at most 127)                  (30)
  WAKE     packets sent first, a count right and left: Linux throws away the first ones while it looks for
           the mouse's rate (about 9 since pve-qemu wsh/0429)                  (40)

Metrics (result.json): rel_y (the REL_Y events in order), back (how many went against the movement).
"""
import re
import struct
import time

import lab
from _sparc64 import DEFAULTS as BASE, guest_defaults, login, power_off, qemu_args as sparc64_args, shell

DEFAULTS = {**BASE, "BOOT": "c", "GUEST": "debian", "MACHINE": "sun4u,sun-keyboard=on", "PROMPT": "", "USER": "",
            "PASSWORD": "", "POWEROFF": "", "COMMANDS": "", "TIMEOUT": "900", "MOVES": "5", "DY": "30", "WAKE": "40"}
EV_REL, REL_Y = 2, 1


def qemu_args(v, out):
    guest_defaults(v)
    return sparc64_args(v, out)


def mouse_event(devices):
    """The event device of the Sun mouse in /proc/bus/input/devices (sermouse's name for it), or None."""
    for block in re.split(r"\n\s*\n", devices.replace("\r", "")):
        handler = re.search(r"^H: Handlers=.*\b(event\d+)", block, re.M)
        if handler and re.search(r'^N: Name=".*(Sun|Mouse Systems) Mouse"', block, re.M):
            return handler.group(1)
    return None


def rel_y(dump, long_bits):
    """The REL_Y values in an `od -An -v -tx1` dump of struct input_event, big-endian: a struct timeval of
    two longs of the reading program, then type, code and value."""
    data = bytes.fromhex("".join(re.findall(r"^((?: [0-9a-f]{2})+)\s*$", dump, re.M)))
    head = 2 * long_bits // 8
    events = [struct.unpack_from(">HHi", data, at + head) for at in range(0, len(data) - head - 7, head + 8)]
    return [value for kind, code, value in events if (kind, code) == (EV_REL, REL_Y) and value]


def judge(values, moves, dy):
    """Fail unless the movements arrived whole and nothing went against them."""
    back = [val for val in values if val * dy < 0]
    if back:
        raise AssertionError(f"the pointer went back {len(back)} times in {moves} movements of {dy}: {values}")
    if sum(values) != moves * dy:
        raise AssertionError(f"{moves} movements of {dy} came as {sum(values)}: {values}")


def run(m, v):
    login(m, v, int(v["TIMEOUT"]))
    m.metrics["boot_s"] = round(m.elapsed(), 1)
    m.log(f"pointer: {m.mice()}")
    shell(m, "modprobe sermouse; modprobe evdev; udevadm settle")
    out, _ = shell(m, "cat /proc/bus/input/devices")
    m.snap("input devices")
    dev = mouse_event(out)
    if not dev:
        raise AssertionError(f"no Sun mouse in /proc/bus/input/devices:\n{out}")
    bits = int(re.search(r"^(32|64)\s*$", shell(m, "getconf LONG_BIT")[0], re.M).group(1))  # not the echo
    shell(m, f"cat /dev/input/{dev} > /tmp/events & sleep 2")  # the open starts the search for the rate
    lab.sun_mouse_wake(m.pointer, int(v["WAKE"]), 0.1)  # slower than a packet on the line: each one counts
    time.sleep(2)
    shell(m, "wc -c < /tmp/events > /tmp/events.mark")
    moves, dy = int(v["MOVES"]), int(v["DY"])
    for _ in range(moves):
        m.pointer([["rel", "y", dy]])
        time.sleep(0.5)
    time.sleep(1)
    dump, _ = shell(m, "kill %1; tail -c +$(($(cat /tmp/events.mark) + 1)) /tmp/events | od -An -v -tx1")
    m.snap("the events of the movements")
    values = rel_y(dump, bits)
    m.metrics["rel_y"], m.metrics["back"] = values, sum(val * dy < 0 for val in values)
    m.log(f"{moves} movements of {dy}: REL_Y {values}")
    judge(values, moves, dy)
    m.metrics["poweroff_s"] = round(power_off(m, v), 1)
