# wsh-gst-qemu-dbus

The optional `wsh-gst-qemu-dbus` package: GStreamer sources and an input bridge for QEMU's D-Bus
display, the pieces a streaming server on a PVE node (stage 3 of the 3dfx/streaming plan in
`ROADMAP.md`) is built from. How to use them on a node is in the docs,
[Display reference, "Streaming sources (GStreamer)"](../../docs/src/content/docs/reference/display.md#streaming-sources-gstreamer).

- **`qemudbussrc`**: the picture of a console as live raw video. It registers a listener on
  `Console_<n>` of the VM's bus and copies what QEMU sends: the pixels (`Scanout`/`Update`), the
  console's surface in shared memory (`ScanoutMap`/`UpdateMap`, offered unless `shared-map=false`),
  or a dmabuf (`ScanoutDMABUF`/`UpdateDMABUF`, `-display dbus,gl=on`), read before each
  `UpdateDMABUF` is answered, so the guest's GL frames wait for a copy, not for the pipeline. A
  linear dmabuf (Mesa's llvmpipe through `/dev/udmabuf`) is mapped; any other layout (a GPU's tiled
  one, NVIDIA's block-linear) is imported through EGL (`src/qemudbusgl.c`: an EGLImage on the GPU's
  EGL device, drawn into a framebuffer as `BGRx` and read back with `glReadPixels`; the rows are
  read again 20 ms later, since NVIDIA's driver doesn't make the read wait for QEMU's drawing).
  `dmabuf-import=mmap` keeps to linear ones, `dmabuf-import=egl` reads all through EGL (the tests),
  `render-node=` picks the GPU. When the VM stops it sends EOS, or with `reconnect=true` keeps the
  last picture and listens to the VM's next run (also starting before the VM runs). See
  [When the VM is off](#when-the-vm-is-off) for what it sends meanwhile.
- **`qemudbusaudiosrc`**: the guest's playback (`-audiodev dbus`) as live PCM, scaled by the guest
  mixer's volume (`apply-volume`), with silence in real time while the guest plays nothing
  (`silence`), so the stream has no gaps and its timestamps never go back; `reconnect=true` as for
  `qemudbussrc`.
- **`qemu-dbus-input`**: keyboard, buttons, relative and absolute motion from text commands on
  standard input to the console's `Keyboard` and `Mouse` interfaces, as relative or absolute motion
  as the guest's pointer takes it (`IsAbsolute`); it prints `closed` and exits 3 when QEMU leaves
  the bus. The protocol is in `debian/qemu-dbus-input.1`.

The code is ours (C, GLib/GIO and GStreamer 1.26 from Debian 13, built with meson). It doesn't use
qemu-display's Rust crates: GStreamer elements and QEMU's D-Bus display are both GLib, so GIO's
D-Bus covers the listener protocol in a few hundred lines, with no crates to vendor.

| File | What it is |
| --- | --- |
| `src/qemudbus.c` | The connection: the bus, `org.qemu`, a listener on a peer-to-peer connection, its own thread |
| `src/gstqemudbussrc.c` | `qemudbussrc` |
| `src/qemudbusgl.c` | The EGL import of dmabufs that can't be mapped |
| `src/qemudbusoffline.c` | The offline picture: the last picture dimmed, red text in a built-in 5x7 font with descenders |
| `src/gstqemudbusaudiosrc.c` | `qemudbusaudiosrc` |
| `src/qemu-dbus-input.c` | `qemu-dbus-input` |
| `version.sh` | The package version from git: `0.<N>+g<sha7>` |
| `build.Dockerfile`, `build.sh` | The build in Debian 13 (`make wsh-gst-qemu-dbus`): meson, dpkg-buildpackage, lintian |
| `debian/` | The packaging and the bridge's man page |
| `test.sh`, `tests/stream_test.py` | The end-to-end test: wisp guests through the pipelines and the bridge (CI: `wsh-gst-qemu-dbus.yml`) |
| `tests/offline-test.c` | The offline picture on a frame of each format (meson's test, run by the package build) |
| `tests/refused-test.c` | The offline picture's text against fake buses: no socket or nobody on it is off; a socket closed to the client, or a bus that closes the connection while or after authenticating it, refused; a stop while it waits comes back at once (meson's tests) |
| `tests/offline_frame.py` | Tells test.sh's frames apart: the dark or dimmed offline picture, or a real one |
| `tests/gst-listener.py` | `qemudbussrc` in place of `e2e/3dfx/dbus-listener.py` (`DBUS_LISTENER=` in `e2e/3dfx/test.sh`) |

## When the VM is off

With `reconnect=true` (the Wolf apps of `e2e/streaming/wolf-config.py`), a stopped VM used to leave
the last picture on the client: `qemudbussrc` sent nothing until the next run, and the live
compositor after it repeated that picture, so a Moonlight user couldn't tell the VM was off. Now,
when QEMU closes the listener's connection (the VM stopped, or the display connection went away)
and the element starts waiting for the next run, it sends one more buffer, the offline picture:
the last picture it sent, dimmed to about a third, with red text on a darker band in the middle,
by default

```text
<name> is off - waiting for it to start
since 2026-12-10 14:03:12
```

When the VM runs but its bus refuses the element (`qemudbussrc` in a container whose uid the VM's
`dbus-display-uids` doesn't list), the VM isn't off, so the picture says that instead:

```text
<name>: its D-Bus display refused this container
check the VM's dbus-display-uids
since 2026-12-10 14:03:12
```

The element tells the two apart as `bus_join()` of `e2e/streaming/wolf-config.py` does: no socket,
or nobody listening on it (`ENOENT`, `ECONNREFUSED`), is a VM that isn't running; a socket it may
not reach (`EACCES`), or a bus that closes or rejects the connection while it authenticates or
right after (as `dbus-daemon` does to a uid its policy doesn't admit), is a refusal. It also says
a refusal as a warning, with the `qm set <vmid> --dbus-display-uids <uid>` command. When the answer
changes while it waits (the VM stopped, then started without the container's uid, or the other way
round) it sends the picture again with the other text.

`<name>` is the VM's name (the `Name` of `org.qemu.Display1.VM`, QEMU's `-name`, which qemu-server
sets to the VM's name), read at each connect; before the element has ever connected it is
`VM <vmid>` from `vmid` or the socket's name (`/run/wsh-dbus-display/<vmid>.sock`), else `The VM`.
The time is the local time it went away (or started waiting). Before any picture (the element
started while the VM was off) it is a dark frame: at the negotiated caps, or 1024x768 `BGRx` when
nothing was negotiated yet, so a Moonlight session to a VM that is off now gets a picture instead
of no video. The offline picture keeps the negotiated caps (format, size, stride: drawn on a copy
of the last buffer), so it goes into the CPU compositor and the `cudaupload` path as any frame.
The new run's first picture replaces it (and renegotiates if its size differs, as a mode change
does). The element sends it once per loss.

- `offline-overlay` (default `true`): `false` keeps the old behaviour (nothing until the next run).
  It only acts with `reconnect=true`; without it the element sends EOS as before.
- `offline-text`: the text, `%n` the name, `%t` the date and time, `%%` a `%`, and `|` (or a newline)
  starts a new line. `%` placeholders rather than `{name}`, and `|` rather than `\n`, so the text
  can go into Wolf's pipeline strings, which Wolf formats with `{...}` itself and GStreamer's
  parser drops backslashes from. Printable ASCII only; other characters are drawn as `?`. In a
  pipeline: `qemudbussrc vmid=<vmid> reconnect=true offline-text="%n is off|ask the admin to start it"`.
- `refused-text`: the text when the VM's bus refuses the element, in the same format (default
  `%n: its D-Bus display refused this container|check the VM's dbus-display-uids|since %t`).

The text is drawn with a 5x7 bitmap font (with descenders) built into the plugin
(`src/qemudbusoffline.c`), scaled by whole pixels to the picture (the longest line fills at most
9/10 of its width), on rows unpacked to ARGB and packed back with GStreamer's own format
functions, so every format the element gives (`BGRx` .. `RGB15`) gets the same picture. No cairo, pango or fontconfig: the package's dependencies stay
as they were, and the Wolf container needs no fonts.

What it doesn't show:

- A reboot (`qm reboot`, or the guest rebooting) keeps QEMU running and its D-Bus connection up,
  so there is no offline picture then, which is right: the guest's own picture shows the reboot.
- A paused VM (`qm suspend`) looks over D-Bus like a VM whose picture stands still: QEMU keeps the
  connection and sends nothing. The element can't tell the two apart, so a paused VM shows its
  last picture as before.

## Build and test

```sh
make wsh-gst-qemu-dbus                   # build/wsh-gst-qemu-dbus/wsh-gst-qemu-dbus_<version>_amd64.deb
                                         # (meson's test of the offline picture runs in the build)
# the guests: kernel-fb-x86_64, -aarch64 and -sparc32 of the wisp-fb release (SHA256SUMS there)
docker run --rm --device /dev/udmabuf -v "$PWD:/src:ro" -v "$PWD/build/wsh-gst-qemu-dbus:/deb:ro" \
  -v "$KERNELS:/kernels:ro" -v "$OUT:/out" debian:trixie sh /src/packages/wsh-gst-qemu-dbus/test.sh \
  /deb/wsh-gst-qemu-dbus_<version>_amd64.deb /out
```

`test.sh` runs QEMU (the published pve-qemu-kvm) as qemu-server does, on a bus with qemu-server's
policy, and the clients as an unprivileged member of `wsh-display`. Runs (`RUNS`): `x86_64` (std
VGA, PS/2 mouse, AC97: the shared map), `aarch64` (virt, bochs-display, virtio tablet, AC97,
`shared-map=false`: pixels in the messages), `x86_64-gl` (the 3dfx binary with `dbus,gl=on`,
llvmpipe through `/dev/udmabuf`: dmabufs; skipped without `/dev/udmabuf`), `x86_64-egl` (the same
with `dmabuf-import=egl`: the dmabufs through EGL, on Mesa's software device) and `sparc32` (SS-5,
cg3, CS4231, Sun mouse).
The reconnect step (a VM stopped and started again under `reconnect=true` pipelines) also checks
the offline picture: one dark 1024x768 frame before the VM's first run, one dimmed copy of the
last frame with the VM's name when it stops, and the next run's frames replacing it.
Each checks the newest frame against QEMU's screendump pixel for pixel, `keytest` and `mousetest`
in the guest through the bridge, a 440 Hz tone from `soundtest` without a dropout in the WAV the
audio pipeline wrote, and that the video pipeline ends by itself when QEMU quits.
After the runs, the clients as the root of an unprivileged container (a user namespace whose root
is the host's uid 100000; `docker run --security-opt seccomp=unconfined`, else skipped) on a bus
set up as qemu-server does for `dbus-display-uids: 100000`, and the ones that must stay out (uid
200000, uid 100000 on a VM's bus that doesn't name it, a node user outside `wsh-display`).

A bus that won't have the client (the socket's directory closed to its uid, or dbus-daemon
dropping it right after it joined, which GLib reports only as `The connection is closed`) gives an
error that says so and names the fix, with the uid as the node sees it (from `/proc/self/uid_map`):
`the VM's D-Bus display bus refused this client (The connection is closed): uid 300000, as the
node sees it, may not use it. Add it to the VM's dbus-display-uids on the node (qm set 100
--dbus-display-uids 300000, then restart the VM; uids are separated by ';'), or run the client as
root or a member of wsh-display on the node`. `qemudbussrc` and `qemudbusaudiosrc` start with the
error `Can't listen to QEMU's D-Bus display: the VM's bus refused this client` (audio: `D-Bus
audio`); with `reconnect=true` it is a warning once (then a `GST_WARNING` line a minute) and they
keep trying, as for a VM that isn't running.

The clients authenticate with `G_DBUS_CONNECTION_FLAGS_CROSS_NAMESPACE`: `AUTH EXTERNAL` without a
uid, so the bus (and QEMU, on the listener's connection) takes the uid the kernel reports for the
socket. In a user namespace the uid the client sees isn't that one, and the bus would refuse it.

With real GL frames (the 3dfx Glide and Mesa guests), with the package and `python3-gi`,
`gir1.2-gstreamer-1.0` and `gir1.2-gst-plugins-base-1.0` installed in the container first:

```sh
GLIDE_DISPLAY=dbus DBUS_LISTENER=/src/packages/wsh-gst-qemu-dbus/tests/gst-listener.py \
  sh /src/e2e/3dfx/test.sh - /out
```

## Not there yet

- Dmabufs as dmabufs: frames are copied to system memory. A dmabuf output (`memory:DMABuf`) for a
  hardware encoder, held until the encoder is done with it, is the next step.
- The EGL import still copies: the frame goes from the GPU to system memory (`glReadPixels`), as
  the linear path's copy does.
- The cursor: `CursorDefine`/`MouseSet` are answered but the cursor isn't drawn into the picture.
- `ScanoutDMABUF2` (multi-plane, sub-rectangles) isn't offered, so QEMU uses `ScanoutDMABUF`.
- QEMU's peer-to-peer mode (`-display dbus,p2p=yes` with QMP `add_client`): only a bus address.
