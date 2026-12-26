"""Install FreeBSD 4.11 (i386) from disc1 with sysinstall's scripted mode: the boot loader on the VGA
screen gets `set console=comconsole`, the kernel configuration menu is skipped, and sysinstall's
Load Config on COM1 reads install.cfg from the answer floppy (answer_media.sysinstall4), which
partitions the disk, extracts the sets and restarts. The scenario ends at the restart; the disk then
boots with its console on COM1 (sysinstall sets that when it ran there) and a getty on it.

    lab.py run scenarios/freebsd4-install.py --out /work/fbi --var DISK=/work/disk.raw \
        --var ISO=/work/4.11-RELEASE-i386-disc1-gnome.iso --var FLOPPY=/work/answers.img

  FLOPPY           the answer floppy: python3 -c "import answer_media, sys;
                   sys.stdout.buffer.write(answer_media.sysinstall4())" > answers.img
  INSTALL_TIMEOUT  seconds from the answer file to the restart             (1800)

`lab.py install freebsd411` runs it against a PVE VM, then freebsd4-firstboot.py.
"""
import time

import _freebsd4

DEFAULTS = {**_freebsd4.DEFAULTS, "BOOT": "d", "INSTALL_TIMEOUT": "1800"}
RESTART = r"Rebooting\.\.\."


def qemu_args(v, out):
    if not v["ISO"] or not v["FLOPPY"]:
        raise SystemExit("set ISO=<FreeBSD 4.11 disc1> and FLOPPY=<the answer floppy>")
    return _freebsd4.qemu_args(v, out)


def answer(m, pattern, keys, timeout=120):
    """Wait for `pattern` on the terminal screen, then for the console to settle, and answer."""
    m.expect(pattern, timeout, screen=True)
    m.quiet(1, 60)
    m.snap(pattern)
    m.send(keys)


def run(m, v):
    _freebsd4.loader_serial(m)
    answer(m, "Skip kernel configuration and continue", "\r")
    answer(m, r"Your choice: \(1-5\)", "2\r", 180)  # VT100
    answer(m, "sysinstall Main Menu", "L\r")
    answer(m, "Specify the name of a configuration file", "\r")  # install.cfg
    answer(m, "Please insert floppy", "\r")
    answer(m, "You may remove the floppy", "\r")
    t0 = time.time()
    if m.expect_any([RESTART, r"^panic: "], int(v["INSTALL_TIMEOUT"])):
        raise AssertionError("the kernel panicked during the install")
    m.metrics["install_s"] = round(time.time() - t0, 1)
    m.snap("installed")
    m.stop()
