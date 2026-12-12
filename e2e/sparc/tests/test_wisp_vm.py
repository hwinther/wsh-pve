"""`wsh-lab wisp-vm` (wisp_vm.py) without a PVE node: the VM options per architecture, the kernel command
line and `args` (the shell, the games disk's shell, an entry of games.txt with the shell after it),
sound (audio0) and the D-Bus display, the SHA-256 checked downloads from a local directory laid out like
the releases, the games disk (with squashfs-tools; gamesdisk.py's layout, with and without wshdemo), a
create run against a local release with pvesh mocked, the refusals (an existing VMID, a VM it didn't
make, another node, an entry the disk won't have). Standard library only, no network:

    cd e2e/sparc && python3 -m unittest -v tests/test_wisp_vm.py
"""
import argparse
import contextlib
import hashlib
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import wisp_vm  # noqa: E402

WISP = os.path.join(HERE, "..", "wisp")
FETCH_PY = os.path.join(WISP, "doom", "fetch.py")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


class Params(unittest.TestCase):
    def test_shell_vm_has_a_serial_console(self):
        for arch in wisp_vm.ARCHES:
            with self.subTest(arch=arch):
                p = wisp_vm.vm_params(arch, 900, "/k", kvm=False)
                self.assertEqual(p["vga"], "serial0")
                self.assertEqual(p["serial0"], "socket")
                self.assertEqual(p["tags"], wisp_vm.TAG)
                words = shlex.split(p["args"])
                self.assertEqual(words[:2], ["-kernel", "/k"])
                self.assertIn("wisp=shell", words[3])
                self.assertNotIn("-device", words)  # no framebuffer, no keyboard
                self.assertFalse(any(k.startswith(("ide", "scsi")) and k != "scsihw" for k in p))

    def test_profiles(self):
        sparc32 = wisp_vm.vm_params("sparc32", 1, "/k", fb=True)
        self.assertEqual((sparc32["arch"], sparc32["machine"], sparc32["bios"], sparc32["vga"]),
                         ("sparc", "SS-5", "openbios-sparc32", "cg3"))
        self.assertEqual(wisp_vm.vm_params("sparc32", 1, "/k", display="tcx", fb=True)["vga"], "tcx")
        sun4u = wisp_vm.vm_params("sparc64", 1, "/k", fb=True, ps2=False)
        self.assertEqual((sun4u["machine"], sun4u["bios"], sun4u["vga"]), ("sun4u", "openbios-sparc64", "std"))
        self.assertIn("-device virtio-keyboard-pci", sun4u["args"])  # firmware without the option
        virt = wisp_vm.vm_params("aarch64", 1, "/k", doom=True, disk="/d.sqfs")
        self.assertEqual((virt["arch"], virt["machine"], virt["scsihw"]), ("aarch64", "virt", "virtio-scsi-pci"))
        self.assertEqual(virt["scsi0"], "local:0,import-from=/d.sqfs,format=raw")
        self.assertIn("console=ttyAMA0", virt["args"])
        pc = wisp_vm.vm_params("x86_64", 1, "/k", doom=True, disk="/d", storage="tank", kvm=False)
        self.assertEqual((pc["vga"], pc["kvm"], pc["ide0"]), ("std", 0, "tank:0,import-from=/d,format=raw"))
        self.assertNotIn("-device", pc["args"])  # the pc's own PS/2 keyboard
        with self.assertRaisesRegex(wisp_vm.WispError, "display tcx"):
            wisp_vm.vm_params("x86_64", 1, "/k", display="tcx", fb=True)

    def test_sun4u_ps2_keyboard_and_mouse(self):
        for kw in ({"fb": True}, {"doom": True, "disk": "/d"}):
            with self.subTest(**kw):
                p = wisp_vm.vm_params("sparc64", 1, "/k", ps2=True, **kw)
                words = shlex.split(p["args"])
                self.assertEqual(words[:2], ["-kernel", "/k"])
                i = words.index("-prom-env")
                self.assertEqual(words[i + 1], "ps2-mouse?=true")
                self.assertNotIn("-device", words)  # no virtio keyboard or mouse
                self.assertFalse(any("virtio" in w for w in words))
                # qemu-server splits `args` like a shell (Text::ParseWords::shellwords): `?` stays quoted
                self.assertIn("'ps2-mouse?=true'", p["args"])
        # the shell VM has no framebuffer and so no keyboard, and only sun4u takes the option
        self.assertNotIn("-prom-env", wisp_vm.vm_params("sparc64", 1, "/k", ps2=True)["args"])
        for arch in ("x86_64", "sparc32", "aarch64"):
            with self.subTest(arch=arch):
                self.assertNotIn("-prom-env", wisp_vm.vm_params(arch, 1, "/k", fb=True, ps2=True, kvm=False)["args"])
        self.assertIn("-device virtio-keyboard-pci", wisp_vm.vm_params("aarch64", 1, "/k", fb=True, ps2=True)["args"])

    def test_ps2_follows_the_firmware(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = os.path.join(tmp, "old"), os.path.join(tmp, "new")
            with open(old, "wb") as f:
                f.write(b"\0OpenBIOS\0s\" false\" s\" auto-boot?\" bool-config\0")
            with open(new, "wb") as f:
                f.write(b"\0OpenBIOS\0kdmouse\0ps2-mouse?\0")
            self.assertTrue(wisp_vm.firmware_has_ps2(new))
            self.assertFalse(wisp_vm.firmware_has_ps2(old))
            self.assertFalse(wisp_vm.firmware_has_ps2(os.path.join(tmp, "missing")))
            for path, ps2 in ((new, True), (old, False)):
                with self.subTest(firmware=os.path.basename(path)),                         mock.patch.object(wisp_vm, "SPARC64_FIRMWARE", path):
                    args = wisp_vm.vm_params("sparc64", 1, "/k", fb=True)["args"]
                    self.assertEqual("-prom-env" in args, ps2)
                    self.assertEqual("virtio-keyboard-pci" in args, not ps2)
                    self.assertEqual(wisp_vm.ps2_input("sparc64", fb=True), ps2)
                    self.assertFalse(wisp_vm.ps2_input("sparc64", fb=False))
                    self.assertFalse(wisp_vm.ps2_input("aarch64", fb=True))

    def test_doom_command_line(self):
        p = wisp_vm.vm_params("sparc32", 9, "/var/lib/wsh-lab/wisp/vm-9/kernel", doom=True, disk="/d")
        words = shlex.split(p["args"])
        self.assertEqual(words[:3], ["-kernel", "/var/lib/wsh-lab/wisp/vm-9/kernel", "-append"])
        # the shell when the game ends (wisp_after=shell), not a power-off
        self.assertEqual(words[3], "console=ttyS0 panic=-1 quiet wisp=run wisp_after=shell wisp_data=/dev/sda "
                                   "wisp_run=/data/fbdoom-sparc32 -- @/data/freedoom1.rsp")
        self.assertEqual(p["name"], "wisp-sparc32-doom")
        line = wisp_vm.append_line("x86_64", wisp_vm.find_entry("freedoom2-sound", sound=True), fps=True)
        self.assertTrue(line.endswith("wisp_run=/data/fbdoom-x86_64 -- @/data/freedoom2-sound.rsp -fps"), line)
        p = wisp_vm.vm_params("aarch64", 1, "/k", doom=True, game="freedoom2", disk="/d")
        self.assertIn("@/data/freedoom2.rsp", p["args"])
        self.assertIn("Freedoom: Phase 2", p["description"])
        p = wisp_vm.vm_params("x86_64", 1, "/k", doom=True, game="freedoom2", sound=True, fps=True, disk="/d",
                              kvm=False)
        self.assertTrue(shlex.split(p["args"])[3].endswith("-- @/data/freedoom2-sound.rsp -fps"))

    def test_games_shell(self):
        for arch in wisp_vm.ARCHES:
            with self.subTest(arch=arch):
                p = wisp_vm.vm_params(arch, 1, "/k", games=True, disk="/d", kvm=False, ps2=False)
                line = shlex.split(p["args"])[3]
                self.assertTrue(line.endswith(" wisp=shell wisp_data=/dev/sda"), line)
                self.assertNotIn("wisp_run", line)
                self.assertNotEqual(p["vga"], "serial0")  # the framebuffer, with the VT shell on it
                self.assertEqual(p["name"], f"wisp-{arch.replace('_', '-')}-games")
                self.assertIn("games disk", p["description"])
                self.assertEqual(p[wisp_vm.MACHINES[arch]["disk"]], "local:0,import-from=/d,format=raw")

    def test_play(self):
        p = wisp_vm.vm_params("sparc32", 1, "/k", play="wshdemo", disk="/d")
        self.assertEqual(shlex.split(p["args"])[3], "console=ttyS0 panic=-1 quiet wisp=run wisp_after=shell "
                                                     "wisp_data=/dev/sda wisp_run=/data/wshdemo-sparc32 -- -nosound")
        self.assertEqual((p["vga"], p["name"]), ("cg3", "wisp-sparc32-wshdemo"))
        self.assertIn("play wshdemo", p["description"])
        # an entry without arguments has no `--`
        p = wisp_vm.vm_params("x86_64", 1, "/k", play="wshdemo-sound", sound=True, disk="/d", kvm=False)
        self.assertTrue(shlex.split(p["args"])[3].endswith("wisp_run=/data/wshdemo-x86_64"), p["args"])
        self.assertEqual(p["audio0"], "device=AC97,driver=none")
        p = wisp_vm.vm_params("x86_64", 1, "/k", play="freedoom2-demo", disk="/d", kvm=False)
        self.assertTrue(p["args"].endswith("-- @/data/freedoom2-demo.rsp'"), p["args"])
        self.assertEqual(p["name"], "wisp-x86-64-doom")

    def test_play_refusals(self):
        with self.assertRaisesRegex(wisp_vm.WispError, "not on the games disk"):
            wisp_vm.vm_params("x86_64", 1, "/k", play="doom2", kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "add --sound"):
            wisp_vm.vm_params("x86_64", 1, "/k", play="wshdemo-sound", kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "no wshdemo for this architecture"):
            wisp_vm.vm_params("x86_64", 1, "/k", play="wshdemo", wshdemo=False, kvm=False)
        # fbDOOM's entries don't need wshdemo
        wisp_vm.vm_params("x86_64", 1, "/k", play="freedoom1", wshdemo=False, kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "--fps is fbDOOM's"):
            wisp_vm.vm_params("x86_64", 1, "/k", play="wshdemo", fps=True, kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "--fps is fbDOOM's"):
            wisp_vm.vm_params("x86_64", 1, "/k", fb=True, fps=True, kvm=False)

    def test_start_entry(self):
        self.assertIsNone(wisp_vm.start_entry())
        self.assertEqual(wisp_vm.start_entry(doom=True), "freedoom1")
        self.assertEqual(wisp_vm.start_entry(doom=True, game="freedoom2", sound=True), "freedoom2-sound")
        self.assertEqual(wisp_vm.start_entry(play="wshdemo-check"), "wshdemo-check")

    def test_layout_is_gamesdisk_py(self):
        """wisp_vm uses e2e/wisp/gamesdisk.py in the repository, the copy next to it in the package."""
        here = os.path.dirname(os.path.abspath(wisp_vm.__file__))
        path = os.path.realpath(wisp_vm.gamesdisk.__file__)
        self.assertIn(path, {os.path.realpath(os.path.join(here, "gamesdisk.py")),
                             os.path.realpath(os.path.join(here, os.pardir, "wisp", "gamesdisk.py"))})
        self.assertIs(wisp_vm.GAMES, wisp_vm.gamesdisk.GAMES)
        self.assertEqual(wisp_vm.FREEDOOM_VERSION, wisp_vm.gamesdisk.FREEDOOM_VERSION)
        for arch in wisp_vm.ARCHES:
            self.assertEqual(wisp_vm.MACHINES[arch]["profile"]["machine"], wisp_vm.gamesdisk.MACHINES[arch])


    def test_without_gamesdisk_py(self):
        """lab.py imports wisp_vm in images that copy e2e/sparc only: the module loads, and only the games
        disk fails, with the reason."""
        import importlib.util
        import shutil
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copy(wisp_vm.__file__, os.path.join(tmp, "wisp_vm.py"))
        spec = importlib.util.spec_from_file_location("wisp_vm_alone", os.path.join(tmp, "wisp_vm.py"))
        alone = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(alone)
        self.assertEqual(alone.GAMES, {})
        with self.assertRaisesRegex(alone.WispError, "gamesdisk.py"):
            alone.gamesdisk.GAMES


class Sound(unittest.TestCase):
    def test_audio0_per_machine(self):
        pc = wisp_vm.vm_params("x86_64", 1, "/k", doom=True, disk="/d", sound=True, kvm=False)
        # without the D-Bus display the driver is none: noVNC has no sound, spice needs a SPICE display
        self.assertEqual(pc["audio0"], "device=AC97,driver=none")
        self.assertIn("@/data/freedoom1-sound.rsp", pc["args"])
        virt = wisp_vm.vm_params("aarch64", 1, "/k", fb=True, sound=True)
        self.assertEqual(virt["audio0"], "device=AC97,driver=none")
        # SS-5: its built-in CS4231
        ss5 = wisp_vm.vm_params("sparc32", 1, "/k", doom=True, disk="/d", sound=True)
        self.assertEqual(ss5["audio0"], "device=cs4231,driver=none")
        with self.assertRaisesRegex(wisp_vm.WispError, "spice needs a SPICE display"):
            wisp_vm.vm_params("x86_64", 1, "/k", fb=True, sound=True, audio_driver="spice", kvm=False)
        self.assertEqual(wisp_vm.vm_params("sparc32", 1, "/k", fb=True, sound=True, audio_driver="wav")["audio0"],
                         "device=cs4231,driver=wav")
        # qemu-server refuses audio0 on sun4u
        with self.assertRaisesRegex(wisp_vm.WispError, "no audio0 on sun4u"):
            wisp_vm.vm_params("sparc64", 1, "/k", doom=True, disk="/d", sound=True, ps2=False)

    def test_no_sound_by_default(self):
        for arch in wisp_vm.ARCHES:
            with self.subTest(arch=arch):
                p = wisp_vm.vm_params(arch, 1, "/k", doom=True, disk="/d", kvm=False, ps2=False)
                self.assertNotIn("audio0", p)
                self.assertNotIn("dbus-display-uids", p)
                self.assertNotIn("display=", p["vga"])
                self.assertIn("@/data/freedoom1.rsp", p["args"])
                self.assertNotIn("-sound.rsp", p["args"])

    def test_refusals(self):
        with self.assertRaisesRegex(wisp_vm.WispError, "need a framebuffer"):
            wisp_vm.vm_params("x86_64", 1, "/k", sound=True, kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "--audio-driver needs --sound"):
            wisp_vm.vm_params("x86_64", 1, "/k", fb=True, audio_driver="wav", kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "needs the D-Bus display"):
            wisp_vm.vm_params("x86_64", 1, "/k", fb=True, sound=True, audio_driver="dbus", kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "one of"):
            wisp_vm.audio_option("x86_64", driver="oss")


class DbusDisplay(unittest.TestCase):
    def test_vga_and_audio(self):
        p = wisp_vm.vm_params("x86_64", 1, "/k", doom=True, disk="/d", display="dbus", sound=True,
                              uids="200000", kvm=False)
        self.assertEqual(p["vga"], "std,display=dbus")
        self.assertEqual(p["audio0"], "device=AC97,driver=dbus")
        self.assertEqual(p["dbus-display-uids"], "200000")
        ss5 = wisp_vm.vm_params("sparc32", 1, "/k", fb=True, display="tcx,dbus", sound=True)
        self.assertEqual((ss5["vga"], ss5["audio0"]), ("tcx,display=dbus", "device=cs4231,driver=dbus"))
        self.assertEqual(wisp_vm.vm_params("sparc32", 1, "/k", fb=True, display="dbus")["vga"], "cg3,display=dbus")
        # sun4u: the D-Bus display without sound
        self.assertEqual(wisp_vm.vm_params("sparc64", 1, "/k", fb=True, display="dbus", ps2=False)["vga"],
                         "std,display=dbus")
        # another driver with the D-Bus display, when asked
        self.assertEqual(wisp_vm.vm_params("x86_64", 1, "/k", fb=True, display="dbus", sound=True,
                                           audio_driver="wav", kvm=False)["audio0"], "device=AC97,driver=wav")

    def test_uids(self):
        self.assertEqual(wisp_vm.parse_uids("100000, 200000;5"), "100000;200000;5")
        with self.assertRaisesRegex(wisp_vm.WispError, "not a uid"):
            wisp_vm.parse_uids("root")
        with self.assertRaisesRegex(wisp_vm.WispError, "needs the D-Bus display"):
            wisp_vm.vm_params("x86_64", 1, "/k", fb=True, uids="100000", kvm=False)
        with self.assertRaisesRegex(wisp_vm.WispError, "need a framebuffer"):
            wisp_vm.vm_params("x86_64", 1, "/k", display="dbus", kvm=False)

    def test_display_words(self):
        self.assertEqual(wisp_vm.parse_display("sparc32", None), ("cg3", False))
        self.assertEqual(wisp_vm.parse_display("sparc32", "dbus,tcx"), ("tcx", True))
        for bad in ("cg3,tcx", "dbus,dbus"):
            with self.subTest(display=bad), self.assertRaisesRegex(wisp_vm.WispError, "one model"):
                wisp_vm.parse_display("sparc32", bad)
        with self.assertRaisesRegex(wisp_vm.WispError, "display vga"):
            wisp_vm.parse_display("x86_64", "vga")


class Downloads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.release = os.path.join(self.tmp, "release")
        self.dir = os.path.join(self.tmp, "wisp")
        os.makedirs(self.release)

    def put(self, name, data):
        with open(os.path.join(self.release, name), "wb") as f:
            f.write(data)

    def test_fb_files_are_checked(self):
        self.put("kernel-fb-sparc32", b"kernel")
        self.put("fbdoom-sparc32", b"doom")
        self.put("SHA256SUMS", f"{digest(b'kernel')}  kernel-fb-sparc32\n{digest(b'doom')}  fbdoom-sparc32\n".encode())
        # a release from before wshdemo: none
        kernel, doom, demo = wisp_vm.fetch_fb(self.release, self.dir, "sparc32", doom=True)
        self.assertEqual(read(doom), b"doom")
        self.assertIsNone(demo)
        self.assertEqual(os.path.basename(kernel), "kernel-fb-sparc32")
        self.assertEqual(len(wisp_vm.fetch_fb(self.release, self.dir, "sparc32")), 1)
        self.put("wshdemo-sparc32", b"demo")
        with open(os.path.join(self.release, "SHA256SUMS"), "a") as f:
            f.write(f"{digest(b'demo')}  wshdemo-sparc32\n")
        self.assertEqual(read(wisp_vm.fetch_fb(self.release, self.dir, "sparc32", doom=True)[2]), b"demo")
        self.put("wshdemo-sparc32", b"changed")
        os.unlink(os.path.join(self.dir, "fb", "wshdemo-sparc32"))
        with self.assertRaisesRegex(wisp_vm.WispError, "wshdemo-sparc32: SHA-256 mismatch"):
            wisp_vm.fetch_fb(self.release, self.dir, "sparc32", doom=True)
        self.put("kernel-fb-sparc32", b"changed")
        os.unlink(kernel)
        with self.assertRaisesRegex(wisp_vm.WispError, "SHA-256 mismatch"):
            wisp_vm.fetch_fb(self.release, self.dir, "sparc32")
        self.assertFalse(os.path.exists(kernel))
        self.assertEqual([n for n in os.listdir(os.path.dirname(kernel)) if n.startswith(".")], [])
        with self.assertRaisesRegex(wisp_vm.WispError, "not in the wisp-fb"):
            wisp_vm.fetch_fb(self.release, self.dir, "aarch64")

    def test_kit_kernel(self):
        stage = os.path.join(self.tmp, "stage", "wisp-test-kit", "x86_64")
        os.makedirs(stage)
        with open(os.path.join(stage, "kernel"), "wb") as f:
            f.write(b"bzImage")
        kit = os.path.join(self.release, wisp_vm.KIT)
        with tarfile.open(kit, "w:xz") as tar:
            tar.add(os.path.join(self.tmp, "stage", "wisp-test-kit"), "wisp-test-kit")
        self.put(f"{wisp_vm.KIT}.sha256", f"{digest(read(kit))}  {wisp_vm.KIT}\n".encode())
        kernel = wisp_vm.fetch_kit(self.release, self.dir, "x86_64")
        self.assertEqual(read(kernel), b"bzImage")
        with self.assertRaises(KeyError):
            wisp_vm.fetch_kit(self.release, self.dir, "sparc32")

    def test_bad_sums(self):
        with self.assertRaisesRegex(wisp_vm.WispError, "not a sha256sum line"):
            wisp_vm.parse_sums("abc  file\n")

    def test_freedoom_zip_must_match_the_pin(self):
        archive = os.path.join(self.tmp, "freedoom-0.13.0.zip")
        with zipfile.ZipFile(archive, "w") as z:
            for name in ("freedoom1.wad", "freedoom2.wad", "COPYING.txt"):
                z.writestr(f"freedoom-0.13.0/{name}", name.encode())
        with self.assertRaisesRegex(wisp_vm.WispError, "SHA-256 mismatch"):
            wisp_vm.fetch_freedoom(self.dir, archive)
        with mock.patch.object(wisp_vm, "FREEDOOM_SHA", digest(read(archive))):
            paths = wisp_vm.fetch_freedoom(self.dir, archive)
        self.assertEqual(sorted(paths), ["COPYING.txt", "freedoom1.wad", "freedoom2.wad"])
        for name, path in paths.items():
            self.assertEqual(read(path), name.encode())
        with self.assertRaisesRegex(wisp_vm.WispError, "needs both WADs"):
            wisp_vm.fetch_freedoom(self.dir, os.path.join(self.tmp, "freedoom1.wad"))

    @unittest.skipUnless(os.path.exists(FETCH_PY), "needs the repository's e2e/wisp/doom/fetch.py")
    def test_freedoom_pin_matches_fetch_py(self):
        text = read(FETCH_PY, "r")
        self.assertIn(f'VERSION = "{wisp_vm.FREEDOOM_VERSION}"', text)
        self.assertIn(f'DATA_SHA = "{wisp_vm.FREEDOOM_SHA}"', text)


@unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"), "requires squashfs-tools")
class GamesDisk(unittest.TestCase):
    def build(self, tmp, name="work", wshdemo=False):
        freedoom = {}
        for n in ("fbdoom", "wshdemo", "freedoom1.wad", "freedoom2.wad", "COPYING.txt"):
            freedoom[n] = os.path.join(tmp, n)
            with open(freedoom[n], "wb") as f:
                f.write(n.encode())
        work = os.path.join(tmp, name)
        os.makedirs(work)
        demo = freedoom.pop("wshdemo")
        return wisp_vm.build_disk(work, "sparc32", freedoom.pop("fbdoom"), freedoom, demo if wshdemo else None)

    def unpack(self, tmp, disk):
        out = os.path.join(tmp, "x" + os.path.basename(os.path.dirname(disk)))
        subprocess.run(["unsquashfs", "-no-progress", "-d", out, disk], check=True, stdout=subprocess.DEVNULL)
        return out

    def test_with_wshdemo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.unpack(tmp, self.build(tmp, wshdemo=True))
            self.assertIn("wshdemo-sparc32", os.listdir(out))
            self.assertEqual(os.stat(os.path.join(out, "wshdemo-sparc32")).st_mode & 0o777, 0o755)
            names = [line.split("\t")[0] for line in read(os.path.join(out, "games.txt"), "r").splitlines()
                     if not line.startswith("#")]
            self.assertEqual(names[-3:], ["wshdemo", "wshdemo-sound", "wshdemo-check"])
            self.assertIn("wshdemo-sparc32 (SS-5)", read(os.path.join(out, "README.txt"), "r"))

    def test_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk = self.build(tmp)
            out = self.unpack(tmp, disk)
            self.assertEqual(sorted(os.listdir(out)),
                             sorted(["fbdoom-sparc32", "freedoom1.wad", "freedoom2.wad", "COPYING-freedoom.txt",
                                     "README.txt", "games.txt"] + list(wisp_vm.gamesdisk.response_files())))
            self.assertNotIn("wshdemo", read(os.path.join(out, "games.txt"), "r"))
            self.assertEqual(len(read(os.path.join(out, "games.txt"), "r").splitlines()), 7)
            self.assertEqual(os.stat(os.path.join(out, "fbdoom-sparc32")).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(os.path.join(out, "freedoom2.wad")).st_mode & 0o777, 0o644)
            self.assertEqual(read(os.path.join(out, "freedoom2.wad")), b"freedoom2.wad")
            self.assertEqual(read(os.path.join(out, "COPYING-freedoom.txt")), b"COPYING.txt")
            self.assertEqual(read(os.path.join(out, "freedoom2-sound.rsp"), "r").split()[2], "-nomusic")
            about = read(os.path.join(out, "README.txt"), "r")
            self.assertIn("made by wsh-lab wisp-vm", about)
            self.assertIn("wisp_run=/data/<program>-<arch>", about)
            self.assertIn("fbdoom-sparc32 (SS-5)", about)
            self.assertIn(f"{digest(b'freedoom1.wad')}  freedoom1.wad", about)
            self.assertIn("Freedoom: Phase 2: the same with sound effects (OSS)", about)

    def test_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = self.build(tmp, "a"), self.build(tmp, "b")
            self.assertEqual(read(first), read(second))


@unittest.skipUnless(shutil.which("mksquashfs"), "requires squashfs-tools")
class Create(unittest.TestCase):
    """create() against a local wisp-fb release and Freedoom zip, with qm and pvesh mocked."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.release = os.path.join(self.tmp, "release")
        os.makedirs(self.release)
        self.zip = os.path.join(self.tmp, "freedoom-0.13.0.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            for name in ("freedoom1.wad", "freedoom2.wad", "COPYING.txt"):
                z.writestr(f"freedoom-0.13.0/{name}", name.encode())

    def release_files(self, wshdemo):
        files = {"kernel-fb-x86_64": b"kernel", "fbdoom-x86_64": b"doom"}
        if wshdemo:
            files["wshdemo-x86_64"] = b"demo"
        for name, data in files.items():
            with open(os.path.join(self.release, name), "wb") as f:
                f.write(data)
        with open(os.path.join(self.release, "SHA256SUMS"), "w") as f:
            f.writelines(f"{digest(data)}  {name}\n" for name, data in files.items())

    def create(self, **kw):
        a = Refusals.args(self, dir=os.path.join(self.tmp, "wisp"), fb_from=self.release, wad=self.zip, **kw)
        calls = []

        def run(*cmd, check=True):
            if cmd[0] == "mksquashfs":
                return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
            calls.append(cmd)
            return ""
        with mock.patch.object(wisp_vm, "vm_exists", return_value=False), \
                mock.patch.object(wisp_vm, "node", return_value="pve1"), \
                mock.patch.object(wisp_vm, "run", side_effect=run), \
                mock.patch.object(wisp_vm, "FREEDOOM_SHA", digest(read(self.zip))), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            wisp_vm.create(a)
        create = next(c for c in calls if c[:2] == ("pvesh", "create"))
        options = dict(zip(create[3::2], create[4::2]))
        return options, out.getvalue()

    def test_play_wshdemo(self):
        self.release_files(wshdemo=True)
        options, out = self.create(play="wshdemo")
        self.assertIn("wisp_run=/data/wshdemo-x86_64 -- -nosound", options["--args"])
        self.assertIn("wisp_after=shell", options["--args"])
        self.assertTrue(options["--ide0"].startswith("local:0,import-from="))
        self.assertIn("wshdemo-x86_64, games.txt", out)
        self.assertIn("when it ends, wisp's shell", out)

    def test_games_without_wshdemo_in_the_release(self):
        self.release_files(wshdemo=False)
        options, out = self.create(games=True)
        self.assertTrue(options["--args"].endswith("wisp=shell wisp_data=/dev/sda'"), options["--args"])
        self.assertIn("has no wshdemo-x86_64 yet", out)
        # --play wshdemo is refused once the release is known to lack it, and the VM's directory goes
        with self.assertRaisesRegex(wisp_vm.WispError, "no wshdemo for this architecture"):
            self.create(play="wshdemo", vmid=901)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "wisp", "vm-901")))


class Refusals(unittest.TestCase):
    def args(self, **kw):
        a = argparse.Namespace(what="x86_64", arch="x86_64", vmid=900, tier="shell", doom=False, fps=False,
                               display=None, node=None, storage="local", name=None, start=False,
                               dir=tempfile.gettempdir(), kit_from="/nonexistent", fb_from="/nonexistent",
                               wad=None, game="freedoom1", sound=False, audio_driver=None,
                               dbus_display_uids=None, games=False, play=None)
        for k, v in kw.items():
            setattr(a, k, v)
        return a

    def test_existing_vmid(self):
        with mock.patch.object(wisp_vm, "vm_exists", return_value=True), \
                mock.patch.object(wisp_vm, "run") as run:
            with self.assertRaisesRegex(wisp_vm.WispError, "exists already"):
                wisp_vm.create(self.args())
            run.assert_not_called()

    def test_other_node(self):
        with mock.patch.object(wisp_vm, "vm_exists", return_value=False), \
                mock.patch.object(wisp_vm, "node", return_value="pve1"):
            with self.assertRaisesRegex(wisp_vm.WispError, "run wisp-vm on that node"):
                wisp_vm.create(self.args(node="pve2"))

    def test_options_checked_before_downloads(self):
        with mock.patch.object(wisp_vm, "vm_exists", return_value=False), \
                mock.patch.object(wisp_vm, "fetch_fb") as fetch_fb, \
                mock.patch.object(wisp_vm, "run") as run:
            with self.assertRaisesRegex(wisp_vm.WispError, "no audio0 on sun4u"):
                wisp_vm.create(self.args(what="sparc64", arch="sparc64", doom=True, sound=True))
            with self.assertRaisesRegex(wisp_vm.WispError, "needs the D-Bus display"):
                wisp_vm.create(self.args(doom=True, dbus_display_uids="100000"))
            fetch_fb.assert_not_called()
            run.assert_not_called()

    def test_doom_and_play(self):
        with mock.patch.object(wisp_vm, "vm_exists", return_value=False), \
                mock.patch.object(wisp_vm, "fetch_fb") as fetch_fb:
            with self.assertRaisesRegex(wisp_vm.WispError, "one of them"):
                wisp_vm.create(self.args(doom=True, play="wshdemo"))
            with self.assertRaisesRegex(wisp_vm.WispError, "not on the games disk"):
                wisp_vm.create(self.args(play="quake"))
            fetch_fb.assert_not_called()

    def test_actions_only_on_tagged_vms(self):
        conf = "name: something\ntags: production;web\n"
        with mock.patch.object(wisp_vm, "vm_exists", return_value=True), \
                mock.patch.object(wisp_vm, "run", return_value=conf) as run:
            with self.assertRaisesRegex(wisp_vm.WispError, "only acts on VMs it made"):
                wisp_vm.action(self.args(what="destroy"))
            self.assertEqual([c.args[0] for c in run.call_args_list], ["qm"])  # only `qm config`
        conf = f"name: wisp\ntags: {wisp_vm.TAG}\n"
        with mock.patch.object(wisp_vm, "vm_exists", return_value=True), \
                mock.patch.object(wisp_vm, "run", return_value=conf) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            wisp_vm.action(self.args(what="stop"))
            self.assertEqual(run.call_args_list[-1].args, ("qm", "stop", 900))

    def test_cli(self):
        p = argparse.ArgumentParser()
        sub = p.add_subparsers(dest="cmd")
        wisp_vm.add_commands(sub)
        a = p.parse_args(["wisp-vm", "sparc32", "--doom", "--vmid", "902", "--display", "tcx"])
        self.assertEqual((a.what, a.doom, a.vmid, a.display), ("sparc32", True, 902, "tcx"))
        self.assertEqual((a.game, a.sound, a.audio_driver, a.dbus_display_uids), ("freedoom1", False, None, None))
        a = p.parse_args(["wisp-vm", "x86_64", "--doom", "--game", "freedoom2", "--sound", "--display", "dbus",
                          "--dbus-display-uids", "100000", "--audio-driver", "dbus"])
        self.assertEqual((a.game, a.sound, a.display, a.dbus_display_uids, a.audio_driver),
                         ("freedoom2", True, "dbus", "100000", "dbus"))
        a = p.parse_args(["wisp-vm", "sparc32", "--games"])
        self.assertEqual((a.games, a.play, a.doom), (True, None, False))
        a = p.parse_args(["wisp-vm", "x86_64", "--play", "wshdemo-sound", "--sound", "--start"])
        self.assertEqual((a.play, a.sound, a.start), ("wshdemo-sound", True, True))
        for bad in (["--game", "doom2"], ["--audio-driver", "oss"]):
            with self.subTest(bad=bad), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                p.parse_args(["wisp-vm", "x86_64", "--doom"] + bad)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            p.parse_args(["wisp-vm", "mips"])
        self.assertTrue(re.search(r"wisp-vm", p.format_help()))


if __name__ == "__main__":
    unittest.main()
