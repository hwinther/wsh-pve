"""A root shell in the install CD's miniroot (`boot cdrom -s`, Sun PROM, ttya), where each line of CMDS
is run and its output and exit status kept, to look at (or work on a copy of) an installed disk with the
installer's own tools. Nothing else is done to the disk: the commands decide. `sync` and `halt` at
the end, unless NOHALT=1.

    lab.py run scenarios/solaris-miniroot.py --out <out> --var ISO=<install CD> --var CDROM_AS=hd \
        --var MACHINE=SS-5 --var BIOS=ss5.bin --var DISK=<disk copy> --var CMDS=<file>

In CMDS, an empty line or one starting with # is skipped, and `#timeout N` sets the limit in seconds
for the commands after it (900 at first). Evidence: miniroot.txt.
"""
from _sparc32 import DEFAULTS as BASE, prom_boot, qemu_args as sparc32_args
from _solaris_fb import record, sh

DEFAULTS = {**BASE, "VGA": "none", "CDROM_AS": "hd", "CMDS": "", "NOHALT": ""}


def qemu_args(v, out):
    if not v["CMDS"] or v["BIOS"].startswith("openbios"):
        raise SystemExit("set CMDS=<file of commands> and a Sun PROM (BIOS)")
    return sparc32_args(v, out)


def run(m, v):
    with open(v["CMDS"], encoding="utf-8") as f:
        lines = [x.rstrip("\n") for x in f]
    prom_boot(m, v, "cdrom -s")
    m.expect(r"SunOS Release", 900)
    m.expect(r"#\s*$", 900)
    m.quiet(3, 120)
    m.snap("miniroot shell")
    sh(m, "PS1='# '; export PS1; stty cols 250 2>/dev/null; TERM=dumb; export TERM")
    limit, n = 900, 0
    for line in lines:
        if line.startswith("#timeout "):
            limit = int(line.split()[1])
        if not line.strip() or line.startswith("#"):
            continue
        n += 1
        rc, out = sh(m, line, limit)
        record(m, "miniroot.txt", f"# {line}\n{out.rstrip()}\n[exit {rc}]")
    m.metrics["commands"] = n
    if v["NOHALT"]:
        return
    m.send("sync; sync; halt\r")
    m.expect(r"Program terminated|\nok ", 600)
    m.snap("PROM after halt")
    m.stop()
