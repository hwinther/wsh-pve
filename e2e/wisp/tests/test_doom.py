import asyncio
import io
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doom import (FPS_LINE, GAMES, PROMPT_COLOURS, RESPONSE, WSHDEMO_CHECK, WSHDEMO_LAYOUT, Console, build_disk,
                  check_console, check_effects, check_frame, check_overlay, choose_game, demo_tics, games_payload,
                  parse_sums, payload_args, play_command, prompt, response, status_bar_differs, wshdemo_lines)
import framebuffer


def make_wad(lumps, kind=b"IWAD"):
    """A WAD file's bytes: the header, the lumps, then the directory."""
    body = b"".join(lumps.values())
    directory, pos = b"", 12
    for name, data in lumps.items():
        directory += struct.pack("<ii8s", pos, len(data), name.encode())
        pos += len(data)
    return struct.pack("<4sii", kind, len(lumps), 12 + len(body)) + body + directory


def make_demo(tics, players=(1, 0, 0, 0)):
    """A vanilla 1.9 demo: the 13-byte header, a ticcmd per player in the game per tic, DEMOMARKER."""
    header = bytes([109, 2, 1, 6, 0, 0, 0, 0, 0, *players])
    # sidemove 0x80 inside each ticcmd: only the first byte of a tic can be the marker
    return header + bytes([0x7f, 0x80, 0, 0]) * (tics * sum(players)) + bytes([0x80])


class Demo(unittest.TestCase):
    def wad(self, data):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "freedoom2.wad"
        path.write_bytes(data)
        return path

    def test_tics(self):
        path = self.wad(make_wad({"MAP01": b"x" * 7, "DEMO1": make_demo(2664), "DEMO2": make_demo(5, (1, 1, 0, 0))}))
        self.assertEqual(demo_tics(path), 2664)
        self.assertEqual(demo_tics(path, "demo2"), 5)
        # bytes after the marker (Freedoom 2's DEMO3 has 197) don't count
        trailing = self.wad(make_wad({"DEMO1": make_demo(3) + bytes([1] * 9)}, b"PWAD"))
        self.assertEqual(demo_tics(trailing), 3)

    def test_bad_demos(self):
        for data, message in ((b"ZWAD" + bytes(8), "not a WAD"),
                              (make_wad({"DEMO2": make_demo(1)}), "no DEMO1"),
                              (make_wad({"DEMO1": bytes([110]) + make_demo(1)[1:]}), "vanilla 1.9"),
                              (make_wad({"DEMO1": make_demo(1, (0, 0, 0, 0)) + bytes(4)}), "vanilla 1.9"),
                              (make_wad({"DEMO1": make_demo(2)[:-1]}), "end marker")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                demo_tics(self.wad(data))

    def test_games(self):
        self.assertEqual({name: (g.wad, g.demo, g.gametics) for name, g in GAMES.items()},
                         {"freedoom1": ("freedoom1.wad", "DEMO1", 7117),
                          "freedoom2": ("freedoom2.wad", "DEMO1", 2664)})
        # Doom II's New Game goes straight to the skill menu
        self.assertEqual(GAMES["freedoom2"].keys, ("esc", "ret", "ret"))

    def test_choose_game(self):
        self.assertEqual(choose_game(), "freedoom1")
        self.assertEqual(choose_game(None, Path("/x/FreeDoom2.WAD")), "freedoom2")
        self.assertEqual(choose_game("freedoom2", Path("/x/my.wad")), "freedoom2")
        self.assertEqual(choose_game(None, Path("/x/my.wad")), "freedoom1")
        with self.assertRaisesRegex(ValueError, "freedoom1's WAD, not freedoom2's"):
            choose_game("freedoom2", Path("/x/freedoom1.wad"))


class DemoSound(unittest.TestCase):
    def capture(self, runs):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "demo.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((2, 2, 1000, 0, "NONE", ""))
            for level, frames in runs:
                wav.writeframes(struct.pack("<hh", level, -level) * frames)
        return path

    def test_separate_effects(self):
        path = self.capture([(6500, 100), (600, 300)] * 3)
        self.assertEqual(check_effects(path, 1.2), (3, 1.2))
        with self.assertRaisesRegex(ValueError, "duration"):
            check_effects(path, 20)
        long_capture = self.capture([(6500, 500), (0, 1000)] * 3)
        with self.assertRaisesRegex(ValueError, "duration"):
            check_effects(long_capture, 1)

    def test_two_effects_are_enough(self):
        path = self.capture([(6500, 100), (600, 300)] * 2 + [(600, 400)])
        self.assertEqual(check_effects(path, 1.2)[0], 2)

    def test_effects_that_overlap(self):
        # a fast host: no quiet between the effects, only louder and softer
        path = self.capture([(12000, 100), (4000, 200)] * 4)
        self.assertEqual(check_effects(path, 1.2)[0], 4)

    def test_reject_silence_continuous_sound_and_clicks(self):
        for runs in ([(0, 1200)], [(6500, 1200)], [(0, 200), (6500, 1000)], [(30000, 1), (0, 399)] * 3,
                     [(6500, 180), (0, 20)] * 6, [(12000, 100), (8000, 100)] * 6):
            with self.subTest(runs=runs), self.assertRaisesRegex(ValueError, "bursts"):
                check_effects(self.capture(runs), 1.2)


class GameFrame(unittest.TestCase):
    def test_centre_contains_game_colours(self):
        row = bytes(range(240)) * 4
        check_frame(b"P6\n320 200\n255\n" + row * 200)

    def test_integer_scale_and_center(self):
        # 2x with a one-pixel margin on every side.
        width = 642
        row = bytes(3) + b"".join(bytes([i % 256]) * 6 for i in range(320)) + bytes(3)
        border = bytes(3 * width)
        pixels = bytearray(border + row * 400 + border)
        header = b"P6\n642 402\n255\n"
        self.assertEqual(check_frame(header + pixels), 2)
        for index in (3 * (width + 2), 3 * (width * 2 + 1)):
            pixels[index] ^= 1
            with self.assertRaisesRegex(ValueError, "incorrect framebuffer scaling"):
                check_frame(header + pixels)
            pixels[index] ^= 1

    def test_requested_scale(self):
        # A 1x frame centred on a 642x402 screen, checked at the scale asked for.
        width = 642
        row = bytes(3 * 161) + bytes(range(240)) * 4 + bytes(3 * 161)
        border = bytes(3 * width)
        pixels = border * 101 + row * 200 + border * 101
        header = b"P6\n642 402\n255\n"
        self.assertEqual(check_frame(header + pixels, 1), 1)
        with self.assertRaisesRegex(ValueError, "doesn't fit"):
            check_frame(header + pixels, 3)

    def test_firmware_colours_in_margin(self):
        margin = bytes(range(48))
        row = margin + bytes(320 * 3) + margin
        with self.assertRaisesRegex(ValueError, "missing game image"):
            check_frame(b"P6\n352 200\n255\n" + row * 200)

    def test_incomplete_screendump(self):
        with self.assertRaisesRegex(ValueError, "invalid QEMU screendump"):
            check_frame(b"P6\n320 200\n255\n" + bytes(320 * 199 * 3))


@unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"), "requires squashfs-tools")
class FpsLine(unittest.TestCase):
    def test_with_and_without_the_frames(self):
        # the wisp-fb release's binaries print the rate alone until it is rebuilt
        self.assertEqual(re.match(FPS_LINE, b"fbdoom: fps 70").groups(), (b"70", None, None))
        self.assertEqual(re.match(FPS_LINE, b"fbdoom: fps 1 (2 in 3480 ms)").groups(), (b"1", b"2", b"3480"))
        self.assertIsNone(re.match(FPS_LINE, b"fbdoom: fps 70 frames"))


class DataDisk(unittest.TestCase):
    def test_payload_contents_and_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            executable = directory / "input"
            executable.write_bytes(b"ELF fixture")
            wad = directory / "wad"
            wad.write_bytes(b"IWAD fixture")
            disk = build_disk(directory, executable, wad)
            root = directory / "extracted"
            subprocess.run(["unsquashfs", "-no-progress", "-d", root, disk], check=True,
                           stdout=subprocess.DEVNULL)
            self.assertEqual((root / "fbdoom").read_bytes(), executable.read_bytes())
            self.assertEqual((root / "fbdoom").stat().st_mode & 0o777, 0o755)
            self.assertEqual((root / "freedoom1.wad").read_bytes(), wad.read_bytes())
            self.assertEqual((root / "demo.rsp").read_text().split(),
                             ["-iwad", "/data/freedoom1.wad", "-nosound", "-timedemo", "demo1"])

    def test_sound_and_scale_in_response_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "input").write_bytes(b"ELF fixture")
            (directory / "wad").write_bytes(b"IWAD fixture")
            disk = build_disk(directory, directory / "input", directory / "wad", 1, with_sound=True)
            root = directory / "extracted"
            subprocess.run(["unsquashfs", "-no-progress", "-d", root, disk], check=True,
                           stdout=subprocess.DEVNULL)
            self.assertEqual((root / "demo.rsp").read_text().split(),
                             ["-iwad", "/data/freedoom1.wad", "-nomusic", "-scaling", "1",
                              "-timedemo", "demo1"])

    def test_phase2_keeps_its_name(self):
        # fbDOOM identifies the game by the WAD's file name: Phase 2 must not become freedoom1.wad
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "input").write_bytes(b"ELF fixture")
            (directory / "wad").write_bytes(b"IWAD fixture")
            disk = build_disk(directory, directory / "input", directory / "wad", play=True, game="freedoom2")
            root = directory / "extracted"
            subprocess.run(["unsquashfs", "-no-progress", "-d", root, disk], check=True,
                           stdout=subprocess.DEVNULL)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["fbdoom", "freedoom2.wad", "play.rsp"])
            self.assertEqual((root / "play.rsp").read_text().split(),
                             ["-iwad", "/data/freedoom2.wad", "-nosound"])


def frame(width, height, scale, paint=None):
    """A P6 screendump with a game-coloured frame centred at `scale`; paint() may override pixels."""
    left, top = (width - 320 * scale) // 2, (height - 200 * scale) // 2
    pixels = bytearray(width * height * 3)
    for y in range(200 * scale):
        for x in range(320 * scale):
            i = ((top + y) * width + left + x) * 3
            pixels[i:i + 3] = bytes([(x // scale) % 200, (y // scale) % 7 * 30, 50])
    if paint:
        paint(pixels, width, left, top)
    return f"P6\n{width} {height}\n255\n".encode() + bytes(pixels)


class Play(unittest.TestCase):
    def test_response_files(self):
        self.assertEqual(response().split(), ["-iwad", "/data/freedoom1.wad", "-nosound", "-timedemo", "demo1"])
        self.assertEqual(response(None, True, play=True, fps=True).split(),
                         ["-iwad", "/data/freedoom1.wad", "-nomusic", "-fps"])
        self.assertEqual(response(3, play=True).split()[-2:], ["-scaling", "3"])
        self.assertEqual(RESPONSE, {False: "demo.rsp", True: "play.rsp"})
        self.assertEqual(response(game="freedoom2").split(),
                         ["-iwad", "/data/freedoom2.wad", "-nosound", "-timedemo", "demo1"])

    def test_games_payload(self):
        self.assertEqual(games_payload("sparc32", "freedoom2"), ("/data/fbdoom-sparc32", "freedoom2-demo.rsp"))
        self.assertEqual(games_payload("x86_64", "freedoom1", play=True), ("/data/fbdoom-x86_64", "freedoom1.rsp"))
        self.assertEqual(games_payload("x86_64", "freedoom2", play=True, with_sound=True)[1], "freedoom2-sound.rsp")
        cmd = play_command("sparc32", "cg3", "/k", "/games.sqfs", payload=games_payload("sparc32", "freedoom2", True),
                           accelerator="tcg")
        self.assertTrue(cmd[cmd.index("-append") + 1].endswith(
            " quiet wisp=run wisp_data=/dev/sda wisp_run=/data/fbdoom-sparc32 -- @/data/freedoom2.rsp"))

    def test_sums(self):
        digest = "a" * 64
        self.assertEqual(parse_sums(f"{digest}  kernel-fb-x86_64\n{digest} *fbdoom-x86_64\n"),
                         {"kernel-fb-x86_64": digest, "fbdoom-x86_64": digest})
        with self.assertRaisesRegex(ValueError, "bad SHA256SUMS"):
            parse_sums("xyz  kernel-fb-x86_64\n")

    def test_play_command(self):
        cmd = play_command("sparc64", "std", "/k", "/d.sqfs", ("vnc", 3), "pa", "/q", "tcg")
        self.assertEqual(cmd[cmd.index("-vnc") + 1], "0.0.0.0:3")
        self.assertEqual(cmd[cmd.index("-display") + 1], "none")
        self.assertEqual(cmd[cmd.index("-prom-env") + 1], "ps2-mouse?=true")
        self.assertNotIn("virtio-keyboard-pci", cmd)
        self.assertIn("pa,id=snd0", cmd)
        self.assertIn("@/data/play.rsp", cmd[cmd.index("-append") + 1])
        local = play_command("x86_64", "std", "/k", "/d", ("local", "gtk"), accelerator="kvm")
        self.assertEqual(local[local.index("-display") + 1], "gtk")
        self.assertNotIn("-vnc", local)
        self.assertEqual(local[local.index("-accel") + 1], "kvm")
        self.assertNotIn("virtio-keyboard-pci", local)

    def test_input_devices(self):
        self.assertEqual(framebuffer.display_args("std", "x86_64"), ["-vga", "std"])
        # sun4u: the 8042's PS/2 keyboard and mouse (openbios-sparc64 0035)
        self.assertEqual(framebuffer.display_args("std", "sparc64"),
                         ["-vga", "std", "-prom-env", "ps2-mouse?=true"])
        # the Creator3D: the Sun keyboard and mouse on the EBus's su ports
        self.assertEqual(framebuffer.display_args("ffb", "sparc64"),
                         ["-vga", "ffb", "-machine", "sun-keyboard=on"])
        self.assertEqual(framebuffer.display_args("bochs-display", "aarch64"),
                         ["-device", "bochs-display", "-device", "virtio-keyboard-pci",
                          "-device", "virtio-mouse-pci"])
        self.assertEqual(framebuffer.display_args("cg3", "sparc32"), ["-vga", "cg3"])

    def overlay(self, scale, colours=((0, 0, 0), (255, 255, 255))):
        s = max(2, scale)

        def paint(pixels, width, left, top):
            for y in range(7 * s):
                for x in range(5 * s):
                    on = 1 <= x // s <= 3 and 1 <= y // s <= 5 and (x // s + y // s) % 2
                    i = ((top + s + y) * width + left + s + x) * 3
                    pixels[i:i + 3] = bytes(colours[on])
        return frame(320 * scale + 8, 200 * scale + 8, scale, paint)

    def test_overlay(self):
        for scale in (1, 3):
            data = self.overlay(scale)
            check_overlay(data, scale)
            self.assertEqual(check_frame(data, scale), scale)  # the box keeps the integer scaling
        with self.assertRaisesRegex(ValueError, "two colours"):
            check_overlay(frame(648, 408, 2), 2)
        with self.assertRaisesRegex(ValueError, "contrast"):
            check_overlay(self.overlay(2, ((90, 90, 90), (120, 120, 120))), 2)

    def test_status_bar(self):
        title = frame(320, 200, 1)

        def bar(pixels, width, left, top):
            i = ((top + 190) * width + left + 10) * 3
            pixels[i:i + 3] = bytes([255, 255, 255])
        self.assertFalse(status_bar_differs(title, title, 1))
        self.assertTrue(status_bar_differs(title, frame(320, 200, 1, bar), 1))


def console(width, height, prompt_rows=(), colours=("green", "blue")):
    """A screendump of the framebuffer console: black, with the prompt's colours on some rows."""
    pixels = bytearray(width * height * 3)
    for y in prompt_rows:
        for n, name in enumerate(colours):
            i = (y * width + 8 * n) * 3
            pixels[i:i + 3] = bytes(PROMPT_COLOURS[name])
    return f"P6\n{width} {height}\n255\n".encode() + bytes(pixels)


class Shell(unittest.TestCase):
    def test_payload_after_shell(self):
        self.assertEqual(payload_args("/data/fbdoom-x86_64", "freedoom1-demo.rsp", after_shell=True), [
            "quiet", "wisp=run", "wisp_after=shell", "wisp_data=/dev/sda", "wisp_run=/data/fbdoom-x86_64",
            "--", "@/data/freedoom1-demo.rsp"])
        self.assertNotIn("wisp_after=shell", payload_args("/data/fbdoom", "demo.rsp"))

    def test_prompt(self):
        line = b"\x1b[1;32mwisp\x1b[0m:\x1b[1;34msparc32\x1b[0m> "
        self.assertTrue(re.search(prompt("sparc32"), line))
        self.assertFalse(re.search(prompt("sparc64"), line))

    def test_console(self):
        self.assertEqual(check_console(console(64, 48, (40, 41))), [40, 41])
        self.assertEqual(check_console(console(64, 48, (2, 3)), top_only=True), [2, 3])
        with self.assertRaisesRegex(ValueError, "row 40"):
            check_console(console(64, 48, (2, 40)), top_only=True)
        self.assertEqual(check_console(console(64, 48, (8, 15)), one_prompt=True), [8, 15])
        with self.assertRaisesRegex(ValueError, "more than one prompt line"):
            check_console(console(64, 48, (8, 16)), one_prompt=True)
        for colours in (("green",), ("blue",), ()):
            with self.subTest(colours=colours), self.assertRaisesRegex(ValueError, "no shell prompt"):
                check_console(console(64, 48, (5,), colours))
        # a game frame has neither colour exactly
        with self.assertRaisesRegex(ValueError, "no shell prompt"):
            check_console(frame(320, 200, 1))

        # the prompt drawn over what is left of a game frame: not given back
        def prompt_over(pixels, width, left, top):
            for n, name in enumerate(("green", "blue")):
                pixels[n * 3:n * 3 + 3] = bytes(PROMPT_COLOURS[name])
        with self.assertRaisesRegex(ValueError, "still on the framebuffer"):
            check_console(frame(330, 210, 1, prompt_over))


class PlayWshdemo(unittest.TestCase):
    """doom.py --shell --wshdemo: play wshdemo-check's lines and the frame it holds on the screen."""

    # as on the pc: the layout comes with the first frame shown, after the first part's check
    LINES = (b"WSHDEMO: START api=soft res=8x6 mode=check hold\r\n"
             b"WSHDEMO: CHECK part=cube PASS 6 probes\r\n"
             b"WSHDEMO: INFO fb 64x48 32 bpp, line 256 bytes, frame 8x6 at 4x (32x24)\r\n"
             b"WSHDEMO: CHECK part=tunnel PASS 6 probes\r\n"
             b"WSHDEMO: CHECK part=plasma %s 6 probes\r\nWSHDEMO: FRAME\r\n")

    def run_lines(self, lines, colours=48):
        async def go():
            reader = asyncio.StreamReader()
            reader.feed_data(lines)
            reader.feed_eof()
            console = Console(type("Proc", (), {"stdout": reader})(), io.BytesIO())

            async def screendump():
                # the 8x6 frame at 4x, centred on 64x48: frame pixel n has colour n % colours
                pixels = bytearray(64 * 48 * 3)
                for y in range(24):
                    for x in range(32):
                        at = ((12 + y) * 64 + 16 + x) * 3
                        pixels[at:at + 3] = bytes(((x // 4 + y // 4 * 8) % colours * 5, 7, 9))
                return b"P6\n64 48\n255\n" + bytes(pixels)
            with mock.patch.object(asyncio, "sleep", mock.AsyncMock()):
                return await wshdemo_lines(console, screendump, 0)
        return asyncio.run(go())

    def test_pass(self):
        lines = self.LINES % b"PASS"
        checks, colours, end = self.run_lines(lines)
        self.assertEqual(checks, {"cube": "PASS", "tunnel": "PASS", "plasma": "PASS"})
        self.assertEqual((colours, end), (48, len(lines)))

    def test_fail_and_blank(self):
        checks, _, _ = self.run_lines(self.LINES % b"FAIL")
        self.assertEqual(checks["plasma"], "FAIL")
        with self.assertRaisesRegex(ValueError, "only 4 colours"):
            self.run_lines(self.LINES % b"PASS", colours=4)

    def test_patterns_as_wshdemo_py(self):
        import wshdemo
        line = (b"WSHDEMO: INFO fb 1024x768 8 bpp, line 1024 bytes, frame 320x240 at 3x (960x720), "
                b"6x7x6 cube, ordered dither")
        self.assertEqual(WSHDEMO_LAYOUT.search(line).groups(), wshdemo.LAYOUT.search(line).groups()[3:])
        line = b"WSHDEMO: CHECK part=cube PASS 6 probes"
        self.assertEqual(WSHDEMO_CHECK.search(line).groups(), wshdemo.CHECK.search(line).groups())
