"""Sun's OpenBoot 3.31 on sun4u (BIOS=ultra5-obp-3.31.bin, pve-qemu wsh/0254): its `ok` prompt, a few of
its own commands, then optionally a boot and Stop-A back into it.

    lab.py run scenarios/openboot-prompt.py --out /mnt/runs/obp-ok \
        --var TEMPLATE=/mnt/os/disks/install-sol9-sun4u.raw --var GUEST=solaris \
        --var BOOT_CMD="boot disk" --var STOPA=break

With `auto-boot?` false (PROM_ENV) OpenBoot stops at `ok` after POST and its banner. On ttya (no VGA,
or CONSOLE=serial) each of COMMANDS is typed there and its output (up to the next `ok`) must match the
CHECK at the same position; on the screen (VGA=ati or std with CONSOLE=fb) they are typed on the Sun
keyboard (QMP send-key) and CHECK is looked for on the screen (OCR).

  BIOS      ultra5-obp-3.31.bin (this scenario is about OpenBoot; OpenBIOS has no `ok`)
  PROM_ENV  -prom-env values, space separated                  (auto-boot?=false)
  COMMANDS  OpenBoot commands, separated by ' ;; '             (banner ;; probe-ide ;; show-devs ;; devalias ;;
            printenv boot-device)
  CHECK     a regex per command, ' ;; ' separated, same order   (see DEFAULTS)
  BOOT_CMD  typed at `ok` after the commands, e.g. `boot disk` or `boot cdrom`   (none: stop at ok)
  EXPECT    what the boot must reach (regex)                   (GUEST's login prompt)
  GUEST     _sparc64.GUESTS key for the login prompt           (none)
  STOPA     break: a break on ttya (QMP chardev-send-break); keys: Stop-A on the Sun keyboard (QMP
            send-key stop+a). At EXPECT the console must come back to `ok`, then `go` must resume the
            guest (Return gives its prompt again)              (none)
  TIMEOUT   seconds for each wait                              (600)

Metrics (result.json): ok_s (QEMU start to the first `ok`), boot_s (BOOT_CMD to EXPECT), stopa_s (the
break or chord to `ok`).
"""
import re
import time

from _sparc64 import DEFAULTS as BASE, GUESTS, is_openboot, qemu_args as sparc64_args

OK = r"^(?:\{\d+\} )?ok $"
DEFAULTS = {
    **BASE, "BIOS": "ultra5-obp-3.31.bin", "BOOT": "c", "PROM_ENV": "auto-boot?=false",
    "COMMANDS": "banner ;; probe-ide ;; show-devs ;; devalias ;; printenv boot-device",
    "CHECK": (r"OpenBoot 3\.31, \d+ MB ;; Device 0 +\( Primary Master \)\s+ATA Model ;; /pci@1f,0/pci@1,1/ide@3 ;; "
              r"cdrom +/pci@1f,0/pci@1,1/ide@3/cdrom@2,0:f ;; boot-device +="),
    "BOOT_CMD": "", "EXPECT": "", "GUEST": "", "STOPA": "", "TIMEOUT": "600",
}
RESUME = r"Type +.go. to resume"  # (OCR may read the quotes as curly ones)
FAIL = r"Can't open boot device|The file just loaded does not appear to be executable|Fast Data Access MMU Miss|panic"


def qemu_args(v, out):
    if not is_openboot(v):
        raise SystemExit("openboot-prompt.py needs Sun's OpenBoot (BIOS=ultra5-obp-3.31.bin)")
    return sparc64_args(v, out)


def on_screen(v):
    return v["VGA"] not in ("", "none") and v["CONSOLE"] == "fb"


def ok_prompt(m, v, timeout):
    if on_screen(v):
        m.fb_expect(r"(^|\n)\s*ok\b", timeout, interval=3)
    else:
        m.expect(OK, timeout)


def command(m, v, line, check, timeout):
    """Type one OpenBoot command and return its output; check it against `check` (a regex)."""
    if on_screen(v):
        m.fb_type(line + "\r", hold=100, delay=0.2)
        if check:
            m.fb_expect(check, timeout, interval=3)
        time.sleep(2)
        m.snap(f"ok {line}")
        return ""
    m.send(line + "\r")
    out = ""
    while True:
        # OpenBoot pages long output (show-devs) on ttya: `c` goes on without stopping again
        r = m.expect(r"((?:.*\n)*?)(?:" + OK + r"|More \[<space>,<cr>,q,n,p,c\] \?)", timeout)
        out += r.group(1)
        if "More [" not in r.group(0):
            break
        m.send("c")
    m.snap(f"ok {line}", fb=False)
    if check and not re.search(check, out):
        raise AssertionError(f"no {check!r} in the output of {line!r}:\n{out}")
    return out


def run(m, v):
    timeout = int(v["TIMEOUT"])
    ok_prompt(m, v, timeout)
    m.metrics["ok_s"] = round(time.time() - m.t0, 1)
    m.snap("ok")
    commands = [c.strip() for c in v["COMMANDS"].split(";;") if c.strip()]
    checks = [c.strip() for c in v["CHECK"].split(";;")] if v["CHECK"] else []
    for i, line in enumerate(commands):
        command(m, v, line, checks[i] if i < len(checks) else "", timeout)
    if not v["BOOT_CMD"]:
        m.stop()
        return
    expect = v["EXPECT"] or GUESTS.get(v["GUEST"], {}).get("PROMPT")
    if not expect:
        raise SystemExit("BOOT_CMD needs EXPECT or GUEST")
    t0 = time.time()
    if on_screen(v):
        m.fb_type(v["BOOT_CMD"] + "\r", hold=100, delay=0.2)
        i = m.fb_expect_any([expect, FAIL], timeout * 3, interval=10, tail=8)
    else:
        m.send(v["BOOT_CMD"] + "\r")
        i = m.expect_any([expect, FAIL], timeout * 3)
    m.metrics["boot_s"] = round(time.time() - t0, 1)
    m.snap("booted" if i == 0 else "boot failed")
    if i:
        raise AssertionError(f"{v['BOOT_CMD']!r} failed")
    if not v["STOPA"]:
        m.stop()
        return
    time.sleep(10)  # let the guest settle at its prompt
    t0 = time.time()
    if v["STOPA"] == "break":
        m.qmp.cmd("chardev-send-break", id="ttya")
    else:
        m.fb_key("stop", "a")
    # OpenBoot's answer to an abort; `ok` alone may still be on the screen from before the boot
    if on_screen(v):
        m.fb_expect(RESUME, 120, interval=2)
    else:
        m.expect(RESUME, 120)
        m.expect(OK, 30)
    m.metrics["stopa_s"] = round(time.time() - t0, 1)
    m.snap("Stop-A: ok")
    if on_screen(v):
        m.fb_type("go\r", hold=100, delay=0.2)
        time.sleep(3)
        m.fb_type("\r")
        m.fb_expect_any([expect], 120, interval=3, tail=2)  # a new prompt, not the one before Stop-A
    else:
        m.send("go\r")
        time.sleep(3)
        m.send("\r")
        m.expect(expect, 120)
    m.snap("go: the guest answers")
    m.stop()
