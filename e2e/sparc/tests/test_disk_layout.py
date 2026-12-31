"""`lab.py install --layout`: the parsing and the checks (disk_layout.py, install.layout_choice), and what
the install scenarios type into the installers' layout menus, against menus that answer as recorded in the
lab (2026-12-29: Solaris 9 9/05 and 8 2/02, SS-20, 9G disk).

    python3 -m unittest discover -s e2e/sparc/tests
"""
import os
import re
import sys
import types
import unittest

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [HERE, os.path.join(HERE, "scenarios")]

import disk_layout  # noqa: E402
import install  # noqa: E402
import lab  # noqa: E402
import targets  # noqa: E402

SPEC = {"swap": 512, "min": {"/": 113, "/usr": 973, "/var": 36, "/opt": 15}}


def args(target, layout, **kw):
    return types.SimpleNamespace(**{"target": target, "layout": layout, "data_disk": None, "data_mount": None,
                                    "post_install": None, "disk_size": None, **kw})


class Parse(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(disk_layout.parse("/=4G, swap=1.5G,/var=300m,/export/home=rest"),
                         {"/": 4096, "swap": 1536, "/var": 300, "/export/home": None})
        self.assertEqual(disk_layout.parse("single"), {"/": None})

    def test_refused(self):
        for text, why in [("", "is not NAME=SIZE"), ("/", "is not NAME=SIZE"), ("/=4G,", "is not NAME=SIZE"),
                          ("/=", "is not NAME=SIZE"), ("/=4", "a size is like"), ("/=-4G", "a size is like"),
                          ("/=4T", "a size is like"), ("/=4G,/=5G", "given twice"), ("swap=1G", "/ is missing"),
                          ("/=4G,/data=1G", "/data: not a file system"), ("/=4G,/home=1G", "use /export/home"),
                          ("/=4G,var=1G", "var: not a file system"), ("/=rest,/var=rest", "only one entry"),
                          ("double", "is not NAME=SIZE")]:
            with self.subTest(text=text), self.assertRaisesRegex(disk_layout.LayoutError, re.escape(why)):
                disk_layout.parse(text)


class Plan(unittest.TestCase):
    def plan(self, text, disk=7594, **kw):
        return disk_layout.plan(text, {**SPEC, **kw}, disk)

    def test_plans(self):
        # / first, then swap, whatever the order given; the installer's own swap when none is given
        self.assertEqual(list(self.plan("/export/home=rest,swap=1G,/=4G").items()),
                         [("/", 4096), ("swap", 1024), ("/export/home", None)])
        # Solaris 8 has made swap by then
        self.assertEqual(list(self.plan("/=4G,/export/home=rest", swap_first=True)), ["swap", "/", "/export/home"])
        self.assertEqual(self.plan("single"), {"swap": 512, "/": None})
        self.assertEqual(self.plan("/=2G"), {"swap": 512, "/": 2048})  # the rest of the disk stays unused

    def test_minimum_of_root_depends_on_the_others(self):
        self.assertEqual(self.plan("/=1137M")["/"], 1137)
        with self.assertRaisesRegex(disk_layout.LayoutError, "/ would get 1100 MB; it needs 1137 MB"):
            self.plan("/=1100M")
        self.assertEqual(self.plan("/=1101M,/var=1G")["/"], 1101)
        self.assertEqual(self.plan("/=164M,/usr=1G")["/"], 164)
        with self.assertRaisesRegex(disk_layout.LayoutError, "/usr would get 500 MB; it needs 973 MB"):
            self.plan("/=1G,/usr=500M")

    def test_against_the_disk(self):
        with self.assertRaisesRegex(disk_layout.LayoutError, "add up to 8704 MB with swap, the disk has 7594 MB"):
            self.plan("/=8G")
        with self.assertRaisesRegex(disk_layout.LayoutError, r"/ would get 426 MB \(the rest of 7594 MB\)"):
            self.plan("/=rest,/export/home=6.5G")
        with self.assertRaisesRegex(disk_layout.LayoutError, "swap would get 10 MB"):
            self.plan("/=4G,swap=10M")
        for text in ("/=2G,swap=3G", "/=2G,swap=rest"):
            with self.assertRaisesRegex(disk_layout.LayoutError, "uses only the first 2048 MB of a swap slice"):
                self.plan(text, swap_max=2048)
        for name, limit in (("sol7-sun4u", 2048), ("sol8-ss5", 2048), ("sol9-ss20", 2048), ("sol8-sun4u", None),
                            ("sol10-sun4u", None)):
            self.assertEqual(targets.TARGETS[name]["layout"].get("swap_max"), limit, name)
        with self.assertRaisesRegex(disk_layout.LayoutError, "swap can't be `rest` here"):
            self.plan("/=2G,swap=rest", swap_first=True)

    def test_end_of_root(self):
        """sun4m: 4 GB from the start of the disk, with swap when that comes first; the refusal has a layout
        that is taken."""
        for text, first, end in [("/=5G,swap=1G", False, 5120), ("single", False, 7082), ("/=4G", True, 4608),
                                 ("/=2.5G,swap=2G,/export/home=rest", True, 4608), ("single", True, 7594)]:
            with self.subTest(text=text, swap_first=first):
                limit = {"root_end": 4096, "swap_first": first}
                with self.assertRaisesRegex(disk_layout.LayoutError, f"/ would end {end} MB into the disk") as e:
                    self.plan(text, **limit)
                self.assertEqual(self.plan(str(e.exception).split('"')[-2], **limit)["/export/home"], None)
        self.plan("/=4G,swap=1G,/export/home=rest", root_end=4096)
        self.plan("/=3584M,/export/home=rest", root_end=4096, swap_first=True)

    def test_slices(self):
        self.assertEqual(disk_layout.slices(["swap", "/", "/var", "/opt", "/usr", "/export/home"]),
                         {"/": 0, "swap": 1, "/usr": 6, "/export/home": 7, "/var": 3, "/opt": 4})
        self.assertEqual(disk_layout.slices(["swap", "/", "/var", "/opt", "/usr/local", "/export", "/usr"])["/export"], 7)
        with self.assertRaisesRegex(disk_layout.LayoutError, "6 file systems at most"):
            disk_layout.slices(disk_layout.MOUNTS)

    def test_the_scenarios_variable(self):
        layout = self.plan("/=4G,/export/home=rest")
        self.assertEqual(disk_layout.dumps(layout), "/=4096 swap=512 /export/home=rest")
        self.assertEqual(disk_layout.loads(disk_layout.dumps(layout)), layout)
        self.assertEqual(disk_layout.loads(""), {})

    def test_cylinders(self):
        got = disk_layout.cylinders({"swap": 512, "/": 4096, "/export/home": None}, 7595, 16202)
        self.assertEqual(got, {"swap": (0, 1093), "/": (1093, 8737), "/export/home": (9830, 6372)})
        # / to the last MB sun4m's installer takes: it must end at cylinder 8739 (seen there, 2026-12-30)
        got = disk_layout.cylinders({"swap": 512, "/": 3584, "/export/home": None}, 7594, 16202, {"swap": 1093})
        self.assertEqual(got, {"swap": (0, 1093), "/": (1093, 7646), "/export/home": (8739, 7463)})
        got = disk_layout.cylinders({"/": 4096, "swap": None}, 7594, 16202)
        self.assertEqual(got, {"/": (0, 8739), "swap": (8739, 7463)})
        # the rest in front: what follows it ends at the end of the disk
        got = disk_layout.cylinders({"/": None, "swap": 512}, 7594, 16202)
        self.assertEqual(got, {"/": (0, 15109), "swap": (15109, 1093)})
        # filled to the last MB: never past the end of the disk
        got = disk_layout.cylinders({"swap": 511, "/": 1025, "/export/home": 6059}, 7595, 16202)
        self.assertEqual(sum(size for _, size in got.values()), 16202)


class Choice(unittest.TestCase):
    """install.layout_choice(): which targets take --layout, against their own disk."""

    def choice(self, target, layout, **kw):
        t = targets.TARGETS[target]
        return install.layout_choice(t, args(target, layout, **kw), install.disk_choice(t, None))

    def test_without_the_option(self):
        self.assertIsNone(self.choice("sol251-ss5", None))
        self.assertIsNone(self.choice("sol9-ss5", None))

    def test_targets(self):
        with self.assertRaises(SystemExit) as e:
            self.choice("netbsd111-ultra2", "single")
        for name in ("sol8-ss5", "sol8-sun4u", "sol9-ss20", "sol9-sun4u"):
            self.assertIn(name, str(e.exception))
        for name in ("sol8-sun4u", "sol9-sun4u"):
            self.assertEqual(self.choice(name, "single")["/"], None)
        for name in ("sol8-ss5", "sol9-ss20"):
            with self.assertRaisesRegex(SystemExit, "within the first 4096 MB"):
                self.choice(name, "single")

    def test_every_supported_target_fits_its_minimum(self):
        for name, t in targets.TARGETS.items():
            if t.get("layout"):
                with self.subTest(target=name):
                    small = sum(t["layout"]["min"].values())
                    self.assertEqual(self.choice(name, f"/={small}M")["/"], small)
                    with self.assertRaisesRegex(SystemExit, "it needs"):
                        self.choice(name, f"/={small - 1}M")

    def test_data_disk_on_the_same_mount_point(self):
        with self.assertRaisesRegex(SystemExit, "/usr/local is where --data-disk is mounted"):
            self.choice("sol9-ss5", "/=4G,/usr/local=rest", data_disk=2, data_mount="/usr/local")

    def test_export_refuses_it(self):
        self.assertEqual(install.EXPORT_REFUSED["layout"], "--layout")

    def test_disk_size(self):
        self.assertEqual(install.disk_mib(targets.TARGETS["sol9-ss5"]["disk"]), 7594)
        self.assertEqual(install.disk_mib(targets.TARGETS["sol9-sun4u"]["disk"]), 8190)

    def test_check_boot(self):
        job = types.SimpleNamespace(target=targets.TARGETS["sol9-sun4u"], layout={"swap": 512, "/": 4096, "/var": None})
        more = install.layout_checks(job)
        commands, expect = more["MORE_COMMANDS"].split("\n"), more["MORE_EXPECT"].split("\n")
        self.assertEqual(len(commands), len(expect))
        for out in ("swap: /dev/dsk/c0t0d0s1   136,1      8 1048304 1048304", "slice: /dev/dsk/c0t0d0s0    4129290  700000 3387998    18%    /",
                    "slice: /dev/dsk/c0t0d0s3    300000  7000 280000    3%    /var"):
            self.assertEqual(sum(bool(re.search(rx, out, re.M)) for rx in expect), 1, out)


class WebStartMenu:
    """The layout menu of Web Start's command line mode over the methods of a Machine the scenario uses:
    it answers as Solaris 9 9/05 did on the 9G disk (16202 cylinders of 480 KB)."""

    TOTAL, CYL, NEED = 16202, 0.46875, {"/": 113, "/usr": 973, "/var": 36, "/opt": 15}
    MENU = ("\nFile System operations:\n\n1. Print the current partition table\n2. Modify a disk's partition table\n"
            "3. Return to beginning\n4. Done\n\n   Select the number corresponding to a file system operation, 'Return to\n"
            "   beginning' to change selections, or 'Done' to proceed with the install [4]:")

    def __init__(self, disk="c0t3d0"):
        self.disk, self.text, self.unit, self.state, self.typed = disk, self.MENU, 0, self.menu, []
        self.rows = {0: ("/", 1092, 2423), 1: ("swap", 0, 1092), 7: ("/export/home", 3515, 12687)}

    # --- the Machine
    def quiet(self, *_):
        pass

    def snap(self, title):
        pass

    def screen_text(self):
        return "\n".join(self.text.split("\n")[-24:])

    def serial_cursor(self):
        return len(self.text) + 1000 * len(self.typed)

    def send(self, text):
        self.typed.append(text.rstrip("\r"))
        self.text += " " + text.rstrip("\r") + "\n"
        out = self.state(text.rstrip("\r"))
        self.text += out

    # --- the installer
    @classmethod
    def mib(cls, cyl):
        return round(cyl * cls.CYL)

    def need(self, name):
        names = [n for n, _, _ in self.rows.values()]
        mib = self.NEED.get(name, 0)
        if name == "/":
            mib += sum(x for n, x in self.NEED.items() if n != "/" and n not in names)
        return mib if name != "swap" else 10

    def menu(self, key):
        if key == "2":
            self.state = self.disks
            return self.disk_list()
        assert key == ""
        return "\nThe following items will be installed:\n" + self.summary()

    def disk_list(self):
        return (f"\nAvailable disks:\n\n1.  {self.disk}\n"
                + "".join(f"{n:13} {self.mib(c)} MB  {c} Cyls\n" for _, (n, _, c) in sorted(self.rows.items()))
                + "\n2. Done\n\n   Select a disk to modify, or Done to return to the previous menu [2]:")

    def disks(self, key):
        if key == "1":
            self.state = self.units
            return "\n 1) MB\n 2) Cyls\n\n   Configure using Megabytes or Cylinders  [1]:"
        self.state = self.menu
        return self.MENU

    def units(self, key):
        self.unit, self.state = int(key), self.table
        return self.show()

    def show(self):
        used = sum(c for _, _, c in self.rows.values())
        if self.unit == 1:
            out = (f"\n Disk Name      {self.disk}\n TotalSpace     {self.mib(self.TOTAL)}\n Used Space     {self.mib(used)}\n"
                   " Free Space     0\n Round Error    -1\n\n #   Slice Name    Size     Minimum Size\n")
        else:
            out = (f"\n Disk Name       {self.disk}\n TotalSpaceCyl   {self.TOTAL}\n Used Space Cyl  {used}\n"
                   f" Free Space Cyl  {self.TOTAL - used}\n\n #   Slice Name    Start Cyl  Size Cyl    Minimum Size Cyl\n")
        for i in (0, 1, 3, 4, 5, 6, 7):
            if i not in self.rows:
                out += f" {i}.  Unused\n"
                continue
            name, start, size = self.rows[i]
            need = self.need(name)
            out += (f" {i}.  {name:13} {self.mib(size)} MB  {need} MB\n" if self.unit == 1 else
                    f" {i}.  {name:13} {start} Cyl   {size} Cyls  {int(need / self.CYL)} Cyls\n")
        return out + "\n 8.  Done\n\n   Select a slice to modify, or Done to return to the previous menu [8]:"

    def table(self, key):
        if key == "8":
            self.state = self.disks
            return self.disk_list()
        self.slice, self.state = int(key), self.name
        return "   Enter new slice name:"

    def name(self, key):
        if not key:
            self.rows.pop(self.slice, None)
            self.state = self.table
            return self.show()
        assert self.unit == 2, "by MB the installer places the slice itself"
        self.new, self.state = key, self.start
        return "   Enter new start cylinder  [0]:"

    def start(self, key):
        self.at, self.state = int(key), self.size
        return "   Enter new slice size (in Cyls)  [21]:"

    def size(self, key):
        self.rows[self.slice] = (self.new, self.at, int(key))
        self.state = self.table
        return self.show()

    def summary(self):
        return (" Root Device:                    " + self.disk + "\n File Systems:\n"
                + "".join(f"                                 {self.disk}s{i} {n} {self.mib(c)} MB\n"
                          for i, (n, _, c) in sorted(self.rows.items()))
                + "\n   Enter 'y' to accept these values and start the installation, or 'n' to\n"
                  "   return to the beginning and make changes (y/n):")


class WebStartLayout(unittest.TestCase):
    """solaris-webstart-serial.py's answers to the layout menu."""

    @classmethod
    def setUpClass(cls):
        cls.sc = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris-webstart-serial.py"))

    def install(self, layout, menu):
        """Answer prompts from the layout menu to the summary; the answer to the summary."""
        sc, v = self.sc, {**self.sc.DEFAULTS, "LAYOUT": layout, "DISK": menu.disk, "PROMPT_TIMEOUT": "1"}
        inst = sc.Installer(menu, v)
        for _ in range(3):
            screen = menu.screen_text()
            for rx, reply, _ in sc.prompts(inst, v):
                if re.search(rx, sc.tail(screen)):
                    break
            else:
                self.fail(f"unknown prompt:\n{screen}")
            reply = reply(screen) if callable(reply) else reply
            if "start the installation" in sc.tail(menu.screen_text()):
                return reply
            menu.send(reply + "\r")
        self.fail("no summary")

    def test_without_a_layout_only_done(self):
        menu = WebStartMenu()
        self.assertEqual(self.install("", menu), "y")
        self.assertEqual(menu.typed, [""])  # the answer as it has always been: the menu's default, Done
        self.assertEqual(menu.rows[0], ("/", 1092, 2423))

    def test_a_layout_on_a_large_disk(self):
        """100G on the Ultra 2: 25598 cylinders of 4 MB, so a size in the summary can be 4 MB off."""
        class Large(WebStartMenu):
            TOTAL, CYL = 25598, 4

        menu = Large("c0t0d0")
        menu.rows = {0: ("/", 128, 284), 1: ("swap", 0, 128), 7: ("/export/home", 412, 25186)}
        self.assertEqual(self.install("/=rest swap=2048", menu), "y")
        self.assertEqual(menu.rows, {0: ("/", 0, 25086), 1: ("swap", 25086, 512)})
        menu = Large("c0t0d0")
        self.assertEqual(self.install("/=5001 swap=1022 /var=301 /export/home=rest", menu), "y")
        self.assertEqual(menu.rows[1], ("swap", 1251, 255))  # 1020 MB
        self.assertEqual(menu.rows[3], ("/var", 1506, 75))

    def test_a_layout(self):
        menu = WebStartMenu("c0t0d0")
        self.assertEqual(self.install("swap=1024 /=4096 /var=300 /export/home=rest", menu), "y")
        self.assertEqual(menu.rows, {1: ("swap", 0, 2185), 0: ("/", 2185, 8738), 3: ("/var", 10923, 640),
                                     7: ("/export/home", 11563, 4639)})

    def test_single(self):
        menu = WebStartMenu()
        self.assertEqual(self.install("swap=512 /=rest", menu), "y")
        self.assertEqual(menu.rows, {1: ("swap", 0, 1093), 0: ("/", 1093, 15109)})  # /export/home is gone

    def test_the_summary(self):
        inst = self.sc.Installer(WebStartMenu(), {**self.sc.DEFAULTS, "LAYOUT": "/=4096 swap=512"})
        with self.assertRaisesRegex(RuntimeError, "the summary isn't the layout"):
            inst.confirm(" File Systems:\n    c0t3d0s0 / 1136 MB\n    c0t3d0s1 swap 512 MB\n  (y/n):")
        # Solaris 8 2/02 lists the release, the group and the locales only
        self.assertEqual(inst.confirm(" Solaris Software Group:         Entire Group\n  (y/n):"), "y")

    def test_a_failed_installation(self):
        """pfinstall's refusal leaves a root shell and no message: the run fails with the log's."""
        menu = WebStartMenu()
        menu.text = ("\nInstalling...\nInstalling Solaris software group\n|-1%-----50%-----100%|\n# ")
        menu.state = lambda key: "\nERROR: cylinder range (1093-16202) for filesystem / exceeds allowable cylinder\n# "
        v = {**self.sc.DEFAULTS, "LAYOUT": ""}
        inst = self.sc.Installer(menu, v)
        screen = self.sc.wait_prompt(menu, 0, 1)
        reply = next(reply for rx, reply, _ in self.sc.prompts(inst, v) if re.search(rx, self.sc.tail(screen)))
        with self.assertRaisesRegex(RuntimeError, "the installation failed:[^$]*exceeds allowable cylinder"):
            reply(screen)
        self.assertEqual(menu.typed, ["grep ERROR /tmp/install_log"])

    def test_solaris_8_keeps_the_mini_roots_swap_slice(self):
        """Its installer runs from the swap slice and doesn't let it be changed: it isn't touched, and /
        starts where it really ends."""
        menu = WebStartMenu()
        menu.rows[1] = ("swap", 0, 2184)  # one cylinder less than the rounding here gives for 1024 MB
        v = {**self.sc.DEFAULTS, "LAYOUT": "swap=1024 /=rest", "DISK": menu.disk}
        inst = self.sc.Installer(menu, v)
        inst.mini_root = True
        self.assertEqual(inst.set_layout(menu.screen_text()), "")
        self.assertEqual(menu.rows, {1: ("swap", 0, 2184), 0: ("/", 2184, 14018)})
        self.assertNotIn("swap", menu.typed)

    def test_solaris_8_swap_size(self):
        """The mini-root's question takes LAYOUT's swap size, and nothing (512 MB) without LAYOUT."""
        def answers(layout, low=352):
            typed = []
            m = types.SimpleNamespace(
                metrics={}, quiet=lambda *a: None, snap=lambda t: None, serial_cursor=lambda: 0, send=typed.append,
                expect=lambda rx, t: re.search(".*", f"Enter a swap slice size between {low}MB and 7593MB, default = 512MB [?]"),
                expect_any=lambda rx, t: 0)
            self.sc.mini_root(m, {**self.sc.DEFAULTS, "LAYOUT": layout})
            return typed[:4]
        self.assertEqual(answers(""), ["y\r", "\r", "y\r", "y\r"])
        self.assertEqual(answers("swap=2500 /=rest"), ["y\r", "2500\r", "y\r", "y\r"])
        with self.assertRaisesRegex(RuntimeError, "swap 400 MB: the installer takes 512-7593 MB"):
            answers("swap=400 /=rest", low=512)

    def test_too_small_for_the_installer(self):
        with self.assertRaisesRegex(RuntimeError, r"too small for this install: /usr \(1067 of 2075 cylinders\)"):
            self.install("swap=512 /=1024 /usr=500", WebStartMenu())

    def test_errors_at_done_are_not_passed_over(self):
        """The installer's errors end in the same "<Press ENTER to continue>" as its information."""
        sc = self.sc
        inst = sc.Installer(None, {"SWAPS": "", "LAYOUT": "swap=512 /=rest"})
        for error in ("Please modify file system sizes so that the allocated disk space does not\n"
                      "exceed the disk's capacity.",
                      "The /usr file system must be at least 973 MB. Please enter a larger value.",
                      "There are overlapping cylinders. Please check your disk(s) for overlapping\ncylinders."):
            screen = f"The following errors were detected in your disk layout:\n\n{error}\n   <Press ENTER to continue>"
            reply = next(r for rx, r, _ in sc.prompts(inst, sc.DEFAULTS) if re.search(rx, sc.tail(screen)))
            with self.assertRaisesRegex(RuntimeError, "refuses the layout"):
                reply(screen)

    def test_the_summary_is_compared(self):
        menu = WebStartMenu()
        inst = self.sc.Installer(menu, {**self.sc.DEFAULTS, "LAYOUT": "swap=512 /=4096"})
        with self.assertRaisesRegex(RuntimeError, "the summary isn't the layout swap 512 MB, / 4096 MB"):
            inst.confirm(menu.summary())
        # the automatic layout is not compared with anything
        self.assertEqual(self.sc.Installer(menu, self.sc.DEFAULTS).confirm(menu.summary()), "y")



class CustomizeDisk:
    """The Solaris 10 text installer's "File System and Disk Layout" and "Customize Disk" screens over the
    methods of a Machine the scenario uses, as they answered on sun4u (2026-12-30, a 16 GiB disk): Tab goes
    through the mount points and sizes, what is typed replaces a field, a field is taken over on leaving it."""

    def __init__(self, capacity=16382):
        self.capacity, self.at, self.fresh, self.screen, self.error = capacity, 0, True, "summary", None
        self.rows = [["/", "6843"], ["swap", "1024"], ["overlap", str(capacity)], ["", "0"], ["", "0"], ["", "0"],
                     ["", "0"], ["/export/home", "8515"]]

    def snap(self, title):
        pass

    def quiet(self, *_):
        pass

    def expect(self, rx, timeout=0, screen=False):
        found = re.search(rx, self.screen_text(), re.M)
        assert found, f"no {rx!r} on:\n{self.screen_text()}"
        return found

    def free(self):
        return self.capacity - sum(int(size) for name, size in self.rows if name != "overlap")

    def screen_text(self):
        if self.error:
            return f"─ Disk Editing Error ────\n\n  {self.error}\n"
        if self.screen == "summary":
            rows = [(name, i, size) for i, (name, size) in enumerate(self.rows) if name]
            return ("─ File System and Disk Layout ────\n\n      File sys/Mnt point Disk/Slice                Size\n"
                    + "".join(f"      {n:18} c0t0d0s{i} {size:>40}    MB\n" for n, i, size in rows))
        return ("─ Customize Disk: c0t0d0 ─────\n  Slice  Mount Point                 Size (MB)\n"
                + "".join(f"     {i}   {n:28} {size:>11}\n" for i, (n, size) in enumerate(self.rows))
                + f"                         Capacity:       {self.capacity} MB\n"
                  f"                             Free:       {self.free():5} MB\n")

    def send(self, text):
        row, col = divmod(self.at, 2)
        self.rows[row][col] = text if self.fresh else self.rows[row][col] + text
        self.fresh = False

    def key(self, *names):
        for name in names:
            row, col = divmod(self.at, 2)
            if name == "f4":
                self.screen, self.at, self.fresh = "table", 0, True
            elif name == "f2":
                self.screen = "summary"
            elif name == "backspace":
                self.rows[row][col], self.fresh = self.rows[row][col][:-1], False
            elif name == "tab":
                value = self.rows[row][col]
                if col == 0 and not re.fullmatch(r"(/[\w/.-]*|swap|overlap)?", value):
                    self.error = f"The mount point name you entered ({value}) is invalid."
                elif col == 1 and self.free() < 0:
                    self.error = "The size is more than the free space."
                self.at, self.fresh = (self.at + 1) % 16, True


class TextInstallerLayout(unittest.TestCase):
    """The answers to the text installer's layout screens: Solaris 10's, and the same ones of 2.6 and 7."""

    @classmethod
    def setUpClass(cls):
        cls.sc = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris10-install-sparc64.py"))

    def rows(self, layout, m=None):
        m = m or CustomizeDisk()
        self.sc.customize_disk(m, {"LAYOUT": layout})
        self.assertEqual((m.screen, m.error), ("summary", None))
        return {i: (name, int(size)) for i, (name, size) in enumerate(m.rows) if name and name != "overlap"}

    def test_without_a_layout_nothing_is_typed(self):
        m = CustomizeDisk()
        self.assertEqual(self.rows("", m), {0: ("/", 6843), 1: ("swap", 1024), 7: ("/export/home", 8515)})
        self.assertEqual((m.at, m.fresh), (0, True))

    def test_layouts(self):
        self.assertEqual(self.rows("swap=2000 /=8000 /var=600 /export/home=rest"),
                         {0: ("/", 8000), 1: ("swap", 2000), 3: ("/var", 600), 7: ("/export/home", 5782)})
        # /export/home of the automatic layout goes away, / grows over it
        self.assertEqual(self.rows("swap=1024 /=rest"), {0: ("/", 15358), 1: ("swap", 1024)})
        self.assertEqual(self.rows("swap=512 /=7000"), {0: ("/", 7000), 1: ("swap", 512)})

    def test_the_summary_is_left_alone_the_second_time(self):
        m = CustomizeDisk()
        self.rows("swap=1024 /=rest", m)
        m.key = lambda *names: self.fail(f"typed {names}")
        self.sc.customize_disk(m, {"LAYOUT": "swap=1024 /=rest"})

    def test_a_refusal_fails_the_run(self):
        m = CustomizeDisk(capacity=9000)
        m.rows[7][1] = "1133"
        with self.assertRaisesRegex(AssertionError, "isn't the layout"):
            self.rows("swap=1024 /=9000", m)

    def test_from_the_automatic_layout(self):
        """The summary is waited for, not left to the loop over the screens: its F2 on "Please wait ..." went
        past the summary once."""
        old = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris-install-serial.py"))
        title = "Automatically Layout File Systems"
        for action in (next(a for rx, a in self.sc.SCREENS if re.search(rx, title)),
                       next(a for rx, a in old.SCREENS if re.search(rx, f"─ {title} ────", re.M))):
            m = CustomizeDisk()
            action(m, {"LAYOUT": "swap=1024 /=rest"})
            self.assertEqual((m.screen, m.rows[0], m.rows[7]), ("summary", ["/", "15358"], ["", "0"]))
            m.key = lambda *names: self.fail(f"typed {names}")
            action(m, {"LAYOUT": ""})
        self.assertFalse([a for rx, a in self.sc.SCREENS if re.search(rx, title + "?")])

    def test_the_profile(self):
        """As recorded on sol10-sun4v-ldom, where the layout had been skipped."""
        old = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris-install-serial.py"))
        m = types.SimpleNamespace(screen_text=lambda: (
            "─ Profile ────\n\n        File System and Disk Layout: /                   c0d0s0 6876 MB\n"
            "                                     swap                c0d0s1 1044 MB\n"
            "                                     /export/home        c0d0s7 8388 MB\n"))
        for action in (next(a for rx, a in self.sc.SCREENS if re.search(rx, "Profile")),
                       next(a for rx, a in old.SCREENS if re.search(rx, m.screen_text(), re.M))):
            action(m, {"LAYOUT": ""})
            action(m, {"LAYOUT": "swap=1024 /=6850 /export/home=rest"})
            with self.assertRaisesRegex(AssertionError, "the profile isn't the layout"):
                action(m, {"LAYOUT": "swap=1024 /=8192 /var=1024 /export/home=rest"})

    def test_warnings(self):
        """Solaris 10 looks a screen up by its title, 2.6 and 7 by the whole screen."""
        old = lab.load_scenario(os.path.join(HERE, "scenarios", "solaris-install-serial.py"))
        small = "─ Warning ────\n\n  Review your file systems. ... If your file systems are\n  below the Minimum, there might"
        error = "─ Disk Editing Error ────\n\n  The mount point name you entered (0) is invalid."
        unused = "─ Warning ────\n\n  Warnings can be ignored ...\n\n        WARNING: Unused disk space (c0t3d0)"
        for screen, refused in [(small, True), (error, True), (unused, False)]:
            m = types.SimpleNamespace(screen_text=lambda: screen)
            title = screen.split("─")[1].strip()
            for action in (next(a for rx, a in self.sc.SCREENS if re.search(rx, title)),
                           next(a for rx, a in old.SCREENS if re.search(rx, screen, re.M))):
                action(m, {"LAYOUT": ""})  # as before without LAYOUT: F2
                if refused:
                    with self.assertRaisesRegex(AssertionError, "refuses the layout"):
                        action(m, {"LAYOUT": "swap=1024 /=rest"})
                else:
                    action(m, {"LAYOUT": "swap=1024 /=8192"})
        self.assertIs(next(a for rx, a in old.SCREENS if re.search(rx, CustomizeDisk().screen_text(), re.M)).__name__,
                      "customize_disk")

    def test_targets(self):
        t = targets.TARGETS["sol10-sun4v-ldom"]
        layout = install.layout_choice(t, args("sol10-sun4v-ldom", "/=8G,/export/home=rest"), install.disk_choice(t, None))
        self.assertEqual(layout, {"swap": 1024, "/": 8192, "/export/home": None})
        with self.assertRaisesRegex(SystemExit, "the disk has 16308 MB"):
            install.layout_choice(t, args("sol10-sun4v-ldom", "/=16G"), install.disk_choice(t, None))


if __name__ == "__main__":
    unittest.main()
