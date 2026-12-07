"""Unit tests for wisp-netbsd's notice.py, against a small fake NetBSD source tree:
python3 -m unittest discover -s e2e/wisp-netbsd/tests"""

import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import notice  # noqa: E402

LEGAL = """.\\" $NetBSD: legal.common,v 1.126 2020/05/15 09:21:59 kamil Exp $
.\\"
.\\" Copyright (c) 1999-2004 The NetBSD Foundation, Inc.
.\\" All rights reserved.
.\\"
.\\" THIS SOFTWARE IS PROVIDED BY THE NETBSD FOUNDATION, INC. AND CONTRIBUTORS
.
.ig
.Pp
WARNING: Don't insert markup into this file
..
.
NetBSD is a registered trademark of The NetBSD Foundation, Inc.
.It
This product includes software developed at Ludd, University of Lule\\(oa.
.It
This product includes software developed by Adam Glass.
.if \\n[pmax] \\{\\
.Pp
Some files have the following copyright:
.(item -offset indent -compact
Copyright 1987 by Digital Equipment Corporation,
.br
All Rights Reserved
.item)
.\\}
"""


class Notice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = self.tmp.name
        for path, text in {
            "distrib/notes/common/legal.common": LEGAL,
            "sys/conf/copyright": "Copyright (c) 1996 The NetBSD Foundation, Inc.\n",
            "share/legal/COPYRIGHT": "#\t$NetBSD: COPYRIGHT,v 1.3 $\n\nThe Regents licence\n",
            "LICENSE": "GNU GENERAL PUBLIC LICENSE\n",
        }.items():
            os.makedirs(os.path.dirname(os.path.join(src, path)) or src, exist_ok=True)
            with open(os.path.join(src, path), "w", encoding="utf-8") as f:
                f.write(text)

    def tearDown(self):
        self.tmp.cleanup()

    def test_foundation_licence(self):
        text = notice.foundation_licence(LEGAL)
        self.assertTrue(text.startswith("Copyright (c) 1999-2004 The NetBSD Foundation, Inc."))
        self.assertIn("THIS SOFTWARE IS PROVIDED BY THE NETBSD FOUNDATION", text)
        self.assertNotIn("$NetBSD", text)

    def test_render_roff(self):
        text = notice.render_roff(LEGAL)
        self.assertNotIn("WARNING", text)  # the .ig block
        self.assertNotIn(".It", text)
        self.assertNotIn("\\", text)
        self.assertIn("University of Luleå.", text)
        self.assertIn("\n\nThis product includes software developed by Adam Glass.", text)
        # the per-port blocks are kept
        self.assertIn("Copyright 1987 by Digital Equipment Corporation,\nAll Rights Reserved", text)

    def test_main(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            notice.main(["--src", self.tmp.name,
                         "--license", os.path.join(self.tmp.name, "LICENSE")])
        text = out.getvalue()
        for part in ("1. The kernel's copyright notice", "Copyright (c) 1996 The NetBSD Foundation",
                     "The Regents licence", "Adam Glass", "GNU GENERAL PUBLIC LICENSE"):
            self.assertIn(part, text)
        self.assertNotIn("$NetBSD: COPYRIGHT", text)


if __name__ == "__main__":
    unittest.main()
