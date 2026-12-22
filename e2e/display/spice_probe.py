#!/usr/bin/env python3
"""Connect to a SPICE server as a client (spice-gtk's GLib library, as remote-viewer and PVE's
SPICE console use it) and print what the display channels show, one JSON line per change:

    {"event": "display", "id": 0}                                       a display channel
    {"event": "primary", "channel": 0, "width": 1024, "height": 768, "format": 32}
    {"event": "monitors", "channel": 0, "max": 4, "heads": [{"id": 0, "surface": 0, "x": 0, "y": 0,
                                                             "width": 1024, "height": 768}, ...]}

The heads are the channel's "monitors" property (the guest's monitors configuration, sent by QXL
when the guest turns heads on): a GArray of SpiceDisplayMonitorConfig, which PyGObject can't
convert, so it is read with g_object_get through ctypes.

Run by display_matrix.py next to the guest (a separate process, so the GLib main loop stays out of
the harness):

    spice_probe.py /path/spice.sock [seconds]           a SPICE server on a unix socket, no ticket
    spice_probe.py --config file.json [seconds]         PVE's remote-viewer settings (spiceproxy):
                                                        proxy, host, tls-port, password, ca,
                                                        host-subject, as remote-viewer gets them

Exit status 2 when the library isn't there (python3-gi, gir1.2-spiceclientglib-2.0).
"""
import ctypes
import ctypes.util
import json
import os
import sys
import tempfile

try:
    import gi
    gi.require_version("SpiceClientGLib", "2.0")
    from gi.repository import GLib, GObject, SpiceClientGLib
except (ImportError, ValueError) as ex:
    print(json.dumps({"event": "error", "error": f"no spice-gtk: {ex}"}), flush=True)
    sys.exit(2)


def on(obj, signal, handler):
    """GObject's connect: spice-gtk's Session and Channel have their own connect() (to the server)."""
    GObject.Object.connect(obj, signal, handler)


def emit(**kw):
    print(json.dumps(kw), flush=True)


class _GArray(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("len", ctypes.c_uint)]


class _MonitorConfig(ctypes.Structure):  # SpiceDisplayMonitorConfig
    _fields_ = [(n, ctypes.c_uint) for n in ("id", "surface_id", "x", "y", "width", "height")]


_gobject = ctypes.CDLL(ctypes.util.find_library("gobject-2.0") or "libgobject-2.0.so.0")
_gobject.g_object_get.restype = None
_gobject.g_array_unref.argtypes = [ctypes.c_void_p]
ctypes.pythonapi.PyCapsule_GetPointer.restype = ctypes.c_void_p
ctypes.pythonapi.PyCapsule_GetPointer.argtypes = [ctypes.py_object, ctypes.c_char_p]


def monitors(channel):
    """The display channel's "monitors": [{"id", "surface", "x", "y", "width", "height"}]."""
    ptr = ctypes.pythonapi.PyCapsule_GetPointer(channel.__gpointer__, None)
    arr = ctypes.c_void_p()
    _gobject.g_object_get(ctypes.c_void_p(ptr), b"monitors", ctypes.byref(arr), None)
    if not arr.value:
        return []
    ga = _GArray.from_address(arr.value)
    heads = (_MonitorConfig * ga.len).from_address(ga.data) if ga.len else []
    out = [{"id": h.id, "surface": h.surface_id, "x": h.x, "y": h.y, "width": h.width, "height": h.height}
           for h in heads]
    _gobject.g_array_unref(arr)
    return out


def configure(session, config):
    """PVE's remote-viewer settings on the session (spiceproxy's answer)."""
    with open(config) as f:
        c = json.load(f)
    ca = c.get("ca", "").replace("\\n", "\n")
    fd, ca_file = tempfile.mkstemp(suffix=".pem")
    with os.fdopen(fd, "w") as f:
        f.write(ca)
    session.set_property("host", c["host"])
    session.set_property("tls-port", str(c["tls-port"]))
    session.set_property("password", c["password"])
    session.set_property("ca-file", ca_file)
    if c.get("host-subject"):
        session.set_property("cert-subject", c["host-subject"])
    if c.get("proxy"):
        session.set_property("proxy", c["proxy"])
    return ca_file


def main():
    args = sys.argv[1:]
    session = SpiceClientGLib.Session()
    ca_file = None
    if args[0] == "--config":
        ca_file = configure(session, args[1])
        args = args[2:]
    else:
        session.set_property("unix-path", args[0])
        args = args[1:]
    seconds = float(args[0]) if args else 120
    loop = GLib.MainLoop()

    def channel_new(_session, channel):
        if isinstance(channel, SpiceClientGLib.DisplayChannel):
            cid = channel.get_property("channel-id")
            emit(event="display", id=cid)

            def primary_create(_c, fmt, width, height, _stride, _shmid, _data):
                emit(event="primary", channel=cid, width=width, height=height, format=int(fmt))

            def monitors_changed(c, _pspec):
                emit(event="monitors", channel=cid, max=c.get_property("monitors-max"), heads=monitors(c))

            on(channel, "display-primary-create", primary_create)
            on(channel, "notify::monitors", monitors_changed)
            channel.connect()
        elif isinstance(channel, SpiceClientGLib.MainChannel):
            on(channel, "channel-event", lambda _c, ev: emit(event="main", state=int(ev)))
        # SPICE_CHANNEL_ERROR_CONNECT (20) and up: connect, TLS, link, auth, IO
        on(channel, "channel-event", lambda c, ev: int(ev) >= 20 and emit(
            event="error", error=f"{type(c).__name__} channel event {int(ev)}"))

    on(session, "channel-new", channel_new)
    if not session.connect():
        emit(event="error", error="connect failed")
        return 1
    GLib.timeout_add(int(seconds * 1000), loop.quit)
    loop.run()
    session.disconnect()
    if ca_file:
        os.unlink(ca_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
