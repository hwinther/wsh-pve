# Copyright (c) 2026 Hans Christian Winther-Sorensen
# SPDX-License-Identifier: GPL-3.0-only
"""Wafer Deep (ffb/waferdeep), a small voxel game, on Solaris with the Creator3D and Sun OpenGL
(VGA=ffb, Sun's OpenBoot 3.31): boots an installed Solaris disk with its DVD, adds the FFB driver
and Sun OpenGL as solaris-ffb-gl.py does, starts Xsun on /dev/fbs/ffb0, puts the game on a CD,
then:

1. fixed-camera pictures (`-shot ... -hold`): the spire by day and by night, and a view over
   the land at dusk with and without fog, each checked for a drawn image; fog must change the
   picture (Sun OpenGL draws GL fog with the Creator's depth cueing);
2. play from the keyboard alone (QMP key events on the Sun keyboard): the stats line (`-s`)
   while the frame loop settles its view distance, a screenshot checked for the spire and the HUD,
   then place a block (C), dig it and the pillar behind it (X, X), turn (arrow key), fly (G),
   save (K) and quit (Q); WD_PLACE, WD_DIG and WD_MSG lines on the game's output prove each.

    lab.py run scenarios/solaris-ffb-waferdeep.py --out "$RUN" \\
        --var TEMPLATE="$SOL10_DISK" --var ISO="$SOL10_DVD" --var GUEST=solaris10 \\
        --var PASSWORD="$SOL10_PASSWORD" --var PRODUCT=Solaris_10/Product \\
        --var 'PKGS=SUNWffb.u SUNWffbcf SUNWffbw' --var GL_PRODUCT=Solaris_10/Product \\
        --var 'GL_PKGS=SUNWglrt SUNWglh'

  WD_CD      a CD from ffb/waferdeep/cross/build-cd.sh (source, build.sh, bin/waferdeep-sol9 and
             bin/waferdeep-sol8); "" makes a source-only CD here  ("")
  WD_BIN     guest: build with build.sh and the guest's compiler (Solaris 10's GCC 3.4.3);
             sol9 or sol8: the cross-built binary from WD_CD  (guest)
  WD_SETTLE  seconds of play before the screenshot, for the view distance to settle  (60)
  WD_ARGS    more arguments for the play run, e.g. "-v 2"  ("")
  WD_SHOTS   0 skips the fixed-camera pictures  (1)

and those of solaris-ffb-gl.py and solaris-ffb-x.py (GL_PRODUCT, GL_PKGS, PRODUCT, PKGS, CD_DEV).
Metrics: wd_fps, wd_tris, wd_vd, wd_load (the median of the last stats lines), wd_mesh_ms,
wd_build_ms, wd_shot_<name>_colours, wd_fog_changed (share of the window fog changes).
"""
import importlib
import os
import re
import statistics
import subprocess
import time
from pathlib import Path

from _sparc64 import login, power_off, shell

ffbx = importlib.import_module("solaris-ffb-x")
ffbgl = importlib.import_module("solaris-ffb-gl")

DEFAULTS = {**ffbgl.DEFAULTS, "WD_CD": "", "WD_BIN": "guest", "WD_SETTLE": "60", "WD_ARGS": "",
            "WD_SHOTS": "1"}
SOURCE = Path(__file__).resolve().parent.parent / "ffb" / "waferdeep"
WINDOW = (640, 480)     # the game's window at 0,0 (no window manager)
LOG = "/tmp/wd.log"
# name, arguments: the presets of scripts/shots.sh
SHOTS = (("spire-day", "-cam 0 -tod 14000"),
         ("spire-night", "-cam 0 -tod 52000 -lit 5"),
         ("overview-dusk", "-cam 2 -tod 33200 -v 4"),
         ("overview-dusk-nofog", "-cam 2 -tod 33200 -v 4 -nofog"))
STATS = re.compile(r"^WD_STATS fps=(\d+) tris=(\d+) chunks=(\d+) vd=(\d+) load=(\d+) "
                   r"mesh_ms=([\d.]+) builds=(\d+)$", re.M)


def qemu_args(v, out):
    return ffbgl.qemu_args(v, out)


def window(png):
    from PIL import Image

    with Image.open(png) as image:
        return image.convert("RGB").crop((0, 0, *WINDOW))


def check_picture(m, name, image, least=200):
    """A drawn picture: mostly not black, and enough colours to be shaded terrain."""
    pixels = list(image.getdata())
    colours = len(set(pixels))
    dark = sum(max(p) < 16 for p in pixels)
    m.metrics[f"wd_shot_{name}_colours"] = colours
    if dark * 4 > len(pixels) or colours < least:
        raise AssertionError(f"{name}: {colours} colours, {dark} of {len(pixels)} pixels black")
    return pixels


def changed_share(a, b, threshold=24):
    """The share of pixels where two pictures differ by more than `threshold` in any channel."""
    pa, pb = list(a.getdata()), list(b.getdata())
    changed = sum(max(abs(x - y) for x, y in zip(p, q)) > threshold for p, q in zip(pa, pb))
    return changed / len(pa)


def check_play(m, image):
    """The play view from the spawn point: the wafer pillar ahead, the HUD's gold SPIRE line at the
    top right and the hotbar along the bottom."""
    w, h = WINDOW
    pixels = check_picture(m, "play", image)
    gold = sum(r > 200 and 150 < g < 230 and b < 120 for r, g, b in
               image.crop((w - 140, 0, w, 40)).getdata())
    grey = sum(abs(r - g) < 24 and abs(g - b) < 24 and 40 < r < 200 for r, g, b in
               image.crop((w // 2 - 60, h // 2 - 60, w // 2 + 60, h // 2 + 60)).getdata())
    bar = len(set(image.crop((w // 2 - 160, h - 34, w // 2 + 160, h - 6)).getdata()))
    m.metrics.update(wd_hud_gold=gold, wd_pillar_grey=grey, wd_hotbar_colours=bar)
    if gold < 40:
        raise AssertionError(f"no HUD: {gold} gold pixels in the SPIRE line")
    if grey < 4000:
        raise AssertionError(f"no wafer pillar ahead: {grey} grey pixels at the centre")
    if bar < 8:
        raise AssertionError(f"no hotbar: {bar} colours")
    return pixels


def parse_stats(text, last=10):
    """The median of the last `last` WD_STATS lines: fps, tris, chunks, vd, load, mesh_ms."""
    rows = STATS.findall(text)
    if not rows:
        return None
    rows = rows[-last:]
    keys = ("fps", "tris", "chunks", "vd", "load", "mesh_ms")
    return {k: statistics.median(float(r[i]) for r in rows) for i, k in enumerate(keys)}


def make_cd(m, v):
    if v["WD_CD"]:
        return v["WD_CD"]
    cd = os.path.join(m.out, "waferdeep.iso")
    subprocess.run(["genisoimage", "-quiet", "-R", "-V", "WAFERDEEP", "-o", cd, "-graft-points",
                    f"build.sh={SOURCE / 'build.sh'}", f"README.md={SOURCE / 'README.md'}",
                    f"src={SOURCE / 'src'}"], check=True)
    return cd


def mount_cd(m, v):
    cd = make_cd(m, v)
    shell(m, "umount /dvd")
    m.change_medium("drive-cd", cd)
    time.sleep(5)
    shell(m, "mkdir -p /wd")
    # Solaris 10 can report "no such device" on the first open after a media change
    ffbx.check(m, f"for i in 1 2 3; do mount -F hsfs -o ro {v['CD_DEV']} /wd && echo wd-mounted && break; "
                  "sleep 5; done", r"^wd-mounted$", "the Wafer Deep CD")


def install(m, v):
    if v["WD_BIN"] == "guest":
        cc = ffbgl.probe_compiler(m, v)
        t0 = time.time()
        ffbx.check(m, f"CC={cc} sh /wd/build.sh /tmp/waferdeep && echo compiled", r"^compiled$",
                   "build Wafer Deep in the guest", 1200)
        m.metrics["wd_compile_s"] = round(time.time() - t0, 1)
    elif v["WD_BIN"] in ("sol9", "sol8"):
        ffbx.check(m, f"cp /wd/bin/waferdeep-{v['WD_BIN']} /tmp/waferdeep && echo copied", r"^copied$",
                   f"the {v['WD_BIN']} binary")
    else:
        raise ValueError("WD_BIN is guest, sol9 or sol8")
    shell(m, "ldd /tmp/waferdeep")


def wait_log(m, pattern, what, timeout=600, log=LOG):
    """Poll the game's output on the guest until a line matches `pattern` (an egrep pattern)."""
    tries = max(1, timeout // 5)
    return ffbx.check(m, f"i=0; while [ $i -lt {tries} ]; do egrep -s '{pattern}' {log} >/dev/null && break; "
                         f"sleep 5; i=`expr $i + 1`; done; egrep '{pattern}' {log}",
                      pattern, what, timeout + 120)


def shots(m):
    images = {}
    for name, args in SHOTS:
        log = f"/tmp/wd-{name}.log"
        shell(m, f"cd /tmp; (/tmp/waferdeep -w {WINDOW[0]}x{WINDOW[1]} {args} -shot /tmp/{name}.png "
                 f"-hold 600 > {log} 2>&1 &); cd /")
        wait_log(m, "^WD_SHOWN", f"the {name} picture", 900, log)
        time.sleep(3)
        png = m.snap(f"Wafer Deep: {name}")["fb_png"]
        out, _ = shell(m, f"cat {log}; pkill -x waferdeep; sleep 3")
        shot = re.search(r"^WD_SHOT \S+ .*tris=(\d+) .*chunks=(\d+)", out, re.M)
        if shot:
            m.metrics[f"wd_shot_{name}_tris"] = int(shot.group(1))
        images[name] = window(png)
        check_picture(m, name, images[name])
    share = changed_share(images["overview-dusk"], images["overview-dusk-nofog"])
    m.metrics["wd_fog_changed"] = round(share, 4)
    m.log(f"fog changes {share:.1%} of the window")
    if share < 0.05:
        raise AssertionError(f"fog changes only {share:.1%} of the window: GL fog not drawn")
    night = changed_share(images["spire-day"], images["spire-night"])
    m.metrics["wd_night_changed"] = round(night, 4)


def key(m, qcode, seconds=0.0):
    """Press a key on the Sun keyboard; hold it `seconds` (QMP input-send-event)."""
    if seconds <= 0:
        m.fb_key(qcode)
        return
    for down in (True, False):
        m.qmp.cmd("input-send-event", events=[{"type": "key", "data": {
            "down": down, "key": {"type": "qcode", "data": qcode}}}])
        if down:
            time.sleep(seconds)


def play(m, v):
    shell(m, f"cd /tmp; (/tmp/waferdeep -s -w {WINDOW[0]}x{WINDOW[1]} -frames 100000 {v['WD_ARGS']} "
             f"> {LOG} 2>&1 &); cd /")
    out = wait_log(m, "^WD_BUILD", "the first chunk meshes", 900)
    build = re.search(r"^WD_BUILD chunks=(\d+) total_ms=([\d.]+)", out, re.M)
    if build:
        m.metrics["wd_build_chunks"] = int(build.group(1))
        m.metrics["wd_build_ms"] = float(build.group(2))
    time.sleep(int(v["WD_SETTLE"]))
    image = window(m.snap("Wafer Deep: play, settled")["fb_png"])
    check_play(m, image)
    out, _ = shell(m, f"cat {LOG}")
    stats = parse_stats(out)
    if not stats:
        raise AssertionError("no WD_STATS lines")
    for k, value in stats.items():
        m.metrics[f"wd_{k}"] = value
    m.log(f"settled: {stats}")
    audio = re.search(r"^WD_AUDIO rate=(\d+)$", out, re.M)
    m.metrics["wd_audio_rate"] = int(audio.group(1)) if audio else 0

    # keyboard only: place a brick on the pillar's face, dig it, dig the pillar block behind it
    key(m, "c")
    wait_log(m, "^WD_PLACE brick", "a brick placed with C", 120)
    key(m, "x")
    wait_log(m, "^WD_DIG brick", "the brick dug with X", 120)
    key(m, "x")
    wait_log(m, "^WD_DIG wafer", "the pillar dug with X", 120)
    time.sleep(5)
    dug = window(m.snap("Wafer Deep: placed and dug")["fb_png"])
    m.metrics["wd_dig_changed"] = round(changed_share(image, dug), 4)
    key(m, "left", 2.0)
    time.sleep(5)
    turned = window(m.snap("Wafer Deep: turned left")["fb_png"])
    m.metrics["wd_turn_changed"] = round(changed_share(dug, turned), 4)
    if m.metrics["wd_turn_changed"] < 0.1:
        raise AssertionError(f"turning changed only {m.metrics['wd_turn_changed']:.1%} of the window")
    key(m, "g")
    wait_log(m, "^WD_MSG FLYING", "fly mode with G", 120)
    key(m, "k")
    wait_log(m, "^WD_MSG SAVED", "a save with K", 120)
    key(m, "q")
    out = wait_log(m, "^WD_EXIT", "quit with Q", 300)
    frames = re.search(r"^WD_EXIT frames=(\d+)", out, re.M)
    m.metrics["wd_frames"] = int(frames.group(1)) if frames else 0
    shell(m, f"ls -l /tmp/wafer.wds; tail -5 {LOG}")


def run(m, v):
    login(m, v, int(v["TIMEOUT"]))
    # Solaris 8's vold keeps a plain ISO 9660 disc (no Sun label, as a media ISO for its FFB and
    # OpenGL packages would be) busy after its stop script: stop it for good before add_packages
    shell(m, "for d in `mount | awk '$1 ~ /^[/]cdrom[/]/ {print $1}'`; do umount $d; done; "
             "/etc/init.d/volmgt stop; sleep 3; pkill -9 vold; sleep 2; umount /vol 2>/dev/null; true")
    ffbx.add_packages(m, v)
    ffbgl.add_gl(m, v)
    ffbx.attach(m, v)
    ffbx.start_x(m, v)
    mount_cd(m, v)
    install(m, v)
    shell(m, "devfsadm -i audiocs; ls -l /dev/audio", 300)
    if v["WD_SHOTS"] == "1":
        shots(m)
    play(m, v)
    shell(m, "umount /wd; pkill Xsun; sleep 5")
    power_off(m, v)
