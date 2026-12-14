"""The Browser SPARC machine table (docs/public/browser-sparc/machines.json) against the build and
the page: every machine's emulator, firmware and kernel is built and bundled, gets a snapshot, and
has a link in the page's picker.

    python3 -m unittest discover -s web/tests -v

Standard library only.
"""
import importlib.util
import json
import os
import re
import socket
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PAGE = os.path.join(ROOT, "docs", "public", "browser-sparc")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py"),
                                                  os.path.join(ROOT, "web", "scripts", name))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


snap = load_script("make-snapshot.py")
clock = load_script("clock-check.py")
MACHINES = snap.load_machines(os.path.join(PAGE, "machines.json"))
ARCHES = ("sparc32", "sparc64", "x86_64", "aarch64")


class MachineTable(unittest.TestCase):
    def test_arches(self):
        self.assertEqual(tuple(MACHINES), ARCHES)

    def test_fields(self):
        for arch, m in MACHINES.items():
            with self.subTest(arch=arch):
                for key in ("name", "detail", "qemu", "args", "memory", "maxMemory", "files",
                            "kernel", "append", "snapshot"):
                    self.assertIn(key, m)
                self.assertEqual(m["kernel"], f"wisp-{arch}-kernel")
                self.assertLessEqual(m["memory"], m["maxMemory"])
                self.assertIn("wisp=shell", m["append"].split())
                # the console is the page's: no -serial, -chardev or -m in the table
                for opt in ("-serial", "-chardev", "-m", "-kernel", "-append"):
                    self.assertNotIn(opt, m["args"])

    def test_snapshot_names_unique(self):
        names = [m["snapshot"] for m in MACHINES.values()]
        names += [e["snapshot"] for m in MACHINES.values()
                  for e in m.get("display", {}).get("modes", {}).values()]
        self.assertEqual(len(names), len(set(names)))

    def test_firmware_paths(self):
        for arch, m in MACHINES.items():
            with self.subTest(arch=arch):
                for name, path in m["files"].items():
                    self.assertEqual(path, "/fw/" + name)
                # every file the options name is written into the file system
                for arg in m["args"]:
                    if arg.startswith("/fw/"):
                        self.assertIn(arg, m["files"].values())

    def test_sparc32_command(self):
        # the SS-5's options as the page had them before the machine table (the kernel's path
        # aside: each machine's kernel has its own now)
        self.assertEqual(snap.machine_args(MACHINES["sparc32"]), [
            "-M", "SS-5", "-bios", "/fw/openbios-sparc32", "-m", "128", "-nodefaults",
            "-display", "none", "-monitor", "none", "-serial", "chardev:console",
            "-kernel", "/wisp/wisp-sparc32-kernel", "-append", "console=ttyS0 wisp=shell",
        ])
        self.assertEqual(snap.snapshot_name(MACHINES["sparc32"]), "wisp-ss5-128m")

    def test_page_files(self):
        self.assertEqual(snap.page_files(MACHINES["x86_64"]), {
            "bios-256k.bin": "/fw/bios-256k.bin", "linuxboot_dma.bin": "/fw/linuxboot_dma.bin",
            "kvmvapic.bin": "/fw/kvmvapic.bin", "wisp-x86_64-kernel": "/wisp/wisp-x86_64-kernel",
        })
        self.assertEqual(snap.page_files(MACHINES["aarch64"]),
                         {"wisp-aarch64-kernel": "/wisp/wisp-aarch64-kernel"})


DISPLAYS = {arch: m["display"] for arch, m in MACHINES.items() if "display" in m}


class DisplayModes(unittest.TestCase):
    def test_which(self):
        # the PC first, then the SS-5 and sun4u; Arm virt's minimal device set has no display yet
        self.assertEqual(tuple(DISPLAYS), ("sparc32", "sparc64", "x86_64"))
        self.assertEqual(tuple(DISPLAYS["x86_64"]["modes"]), ("fb", "doom"))
        self.assertEqual(tuple(DISPLAYS["sparc64"]["modes"]), ("fb", "doom"))
        self.assertEqual(tuple(DISPLAYS["sparc32"]["modes"]), ("fb",))

    def test_fields(self):
        for arch, d in DISPLAYS.items():
            with self.subTest(arch=arch):
                for key in ("name", "width", "height", "keyboard", "kernel", "memory", "args", "files", "modes"):
                    self.assertIn(key, d)
                self.assertEqual(d["kernel"], f"wisp-{arch}-kernel-fb")
                self.assertLessEqual(d["memory"], MACHINES[arch]["maxMemory"])
                for opt in ("-serial", "-chardev", "-m", "-kernel", "-append", "-display", "-drive"):
                    self.assertNotIn(opt, d["args"])
                self.assertIn(f"{d['width']} x {d['height']}", d["name"])
                # the display's ROM: QEMU looks it up by name in -L
                args = MACHINES[arch]["args"] + d["args"]
                self.assertEqual(args[args.index("-L") + 1], "/fw")
                self.assertEqual(len(d["files"]), 1)
                for name, path in d["files"].items():
                    self.assertNotIn(",", name)  # GitHub renames such release assets
                    self.assertEqual(os.path.dirname(path), "/fw")
                    self.assertIn(path, snap.page_files(MACHINES[arch], "fb").values())
                    self.assertNotIn(path, snap.page_files(MACHINES[arch]).values())
                for mode, e in d["modes"].items():
                    self.assertIn(mode, ("fb", "doom"))
                    self.assertTrue(e["ready"])
                    if mode == "fb":
                        self.assertEqual(e["ready"], [f"wisp:{arch}>"])
                        self.assertIn("wisp=shell", e["append"].split())
                    else:
                        self.assertIn("disk", d)
                        self.assertIn(f"wisp_run=/data/fbdoom-{arch}", e["append"].split())
                        self.assertIn("wisp_data=/dev/sda", e["append"].split())
                        self.assertIn("fbdoom: frame 70", e["ready"])

    def test_pc_doom_command(self):
        self.assertEqual(snap.machine_args(MACHINES["x86_64"], mode="doom"), [
            "-M", "pc", "-L", "/fw", "-bios", "/fw/bios-256k.bin",
            "-vga", "std", "-global", "VGA.xres=640", "-global", "VGA.yres=480",
            "-m", "256", "-nodefaults", "-display", "none", "-monitor", "none",
            "-serial", "chardev:console",
            "-drive", "file=/disk/wisp-games.squashfs,format=raw,if=ide,index=0",
            "-kernel", "/wisp/wisp-x86_64-kernel-fb", "-append",
            "console=ttyS0 quiet wisp=run wisp_after=shell wisp_data=/dev/sda "
            "wisp_run=/data/fbdoom-x86_64 -- @/data/freedoom1.rsp -fps",
        ])
        self.assertEqual(snap.snapshot_name(MACHINES["x86_64"], mode="doom"), "wisp-pc-doom-256m")
        # the serial shell is unchanged, and ?mem= does not apply to a display mode
        self.assertEqual(snap.snapshot_name(MACHINES["x86_64"]), "wisp-pc-128m")
        self.assertEqual(snap.snapshot_name(MACHINES["x86_64"], 64, "fb"), "wisp-pc-fb-256m")
        self.assertEqual(snap.modes(MACHINES["x86_64"]), ["serial", "fb", "doom"])
        self.assertEqual(snap.modes(MACHINES["aarch64"]), ["serial"])
        self.assertEqual(snap.ready("x86_64", MACHINES["x86_64"], "doom"), "fbdoom: frame 70")

    def test_ss5_fb_command(self):
        args = snap.machine_args(MACHINES["sparc32"], mode="fb")
        self.assertNotIn("-drive", args)
        self.assertEqual(args[:8], ["-M", "SS-5", "-bios", "/fw/openbios-sparc32", "-L", "/fw",
                                    "-vga", "cg3"])
        self.assertEqual(snap.page_files(MACHINES["sparc32"], "fb"), {
            "openbios-sparc32": "/fw/openbios-sparc32",
            "qemu-cgthree.bin": "/fw/QEMU,cgthree.bin",
            "wisp-sparc32-kernel-fb": "/wisp/wisp-sparc32-kernel-fb",
        })
        self.assertEqual(snap.page_files(MACHINES["sparc64"], "doom")["wisp-games.squashfs"],
                         "/disk/wisp-games.squashfs")

    def test_clock_check_modes(self):
        # every snapshot at wisp's prompt; nothing answers `info` while fbDOOM runs
        self.assertEqual({a: clock.shell_modes(a, m) for a, m in MACHINES.items()}, {
            "sparc32": ["serial", "fb"], "sparc64": ["serial", "fb"], "x86_64": ["serial", "fb"],
            "aarch64": ["serial"],
        })
        self.assertIn('clock-check.py /src/machines.json "$a/all"', read("web", "Dockerfile"))

    def test_games_disk_has_the_doom_machines(self):
        text = read("web", "Dockerfile")
        games = text[text.index("AS games"):text.index("AS files")]
        for arch, d in DISPLAYS.items():
            if "doom" in d["modes"]:
                with self.subTest(arch=arch):
                    self.assertIn(f"--binary {arch}=", games)
                    self.assertEqual(d["disk"]["file"], "wisp-games.squashfs")

    def test_patch(self):
        patch = read("web", "patches", "emscripten-display.patch")
        self.assertIn("+    { 'name': 'emscripten', 'if': 'CONFIG_EMSCRIPTEN' }", patch)
        self.assertIn("+++ b/ui/emscripten.c", patch)
        js = read("docs", "public", "browser-sparc", "browser-sparc.js")
        # the shared block's layout, on both sides
        for word in ("WD_LOCK,", "WD_GENERATION,", "WD_EV_HEAD,", "WD_HEADER = 16"):
            self.assertIn(word, patch)
        for word in ("LOCK: 2", "GENERATION: 5", "HEAD: 13", "HEADER: 16", "EVENTS: 256"):
            self.assertIn(word, js)
        self.assertIn("WD_EV_SIZE = 256", patch)


class Drain(unittest.TestCase):
    def test_takes_what_comes_until_the_time_is_up(self):
        a, b = socket.socketpair()
        with a, b:
            b.sendall(b"fbdoom: fps 70\n")
            self.assertEqual(snap.drain(a, 0.05), b"fbdoom: fps 70\n")
            self.assertEqual(snap.drain(a, 0.05), b"")
            b.sendall(b"last")
            b.close()
            self.assertEqual(snap.drain(a, 5), b"last")


class BuildCoversTable(unittest.TestCase):
    def test_qemu_targets(self):
        text = read("web", "scripts", "build-qemu.sh")
        targets = re.search(r"^TARGETS=\$\{TARGETS:-([^}]*)\}", text, re.M).group(1).split(",")
        targets += re.search(r"^MINIMAL_TARGETS=\$\{MINIMAL_TARGETS-([^}]*)\}", text, re.M).group(1).split(",")
        bins = {"qemu-system-" + t.removesuffix("-softmmu") for t in targets}
        self.assertEqual(bins, {m["qemu"] for m in MACHINES.values()})

    def test_dockerfile(self):
        text = read("web", "Dockerfile")
        loops = re.findall(r"for a in ([a-z0-9_ ]+); do", text)
        self.assertTrue(loops)
        for loop in loops:
            self.assertEqual(tuple(loop.split()), ARCHES)
        self.assertIn("./build.sh " + " ".join(ARCHES), text)
        bundle = text[text.index("AS bundle"):]
        for arch, m in MACHINES.items():
            for name in [*m["files"], *m.get("display", {}).get("files", {})]:
                with self.subTest(file=name):
                    self.assertIn(name, bundle)
        # every display's kernel-fb is copied out of the kernel stage, the games disk is bundled,
        # and the snapshot stage makes every mode
        fb = re.search(r"for fb in ([a-z0-9_ ]+); do", text).group(1).split()
        self.assertEqual(fb, list(DISPLAYS))
        self.assertIn("TIER_FB=1", text)
        # the SS-5's has one CPU: the SMP kernel's ticks overflow its stack in a browser
        self.assertIn("TIER_FB_UP=1", text)
        self.assertIn('make-snapshot.py /src/machines.json "$a/all"', text)
        self.assertIn("wisp-games.squashfs", bundle)
        self.assertIn("fbdoom-source.tar.gz", bundle)

    def test_dockerignore(self):
        self.assertIn("!docs/public/browser-sparc/machines.json",
                      read("web", "Dockerfile.dockerignore").split())


class PageCoversTable(unittest.TestCase):
    def test_picker(self):
        html = read("docs", "public", "browser-sparc", "index.html")
        self.assertEqual(tuple(re.findall(r'data-arch="([^"]+)"', html)), ARCHES)

    def test_script_reads_table(self):
        js = read("docs", "public", "browser-sparc", "browser-sparc.js")
        self.assertIn('fetch("machines.json")', js)
        # the page's options in the order make-snapshot.py's machine_args() has them, around the
        # console's -chardev
        for opt in ('"-nodefaults"', '"-display", "none"', '"-monitor", "none"',
                    '"-serial", "chardev:console"', '"-kernel", kernelPath', '"-append", machine.append',
                    '...display.args', '"-display", "emscripten"', '"-append", entry.append',
                    'format=raw,${disk.drive}'):
            self.assertIn(opt, js)

    def test_page_has_screen(self):
        html = read("docs", "public", "browser-sparc", "index.html")
        for element in ('id="screen"', 'id="modes"', 'id="capture"', 'id="screen-wrap"'):
            self.assertIn(element, html)


if __name__ == "__main__":
    unittest.main()
