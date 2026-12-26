#!/usr/bin/env python3
"""Boots wisp's shell on a native QEMU and saves the machine at the first prompt as a migration
stream, for the Browser SPARC page to start from (`-incoming file:...`) instead of booting.

    make-snapshot.py <machines.json> <arch>[/<mode>|/all] <qemu dir> <files dir> <out dir> [memory MB]

<machines.json> is the page's machine table (docs/public/browser-sparc/machines.json), <arch> one
of its keys. The native QEMU (<qemu dir>/<qemu>) must be built from the same tree as the
WebAssembly one (same version, same patches), and the machine options must be the page's exactly,
including the file paths inside the page's file system (/fw/..., /wisp/...), since the firmware and
the kernel are loaded again before the incoming migration replaces the RAM. <files dir> holds the
page's files by their page names (firmware, kernel); they are linked to those paths. Writes
<out dir>/<snapshot>-<memory>m.state (the stream) and <snapshot>-<memory>m.log (the console
transcript up to the prompt, which the page shows in the terminal before it resumes).

Modes: without one, the serial shell (the machine's own options and kernel). A machine with a
"display" in the table has display modes as well (its "modes": "fb", wisp's framebuffer kernel
at its shells, "doom", fbDOOM at its title screen, "wshdemo", wshdemo in its first part), each
with the display's devices, kernel, data disk (unless the mode has "disk": false) and kernel
command line and a snapshot of its own. A mode with a "device" runs on
another of the machine's displays (the display's "devices": sun4u's Creator3D next to its standard
VGA), whose fields replace the display's own, and says with "kind" which of the three it is;
`<arch>/<mode>` makes one of them, `<arch>/all` the serial one and every display mode. The snapshot
is taken once the console shows the mode's first "ready" string (the prompt; fbDOOM's 70th frame;
wshdemo's first frame-rate line in the cube). The display devices run with -display none here and
-display emscripten in the page, the sound card on -audiodev none here and -audiodev emscripten there:
the display and audio backends have no migration state, the devices do.
Standard library only.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def load_machines(path, sound=None):
    """machines.json. Without sound (SOUND=0, for the interpreter's build, which is too slow to mix it) the
    display modes lose their card and start their programs silent, as the page does then."""
    with open(path, encoding="utf-8") as f:
        machines = json.load(f)
    if sound is None:
        sound = os.environ.get("SOUND", "1") != "0"
    if not sound:
        for machine in machines.values():
            display = machine.get("display") or {}
            display.pop("sound", None)
            for entry in display.get("modes", {}).values():
                entry["append"] = entry["append"].replace("-sound.rsp", ".rsp").replace(" -slowsnd", "")
    return machines


def prompt(arch):
    """wisp's shell prompt on <arch>, without its colours."""
    return f"wisp:{arch}>"


SERIAL = "serial"


def modes(machine):
    """The machine's modes: the serial shell, then its display modes (if it has a display)."""
    return [SERIAL, *machine.get("display", {}).get("modes", {})]


def display_mode(machine, mode):
    """(display, mode entry) for a display mode, the display with the mode's own device in place of
    its default one ("device", one of the display's "devices"); (None, None) for the serial shell."""
    if mode in (None, SERIAL):
        return None, None
    display = machine["display"]
    entry = display["modes"][mode]
    if "device" in entry:
        display = {**display, **display["devices"][entry["device"]]}
    return display, entry


def kind(mode, entry):
    """What a display mode does: "fb" (wisp's shells), "doom" (fbDOOM) or "wshdemo" (the 3dfx demo
    through the software renderer), by its "kind" or its key."""
    return entry.get("kind", mode)


def ready(arch, machine, mode=None):
    """What the console shows when the machine is ready to be saved: the prompt, or the mode's first
    "ready" string."""
    _display, entry = display_mode(machine, mode)
    return entry["ready"][0] if entry else prompt(arch)


def kernel_path(machine, mode=None):
    display, _entry = display_mode(machine, mode)
    return "/wisp/" + (display or machine)["kernel"]


def disk_path(display):
    return "/disk/" + display["disk"]["file"]


def memory_of(machine, mode=None, memory=None):
    """-m: the display's own for a display mode (its snapshots are taken with it), else the given
    or the machine's default."""
    display, _entry = display_mode(machine, mode)
    if display:
        return display["memory"]
    return memory or machine["memory"]


def machine_args(machine, memory=None, mode=None):
    """The page's QEMU options for one machine and mode, less the console's -chardev (the page's
    is a pipe, these scripts use a socket) and with -display none and -audiodev none (the page's are
    emscripten). Keep in step with docs/public/browser-sparc/browser-sparc.js."""
    display, entry = display_mode(machine, mode)
    if not display:
        return [
            *machine["args"], "-m", str(memory or machine["memory"]), "-nodefaults",
            "-display", "none", "-monitor", "none", "-serial", "chardev:console",
            "-kernel", kernel_path(machine), "-append", machine["append"],
        ]
    disk = []
    if entry.get("disk", True) and display.get("disk"):
        disk = ["-drive", f"file={disk_path(display)},format=raw,{display['disk']['drive']}"]
    sound = ["-audiodev", "none,id=snd0", *display["sound"]["args"]] if display.get("sound") else []
    return [
        *machine["args"], *display["args"], *sound, "-m", str(display["memory"]), "-nodefaults",
        "-display", "none", "-monitor", "none", "-serial", "chardev:console", *disk,
        "-kernel", kernel_path(machine, mode), "-append", entry["append"],
    ]


def page_files(machine, mode=None):
    """{page file name: path in the page's file system} for the firmware, the kernel and, in a
    display mode, the display's own ROM and the data disk."""
    display, entry = display_mode(machine, mode)
    files = {**machine["files"], **(display or {}).get("files", {}),
             (display or machine)["kernel"]: kernel_path(machine, mode)}
    if display and entry.get("disk", True) and display.get("disk"):
        files[display["disk"]["file"]] = disk_path(display)
    return files


def link_files(machine, files_dir, mode=None):
    """The page's paths as symlinks to <files dir>, where they are missing (this runs in a build
    container)."""
    for name, path in page_files(machine, mode).items():
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.symlink(os.path.abspath(os.path.join(files_dir, name)), path)


def snapshot_name(machine, memory=None, mode=None):
    _display, entry = display_mode(machine, mode)
    return f"{(entry or machine)['snapshot']}-{memory_of(machine, mode, memory)}m"


def connect(path, deadline):
    while True:
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(path)
            return s
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def drain(sock, seconds):
    """What the console prints in the next <seconds>."""
    data = b""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        sock.settimeout(left)
        try:
            more = sock.recv(65536)
        except TimeoutError:
            break
        if not more:
            break
        data += more
    return data


class Qmp:
    def __init__(self, sock):
        self.f = sock.makefile("rwb")
        self._read()  # greeting
        self.cmd("qmp_capabilities")

    def _read(self):
        while True:
            msg = json.loads(self.f.readline())
            if "event" not in msg:
                return msg

    def cmd(self, name, **args):
        self.f.write(json.dumps({"execute": name, "arguments": args}).encode() + b"\n")
        self.f.flush()
        reply = self._read()
        if "error" in reply:
            raise RuntimeError(f"{name}: {reply['error']}")
        return reply["return"]


def main():
    machines_json, spec, qemu_dir, files_dir, out = sys.argv[1:6]
    arch, _sep, mode = spec.partition("/")
    machine = load_machines(machines_json)[arch]
    memory = int(sys.argv[6]) if len(sys.argv) > 6 else None
    for m in (modes(machine) if mode == "all" else [mode or SERIAL]):
        snapshot(arch, machine, m, qemu_dir, files_dir, out, memory)


def snapshot(arch, machine, mode, qemu_dir, files_dir, out, memory=None):
    """Boots one machine in one mode and saves it once the console is ready."""
    memory = memory_of(machine, mode, memory)
    os.makedirs(out, exist_ok=True)
    name = snapshot_name(machine, memory, mode)
    want = ready(arch, machine, mode)
    root = tempfile.mkdtemp(prefix="wsh-snap-")
    try:
        link_files(machine, files_dir, mode)
        con = os.path.join(root, "console.sock")
        qmp_path = os.path.join(root, "qmp.sock")
        args = [os.path.join(qemu_dir, machine["qemu"])] + machine_args(machine, memory, mode) + [
            "-chardev", f"socket,id=console,path={con},server=on,wait=on",
            "-qmp", f"unix:{qmp_path},server=on,wait=off",
        ]
        proc = subprocess.Popen(args)
        deadline = time.monotonic() + 30
        s = connect(con, deadline)
        transcript = b""
        s.settimeout(120)
        start = time.monotonic()
        while want not in ANSI.sub("", transcript[-300:].decode("utf-8", "replace")):
            try:
                data = s.recv(65536)
            except TimeoutError:
                data = b""
            if not data:
                tail = ANSI.sub("", transcript[-2000:].decode("utf-8", "replace"))
                raise RuntimeError(f"{arch} {mode}: no {want!r}: the console closed or went quiet after:\n{tail}")
            transcript += data
        print(f"{arch} {mode}: {want!r} after {time.monotonic() - start:.1f} s", file=sys.stderr)
        # let the guest settle in its read() (in a display mode, the framebuffer shell's prompt or
        # fbDOOM's next frames as well). What it prints until the stream is complete is part of the
        # transcript: the saved machine has printed it.
        transcript += drain(s, 0.5 if mode == SERIAL else 3)
        q = Qmp(connect(qmp_path, time.monotonic() + 10))
        # Migrated while running (QEMU stops it for the last pass): a machine stopped first would
        # arrive paused, since the run state travels with the stream.
        state = os.path.join(out, name + ".state")
        if os.path.exists(state):
            os.unlink(state)
        q.cmd("migrate", uri=f"file:{os.path.abspath(state)}")
        while True:
            status = q.cmd("query-migrate").get("status")
            if status == "completed":
                break
            if status in ("failed", "cancelled"):
                raise RuntimeError(f"migration {status}")
            transcript += drain(s, 0.2)
        transcript += drain(s, 0.2)
        q.cmd("quit")
        proc.wait(timeout=30)
        with open(os.path.join(out, name + ".log"), "wb") as f:
            f.write(transcript)
        print(f"{state}: {os.path.getsize(state)} bytes", file=sys.stderr)
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
