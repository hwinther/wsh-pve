#!/usr/bin/env python3
"""Write a Wolf config.toml whose Moonlight apps are PVE VMs' D-Bus displays.

usage: wolf-config.py DEFAULTS OUT APP [APP ...]
       wolf-config.py --check APP [APP ...]

DEFAULTS is Wolf's own default configuration (src/moonlight-server/state/default/
config.include.toml in Wolf's source; the node image keeps it in /usr/local/share/wolf). Its
[gstreamer] part (the encoders Wolf picks from, its sinks and audio settings) is kept as it is;
the profiles are replaced by one profile, the one Moonlight clients see, with an app per APP:

  TITLE=VMID          the VM's bus as qemu-server makes it, /run/wsh-dbus-display/VMID.sock
  TITLE=unix:path=..  any other D-Bus address of a QEMU started with -display dbus (in a
                      container, where the node's /run/wsh-dbus-display is bind-mounted elsewhere)

A TITLE that is a number is the VM's id (wolf-start's apps): the app is titled "<vmid> <name>"
(e.g. "101 win98"), the name read from the VM's bus when the config is written (the Name property
of org.qemu.Display1.VM, which QEMU fills from -name, which qemu-server sets to the VM's name, or
vm<vmid> when it has none). With WOLF_VM_NAME_DIR set, a usable name is saved there and reused
when the bus can't give one. A previous app title in OUT supplies a name for an existing setup
with no saved name. With no usable name the title is "<vmid>" alone. Titles are set when the
config is written, at Wolf's next start. Any other TITLE is used as it is.

The clients Wolf paired (its [[paired_clients]] in an existing OUT) are kept, and so is the host's
uuid (the uniqueid Moonlight clients know the host by): WOLF_UUID when it is set (also empty),
else the uuid of an existing OUT, else none (Wolf then reports an empty uniqueid, as it always did
for wolf-start's configurations).

--check (wolf-start runs it before Wolf): whether each app's bus lets this process in. A bus that
refuses it (the socket's directory closed to its uid, or dbus-daemon dropping the connection right
after it joined: what qemudbussrc reports as "The connection is closed") is named with the fix,
qm set VMID --dbus-display-uids UID, UID this process's uid as the node sees it (from
/proc/self/uid_map: an unprivileged container's root is what its lxc.idmap maps 0 to). A bus that
isn't there (the VM isn't running) is only noted: the apps wait for it. Exit 1 when a bus refused.

Each app:
  - video: qemudbussrc (the console as raw video, reconnect=true: it follows the VM through a
    stop and a start), scaled to the client's size (stretched by default, so a guest's mode
    changes fill the picture), a compositor that repeats the newest picture at the client's
    frame rate (qemudbussrc sends a buffer per change), then the client's colour settings and
    the encoder
  - audio: qemudbusaudiosrc (the guest's -audiodev dbus playback, 48 kHz stereo, reconnect=true)
  - runner: wolf-input-bridge for the same bus (Moonlight's keyboard and mouse into the guest),
    started with the session and stopped with it (with --log $BRIDGE_LOG if that is set)
  - start_virtual_compositor and start_audio_server off: no Wayland compositor and no PulseAudio

Environment:
  WOLF_HOSTNAME the host's name in Moonlight (its host list and mDNS), e.g. the PVE node's name;
                default wsh-pve. Control characters are dropped and it is cut to 63 bytes (the
                limit of a DNS-SD instance name)
  H264_ENCODER  auto (default): the encoder Wolf picks (x264enc without a GPU), on I420 in system
                memory; nvenc: nvh264enc with Wolf's NVENC settings
  SCALER        where the picture is scaled to the client's size and converted for the encoder:
                cuda: on the GPU (cudaupload of the guest's picture at its own size, then
                cudacompositor scales and repeats it, cudaconvertscale makes NV12; needs
                H264_ENCODER=nvenc and GStreamer's CUDA elements, which need NVIDIA's libnvrtc);
                cpu: videoscale, compositor and videoconvertscale on the CPU;
                auto (default): cuda with nvenc when the CUDA elements are there, else cpu
  ASPECT        stretch (default): the picture fills the client's; keep: its aspect ratio is
                kept, with black borders (a 4:3 guest on a 16:9 client)
  SRC_PROPS     more properties for qemudbussrc (e.g. shared-map=false, render-node=...)
  WOLF_UUID     the host's uuid to write (the wsh-wolf package keeps it in /var/lib/wsh-wolf/uuid);
                unset: the existing OUT's, if it has one
  WOLF_INPUT_BRIDGE  the runner's command (default wolf-input-bridge, found on Wolf's PATH; the
                wsh-wolf package's is /usr/lib/wsh-wolf/wolf-input-bridge)
"""

import contextlib
import errno
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import tomllib

# qemudbussrc sends a buffer per change of the picture and nothing while it stands still, but
# Moonlight ends a session that gets no video for 10 s (and videorate only lets a buffer go once
# the next one comes): a live compositor puts out the newest picture at the client's frame rate.
# The picture is scaled to the client's size before it: the compositor keeps the output size it
# negotiated first and draws a smaller picture after a mode change (a Glide game's 640x480 after
# a 1280x1024 desktop) unscaled in its top left corner, on its checkerboard
REPEAT = (
    "videoscale add-borders={borders} ! video/x-raw, width={{width}}, height={{height}},"
    " pixel-aspect-ratio=1/1 ! compositor background=black ! video/x-raw, framerate={{fps}}/1"
)

# SCALER=cuda: only the guest's picture, at its own (often small) size, is copied to the GPU
# (videoconvert passes it through unless cudaupload can't take its format, a 16-bit mode's
# RGB16); cudacompositor scales it to the client's size (its pad's width and height, whatever
# size comes in, so a mode change needs no renegotiation after it) and repeats the newest
# picture at the client's frame rate, in CUDA memory, which nvh264enc takes as it is.
# cudacompositor has no background property (GStreamer 1.26); its uncovered area is already
# black. Naming one breaks gst_parse's link, so the source stops "not-linked": a black client.
REPEAT_CUDA = (
    "videoconvert ! cudaupload ! cudacompositor sink_0::width={{width}}"
    " sink_0::height={{height}}{sizing} ! video/x-raw(memory:CUDAMemory), width={{width}},"
    " height={{height}}, framerate={{fps}}/1"
)
CUDA_ELEMENTS = ("cudaupload", "cudacompositor", "cudaconvertscale")

# H264_ENCODER=nvenc: NVIDIA's encoder for these apps, on system-memory NV12. Wolf's
# own NVENC pipeline isn't picked without cudaconvertscale, which needs the CUDA toolkit's runtime
# compiler (libnvrtc), not part of the driver; its encoder settings are kept
H264 = {
    "nvenc": "nvh264enc gop-size=-1 bitrate={bitrate} vbv-buffer-size={vbv_buffer_size} aud=false"
    " rc-mode=cbr zerolatency=true preset=p1 tune=ultra-low-latency multi-pass=two-pass-quarter !"
    " h264parse ! video/x-h264, profile=main, stream-format=byte-stream",
}

VIDEO_PARAMS = (
    "videoconvertscale ! videorate ! video/x-raw, width={width}, height={height}, "
    "framerate={fps}/1, format=%s, chroma-site={color_range}, colorimetry={color_space}"
)
VIDEO_PARAMS_CUDA = (
    "cudaconvertscale ! video/x-raw(memory:CUDAMemory), width={width}, height={height}, "
    "format=NV12, chroma-site={color_range}, colorimetry={color_space}, pixel-aspect-ratio=1/1"
)


def have_elements(names):
    """whether GStreamer has all these elements (the CUDA ones only when it found a GPU and
    libnvrtc when it scanned its plugins)"""
    if not shutil.which("gst-inspect-1.0"):
        return False
    return all(subprocess.run(["gst-inspect-1.0", "--exists", n], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0 for n in names)


def has_reconnect():
    """whether the installed qemudbussrc has reconnect (wsh-gst-qemu-dbus 0.4 and later): an
    unknown property would stop the pipeline from being made"""
    if not shutil.which("gst-inspect-1.0"):
        return True
    r = subprocess.run(["gst-inspect-1.0", "qemudbussrc"], capture_output=True, text=True)
    return r.returncode != 0 or "reconnect" in r.stdout


def host_uid():
    """this process's uid as the node sees it: the outside of the /proc/self/uid_map range it is
    in (an unprivileged container's root: what its lxc.idmap maps 0 to)"""
    uid = os.geteuid()
    try:
        with open("/proc/self/uid_map") as f:
            for line in f:
                inside, outside, count = (int(x) for x in line.split())
                if inside <= uid < inside + count:
                    return outside + uid - inside
    except (OSError, ValueError):
        pass
    return uid


def _pad(data, align):
    return b"\0" * (-len(data) % align)


def dbus_message(serial, fields, signature="", body=b"", kind=1):
    """a little-endian D-Bus message: kind 1 a method call, 2 a method return; fields (code,
    type, value) in order, type "o" or "s" (a string), "g" (a signature) or "u" (a uint32)"""
    head = b""
    for code, sig, value in fields + ([(8, "g", signature)] if signature else []):
        # a header field: a struct (8-aligned; the array starts at offset 16) of the code and a
        # variant, its signature and then the value (a string 4-aligned after those 4 bytes)
        head += _pad(head, 8) + bytes([code, 1]) + sig.encode() + b"\0"
        if sig == "u":
            head += struct.pack("<I", value)
        elif sig == "g":
            head += bytes([len(value)]) + value.encode() + b"\0"
        else:
            v = value.encode()
            head += struct.pack("<I", len(v)) + v + b"\0"
    msg = b"l" + bytes([kind, 0, 1]) + struct.pack("<III", len(body), serial, len(head)) + head
    return msg + _pad(msg, 8) + body


def dbus_strings(*values):
    """a body of D-Bus strings (signature "s" each)"""
    body = b""
    for value in values:
        v = value.encode()
        body += _pad(body, 4) + struct.pack("<I", len(v)) + v + b"\0"
    return body


def dbus_hello():
    """org.freedesktop.DBus.Hello, the first call on a bus, as a little-endian D-Bus message"""
    return dbus_message(1, [(1, "o", "/org/freedesktop/DBus"), (2, "s", "org.freedesktop.DBus"),
                            (3, "s", "Hello"), (6, "s", "org.freedesktop.DBus")])


# QEMU's D-Bus display: org.qemu on the VM's bus, the VM's Name on /org/qemu/Display1/VM
# (ui/dbus-display1.xml; ui/dbus.c sets it to -name's guest name, "QEMU <version>" without one)
NAME_SERIAL = 2


def get_vm_name():
    """org.freedesktop.DBus.Properties.Get of org.qemu.Display1.VM's Name, serial NAME_SERIAL"""
    return dbus_message(NAME_SERIAL, [(1, "o", "/org/qemu/Display1/VM"),
                                      (2, "s", "org.freedesktop.DBus.Properties"),
                                      (3, "s", "Get"), (6, "s", "org.qemu")],
                        "ss", dbus_strings("org.qemu.Display1.VM", "Name"))


def parse_message(buf):
    """(kind, header fields {code: value}, body, endian, length) of the D-Bus message at the start
    of buf, or None while buf holds less than one"""
    if len(buf) < 16:
        return None
    endian = "<" if buf[0:1] == b"l" else ">"
    body_len, _, fields_len = struct.unpack(endian + "III", buf[4:16])
    start = 16 + fields_len + (-(16 + fields_len) % 8)
    if len(buf) < start + body_len:
        return None
    fields, i = {}, 16
    while i < 16 + fields_len:
        i += -i % 8
        code, sig_len = buf[i], buf[i + 1]
        sig = buf[i + 2:i + 2 + sig_len].decode()
        i += 3 + sig_len
        if sig == "u":
            i += -i % 4
            fields[code] = struct.unpack(endian + "I", buf[i:i + 4])[0]
            i += 4
        elif sig == "g":
            n = buf[i]
            fields[code] = buf[i + 1:i + 1 + n].decode(errors="replace")
            i += 2 + n
        else:
            i += -i % 4
            n = struct.unpack(endian + "I", buf[i:i + 4])[0]
            fields[code] = buf[i + 4:i + 4 + n].decode(errors="replace")
            i += 5 + n
    return buf[1], fields, buf[start:start + body_len], endian, start + body_len


def variant_string(body, endian):
    """the string in a body that is one variant of type "s" (a Properties.Get reply), else None"""
    if len(body) < 3 or body[0] != 1 or body[1:2] != b"s":
        return None
    i = 4  # signature length, "s", NUL, then the string 4-aligned
    if len(body) < i + 4:
        return None
    n = struct.unpack(endian + "I", body[i:i + 4])[0]
    return body[i + 4:i + 4 + n].decode(errors="replace")


class BusConn:
    """lines (the authentication) and then D-Bus messages from a connected socket"""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b""

    def _more(self):
        data = self.sock.recv(4096)
        self.buf += data
        return bool(data)

    def readline(self):
        while b"\n" not in self.buf:
            if not self._more():
                line, self.buf = self.buf, b""
                return line
        line, _, self.buf = self.buf.partition(b"\n")
        return line + b"\n"

    def message(self):
        """the next message, or None when the bus closed the connection"""
        while True:
            m = parse_message(self.buf)
            if m:
                self.buf = self.buf[m[4]:]
                return m
            if not self._more():
                return None


def bus_connect(path, timeout):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(path)
    except BaseException:
        s.close()
        raise
    return s


def bus_join(path, timeout=2.0, calls=b""):
    """join the bus on the socket at path as qemudbussrc joins it (AUTH EXTERNAL without a uid,
    so the bus takes the kernel's, then Hello), then send calls (messages from serial 2 on):
    (state, detail, replies), state "ok", "missing", "refused" or "unknown", replies {serial:
    (kind, fields, body, endian)} of the calls answered. dbus-daemon authenticates a uid its policy
    doesn't admit, then closes the connection"""
    try:
        s = bus_connect(path, timeout)
    except OSError as e:
        if e.errno in (errno.ENOENT, errno.ECONNREFUSED):
            return "missing", e.strerror, {}
        if e.errno == errno.EACCES:
            return "refused", f"can't reach the socket ({e.strerror})", {}
        return "unknown", f"connect: {e.strerror or e}", {}
    try:
        conn = BusConn(s)
        s.sendall(b"\0AUTH EXTERNAL\r\n")
        line = conn.readline()
        if line.startswith(b"DATA"):
            s.sendall(b"DATA\r\n")
            line = conn.readline()
        if not line:
            return "refused", "the bus closed the connection while authenticating", {}
        if not line.startswith(b"OK"):
            answer = line.decode(errors="replace").strip()
            return "refused", f"the bus rejected the authentication ({answer})", {}
        s.sendall(b"BEGIN\r\n" + dbus_hello() + calls)
        hello = conn.message()
        if hello is None:
            return "refused", "the bus closed the connection after authenticating it", {}
        if hello[0] == 3:
            return "unknown", "the bus answered Hello with an error", {}
        replies, want = {}, set()
        i = 0
        while i < len(calls):
            m = parse_message(calls[i:])
            want.add(struct.unpack("<I", calls[i + 8:i + 12])[0])
            i += m[4]
        while want - set(replies):
            m = conn.message()
            if m is None:
                break
            if m[0] in (2, 3) and 5 in m[1]:
                replies[m[1][5]] = m[:4]
        return "ok", "", replies
    except socket.timeout:
        return "unknown", f"no answer within {timeout:g} s", {}
    except OSError as e:
        if e.errno in (errno.ECONNRESET, errno.EPIPE):
            return "refused", "the bus closed the connection", {}
        return "unknown", e.strerror or str(e), {}
    finally:
        s.close()


def bus_admits(path, timeout=2.0):
    """whether the bus on the socket at path lets this process in (bus_join): (state, detail)"""
    return bus_join(path, timeout)[:2]


def vm_name(path, timeout=2.0, tries=3, wait=0.3):
    """(name, why) of the VM whose D-Bus display bus is on the socket at path: its Name as QEMU
    exports it, or None and why not. A QEMU that has just started may not own org.qemu yet:
    asked again up to tries times"""
    for attempt in range(tries):
        state, detail, replies = bus_join(path, timeout, get_vm_name())
        if state == "missing":
            return None, "the VM isn't running (no bus)"
        if state != "ok":
            return None, f"its bus: {detail}"
        reply = replies.get(NAME_SERIAL)
        if reply is None:
            return None, "no answer to Properties.Get"
        kind, fields, body, endian = reply
        if kind == 2:
            name = variant_string(body, endian)
            return (name, "") if name is not None else (None, "Name isn't a string")
        error = fields.get(4, "an error")
        if error not in ("org.freedesktop.DBus.Error.ServiceUnknown",
                         "org.freedesktop.DBus.Error.NameHasNoOwner") or attempt == tries - 1:
            return None, f"Properties.Get answered {error}"
        time.sleep(wait)
    return None, "no answer"


# A name for Moonlight's app list: PVE's names are DNS names (letters, digits, '-' and '.'), so
# only another QEMU's -name can have more; anything else becomes '_', and a long one is cut
NAME_MAX = 64


def clean_name(name, vmid):
    """the VM's name for its title, "" when it has none: qemu-server's vm<vmid> for a VM without
    a name, or QEMU's "QEMU <version>" without -name (a PVE name has no space)"""
    if not name or name == f"vm{vmid}" or name.startswith("QEMU "):
        return ""
    name = "".join(c if c.isalnum() or c in " .-_" else "_" for c in name)
    name = " ".join(name.split())[:NAME_MAX].strip()
    return "" if name == f"vm{vmid}" or name.startswith("QEMU ") else name


def vm_title(vmid, name):
    """an app's title: "<vmid> <name>", or "<vmid>" without a name"""
    name = clean_name(name, vmid)
    return f"{vmid} {name}" if name else vmid


def cached_name(directory, vmid):
    """The last usable name saved for this VM, or None."""
    if directory:
        try:
            with open(os.path.join(directory, str(vmid)), encoding="utf-8") as f:
                return clean_name(f.read(), vmid) or None
        except (OSError, UnicodeError):
            pass
    return None


def remember_name(directory, vmid, name):
    """Atomically replace this VM's saved name. Return whether it changed."""
    name = clean_name(name, vmid)
    if not directory or not name or cached_name(directory, vmid) == name:
        return False
    os.makedirs(directory, mode=0o700, exist_ok=True)
    f = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                    prefix=".name-", delete=False)
    try:
        with f:
            f.write(name)
        os.replace(f.name, os.path.join(directory, str(vmid)))
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f.name)
    return True


def observe_name(directory, vmid, name):
    """Keep a usable name from the bus even if the VM stops before the next start."""
    try:
        remember_name(directory, vmid, name)
    except OSError as e:
        print(f"VM {vmid}: couldn't save its name: {e}", file=sys.stderr)


def app_title(title, address, name_of=None, *, name_dir=None, previous_name=None):
    """(title, why) of an app: a TITLE that is a VM's id becomes "<vmid> <name>" with the name
    from the VM's bus (name_of(path)), or stays "<vmid>" with why it has no name; any other TITLE
    stays as it is"""
    if not title.isdigit():
        return title, ""
    if not address.startswith("unix:path="):
        return title, "not a socket address"
    name, why = (name_of or vm_name)(address[len("unix:path="):].split(",")[0])
    full = vm_title(title, name)
    if full != title:
        observe_name(name_dir, title, name)
        return full, ""
    fallback = cached_name(name_dir, title) or previous_name
    if fallback:
        return vm_title(title, fallback), ""
    return title, why or f"no name (QEMU's Name is {name!r})"


DEFAULT_HOSTNAME = "wsh-pve"
HOSTNAME_MAX = 63  # bytes: a DNS-SD instance name (RFC 6763, 4.1.1), which Wolf announces


def wolf_hostname(env):
    """(host name, warning) from WOLF_HOSTNAME: control characters dropped, cut to HOSTNAME_MAX
    bytes (not inside a character), DEFAULT_HOSTNAME when that leaves nothing"""
    raw = env.get("WOLF_HOSTNAME") or ""
    name = " ".join("".join(c for c in raw if c.isprintable()).split())
    data = name.encode()
    if len(data) > HOSTNAME_MAX:
        name = data[:HOSTNAME_MAX].decode(errors="ignore").rstrip()
    if not name:
        return DEFAULT_HOSTNAME, (f"WOLF_HOSTNAME={raw!r} has no printable characters: using"
                                  f" {DEFAULT_HOSTNAME}" if raw else "")
    if name != raw:
        return name, f"WOLF_HOSTNAME={raw!r}: using {name!r}"
    return name, ""


def app_address(spec):
    """(title, D-Bus address) of an APP argument"""
    title, _, target = spec.partition("=")
    if target.isdigit():
        return title, f"unix:path=/run/wsh-dbus-display/{target}.sock"
    return title, target


def check(specs):
    """--check: 1 when a bus refused this process (the fix on stderr), else 0"""
    uid = host_uid()
    who = f"uid {uid} on the node"
    if os.geteuid() == 0 and uid != 0:
        who += " (this container's root)"
    refused = 0
    for spec in specs:
        title, address = app_address(spec)
        if not address.startswith("unix:path="):
            continue
        path = address[len("unix:path="):].split(",")[0]
        name = os.path.basename(path)
        vmid = name[:-5] if name.endswith(".sock") and name[:-5].isdigit() else None
        vm = f"VM {vmid}" if vmid else title
        state, detail = bus_admits(path)
        if state == "refused" and detail.startswith("can't reach the socket"):
            refused = 1
            print(f"wolf-config.py: {vm}: access to its D-Bus display bus ({path}) was denied for"
                  f" {who}: {detail}. The VM may not be running, or its dbus-display-uids doesn't"
                  f" list {uid}. On the node, check qm status {vmid or '<vmid>'} first; if it runs:"
                  f" qm set {vmid or '<vmid>'} --dbus-display-uids {uid} (uids separated by ';' if"
                  " it lists others), then restart the VM", file=sys.stderr)
        elif state == "refused":
            refused = 1
            print(f"wolf-config.py: {vm}: its D-Bus display bus ({path}) refused {who}: {detail}."
                  f" The VM's dbus-display-uids doesn't list {uid}. On the node, as root: qm set"
                  f" {vmid or '<vmid>'} --dbus-display-uids {uid} (uids separated by ';' if it"
                  " lists others), then restart the VM (its bus's policy is written when it"
                  " starts)", file=sys.stderr)
        elif state == "missing":
            print(f"wolf-config.py: {vm}: no D-Bus display bus at {path} ({detail}): the VM isn't"
                  " running (or has no vga display=dbus); its app waits for it", file=sys.stderr)
        elif state == "unknown":
            print(f"wolf-config.py: {vm}: couldn't check its D-Bus display bus at {path}:"
                  f" {detail}", file=sys.stderr)
    return refused


def toml_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return toml_str(v)
    if isinstance(v, list):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    raise ValueError(f"can't write {v!r}")


def read_config(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return {}


def previous_vm_names(config):
    """Names from the last generated Moonlight profile, for upgrades without saved names."""
    names = {}
    profiles = config.get("profiles")
    if not isinstance(profiles, list):
        return names
    for profile in profiles:
        if not isinstance(profile, dict) or profile.get("id") != "moonlight-profile-id":
            continue
        apps = profile.get("apps")
        if not isinstance(apps, list):
            continue
        for app in apps:
            if not isinstance(app, dict) or not isinstance(app.get("title"), str):
                continue
            vmid, _, name = app["title"].partition(" ")
            if vmid.isdigit() and clean_name(name, vmid):
                names.setdefault(vmid, name)
    return names


def host_uuid(env, config):
    """the uuid to write: WOLF_UUID when set (also empty), else the existing config's (or None)"""
    if "WOLF_UUID" in env:
        return env["WOLF_UUID"].strip()
    uuid = config.get("uuid")
    return uuid if isinstance(uuid, str) else None


def paired_clients(config):
    """the [[paired_clients]] of an existing config (Wolf writes them there when a client pairs),
    as TOML, so writing the config again keeps the pairings"""
    out = []
    for c in config.get("paired_clients", []):
        out.append("[[paired_clients]]")
        out += [f"{k} = {toml_value(v)}" for k, v in c.items() if not isinstance(v, dict)]
        for k, v in c.items():
            if isinstance(v, dict):
                out.append(f"[paired_clients.{k}]")
                out += [f"{k2} = {toml_value(v2)}" for k2, v2 in v.items()]
        out.append("")
    return out


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--check":
        return check(sys.argv[2:])
    if len(sys.argv) < 4:
        print(__doc__, file=sys.stderr)
        return 2
    defaults = open(sys.argv[1]).read()
    existing = read_config(sys.argv[2])
    keep = paired_clients(existing)
    uuid = host_uuid(os.environ, existing)
    name_dir = os.environ.get("WOLF_VM_NAME_DIR")
    previous_names = previous_vm_names(existing) if name_dir else {}
    start = defaults.find("[gstreamer]")
    end = defaults.rfind(")for_c++_include")
    if start < 0:
        print(f"{sys.argv[1]}: no [gstreamer] section", file=sys.stderr)
        return 1
    gst = defaults[start:end if end > start else len(defaults)]
    hostname, warning = wolf_hostname(os.environ)
    if warning:
        print(f"wolf-config.py: {warning}", file=sys.stderr)
    out = [
        '# Written by wolf-config.py: PVE VMs\' D-Bus displays as Moonlight apps',
        f"hostname = {toml_str(hostname)}",
        *([] if uuid is None else [f"uuid = {toml_str(uuid)}"]),
        "config_version = 7",
        *([] if keep else ["paired_clients = []"]),
        "",
        "[[profiles]]",
        'id = "moonlight-profile-id"',
        "",
    ]
    log = f" --log {os.environ['BRIDGE_LOG']}" if os.environ.get("BRIDGE_LOG") else ""
    bridge = os.environ.get("WOLF_INPUT_BRIDGE") or "wolf-input-bridge"
    encoder = os.environ.get("H264_ENCODER", "auto")
    src_props = f" {os.environ['SRC_PROPS']}" if os.environ.get("SRC_PROPS") else ""
    if encoder != "auto" and encoder not in H264:
        print(f"H264_ENCODER={encoder}: auto or one of {', '.join(H264)}", file=sys.stderr)
        return 2
    scaler = os.environ.get("SCALER") or "auto"
    aspect = os.environ.get("ASPECT") or "stretch"
    if scaler not in ("auto", "cuda", "cpu") or aspect not in ("stretch", "keep"):
        print(f"SCALER={scaler} ASPECT={aspect}: SCALER is auto, cuda or cpu, ASPECT stretch or"
              " keep", file=sys.stderr)
        return 2
    if scaler == "cuda" and encoder != "nvenc":
        print("SCALER=cuda needs H264_ENCODER=nvenc", file=sys.stderr)
        return 2
    if scaler == "auto":
        scaler = "cuda" if encoder == "nvenc" and have_elements(CUDA_ELEMENTS) else "cpu"
    elif scaler == "cuda" and not have_elements(CUDA_ELEMENTS):
        print(f"SCALER=cuda: GStreamer has no {', '.join(CUDA_ELEMENTS)} here (libnvrtc, the"
              " GPU's devices?): the apps won't stream until it has", file=sys.stderr)
    reconnect = " reconnect=true" if has_reconnect() else ""
    print(f"wolf-config.py: H264_ENCODER={encoder} SCALER={scaler} ASPECT={aspect}"
          + ("" if reconnect else " (this wsh-gst-qemu-dbus has no reconnect: the apps end their"
             " stream when the VM stops)"), file=sys.stderr)
    if scaler == "cuda":
        repeat = REPEAT_CUDA.format(
            sizing=" sink_0::sizing-policy=keep-aspect-ratio" if aspect == "keep" else "")
        video_params = VIDEO_PARAMS_CUDA
    else:
        repeat = REPEAT.format(borders="true" if aspect == "keep" else "false")
        # x264enc takes I420, nvh264enc NV12 (or RGB) in system memory
        video_params = VIDEO_PARAMS % ("NV12" if encoder == "nvenc" else "I420")
    titles = []
    for spec in sys.argv[3:]:
        title, address = app_address(spec)
        title, why = app_title(title, address, name_dir=name_dir,
                               previous_name=previous_names.get(title))
        if why:
            print(f"wolf-config.py: VM {title}: titled {title!r}, without its name: {why} (read again at"
                  " Wolf's next start)", file=sys.stderr)
        titles.append(title)
        out += [
            "[[profiles.apps]]",
            f"title = {toml_str(title)}",
            "start_virtual_compositor = false",
            "start_audio_server = false",
            "",
            "[profiles.apps.runner]",
            'type = "process"',
            f"run_cmd = {toml_str(bridge + ' --address ' + address + log)}",
            "",
            "[profiles.apps.video]",
            f"source = {toml_str(f'qemudbussrc address={address}{reconnect}{src_props} ! {repeat}')}",
            f"video_params = {toml_str(video_params)}",
            *([f"h264_encoder = {toml_str(H264[encoder])}"] if encoder != "auto" else []),
            "",
            "[profiles.apps.audio]",
            f"source = {toml_str(f'qemudbusaudiosrc address={address}{reconnect}')}",
            "",
        ]
    print(f"wolf-config.py: host {hostname!r}, apps: {', '.join(map(repr, titles))}", file=sys.stderr)
    out += keep
    with open(sys.argv[2], "w") as f:
        f.write("\n".join(out) + "\n" + gst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
