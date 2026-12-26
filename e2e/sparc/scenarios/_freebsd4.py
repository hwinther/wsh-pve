"""What the FreeBSD 4.11 (i386) install, first-boot and check scenarios share: a PC (machine pc) with a
SCSI disk on an LSI 53C895A (`da0`; FreeBSD's sym(4)), the CD-ROM on the secondary IDE master
(`acd0`), an i82557B NIC (`fxp0`) and the console on COM1 (`ttyd0`) or on the VGA screen.

The disk is SCSI because 4.11's ata(4) drives QEMU's IDE disk by PIO only: it takes bus mastering only
when the BIOS has turned it on in the controller's PCI command register, and SeaBIOS leaves it off
("atapci0: Busmastering DMA not supported"). A newfs of 3 GB then took more than four minutes; the
whole install on the SCSI disk takes half a minute.

Attached to a PVE VM (`--pve`, `lab.py install freebsd411`) the VM is what PVE built from the target's
profile; with the lab's own QEMU it is qemu_args().
"""
import binascii
import gzip
import os
import re
import time

import _dos
import _freebsd
import _login

DEFAULTS = {"DISK": "", "DISK_GB": "4", "ISO": "", "FLOPPY": "", "BOOT": "c", "ACCEL": "kvm", "CPU": "pentium3",
            "MEM": "256", "SERIAL1": "", "EXTRA": "", "SWAPS": ""}
KERNEL = r"FreeBSD 4\.11-RELEASE"
HALTED = r"The operating system has halted"
# On the screen's last line with text, not up to the cursor (vga_expect's tail=1): syscons draws its own
# cursor and leaves the CRTC's elsewhere.
VGA_LOGIN = r"login: ?\s*\Z"
VGA_PASSWORD = r"^Password: ?\s*\Z"
VGA_ROOT = r"^[\w.-]*# ?\s*\Z"  # root's csh prompt


def qemu_args(v, out):
    """The targets' profile (targets_dos.X86_FREEBSD4) for the lab's own QEMU: DISK (raw; made with
    DISK_GB GiB if missing), ISO (the CD drive, `ide2`, there also without a disc for SWAPS), FLOPPY,
    BOOT (c, d), ACCEL (kvm, tcg), SERIAL1 (yes: a COM2 with nothing on it), EXTRA (more arguments)."""
    if not v["DISK"]:
        raise SystemExit("set DISK=<raw disk image>")
    if not os.path.exists(v["DISK"]):
        with open(v["DISK"], "wb") as f:
            f.truncate(int(v["DISK_GB"]) << 30)
    args = [v.get("QEMU", "qemu-system-x86_64"), "-machine", f"pc,accel={v['ACCEL']}", "-cpu", v["CPU"], "-m", v["MEM"],
            "-vga", "std", "-nodefaults", "-boot", f"order={v['BOOT']}",
            "-netdev", "user,id=net0,restrict=on", "-device", "i82557b,netdev=net0",
            "-device", "lsi,id=scsihw0", "-drive", f"if=none,id=drive-scsi0,format=raw,file={v['DISK']}",
            "-device", "scsi-hd,bus=scsihw0.0,scsi-id=0,drive=drive-scsi0",
            "-drive", "if=ide,index=2,id=ide2,media=cdrom,readonly=on" + (f",file={v['ISO']}" if v["ISO"] else "")]
    if v["FLOPPY"]:
        args += ["-drive", f"if=floppy,index=0,format=raw,readonly=on,file={v['FLOPPY']}"]
    if v["SERIAL1"] == "yes":
        args += ["-chardev", "null,id=serial1", "-device", "isa-serial,index=1,chardev=serial1"]
    return args + v["EXTRA"].split()


def loader_serial(m):
    """From the CD's boot loader on the VGA screen to a kernel with its console on COM1."""
    m.vga_expect(r"any other key for command prompt|Booting \[", 180)
    _dos.key(m, "spc")
    m.vga_expect(r"^ok ?$", 30, tail=1)
    m.vga_snap("boot loader")
    _dos.type_text(m, "set console=comconsole\n")
    time.sleep(1)
    m.send("boot\r")


# --- the serial console: root's shell is csh, so commands with sh's redirections go through script() -------

shell = _freebsd.shell
passwd = _freebsd.passwd


def login(m, password="", timeout=600):
    _freebsd.login(m, password, timeout)


def put(m, path, data, mode="644"):
    """Write `data` to a file in the guest over the serial console: gzip and uuencode, no faster than the
    tty's input queue takes, checked with cksum."""
    z = gzip.compress(data, 9, mtime=0)
    lines = ["begin 600 wsh.gz", *(binascii.b2a_uu(z[i:i + 45], backtick=True).decode().rstrip("\n")
                                   for i in range(0, len(z), 45)), "`", "end"]
    m.send("sh -c 'stty -echo; echo UU-READY; cat > /tmp/wsh.uu; stty echo; echo UU-DONE'\r")
    m.expect(r"^UU-READY", 30)
    for line in lines:
        m.send(line + "\r", delay=0)
        time.sleep(0.03)
    m.send("\x04")
    m.expect(r"^UU-DONE", 60)
    out = shell(m, f"cd /tmp; uudecode wsh.uu; gunzip -c wsh.gz > {path}; chmod {mode} {path}; rm -f wsh.uu wsh.gz; cd")
    out = shell(m, f"cksum {path}")
    if not re.search(rf"^{cksum(data)} {len(data)} ", out, re.M):
        raise AssertionError(f"{path}: not what was sent: {out.strip()}")


def cksum(data):
    """POSIX cksum's CRC of `data`."""
    crc = 0
    n = len(data)
    tail = bytearray()
    while n:
        tail.append(n & 0xFF)
        n >>= 8
    for b in data + bytes(tail):
        crc ^= b << 24
        for _ in range(8):
            crc = (crc << 1 ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 else crc << 1
    return ~crc & 0xFFFFFFFF


def script(m, command, timeout=300, fail=True):
    """Run a command under sh and return its output; a non-zero exit fails the run (unless not `fail`)."""
    if "'" in command:
        raise ValueError("no single quotes in a command for sh -c")
    out = shell(m, f"sh -c '{command}; echo RC=$?'", timeout)
    rc = re.findall(r"^RC=(\d+)", out, re.M)
    if fail and (not rc or rc[-1] != "0"):
        raise AssertionError(f"{command!r} failed ({rc[-1] if rc else '?'}): {out.strip()[-800:]}")
    return out


# --- the VGA console ------------------------------------------------------------------------------------


def vga_login(m, password, timeout=300):
    m.vga_expect(VGA_LOGIN, timeout)
    m.vga_snap("login prompt on the screen")
    _dos.type_text(m, "root\n")
    if password:
        m.vga_expect(VGA_PASSWORD, 60)
        time.sleep(_login.PASSWORD_DELAY)
        _dos.type_text(m, password + "\n")
    m.vga_expect(VGA_ROOT, 60)


def vga_shell(m, command, timeout=300):
    """Run a command at root's prompt on the VGA console; returns the screen after it (its last 24
    lines)."""
    _dos.type_text(m, "clear\n")
    m.vga_expect(VGA_ROOT, 30)
    _dos.type_text(m, f"{command}; echo END-OF-COMMAND\n")
    return m.vga_expect(r"^END-OF-COMMAND\s*$", timeout).text


def power_off(m, vga=False, timeout=180):
    """Power off, and the VM ends: by APM (the first boot turns apm(4) on), or, halted without it, stopped
    by the lab once the kernel says so. `shutdown -p now` on the screen; `halt -p` on COM1, where a
    shutdown from root's login once sat in rc.shutdown until init gave up on it (120 s)."""
    command = "shutdown -p now" if vga else "halt -p"
    t0 = time.time()
    if vga:
        _dos.type_text(m, command + "\n")
    else:
        m.send(command + "\r")
    end = time.time() + timeout
    while m.proc.poll() is None:
        if time.time() > end:
            raise AssertionError(f"no power-off within {timeout}s")
        if not vga and re.search(HALTED, m.text[m.pos:]):
            m.metrics["halted_without_power_off"] = 1
            m.snap("halted")
            m.stop()
            return
        time.sleep(0.5)
    m.metrics["poweroff_s"] = round(time.time() - t0, 1)
