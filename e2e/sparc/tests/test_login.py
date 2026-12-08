"""scenarios/_login.py: the wait before the password and the one retry of a refused login, on a scripted
serial console (no QEMU), and the guests' login() helpers that use it.

    python3 -m unittest -v tests/test_login.py
"""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scenarios"))

import lab  # noqa: E402

sys.modules.setdefault("lab", lab)

import _login  # noqa: E402
import _netbsd  # noqa: E402
import _redhat  # noqa: E402
import _sparc32  # noqa: E402

PW = "pw-under-test"  # made up: no guest's password


class FakeConsole:
    """Just enough of lab.Machine: the guest's answers come from `replies`, one per send() (None:
    no answer), and expect() consumes the text like Machine.expect()."""

    def __init__(self, text="", replies=(), later=()):
        self.text, self.pos = text, 0
        self.replies = list(replies)
        self.later = list(later)  # chunks that arrive one per sleep (the rest of a line cut short)
        self.sent, self.events, self.snaps = [], [], []
        self.metrics = {}

    def send(self, text, delay=0.05):
        self.sent.append(text)
        self.events.append(("send", text))
        reply = self.replies.pop(0) if self.replies else None
        if reply:
            self.text += reply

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

    def tick(self):
        if self.later and not self.replies:  # after the guest's last answer
            self.text += self.later.pop(0)

    def snap(self, title, fb=True, term=True):
        self.snaps.append(title)

    def log(self, msg):
        pass


SHELL = r"\]# ?$"
LOGIN = r"login: ?$"
# The race: login(1) flushed the password's tail; the first character was echoed
REFUSED = "\r\nPassword: ", "x\r\nLogin incorrect\r\n\r\nlocalhost login: "
GOOD = "\r\nPassword: ", "\r\n[root@localhost /root]# "


class Answer(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(_login.time, "sleep", side_effect=self.sleep)
        patcher.start()
        self.addCleanup(patcher.stop)

    def sleep(self, seconds):
        self.m.events.append(("sleep", seconds))
        self.m.tick()

    def run_login(self, replies, password=PW, later=(), **kw):
        self.m = FakeConsole("localhost login: ", replies, later)
        self.m.expect(LOGIN)  # the caller's match of the first prompt
        return _login.answer(self.m, "root", password, SHELL, LOGIN, **kw)

    def test_clean_login(self):
        self.assertEqual(self.run_login(GOOD), 0)
        self.assertEqual(self.m.sent, ["root\r", PW + "\r"])
        self.assertNotIn("login_retried", self.m.metrics)

    def test_waits_before_the_password(self):
        self.run_login(GOOD)
        self.assertEqual(self.m.events, [("send", "root\r"), ("sleep", _login.PASSWORD_DELAY), ("send", PW + "\r")])
        self.assertGreaterEqual(_login.PASSWORD_DELAY, 1.0)

    def test_password_delay_parameter(self):
        self.run_login(GOOD, password_delay=1.5)
        self.assertIn(("sleep", 1.5), self.m.events)

    def test_retry_after_login_incorrect(self):
        self.assertEqual(self.run_login(REFUSED + GOOD), 0)
        self.assertEqual(self.m.sent, ["root\r", PW + "\r"] * 2)
        self.assertEqual(self.m.metrics, {"login_retried": 1})
        self.assertEqual(self.m.snaps, ["login refused (Login incorrect), attempt 1"])
        # each password waits after its own prompt
        password = [i for i, e in enumerate(self.m.events) if e == ("send", PW + "\r")]
        self.assertEqual([self.m.events[i - 1] for i in password], [("sleep", _login.PASSWORD_DELAY)] * 2)

    def test_retry_after_a_new_login_prompt(self):
        replies = ("\r\nPassword: ", "\r\n\r\nlocalhost login: ") + GOOD
        self.assertEqual(self.run_login(replies), 0)
        self.assertEqual(self.m.metrics, {"login_retried": 1})
        self.assertEqual(self.m.snaps, ["login refused (a new login prompt), attempt 1"])

    def test_last_login_cut_after_login(self):
        # the shell's greeting arrives in pieces: the first ends right after "Last login: "
        later = ("Tue Dec  8 07:18:11 2026 on constty\r\n", "NetBSD 9.3 (GENERIC)\r\n", "[root@localhost /root]# ")
        self.assertEqual(self.run_login(("\r\nPassword: ", "\r\nLast login: "), later=later), 0)
        self.assertEqual(self.m.sent, ["root\r", PW + "\r"])
        self.assertNotIn("login_retried", self.m.metrics)
        self.assertEqual(self.m.snaps, [])

    def test_syslog_login_line_cut_after_login(self):
        later = ("ROOT LOGIN (root) on tty constty\r\n", "[root@localhost /root]# ")
        replies = ("\r\nPassword: ", "\r\nDec  8 07:19:24 localhost login: ")
        self.assertEqual(self.run_login(replies, later=later), 0)
        self.assertEqual(self.m.sent, ["root\r", PW + "\r"])
        self.assertNotIn("login_retried", self.m.metrics)

    def test_refused_twice_fails(self):
        with self.assertRaisesRegex(AssertionError, r"refused twice \(Login incorrect\)"):
            self.run_login(REFUSED + REFUSED + GOOD)
        self.assertEqual(self.m.sent, ["root\r", PW + "\r"] * 2)  # no third try
        self.assertNotIn("login_retried", self.m.metrics)

    def test_no_password(self):
        self.assertEqual(self.run_login(["\r\n# x\r\n[root@localhost /root]# "], password=""), 0)
        self.assertEqual(self.m.sent, ["root\r"])
        self.assertNotIn("sleep", [e[0] for e in self.m.events])

    def test_optional_password_not_asked(self):
        self.assertEqual(self.run_login(["\r\n[root@localhost /root]# "], password="", password_optional=True), 0)
        self.assertEqual(self.m.sent, ["root\r"])

    def test_optional_password_asked(self):
        self.assertEqual(self.run_login(GOOD, password="", password_optional=True), 0)
        self.assertEqual(self.m.sent, ["root\r", "\r"])

    def test_optional_password_refused_then_retried(self):
        replies = ("\r\nLogin incorrect\r\nlocalhost login: ", "\r\n[root@localhost /root]# ")
        self.assertEqual(self.run_login(replies, password="", password_optional=True), 0)
        self.assertEqual(self.m.metrics, {"login_retried": 1})

    def test_index_of_the_ok_pattern(self):
        self.m = FakeConsole("console login: ", ["\r\nPassword: ", "\r\nChoose a new password.\r\nNew password: "])
        self.m.expect(r"console login:")
        i = _login.answer(self.m, "root", PW, [r"#\s*$", r"New password:\s*$"], r"console login:",
                          password_prompt=r"Password:\s*$")
        self.assertEqual(i, 1)


class GuestLogins(unittest.TestCase):
    """The guests' login() helpers go through _login (one sample per shape of helper)."""

    def setUp(self):
        for p in (mock.patch.object(_login.time, "sleep"), mock.patch.object(_redhat, "shell")):
            p.start()
            self.addCleanup(p.stop)

    def test_redhat_retries(self):
        m = FakeConsole("Red Hat Linux release 6.2\r\nlocalhost login: ", REFUSED + GOOD)
        _redhat.login(m, PW)
        self.assertEqual(m.metrics, {"login_retried": 1})
        self.assertEqual(m.sent, ["root\r", PW + "\r"] * 2)

    def test_netbsd_last_login_split(self):
        # the netbsd93-sparc first-boot check on PR #661: the greeting cut right after "login: "
        m = FakeConsole("netbsd93-sparc login: ", ["\r\nPassword: ", "\r\nLast login: "],
                        ["Tue Dec  8 07:18:11 2026 on constty\r\n", "netbsd93-sparc# "])
        with mock.patch.object(_login.time, "sleep", side_effect=lambda s: m.tick()), \
                mock.patch.object(_netbsd, "shell"):
            _netbsd.login(m, PW)
        self.assertEqual(m.sent, ["root\r", PW + "\r"])
        self.assertNotIn("login_retried", m.metrics)

    def test_sparc32_new_password(self):
        m = FakeConsole("\r\nhost console login: ",
                        ["\r\nPassword: ", "\r\nLogin incorrect\r\nhost console login: ", "\r\nPassword: ",
                         "\r\nNew password: ", "\r\nRe-enter new password: ", "\r\n# "])
        _sparc32.login(m, password=PW)
        self.assertEqual(m.sent, ["root\r", PW + "\r", "root\r", PW + "\r", PW + "\r", PW + "\r"])
        self.assertEqual(m.metrics, {"login_retried": 1})


class ReportNote(unittest.TestCase):
    def test_index_html_names_the_retry(self):
        with tempfile.TemporaryDirectory() as d:
            m = lab.Machine.__new__(lab.Machine)
            m.out, m.steps, m.args, m.metrics = d, [], ["qemu-system-sparc"], {"login_retried": 1}
            m.write_report("passed")
            with open(os.path.join(d, "index.html"), encoding="utf-8") as f:
                page = f.read()
            self.assertIn("<p class=status>passed</p><p class=note>login_retried:", page)
            m.metrics = {}
            m.write_report("passed")
            with open(os.path.join(d, "index.html"), encoding="utf-8") as f:
                self.assertNotIn("class=note", f.read())


if __name__ == "__main__":
    unittest.main()
