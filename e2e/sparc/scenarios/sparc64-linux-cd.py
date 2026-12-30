"""Boot an old Debian install CD (SILO, no GRUB: 3.1's Linux 2.4.27, 4.0's 2.6.18) on sun4u to
debian-installer's first question on ttya, with no disk, and there measure what the idle guest costs the
host; or, with FIND_CD=1, go on until the installer has looked for its CD-ROM.

    lab.py run scenarios/sparc64-linux-cd.py --out /mnt/runs/deb31 --var KERNEL=2.4.27 \
        --var ISO=/mnt/os/iso/other-os/debian-31r8-sparc-netinst.iso --var CPU_BELOW=10

  KERNEL       the version the kernel's banner must show            (any)
  FAIL         a regex that fails the run when the console shows it before the first question
  TIMEOUT      seconds for each of SILO, the kernel and the first question  (600)
  SETTLE       seconds after the question before measuring          (15)
  SECONDS      seconds to measure over; 0: no measurement           (30)
  CPU_BELOW    fail unless QEMU uses less than this % of a core     (none)
  CPU_ABOVE    fail unless it uses more                             (none)
  TRACE_EXPECT a regex that must be in trace.log after the measurement (with TRACE)  (none)
  FIND_CD      1: answer the questions with Return until the installer loads its components from the CD;
               fails when it says that it found no CD-ROM drive (Linux 2.4 without pve-qemu wsh/0408 may
               not probe the cmd646's secondary channel, where the CD is)  (0)

Metrics (result.json): question_s, cpu_pct, ide (the kernel's lines on ide0, ide1 and hda to hdd).
Other variables: scenarios/_sparc64.py.
"""
import os
import re
import time

from _sparc64 import DEFAULTS as BASE, qemu_args as sparc64_args

DEFAULTS = {**BASE, "DISK_BUS": "none", "KERNEL": "", "TIMEOUT": "600", "SETTLE": "15", "SECONDS": "30",
            "CPU_BELOW": "", "CPU_ABOVE": "", "TRACE_EXPECT": "", "FIND_CD": "0",
            "FAIL": r"Can't open boot device|No valid state has been set|Unhandled Exception|Kernel panic|"
                    r"Fast Data Access MMU Miss"}
QUESTION = r"\[!!?\] [A-Z]"  # the title of a question box: `[!!] Choose language`
FOUND = r"Loading additional components|Retrieving |Detecting network hardware|Configure the network"
NOT_FOUND = r"No common CD-ROM|driver floppy|Detect and mount CD-ROM"
HDC = r"^hdc: .*CD/DVD-ROM drive"
QUESTIONS = 8  # language, country, keyboard, ...: more than there are before the CD-ROM


def qemu_args(v, out):
    if not v["ISO"]:
        raise SystemExit("set ISO=<Debian 3.1 or 4.0 sparc CD>")
    return sparc64_args(v, out)


def ide_lines(text):
    """What the kernel said about the IDE channels and drives."""
    return [line.strip() for line in re.findall(r"^\s*(?:ide[01]|hd[a-d])[: ].*$", text, re.M)]


def outcome(screen):
    """What the installer's screen says about its CD-ROM: "found", "none", or "" (another question)."""
    for word, rx in (("none", NOT_FOUND), ("found", FOUND)):
        if re.search(rx, screen):
            return word
    return ""


def find_cd(m):
    """Return at each question until the installer has read its CD-ROM (Linux 2.4 then has it as hdc, the
    secondary channel's master), or says that it has none."""
    for _ in range(QUESTIONS):
        m.send("\r")
        m.quiet(5, 300)
        shown = m.expect(f"{FOUND}|{NOT_FOUND}|{QUESTION}", 300, screen=True).string
        found = outcome(shown)
        m.snap({"found": "the CD-ROM was found", "none": "no CD-ROM"}.get(found, "question"))
        if found == "none":
            raise AssertionError("the installer found no CD-ROM drive")
        if found:
            if not re.search(HDC, m.text, re.M):
                raise AssertionError("the installer read a CD-ROM, but the kernel named no hdc")
            return
    raise AssertionError(f"still a question after {QUESTIONS} answers")


def run(m, v):
    timeout = int(v["TIMEOUT"])
    i = m.expect_any([r"boot: ?$", r"^0 > ?$", v["FAIL"]], timeout)
    m.snap(("SILO", "OpenBIOS prompt", "failure")[i])
    if i:
        raise AssertionError("the firmware didn't boot SILO from the CD")
    m.send("\r")
    if m.expect_any([r"Linux version " + re.escape(v["KERNEL"]), v["FAIL"]], timeout) == 1:
        m.snap("failure")
        raise AssertionError("failure text on the console before the kernel")
    if m.expect_any([QUESTION, v["FAIL"]], timeout, screen=True) == 1:
        m.snap("failure")
        raise AssertionError("failure text on the console before the installer")
    m.quiet(3, 120)
    m.metrics["question_s"] = round(m.elapsed(), 1)
    m.snap("first question")
    try:
        if int(v["SECONDS"]):
            time.sleep(int(v["SETTLE"]))
            m.cpu_use(int(v["SECONDS"]), v["CPU_BELOW"] or None, v["CPU_ABOVE"] or None)
        if v["TRACE_EXPECT"]:
            with open(os.path.join(m.out, "trace.log"), encoding="utf-8", errors="replace") as f:
                if not re.search(v["TRACE_EXPECT"], f.read()):
                    raise AssertionError(f"no {v['TRACE_EXPECT']!r} in trace.log")
        if v["FIND_CD"] == "1":
            find_cd(m)
    finally:
        m.metrics["ide"] = ide_lines(m.text)
    m.stop()
