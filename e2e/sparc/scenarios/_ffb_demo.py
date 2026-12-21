# SPDX-License-Identifier: GPL-3.0-only
"""Tidal Lock, the demo probe of solaris-ffb-gl.py."""
import os

from PIL import Image, ImageChops

SCENES = ("Sunrise", "Gyre", "Portal", "Aurora", "Current", "Night")


def check_frame(m, index, previous, png):
    # Sample at a fixed density. Nearest preserves the thin vector strokes.
    image = Image.open(png).convert("RGB").crop((0, 0, 640, 480))
    image = image.resize((288, 225), Image.Resampling.NEAREST)
    if previous is not None:
        difference = ImageChops.difference(image, previous)
        changed = sum(max(p) > 32 for p in difference.getdata())
        if changed < 1000:
            raise AssertionError(f"{SCENES[index]}: only {changed} pixels changed")
    pixels = list(image.getdata())
    gold = sum(r > 185 and g > 140 and b < 150 for r, g, b in pixels)
    cyan = sum(g > 125 and b > 145 and g > 1.4 * r for r, g, b in pixels)
    warm = sum(r > 165 and r > 1.4 * b for r, g, b in pixels)
    white = sum(min(p) > 160 for p in pixels)
    count, minimum = ((gold, 800), (cyan, 200), (warm, 1500),
                      (cyan, 1500), (white, 60), (gold, 100))[index]
    m.metrics[f"demo_{SCENES[index].lower()}_pixels"] = count
    if count < minimum:
        raise AssertionError(f"{SCENES[index]}: only {count} pixels of the expected colour")
    return image


def play(m):
    # Cues follow play.samples and a completed swap. A host sleep would drift under TCG.
    # Bound the fill cost on TCG. Bare Xsun leaves the window at the origin.
    m.send("/tmp/tidal -w; echo demo-exit=$?\r")
    m.expect(r"^GL_RENDERER=Creator-3D.* direct=yes depth=28 stencil=4 size=640x480$", 60)
    previous = None
    for index, scene in enumerate(SCENES):
        m.expect(rf"^DEMO_SCENE {index} ", 90)
        previous = check_frame(m, index, previous, m.snap(scene)["fb_png"])
    fps = m.expect(r"^DEMO_FPS ([0-9.]+) frames=(\d+) samples=(\d+)", 90)
    m.metrics.update(demo_fps=float(fps[1]), demo_frames=int(fps[2]), demo_samples=int(fps[3]))
    m.expect(r"^demo-exit=0$", 30)


def check_sound(m):
    """After QEMU closes its WAV, check duration and signal throughout the score."""
    from _sound import wavcheck

    # QEMU 11 can leave both RIFF sizes at zero even on a clean power-off.
    header = {}
    rate, _, pcm = wavcheck.read_wav(os.path.join(m.out, "audio.wav"), header)
    seconds = len(pcm) / rate
    m.metrics["demo_audio_s"] = round(seconds, 3)
    if header["bits"] != 16 or abs(seconds - 72) > 1:
        raise AssertionError(f"expected 72 seconds of 16-bit audio, got {seconds:.3f}s, {header}")
    for second in range(int(seconds)):
        block = pcm[second * rate:(second + 1) * rate]
        if max(block) - min(block) < 0.004:
            raise AssertionError(f"silent audio at {second}s")
    m.metrics["demo_audio_peak"] = round(max(map(abs, pcm)), 4)
