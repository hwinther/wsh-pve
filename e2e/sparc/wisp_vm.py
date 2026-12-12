"""`wsh-lab wisp-vm`: wisp, the tiny test system of wsh-pve (e2e/wisp), in a PVE VM on this node.

    wsh-lab wisp-vm x86_64 --vmid 900                 the wisp shell (the wisp-test kit's kernel) on serial
    wsh-lab wisp-vm sparc32 --vmid 901 --tier fb      the framebuffer kernel, the shell still on serial
    wsh-lab wisp-vm sparc32 --vmid 902 --doom --start Freedoom in fbDOOM: Console in the web UI to play
    wsh-lab wisp-vm x86_64 --doom --game freedoom2 --sound --start         Phase 2 with sound effects
    wsh-lab wisp-vm sparc32 --games --start           the games disk and the shell: games, play <name>
    wsh-lab wisp-vm x86_64 --play wshdemo-sound --sound --start            wshdemo with its music
    wsh-lab wisp-vm x86_64 --doom --sound --display dbus --dbus-display-uids 100000   for a streaming server
    wsh-lab wisp-vm stop|start|destroy --vmid 902

It downloads the published files with SHA-256 checks into a directory of its own (/var/lib/wsh-lab/wisp):
the `wisp-test-kit` release (the tier-1 kernels), the `wisp-fb` release (kernel-fb, the static fbdoom and,
once published there, wshdemo per architecture) and Freedoom's own release (by the pinned URL and SHA-256
of e2e/wisp/doom/fetch.py). --doom, --games and --play build the games disk for the VM's architecture with
gamesdisk.py, the layout e2e/wisp/games.py builds with (needs squashfs-tools): a squashfs with
fbdoom-<arch>, freedoom1.wad and freedoom2.wad, a play, sound and timedemo response file per game,
wshdemo-<arch> when the release has it, Freedoom's licence, the shell's manifest games.txt and a
README.txt. It is imported as the VM's first disk. --doom starts fbDOOM (--game picks freedoom1, the
default, or freedoom2), --play NAME any entry of games.txt (`wshdemo`, `freedoom2-demo`, ...), and --games
the shell; when the game ends, PID 1's shell comes up (wisp_after=shell) on the Console and on serial,
where `games` lists the entries and `play <name>` starts one. The kernel is booted with
`args: -kernel ... -append ...` (root only, as for the lab's prom_env), from a copy kept per VM, so a later
release doesn't change an existing VM.

The VM uses the machine's PVE profile: pc (x86_64), SS-5 with OpenBIOS (sparc32), sun4u (sparc64) and virt
(aarch64). The shell VM has `vga: serial0`, so the web UI's Console is the serial shell; --tier fb and
--doom have the machine's framebuffer (std, cg3 or tcx) on the noVNC Console and its keyboard (virt: a
virtio keyboard; sun4u: its PS/2 keyboard and mouse through `-prom-env ps2-mouse?=true` in `args` when the
node's openbios-sparc64 has that option, pve-qemu-kvm 11.1.3-4+wsh15 and later, else a virtio keyboard).

--sound gives a framebuffer VM the machine's sound device (`audio0`: AC97 on pc and virt, the SS-5's
built-in cs4231; qemu-server has no audio0 on sun4u) and starts fbDOOM with the sound response file
(`-nomusic`: OSS sound effects, no music); an entry that plays sound (`<name>-sound`) needs it. The
audio driver is `dbus` with the D-Bus display, else `none`
(the noVNC console carries no sound, and `spice` needs a SPICE display); --audio-driver picks another one
(`wav`, `pa`, ...). --display dbus (or MODEL,dbus) adds QEMU's D-Bus display next to the VNC console
(`vga: <model>,display=dbus`), for a streaming server on the node such as Wolf; --dbus-display-uids lets
the uids of an unprivileged container (its root uid on the node) use the VM's bus.

It never touches an existing VMID, and stop/start/destroy only act on VMs it made (tag wsh-lab-wisp).
"""
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

RELEASES = "https://github.com/hwinther/wsh-pve/releases/download"
KIT = "wisp-test-kit.tar.xz"
# Freedoom 0.13.0, as e2e/wisp/doom/fetch.py pins it (tests/test_wisp_vm.py checks they agree)
FREEDOOM_VERSION = "0.13.0"
FREEDOOM_URL = (f"https://github.com/freedoom/freedoom/releases/download/v{FREEDOOM_VERSION}/"
                f"freedoom-{FREEDOOM_VERSION}.zip")
FREEDOOM_SHA = "3f9b264f3e3ce503b4fb7f6bdcb1f419d93c7b546f4df3e874dd878db9688f59"
DIR = "/var/lib/wsh-lab/wisp"
TAG = "wsh-lab-wisp"
ARCHES = ("x86_64", "sparc32", "sparc64", "aarch64")
ACTIONS = ("start", "stop", "destroy")
# sun4u's PS/2 keyboard and mouse on the EBus 8042: Linux's sparc i8042 probe needs the mouse child that
# OpenBIOS 0035 adds with this option (in pve-qemu-kvm 11.1.3-4+wsh15 and later; off by default, since
# Debian 7's Linux 3.2 panics once that probe succeeds, so only wisp's VMs set it). qemu-server has no
# option for OpenBIOS variables: they go into `args` like -kernel (QEMU finds -bios in /usr/share/kvm).
PS2_OPTION = "ps2-mouse?"
SPARC64_FIRMWARE = "/usr/share/kvm/openbios-sparc64"



def load_gamesdisk():
    """The games disk's layout, gamesdisk.py: next to this file in the wsh-lab package, in e2e/wisp in the
    repository (loaded by its path, so e2e/wisp's other modules stay off sys.path)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "gamesdisk.py"), os.path.join(here, os.pardir, "wisp", "gamesdisk.py")):
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("gamesdisk", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise ImportError("gamesdisk.py is neither next to wisp_vm.py nor in ../wisp")


class _NoGamesDisk:
    """Stands in for gamesdisk.py where it isn't installed (lab.py in the sparc lab and MCP images, which
    copy e2e/sparc only): lab.py and the plain wisp-vm still work, the games disk says why it can't."""

    def __init__(self, reason):
        self.reason = reason

    def __getattr__(self, name):
        raise WispError(f"the games disk needs {self.reason}")


try:
    gamesdisk = load_gamesdisk()
except ImportError as e:
    gamesdisk = _NoGamesDisk(str(e))
GAMES = {} if isinstance(gamesdisk, _NoGamesDisk) else gamesdisk.GAMES  # {game: (WAD, title)}

# Per architecture: the PVE profile (pvesh create options without disk and display), the kernel console,
# the framebuffer displays the profile takes (the first is the default), the data disk's drive (the
# guest's first disk, sda), the extra QEMU devices for the keyboard, the sound device qemu-server's
# audio0 takes there (None: no audio0) and, on sun4u, whether the machine's PS/2 keyboard and mouse can
# take the keyboard's place (PS2_OPTION, when the firmware has it).
MACHINES = {
    "x86_64": {"profile": {"ostype": "l26", "machine": "pc", "memory": 256, "cores": 1},
               "console": "ttyS0", "displays": ("std",), "disk": "ide0", "devices": (), "audio": "AC97"},
    "sparc32": {"profile": {"arch": "sparc", "machine": "SS-5", "bios": "openbios-sparc32", "memory": 128,
                            "ostype": "other"},
                "console": "ttyS0", "displays": ("cg3", "tcx"), "disk": "scsi0", "devices": (),
                # the SS-5's built-in CS4231 (playback needs pve-qemu-kvm 11.1.3-4+wsh12 or later)
                "audio": "cs4231"},
    "sparc64": {"profile": {"arch": "sparc64", "machine": "sun4u", "bios": "openbios-sparc64", "memory": 256,
                            "ostype": "other"},
                "console": "ttyS0", "displays": ("std",), "disk": "ide0",
                # the EBus 8042's PS/2 keyboard and mouse with PS2_OPTION; with older firmware Linux
                # can't use them (no mouse child): a virtio keyboard on PCI instead
                "devices": ("virtio-keyboard-pci",), "ps2": True,
                # kernel-fb drives AC97 on sun4u, but qemu-server refuses audio0 there
                "audio": None},
    "aarch64": {"profile": {"arch": "aarch64", "machine": "virt", "memory": 256, "cores": 1,
                            "ostype": "l26", "scsihw": "virtio-scsi-pci"},
                "console": "ttyAMA0", "displays": ("std",), "disk": "scsi0",
                "devices": ("virtio-keyboard-pci",), "audio": "AC97"},
}
# qemu-server's audio0 drivers that need no SPICE display (`wav` records to
# /var/run/qemu-server/<vmid>-audio0.wav; `dbus` needs the D-Bus display)
AUDIO_DRIVERS = ("none", "wav", "alsa", "pa", "pipewire", "dbus")


class WispError(Exception):
    pass


def run(*cmd, check=True):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if check and r.returncode:
        raise WispError(f"{' '.join(map(str, cmd[:4]))}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def parse_sums(text):
    """{name: sha256} from `sha256sum` output (one file or many)."""
    sums = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            raise WispError(f"not a sha256sum line: {line!r}")
        sums[parts[1].strip().lstrip("*")] = parts[0]
    return sums


def read_source(source, name):
    """The bytes of `name` from a release URL or a local directory laid out like one."""
    if re.match(r"https?://", source):
        with urllib.request.urlopen(f"{source}/{name}", timeout=120) as r:
            return r.read()
    with open(os.path.join(source, name), "rb") as f:
        return f.read()


def fetch(source, name, dest, digest):
    """`name` from `source` into the directory `dest`, unless a copy with `digest` is there; checked."""
    path = os.path.join(dest, name)
    if os.path.exists(path) and sha256(path) == digest:
        return path
    os.makedirs(dest, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest, prefix=f".{name}.")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(read_source(source, name))
        if sha256(tmp) != digest:
            raise WispError(f"{name}: SHA-256 mismatch (want {digest})")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


def fetch_kit(source, directory, arch):
    """The wisp-test kit's tier-1 kernel for `arch` (the .tar.xz with its .sha256 beside it)."""
    want = parse_sums(read_source(source, f"{KIT}.sha256").decode()).get(KIT)
    if not want:
        raise WispError(f"{KIT}.sha256 doesn't name {KIT}")
    kit = fetch(source, KIT, os.path.join(directory, "kit"), want)
    out = os.path.join(directory, "kit", arch, "kernel")
    with tarfile.open(kit) as tar:
        member = tar.getmember(f"wisp-test-kit/{arch}/kernel")
        if not member.isfile():
            raise WispError(f"{KIT}: {member.name} is not a file")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with tar.extractfile(member) as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return out


def fetch_fb(source, directory, arch, doom=False):
    """kernel-fb-<arch> (and with doom fbdoom-<arch> and wshdemo-<arch>) from the wisp-fb release, checked by
    its SHA256SUMS. wshdemo-<arch> is None when the release doesn't have it (published before it did)."""
    sums = parse_sums(read_source(source, "SHA256SUMS").decode())
    paths = []
    for name in [f"kernel-fb-{arch}"] + ([f"fbdoom-{arch}"] if doom else []):
        if name not in sums:
            raise WispError(f"{name} is not in the wisp-fb release's SHA256SUMS")
        paths.append(fetch(source, name, os.path.join(directory, "fb"), sums[name]))
    if doom:
        name = f"{gamesdisk.WSHDEMO}-{arch}"
        paths.append(fetch(source, name, os.path.join(directory, "fb"), sums[name]) if name in sums else None)
    return paths


def fetch_freedoom(directory, source=None):
    """{name: path} of freedoom1.wad, freedoom2.wad and COPYING.txt (Freedoom's licence), from Freedoom's
    release by the pinned URL and SHA-256, or from a local copy of that zip (checked the same)."""
    dest = os.path.join(directory, "freedoom")
    if source and not source.endswith(".zip"):
        raise WispError(f"--wad {source}: the games disk needs both WADs and the licence, "
                        f"give a local freedoom-{FREEDOOM_VERSION}.zip")
    if source:
        archive = fetch(os.path.dirname(os.path.abspath(source)), os.path.basename(source), dest, FREEDOOM_SHA)
    else:
        archive = fetch(os.path.dirname(FREEDOOM_URL), os.path.basename(FREEDOOM_URL), dest, FREEDOOM_SHA)
    paths = {}
    with zipfile.ZipFile(archive) as z:
        for name in [wad for wad, _ in GAMES.values()] + ["COPYING.txt"]:
            paths[name] = os.path.join(dest, name)
            with z.open(f"freedoom-{FREEDOOM_VERSION}/{name}") as src, open(paths[name], "wb") as out:
                shutil.copyfileobj(src, out)
    return paths


def build_disk(work, arch, fbdoom, freedoom, wshdemo=None):
    """The games disk for `arch` (gamesdisk.py's layout and reproducible squashfs, as games.py builds it):
    fbdoom-<arch>, the WADs, the response files, wshdemo-<arch> when given, Freedoom's licence, games.txt
    and README.txt. `freedoom` is fetch_freedoom()'s."""
    if not shutil.which("mksquashfs"):
        raise WispError("the games disk is a squashfs made with mksquashfs: apt install squashfs-tools")
    wads = {game: freedoom[wad] for game, (wad, _) in GAMES.items()}
    root = gamesdisk.stage(os.path.join(work, "data"), {arch: fbdoom}, wads, freedoom["COPYING.txt"],
                           {arch: wshdemo} if wshdemo else None,
                           header="wisp games disk (made by wsh-lab wisp-vm with e2e/wisp/gamesdisk.py)")
    disk = os.path.join(work, "games.squashfs")
    run(*gamesdisk.squash_command(root, disk))
    return disk


def start_entry(doom=False, game="freedoom1", sound=False, play=None):
    """The name of the games.txt entry the VM starts: --play's, or with --doom the game's play entry (its
    -sound one with --sound); None to start at the shell."""
    if play:
        return play
    if doom:
        return f"{game}-sound" if sound else game
    return None


def find_entry(name, sound=False, wshdemo=True):
    """games.txt's entry called name, (name, program, arguments, description); refused when the disk won't
    have it (wshdemo: False when the wisp-fb release has no wshdemo-<arch>) or it plays sound without
    --sound."""
    item = gamesdisk.entry(name, wshdemo=wshdemo)
    if not item:
        names = ", ".join(e[0] for e in gamesdisk.entries(wshdemo=True))
        if gamesdisk.entry(name, wshdemo=True):
            raise WispError(f"--play {name}: the wisp-fb release has no {gamesdisk.WSHDEMO} for this architecture "
                            "yet (published before it had one); --doom and --games work")
        raise WispError(f"--play {name}: not on the games disk ({names})")
    if name.endswith("-sound") and not sound:
        raise WispError(f"--play {name} plays sound: add --sound (the machine's sound device)")
    return item


def append_line(arch, start=None, games=False, fps=False):
    """The kernel command line: the shell on serial, or with games the shell with the games disk (and the
    shell on the framebuffer's VT), or with start, a games.txt entry (name, program, arguments, ...),
    that entry from the games disk and the shell after it (wisp_after=shell). -fps goes after fbDOOM's
    response file, as PID 1 passes what follows `--` on."""
    line = f"console={MACHINES[arch]['console']} panic=-1"
    if start:
        _, program, arguments = start[:3]
        words = arguments.split() + (["-fps"] if fps and program == gamesdisk.FBDOOM else [])
        return (line + f" quiet wisp=run wisp_after=shell wisp_data=/dev/sda wisp_run=/data/{program}-{arch}"
                + (" -- " + " ".join(words) if words else ""))
    if games:
        return line + " wisp=shell wisp_data=/dev/sda"
    return line + " wisp=shell"


def firmware_has_ps2(path=None):
    """Whether the node's openbios-sparc64 (SPARC64_FIRMWARE) knows PS2_OPTION (OpenBIOS 0035; older
    firmware ignores it)."""
    try:
        with open(path or SPARC64_FIRMWARE, "rb") as f:
            return PS2_OPTION.encode() in f.read()
    except OSError:
        return False


def vm_args(arch, kernel, fb=False, ps2=False, start=None, games=False, fps=False):
    """The VM's `args`: -kernel and -append, and for the framebuffer the keyboard: sun4u's PS/2 keyboard
    and mouse with `ps2` (the OpenBIOS option), else the extra device where the machine needs one."""
    words = ["-kernel", kernel, "-append", append_line(arch, start, games, fps)]
    if fb or games or start:
        if ps2 and MACHINES[arch].get("ps2"):
            words += ["-prom-env", f"{PS2_OPTION}=true"]
        else:
            for device in MACHINES[arch]["devices"]:
                words += ["-device", device]
    return " ".join(shlex.quote(w) for w in words)


def ps2_input(arch, fb, doom=False):
    """Whether the VM gets sun4u's PS/2 keyboard and mouse: a framebuffer VM on a node whose firmware
    has PS2_OPTION."""
    return bool(MACHINES[arch].get("ps2")) and (fb or doom) and firmware_has_ps2()


def parse_display(arch, display):
    """(model, dbus) from --display: a framebuffer model of the machine, `dbus`, or both (`tcx,dbus`)."""
    m = MACHINES[arch]
    words = [w for w in (display or "").split(",") if w]
    dbus = "dbus" in words
    models = [w for w in words if w != "dbus"]
    if len(models) > 1 or words.count("dbus") > 1:
        raise WispError(f"--display {display}: one model and/or dbus")
    model = models[0] if models else m["displays"][0]
    if model not in m["displays"]:
        raise WispError(f"{arch}: display {model} isn't one of {', '.join(m['displays'])} (or dbus)")
    return model, dbus


def parse_uids(uids):
    """qemu-server's dbus-display-uids (`uid;uid`) from a comma or semicolon separated list."""
    words = [w for w in re.split(r"[;, ]+", uids or "") if w]
    for w in words:
        if not re.fullmatch(r"\d+", w):
            raise WispError(f"--dbus-display-uids: {w!r} is not a uid")
    return ";".join(words)


def audio_option(arch, dbus=False, driver=None):
    """qemu-server's audio0 for the machine's sound device: the driver `driver`, by default dbus with the
    D-Bus display, else none (the device is there, the sound goes nowhere: noVNC carries none, and spice
    needs a SPICE display, which the framebuffers aren't)."""
    m = MACHINES[arch]
    if not m["audio"]:
        raise WispError(f"{arch}: --sound: qemu-server has no audio0 on {m['profile']['machine']}")
    if driver is None:
        driver = "dbus" if dbus else "none"
    if driver not in AUDIO_DRIVERS:
        raise WispError(f"--audio-driver {driver}: one of {', '.join(AUDIO_DRIVERS)} (spice needs a SPICE "
                        "display)")
    if driver == "dbus" and not dbus:
        raise WispError("--audio-driver dbus needs the D-Bus display (--display dbus)")
    return f"device={m['audio']},driver={driver}"


def vm_params(arch, vmid, kernel, display=None, fb=False, doom=False, disk=None, storage="local",
              name=None, kvm=None, ps2=None, game="freedoom1", sound=False, fps=False, audio_driver=None,
              uids=None, games=False, play=None, wshdemo=True):
    """The options for `pvesh create /nodes/<node>/qemu` (`ps2` None: ps2_input()). doom, games and play
    give the VM the games disk; wshdemo: whether it has wshdemo-<arch>."""
    m = MACHINES[arch]
    name_ = start_entry(doom, game, sound, play)
    start = find_entry(name_, sound, wshdemo) if name_ else None
    games = bool(games or start)
    fb = fb or games
    if fps and not (start and start[1] == gamesdisk.FBDOOM):
        raise WispError("--fps is fbDOOM's: it needs --doom (or --play of a freedoom entry)")
    if ps2 is None:
        ps2 = ps2_input(arch, fb)
    p = dict(m["profile"])
    dbus = False
    if fb:
        model, dbus = parse_display(arch, display)
        p["vga"] = f"{model},display=dbus" if dbus else model
    else:
        if display or sound or uids:
            raise WispError("--display, --sound and --dbus-display-uids need a framebuffer (--tier fb or --doom)")
        p["vga"] = "serial0"  # the web UI's Console is the serial shell
    if sound:
        p["audio0"] = audio_option(arch, dbus, audio_driver)
    elif audio_driver:
        raise WispError("--audio-driver needs --sound")
    if uids:
        if not dbus:
            raise WispError("--dbus-display-uids needs the D-Bus display (--display dbus)")
        p["dbus-display-uids"] = parse_uids(uids)
    p["serial0"] = "socket"
    if arch == "x86_64":
        p["kvm"] = 1 if (os.path.exists("/dev/kvm") if kvm is None else kvm) else 0
    if disk:
        p[m["disk"]] = f"{storage}:0,import-from={disk},format=raw"
    if start:
        kind = "doom" if start[1] == gamesdisk.FBDOOM else start[1]
        what = f"{start[3]} (play {start[0]})"
    else:
        kind = "games" if games else "fb" if fb else "shell"
        what = "wisp with the games disk" if games else f"wisp {kind}"
    p.update(vmid=vmid, name=name or f"wisp-{arch.replace('_', '-')}-{kind}", tags=TAG,
             description=f"{what} VM ({arch}{', sound' if sound else ''}), made by wsh-lab wisp-vm",
             args=vm_args(arch, kernel, fb, ps2, start, games, fps))
    return p


def node():
    return socket.gethostname().split(".")[0]


def pvesh_get(path, **params):
    args = [x for k, val in params.items() for x in (f"--{k}", val)]
    return json.loads(run("pvesh", "get", path, *args, "--output-format", "json") or "null")


def vm_exists(vmid):
    if os.path.exists(f"/etc/pve/qemu-server/{vmid}.conf") or os.path.exists(f"/etc/pve/lxc/{vmid}.conf"):
        return True
    return any(str(r.get("vmid")) == str(vmid) for r in pvesh_get("/cluster/resources", type="vm") or [])


def ours(vmid):
    """Whether VM `vmid` is one wisp-vm made (its tag)."""
    conf = run("qm", "config", vmid, check=False)
    tags = re.search(r"(?m)^tags: (.*)$", conf)
    return bool(tags) and TAG in re.split(r"[;, ]", tags.group(1))


def create(a):
    if a.vmid is None:
        a.vmid = int(run("pvesh", "get", "/cluster/nextid"))
    if vm_exists(a.vmid):
        raise WispError(f"VM {a.vmid} exists already; wisp-vm never touches an existing VMID")
    if a.node and a.node != node():
        raise WispError(f"--node {a.node}: run wisp-vm on that node (the kernel and disk are files on the node "
                        f"running it, {node()})")
    games = a.doom or a.games or bool(a.play)
    fb = a.tier == "fb" or games
    if a.doom and a.play:
        raise WispError("--doom starts fbDOOM, --play NAME the entry NAME: one of them")
    # the options' checks before any download
    options = dict(game=a.game, sound=a.sound, fps=a.fps, audio_driver=a.audio_driver, uids=a.dbus_display_uids,
                   games=a.games, play=a.play)
    vm_params(a.arch, a.vmid, "/", a.display, fb, a.doom, None, a.storage, a.name, ps2=False, **options)
    directory = a.dir
    if fb:
        files = fetch_fb(a.fb_from, directory, a.arch, games)
        kernel = files[0]
    else:
        kernel = fetch_kit(a.kit_from, directory, a.arch)
    print(f"{os.path.basename(kernel)}: SHA-256 checked, in {os.path.dirname(kernel)}")
    vm_dir = os.path.join(directory, f"vm-{a.vmid}")
    if os.path.exists(vm_dir):
        shutil.rmtree(vm_dir)  # left by a VM of this number that is gone (checked above)
    os.makedirs(vm_dir)
    with tempfile.TemporaryDirectory(dir=directory) as work:
        try:
            vm_kernel = os.path.join(vm_dir, "kernel")
            shutil.copyfile(kernel, vm_kernel)
            disk = None
            wshdemo = None
            if games:
                wshdemo = files[2]
                if not wshdemo:
                    print(f"the wisp-fb release has no {gamesdisk.WSHDEMO}-{a.arch} yet: the games disk without it")
                # refused here, before the disk is built, when --play names wshdemo and the release has none
                vm_params(a.arch, a.vmid, "/", a.display, fb, a.doom, None, a.storage, a.name, ps2=False,
                          wshdemo=bool(wshdemo), **options)
                disk = build_disk(work, a.arch, files[1], fetch_freedoom(directory, a.wad), wshdemo)
                print(f"games disk: fbdoom-{a.arch}, freedoom1.wad, freedoom2.wad, response files"
                      f"{f', {gamesdisk.WSHDEMO}-{a.arch}' if wshdemo else ''}, games.txt "
                      f"({os.path.getsize(disk)} bytes)")
            ps2 = ps2_input(a.arch, fb)
            if MACHINES[a.arch].get("ps2") and fb and not ps2:
                print(f"{SPARC64_FIRMWARE} has no {PS2_OPTION} option (pve-qemu-kvm older than 11.1.3-4+wsh15): "
                      "a virtio keyboard instead of the PS/2 keyboard and mouse")
            params = vm_params(a.arch, a.vmid, vm_kernel, a.display, fb, a.doom, disk, a.storage, a.name,
                               ps2=ps2, wshdemo=bool(wshdemo), **options)
            run("pvesh", "create", f"/nodes/{node()}/qemu", *[x for k, v in params.items() for x in (f"--{k}", v)])
        except BaseException:
            shutil.rmtree(vm_dir, ignore_errors=True)
            raise
    extra = "".join(f", {k} {params[k]}" for k in ("audio0", "dbus-display-uids") if k in params)
    print(f"VM {a.vmid} ({params['name']}) created: vga {params['vga']}{extra}, args {params['args']}")
    if a.start:
        run("qm", "start", a.vmid)
        print(f"VM {a.vmid} started")
    if a.doom:
        print(f"Console (noVNC) in the web UI to play {GAMES[a.game][1]}; ` toggles the FPS overlay, "
              "Backspace quits to wisp's shell: games lists the games, play <name> starts one, poweroff stops "
              "the VM")
    elif a.play:
        print(f"Console (noVNC) in the web UI: {a.play}; when it ends, wisp's shell: games lists the games, "
              "play <name> starts one, poweroff stops the VM")
    elif games:
        print("Console (noVNC) in the web UI: wisp's shell (also on serial, qm terminal); games lists the games, "
              "play <name> starts one, poweroff stops the VM")
    elif fb:
        print(f"the shell is on serial (qm terminal {a.vmid}, or xterm.js); the framebuffer on the Console")
    else:
        print(f"the shell is on the Console (serial, xterm.js) or qm terminal {a.vmid}")
    return 0


def action(a):
    if a.vmid is None:
        raise WispError(f"{a.what} needs --vmid")
    if not vm_exists(a.vmid):
        raise WispError(f"no VM {a.vmid}")
    if not ours(a.vmid):
        raise WispError(f"VM {a.vmid} has no {TAG} tag: wisp-vm only acts on VMs it made")
    if a.what == "start":
        run("qm", "start", a.vmid)
    elif a.what == "stop":
        run("qm", "stop", a.vmid)
    else:
        run("qm", "stop", a.vmid, check=False)
        run("qm", "destroy", a.vmid, "--purge", "--destroy-unreferenced-disks", "1")
        shutil.rmtree(os.path.join(a.dir, f"vm-{a.vmid}"), ignore_errors=True)
    print(f"VM {a.vmid}: {a.what}")
    return 0


def cmd_wisp_vm(a):
    if a.what in ARCHES:
        a.arch = a.what
    if not shutil.which("qm"):
        sys.exit("wsh-lab wisp-vm runs on the PVE node (qm and pvesh), as root")
    try:
        return create(a) if a.what in ARCHES else action(a)
    except (WispError, OSError, tarfile.TarError, zipfile.BadZipFile, KeyError) as e:
        sys.exit(f"wisp-vm: {e}")


def add_commands(sub):
    w = sub.add_parser("wisp-vm", help="wisp (the tiny test system) or Freedoom in a new PVE VM (on the node, as root)",
                       description=__doc__.split("\n\n")[0])
    w.add_argument("what", choices=ARCHES + ACTIONS, help="an architecture to create a VM for, or an action")
    w.add_argument("--vmid", type=int, help="the new VM's ID (default: the next free one); the VM for an action")
    w.add_argument("--tier", choices=("shell", "fb"), default="shell",
                   help="shell: the kit's tier-1 kernel (default); fb: the framebuffer kernel")
    w.add_argument("--doom", action="store_true",
                   help="the games disk (fbDOOM, both Freedoom games, wshdemo) and start fbDOOM; the shell comes "
                        "up when it ends (implies --tier fb)")
    w.add_argument("--game", choices=tuple(GAMES) or None, default="freedoom1",
                   help="with --doom: the game it starts, freedoom1 (Phase 1, default) or freedoom2 (Phase 2)")
    w.add_argument("--games", action="store_true",
                   help="the games disk and start at wisp's shell (games, play <name>; implies --tier fb)")
    w.add_argument("--play", metavar="NAME",
                   help="the games disk and start its entry NAME (games.txt: wshdemo, wshdemo-sound, freedoom2-demo, "
                        "...); the shell comes up when it ends (implies --tier fb)")
    w.add_argument("--fps", action="store_true", help="with --doom: start with the FPS overlay on")
    w.add_argument("--sound", action="store_true",
                   help="with --tier fb/--doom: the machine's sound device (audio0: AC97, sparc32 cs4231; not "
                        "sparc64) and fbDOOM's sound effects (-nomusic instead of -nosound)")
    w.add_argument("--audio-driver", choices=AUDIO_DRIVERS,
                   help="with --sound: audio0's driver (none, or dbus with --display dbus; wav records to "
                        "/var/run/qemu-server/<vmid>-audio0.wav)")
    w.add_argument("--display",
                   help="with --tier fb/--doom: the model (sparc32 cg3, the default, or tcx), dbus for QEMU's "
                        "D-Bus display next to VNC (vga: <model>,display=dbus), or both (tcx,dbus)")
    w.add_argument("--dbus-display-uids", metavar="UIDS",
                   help="with --display dbus: host uids that may use the VM's D-Bus display besides root and "
                        "wsh-display, such as an unprivileged streaming container's root (comma separated)")
    w.add_argument("--node", help="the node (must be this one: the files live on it)")
    w.add_argument("--storage", default="local", help="storage for the data disk (local)")
    w.add_argument("--name", help="VM name (wisp-<arch>-<shell|fb|doom>)")
    w.add_argument("--start", action="store_true", help="start the VM after creating it")
    w.add_argument("--dir", default=DIR, help=f"where the downloads and the VMs' kernels go ({DIR})")
    w.add_argument("--kit-from", default=f"{RELEASES}/wisp-test-kit",
                   help="the wisp-test-kit release, or a directory with wisp-test-kit.tar.xz and its .sha256")
    w.add_argument("--fb-from", default=f"{RELEASES}/wisp-fb",
                   help="the wisp-fb release, or a directory with its files and SHA256SUMS")
    w.add_argument("--wad", help=f"a local freedoom-{FREEDOOM_VERSION}.zip (checked against the pin) instead of "
                                 "the download")


COMMANDS = {"wisp-vm": cmd_wisp_vm}
