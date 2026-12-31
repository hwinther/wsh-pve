# SPDX-License-Identifier: GPL-3.0-only
"""scenarios/_sparc32.py: a Sun PROM's way to `ok` (sun_prom_ok, prom_boot) on a scripted serial console
(no QEMU): the network boot that fails by itself (QEMU's lance fails the PROM's loopback test), the one
that waits for RARP forever (a lance that passes it) and is stopped with Stop-A, and the keyboard taken
from the banner line, not from the SS-20 POST's early warning.

    cd e2e/sparc && python3 -m unittest -v tests/test_sun_prom.py
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402

sys.modules.setdefault("lab", lab)

import _sparc32  # noqa: E402

SS5_POST = "Power-ON Reset\n\nSPARCstation 5, Keyboard Present\nROM Rev. 2.15, 256 MB memory installed\n"
SS20_POST = ("Power-ON Reset\nNo Keyboard Detected\nCPU module 0 ok\n\n"
             "SPARCstation 20 MP (1 X 390Z50), Keyboard Present\nROM Rev. 2.25, 256 MB memory installed\n")
SS20_POST_NO_KBD = ("Power-ON Reset\nNo Keyboard Detected\n\n"
                    "SPARCstation 20 MP (1 X 390Z50), No Keyboard\nROM Rev. 2.25, 256 MB memory installed\n")
NET_BOOT = ("Incorrect configuration checksum; \nSetting diag-switch? to true.\n"
            "Boot device: /iommu/sbus/ledma@5,8400010/le@5,8c00000   File and args: \n")
LOOPBACK_FAIL = ("Internal loopback test -- Wrong packet length; expected 36, observed 64\n"
                 "Can't open boot device\n\nok ")
RARP = "Timeout waiting for ARP/RARP packet\n"
OK_AFTER_STOP = "\nType  'go' to resume\nok "


class PromConsole:
    """What prom_boot uses of lab.Machine over scripted console output: expect/expect_any consume `text`
    like Machine.expect and raise lab.Timeout at once when the pattern isn't there; Stop-A (fb_key stop
    a) appends `on_stop` (the PROM's answer), typing (fb_type) appends `on_type`."""

    def __init__(self, text, on_stop="", on_type="ok "):
        self.text, self.pos = text, 0
        self.on_stop, self.on_type = on_stop, on_type
        self.sent, self.keys, self.typed, self.snaps = [], [], [], []
        self.metrics = {}

    def expect(self, pattern, timeout=300, screen=False):
        m = re.compile(pattern, re.M).search(self.text, self.pos)
        if not m:
            raise lab.Timeout(f"no {pattern!r} in {self.text[self.pos:]!r}")
        self.pos = m.end()
        return m

    def expect_any(self, patterns, timeout=300, screen=False):
        alt = "|".join(f"(?P<p{i}>{p})" for i, p in enumerate(patterns))
        m = self.expect(alt, timeout, screen)
        return next(i for i in range(len(patterns)) if m.group(f"p{i}") is not None)

    def fb_key(self, *qcodes):
        self.keys.append(qcodes)
        if qcodes == ("stop", "a"):
            self.text += self.on_stop

    def fb_type(self, text, hold=60, delay=0.08):
        self.typed.append(text)
        self.text += self.on_type

    def send(self, text, delay=0.05):
        self.sent.append(text)

    def snap(self, title, fb=True, term=True):
        self.snaps.append(title)


def ss_vars(**kw):
    return {**_sparc32.DEFAULTS, "BIOS": "ss5.bin", **kw}


class NetBoot(unittest.TestCase):
    def test_loopback_fails_and_ok_comes_by_itself(self):
        """A QEMU lance that fails the loopback test: no Stop-A, `ttya io` on the keyboard, boot."""
        m = PromConsole(SS5_POST + NET_BOOT + LOOPBACK_FAIL)
        _sparc32.prom_boot(m, ss_vars(), "cdrom")
        self.assertEqual(m.keys, [])
        self.assertNotIn("prom_stop_a", m.metrics)
        self.assertEqual(m.typed, ["ttya io\r"])
        self.assertEqual(m.sent, ["boot cdrom\r"])

    def test_rarp_timeouts_get_stop_a(self):
        """A lance that passes the loopback test: the PROM waits for RARP; one Stop-A gives `ok`."""
        m = PromConsole(SS5_POST + NET_BOOT + RARP + RARP, on_stop=OK_AFTER_STOP)
        _sparc32.prom_boot(m, ss_vars(), "disk")
        self.assertEqual(m.keys, [("stop", "a")])
        self.assertEqual(m.metrics["prom_stop_a"], 1)
        self.assertEqual(m.typed, ["ttya io\r"])
        self.assertEqual(m.sent, ["boot disk\r"])

    def test_silent_net_boot_gets_stop_a(self):
        """Neither the failure nor a RARP timeout after `Boot device: ...le@`: Stop-A all the same."""
        m = PromConsole(SS5_POST + NET_BOOT, on_stop=OK_AFTER_STOP)
        self.assertEqual(_sparc32.sun_prom_ok(m), (True, 0))
        self.assertEqual(m.keys, [("stop", "a")])

    def test_rarp_timeout_alone_gets_stop_a(self):
        """Attached after the `Boot device:` line: the first RARP timeout is enough."""
        m = PromConsole("le0: " + RARP, on_stop=OK_AFTER_STOP)
        self.assertEqual(_sparc32.sun_prom_ok(m), (True, 0))
        self.assertEqual(m.keys, [("stop", "a")])

    def test_lost_stop_a_is_pressed_again(self):
        """RARP timeouts go on after the Stop-A: pressed again after STOP_A_RETRY more of them."""
        later = RARP * (_sparc32.STOP_A_RETRY + 1)

        class Lossy(PromConsole):
            def fb_key(self, *qcodes):
                super().fb_key(*qcodes)
                self.text += later if len(self.keys) == 1 else OK_AFTER_STOP

        m = Lossy(SS5_POST + NET_BOOT + RARP)
        self.assertEqual(_sparc32.sun_prom_ok(m), (True, 0))
        self.assertEqual(m.keys, [("stop", "a")] * 2)

    def test_disk_boot_device_is_not_the_network(self):
        """The PROM boots a disk by itself (`also`): no Stop-A."""
        m = PromConsole(SS5_POST + "Boot device: /iommu/sbus/espdma@5,8400000/esp@5,8800000/sd@3,0:b   "
                        "File and args:\nSunOS Release 4.1.4 (GENERIC)\n")
        self.assertEqual(_sparc32.sun_prom_ok(m, also=(r"SunOS Release 4\.1",)), (True, 1))
        self.assertEqual(m.keys, [])

    def test_never_ok(self):
        m = PromConsole(SS5_POST + NET_BOOT + LOOPBACK_FAIL.replace("ok ", ""))
        with self.assertRaises(lab.Timeout):
            _sparc32.sun_prom_ok(m)


class Keyboard(unittest.TestCase):
    def test_ss20_early_warning_then_keyboard_present(self):
        """SS-20: POST's "No Keyboard Detected" first, then the banner's Keyboard Present: keyboard."""
        m = PromConsole(SS20_POST + NET_BOOT + LOOPBACK_FAIL)
        _sparc32.prom_boot(m, ss_vars(MACHINE="SS-20", BIOS="ss20_v2.25_rom"), "cdrom")
        self.assertEqual(m.typed, ["ttya io\r"])
        self.assertEqual(m.sent, ["boot cdrom\r"])

    def test_ss20_rarp_with_early_warning(self):
        m = PromConsole(SS20_POST + NET_BOOT + RARP, on_stop=OK_AFTER_STOP)
        self.assertEqual(_sparc32.sun_prom_ok(m), (True, 0))
        self.assertEqual(m.keys, [("stop", "a")])

    def test_no_keyboard_banner(self):
        """`-nographic` (PVE's vga: serialN): the banner says No Keyboard, ttya is read already."""
        for post in (SS20_POST_NO_KBD, "SPARCstation 5, No Keyboard\nROM Rev. 2.15\n"):
            with self.subTest(post=post.splitlines()[-2]):
                m = PromConsole(post + NET_BOOT + LOOPBACK_FAIL)
                _sparc32.prom_boot(m, ss_vars(), "disk")
                self.assertEqual(m.typed, [])
                self.assertEqual(m.sent, ["boot disk\r"])

    def test_banner_missed(self):
        """Attached after the banner: as before, `ttya io` is typed."""
        m = PromConsole("\nok ")
        _sparc32.prom_boot(m, ss_vars(), "cdrom")
        self.assertEqual(m.typed, ["ttya io\r"])


class Cpus(unittest.TestCase):
    def test_prompt_with_several_cpus(self):
        """The prompt names the CPU (`<#0> ok`): after a Stop-A, and when the network boot fails by itself."""
        post = SS20_POST.replace("1 X", "4 X") + NET_BOOT
        for text, stop, keys in ((RARP, "\nType  help  for more information\n<#0> ok ", [("stop", "a")]),
                                 (LOOPBACK_FAIL.replace("ok ", "<#0> ok "), "", [])):
            with self.subTest(keys=keys):
                m = PromConsole(post + text, on_stop=stop, on_type="\n<#0> ok ")
                _sparc32.prom_boot(m, ss_vars(MACHINE="SS-20", BIOS="ss20_v2.25_rom"), "disk")
                self.assertEqual(m.keys, keys)
                self.assertEqual(m.typed, ["ttya io\r"])
                self.assertEqual(m.sent, ["boot disk\r"])

    def test_power_off_with_several_cpus(self):
        """`init 5` can end on another CPU: its number is in the prompt."""
        for prompt in ("ok ", "<#0> ok ", "<#3> ok "):
            with self.subTest(prompt=prompt):
                m = PromConsole("Program terminated\nType  help  for more information\n" + prompt)
                m.stopped = False
                m.stop = lambda m=m: setattr(m, "stopped", True)
                _sparc32.power_off(m, "init 5")
                self.assertTrue(m.stopped)

    def test_banner_list(self):
        """After prom_boot; the MP banner as real machines print it, and LEMU master's one CPU of four."""
        for text, n in ((SS20_POST.replace("1 X", "4 X"), 4), ("SPARCstation 10 (1 X SuperSPARC-II), No Keyboard\n", 1)):
            m = PromConsole("Cpu #1 Nothing there\n" + text)
            _sparc32.sun_prom_cpus(m, n)
            self.assertEqual(m.metrics["prom_cpus"], n)
        with self.assertRaisesRegex(AssertionError, r"^the PROM lists 1 CPUs, expected 4: SPARCstation 20 MP \(1 X"):
            _sparc32.sun_prom_cpus(PromConsole(SS20_POST), 4)
        with self.assertRaisesRegex(AssertionError, "no CPU list"):
            _sparc32.sun_prom_cpus(PromConsole(SS5_POST), 2)


if __name__ == "__main__":
    unittest.main()
