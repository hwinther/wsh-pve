"""Install a named target (targets.py) into a new PVE VM, on the PVE node, as root:

    lab.py install sol26-ss5 --vmid 120 [--storage local] [--media-storage local] [--bridge vmbr0]
        [--name NAME] [--root-password PW] [--user NAME [--user-password PW]] [--hostname H] [--ip A]
        [--disk-size 3G|9G|100G] [--layout NAME=SIZE,...|single] [--data-disk GIB [--data-mount /data|/usr/local]]
        [--post-install BUNDLE [--local-env]] [--packages PKG[,PKG...]] [--vga cg3|tcx|cg6|cg14|ati [--dbus-display]]
        [--script FILE [--script FILE ...] [--script-timeout S]]
        [--check [--export DIR]] [--template] [--keep-on-failure] [--allow-untested-media] [--timeout S] [--out DIR]
    lab.py boot-test sol26-ss5 --disk /mnt/os/disks/install-sol26-ss5.raw --vmid 121 [--keep] [--out DIR]
    lab.py targets [--json]
    lab.py media [<target>] [--storage local | --dir DIR] [--no-checksum]
    lab.py media <target> --convert SOURCE [--storage local | --dir DIR]

`install` (1) checks that the target's media are on the storage under their expected names with the
tested size and sha256 and that the target's Sun boot PROM, if it has one, is on the node, (2)
refuses a VMID that exists anywhere in the cluster, (3) creates the VM
through the API (`pvesh create`) with the target's profile, a disk (Sun-labelled where the installer
needs it) and the media in their drives, (4) runs the install method (targets.py, "method") against
it in attach mode (lab.run_scenario with --pve), (5) ejects the media, sets the boot order to the
disk, boots once to set the root password, write /etc/wsh-lab-target and add the optional user, and
powers off, (5a) with --post-install and --packages adds packages (--packages: the target's own
install CD back in its drive for one boot, MediaPackages), (5b) with --script runs the user's own
scripts in the guest, once, as root (UserScripts, guest_scripts.py), (6) with --check boots again and logs in
with the documented password and checks the marker, (6a) with --vga moves the console to a
framebuffer (Framebuffer: a reconfigure boot, /dev/fb, dtlogin), (7) writes the login details and target metadata into the VM's description, (8) with
--template converts it to a template, and prints a summary. The evidence of every phase (serial log,
steps with screenshots, recordings) is in --out. On a failure the VM is destroyed, or with
--keep-on-failure stopped and kept with "FAILED" in its description; the exit code is 1.

With --export DIR (needs --check, the target's default install), a passing install's first disk is
copied to DIR/install-<target>.raw with install-<target>.json (what made it) beside it, replacing the
previous ones only when complete. `boot-test` creates a VM with the target's profile from a copy of
that disk (`import-from`: the stored disk is only read), boots it through PVE, runs the target's check
(the --check boot: login, marker, state) and destroys the VM: minutes instead of the install's hours.
"""
import datetime
import errno
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

import answer_media
import disk_layout
import guest_scripts
import lab
import sunlabel
import targets
from guest_scripts import solaris_cd

HERE = os.path.dirname(os.path.abspath(__file__))
SCENARIOS = os.path.join(HERE, "scenarios")
# What --root-password and --user-password may be: typed on a console and kept in the VM's
# description, so plain characters only; Solaris 2.x uses the first 8.
PASSWORD = re.compile(r"[A-Za-z0-9._@%+=,-]{1,8}")
USERNAME = re.compile(r"[a-z][a-z0-9]{0,7}")


class InstallFailed(Exception):
    pass


def run(*cmd, check=True):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if check and r.returncode:
        raise InstallFailed(f"{' '.join(map(str, cmd[:4]))}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


def pvesh_get(path, **params):
    args = [x for k, val in params.items() for x in (f"--{k}", val)]
    return json.loads(run("pvesh", "get", path, *args, "--output-format", "json") or "null")


def node():
    return socket.gethostname().split(".")[0]


# --- media ----------------------------------------------------------------------------------------

_SHA256 = {}


def sha256(path):
    """The file's sha256, computed once per file, size and time (a medium may be looked at twice)."""
    st = os.stat(path)
    key = (os.path.realpath(path), st.st_size, st.st_mtime_ns)
    if key not in _SHA256:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        _SHA256[key] = h.hexdigest()
    return _SHA256[key]


class NoFloppyContent(InstallFailed):
    pass


def all_storage_content():
    """{storage: set of content types} from /etc/pve/storage.cfg (via the API)."""
    return {s["storage"]: set(s.get("content", "").split(",")) for s in pvesh_get("/storage") or []}


def storage_content(storage):
    """The content types of one storage, or None when the node can't say."""
    try:
        return all_storage_content().get(storage)
    except InstallFailed:
        return None


def find_medium(name, storage=None, directory=None):
    """(volume ID or None, local path or None) of the medium `name`: on a PVE storage (its content of
    the medium's type) or, with `directory`, as `<dir>/<name>` or `<dir>/<lab path>`. On a storage
    without a volume of that name, a volume of the medium's size and sha256 under any other name is it
    (a mirror storage's `Solaris__2.6__solaris_2.6_598_sparc.iso`, a renamed upload)."""
    med = targets.MEDIA[name]
    if directory:
        for rel in (name, med["lab"]):
            if os.path.isfile(os.path.join(directory, rel)):
                return None, os.path.join(directory, rel)
        return None, None
    if med["content"] == "floppy":
        types = storage_content(storage)
        if types is not None and "floppy" not in types:
            others = [s for s, t in all_storage_content().items() if "floppy" in t]
            raise NoFloppyContent(
                f"storage {storage} doesn't have the 'floppy' content type (it has {','.join(sorted(types))}): "
                f"enable it with `pvesm set {storage} --content {','.join(sorted(types | {'floppy'}))}`"
                + (f", or use --media-storage/--storage {' or '.join(others)}" if others else
                   "; no storage on this node has it"))
    try:
        content = pvesh_get(f"/nodes/{node()}/storage/{storage}/content", content=med["content"])
    except InstallFailed as e:
        raise InstallFailed(f"storage {storage}: {e} (does it exist and hold {med['content']} content?)")
    volid = f"{storage}:{med['content']}/{name}"
    if any(c.get("volid") == volid for c in content or []):
        return volid, run("pvesm", "path", volid)
    return find_by_checksum(med, content)


def find_by_checksum(med, content):
    """(volume ID, path) of the first volume in `content` (a storage's content list) with the medium's
    size and sha256, or (None, None). Only volumes of the right size are read."""
    for c in content or []:
        if c.get("size") != med["size"] or not c.get("volid"):
            continue
        try:
            path = run("pvesm", "path", c["volid"])
            if sha256(path) == med["sha256"]:
                return c["volid"], path
        except (InstallFailed, OSError):
            continue
    return None, None


def check_media(names, storage=None, directory=None, checksum=True):
    """One row per medium: name, volid, path, size, sha256, state ("ok", "missing", "size differs",
    "checksum differs", "not checked") and ok (the medium is the tested one)."""
    rows = []
    for name in names:
        med = targets.MEDIA[name]
        note = None
        try:
            volid, path = find_medium(name, storage, directory)
        except NoFloppyContent as e:
            volid, path, note = None, None, str(e)
        row = {"name": name, "volid": volid, "path": path, "content": med["content"], "size": None,
               "sha256": None, "state": "no floppy storage" if note else "missing", "ok": False, "note": note}
        if path:
            row["size"] = os.path.getsize(path)
            if row["size"] != med["size"]:
                row["state"] = "size differs"
            elif not checksum:
                row["state"] = "not checked"
            else:
                row["sha256"] = sha256(path)
                row["ok"] = row["sha256"] == med["sha256"]
                row["state"] = "ok" if row["ok"] else "checksum differs"
        rows.append(row)
    return rows


# --- the Sun boot PROM --------------------------------------------------------------------------------

# Where QEMU on the node looks for firmware (pve-qemu-kvm's data directory)
FIRMWARE_DIR = "/usr/share/kvm"


def missing_prom(target, firmware_dir=FIRMWARE_DIR):
    """The target's firmware when it is a Sun PROM (any `bios` but OpenBIOS) that isn't in firmware_dir,
    else None. pve-qemu-kvm has them, but not a build without submodules/sparc or one from before it had
    this PROM, and without it `qm start` fails."""
    bios = targets.TARGETS[target].get("profile", {}).get("bios")
    if not bios or bios.startswith("openbios-") or os.path.isfile(os.path.join(firmware_dir, bios)):
        return None
    return bios


def without_prom(target):
    """The automated targets that install the same media on the same architecture without a Sun PROM."""
    def key(t):
        return t.get("profile", {}).get("arch"), [m["name"] for m in t.get("media", [])]

    def openbios(t):
        return t.get("profile", {}).get("bios", "").startswith("openbios-")

    return [name for name, t in targets.TARGETS.items()
            if t["status"] == "automated" and openbios(t) and key(t) == key(targets.TARGETS[target])]


def check_prom(target, firmware_dir=None):
    """Refuses a target whose Sun PROM isn't on the node, before a VM is created that can't start."""
    firmware_dir = firmware_dir or FIRMWARE_DIR
    prom = missing_prom(target, firmware_dir)
    if not prom:
        return
    others = without_prom(target)
    raise InstallFailed(
        f"{target} starts with the Sun boot PROM {prom}, and {firmware_dir}/{prom} is not on this node: upgrade"
        " pve-qemu-kvm (wsh-pve's has it in newer versions), or install your own copy with"
        f" `wsh-sun-proms install --source <your PROM source> {prom}`"
        + (f"; the same media install without a Sun PROM as {' or '.join(others)}" if others else ""))


def convert_medium(name, source, dest, checksum=True):
    """Write the medium `name` (a MEDIA entry with "from") to the file `dest` from `source`, the medium
    it is made from: refuses a source of another size, or with `checksum` another sha256, and removes a
    result whose sha256 isn't the tested one. Returns the result's sha256."""
    med = targets.MEDIA[name]
    if "from" not in med:
        raise InstallFailed(f"{name} is used as it is, not converted")
    if "files" in med["from"]:
        return convert_files(name, source, dest, checksum)
    if med["from"]["convert"] in targets.ISO_EDITS:
        return convert_iso_edit(name, source, dest, checksum)
    src = targets.MEDIA[med["from"]["name"]]
    size_in, offset, size_out = targets.CONVERSIONS[med["from"]["convert"]]
    if os.path.getsize(source) != src["size"]:
        raise InstallFailed(f"{source}: {os.path.getsize(source)} bytes, not {src['size']} ({med['from']['name']})")
    if checksum and sha256(source) != src["sha256"]:
        raise InstallFailed(f"{source}: not the tested {med['from']['name']} (sha256 {src['sha256']})")
    if os.path.exists(dest):
        raise InstallFailed(f"{dest} exists already")
    h = hashlib.sha256()
    tmp = dest + ".part"
    try:
        with open(source, "rb") as f, open(tmp, "wb") as o:
            for sector in iter(lambda: f.read(size_in), b""):
                data = sector[offset:offset + size_out]
                o.write(data)
                h.update(data)
        if h.hexdigest() != med["sha256"]:
            raise InstallFailed(f"the result's sha256 is {h.hexdigest()}, not the tested {med['sha256']}")
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return h.hexdigest()


def convert_iso_edit(name, source, dest, checksum=True):
    """convert_medium for a CD made from another CD by replacing a few small files in place (MEDIA
    "from" with a `convert` in targets.ISO_EDITS: the function of answer_media that returns
    {path: bytes}, for answer_media.iso_replace): the source must be the tested medium, the result
    must be the tested one byte for byte (ReactOS: the release CD with its answer file)."""
    med = targets.MEDIA[name]
    src = targets.MEDIA[med["from"]["name"]]
    if os.path.getsize(source) != src["size"]:
        raise InstallFailed(f"{source}: {os.path.getsize(source)} bytes, not {src['size']} ({med['from']['name']})")
    if checksum and sha256(source) != src["sha256"]:
        raise InstallFailed(f"{source}: not the tested {med['from']['name']} (sha256 {src['sha256']})")
    if os.path.exists(dest):
        raise InstallFailed(f"{dest} exists already")
    edits = getattr(answer_media, targets.ISO_EDITS[med["from"]["convert"]])()
    try:
        digest = answer_media.iso_replace(source, dest, edits)
    except ValueError as e:
        raise InstallFailed(f"{source}: {e}")
    if digest != med["sha256"]:
        os.unlink(dest)
        raise InstallFailed(f"the result's sha256 is {digest}, not the tested {med['sha256']}")
    return digest


def convert_files(name, source, dest, checksum=True):
    """convert_medium for a medium made from several files (MEDIA "from" with "files", {file name:
    (size, sha256)}): `source` is the directory with them (the release's), each must have its size
    and, with `checksum`, its sha256; the CD is written with targets.FILE_CONVERSIONS[convert] (a function
    of answer_media) and must be the tested one byte for byte."""
    med = targets.MEDIA[name]
    if not os.path.isdir(source):
        raise InstallFailed(f"{source}: not a directory ({name} is made from the files {', '.join(med['from']['files'])})")
    if os.path.exists(dest):
        raise InstallFailed(f"{dest} exists already")
    files = {}
    for fname, (size, digest) in med["from"]["files"].items():
        path = os.path.join(source, fname)
        if not os.path.isfile(path) or os.path.getsize(path) != size:
            raise InstallFailed(f"{path}: missing or not {size} bytes")
        with open(path, "rb") as f:
            files[fname] = f.read()
        if checksum and hashlib.sha256(files[fname]).hexdigest() != digest:
            raise InstallFailed(f"{path}: not the tested file (sha256 {digest})")
    data = getattr(answer_media, targets.FILE_CONVERSIONS[med["from"]["convert"]])(files)
    digest = hashlib.sha256(data).hexdigest()
    if digest != med["sha256"] or len(data) != med["size"]:
        raise InstallFailed(f"the result's sha256 is {digest}, not the tested {med['sha256']}")
    tmp = dest + ".part"
    try:
        with open(tmp, "wb") as o:
            o.write(data)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return digest


# --- the VM ---------------------------------------------------------------------------------------

def vm_exists(vmid):
    if os.path.exists(f"/etc/pve/qemu-server/{vmid}.conf") or os.path.exists(f"/etc/pve/lxc/{vmid}.conf"):
        return True
    return any(str(r.get("vmid")) == str(vmid) for r in pvesh_get("/cluster/resources", type="vm") or [])


def disk_choice(t, name):
    """The target's first disk at --disk-size `name` (None: its default): t["disk"] with the size and
    label of targets.DISKS[name] and "name". The sizes the target was tested with (its "sizes"), and with
    "free" any other number of GiB up to its limit: then "free_size" is True, and a Sun-labelled disk has a
    label for that size (sunlabel.disk_geometry)."""
    disk = dict(t["disk"])
    sizes, free = disk.get("sizes") or [], disk.get("free")
    default = sizes[0] if sizes else f"{disk['size']}G"
    if name in (None, default):
        return {**disk, "name": default}
    labelled = disk.get("label") == "sun"
    if name in sizes or (free and labelled and name in targets.DISKS and targets.DISKS[name]["size"] >= disk["size"]):
        return {**disk, "size": targets.DISKS[name]["size"], "geometry": targets.DISKS[name]["geometry"], "name": name}
    title = t.get("title", "this target")
    if not free:
        tested = f"tested with {', '.join(sizes)}" if sizes else "tested with its one disk only"
        raise SystemExit(f"--disk-size {name}: {title} is {tested}")
    m = re.fullmatch(r"(\d{1,6})G", name, re.I)
    if not m:
        raise SystemExit(f"--disk-size {name}: a size is a whole number of GiB, like 100G")
    size = int(m[1])
    if size < disk["size"]:
        raise SystemExit(f"--disk-size {name}: {title} needs {disk['size']}G or more")
    if size > free["max"]:
        raise SystemExit(f"--disk-size {name}: {title} takes {free['max']}G at most ({free['why']})")
    if size == disk["size"] and not labelled:
        return {**disk, "name": default}
    return {**disk, "size": size, "name": f"{size}G", "free_size": True,
            **({"geometry": sunlabel.disk_geometry(size)} if labelled else {})}


def disk_mib(disk):
    """What a Solaris label leaves for slices on the target's first disk: the cylinders of its Sun label, or a
    blank image less the 2 alternate cylinders of the label the installer writes (16 x 63 sectors each)."""
    g = disk.get("geometry")
    if g:
        return g["ncyl"] * g["heads"] * g["sectors"] >> 11
    if disk.get("free_size"):
        return sunlabel.installer_mib(disk["size"], disk["free"]["blank"])
    return (disk["size"] << 10) - 2


def layout_choice(t, a, disk):
    """--layout as disk_layout.plan() checks it for the target ({name: MiB or None}), None without it.
    Refuses (SystemExit) a target whose installer isn't driven through its layout menus (no "layout")."""
    given = getattr(a, "layout", None)
    if given is None:
        return None
    if not t.get("layout"):
        have = ", ".join(n for n, x in targets.TARGETS.items() if x.get("layout"))
        raise SystemExit(f"--layout: {a.target} always gets its installer's automatic layout (targets that take one: {have})")
    try:
        mib = disk_mib(disk) if disk.get("free_size") else t["layout"].get("disk") or disk_mib(disk)
        layout = disk_layout.plan(given, t["layout"], mib)
    except disk_layout.LayoutError as e:
        raise SystemExit(f"--layout: {e}")
    mount = data_mount(a) if getattr(a, "data_disk", None) else None
    if mount in layout:
        raise SystemExit(f"--layout: {mount} is where --data-disk is mounted")
    return layout


# --- the room a --disk-size takes on the node (free sizes only) ------------------------------------
# File storages: PVE makes a sparse raw file (or a thin qcow2) unless the storage has preallocation=full/falloc
FILE_STORAGES = ("dir", "nfs", "cifs", "cephfs", "btrfs", "glusterfs")


def storage_thick(conf):
    """Why a storage (its configuration: `pvesh get /storage/<id>`) sets a whole disk aside when it is made,
    or None when a disk takes only what the guest writes."""
    kind = conf.get("type")
    if kind in ("rbd", "lvmthin"):
        return None
    if kind in FILE_STORAGES:
        mode = conf.get("preallocation")
        return f"it has preallocation={mode}" if mode in ("falloc", "full") else None
    if kind in ("zfspool", "zfs"):
        return None if str(conf.get("sparse", 0)) == "1" else "ZFS without the storage's `sparse` option (Thin provision)"
    return "LVM without a thin pool" if kind == "lvm" else f"storage type {kind}"


def written_mib(t, size_gib):
    """About what a Solaris install leaves on the host of a disk of `size_gib`, in MiB: the software (with
    0.5 GB for swap and logs) and 2% of the disk, for the inode tables that newfs writes all over it (ufs has
    an inode of 128 bytes for every 8 KB: 1.6%; measured in README.md, "Free disk sizes")."""
    return sum(t["layout"]["min"].values()) + 512 + (size_gib << 10) // 50


def check_space(t, a, size_gib, log):
    """Before the VM is made: whether --storage has room for a disk of a free size. A thin one needs what
    the install writes, a thick one all of it."""
    conf = pvesh_get(f"/storage/{a.storage}")
    free = int(pvesh_get(f"/nodes/{node()}/storage/{a.storage}/status").get("avail") or 0) >> 20
    thick, writes = storage_thick(conf), written_mib(t, size_gib)
    need = size_gib << 10 if thick else writes
    if free < need:
        what = (f"takes a {size_gib}G disk in full ({thick})" if thick else
                f"needs about {need / 1024:.1f} GiB for this install")
        raise InstallFailed(f"storage {a.storage} {what} and has {free / 1024:.1f} GiB free"
                            + ("; use a storage with thin disks (a directory, LVM-thin, ZFS with `sparse`, Ceph)"
                               if thick else ""))
    if thick:
        log(f"WARNING: storage {a.storage} sets the whole {size_gib}G aside now: {thick}")
    else:
        log(f"storage {a.storage}: thin disk, {free / 1024:.1f} GiB free; the install writes about"
            f" {writes / 1024:.1f} GiB, and the disk can grow to {size_gib} GiB as the guest fills it")


def allocated(vmid, bus):
    """(virtual, allocated) bytes of the VM's disk where it is a file on the node, else None."""
    path = vm_disk_path(vmid, bus)
    if not os.path.isfile(path):
        return None
    st = os.stat(path)
    return st.st_size, st.st_blocks * 512


def log_allocated(job, when):
    """For a free size: the disk's allocation in the log."""
    use = allocated(job.a.vmid, job.disk["bus"]) if job.disk.get("free_size") else None
    if use:
        job.log(f"disk {when}: {use[1] / 2**20:.1f} MiB used on the host, {job.disk['size']} GiB in the guest")


def data_disk_bus(t):
    """--data-disk's drive: scsi4 (SCSI target 4: after the boot disk (3) in OpenBIOS's probe, before the
    CD (6)), or ide1 on sun4u, where qemu-server takes IDE disks only."""
    return "ide1" if t["disk"]["bus"].startswith("ide") else "scsi4"


def data_disk_device(t):
    """What Solaris calls it: c0t4d0, c0t1d0 on sun4u."""
    return solaris_cd(data_disk_bus(t))


DATA_MOUNTS = ("/data", "/usr/local")  # --data-mount


def data_mount(a):
    """Where the data disk is mounted: --data-mount, else /usr/local with --post-install (the bundles'
    BASEDIR), else /data."""
    if getattr(a, "data_mount", None):
        return a.data_mount
    if getattr(a, "post_install", None):
        return targets.POST_INSTALL[a.post_install]["basedir"]
    return "/data"


def package_choice(t, a):
    """The packages --packages (and --vga tcx) add from the target's own install CD, in order, each
    once: [] without them. Refuses (SystemExit) a target without a tested way (its "os_packages") and
    names that can't be package directories."""
    names = [x.strip() for x in (getattr(a, "packages", None) or "").split(",") if x.strip()]
    if getattr(a, "packages", None) is not None and not names:
        sys.exit("--packages: name one package or more (PKG[,PKG...])")
    vga = getattr(a, "vga", None)
    # tcx always brings packages; ati where the install lacks the m64 X module (Solaris 8's End User)
    if not names and vga != "tcx" and not (vga in VGA_PACKAGES and (t.get("os_packages") or {}).get(vga)):
        return []
    op = t.get("os_packages")
    if not op:
        opt = "--packages" if names else f"--vga {vga}"
        sys.exit(f"{opt}: {a.target} has no tested way to add packages from its install media (targets that"
                 f" have: {', '.join(n for n, x in targets.TARGETS.items() if x.get('os_packages'))})")
    bad = [n for n in names if not PACKAGE.fullmatch(n)]
    if bad:
        sys.exit(f"--packages {','.join(bad)}: not a package directory name ({PACKAGE.pattern})")
    if vga in VGA_PACKAGES:
        # tcx: the TCX's kernel driver and X server (solaris-tcx-packages.py); ati: the m64's X module
        names += op.get(vga, [])
    names = list(dict.fromkeys(names))
    if len(names) > MAX_PACKAGES:
        sys.exit(f"--packages: at most {MAX_PACKAGES} packages")
    return names


def check_vga(t, a):
    """Refuses (SystemExit) --vga where the target wasn't tested with that framebuffer after its serial
    install (its "vga_after"), and --dbus-display without --vga."""
    vga = getattr(a, "vga", None)
    if getattr(a, "dbus_display", False) and not vga:
        sys.exit("--dbus-display: only with --vga (the D-Bus display shows the framebuffer)")
    if not vga:
        return
    if vga == "ati" and getattr(a, "dbus_display", False):
        sys.exit("--dbus-display: not with --vga ati (the D-Bus display wasn't tested on sun4u)")
    tested = t.get("vga_after") or []
    if vga not in tested:
        others = ", ".join(n for n, x in targets.TARGETS.items() if vga in (x.get("vga_after") or []))
        sys.exit(f"--vga {vga}: {a.target} was tested with " + (", ".join(tested) if tested else
                 "its serial console only") + f" after the install (targets tested with {vga}: {others})")


# the built-in sound chip qemu-server's audio0 takes per sparc32 machine (its $SPARC32_PROFILES): the
# SS-5's CS4231, the DBRI of the SS-10 and SS-20 (under OpenBIOS since openbios patch 0052) and the LX
SOUND_CHIP = {"SS-5": "cs4231", "SS-10": "dbri", "SS-20": "dbri", "LX": "dbri"}


def vga_options(t, a):
    """The `qm set` options --vga (and --dbus-display) set after the install: {option: value}. The D-Bus
    display also carries the sound where the machine has a sound chip (SOUND_CHIP)."""
    vga = getattr(a, "vga", None)
    if not vga:
        return {}
    dbus = getattr(a, "dbus_display", False)
    opts = {"vga": f"{vga},display=dbus" if dbus else vga}
    chip = SOUND_CHIP.get(t["profile"].get("machine"))
    if dbus and chip:
        opts["audio0"] = f"device={chip},driver=dbus"
    return opts


def check_scripts(t, a):
    """Refuses (SystemExit) --script files that can't be run on the target, and --script-timeout without
    --script."""
    timeout = getattr(a, "script_timeout", None)
    if timeout is not None and not getattr(a, "script", None):
        sys.exit("--script-timeout: only with --script")
    if timeout is not None and timeout < 1:
        sys.exit("--script-timeout takes seconds, 1 or more")
    guest_scripts.choice(getattr(a, "script", None), a.target, t)


def check_post_install(a):
    """Refuses (SystemExit) --data-mount, --post-install and --local-env where they don't apply: the
    bundle only on the targets it was tested on, onto a data disk mounted on its BASEDIR and big
    enough; --local-env only with a bundle that brings the login shell."""
    bundle, local_env = getattr(a, "post_install", None), getattr(a, "local_env", False)
    if getattr(a, "data_mount", None) and a.data_disk is None:
        sys.exit("--data-mount: only with --data-disk")
    if local_env and not bundle:
        sys.exit("--local-env: only with --post-install (it puts the bundle's /usr/local/bin on PATH and "
                 "makes its bash the user's login shell)")
    if not bundle:
        return
    b = targets.POST_INSTALL[bundle]
    if a.target not in b["targets"]:
        sys.exit(f"--post-install {bundle}: tested on {', '.join(b['targets'])}, not {a.target}")
    if a.data_disk is None:
        sys.exit(f"--post-install {bundle}: needs --data-disk (at least {b['min_data_disk']} GiB): its packages go "
                 f"to {b['basedir']}, and /usr has too little space on the 3G and 9G layouts")
    if a.data_disk < b["min_data_disk"]:
        sys.exit(f"--post-install {bundle}: --data-disk {b['min_data_disk']} GiB or more")
    if data_mount(a) != b["basedir"]:
        sys.exit(f"--post-install {bundle}: the data disk must be on {b['basedir']} (not --data-mount {a.data_mount})")
    if local_env and not b.get("shell"):
        sys.exit(f"--local-env: {bundle} brings no login shell")


# --packages: SVR4 package directory names on the install CD (abbreviations of up to 9 characters, a
# per-platform suffix like SUNWtcx.m); typed on the console, so nothing else
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9+-]{0,8}(\.[A-Za-z0-9]{1,4})?")
MAX_PACKAGES = 32
# --vga: sparc32's cg3, TCX, cg6 (GX) and cg14 (the SS-20's VSIMM; qemu-server takes these two with Sun's
# PROMs only), sun4u's ATI Rage Pro
VGA_CHOICES = ("cg3", "tcx", "cg6", "cg14", "ati")
VGA_PACKAGES = ("tcx", "ati")  # --vga types whose packages come from the target's os_packages[<vga>]

DEFAULT_IP, DEFAULT_NETMASK = "10.0.2.15", "255.255.255.0"
DOMAIN = re.compile(r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", re.I)


def network_choice(t, a):
    """The guest's network from --ip (an address or `dhcp`), --netmask, --gateway, --dns, --domain and
    --vlan, checked against what the target was tested with (t["net_modes"]): a dict for the
    scenarios, the marker and the VM's notes. Refuses (SystemExit) what the target doesn't support
    rather than making a VM without a network."""
    modes = t.get("net_modes") or []
    if modes == ["none"]:  # the guest configures no network (DOS): only the NIC's bridge and VLAN apply
        given = [o for o in ("ip", "netmask", "gateway", "dns", "domain") if getattr(a, o, None)]
        if given:
            raise SystemExit(f"--{given[0]}: {a.target} configures no network in the guest")
        if a.vlan is not None and not 1 <= a.vlan <= 4094:
            raise SystemExit("--vlan takes a VLAN tag, 1-4094")
        return {"mode": "none", "vlan": a.vlan, "bridge": a.bridge, "ip": None, "netmask": None, "gateway": None,
                "dns": [], "domain": None}
    mode = "dhcp" if (a.ip or "").lower() == "dhcp" else "static"
    if mode not in modes:
        raise SystemExit(f"--ip {a.ip or DEFAULT_IP}: {a.target} supports {', '.join(modes) or 'no network settings'}"
                         " (what was tested)")
    for opt, why in (t.get("net_refuse") or {}).items():
        if getattr(a, opt, None):
            raise SystemExit(f"--{opt}: not with {a.target} ({why})")
    if a.vlan is not None and not 1 <= a.vlan <= 4094:
        raise SystemExit("--vlan takes a VLAN tag, 1-4094")
    net = {"mode": mode, "vlan": a.vlan, "bridge": a.bridge, "ip": None, "netmask": None, "gateway": None,
           "dns": [], "domain": (a.domain or "").lower() or None}
    try:
        net["dns"] = [str(ipaddress.IPv4Address(x.strip())) for x in (a.dns or "").split(",") if x.strip()]
    except ValueError as e:
        raise SystemExit(f"--dns: {e}")
    if len(net["dns"]) > 3:
        raise SystemExit("--dns: at most 3 name servers")
    if net["domain"] and not DOMAIN.fullmatch(net["domain"]):
        raise SystemExit(f"--domain {a.domain}: not a domain name")
    if net["domain"] and not net["dns"] and mode == "static":
        raise SystemExit("--domain needs --dns (the name servers to ask)")
    if mode == "dhcp":
        if a.netmask or a.gateway:
            raise SystemExit("--netmask and --gateway come from the DHCP server with --ip dhcp")
        return net
    default = {} if a.ip else t.get("net_default") or {}
    gateway = a.gateway or default.get("gateway")
    try:
        iface = ipaddress.IPv4Interface(f"{a.ip or default.get('ip') or DEFAULT_IP}/{a.netmask or DEFAULT_NETMASK}")
    except ValueError as e:
        raise SystemExit(f"--ip/--netmask: {e}")
    if iface.ip in (iface.network.network_address, iface.network.broadcast_address) and iface.network.prefixlen < 31:
        raise SystemExit(f"--ip {iface.ip} is the network's or broadcast address of {iface.network}")
    net.update(ip=str(iface.ip), netmask=str(iface.netmask), network=str(iface.network.network_address),
               prefix=iface.network.prefixlen)
    # Not needed with an --apt-proxy at an address on the guest's own network (the lab's apt cache
    # pinhole, pve_matrix.py --apt-cache): apt and debian-installer hand the proxy whole URLs. Nor in
    # a boot test (`boot_test`), which installs nothing
    local_proxy = proxy_on_network(apt_proxy_choice(t, getattr(a, "apt_proxy", None)), iface.network)
    for opt in t.get("net_require") or []:
        if not getattr(a, opt, None) and not local_proxy and not getattr(a, "boot_test", False):
            raise SystemExit(f"--{opt}: {a.target} needs it with a static address (its installer fetches packages),"
                             " unless --apt-proxy is an address on the guest's network")
    if gateway:
        try:
            gw = ipaddress.IPv4Address(gateway)
        except ValueError as e:
            raise SystemExit(f"--gateway: {e}")
        if gw not in iface.network or gw == iface.ip:
            raise SystemExit(f"--gateway {gw} isn't another address in {iface.network}")
        net["gateway"] = str(gw)
    return net


APT_PROXY = re.compile(r"https?://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:(?P<port>[0-9]{1,5}))?/?")


def apt_proxy_choice(t, url, env=os.environ):
    """--apt-proxy, else WSH_LAB_APT_PROXY: an http(s)://host[:port] URL for the targets whose installer
    fetches packages itself (the target's "apt_proxy": Debian's netinst), None without one. --apt-proxy
    for another target, or anything but such a URL (a path, user:password@, spaces), is refused before
    a VM is made; the environment variable applies only to the targets that take it."""
    if not url:
        url = env.get("WSH_LAB_APT_PROXY") if t.get("apt_proxy") else None
        if not url:
            return None
    elif not t.get("apt_proxy"):
        raise SystemExit(f"--apt-proxy: {t.get('title', 'this target')} fetches no packages during the install")
    m = APT_PROXY.fullmatch(url)
    if not m or (m["port"] and not 0 < int(m["port"]) < 65536):
        raise SystemExit(f"--apt-proxy {url}: not an http(s)://host[:port] URL")
    return url


def proxy_on_network(url, network):
    """Whether an --apt-proxy URL names an IPv4 address inside `network` (an ipaddress network): the
    guest reaches it without a router or a name server."""
    m = APT_PROXY.fullmatch(url or "")
    if not m:
        return False
    host = re.match(r"https?://([^:/]+)", url).group(1)
    try:
        return ipaddress.IPv4Address(host) in network
    except ValueError:
        return False


def network_text(net, nic="le0", dhcp_note=None):
    """One line for the VM's notes and the summary; `dhcp_note`: what the guest takes from the DHCP
    server (the target's "dhcp_note"; Solaris's by default)."""
    where = f"bridge {net['bridge']}" + (f", VLAN {net['vlan']}" if net["vlan"] else "")
    if net["mode"] == "none":
        return f"none configured in the guest (the NIC is on {where})"
    if net["mode"] == "dhcp":
        s = f"{nic} by DHCP"
        extra = [dhcp_note or "router, name servers and host name from the DHCP server (host name unknown if it sends none)"]
        if net["dns"]:
            extra.append(f"DNS {', '.join(net['dns'])} unless the server sends name servers")
    else:
        s = f"{nic} {net['ip']}/{net['prefix']} (netmask {net['netmask']}), static"
        extra = [f"default router {net['gateway']}" if net["gateway"] else "no default route",
                 f"DNS {', '.join(net['dns'])}" if net["dns"] else "no name service"]
    if net.get("domain"):
        extra.append(f"domain {net['domain']}")
    where = f"bridge {net['bridge']}" + (f", VLAN {net['vlan']}" if net["vlan"] else "")
    return f"{s}; {'; '.join(extra)} ({where})"


def drive_volume(drive, vol, as_disk=False):
    """A medium's drive value for the VM config: CDs as media=cdrom, floppies read only (they are
    shared reference media; a written image no longer matches its sha256). `as_disk` (the medium's
    "as_disk" in targets.py): the CD answers as a read-only disk (qemu-server's sparc32-only
    cd_as_disk=1; Solaris 2.4/2.5.1 boot their installer only from such a CD)."""
    if drive.startswith("floppy"):
        return f"{vol},ro=1"
    return f"{vol},media=cdrom" + (",cd_as_disk=1" if as_disk else "")


def vm_params(t, a, volids, disk_image, disk=None):
    """The options for `pvesh create /nodes/<node>/qemu`; `disk`: disk_choice() (the default disk)."""
    p = dict(t["profile"])
    p["net0"] = f"{p['net0']},bridge={a.bridge}"
    if getattr(a, "vlan", None):
        p["net0"] += f",tag={a.vlan}"
    disk = disk or t["disk"]
    if disk_image:
        p[disk["bus"]] = f"{a.storage}:0,import-from={disk_image},format=raw"
    else:
        p[disk["bus"]] = f"{a.storage}:{disk['size']},format=raw"
    for med in t["media"]:
        if med.get("at", "start") == "start":
            vol = volids[med["name"]]
            p[med["drive"]] = drive_volume(med["drive"], vol, med.get("as_disk", False))
    p.update(vmid=a.vmid, name=a.name or a.target, tags="wsh-lab",
             description=f"wsh-lab install of {a.target} in progress (lab.py install)")
    return p


def create_vm(t, a, volids, work, disk=None):
    disk = disk or t["disk"]
    disk_image = None
    if disk.get("label") == "sun":
        disk_image = sunlabel.write_disk(os.path.join(work, "disk-label.raw"), disk["size"], disk["geometry"])
    try:
        params = vm_params(t, a, volids, disk_image, disk)
        run("pvesh", "create", f"/nodes/{node()}/qemu", *[x for k, val in params.items() for x in (f"--{k}", val)])
    finally:
        if disk_image and os.path.exists(disk_image):
            os.unlink(disk_image)
    save_config(a.vmid, work)


def save_config(vmid, work):
    conf = run("qm", "config", vmid)
    with open(os.path.join(work, "vm.conf"), "w", encoding="utf-8") as f:
        f.write(conf + "\n")


def add_data_disk(a, work):
    """--data-disk: a second disk on data_disk_bus() with a Sun label (sunlabel.data_geometry), added
    after the install so the installer's disk selection never sees it; the first boot makes its
    device nodes, newfs's slice 0 and mounts it on /data (solaris-firstboot.py, DATA_DISK)."""
    image = sunlabel.write_disk(os.path.join(work, "data-disk-label.raw"), a.data_disk,
                                sunlabel.data_geometry(a.data_disk))
    try:
        run("qm", "set", a.vmid, f"--{data_disk_bus(targets.TARGETS[a.target])}", f"{a.storage}:0,import-from={image},format=raw")
    finally:
        os.unlink(image)
    save_config(a.vmid, work)


def set_prom_env(vmid, env):
    """OpenBIOS variables for the install phase only (targets.py, install "prom_env"), as QEMU's
    -prom-env in the VM's `args` (root only; qemu-server has no option for them). Solaris 8's Web
    Start needs auto-boot? false: it reboots with a boot string that OpenBIOS drops. Job.finish()
    removes them again, so the installed VM's config has no `args`."""
    if re.search(r"(?m)^args:", run("qm", "config", vmid)):
        raise InstallFailed(f"VM {vmid} has `args` already; prom_env would replace them")
    run("qm", "set", vmid, "--args", " ".join(f"-prom-env {k}={val}" for k, val in env.items()))


def vm_running(vmid):
    return "status: running" in run("qm", "status", vmid, check=False)


def destroy_vm(vmid):
    run("qm", "stop", vmid, check=False)
    run("qm", "destroy", vmid, "--purge", "--destroy-unreferenced-disks", "1", check=False)


# --- stored disks ----------------------------------------------------------------------------------
# `lab.py install --check --export DIR` copies the first disk of an install that passed its check to
# DIR/install-<target>.raw (sparse, written to a temporary name and renamed: the previous disk stays
# until the new one has passed) with install-<target>.json beside it, which says what made it.
# `lab.py boot-test <target> --disk DIR/install-<target>.raw` boots a copy of it in a new VM through PVE
# and runs the target's check (the --check boot). The prefix keeps them apart from the hand-made
# disks in the same directory (matrix.py's netbsd111-sparc64-installed.raw, sol10-sun4u-installed.raw).

STORED_BY = "lab.py install --check --export (wsh-pve e2e/sparc)"
# What the stored disk must be: the target's default install, so that the boot test can log in with
# the default password and the check needs nothing but the first disk
EXPORT_REFUSED = {"root_password": "--root-password", "user": "--user", "user_password": "--user-password",
                  "data_disk": "--data-disk", "layout": "--layout", "post_install": "--post-install", "packages": "--packages",
                  "vga": "--vga", "script": "--script", "template": "--template"}
PACKAGES = ("pve-qemu-kvm", "qemu-server", "pve-manager", "wsh-lab")  # wsh-lab: None when run from a clone


def stored_disk(directory, target):
    """The stored disk of a target and its sidecar: (DIR/install-<target>.raw, DIR/install-<target>.json)."""
    base = os.path.join(directory, f"install-{target}")
    return base + ".raw", base + ".json"


def read_sidecar(directory, target):
    """The sidecar of the target's stored disk (a dict), or None when there is no stored disk; raises
    InstallFailed for a disk that this machinery didn't write (no sidecar, another target's, unreadable),
    which neither the boot test nor an export touches."""
    raw, side = stored_disk(directory, target)
    if not os.path.exists(raw) and not os.path.exists(side):
        return None
    if not os.path.isfile(raw):
        raise InstallFailed(f"{side} without {os.path.basename(raw)}")
    try:
        with open(side, encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError) as e:
        raise InstallFailed(f"{raw} has no readable sidecar {os.path.basename(side)} ({e}): not a stored disk"
                            " of lab.py install --export; move it away") from None
    if not isinstance(meta, dict) or meta.get("target") != target or meta.get("by") != STORED_BY:
        raise InstallFailed(f"{side} isn't the sidecar of {target}'s stored disk (target {meta.get('target')!r})"
                            if isinstance(meta, dict) else f"{side}: not a JSON object")
    return meta


def export_problems(a):
    """Why --export can't be used with these options ([] when it can): it needs --check, the target's
    default install and a writable directory with no foreign file under the stored disk's name."""
    if not getattr(a, "export", None):
        return []
    out = []
    if not a.check:
        out.append("--export needs --check: only a disk that passed its check is stored")
    out += [f"--export stores the target's default install, not one with {opt} (the boot test logs in with"
            f" the default password and checks the first disk only)" for key, opt in EXPORT_REFUSED.items()
            if getattr(a, key, None)]
    t = targets.TARGETS.get(a.target, {})
    disk = disk_choice(t, getattr(a, "disk_size", None)) if t.get("disk", {}).get("free") else {}
    if not os.path.isdir(a.export):
        out.append(f"--export {a.export}: no such directory")
    elif disk.get("free_size") and shutil.disk_usage(a.export).free >> 20 < written_mib(t, disk["size"]):
        out.append(f"--export {a.export}: not enough room; the disk takes about {written_mib(t, disk['size']) / 1024:.1f} GiB")
    elif not os.access(a.export, os.W_OK):
        out.append(f"--export {a.export}: not writable")
    else:
        try:
            read_sidecar(a.export, a.target)
        except InstallFailed as e:
            out.append(f"--export: {e}")
    return out


def next_data(fd, at):
    """Where the next data of an open file is, from `at` on: past a hole (None: only a hole is left). `at`
    itself where the system can't tell (a block device)."""
    try:
        return os.lseek(fd, at, os.SEEK_DATA)
    except OSError as e:
        return None if e.errno == errno.ENXIO else at


def sparse_copy(src, dest, block=1 << 20, hole=1 << 16):
    """Copy src to dest leaving holes where src has none or all-zero data (the disk images are sparse), then
    fsync dest. src's holes are skipped, not read. `hole`: the smallest one made: newfs writes a little every
    50 MB or less, which with 1 MiB took twice the room on a large disk."""
    zero = bytes(block)
    with open(src, "rb") as fi, open(dest, "wb") as fo:
        fd = fi.fileno()  # pread: next_data() moves the file's position
        size, at = os.lseek(fd, 0, os.SEEK_END), 0
        while at < size:
            data = next_data(fd, at)
            if data is None:
                break
            at = data - data % hole
            chunk = os.pread(fd, block, at)
            if not chunk:
                break
            for i in range(0, len(chunk), hole) if chunk != zero[:len(chunk)] else ():
                part = chunk[i:i + hole]
                if part != zero[:len(part)]:
                    fo.seek(at + i)
                    fo.write(part)
            at += len(chunk)
        fo.truncate(size)
        fo.flush()
        os.fsync(fo.fileno())


def write_stored_disk(src, directory, target, meta):
    """src (the VM's disk image) as the target's stored disk with `meta` in its sidecar, atomically:
    both are written to temporary names first and renamed over the old ones only when complete."""
    raw, side = stored_disk(directory, target)
    tmp_raw, tmp_side = f"{raw}.tmp-{os.getpid()}", f"{side}.tmp-{os.getpid()}"
    try:
        sparse_copy(src, tmp_raw)
        meta = {**meta, "target": target, "by": STORED_BY, "disk": os.path.basename(raw),
                "bytes": os.path.getsize(tmp_raw)}
        with open(tmp_side, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
            f.write("\n")
        os.replace(tmp_raw, raw)
        os.replace(tmp_side, side)
    finally:
        for p in (tmp_raw, tmp_side):
            if os.path.exists(p):
                os.unlink(p)
    return raw, side


def package_versions(names=PACKAGES):
    """The installed versions of the PVE packages the lab depends on ({name: version or None})."""
    out = {}
    for n in names:
        r = subprocess.run(["dpkg-query", "-W", "-f", "${Version}", n], capture_output=True, text=True)
        out[n] = r.stdout.strip() if r.returncode == 0 else None
    return out


def vm_disk_path(vmid, bus):
    """The image file of the VM's disk on `bus` (its volume through `pvesm path`)."""
    m = re.search(rf"(?m)^{re.escape(bus)}: ([^,\s]+)", run("qm", "config", vmid))
    if not m or m.group(1) == "none":
        raise InstallFailed(f"VM {vmid} has no disk on {bus}")
    return run("pvesm", "path", m.group(1))


def export_disk(job):
    """--export: the installed VM's first disk as the target's stored disk (after a passing check)."""
    a, t = job.a, job.target
    meta = {"title": t["title"], "installed": job.started.isoformat().replace("+00:00", "Z"),
            "exported": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
            .replace("+00:00", "Z"),
            "minutes": round((time.time() - job.t0) / 60, 1),
            "phases": {p["phase"]: p["elapsed"] for p in job.phases},
            "packages": package_versions(), "profile": t["profile"], "boot_disk": job.disk["bus"],
            "disk_size": job.disk["name"], "hostname": job.hostname, "network": job.net_text(),
            "root_password": "the default (targets.DEFAULT_ROOT_PASSWORD)",
            "media": [{"name": m["name"], "sha256": m["sha256"]} for m in job.media],
            "lab_commit": os.environ.get("WSH_LAB_COMMIT") or None}
    src = vm_disk_path(a.vmid, job.disk["bus"])
    raw, _ = write_stored_disk(src, a.export, a.target, meta)
    job.log(f"exported {job.disk['bus']} ({src}) to {raw} after {meta['minutes']} min")
    return raw


def stored_size(t, meta):
    """The --disk-size of a stored disk where that was a free one (its sidecar's "disk_size"), else None."""
    try:
        disk = disk_choice(t, meta.get("disk_size"))
    except SystemExit:
        return None
    return disk["name"] if disk.get("free_size") else None


def boot_test_vm_params(t, a, disk_file):
    """The VM of a boot test: the target's profile as `install` leaves it (the media drives empty, the
    boot order on the disk), the disk imported from a copy of the stored disk."""
    p = dict(t["profile"])
    p["net0"] = f"{p['net0']},bridge={a.bridge}"
    p[t["disk"]["bus"]] = f"{a.storage}:0,import-from={disk_file},format=raw"
    for drive in dict.fromkeys(med["drive"] for med in t["media"]):
        p[drive] = "none" if drive.startswith("floppy") else "none,media=cdrom"
    p.update(boot=f"order={t['boot']}", vmid=a.vmid, name=a.name or f"{a.target}-boot-test", tags="wsh-lab",
             description=f"wsh-lab boot test of {a.target} from {disk_file} (lab.py boot-test)")
    return p


def boot_test_problems(a):
    """Why `lab.py boot-test` can't run ([] when it can) and the stored disk's sidecar."""
    t = targets.TARGETS.get(a.target)
    if not t:
        return [f"unknown target {a.target!r}; `lab.py targets` lists them"], None
    if t["status"] != "automated" or "check" not in t:
        return [f"{a.target} has no check to run (not an automated target)"], None
    d, name = os.path.dirname(os.path.abspath(a.disk)), os.path.basename(a.disk)
    if name != os.path.basename(stored_disk(d, a.target)[0]):
        return [f"--disk {a.disk}: {a.target}'s stored disk is named {os.path.basename(stored_disk(d, a.target)[0])}"], None
    try:
        meta = read_sidecar(d, a.target)
    except InstallFailed as e:
        return [str(e)], None
    if meta is None:
        return [f"--disk {a.disk}: no such file (lab.py install {a.target} --check --export {d} makes it)"], None
    return [], meta


def cmd_boot_test(a):
    """lab.py boot-test: a new VM from a copy of the target's stored disk, booted through PVE, the
    target's check run against it, the VM destroyed (kept stopped with --keep)."""
    problems, meta = boot_test_problems(a)
    if problems:
        sys.exit("\n".join(problems))
    if not shutil.which("qm"):
        sys.exit("lab.py boot-test runs on the PVE node (as root), where qm and pvesh are")
    t = targets.TARGETS[a.target]
    a.vmid = str(a.vmid)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    a.out = os.path.abspath(a.out or os.path.join("/var/lib/wsh-lab/boot-tests", f"{a.target}-{a.vmid}-{stamp}"))
    os.makedirs(a.out, exist_ok=True)
    # the defaults of `install` (the stored disk is the target's default install: export_problems)
    for k, val in dict(root_password=None, user_password=None, user=None, hostname=meta.get("hostname"), ip=None,
                       netmask=None, gateway=None, dns=None, domain=None, vlan=None, apt_proxy=None,
                       disk_size=stored_size(t, meta), layout=None, data_disk=None, data_mount=None, post_install=None, local_env=False, keyboard=None,
                       timeout=None, packages=None, vga=None, dbus_display=False, script=None,
                       script_timeout=None).items():
        setattr(a, k, getattr(a, k, val))
    a.boot_test = True  # no install: the Debian targets' net_require doesn't apply
    job = Job(a)
    result = {"target": a.target, "vmid": a.vmid, "out": a.out, "started": job.started.isoformat(),
              "disk": os.path.abspath(a.disk), "stored": {k: meta.get(k) for k in ("installed", "packages", "minutes")}}
    created = False
    try:
        if vm_exists(a.vmid):
            raise InstallFailed(f"VM {a.vmid} exists already: lab.py boot-test never overwrites a VM")
        check_prom(a.target)
        if job.disk.get("free_size"):
            check_space(t, a, job.disk["size"], job.log)
        params = boot_test_vm_params(t, a, os.path.abspath(a.disk))
        job.log(f"creating VM {a.vmid} from a copy of {a.disk} (installed {meta.get('installed')})")
        run("pvesh", "create", f"/nodes/{node()}/qemu", *[x for k, val in params.items() for x in (f"--{k}", val)])
        created = True
        save_config(a.vmid, a.out)
        job.log(f"created VM {a.vmid} on {node()}")
        METHODS[t["method"]]().check(job)
        result.update(code=0, status="passed")
    except (InstallFailed, lab.QemuDied, lab.Timeout, OSError) as e:
        result.update(code=1, status=f"failed: {e}")
        job.log(f"FAILED: {e}")
    finally:
        if created:
            if a.keep:
                run("qm", "stop", a.vmid, check=False)
                job.log(f"VM {a.vmid} kept (--keep), stopped")
            else:
                destroy_vm(a.vmid)
                job.log(f"VM {a.vmid} destroyed")
    result.update(elapsed=round(time.time() - job.t0, 1), phases=job.phases)
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"\n== lab.py boot-test {a.target} -> VM {a.vmid}: {result['status']} in {result['elapsed'] / 60:.1f} min"
          f"\n   disk:     {a.disk} (installed {meta.get('installed')}, {meta.get('packages')})"
          f"\n   evidence: {a.out}")
    return result["code"]


# --- install methods -------------------------------------------------------------------------------

class MediaSwapper:
    """Changes media while an installer runs: for each (regex, drive, volume) in order, wait for the
    regex in the console output and then put the volume into the drive (lab.PveMachine.change_medium,
    i.e. `qm set`, live). Reads the serial output by cursor (Machine.serial_wait), so it doesn't move
    the scenario's own expect() position. A VM without a serial console (DOS) is followed on its VGA
    text screen instead (_run_vga); see README.md, "DOS install targets"."""

    def __init__(self, m, swaps, screen=None):
        self.m, self.swaps, self.done = m, list(swaps), []
        self.stop = threading.Event()
        # "vga": the prompts are on the VGA text screen (DOS), read by lab.Machine.vga_screen(); the
        # default follows the serial console, or the screen when the VM has none
        self.screen = screen or ("vga" if hasattr(m, "vga_screen") and not getattr(m, "ser", None) else "serial")
        self.cursor = m.serial_cursor() if self.screen == "serial" else 0  # only what comes from now on
        self.thread = threading.Thread(target=self._run_vga if self.screen == "vga" else self._run, daemon=True)
        self.thread.start()

    def _run_vga(self, interval=0.5):
        """The screen-text variant: a prompt is acted on when its regex matches the whole screen; the
        next regex is only looked for once the previous one no longer matches (the installer has moved
        on), so a prompt still on the screen is never acted on twice."""
        previous = None
        for pattern, drive, volume in self.swaps:
            rx = re.compile(pattern, re.M)
            while not self.stop.is_set():
                try:
                    s = self.m.vga_screen()
                except Exception:  # the VM went away: the scenario reports it
                    return
                text = s.text if s.text_mode else ""
                if previous and previous.search(text):
                    pass  # the last prompt is still up
                elif rx.search(text):
                    self.m.change_medium(drive, volume)
                    self.done.append((pattern, drive, volume))
                    previous = rx
                    break
                else:
                    previous = None
                self.stop.wait(interval)

    def _run(self):
        cursor = self.cursor
        for pattern, drive, volume in self.swaps:
            while not self.stop.is_set():
                try:
                    r = self.m.serial_wait(pattern, cursor, timeout=5)
                except Exception:  # the VM went away: the scenario reports it
                    return
                if r["matched"]:
                    cursor = r["cursor"]
                    self.m.change_medium(drive, volume)
                    self.done.append((pattern, drive, volume))
                    break
                cursor = max(cursor, r["cursor"] - 400)  # a prompt split across two reads still matches


def later_media(job):
    """(at, drive, volume) of the target's media that aren't in their drives from the start."""
    return [(med["at"], med["drive"], drive_volume(med["drive"], job.volids[med["name"]]).removesuffix(",media=cdrom"))
            for med in job.target["media"] if med.get("at", "start") != "start"]


def scenario_swaps(later, at):
    """SWAPS for a scenario (scenarios/_dos.py, swaps()): the media with this `at` ("scenario": the
    install's, "firstboot": the first boot's), in their order."""
    return " ".join(f"{drive}={vol}" for when, drive, vol in later if when == at)


def install_time(disk, t):
    """How many seconds longer than the default disk a free size may take: newfs, with 20 s for every GiB more
    (measured: a minute for 6 GiB on sun4m)."""
    return 20 * (disk["size"] - t["disk"]["size"]) if disk.get("free_size") else 0


class Scripted:
    """The installer answered on the console by a scenario (expect on the serial console or OCR of the
    framebuffer), then a first-boot scenario for the root password, the marker and the user."""

    def install(self, job):
        t = job.target
        # The installer always gets a static address (Solaris 2.6's has no DHCP choice); the first boot
        # turns it into DHCP, adds the netmask, the router and DNS (solaris-firstboot.py, NET_*)
        v = {**t["install"].get("vars", {}), "HOSTNAME": job.hostname, "IP": job.net["ip"] or DEFAULT_IP,
             "NETMASK": job.net["netmask"] or DEFAULT_NETMASK}
        # An installer with a DHCP choice of its own (Solaris 10: the scenario's DHCP variable) takes
        # --ip dhcp there
        if "DHCP" in v and job.net.get("mode") == "dhcp":
            v["DHCP"] = "yes"
        if getattr(job, "layout", None):
            v["LAYOUT"] = disk_layout.dumps(job.layout)
        if t["install"].get("root_password"):  # the installer sets it (Web Start), not the first boot
            v["ROOT_PASSWORD"] = job.root_password
        if t["install"].get("prom_env"):
            set_prom_env(job.a.vmid, t["install"]["prom_env"])
        if t["install"].get("memory"):  # the install phase only (Job.finish sets the profile's again)
            run("qm", "set", job.a.vmid, "--memory", t["install"]["memory"])
            job.log(f"memory {t['install']['memory']} MB for the install phase")
        longer = install_time(getattr(job, "disk", {}), t)
        if longer:
            v["DISK_TIME"] = longer
        later = later_media(job)
        swaps = [s for s in later if s[0] not in ("scenario", "firstboot")]
        # "at": "scenario": the scenario inserts them in this order itself (prompts that don't say
        # which disk they want, e.g. FreeDOS's "Insert diskette containing file ...")
        v["SWAPS"] = scenario_swaps(later, "scenario")
        # "retry_on": a failure that left the disk untouched (Solaris 10: a panic while the DVD boots)
        # gets one more try, its evidence in install-retry1/
        retry_on = t["install"].get("retry_on")
        for attempt in range(2 if retry_on else 1):
            try:
                job.phase("install" if not attempt else f"install-retry{attempt}", t["install"]["scenario"], v,
                          job.a.timeout or t["install"]["timeout"] + longer, swaps)
                return
            except InstallFailed as e:
                if attempt or not retry_on or not re.search(retry_on, str(e)) or vm_running(job.a.vmid):
                    raise
                job.log(f"install: {e}; trying once more")

    def firstboot(self, job):
        t = job.target
        v = {**t["firstboot"].get("vars", {}), "ROOT_PASSWORD": job.root_password, "MARKER": job.marker(),
             "USER": job.a.user or "", "USER_PASSWORD": job.user_password if job.a.user else "",
             "DATA_DISK": data_disk_device(t) if job.a.data_disk else "", "DATA_MOUNT": job.data_mount, **net_vars(job),
             "KEYBOARD": getattr(job.a, "keyboard", None) or "us", "NIC_NAME": job.nic}
        # "at": "firstboot": media the first boot inserts itself (Windows 3.x on top of MS-DOS)
        v["SWAPS"] = scenario_swaps(later_media(job), "firstboot")
        job.phase("firstboot", t["firstboot"]["scenario"], v, t["firstboot"]["timeout"])

    def check(self, job):
        t = job.target
        # The disk's layout as the guest sees it goes into the evidence (check/serial.raw)
        # (the target's check "commands", else Solaris's)
        v = {**t["check"].get("vars", {}), "ROOT_PASSWORD": job.root_password,
             "COMMANDS": t["check"].get("commands") or "uname -a; hostname; cat /etc/wsh-lab-target; df -k;"
                         f" prtvtoc /dev/rdsk/{t.get('device', 'c0t3d0')}s2; ifconfig -a; netstat -rn",
             "CHECK": rf"(?m)^target={re.escape(job.a.target)}$", "KEYBOARD": getattr(job.a, "keyboard", None) or "us"}
        dc = t.get("dhcp_check")
        if dc and job.net.get("mode") == "dhcp":
            # the lease and the network beyond it: every regex must match (lookaheads; the scenario
            # takes one regex, and an inline (?m) is only allowed at its start)
            v["COMMANDS"] += "; " + dc["commands"]
            v["CHECK"] = "(?m)" + "".join(f"(?=[\\s\\S]*?{rx.removeprefix('(?m)')})"
                                          for rx in [v["CHECK"], *dc["expect"]])
        if job.a.user:
            # without the password field: SunOS 4 keeps the hash in /etc/passwd itself
            v["COMMANDS"] += f"; grep '^{job.a.user}:' /etc/passwd | cut -d: -f1,3-"
        if job.a.data_disk:
            v["COMMANDS"] += f"; prtvtoc /dev/rdsk/{data_disk_device(t)}s2; df -k {job.data_mount}"
        more = [post_install_checks(job)] if getattr(job.a, "post_install", None) else []
        if getattr(job, "packages", None):
            more.append(media_package_checks(job))
        if getattr(job, "layout", None):
            more.append(layout_checks(job))
        if more:
            v.update({k: "\n".join(x[k] for x in more) for k in ("MORE_COMMANDS", "MORE_EXPECT")})
        job.phase("check", t["check"]["scenario"], v, t["check"]["timeout"])


class Unattended(Scripted):
    """The installer reads its answers from a medium made on the node (answer_media.py: never from vendor
    files, nothing secret on it): written to the media storage as wsh-lab-answers-<vmid>.iso (.img for
    a floppy drive: FreeBSD 4.11's sysinstall), put
    into the target's install "answers" drive for the install phase only, then the drive is removed
    and the image deleted, whatever the install did. The install scenario types the boot line and
    answers what the answer file leaves on the screen; first boot and check are Scripted's."""

    def install(self, job):
        a, ans = job.a, job.target["install"]["answers"]
        content, ext = ("floppy", "img") if ans["drive"].startswith("floppy") else ("iso", "iso")
        if content not in (storage_content(a.media_storage) or {content}):
            raise InstallFailed(f"storage {a.media_storage} has no {content} content for the answer medium")
        volid = f"{a.media_storage}:{content}/wsh-lab-answers-{a.vmid}.{ext}"
        path = run("pvesm", "path", volid)
        if os.path.exists(path):
            raise InstallFailed(f"{path} exists already (another install of VM {a.vmid}?)")
        n = job.net
        data = answer_media.image(ans["format"], n["ip"] or DEFAULT_IP, n["netmask"] or DEFAULT_NETMASK,
                                  n.get("gateway"), n.get("dns") or (), n.get("domain"), job.hostname,
                                  getattr(job, "apt_proxy", None))
        try:
            with open(path, "wb") as f:
                f.write(data)
            job.log(f"answer medium ({ans['format']}): {volid}, {len(data)} bytes, in {ans['drive']}")
            run("qm", "set", a.vmid, f"--{ans['drive']}", drive_volume(ans["drive"], volid))
            save_config(a.vmid, a.out)
            super().install(job)
        finally:
            run("qm", "set", a.vmid, "--delete", ans["drive"], check=False)
            if os.path.exists(path):
                os.unlink(path)
            job.log(f"answer medium removed ({ans['drive']}, {volid})")


class PostInstall:
    """--post-install BUNDLE (targets.POST_INSTALL): after the first boot, the bundle's CD in its own
    drive for this phase only (removed again whatever the phase did, like Unattended's answer CD),
    then scenarios/solaris-post-install.py adds its packages onto the data disk and, with
    --local-env, sets up PATH and the user's login shell."""

    def run(self, job):
        a, b, t = job.a, targets.POST_INSTALL[job.a.post_install], targets.TARGETS[job.a.target]
        volid, drive = job.volids[b["medium"]], targets.bundle_drive(b, t)
        try:
            run("qm", "set", a.vmid, f"--{drive}", f"{volid},media=cdrom")
            job.log(f"post-install {a.post_install}: {volid} in {drive}")
            save_config(a.vmid, a.out)
            v = {"ROOT_PASSWORD": job.root_password, "BUNDLE": a.post_install, "CD": solaris_cd(drive),
                 "DIR": b["dir"], "ORDER": b.get("order", ""), "DATA_DISK": data_disk_device(t), "BASEDIR": b["basedir"],
                 "USER": a.user or "", "LOCAL_ENV": "1" if a.local_env else "", "LOGIN_SHELL": b["shell"]}
            job.phase("postinstall", "solaris-post-install.py", v, b["timeout"])
        finally:
            run("qm", "set", a.vmid, "--delete", drive, check=False)
            job.log(f"post-install CD removed ({drive})")


def post_install_checks(job):
    """The --check boot's extra commands, each with the regex its output must have: BASEDIR is the
    data disk, the bundle's commands answer, pkginfo knows every package the post-install added; with
    --local-env root's PATH, root's shell still /sbin/sh, and the user's login shell and `which bash`.
    One command per console line (the tty takes 256 characters)."""
    a, b = job.a, targets.POST_INSTALL[job.a.post_install]
    base, pkgs = b["basedir"], f"/etc/wsh-lab-{a.post_install}.pkgs"
    disk = data_disk_device(targets.TARGETS[a.target])
    pairs = [(f"df -k {base} | tail -1 | sed 's/^/df: /'", rf"df: /dev/dsk/{disk}s0\s.*\s{re.escape(base)}[ \t]*$")]
    pairs += list(b["check"])
    pairs += (bundle_compile(job) or {}).get("check", [])
    pairs.append((f"n=0; for p in `cat {pkgs}`; do pkginfo -q $p && n=`expr $n + 1`; done;"
                  f" echo pkginfo knows $n of `cat {pkgs} | wc -w` packages", r"pkginfo knows ([1-9]\d*) of \1 packages"))
    if a.local_env:
        pairs += [("echo root PATH=$PATH", rf"root PATH=\S*:{re.escape(base)}/bin"),
                  ("grep '^root:' /etc/passwd | cut -d: -f1,7", r"(?m)^root:/sbin/sh[ \t]*$")]
        if a.user:
            pairs += [(f"grep '^{a.user}:' /etc/passwd | cut -d: -f1,7", rf"(?m)^{a.user}:{re.escape(b['shell'])}[ \t]*$"),
                      # su -c doesn't start a login shell: $SHELL (the user's) -l reads what a login reads
                      (f"su - {a.user} -c '$SHELL -l -c \"which bash\"' | sed 's/^/which: /'",
                       rf"which: {re.escape(b['shell'])}[ \t]*$")]
    return {"MORE_COMMANDS": "\n".join(c for c, _ in pairs), "MORE_EXPECT": "\n".join(rx for _, rx in pairs)}


def bundle_compile(job):
    """The --post-install bundle's "compile" entry when --packages has every package its compiler needs,
    else None."""
    cc = targets.POST_INSTALL.get(getattr(job.a, "post_install", None), {}).get("compile")
    return cc if cc and set(cc["packages"]) <= set(getattr(job, "packages", None) or ()) else None


class MediaPackages:
    """--packages (and the TCX packages of --vga tcx): after the first boot (and --post-install), the
    target's install CD back in its drive for one more boot (emptied again whatever the boot did),
    where scenarios/solaris-packages.py adds the packages from its product directory with `pkgadd -n`
    onto their own BASEDIR and checks each with `pkginfo -q`."""

    def run(self, job):
        a, t = job.a, job.target
        op = t["os_packages"]
        med = next(m for m in t["media"] if m["name"] == op["medium"])
        volid = job.volids[med["name"]]
        try:
            lab.pve_set_medium(a.vmid, med["drive"], volid)
            job.log(f"packages {','.join(job.packages)}: {volid} in {med['drive']}")
            save_config(a.vmid, a.out)
            v = {"ROOT_PASSWORD": job.root_password, "PKGS": " ".join(job.packages), "PRODUCT": op["product"],
                 "CD": solaris_cd(med["drive"]),
                 "AFTER": "\n".join((bundle_compile(job) or {}).get("after", {}).get(op["product"], []))}
            job.phase("packages", "solaris-packages.py", v, op["timeout"])
        finally:
            lab.pve_set_medium(a.vmid, med["drive"], "none")
            job.log(f"packages: {med['drive']} emptied again")


class UserScripts:
    """--script FILE (repeatable): after the first boot, --post-install and --packages, one more boot in
    which root runs the user's scripts, in order, up to the first that fails (guest_scripts.py: the CD
    with them, the runner and the line that starts it). The CD is written to the media storage as
    wsh-lab-scripts-<vmid>.iso, readable by root only (a script may hold a password), sits in the
    target's own CD-ROM drive for this boot only, and is deleted whatever the boot did. The target's
    check scenario drives the boot; its CHECK only says that the runner ended, so the guest is shut
    down in the normal way also when a script failed, and the result is read from the console log."""

    def __init__(self, job):
        a = job.a
        self.volid = f"{a.media_storage}:iso/wsh-lab-scripts-{a.vmid}.iso"
        self.timeout = getattr(a, "script_timeout", None) or guest_scripts.TIMEOUT

    def path(self, job):
        """The CD's path; refuses a storage that can't hold it and a CD that is there already. Called
        before the VM is made too: neither may cost an install first."""
        if "iso" not in (storage_content(job.a.media_storage) or {"iso"}):
            raise InstallFailed(f"storage {job.a.media_storage} has no iso content for the scripts CD")
        path = run("pvesm", "path", self.volid)
        if os.path.exists(path):
            raise InstallFailed(f"{path} exists already: another install of VM {job.a.vmid} is running, or one was"
                                " killed (then delete the file)")
        return path

    def env(self, job):
        """What the scripts find in their environment."""
        a, n = job.a, job.net
        return {"WSH_LAB_TARGET": a.target, "WSH_LAB_HOSTNAME": job.hostname, "WSH_LAB_USER": a.user or "",
                "WSH_LAB_NIC": job.nic, "WSH_LAB_IP": n["ip"] or n["mode"]}

    def run(self, job):
        a, t, path = job.a, job.target, self.path(job)
        drive = guest_scripts.cd_drive(t)
        data = guest_scripts.image(job.scripts, self.env(job))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            self.medium(a.vmid, drive, self.volid)
            job.log(f"scripts {guest_scripts.names_text(job.scripts)}: {self.volid} in {drive}")
            save_config(a.vmid, a.out)
            v = {**t["check"].get("vars", {}), "ROOT_PASSWORD": job.root_password,
                 "COMMANDS": guest_scripts.command(t), "COMMANDS_TIMEOUT": self.timeout,
                 "CHECK": guest_scripts.CHECK}
            failed = None
            try:
                # the boot and the shutdown have the check's own time on top
                job.phase("scripts", t["check"]["scenario"], v, t["check"]["timeout"] + self.timeout)
            except InstallFailed as e:
                failed = str(e)
            self.verdict(job, failed)
        finally:
            try:
                self.medium(a.vmid, drive, "none")
            finally:
                os.unlink(path)
                job.log(f"scripts CD removed ({drive}, {self.volid})")

    @staticmethod
    def medium(vmid, drive, volume):
        try:
            lab.pve_set_medium(vmid, drive, volume)
        except RuntimeError as e:
            raise InstallFailed(f"scripts: {e}")

    def verdict(self, job, failed):
        """Raises InstallFailed unless every script ran and ended with 0; `failed`: why the phase itself
        failed, or None."""
        how, status, name = guest_scripts.result(console_log(os.path.join(job.a.out, "scripts")))
        why = {"failed": f"script {name} failed with exit status {status}"
                         f" (its output: {guest_scripts.LOG} in the guest)",
               "copy": f"the scripts could not be copied to {guest_scripts.WORK} in the guest (is /var full?)",
               "norunner": f"the scripts CD could not be mounted on {guest_scripts.MOUNT} in the guest"}.get(how)
        job.script_result = {"names": [s["name"] for s in job.scripts], "result": how or "unknown",
                             "script": name, "exit_status": status}
        if failed and name and how is None and re.search(r"timed out|stalled", failed):
            why = (f"script {name} had not ended when the time for the scripts was up (--script-timeout"
                   f" {self.timeout}); the VM was stopped")
        elif failed and not why:
            why = failed + (f"; script {name} was running" if name else "")
        elif failed:
            why += f"; then {failed}"
        elif how is None:
            why = "no result from the scripts on the console"
        if why:
            if job.phases and job.phases[-1]["phase"] == "scripts":
                job.phases[-1].update(code=job.phases[-1]["code"] or 1, status=why[:300])
            raise InstallFailed(why if why.startswith("scripts: ") else f"scripts: {why}")


def console_log(out):
    """A phase's serial console output as text: escape sequences, CRs and parity bits removed."""
    try:
        with open(os.path.join(out, "serial.raw"), "rb") as f:
            data = f.read()
    except OSError:
        return ""
    return bytes(b & 0x7F for b in lab.ANSI.sub(b"", data).replace(b"\r", b"")).decode("ascii")


def layout_checks(job):
    """The --check boot's commands for --layout: every file system is mounted from the slice it was given
    and swap is on its own (the sizes: `df -k` and `prtvtoc` in the check's own commands)."""
    device = job.target.get("device", "c0t3d0")
    pairs = []
    for name, i in disk_layout.slices(job.layout).items():
        if name == disk_layout.SWAP:
            pairs.append(("swap -l | sed 's/^/swap: /'", rf"swap: /dev/dsk/{device}s{i}\s"))
        else:
            pairs.append((f"df -k {name} | tail -1 | sed 's/^/slice: /'",
                          rf"slice: /dev/dsk/{device}s{i}\s.*\s{re.escape(name)}[ \t]*$"))
    return {"MORE_COMMANDS": "\n".join(c for c, _ in pairs), "MORE_EXPECT": "\n".join(rx for _, rx in pairs)}


def media_package_checks(job):
    """The --check boot's commands for --packages: pkginfo knows every package (by its instance name:
    SUNWtcx.m is SUNWtcx) and pkgchk finds their files as the packages list them (editable files
    aside, -n). One console line each."""
    names = list(dict.fromkeys(p.split(".")[0] for p in job.packages))
    n, words = len(names), " ".join(names)
    return {"MORE_COMMANDS": "\n".join([
        f"n=0; for p in {words}; do pkginfo -q $p && n=`expr $n + 1`; done; echo packages: pkginfo knows $n of {n}",
        f"n=0; for p in {words}; do pkgchk -n $p >/dev/null 2>&1 && n=`expr $n + 1`; done;"
        f" echo packages: pkgchk passes $n of {n}"]),
        "MORE_EXPECT": "\n".join([rf"packages: pkginfo knows {n} of {n}\b", rf"packages: pkgchk passes {n} of {n}\b"])}


FRAMEBUFFER_TIMEOUT = 2400  # the reconfigure boot, dtlogin, the shutdown


class Framebuffer:
    """--vga cg3|tcx|cg6|cg14|ati: the install and the first boots run on ttya (`vga: serial0`: the installers
    are driven there), then one boot on ttya (scenarios/solaris-framebuffer.py STEP=prepare: a
    temporary root login on ttya, /reconfigure), the VM's display switched (`qm set --vga`; with
    --dbus-display `display=dbus` and the CS4231's sound to the D-Bus client; ati: qemu-server adds the
    Sun keyboard and mouse), and the reconfigure boot with the console on the framebuffer (STEP=boot):
    /dev/fb (made by hand where the boot doesn't), dtlogin up, the temporary login removed, `init 5`."""

    def run(self, job):
        a, t = job.a, job.target
        v = {"ROOT_PASSWORD": job.root_password}
        job.phase("fbprepare", "solaris-framebuffer.py", {**v, "STEP": "prepare"}, t["firstboot"]["timeout"])
        opts = vga_options(t, a)
        run("qm", "set", a.vmid, *[x for k, val in opts.items() for x in (f"--{k}", val)])
        job.log("display: " + ", ".join(f"{k} {val}" for k, val in opts.items()))
        save_config(a.vmid, a.out)
        job.phase("framebuffer", "solaris-framebuffer.py", {**v, "STEP": "boot", "FB": a.vga}, FRAMEBUFFER_TIMEOUT)


def net_vars(job):
    """The network for the first-boot scenario (solaris-firstboot.py)."""
    n = job.net
    return {"NET_MODE": n["mode"], "NET_IP": n["ip"] or "", "NET_NETMASK": n["netmask"] or "",
            "NET_NETWORK": n.get("network") or "", "NET_GATEWAY": n["gateway"] or "",
            "NET_DNS": " ".join(n["dns"]), "NET_DOMAIN": n["domain"] or "", "HOSTNAME": job.hostname,
            "NET_IF": job.nic}


METHODS = {"scripted": Scripted, "unattended": Unattended}


class Job:
    """One `lab.py install` run."""

    packages = ()  # package_choice(); a Job made without __init__ (tests) has none
    scripts = ()  # guest_scripts.choice(), likewise
    script_result = None  # UserScripts.verdict()
    layout = None  # layout_choice(), likewise

    def __init__(self, a):
        self.a = a
        self.target = targets.TARGETS[a.target]
        self.root_password = a.root_password or targets.DEFAULT_ROOT_PASSWORD
        self.user_password = a.user_password or self.root_password
        self.hostname = a.hostname or self.target["hostname"]
        self.disk = disk_choice(self.target, a.disk_size)
        self.layout = layout_choice(self.target, a, self.disk)
        self.data_mount = data_mount(a)
        self.net = network_choice(self.target, a)
        self.apt_proxy = apt_proxy_choice(self.target, getattr(a, "apt_proxy", None))
        self.packages = package_choice(self.target, a)
        self.scripts = guest_scripts.choice(getattr(a, "script", None), a.target, self.target)
        self.started = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        self.t0 = time.time()
        self.phases = []
        self.volids, self.media = {}, []

    @property
    def nic(self):
        """What the guest calls its NIC (the target's `nic`, le0 for Solaris 2.x on sun4m)."""
        return self.target.get("nic", "le0")

    def net_text(self):
        return network_text(self.net, self.nic, self.target.get("dhcp_note"))

    def log(self, msg):
        line = f"[{time.time() - self.t0:7.1f}s] {msg}"
        print(line, flush=True)
        with open(os.path.join(self.a.out, "install.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def marker(self):
        t = self.target
        lines = [f"target={self.a.target}", f"title={t['title']}",
                 f"installed={self.started.isoformat().replace('+00:00', 'Z')}",
                 "by=wsh-pve e2e/sparc lab.py install", f"hostname={self.hostname}",
                 f"catalogue_tested={(t.get('tested') or {}).get('date', 'not yet')}"]
        lines += [f"medium={m['name']} sha256={m['sha256'] or 'unchecked'}" for m in self.media]
        lines.append(f"network={self.net_text()}")
        lines.append(f"disk={self.disk_text()}")
        if self.layout:
            lines.append(f"layout={disk_layout.text(self.layout)}")
        if self.a.data_disk:
            lines.append(f"data_disk={data_disk_device(t)} {self.a.data_disk}G on {self.data_mount}")
        if getattr(self.a, "post_install", None):
            lines.append(f"post_install={self.a.post_install}" + (" local_env" if self.a.local_env else ""))
        if self.packages:
            lines.append(f"packages={','.join(self.packages)} (from {self.target['os_packages']['product']})")
        if self.scripts:
            lines.append(f"scripts={guest_scripts.names_text(self.scripts)} (log: {guest_scripts.LOG})")
        if getattr(self.a, "vga", None):
            lines.append(f"vga={vga_options(self.target, self.a)['vga']}")
        if self.a.user:
            lines.append(f"user={self.a.user}")
        return "\n".join(lines)

    def console_text(self):
        """Where the finished VM's console is: the target's (serial0), or with --vga the framebuffer."""
        vga = getattr(self.a, "vga", None)
        if not vga:
            return self.target["login"]["console"].replace("<vmid>", str(self.a.vmid))
        dbus = " and the D-Bus display" if getattr(self.a, "dbus_display", False) else ""
        return (f"the {vga} framebuffer in the VM's console (VNC{dbus}) with dtlogin; serial0 has no login"
                " (root logs in on the console only)")

    def disk_text(self):
        d = self.disk
        label = f", {d['geometry']['name']} label" if d.get("geometry") else ""
        return f"{d['name']} ({d['bus']}, {d['size']} GiB image{label})"

    def phase(self, name, scenario, v, timeout, swaps=()):
        """Run one scenario against the VM (lab.run_scenario in attach mode); a stall (no end within
        `timeout` s) stops the VM, which ends the scenario with the evidence kept."""
        out = os.path.join(self.a.out, name)
        stalled, extra = threading.Event(), {}

        def on_machine(m):
            def stall():
                stalled.set()
                m.log(f"no end within {timeout}s: stopping VM {self.a.vmid}")
                run("qm", "stop", self.a.vmid, check=False)
            extra["timer"] = threading.Timer(timeout, stall)
            extra["timer"].daemon = True
            extra["timer"].start()
            if swaps:
                extra["swapper"] = MediaSwapper(m, swaps)

        self.log(f"{name}: {os.path.basename(scenario)} (timeout {timeout}s), evidence in {out}")
        try:
            res = lab.run_scenario(os.path.join(SCENARIOS, scenario), out, {k: str(val) for k, val in v.items()},
                                   pve=self.a.vmid, on_machine=on_machine)
        except SystemExit as e:  # PveMachine: qm start failed, the console is taken, ...
            raise InstallFailed(f"{name}: {e}")
        finally:
            if "timer" in extra:
                extra["timer"].cancel()
            if "swapper" in extra:
                extra["swapper"].stop.set()
        if stalled.is_set():
            res = {**res, "code": 1, "status": f"stalled: no end within {timeout}s ({res['status'].splitlines()[0]})"}
        self.phases.append({"phase": name, "scenario": scenario, "code": res["code"],
                            "status": res["status"].splitlines()[0][:300], "elapsed": res["elapsed"], "out": out})
        self.log(f"{name}: {res['status'].splitlines()[0][:200]} ({res['elapsed']}s)")
        if res["code"]:
            raise InstallFailed(f"{name}: {res['status'].splitlines()[0][:300]}")
        if vm_running(self.a.vmid):
            raise InstallFailed(f"{name}: the VM is still running after the scenario")

    def description(self, failed=None):
        t, a = self.target, self.a
        login = t["login"]
        if failed:
            head = [f"FAILED wsh-lab install of {a.target}: {failed}", f"Evidence: {a.out}", ""]
        else:
            head = []
        lines = head + [
            f"wsh-lab target: {a.target} - {t['title']}",
            f"{'Install started' if failed else 'Installed'} {self.started:%Y-%m-%d %H:%M} UTC by lab.py install"
            " (wsh-pve e2e/sparc)",
            "",
            login_line(login, self.root_password),
        ]
        if a.user:
            lines.append(f"User: {a.user} / {self.user_password}")
        if login.get("password") is not False:
            lines.append("These passwords are public lab defaults (targets.py): change them before this VM is"
                         " reachable from anywhere untrusted.")
        lines += [
            f"Console: {self.console_text()}",
            f"Hostname: {self.hostname}",
            f"Network: {self.net_text()}",
            f"Disk: {self.disk_text()}" + (f"; data disk {data_disk_device(t)} ({data_disk_bus(t)}) {a.data_disk} GiB on"
                                         f" {self.data_mount}" if a.data_disk else ""),
            *([f"Layout: {disk_layout.text(self.layout)}"] if self.layout else []),
            f"Marker: {t.get('marker', '/etc/wsh-lab-target')}",
        ]
        if self.packages:
            lines.append(f"Packages: {', '.join(self.packages)} (from the install CD, {self.target['os_packages']['product']})")
        if getattr(a, "post_install", None):
            lines.append(f"Post-install: {a.post_install} ({targets.POST_INSTALL[a.post_install]['title']})"
                         + ("; PATH in /etc/profile, the user's login shell bash (root's stays /sbin/sh)"
                            if a.local_env else ""))
        if self.scripts:
            lines.append(f"Scripts: {guest_scripts.names_text(self.scripts, ', ')} (run once as root after the"
                         f" install; log: {guest_scripts.LOG})")
        lines += [
            "Media: " + ", ".join(f"{m['name']} (sha256 {(m['sha256'] or 'unchecked')[:16]}...)" for m in self.media),
        ]
        return "\n".join(lines)

    def finish(self):
        """Eject the media and boot from the disk from now on."""
        for drive in dict.fromkeys(med["drive"] for med in self.target["media"]):
            lab.pve_set_medium(self.a.vmid, drive, "none")
        run("qm", "set", self.a.vmid, "--boot", f"order={self.target['boot']}")
        if self.target.get("install", {}).get("prom_env"):
            run("qm", "set", self.a.vmid, "--delete", "args")
            self.log("install-time prom_env removed (args)")
        if self.target.get("install", {}).get("memory"):
            run("qm", "set", self.a.vmid, "--memory", self.target["profile"]["memory"])
            self.log(f"memory {self.target['profile']['memory']} MB (the profile's) from now on")
        self.log(f"media ejected, boot order {self.target['boot']}")


def cmd_install(a):
    if a.target not in targets.TARGETS:
        sys.exit(f"unknown target {a.target!r}; `lab.py targets` lists them")
    t = targets.TARGETS[a.target]
    if t["status"] != "automated":
        sys.exit(f"{a.target} is in the catalogue only, not automated: {t['blocked']}")
    disk = disk_choice(t, a.disk_size)  # refuses a size the target can't take
    layout_choice(t, a, disk)
    network_choice(t, a)  # refuses a network setting the target doesn't support
    # settings the target's media fix (ReactOS: the answer file on its CD); their own value is accepted
    own = {"root_password": targets.DEFAULT_ROOT_PASSWORD, "hostname": t.get("hostname")}
    for opt, why in (t.get("fixed") or {}).items():
        val = getattr(a, opt, None)
        if val and val != own.get(opt):
            sys.exit(f"--{opt.replace('_', '-')}: not with {a.target} ({why})")
    if a.data_disk is not None:
        if t.get("firstboot", {}).get("scenario") != "solaris-firstboot.py":
            sys.exit(f"--data-disk: only for the Solaris targets (their first boot sets it up), not {a.target}")
        if not 1 <= a.data_disk <= 32:
            sys.exit("--data-disk takes 1-32 (GiB)")
    check_post_install(a)
    check_vga(t, a)  # first: its refusal says which targets take the framebuffer
    package_choice(t, a)  # refuses --packages where there is no tested way
    check_scripts(t, a)
    problems = export_problems(a)  # before the install: a refused export mustn't cost hours first
    if problems:
        sys.exit("\n".join(problems))
    if not shutil.which("qm"):
        sys.exit("lab.py install runs on the PVE node (as root), where qm and pvesh are")
    for opt, rx in (("--root-password", PASSWORD), ("--user-password", PASSWORD), ("--user", USERNAME)):
        val = getattr(a, opt[2:].replace("-", "_"))
        if val and not rx.fullmatch(val):
            sys.exit(f"{opt} must match {rx.pattern}")
    a.vmid = str(a.vmid)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    a.out = os.path.abspath(a.out or os.path.join("/var/lib/wsh-lab/installs", f"{a.target}-{a.vmid}-{stamp}"))
    os.makedirs(a.out, exist_ok=True)
    job = Job(a)
    method = METHODS[t["method"]]()
    result = {"target": a.target, "vmid": a.vmid, "out": a.out, "started": job.started.isoformat()}
    created = False
    try:
        if vm_exists(a.vmid):
            raise InstallFailed(f"VM {a.vmid} exists already: lab.py install never overwrites a VM")
        check_prom(a.target)  # before the media: their checksums take minutes
        if disk.get("free_size"):
            if disk["name"] not in disk["free"].get("tested", []):
                job.log(f"note: {disk['name']} is within this release's limits but was not tested with {a.target}")
            check_space(t, a, disk["size"], job.log)
        names = [m["name"] for m in t["media"]]
        if a.post_install:  # checked up front with the target's: a missing CD fails before the install
            names.append(targets.POST_INSTALL[a.post_install]["medium"])
        job.media = check_media(names, storage=a.media_storage, checksum=True)
        for row in job.media:
            job.log(f"medium {row['name']}: {row['state']}" + (f" ({row['volid']})" if row["volid"] else ""))
        bad = [r for r in job.media if not r["ok"]]
        if any(r["note"] for r in bad):
            raise InstallFailed(next(r["note"] for r in bad if r["note"]))
        if any(r["state"] == "missing" for r in bad):
            raise InstallFailed("missing media: " + ", ".join(f"{a.media_storage}:{r['content']}/{r['name']}"
                                                             for r in bad if r["state"] == "missing"))
        if bad and not a.allow_untested_media:
            raise InstallFailed("not the tested media (" + "; ".join(f"{r['name']}: {r['state']}" for r in bad)
                                + "); --allow-untested-media to use them anyway")
        job.volids = {r["name"]: r["volid"] for r in job.media}
        scripts = UserScripts(job) if job.scripts else None
        if scripts:
            scripts.path(job)
        create_vm(t, a, job.volids, a.out, job.disk)
        created = True
        job.log(f"created VM {a.vmid} ({a.name or a.target}) on {node()}")
        log_allocated(job, "after the import")
        method.install(job)
        job.finish()
        if a.data_disk:
            add_data_disk(a, a.out)
            job.log(f"data disk: {a.data_disk} GiB on {data_disk_bus(t)} ({data_disk_device(t)}), Sun-labelled")
        method.firstboot(job)
        if a.post_install:
            PostInstall().run(job)
        if job.packages:
            MediaPackages().run(job)
        if scripts:
            scripts.run(job)
        if a.check:
            method.check(job)
        if a.vga:
            Framebuffer().run(job)
        log_allocated(job, "after the install")
        run("qm", "set", a.vmid, "--description", job.description())
        if getattr(a, "export", None):
            result["stored"] = export_disk(job)
        if a.template:
            run("qm", "template", a.vmid)
            job.log(f"VM {a.vmid} is now a template")
        result.update(code=0, status="passed")
    except (InstallFailed, lab.QemuDied, lab.Timeout, OSError) as e:
        result.update(code=1, status=f"failed: {e}")
        job.log(f"FAILED: {e}")
        if created:
            if a.keep_on_failure:
                run("qm", "stop", a.vmid, check=False)
                run("qm", "set", a.vmid, "--description", job.description(failed=str(e)[:500]), check=False)
                job.log(f"VM {a.vmid} kept (--keep-on-failure), stopped")
            else:
                destroy_vm(a.vmid)
                job.log(f"VM {a.vmid} destroyed (--keep-on-failure keeps it)")
    result.update(elapsed=round(time.time() - job.t0, 1), phases=job.phases,
                  media=[{k: r[k] for k in ("name", "volid", "size", "sha256", "state")} for r in job.media],
                  packages=job.packages, scripts=job.script_result, vga=vga_options(t, a) or None)
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(summary(job, result))
    return result["code"]


def login_line(login, password):
    """The login line of the VM's notes; a DOS target has no login at all."""
    if login.get("password") is False:
        return "Login: none (no user and no password: the guest boots to its prompt)"
    return f"Login: {login['user']} / {password}"


def summary(job, result):
    a, t = job.a, job.target
    lines = ["", f"== lab.py install {a.target} -> VM {a.vmid}: {result['status']} in {result['elapsed'] / 60:.1f} min"]
    lines += [f"   {p['phase']:9} {p['elapsed']:7.0f}s  {p['status'][:100]}" for p in result["phases"]]
    if result["code"] == 0:
        lines += [("   login:    " + login_line(t["login"], job.root_password)[7:]
                   if t["login"].get("password") is False else
                   f"   login:    {t['login']['user']} / {job.root_password}"
                   + (f", {a.user} / {job.user_password}" if a.user else "") + "  (public lab defaults)"),
                  f"   console:  {job.console_text()}",
                  f"   hostname: {job.hostname}; marker {t.get('marker', '/etc/wsh-lab-target')}",
                  f"   network:  {job.net_text()}",
                  *([f"   scripts:  {guest_scripts.names_text(job.scripts, ', ')}"
                     f" (log: {guest_scripts.LOG} in the guest)"]
                    if job.scripts else []),
                  f"   start:    qm start {a.vmid}" + ("  (a template: clone it first)" if a.template else "")]
    lines.append(f"   evidence: {a.out}")
    return "\n".join(lines)


def cmd_targets(a):
    if a.json:
        print(json.dumps(targets.TARGETS, indent=1, default=str))
        return 0
    print(f"{'target':20} {'status':10} {'machine':16} {'media':44} title")
    for name, t in targets.TARGETS.items():
        p = t["profile"]
        mach = f"{p.get('machine')} {p.get('memory')}M"
        media = ", ".join(m["name"] for m in t["media"])
        print(f"{name:20} {t['status']:10} {mach:16} {media[:44]:44} {t['title']}")
        if t["status"] == "automated":
            sizes = t["disk"].get("sizes") or [f"{t['disk']['size']}G"]
            print(f"{'':20} --disk-size {' | '.join(sizes)} (tested; default {sizes[0]})")
            free = t["disk"].get("free")
            if free:
                tested = f"; tested: {', '.join(free['tested'])}" if free.get("tested") else ""
                print(f"{'':20} --disk-size {t['disk']['size']}G to {free['max']}G, any whole number ({free['why']}{tested})")
            if t.get("layout"):
                spec = t["layout"]
                end = f", within the first {spec['root_end']} MB of the disk" if spec.get("root_end") else ""
                print(f"{'':20} --layout NAME=SIZE,...|single (/ with everything on it: {sum(spec['min'].values())} MB or more{end})")
            bundles = [b for b, p in targets.POST_INSTALL.items() if name in p["targets"]]
            if bundles:
                print(f"{'':20} --post-install {' | '.join(bundles)} (with --data-disk; local media)")
            if t.get("os_packages"):
                print(f"{'':20} --packages PKG[,PKG...] (from {t['os_packages']['product']} on its install CD)")
            if t.get("vga_after"):
                dbus = "" if "ati" in t["vga_after"] else " [--dbus-display]"
                print(f"{'':20} --vga {' | '.join(t['vga_after'])}{dbus} (after the serial install)")
        else:
            print(f"{'':20} blocked: {t['blocked']}")
    print(f"\nlogin of an installed target: root / {targets.DEFAULT_ROOT_PASSWORD} unless --root-password"
          " (public lab default)")
    return 0


def cmd_media(a):
    names = list(targets.TARGETS) if not a.target else [a.target]
    if a.target and a.target not in targets.TARGETS:
        sys.exit(f"unknown target {a.target!r}")
    if not a.dir and not shutil.which("pvesh"):
        sys.exit("lab.py media looks at a PVE storage (run it on the node) or a directory (--dir)")
    if a.convert:
        return media_convert(a)
    where = a.dir or f"storage {a.storage}"
    seen, bad = {}, 0
    for name in names:
        t = targets.TARGETS[name]
        print(f"{name} ({t['status']}):")
        for med in t["media"]:
            if med["name"] not in seen:
                seen[med["name"]] = check_media([med["name"]], storage=a.storage, directory=a.dir,
                                                checksum=not a.no_checksum)[0]
            r, exp = seen[med["name"]], targets.MEDIA[med["name"]]
            bad += t["status"] == "automated" and not r["ok"]
            where_found = r["volid"] or r["path"] or f"not in {where}"
            print(f"  {r['state']:17} {med['name']:46} {exp['size']:>11}  {exp['sha256']}  {where_found}")
            if "from" in exp and r["state"] == "missing":
                if "files" in exp["from"]:
                    print(f"  {'':17} made from {', '.join(exp['from']['files'])}: lab.py media {name} --convert"
                          " <the directory with them>")
                else:
                    print(f"  {'':17} made from {exp['from']['name']}: lab.py media {name} --convert <that file>")
    notes = sorted({r["note"] for r in seen.values() if r.get("note")})
    for n in notes:
        print(f"\n{n}")
    return 1 if bad else 0


def media_convert(a):
    """lab.py media <target> --convert SOURCE: the target's medium made from SOURCE (MEDIA "from": a
    medium, or a directory with the files a "files" medium is made of), written under its expected
    name into --dir or the storage's ISO directory."""
    if not a.target:
        sys.exit("--convert needs the target whose medium it makes")
    names = [m["name"] for m in targets.TARGETS[a.target]["media"] if "from" in targets.MEDIA[m["name"]]]
    if not names:
        sys.exit(f"{a.target}'s media are used as they are; nothing to convert")
    for name in names:
        med = targets.MEDIA[name]
        if a.dir:
            dest = os.path.join(a.dir, name)
        else:
            if med["content"] not in (storage_content(a.storage) or set()):
                sys.exit(f"storage {a.storage} has no {med['content']} content")
            dest = run("pvesm", "path", f"{a.storage}:{med['content']}/{name}")
        print(f"{name}: from {a.convert} ({med['from'].get('name') or 'its files'}, {med['from']['convert']}) to {dest}")
        try:
            digest = convert_medium(name, a.convert, dest)
        except (InstallFailed, OSError) as e:
            sys.exit(f"{name}: {e}")
        print(f"{name}: written, sha256 {digest} (the tested medium)")
    return 0


def add_commands(sub):
    i = sub.add_parser("install", help="install a target into a new PVE VM (on the node, as root)")
    i.add_argument("target")
    i.add_argument("--vmid", required=True, type=int)
    i.add_argument("--storage", default="local", help="storage for the VM's disk (local)")
    i.add_argument("--media-storage", default="local", help="storage with the install media (local)")
    i.add_argument("--bridge", default="vmbr0", help="bridge for the VM's NIC (vmbr0)")
    i.add_argument("--name", help="VM name (the target's name)")
    i.add_argument("--hostname", help="the guest's host name (the target's)")
    i.add_argument("--vlan", type=int, metavar="TAG", help="VLAN tag of the VM's NIC (net0 tag=; none)")
    i.add_argument("--ip", metavar="ADDRESS|dhcp",
                   help=f"the guest's static address ({DEFAULT_IP}), or dhcp where the target supports it")
    i.add_argument("--netmask", help=f"with a static address: its netmask ({DEFAULT_NETMASK})")
    i.add_argument("--gateway", help="with a static address: the default router (none)")
    i.add_argument("--dns", metavar="A[,B,C]", help="name servers: the guest resolves host names with DNS (none)")
    i.add_argument("--domain", help="the DNS domain (and search domain) of the guest, with --dns or DHCP")
    i.add_argument("--apt-proxy", metavar="URL",
                   help="targets that fetch packages during the install (Debian's netinst): an HTTP proxy for"
                        " them, e.g. an apt-cacher-ng (WSH_LAB_APT_PROXY; none: straight to the archive). At an"
                        " address on the guest's network it replaces --gateway and --dns")
    i.add_argument("--root-password", help=f"root's password ({targets.DEFAULT_ROOT_PASSWORD}: a public default)")
    i.add_argument("--user", help="also add this user (home under /export/home; NetBSD: /home)")
    i.add_argument("--user-password", help="the user's password (the root password)")
    i.add_argument("--disk-size", metavar="SIZE",
                   help="the first disk: one of the sizes the target was tested with (`targets` lists them; "
                        "Solaris 2.6: 3G, the default, or 9G). Solaris 7 to 10 also take any other size, like 100G, "
                        "up to 1023G (IDE disks: 127G, Solaris 7's 31G); on a storage with thin disks it takes only what "
                        "the guest writes")
    i.add_argument("--layout", metavar="NAME=SIZE,...|single",
                   help="Solaris 2.6 to 10: the slices of the first disk instead of the installer's automatic layout,"
                        ' e.g. "/=4G,swap=1G,/export/home=rest" (sizes in G or M, `rest` for one of them; known names: '
                        + ", ".join(disk_layout.MOUNTS) + "), or `single`: all of it on / apart from swap")
    i.add_argument("--data-disk", type=int, metavar="GIB",
                   help="also a second, Sun-labelled disk of 1-32 GiB on scsi4 (ide1 on sun4u), newfs'd and "
                        "mounted on /data (or --data-mount)")
    i.add_argument("--data-mount", choices=DATA_MOUNTS,
                   help="with --data-disk: where it is mounted (/data; /usr/local with --post-install)")
    i.add_argument("--post-install", metavar="BUNDLE", choices=sorted(targets.POST_INSTALL),
                   help="Solaris: after the first boot, add a bundle's packages from its local CD onto the data "
                        "disk on /usr/local (sun26gnu: the owner's GNU package CD; wsh-sol-apps: a larger one made "
                        "in the lab, with gcc, perl, python and openssh; needs --data-disk)")
    i.add_argument("--local-env", action="store_true",
                   help="with --post-install: /usr/local/bin and sbin on PATH (/etc/profile, the user's .profile), "
                        "MANPATH, and bash as --user's login shell (root keeps /sbin/sh)")
    i.add_argument("--packages", metavar="PKG[,PKG...]",
                   help="Solaris 2.6 and 7 on sun4m, 7 and 8 on sun4u: after the first boot, add these packages from the"
                        " target's own install CD (Solaris_2.x/Product, Solaris_8/Product) onto their own BASEDIR, e.g."
                        " SUNWaudmo,SUNWxwoft, or SUNWhea,SUNWarc,SUNWlibm for wsh-sol-apps' gcc; --check verifies them with pkginfo and pkgchk")
    i.add_argument("--script", metavar="FILE", action="append",
                   help="Unix targets: after the first boot (and --post-install, --packages), boot once more and run"
                        " this script in the guest as root, once (its #! line is honoured, else /bin/sh); repeat for"
                        " more, run in the given order until one fails, which fails the install. Their output:"
                        f" {guest_scripts.LOG} in the guest")
    i.add_argument("--script-timeout", type=int, metavar="SECONDS",
                   help=f"what all the scripts together may take ({guest_scripts.TIMEOUT})")
    i.add_argument("--vga", choices=VGA_CHOICES,
                   help="Solaris 2.6 and 7 on sun4m (cg3, tcx), 8 on sun4u (ati); cg6 and cg14 where a target was"
                        " tested with them (its vga_after): install on the serial console,"
                        " then switch the VM to this framebuffer with a reconfigure boot, /dev/fb and dtlogin (tcx and,"
                        " on Solaris 8, ati add their packages from the CD)")
    i.add_argument("--dbus-display", action="store_true",
                   help="with --vga: vga <type>,display=dbus (with the machine's sound chip also audio0 device=<chip>,"
                        "driver=dbus: cs4231 on the SS-5, dbri on the SS-10 and SS-20)")
    i.add_argument("--check", action="store_true", help="boot once more, log in and check the marker")
    i.add_argument("--export", metavar="DIR",
                   help="with --check, when it passes: copy the first disk to DIR/install-<target>.raw (atomically,"
                        " sparse) with install-<target>.json saying what made it, for `boot-test` (e.g. /mnt/os/disks)")
    i.add_argument("--template", action="store_true", help="convert the VM to a template at the end")
    i.add_argument("--keep-on-failure", action="store_true", help="keep (stopped) instead of destroying a failed VM")
    i.add_argument("--allow-untested-media", action="store_true", help="accept media with another checksum")
    i.add_argument("--timeout", type=int, help="seconds the install phase may take (the target's)")
    i.add_argument("--keyboard", help="DOS targets: the keyboard layout KEYB loads, e.g. no (us: none)")
    i.add_argument("--out", help="evidence directory (/var/lib/wsh-lab/installs/<target>-<vmid>-<time>)")
    b = sub.add_parser("boot-test", help="boot a copy of a target's stored disk (install --export) in a new VM and"
                                         " run the target's check (on the node, as root)")
    b.add_argument("target")
    b.add_argument("--disk", required=True, help="the stored disk: <dir>/install-<target>.raw")
    b.add_argument("--vmid", required=True, type=int)
    b.add_argument("--storage", default="local", help="storage for the VM's copy of the disk (local)")
    b.add_argument("--bridge", default="vmbr0", help="bridge for the VM's NIC (vmbr0)")
    b.add_argument("--name", help="VM name (<target>-boot-test)")
    b.add_argument("--keep", action="store_true", help="keep the VM (stopped) instead of destroying it")
    b.add_argument("--out", help="evidence directory (/var/lib/wsh-lab/boot-tests/<target>-<vmid>-<time>)")
    t = sub.add_parser("targets", help="list the install targets")
    t.add_argument("--json", action="store_true")
    m = sub.add_parser("media", help="check the targets' media on a storage or in a directory")
    m.add_argument("target", nargs="?")
    m.add_argument("--storage", default="local")
    m.add_argument("--dir", help="look in this directory instead of a PVE storage")
    m.add_argument("--no-checksum", action="store_true", help="compare sizes only")
    m.add_argument("--convert", metavar="SOURCE",
                   help="make the target's converted medium from SOURCE (e.g. the SunOS CD from its raw BIN, "
                        "OpenBSD 5.9's sets CD from the release's directory), into --dir or the storage")


COMMANDS = {"install": cmd_install, "boot-test": cmd_boot_test, "targets": cmd_targets, "media": cmd_media}
