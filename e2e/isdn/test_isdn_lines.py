# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for isdn-lines.py: python3 -m unittest -v test_isdn_lines.py

The numbering plan's checks, and the endpoint configs it writes: each line's own port and
numbers, and a route to every other line's numbers.
"""

import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("isdn_lines", os.path.join(HERE, "isdn-lines.py"))
lines = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lines)

PLAN = """\
# line  port  numbers
a       4210  1001
b       4211  1002 1003   # two numbers on one line
"""


class PlanTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(lines.parse_plan(PLAN),
                         [("a", 4210, ["1001"]), ("b", 4211, ["1002", "1003"])])

    def bad(self, text, words):
        with self.assertRaises(lines.PlanError) as cm:
            lines.parse_plan(text)
        self.assertIn(words, str(cm.exception))

    def test_mistakes(self):
        self.bad("", "no lines")
        self.bad("a 4210\n", "line 1: need")
        self.bad("a 4210 1001\na 4211 1002\n", "line 2: line a twice")
        self.bad("a 4210 1001\nb 4210 1002\n", "port 4210 twice")
        self.bad("a 4201 1001\n", "the Osmo-CC peer's")
        self.bad("a 80 1001\n", "1024 to 65535")
        self.bad("a x 1001\n", "port 'x'")
        self.bad("a 4210 10a1\n", "digits only")
        self.bad("a 4210 1001\nb 4211 1001\n", "number 1001 is line a's already")
        self.bad("a/b 4210 1001\n", "line name")

    def test_peer_port_is_an_option(self):
        self.assertEqual(lines.parse_plan("a 4201 1001\n", peer_port=4300)[0][1], 4201)


class ConfigTest(unittest.TestCase):
    def test_line_config(self):
        plan = lines.parse_plan(PLAN)
        a = lines.line_config(plan, "a", plan="/etc/wsh-isdn/lines").splitlines()
        self.assertTrue(a[0].startswith("# Written by isdn-lines.py from /etc/wsh-isdn/lines"))
        body = [line for line in a if not line.startswith("#")]
        self.assertEqual(body, ['cc "local 127.0.0.1:4210"',
                                "msn 1001",
                                'cc "screen-called-in 1002 1002@127.0.0.1:4211"',
                                'cc "screen-called-in 1003 1003@127.0.0.1:4211"'])
        b = [line for line in lines.line_config(plan, "b").splitlines()
             if not line.startswith("#")]
        self.assertEqual(b, ['cc "local 127.0.0.1:4211"', "msn 1002", "msn 1003",
                             'cc "screen-called-in 1001 1001@127.0.0.1:4210"'])

    def test_no_msn_and_host(self):
        plan = lines.parse_plan(PLAN)
        text = lines.line_config(plan, "a", host="192.0.2.5", msn=False)
        self.assertNotIn("msn", text)
        self.assertIn('cc "local 192.0.2.5:4210"', text)
        self.assertIn("1002@192.0.2.5:4211", text)

    def test_one_line_routes_nowhere(self):
        plan = lines.parse_plan("a 4210 1001\n")
        text = lines.line_config(plan, "a")
        self.assertNotIn("screen-called-in", text)


class MainTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.plan = os.path.join(self.dir.name, "lines")
        with open(self.plan, "w", encoding="utf-8") as f:
            f.write(PLAN)

    def tearDown(self):
        self.dir.cleanup()

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = lines.main(["--plan", self.plan, "--dir", self.dir.name, *argv])
        return rc, out.getvalue(), err.getvalue()

    def test_writes_one_file_per_line(self):
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("routes to 2 numbers", out)
        with open(os.path.join(self.dir.name, "a.conf"), encoding="utf-8") as f:
            self.assertIn("1003@127.0.0.1:4211", f.read())
        with open(os.path.join(self.dir.name, "b.conf"), encoding="utf-8") as f:
            self.assertIn("1001@127.0.0.1:4210", f.read())
        self.assertEqual(sorted(os.listdir(self.dir.name)), ["a.conf", "b.conf", "lines"])

    def test_check_and_print_write_nothing(self):
        rc, out, _ = self.run_main("--check")
        self.assertEqual(rc, 0)
        self.assertIn("b: port 4211, numbers 1002 1003", out)
        rc, out, _ = self.run_main("--print")
        self.assertEqual(rc, 0)
        self.assertIn('cc "local 127.0.0.1:4211"', out)
        self.assertEqual(os.listdir(self.dir.name), ["lines"])

    def test_bad_plan_fails(self):
        with open(self.plan, "a", encoding="utf-8") as f:
            f.write("c 4210 1004\n")
        rc, _, err = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("line 4: port 4210 twice", err)
        self.assertEqual(os.listdir(self.dir.name), ["lines"])


if __name__ == "__main__":
    unittest.main()
