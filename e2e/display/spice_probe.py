#!/usr/bin/env python3
"""Connect to a SPICE server as a client (spice-gtk's GLib library, as remote-viewer and PVE's
SPICE console use it) and print what the display channel shows, one JSON line per change:

    {"event": "primary", "width": 1024, "height": 768, "format": 32}

(The channel's "monitors" property, a GArray, can't be read from Python; the primary surface is
what the client draws.)

Run by display_matrix.py next to the guest (a separate process, so the GLib main loop stays out of
the harness), with the server's unix socket: spice_probe.py /path/spice.sock [seconds]
Exit status 2 when the library isn't there (python3-gi, gir1.2-spiceclientglib-2.0).
"""
import json
import sys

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


def main():
    path = sys.argv[1]
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 120
    loop = GLib.MainLoop()
    session = SpiceClientGLib.Session()
    session.set_property("unix-path", path)

    def primary_create(_channel, fmt, width, height, _stride, _shmid, _data):
        emit(event="primary", width=width, height=height, format=int(fmt))

    def channel_new(_session, channel):
        if isinstance(channel, SpiceClientGLib.DisplayChannel):
            emit(event="display", id=channel.get_property("channel-id"))
            on(channel, "display-primary-create", primary_create)
            channel.connect()
        elif isinstance(channel, SpiceClientGLib.MainChannel):
            on(channel, "channel-event", lambda _c, ev: emit(event="main", state=int(ev)))

    on(session, "channel-new", channel_new)
    if not session.connect():
        emit(event="error", error="connect failed")
        return 1
    GLib.timeout_add(int(seconds * 1000), loop.quit)
    loop.run()
    session.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
