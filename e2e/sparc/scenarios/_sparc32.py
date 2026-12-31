"""The sparc32 machine (SS-5 unless MACHINE says otherwise) the scenarios share, laid out the way
qemu-server builds it for a `arch: sparc` VM: disk on SCSI target 3, CD-ROM on target 6 with 512-byte
physical blocks, lance NIC.

Variables (lab.py run ... --var KEY=VALUE):
  QEMU      qemu-system-sparc binary                        (qemu-system-sparc)
  BIOS      openbios-sparc32 | ss5.bin | ss10_v2.25_rom ...  (openbios-sparc32)
  MACHINE   SS-5 | SS-10 | SS-20 ...                         (SS-5)
  MEM       MiB                                              (256)
  SMP       CPUs, -smp only when > 1 (SS-10/SS-20: up to 4)  (1)
  CPU       -cpu model, e.g. TI-SuperSparc-II                (none: the machine's default)
  TCG_THREAD single | multi: -accel tcg,thread=...          (none: QEMU's default, multi)
  VGA       cg3 | tcx | cg6 | cg14 | none                    (cg3)
  RES       -g WxH[xDEPTH], the framebuffer size              (none: QEMU's 1024x768)
  CONSOLE   serial | fb: where the PROM puts its console     (serial)
            serial = ttya (OpenBIOS: input/output-device=ttya; the Sun PROMs fall back to ttya
            only without a keyboard, so `serial` with a Sun PROM also drops the framebuffer)
  NOGRAPHIC 1 = -nographic instead of a -vga device, what qemu-server passes for `vga: serialN`:
            no framebuffer, and QEMU disables the keyboard/mouse ESCC (zs1). OpenBSD/sparc 5.9
            panics with a keyboard there ("stray interrupt ipl 0xc", "crazy interrupts")  (none)
  ISO       the install CD                                   (required)
  CDROM_AS  cd | hd: before pve-qemu wsh/0270 Solaris 2.1-2.5 only booted the installer from a CD that
            answered as a disk
  DISK      the guest disk; created from TEMPLATE when it doesn't exist  (<out>/disk.raw)
  TEMPLATE  a Sun-labelled disk template (.raw or .raw.xz)    (none: a blank 3 GiB disk)
  DISK2     a second disk (the bench disk), must exist        (none)
  DISK2_ID  its SCSI target; 0-2 would come before the boot disk in OpenBIOS's probe  (4)
  DISK2_RO  1 = read only, 0 = writable                       (1)
  REFRESH   seconds between display updates, 0 = none          (0.5 with a framebuffer, else 0)
            A connected VNC client does this; without it cg3 never raises its vsync interrupt.
  TRACE     QEMU trace events, comma separated (e.g. cg3_write,esp_*), logged to <out>/trace.log
  PROM_ENV  OpenBIOS variables, space separated, each passed as -prom-env (auto-boot?=false for
            solaris-webstart-serial.py; through PVE, install.py puts them into the VM's `args`)  (none)
  BOOT_ARGS arguments after `boot disk` or `boot cdrom` (a Sun PROM) or after the boot device's
            path (OpenBIOS, which then gets auto-boot?=false), e.g. -r for a reconfiguration
            boot of a disk installed without a node for the board's DBRI  (none)
  PROM_BLIND 1 = with a Sun PROM whose console is on a screen the lab doesn't read (the LX's
            on-board cgsix with VGA=none): reach `ok` without seeing it, by Stop-A and
            `ttya io` on the keyboard until `ok` answers on ttya (blind_prom_ok). The LX's PROM
            without a keyboard (NOGRAPHIC=1) waits for RARP replies, where a break doesn't stop it  (none)
  PROM_NAME_UNNAMED 1 = with a Sun PROM, name the SBus node QEMU's SS-20 leaves without a name
            before `boot` (Solaris 2.1/2.2 panic on it; name_unnamed_sbus_nodes)  (none)
  AUDIO     wav: the SS-5's CS4231 (SS-10, SS-20, LX: the DBRI) plays into <out>/audio.wav
            (-audiodev wav, -machine audiodev), 44.1 kHz stereo. The header's sizes stay 0 when the guest powers off: the
            samples are what follows its 44 bytes (SPARC.md, "Audio").
            dbus: the audio goes through a peer-to-peer D-Bus display (-display dbus,p2p=yes), whose
            client the scenario connects (a recording's tone source, _sound.py RECORD)  (none: no sound)
  NET       user: QEMU user networking (slirp; the guest is 10.0.2.15, the host side 10.0.2.2)
            tap: a tap interface in the lab container (labtap0, 10.0.2.2/24, the same addresses),
            which needs `docker run --cap-add NET_ADMIN --device /dev/net/tun`
            none (default): the lance NIC with nothing behind it
  NETBOOT   a file for a Sun PROM's `boot net`: implies NET=tap and serves the file from a RARP and TFTP
            server on the tap (netboot.py; the guest gets 10.0.2.15), whatever name the PROM asks for.
            Logged to <out>/netboot.log  (none)
  IOMMU_BYPASS 1 = -global sun4m-iommu.enable-bit=on: with the IOMMU's enable bit clear, DVMA
            addresses are physical (pve-qemu wsh/0181, on by default only on the SS-600MP). Plan 9's
            ss10 kernel runs that way; without it its first SCSI DMA faults in the IOMMU and the level 15
            interrupt that raises is never cleared  (none)
  SERIAL_7BIT 1 = mask bit 7 of the console output before the terminal and the text (lab.py;
            SunOS 4.1.2's getty sends even parity there); serial.raw keeps it  (none)
  EXTRA     more QEMU arguments, shell-quoted, after all the others, e.g. a LEMU branch's option
            as `-global escc.tx-pace-ns=100000` (matrix.py's LEMU suites)  (none)
"""
import os
import re
import shlex
import shutil
import subprocess
import time

import _login
from lab import QemuDied, Timeout

DEFAULTS = {
    "QEMU": "qemu-system-sparc", "BIOS": "openbios-sparc32", "MACHINE": "SS-5", "MEM": "256",
    "SMP": "1", "CPU": "", "VGA": "cg3", "CONSOLE": "serial", "CDROM_AS": "cd", "TEMPLATE": "", "DISK": "",
    "ISO": "", "REFRESH": "",
}


def prepare_disk(v, out):
    if v.get("REFRESH", "") == "":
        v["REFRESH"] = "0" if v["VGA"] == "none" else "0.5"
    disk = v["DISK"] or os.path.join(out, "disk.raw")
    v["DISK"] = disk
    if os.path.exists(disk):
        return disk
    t = v["TEMPLATE"]
    if not t:
        with open(disk, "wb") as f:
            f.truncate(3 << 30)
    elif t.endswith(".xz"):
        shutil.copy(t, disk + ".xz")
        subprocess.run(["xz", "-d", disk + ".xz"], check=True)  # xz writes a sparse file
    else:
        subprocess.run(["cp", "--sparse=always", t, disk], check=True)
    return disk


def qemu_args(v, out):
    if not v["ISO"] and not v.get("NO_CD"):
        raise SystemExit("set ISO=<install CD>")
    disk = prepare_disk(v, out)
    fw = os.environ.get("LAB_FIRMWARE", "/usr/share/kvm")
    accel = ["-accel", f"tcg,thread={v['TCG_THREAD']}"] if v.get("TCG_THREAD") else []
    args = [v["QEMU"], "-L", fw, "-nodefaults", *accel,
            "-machine", f"type={v['MACHINE']}" if accel else f"accel=tcg,type={v['MACHINE']}",
            "-m", v["MEM"], "-bios", v["BIOS"], "-boot", v.get("BOOT", "d")]
    if int(v.get("SMP") or 1) > 1:
        args += ["-smp", v["SMP"]]
    if v.get("CPU"):
        args += ["-cpu", v["CPU"]]
    sun_prom = not v["BIOS"].startswith("openbios")
    if v.get("NOGRAPHIC") == "1":
        args += ["-nographic"]
    elif v["VGA"] == "none" or (v["CONSOLE"] == "serial" and sun_prom):
        args += ["-vga", "none"]
    else:
        args += ["-vga", v["VGA"]]
        if v.get("RES"):
            args += ["-g", v["RES"]]
    if v["CONSOLE"] == "serial" and not sun_prom:
        args += ["-prom-env", "input-device=ttya", "-prom-env", "output-device=ttya"]
    for env in v.get("PROM_ENV", "").split():
        args += ["-prom-env", env]
    if v.get("BOOT_ARGS") and not sun_prom and v.get("ARCH") != "sparc64":
        # OpenBIOS takes no boot arguments from -prom-env: prom_boot types them at its prompt
        args += ["-prom-env", "auto-boot?=false"]
    args += ["-drive", f"file={disk},if=none,id=drive-scsi3,format=raw,cache=unsafe",
             "-device", "scsi-hd,channel=0,scsi-id=3,lun=0,drive=drive-scsi3,id=scsi3"]
    if v.get("DISK2"):
        if not os.path.exists(v["DISK2"]):
            raise SystemExit(f"DISK2={v['DISK2']} doesn't exist")
        ro = ",readonly=on" if v.get("DISK2_RO", "1") == "1" else ""
        t = v.get("DISK2_ID") or "4"
        args += ["-drive", f"file={v['DISK2']},if=none,id=drive-scsi{t},format=raw,cache=unsafe{ro}",
                 "-device", f"scsi-hd,channel=0,scsi-id={t},lun=0,drive=drive-scsi{t},id=scsi{t}"]
    if v["ISO"]:
        cd = "scsi-hd" if v["CDROM_AS"] == "hd" else "scsi-cd"
        media = "" if cd == "scsi-hd" else ",media=cdrom"
        args += ["-drive", f"file={v['ISO']},if=none,id=drive-scsi6,format=raw,readonly=on{media}",
                 "-device", f"{cd},channel=0,scsi-id=6,lun=0,drive=drive-scsi6,id=scsi6,physical_block_size=512"]
    for ev in filter(None, v.get("TRACE", "").split(",")):
        args += ["-trace", ev]
    if v.get("TRACE"):
        args += ["-D", os.path.join(out, "trace.log")]
    if v.get("AUDIO") == "wav":
        args += ["-audiodev", f"wav,id=snd0,path={os.path.join(out, 'audio.wav')}", "-machine", "audiodev=snd0"]
    elif v.get("AUDIO") == "dbus":
        # the D-Bus display (peer to peer, no bus) carries the audio: Machine.dbus_display_client()
        # (the display takes the audiodev by name: without it, it is set up before -audiodev)
        args += ["-audiodev", "dbus,id=snd0", "-machine", "audiodev=snd0", "-display", "dbus,p2p=yes,audiodev=snd0"]
    if v.get("IOMMU_BYPASS") == "1":
        args += ["-global", "sun4m-iommu.enable-bit=on"]
    if v.get("NET") == "user" and not v.get("NETBOOT"):
        args += ["-net", "nic,model=lance", "-net", "user"]
    elif v.get("NET") == "tap" or v.get("NETBOOT"):
        tap_up()
        args += ["-netdev", f"tap,id=net0,ifname={TAP},script=no,downscript=no", "-net", "nic,model=lance,netdev=net0"]
        if v.get("NETBOOT"):
            start_netboot(v["NETBOOT"], out)
    else:
        args += ["-net", "nic,model=lance"]
    return args + shlex.split(v.get("EXTRA", ""))


def start_netboot(path, out):
    """NETBOOT: the RARP and TFTP server for the PROM's `boot net` on the tap, for the rest of the run."""
    import netboot

    log = open(os.path.join(out, "netboot.log"), "a", buffering=1)
    return netboot.NetBoot(TAP, "10.0.2.2", "10.0.2.15", path, log=lambda msg: log.write(msg + "\n")).start()


TAP = "labtap0"


def tap_up():
    """NET=tap: the tap interface QEMU attaches to, with the address user networking gives the host side
    (10.0.2.2), so the guest is set up the same either way. Kept for the next run if it exists."""
    if not os.path.exists(f"/sys/class/net/{TAP}"):
        subprocess.run(["ip", "tuntap", "add", "dev", TAP, "mode", "tap"], check=True)
    subprocess.run(["ip", "addr", "replace", "10.0.2.2/24", "dev", TAP], check=True)
    subprocess.run(["ip", "link", "set", TAP, "up"], check=True)


# The ESP SCSI controller by node names only: OpenBIOS resolves a path without unit addresses to the
# first node of that name, so this one path works on SS-5 (/iommu@0,10000000/sbus@0,10001000/...) and
# SS-10/SS-20 (/iommu@f,e0000000/sbus@f,e0001000/...). The packaged OpenBIOS's aliases use it too.
ESP = "/iommu/sbus/espdma/esp"
# The SS-600MP's DMA controller is `dma`, the name SunOS 4.1.2 knows (openbios 0028).
ESP_BY_MACHINE = {"SS-600MP": "/iommu/sbus/dma/esp"}


def esp(v):
    """The ESP's path on the VM's machine."""
    return ESP_BY_MACHINE.get(v.get("MACHINE"), ESP)


# What a Sun PROM (ss5.bin, the SS-10/SS-20/SS-600MP PROMs) prints on its way to `ok` with QEMU's
# blank NVRAM. The keyboard comes from the banner line (`SPARCstation 5, Keyboard Present`,
# `SPARCstation 20 MP (1 X 390Z50), No Keyboard`), not from the SS-20 POST's early "No Keyboard
# Detected" warning, which it prints before the banner even with a keyboard.
SUN_PROM_KEYBOARD = r",[ \t]*Keyboard Present"
SUN_PROM_NO_KEYBOARD = r",[ \t]*No Keyboard"
# With several CPUs the SS-10 and SS-20 PROMs name the current one before the prompt: `<#0> ok `.
SUN_PROM_OK = r"\n(?:<#\d+> )?ok "
# The PROM's default boot device is the network: `Boot device: /iommu/sbus/ledma@.../le@...`.
SUN_PROM_NET_BOOT = r"Boot device: \S*\ble@"
SUN_PROM_RARP_TIMEOUT = r"Timeout waiting for ARP/RARP packet"
# How the network boot ends by itself on a QEMU whose lance fails the PROM's loopback test ("Wrong
# packet length; expected 36, observed 64"): the PROM gives up on the device and prints `ok`.
SUN_PROM_NET_FAILED = r"Wrong packet length|Can't open boot device"
NET_FAIL_WAIT = 20  # seconds after `Boot device: ...le@` for that failure before Stop-A
STOP_A_RETRY = 3  # more RARP timeouts after a Stop-A before it is pressed again


# The CPUs in its banner: `SPARCstation 20 MP (4 X 390Z50), No Keyboard`, `SPARCstation 10 (1 X SuperSPARC-II), ...`
SUN_PROM_CPUS = r"^SPARC\S+ \d+[^\n(]*\((\d+) X [^\n)]*\)"


def sun_prom_cpus(m, smp):
    """After the banner: fail unless the Sun PROM lists `smp` CPUs (metric `prom_cpus`)."""
    banner = re.search(SUN_PROM_CPUS, m.text, re.M)
    if not banner:
        raise AssertionError("no CPU list in the PROM's banner")
    m.metrics["prom_cpus"] = int(banner.group(1))
    if m.metrics["prom_cpus"] != smp:
        raise AssertionError(f"the PROM lists {banner.group(1)} CPUs, expected {smp}: {banner.group(0)}")


def sun_prom_ok(m, timeout=600, also=()):
    """Wait for a Sun PROM's `ok` after a power-on or reset. Returns (keyboard, i): keyboard is whether
    the banner said `Keyboard Present` (True too when the banner was missed, e.g. attached late), i is
    0 for `ok` or 1 + the index of the first of `also` (regexes such as the kernel banner of a system
    the PROM boots by itself) seen instead.

    With QEMU's blank NVRAM the PROM boots from the network. On a lance that fails the PROM's loopback
    test the boot fails and the PROM stops at `ok` by itself; on one that passes it (as a real SS-5 or
    SS-20 with a reset NVRAM would) the PROM waits for a RARP reply forever ("Timeout waiting for
    ARP/RARP packet", over and over). So whichever comes first: when the network boot starts and
    doesn't fail within NET_FAIL_WAIT seconds, or at the first RARP timeout, Stop-A (QMP `send-key`
    stop + a) takes it to `ok`. A break on ttya doesn't: the PROM polls for it too rarely. Without a
    keyboard (`-nographic`, `vga: serialN` through PVE) Stop-A has nowhere to go; the PROM then
    stays in its network boot and this times out."""
    deadline = time.monotonic() + timeout

    def left():
        return max(1, deadline - time.monotonic())

    keyboard, banner, stops, since_stop = True, False, 0, 0
    n = 1 + len(also)  # `ok` and `also` come first in each list: an index below n is the end
    pats = [SUN_PROM_OK, *also, SUN_PROM_KEYBOARD, SUN_PROM_NO_KEYBOARD, SUN_PROM_NET_BOOT, SUN_PROM_RARP_TIMEOUT]
    KBD, NO_KBD, NET_BOOT = n, n + 1, n + 2
    while True:
        if time.monotonic() > deadline:
            raise Timeout(f"no `ok` from the Sun PROM within {timeout}s ({stops} Stop-A)")
        i = m.expect_any(pats, left())
        if i < n:
            return keyboard, i
        if i in (KBD, NO_KBD):
            if not banner:  # the first banner of this boot counts
                keyboard, banner = i == KBD, True
            continue
        if i == NET_BOOT:
            if stops:
                continue
            try:
                j = m.expect_any([SUN_PROM_OK, *also, SUN_PROM_NET_FAILED, SUN_PROM_RARP_TIMEOUT],
                                 min(NET_FAIL_WAIT, left()))
            except Timeout:
                j = None
            if j is not None and j < n:
                return keyboard, j
            if j == n:  # the loopback test failed: `ok` follows by itself
                continue
        elif stops and since_stop < STOP_A_RETRY:  # a RARP timeout printed before the Stop-A took
            since_stop += 1
            continue
        m.snap("network boot: Stop-A")
        m.fb_key("stop", "a")
        stops, since_stop = stops + 1, 0
        m.metrics["prom_stop_a"] = stops


BLIND_FIRST_S = 20  # PROM_BLIND: from QEMU's start to the first Stop-A (the LX: network boot after ~20 s)
BLIND_TRIES = 30


def blind_prom_ok(m):
    """PROM_BLIND=1: `ok` from a Sun PROM whose console is on a screen the lab doesn't read. Its probe
    lines come on ttya, then the console moves to the screen: from BLIND_FIRST_S on, Stop-A, `ttya
    io` typed on the keyboard and a Return on ttya, until `ok` answers there (each try 10 s)."""
    time.sleep(max(0, BLIND_FIRST_S - m.elapsed()))
    for n in range(1, BLIND_TRIES + 1):
        m.fb_key("stop", "a")
        time.sleep(2)
        m.fb_type("ttya io\r")
        time.sleep(1)
        m.send("\r")
        try:
            m.expect(SUN_PROM_OK, 7)
            m.metrics["prom_stop_a"] = n
            return
        except Timeout:
            continue
    raise Timeout(f"no `ok` on ttya after {BLIND_TRIES} blind Stop-A")


def prom_boot(m, v, target):
    """Get to the PROM prompt and boot `target` ("cdrom" or "disk"), with the console on ttya.

    OpenBIOS: its `cdrom` alias only finds a CD-ROM device, and stock OpenBIOS since QEMU 9.2 has no
    `disk` alias (the packaged one is fixed and boots the disk by itself), so anything else boots
    by device path at the `0 >` prompt. Sun PROMs: `ok` after the network boot, by itself or with
    Stop-A (sun_prom_ok). With a keyboard (the banner line's
    ", Keyboard Present", the lab's own QEMU with -vga none) input stays on the keyboard while
    output goes to ttya, so `ttya io` is typed on the keyboard first; without one (", No Keyboard":
    QEMU's -nographic, which qemu-server passes for `vga: serialN`) the PROM reads ttya already.

    A sun4u VM through PVE (ARCH sparc64, from lab.pve_vars; the Solaris 8/9 sun4u targets share these
    scenarios): qemu-server passes the boot device as `-boot order=c|d` and OpenBIOS boots it by
    itself ("Trying disk:a..."); with `auto-boot?` false (an install's prom_env) it stops at `0 >`,
    where the `cdrom:f` or `disk:a` alias is booted. The Ultra 2's OpenBoot (MACHINE ultra2) boots what
    qemu-server's `boot-device` says and prints no "Trying": past its banner there is nothing to do."""
    if v.get("ARCH") == "sparc64" and v.get("MACHINE") == "ultra2":
        m.expect(r"OpenBoot \d\.\d+, \d+ MB", 300)
        return
    if v.get("ARCH") == "sparc64":
        if m.expect_any([r"0 >", r"Trying \S+\.\.\."], 300) == 0:
            m.snap("OpenBIOS prompt")
            m.send(f"boot {'cdrom:f' if target == 'cdrom' else 'disk:a'}\r")
        return
    if v["BIOS"].startswith("openbios"):
        if target == "cdrom" and v["CDROM_AS"] != "hd" and v.get("BOOT", "d") == "d":
            return  # -boot d: OpenBIOS boots the CD by itself
        if m.expect_any([r"0 >", r"bootpath: "], 300) == 1:
            return  # it found the boot device by itself
        m.snap("OpenBIOS prompt")
        path = f"{esp(v)}/sd@6,0:d" if target == "cdrom" else f"{esp(v)}/sd@3,0:a"
        args = v.get("BOOT_ARGS", "")
        m.send(f"boot {path}{' ' + args if args else ''}\r")
        return
    if v.get("PROM_BLIND") == "1":
        blind_prom_ok(m)
        keyboard = False  # ttya io is done
    else:
        keyboard, _ = sun_prom_ok(m)
    m.snap("PROM prompt")
    if v["CONSOLE"] == "serial" and keyboard:
        m.fb_type("ttya io\r")
        m.expect(r"ok ", 30)
    if v.get("PROM_NAME_UNNAMED") == "1":
        name_unnamed_sbus_nodes(m)
    args = v.get("BOOT_ARGS", "")
    m.send(f"boot {target}{' ' + args if args else ''}\r")


def fb_prom_ok(m, timeout=300):
    """A Sun PROM's `ok` with its console on the framebuffer (a keyboard). With QEMU's blank NVRAM
    the PROM boots from the network, and on a lance that passes its loopback test it waits for a
    RARP reply forever: Stop-A takes it to `ok`, as sun_prom_ok does with the console on ttya."""
    end = time.monotonic() + timeout
    while True:
        i = m.fb_expect_any([r"^\s*(?:<#\d+> )?ok\b", SUN_PROM_RARP_TIMEOUT], max(1, end - time.monotonic()), tail=2)
        if i == 0:
            return
        m.snap("network boot: Stop-A")
        m.fb_key("stop", "a")
        m.metrics["prom_stop_a"] = m.metrics.get("prom_stop_a", 0) + 1
        time.sleep(5)


def fb_prom_boot(m, target="disk"):
    """A Sun PROM with its console on the framebuffer: `ok` (fb_prom_ok), `setenv diag-switch?
    false` and `boot <target>`. The PROMs find their NVRAM invalid ("Incorrect configuration
    checksum") and set the defaults with diag-switch? true; `boot disk` from there resets the SS-20
    PROM, which forgets the command ("Rebooting with command:" and the network again), while with
    diag-switch? false the reset boots boot-device, the disk. Typed slowly, Return only once the line
    reads right (the SS-20 PROM drops keys)."""
    for line in ("setenv diag-switch? false", f"boot {target}"):
        fb_prom_ok(m)
        m.fb_stable(3, 120, 1)
        m.fb_type(line, hold=100, delay=0.3)
        m.fb_expect(r"ok\s+" + re.escape(line), 20, 2)
        m.snap(f"PROM: {line}")
        m.fb_type("\r")


def name_unnamed_sbus_nodes(m, name="SUNW,DBRIe"):
    """PROM_NAME_UNNAMED=1 (Sun PROMs on QEMU's SS-20, lab only): give a name to the SBus node the PROM
    leaves without one. QEMU's SS-20 puts an unimplemented device (reads 0) where the DBRI's FCode PROM
    would be (slot e); the Sun SS-10/SS-20 PROMs make a node for it without a `name` property, and
    Solaris 2.1/2.2 panic on it (`BAD TRAP: type=9`, a strcmp on NULL in get_neighbors, from
    impl_init_tree). Later releases don't mind. OBP 2.x has no word to select a node by phandle, so the
    setter `find-device` uses (a headerless word) is taken from `see find-device`."""
    m.send("see find-device\r")
    setter = m.expect(r"r> \((\w{8})\) throw", 30).group(1)
    m.expect(r"ok ", 30)
    m.send("cd /iommu/sbus\r")
    m.expect(r"ok ", 30)
    m.send("ls\r")
    listing = m.expect(r"ls\n((?:.*\n)*?)ok ", 30).group(1)
    nodes = re.findall(r"^(\w{8}) <Unnamed>", listing, re.M)
    for ph in dict.fromkeys(nodes):
        m.send(f'{ph} {setter} execute " {name}" device-name device-end\r')
        m.expect(r"ok ", 30)
    m.send("device-end\r")
    m.expect(r"ok ", 30)
    m.snap(f"named {len(set(nodes))} unnamed SBus node(s)")


def login(m, prompt=r"console login:", timeout=1800, password=""):
    """Wait for the login prompt, answering Solaris's first-boot questions on the way (the root
    password they ask for: `password`, none by default), and log in as root with `password`.

    Solaris 2.3 asks in its older style, one screen per prompt ("What is your root password?", then
    "Please re-enter your root password."), and its first login then insists on a new password
    ("Choose a new password."): `password` again, twice."""
    form = r"create a root password"
    old = r"What is your root password\?"
    i = m.expect_any([form, r"Press Return to continue", prompt, old], timeout)
    while i != 2:
        if i == 3:
            m.quiet(2, 120)
            m.snap("root password")
            m.send(password + "\r")
            m.expect(r"re-enter your root password", 120)
            m.quiet(2, 120)
            m.send(password + "\r")
            i = m.expect_any([form, r"(?!)", prompt, old], timeout)
            continue
        if i == 1:
            m.snap("press return")
            m.send("\r")
            i = m.expect_any([form, r"Press Return to continue", prompt], timeout)
            continue
        # sysidroot draws its whole form at once ("Root password:", "Press Return to continue.",
        # "Re-enter your root password."), so the prompts in the output say nothing about where the
        # cursor is: wait for the form to settle and type the password twice, then look only for
        # what comes after the form (a mismatch draws it again). The field doesn't echo.
        m.snap("root password")
        for _ in range(2):
            m.quiet(2, 120)
            m.send(password + "\r")
        i = m.expect_any([form, r"System identification is completed", prompt, old], timeout)
        if i == 1:
            i = m.expect_any([form, r"(?!)", prompt, old], timeout)
    m.snap("login prompt")
    if _login.answer(m, "root", password, [r"#\s*$", r"New password:\s*$"], prompt,
                     password_prompt=r"Password:\s*$") == 1:
        m.snap("new password")
        m.send(password + "\r")
        m.expect(r"Re-enter new\s+password:\s*$", 60)
        m.send(password + "\r")
        m.expect(r"#\s*$", 120)


def power_off(m, command):
    """Shut the guest down with `command` ("halt", "init 5") and end QEMU. OpenBIOS powers the machine
    off; the Sun PROMs stop at `ok` ("Program terminated"), so QEMU is told to quit there. Solaris
    2.3's `init 5` reboots ("rebooting..."); the Sun PROM then fails its network boot and stops at
    `ok` too, OpenBIOS starts again (its banner), and QEMU is told to quit there. After Solaris
    2.1's, 2.2's and 2.3's `init 5` Sun's 600MP PROM prints `Rebooting with command: -a`, boots the
    disk and stops at the boot program's `Enter filename` question, before the kernel: QEMU is told
    to quit there."""
    m.send(f"sync; {command}\r")
    try:
        i = m.expect_any([r"power off|Power down", r"Program terminated|rebooting\.\.\."], 600)
    except QemuDied:
        if m.proc.returncode == 0:  # powered off before the message was read
            m.log("QEMU exited with 0")
            return
        raise
    if i == 1:
        m.expect(SUN_PROM_OK + r"|Welcome to OpenBIOS|Enter filename \[", 300)
        m.snap("PROM prompt after shutdown")
        m.stop()
        return
    m.wait_exit(300)


# An SVR4 admin file for `pkgadd -n -a <file>` that asks nothing (Solaris 2.x keys): instances are
# overwritten, no check stops the add, and each package goes where its own BASEDIR says
# (basedir=default; SUNWaudmo's is /, so its files land in /usr/demo). solaris-post-install.py,
# solaris-packages.py and solaris-tcx-packages.py use it.
PKGADD_ADMIN = ["mail=", "instance=overwrite", "partial=nocheck", "runlevel=nocheck", "idepend=nocheck",
                "rdepend=nocheck", "space=nocheck", "setuid=nocheck", "conflict=nocheck", "action=nocheck",
                "basedir=default"]

# A root login on ttya while the console is on a framebuffer (solaris-tcx-packages.py TTYA_LOGIN,
# solaris-framebuffer.py): /etc/ttya-login runs ttymon on /dev/term/a only when `prtconf -F` names a
# console framebuffer (with the console on ttya it would fight the console for the port), from
# /etc/inittab, and /etc/default/login's CONSOLE= is commented out so root may log in there.
TTYA_LOGIN_SCRIPT = ["#!/bin/sh", "/usr/sbin/prtconf -F >/dev/null 2>&1 || exec sleep 99999999",
                     'exec /usr/lib/saf/ttymon -g -h -p "ttya login: " -d /dev/term/a -l 9600']
TTYA_LOGIN_INITTAB = "ta:234:respawn:/etc/ttya-login"
