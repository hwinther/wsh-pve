# SPDX-License-Identifier: GPL-3.0-only
"""Tidal Lock, the demo probe of solaris-ffb-gl.py."""
import os
from array import array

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
        previous = check_frame(m, index, previous, m.snap(scene, fast=True)["fb_png"])
    fps = m.expect(r"^DEMO_FPS (\d+\.\d+) frames=(\d+) samples=(\d+) time=(\d+\.\d{3})$", 90)
    samples, elapsed = int(fps[3]), float(fps[4])
    m.metrics.update(demo_fps=float(fps[1]), demo_frames=int(fps[2]), demo_samples=samples,
                     demo_elapsed_s=elapsed, demo_samples_per_s=round(samples / elapsed, 1))
    m.expect(r"^demo-exit=0$", 30)


def check_gaps(m, rate, pcm):
    # Ignore padding before the first note and after the fade, but count
    # quiet runs across second boundaries. Allow a few PCM counts of noise.
    first = last = None
    longest = start = 0
    for i, sample in enumerate(pcm):
        if abs(sample) > 0.0005:
            if first is None:
                first = i
            elif i - last - 1 > longest:
                start, longest = last + 1, i - last - 1
            last = i
    if first is None:
        raise AssertionError("silent score")
    m.metrics["demo_longest_silence_ms"] = round(1000 * longest / rate, 2)
    if longest * 20 > rate:
        raise AssertionError(f"{longest / rate:.3f}s silence at {start / rate:.3f}s")
    check_repeats(rate, pcm, first, last)


def check_repeats(rate, pcm, first, last):
    # The envelopes change continuously. An exact replay of 50 ms of PCM
    # within a quarter second indicates a stuck buffer, even if it is loud.
    # Search packed samples at 10 ms intervals, then extend matches back
    # to catch replays starting between probes.
    data = array("h", (int(pcm[i] * 32768) for i in range(first, last + 1))).tobytes()
    stride = 2 * max(1, rate // 100)
    size = 2 * (rate // 20) - stride
    for i in range(0, len(data) - size, stride):
        block = data[i:i + size]
        limit = i + 2 * (rate // 4) + size
        j = data.find(block, i + 2, limit)
        while j >= 0:
            if j % 2 == 0:
                back = 0
                while back < min(i, stride) and data[i - back - 2:i - back] == data[j - back - 2:j - back]:
                    back += 2
                end = size + stride - back
                if j + end <= len(data) and data[i + size:i + end] == data[j + size:j + end]:
                    raise AssertionError(f"repeated audio at {(first + (j - back) // 2) / rate:.3f}s")
            j = data.find(block, j + 1, limit)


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
    check_gaps(m, rate, pcm)
    for second in range(int(seconds)):
        block = pcm[second * rate:(second + 1) * rate]
        if max(block) - min(block) < 0.004:
            raise AssertionError(f"silent audio at {second}s")
    m.metrics["demo_audio_peak"] = round(max(map(abs, pcm)), 4)
