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
        self.assertEqual(tuple(DISPLAYS), ARCHES)
        self.assertEqual(tuple(DISPLAYS["x86_64"]["modes"]), ("fb", "doom", "wshdemo"))
        self.assertEqual(tuple(DISPLAYS["sparc64"]["modes"]),
                         ("fb", "doom", "wshdemo", "ffb", "ffb-doom", "ffb-wshdemo"))
        self.assertEqual(tuple(DISPLAYS["sparc32"]["modes"]), ("fb", "wshdemo"))
        self.assertEqual(tuple(DISPLAYS["aarch64"]["modes"]), ("fb", "doom", "wshdemo"))

    def test_fields(self):
        for arch, d in DISPLAYS.items():
            with self.subTest(arch=arch):
                # the games disk as wisp sees it: IDE and SCSI disks are sd*, virt's virtio-blk is vd*
                data = "wisp_data=/dev/vda" if d["disk"]["drive"].startswith("if=virtio") else "wisp_data=/dev/sda"
                for key in ("name", "width", "height", "keyboard", "kernel", "memory", "args", "files", "modes"):
                    self.assertIn(key, d)
                self.assertEqual(d["kernel"], f"wisp-{arch}-kernel-fb")
                self.assertLessEqual(d["memory"], MACHINES[arch]["maxMemory"])
                for mode, e in d["modes"].items():
                    # each mode's display: the default one or the mode's own device
                    shown, _e = snap.display_mode(MACHINES[arch], mode)
                    for opt in ("-serial", "-chardev", "-m", "-kernel", "-append", "-display", "-drive"):
                        self.assertNotIn(opt, shown["args"])
                    self.assertIn(f"{shown['width']} x {shown['height']}", shown["name"])
                    # the display's ROM: QEMU looks it up by name in -L. virt has no firmware to run
                    # one, so its bochs-display goes without
                    args = MACHINES[arch]["args"] + shown["args"]
                    if arch == "aarch64":
                        self.assertIn("romfile=", args[args.index("-device") + 1].split(","))
                        self.assertEqual(shown["files"], {})
                    else:
                        self.assertEqual(args[args.index("-L") + 1], "/fw")
                        self.assertEqual(len(shown["files"]), 1)
                    for name, path in shown["files"].items():
                        self.assertNotIn(",", name)  # GitHub renames such release assets
                        self.assertEqual(os.path.dirname(path), "/fw")
                        self.assertIn(path, snap.page_files(MACHINES[arch], mode).values())
                        self.assertNotIn(path, snap.page_files(MACHINES[arch]).values())
                    kind = snap.kind(mode, e)
                    self.assertIn(kind, ("fb", "doom", "wshdemo"))
                    self.assertTrue(e["ready"])
                    if kind == "fb":
                        self.assertEqual(e["ready"], [f"wisp:{arch}>"])
                        self.assertIn("wisp=shell", e["append"].split())
                    elif kind == "wshdemo":
                        # wshdemo from the games disk, with its music, and the shell after it; saved in
                        # the cube, running once any part's FPS line comes
                        self.assertIn("disk", d)
                        self.assertNotEqual(e.get("disk"), False)
                        words = e["append"].split()
                        self.assertIn(f"wisp_run=/data/wshdemo-{arch}", words)
                        self.assertIn(data, words)
                        self.assertIn("wisp_after=shell", words)
                        # its options in a response file: the SS-5's OpenBIOS stops on some words
                        # on the command line (e2e/wisp/gamesdisk.py, WSHDEMO_RSP)
                        self.assertEqual(words[words.index("--") + 1:], ["@/data/wshdemo-sound.rsp"])
                        self.assertEqual(e["ready"], ["WSHDEMO: FPS part=cube", "WSHDEMO: FPS part="])
                    else:
                        self.assertIn("disk", d)
                        self.assertIn(f"wisp_run=/data/fbdoom-{arch}", e["append"].split())
                        self.assertIn(data, e["append"].split())
                        self.assertIn("fbdoom: frame 70", e["ready"])
                        # with its effects, for a machine of a few frames a second
                        words = e["append"].split()
                        self.assertEqual(words[words.index("--") + 1:],
                                         ["@/data/freedoom1-sound.rsp", "-fps", "-slowsnd"])

    def test_pc_doom_command(self):
        self.assertEqual(snap.machine_args(MACHINES["x86_64"], mode="doom"), [
            "-M", "pc", "-L", "/fw", "-bios", "/fw/bios-256k.bin",
            "-vga", "std", "-global", "VGA.xres=640", "-global", "VGA.yres=480",
            "-audiodev", "none,id=snd0", "-device", "AC97,audiodev=snd0",
            "-m", "256", "-nodefaults", "-display", "none", "-monitor", "none",
            "-serial", "chardev:console",
            "-drive", "file=/disk/wisp-games.squashfs,format=raw,if=ide,index=0",
            "-kernel", "/wisp/wisp-x86_64-kernel-fb", "-append",
            "console=ttyS0 quiet wisp=run wisp_after=shell wisp_data=/dev/sda "
            "wisp_run=/data/fbdoom-x86_64 -- @/data/freedoom1-sound.rsp -fps -slowsnd",
        ])
        self.assertEqual(snap.snapshot_name(MACHINES["x86_64"], mode="doom"), "wisp-pc-doom-256m")
        # the serial shell is unchanged, and ?mem= does not apply to a display mode
        self.assertEqual(snap.snapshot_name(MACHINES["x86_64"]), "wisp-pc-128m")
        self.assertEqual(snap.snapshot_name(MACHINES["x86_64"], 64, "fb"), "wisp-pc-fb-256m")
        self.assertEqual(snap.modes(MACHINES["x86_64"]), ["serial", "fb", "doom", "wshdemo"])
        self.assertEqual(snap.ready("x86_64", MACHINES["x86_64"], "doom"), "fbdoom: frame 70")

    def test_virt_wshdemo_command(self):
        # bochs-display and the virtio keyboard and mouse on PCI Express, the games disk on virtio-blk
        self.assertEqual(snap.machine_args(MACHINES["aarch64"], mode="wshdemo"), [
            "-M", "virt", "-cpu", "cortex-a57", "-device", "bochs-display,xres=640,yres=480,romfile=",
            "-device", "virtio-keyboard-pci", "-device", "virtio-mouse-pci",
            "-audiodev", "none,id=snd0", "-device", "AC97,audiodev=snd0",
            "-m", "256", "-nodefaults", "-display", "none", "-monitor", "none",
            "-serial", "chardev:console",
            "-drive", "file=/disk/wisp-games.squashfs,format=raw,if=virtio,index=0",
            "-kernel", "/wisp/wisp-aarch64-kernel-fb", "-append",
            "console=ttyAMA0 quiet wisp=run wisp_after=shell wisp_data=/dev/vda "
            "wisp_run=/data/wshdemo-aarch64 -- @/data/wshdemo-sound.rsp",
        ])
        self.assertEqual(snap.snapshot_name(MACHINES["aarch64"], mode="fb"), "wisp-virt-fb-256m")

    def test_virt_devices_are_built(self):
        # build-qemu.sh configures the Arm target with web/devices/aarch64-softmmu.mak only, so every
        # device of its display has to be named there
        built = set(re.findall(r"^CONFIG_(\w+)=y$", read("web", "devices", "aarch64-softmmu.mak"), re.M))
        self.assertEqual(built, {"BOCHS_DISPLAY", "VIRTIO_PCI", "VIRTIO_INPUT", "VIRTIO_BLK", "AC97"})
        build = read("web", "scripts", "build-qemu.sh")
        self.assertIn('cp "$WEB_DEVICES/$t.mak" "$WORK/qemu/src/configs/devices/$t/wsh-web.mak"', build)
        self.assertIn("=wsh-web", build)
        self.assertIn("COPY web/devices/ /src/web-devices/\n", read("web", "Dockerfile"))
        self.assertIn("!web/devices/", read("web", "Dockerfile.dockerignore").split())

    def test_sun4u_ffb_command(self):
        # the Creator3D in place of the standard VGA, with the Sun keyboard and mouse, and the same
        # kernel, data disk and kernel command lines as the std VGA's modes
        for mode, other in (("ffb", "fb"), ("ffb-doom", "doom")):
            with self.subTest(mode=mode):
                args = snap.machine_args(MACHINES["sparc64"], mode=mode)
                self.assertEqual(args[:10], ["-M", "sun4u", "-bios", "/fw/openbios-sparc64", "-L", "/fw",
                                             "-vga", "ffb", "-machine", "sun-keyboard=on"])
                self.assertNotIn("ps2-mouse?=true", args)
                std = snap.machine_args(MACHINES["sparc64"], mode=other)
                self.assertEqual(args[10:], std[std.index("-audiodev"):])
                self.assertEqual(snap.page_files(MACHINES["sparc64"], mode), {
                    "openbios-sparc64": "/fw/openbios-sparc64", "qemu-ffb.bin": "/fw/QEMU,ffb.bin",
                    "wisp-sparc64-kernel-fb": "/wisp/wisp-sparc64-kernel-fb",
                    "wisp-games.squashfs": "/disk/wisp-games.squashfs",
                })
        self.assertEqual(snap.snapshot_name(MACHINES["sparc64"], mode="ffb-doom"), "wisp-sun4u-ffb-doom-256m")
        self.assertEqual(snap.ready("sparc64", MACHINES["sparc64"], "ffb"), "wisp:sparc64>")
        shown, _e = snap.display_mode(MACHINES["sparc64"], "ffb")
        self.assertEqual((shown["width"], shown["height"]), (1152, 900))

    def test_ss5_fb_command(self):
        # the framebuffer mode without the games disk ("disk": false), as before wshdemo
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

    def test_ss5_wshdemo_command(self):
        # the games disk on the ESP's first SCSI target, which wisp's kernel-fb sees as /dev/sda
        args = snap.machine_args(MACHINES["sparc32"], mode="wshdemo")
        self.assertEqual(args[args.index("-drive") + 1],
                         "file=/disk/wisp-games.squashfs,format=raw,if=scsi,index=0")
        self.assertEqual(args[args.index("-kernel") + 1], "/wisp/wisp-sparc32-kernel-fb")
        self.assertEqual(snap.page_files(MACHINES["sparc32"], "wshdemo")["wisp-games.squashfs"],
                         "/disk/wisp-games.squashfs")
        self.assertEqual(snap.snapshot_name(MACHINES["sparc32"], mode="wshdemo"), "wisp-ss5-wshdemo-128m")
        # the Creator3D's wshdemo: the Creator3D's devices, the std VGA's command line
        ffb = snap.machine_args(MACHINES["sparc64"], mode="ffb-wshdemo")
        std = snap.machine_args(MACHINES["sparc64"], mode="wshdemo")
        self.assertEqual(ffb[6:10], ["-vga", "ffb", "-machine", "sun-keyboard=on"])
        self.assertEqual(ffb[10:], std[std.index("-audiodev"):])
        js = read("docs", "public", "browser-sparc", "browser-sparc.js")
        self.assertIn("entry.disk !== false", js)

    def test_clock_check_modes(self):
        # every snapshot at wisp's prompt; nothing answers `info` while fbDOOM runs
        self.assertEqual({a: clock.shell_modes(a, m) for a, m in MACHINES.items()}, {
            "sparc32": ["serial", "fb"], "sparc64": ["serial", "fb", "ffb"], "x86_64": ["serial", "fb"],
            "aarch64": ["serial", "fb"],
        })
        self.assertIn('clock-check.py /src/machines.json "$a/all"', read("web", "Dockerfile"))

    def test_games_disk_has_the_doom_machines(self):
        text = read("web", "Dockerfile")
        games = text[text.index("AS games"):text.index("AS files")]
        for arch, d in DISPLAYS.items():
            kinds = {snap.kind(mode, e) for mode, e in d["modes"].items()}
            if "doom" in kinds:
                with self.subTest(arch=arch, program="fbdoom"):
                    self.assertIn(f"--binary {arch}=", games)
                    self.assertEqual(d["disk"]["file"], "wisp-games.squashfs")
            if "wshdemo" in kinds:
                with self.subTest(arch=arch, program="wshdemo"):
                    self.assertIn(f"--wshdemo {arch}=/inputs/wshdemo/wshdemo-{arch}", games)
                    self.assertEqual(d["disk"]["file"], "wisp-games.squashfs")
        # every display machine has wshdemo, built in the wshdemo stage for each of them
        stage = text[text.index("AS wshdemo"):text.index("AS games")]
        built = re.search(r"for d in ([a-z0-9_ ]+); do", stage).group(1).split()
        self.assertEqual(sorted(built), sorted(DISPLAYS))
        self.assertIn("build-wisp.sh", stage)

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


class Sound(unittest.TestCase):
    def test_cards(self):
        # the SS-5's own CS4231, AC97 on the others; only wisp's framebuffer kernels have the drivers,
        # so the serial shell's machine has no sound (and its snapshots are the same as without)
        for arch, d in DISPLAYS.items():
            with self.subTest(arch=arch):
                card = ["-machine", "audiodev=snd0"] if arch == "sparc32" else ["-device", "AC97,audiodev=snd0"]
                self.assertEqual(d["sound"]["args"], card)
                self.assertNotIn("-audiodev", snap.machine_args(MACHINES[arch]))
                for mode in d["modes"]:
                    args = snap.machine_args(MACHINES[arch], mode=mode)
                    at = args.index("-audiodev")
                    self.assertEqual(args[at + 1:at + 4], ["none,id=snd0", *card])

    def test_without(self):
        # the interpreter's build, and the page with files from before the audio driver
        silent = snap.load_machines(os.path.join(ROOT, "docs", "public", "browser-sparc", "machines.json"), sound=False)
        for arch, m in silent.items():
            for mode in m["display"]["modes"]:
                with self.subTest(arch=arch, mode=mode):
                    args = " ".join(snap.machine_args(m, mode=mode))
                    self.assertNotRegex(args, "snd|sound|audiodev")
        js = read("docs", "public", "browser-sparc", "browser-sparc.js")
        self.assertIn('entry.append.replace("-sound.rsp", ".rsp").replace(" -slowsnd", "")', js)

    def test_patch(self):
        patch = read("web", "patches", "emscripten-sound.patch")
        js = read("docs", "public", "browser-sparc", "browser-sparc.js")
        worklet = read("docs", "public", "browser-sparc", "audio-worklet.js")
        self.assertIn("+            { 'name': 'emscripten', 'if': 'CONFIG_EMSCRIPTEN' },", patch)
        # the shared block's words: the C enum's order, and the page's and the worklet's numbers
        enum = patch[patch.index("+enum {"):patch.index("+    WA_HEADER = 16,")]
        words = {w: i for i, w in enumerate(re.findall(r"^\+    WA_(\w+),", enum, re.M))}
        self.assertEqual(len(words), 12)
        for text, all_words in ((worklet, True), (js, False)):
            table = re.search(r"const WA = \{(.*?)\};", text, re.S).group(1)
            got = {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", table)}
            self.assertEqual(got.pop("HEADER"), 16)
            self.assertEqual(got, words if all_words else {k: words[k] for k in got})
        # emscripten-display.patch brings CONFIG_EMSCRIPTEN, and build-qemu.sh applies them by name
        self.assertLess("emscripten-display.patch", "emscripten-sound.patch")
        self.assertIn('for p in "$WEB_PATCHES"/*.patch', read("web", "scripts", "build-qemu.sh"))

    def test_page(self):
        js = read("docs", "public", "browser-sparc", "browser-sparc.js")
        self.assertIn('["-audiodev", "emscripten,id=snd0", ...display.sound.args]', js)
        self.assertIn('addModule("audio-worklet.js")', js)
        # only with files that have the audio driver, which the build says in versions.txt
        self.assertIn("/^audiodev: emscripten$/m.test(versions)", js)
        self.assertIn("""if [ "$TCG" = wasm ]; then echo 'audiodev: emscripten' >> /bundle/versions.txt; fi""", read("web", "Dockerfile"))
        self.assertIn('id="sound"', read("docs", "public", "browser-sparc", "index.html"))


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

    def test_pve_patches(self):
        # the wsh series is written on top of pve-qemu's extra/ patches: they are in the build
        # context, the workflow checks the submodule out, and they go in before the wsh ones
        self.assertIn("COPY submodules/pve-qemu/debian/patches/ /src/pve-patches/\n", read("web", "Dockerfile"))
        self.assertIn("\n!submodules/pve-qemu/debian/patches/\n", read("web", "Dockerfile.dockerignore"))
        self.assertIn("submodules/pve-qemu\n", read(".github", "workflows", "browser-sparc.yml"))
        build = read("web", "scripts", "build-qemu.sh")
        self.assertLess(build.index('< "$WORK/extra-series"'), build.index('< "$WORK/wsh-series"'))

    def test_dockerfile(self):
        text = read("web", "Dockerfile")
        loops = re.findall(r"for a in ([a-z0-9_ ]+); do", text)
        self.assertTrue(loops)
        for loop in loops:
            self.assertEqual(tuple(loop.split()), ARCHES)
        self.assertIn("./build.sh " + " ".join(ARCHES), text)
        bundle = text[text.index("AS bundle"):]
        for arch, m in MACHINES.items():
            devices = m.get("display", {}).get("devices", {}).values()
            for name in [*m["files"], *m.get("display", {}).get("files", {}),
                         *(n for dev in devices for n in dev.get("files", {}))]:
                with self.subTest(file=name):
                    self.assertIn(name, bundle)
        # every display's kernel-fb is copied out of the kernel stage, the games disk is bundled,
        # and the snapshot stage makes every mode
        fb = re.search(r"for fb in ([a-z0-9_ ]+); do", text).group(1).split()
        self.assertEqual(fb, list(DISPLAYS))
        self.assertIn("TIER_FB=1", text)
        # the SS-5's has one CPU: the SMP kernel's ticks overflow its stack in a browser
        self.assertIn("TIER_FB_UP=1", text)
        # Arm virt's ticks at 100 Hz: 250 a second leave the interpreter no time for anything else
        self.assertIn("TIER_FB_HZ100=1", text)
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
        # a mode's own device, as make-snapshot.py's display_mode() has it
        self.assertIn("{ ...display, ...display.devices[entry.device] }", js)

    def test_page_has_screen(self):
        html = read("docs", "public", "browser-sparc", "index.html")
        for element in ('id="screen"', 'id="modes"', 'id="capture"', 'id="screen-wrap"'):
            self.assertIn(element, html)


class WasmTcgPatches(unittest.TestCase):
    """web/patches/wasm-tcg/: the series file and the patches agree, and every patch is the author's
    but our own (wsh-*), which come after them"""

    def test_series(self):
        folder = os.path.join(ROOT, "web", "patches", "wasm-tcg")
        series = [line for line in read("web", "patches", "wasm-tcg", "series").splitlines()
                  if line and not line.startswith("#")]
        files = sorted(f for f in os.listdir(folder) if f.endswith(".patch"))
        self.assertEqual(series, files)
        for name in series:
            if name.startswith("wsh-"):
                continue
            with self.subTest(patch=name):
                text = read("web", "patches", "wasm-tcg", name)
                self.assertIn("\nSigned-off-by: Kohei Tokunaga <ktokunaga.mail@gmail.com>\n", text)
        # build-qemu.sh applies them only with TCG=wasm, and configures without the interpreter then
        build = read("web", "scripts", "build-qemu.sh")
        self.assertIn('"$WEB_PATCHES/wasm-tcg/series"', build)
        self.assertIn("wasm) tcg_flags= ;;", build)


if __name__ == "__main__":
    unittest.main()
