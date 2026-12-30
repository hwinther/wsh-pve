"""The Sun mouse under X: an installed Solaris to dtlogin on the framebuffer, then the pointer moved by
relative QMP input-send-event batches (what wsh-lab's MCP mouse tool and the D-Bus display send), each
round checked on the screen: the pointer must travel about as far as it was moved.

Solaris's ms module throws away the first packets after X opens the mouse (lab.py SUN_MOUSE_WAKE):
with WAKE=1 the scenario sends lab.sun_mouse_wake's burst first, as the MCP mouse tool does, and every
round must move the pointer; WAKE=0 shows the loss (the first 4 rounds of 10 packets go nowhere and most of
the fifth when the mouse sends clean bytes at any rate, the first 2 since pve-qemu wsh/0429). WAKE=0
LOST_FIRST=3 therefore tells the two apart: it passes only with the mouse at 1200 baud.

    lab.py run scenarios/sun-mouse.py --out /mnt/runs/mouse --var TEMPLATE=<installed 2.6 disk> \
        --var BIOS=ss20_v2.25_rom --var MACHINE=SS-20 --var CPU=TI-SuperSparc-50 [--var VGA=cg6]

  ROUNDS      rounds of moves, alternating right and left                         (6)
  DX          pixels per round                                                    (40)
  STEP        pixels per batch (the MCP tool's default is 4)                      (4)
  STEP_MS     pause between batches, ms                                           (10)
  FIRST_WAIT  seconds on the dtlogin screen before the first move                 (0)
  WAKE        1: the wake-up burst before the first round                         (1)
  LOST_FIRST  how many rounds at the start may go nowhere (for WAKE=0); every later one must move the
              pointer                                                             (0)
Metrics (result.json): moves (per round: asked, travelled, the changed box), lost (rounds where the
pointer travelled less than half of DX, those of LOST_FIRST included).
"""
import importlib
import time

import lab

fbd = importlib.import_module("fb-display")

DEFAULTS = {**fbd.DEFAULTS, "ROUNDS": "6", "DX": "40", "STEP": "4", "STEP_MS": "10", "FIRST_WAIT": "0",
            "SETTLE": "20", "WAKE": "1", "LOST_FIRST": "0"}
SPRITE = 18  # wider than any of the X cursors the box can include (the arrow is 11-12 pixels)
NEAR = 200  # pixels left and right of the screen centre (where X puts the pointer) that are compared:
# not dtlogin's text caret, which blinks further left


def pointer_box(before, after):
    """What changed between two screenshots near the screen centre (the pointer moved), in screen pixels."""
    from PIL import Image, ImageChops

    a, b = Image.open(before).convert("RGB"), Image.open(after).convert("RGB")
    x0 = max(0, a.width // 2 - NEAR)
    box = (x0, 0, min(a.width, a.width // 2 + NEAR), a.height)
    d = ImageChops.difference(a.crop(box), b.crop(box)).getbbox()
    return (d[0] + x0, d[1], d[2] + x0, d[3]) if d else None


def qemu_args(v, out):
    return fbd.qemu_args(v, out)


def move(m, dx, step, step_ms):
    sign = 1 if dx > 0 else -1
    left = abs(dx)
    while left:
        n = min(step, left)
        m.pointer([["rel", "x", sign * n]])
        left -= n
        if left and step_ms:
            time.sleep(step_ms / 1000)


def run(m, v):
    if fbd.boot_to_login(m, v) == 0:  # the console prompt first; dtlogin's X server comes after it
        m.fb_expect(r"Please enter your user name", 600)
    m.fb_stable(int(v["SETTLE"]), 600, 2)
    time.sleep(int(v["FIRST_WAIT"]))
    dx, step, step_ms = int(v["DX"]), int(v["STEP"]), int(v["STEP_MS"])
    mice = m.mice()
    m.log(f"pointer: {mice}")
    if v["WAKE"] == "1":
        m.metrics["wake_packets"] = lab.sun_mouse_wake(m.pointer)
        time.sleep(1)
    prev = m.snap("dtlogin, the pointer where X put it")["fb_png"]
    moves, lost = [], []
    for r in range(int(v["ROUNDS"])):
        d = dx if r % 2 == 0 else -dx
        move(m, d, step, step_ms)
        time.sleep(2)
        cur = m.snap(f"round {r + 1}: moved by {d}")["fb_png"]
        box = pointer_box(prev, cur)
        travelled = max(0, box[2] - box[0] - SPRITE + 6) if box else 0
        moves.append({"asked": d, "travelled_about": travelled, "box": list(box) if box else None})
        if not box or box[2] - box[0] < abs(d) // 2:
            lost.append(r + 1)
        prev = cur
    m.log(f"pointer rounds: {moves}")
    m.metrics["moves"], m.metrics["lost"] = moves, len(lost)
    m.stop()
    late = [n for n in lost if n > int(v["LOST_FIRST"])]
    if late:
        raise AssertionError(f"the pointer didn't follow {len(lost)} of {len(moves)} moves (rounds "
                             f"{', '.join(map(str, lost))}): {moves}")
