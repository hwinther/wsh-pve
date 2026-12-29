---
title: Display Reference
description: A reference page for the display hardware panel.
---

QEMU provides various display devices and options to emulate graphical output in virtual machines. This section outlines the available display devices and configuration options for managing graphical output in QEMU, ensuring compatibility with a wide range of guest operating systems and use cases.
The PVE WSH patches add graphic cards to the UI and adds support for X forwarding via GTK or GL, and an experimental 3DFX/Mesa passthrough option.

## Graphic card options

- tcx: TCX framebuffer (sparc only)
- cg3: CG3 framebuffer (sparc only), this is the preferred graphics card for sparc
- ati: ATI Rage Pro (sparc64 only), the Ultra 5/10's graphics, for Solaris 8-10 with X. It turns on the machine's Sun keyboard and mouse (`sun-keyboard=on`) as well; there is no separate option for them. Its video memory is 4 MiB; `memory=8` (4, 6 or 8) gives Solaris 24-bit colour at 1280x1024. See [The ATI Rage Pro on sun4u](/guides/sparc/#the-ati-rage-pro-on-sun4u)
- On sparc64's `sun4v-ldom` there is no graphics card: the display is the hypervisor console on `serial0` (`Serial terminal 0`, the default) or none
- On sparc64's Sun Ultra 2 (`ultra2`): `cg6` (GX/TurboGX, 1152x900, the default), `serial0` or none
- ffb: Creator3D (sparc64 only), Sun's UPA graphics card, for the consoles, Solaris's X and Sun OpenGL. `res=` picks one of the real card's video modes, up to 1920x1200 at 75 Hz (`res=max`); 1152x900 at 66 Hz by default. `hires-3d=1` keeps the double buffering and Z buffer in hardware above 1280x1024 (faster Sun OpenGL; a real card can't). See [The Creator3D on sun4u](/guides/sparc/#the-creator3d-on-sun4u)
- cirrus: Cirrus Logic GD5446 - for Windows 95 and later and other guests with a Cirrus driver; 16-bit colour works best (QEMU's default card before QEMU 2.2; see [QEMU's display options](https://www.qemu.org/docs/master/system/invocation.html#hxtool-3), `-vga cirrus`)

![Graphics card selection](../../../assets/displaycard.png)

## Server

Unset by default, if it is set to an X display value such as :0 (or 192.168.0.100:0) it will force GTK or SDL output depending on the other options that are set.

![Display menu](../../../assets/display.png)

## Enable 3DFX/Mesa

Experimental feature - it must be used in conjunction with the 3DFX/MESA drivers in Windows 9x/2000/ME.

Without a server, the Glide and OpenGL frames show in the VM's console (noVNC), rendered offscreen on the node; with a server they show in an SDL window on that X display.

See the [3DFX / Mesa passthrough guide](/guides/3dfx/) for how the host QEMU build and the guest drivers are paired by revision, and where to download the matching driver release.

## 3DFX/Mesa display

`mesa-display` picks the QEMU display a VM with 3DFX/Mesa enabled gets next to its VNC console:

- `none` (the default, **Default (read back)**): no `-display`; the Glide and OpenGL frames are read back into the console.
- `egl-headless` (**egl-headless (dmabuf)**): `-display egl-headless`, a display with GL that takes the Glide and OpenGL frames as a dmabuf and reads them into the console for VNC. It needs a GPU's render node or `/dev/udmabuf` on the node, and is slower than the default with Mesa's software renderer.

```sh
qm set 120 --vga std,mesa=1,mesa-display=egl-headless
```

In the web UI it is **Hardware > Display > 3DFX/Mesa display**, shown for x86 VMs while **Enable 3DFX/Mesa** is checked and the graphic card has a VNC console. Refused without `mesa=1`, with a `server` and with `none` or `serial*`; refused at start on a node with neither a render node nor `/dev/udmabuf`. When to use which and what the node needs: [Choosing the display](/guides/3dfx/#choosing-the-display-3dfxmesa-display).

## D-Bus display

`display=dbus` gives QEMU its D-Bus display (`-display dbus`) next to the VNC console: QEMU exports
the screen, the sound (with the audio driver `dbus`) and keyboard and mouse input over D-Bus, for a
client on the same node, such as a streaming server. The VNC console (noVNC) stays as it is.

```sh
qm set 130 --vga std,display=dbus
qm set 130 --vga std,display=dbus,dbus-refresh=14 --audio0 device=AC97,driver=dbus
qm set 120 --vga std,mesa=1,mesa-display=dbus   # 3DFX/Mesa: the D-Bus display with OpenGL
```

- **Its own bus.** QEMU owns the fixed name `org.qemu` on its bus, so each VM gets a bus of its own:
  qemu-server starts `wsh-dbus-display@<vmid>.service`, a `dbus-daemon`, before QEMU, and QEMU
  connects to `unix:path=/run/wsh-dbus-display/<vmid>.sock`
  (`-display dbus,addr=unix:path=...`). The stop (or the cleanup after QEMU exits) stops it and
  removes the socket. The directory is `root:wsh-display 0750` (the socket in it is `0777`, as
  dbus-daemon makes it), so only root and the group reach the socket; the bus's policy
  (`/usr/share/qemu-server/dbus-display.conf`) lets root own `org.qemu` and lets root and the
  members of the group `wsh-display` (created by the qemu-server package) connect and call it.
  Nobody else may connect, except the uids in `dbus-display-uids`. A client in a privileged
  container gets the directory bind-mounted; one in an unprivileged container also needs its uid
  in `dbus-display-uids` (see [On a node](#on-a-node)).
- **`dbus-display-uids`** (a VM option, `uid[;uid...]`, only root may set it): host uids that may
  use this VM's bus besides root and `wsh-display`, such as the root of an unprivileged container
  that streams the VM (`100000` with PVE's default mapping). At the VM's start qemu-server writes
  the VM's bus configuration (`/run/qemu-server/<vmid>.dbus-display.conf`: the shared policy plus
  each uid, which may connect and call `org.qemu` but not own a name), gives each uid a user on the
  node if it has none (`wsh-display-<uid>`, no home, no login shell: dbus-daemon refuses a uid it
  can't look up, whatever the policy says) and an ACL entry `--x` on `/run/wsh-dbus-display`, which
  goes when no running VM names the uid any more. Other VMs' buses still refuse the uid.
  Without the D-Bus display the uids stay in the VM's configuration, unused, so the VM can
  switch to another display (such as `vga: serial0`) and back without setting them again.
- **Without GL** (`display=dbus`) it works with every graphic card that has a picture: `std`,
  `cirrus`, `vmware`, `virtio`, and on sparc `tcx`, `cg3`, `cg6` and `cg14` (SS-5 and the other
  sparc32 machines) and sun4u's `std` and `ati` (the Rage Pro, its keys and pointer going to the Sun
  keyboard and mouse of `sun-keyboard=on`). The client gets the console's pixels
  (`Scanout`/`Update`, or a shared memory map).
- **With GL** (`mesa-display=dbus`, the 3dfx binary): `-display dbus,gl=on`; the Glide and OpenGL
  frames reach the client as dmabufs, and the VNC console gets them read back (once per display
  refresh, by QEMU's own patch, as egl-headless does). It needs what egl-headless needs: a GPU's
  render node or `/dev/udmabuf`; see [Choosing the display](/guides/3dfx/#choosing-the-display-3dfxmesa-display).
- **`dbus-refresh`** (milliseconds, 1 to 1000): how often QEMU looks at the screen for changes and
  updates the client while one listens. QEMU's default is 30 ms, about 33 updates a second; 14
  suits a 70 Hz guest mode. A VGA's changes reach the client at most that often.
- **Sound**: `audio0: ...,driver=dbus` adds `-audiodev dbus` and ties it to the display
  (`audiodev=`); the client registers an `AudioOutListener` and gets the PCM.
- **The client goes or the bus goes**: QEMU keeps running when the client disconnects or is
  killed, and also when the `dbus-daemon` dies; the D-Bus display is then gone until the VM is
  restarted, while VNC goes on.

In the web UI it is **Hardware > Display > D-Bus display** and **D-Bus refresh (ms)**, and the audio
device's **Backend Driver > D-Bus** (`dbus-display-uids` only on the command line and in the API).
Refused: `dbus-refresh`, the audio driver `dbus` or `dbus-display-uids` without the D-Bus display; the D-Bus display with a `server` (SDL), with `qxl*`, `virtio-gl`, `none` or
`serial*`, and together with `mesa-display=egl-headless` (QEMU has one display next to VNC).

To look at a running VM's bus as root:

```sh
busctl --address=unix:path=/run/wsh-dbus-display/130.sock tree org.qemu
```

## RDP (qemu-rdp)

The optional package `wsh-qemu-rdp` serves a VM's D-Bus display over RDP, with sound: any RDP
client (FreeRDP, Remmina, Windows' Remote Desktop Connection) gets the screen, keyboard, mouse and
the guest's audio through rdpsnd. It is [qemu-rdp](https://gitlab.com/marcandre.lureau/qemu-display)
from Marc-André Lureau's qemu-display project (IronRDP; RemoteFX and bitmap codecs, no H.264), at a
pinned commit with a few changes of ours (`packages/wsh-qemu-rdp` in wsh-pve). It is a stopgap
until the Moonlight streaming path; it needs no GPU.

```sh
apt install wsh-qemu-rdp
qm set 130 --vga std,display=dbus --audio0 device=AC97,driver=dbus   # sparc32 SS-5: cg3 and cs4231
systemctl enable --now wsh-qemu-rdp@130
cat /etc/wsh-qemu-rdp/130.conf                                        # address, port, user, password
```

- **One unit per VM.** `wsh-qemu-rdp@<vmid>.service` runs qemu-rdp on the VM's bus
  (`/run/wsh-dbus-display/<vmid>.sock`) as the user `wsh-qemu-rdp`, a member of `wsh-display`
  (the package creates both), with systemd's sandboxing. It is bound to the bus's unit
  `wsh-dbus-display@<vmid>`: enabled, it starts whenever qemu-server starts the bus (`qm start`) and
  stops with it (`qm stop`, and the cleanup after QEMU exits). `systemctl enable --now` starts it at
  once if the VM runs. The enablement is per node: after a migration, enable it on the new node.
  qemu-server isn't changed for it: the VM's `vga` needs only `display=dbus` (or `mesa-display=dbus`).
- **Configuration**: `/etc/wsh-qemu-rdp/<vmid>.conf` (root, `0600`), written at the first start and
  read at each start (`systemctl restart wsh-qemu-rdp@<vmid>` after a change):
  - `LISTEN` (default `127.0.0.1`) and `PORT` (default 20000 + VMID; set it for a VMID of 40000 or
    more). By default only the node itself can connect: use an SSH tunnel
    (`ssh -L 20130:127.0.0.1:20130 root@node`, then connect to `localhost:20130`), or set
    `LISTEN=0.0.0.0` to open it to the node's networks.
  - `RDP_USER` (`rdp`) and `RDP_PASSWORD` (24 random letters and digits, generated): the login.
  - `CERT` and `KEY`: a TLS certificate and key (PEM) of your own. Without them the node gets a
    self-signed certificate (RSA 3072, ten years, the node's host name) in `/var/lib/wsh-qemu-rdp`
    at the first start; its SHA-256 fingerprint is in the unit's journal, to compare with what the
    client shows the first time.
  - `LOG`: qemu-rdp's log level (`error`, `warn` by default, `info`, `debug`, `trace`), in the journal.
- **Authentication and encryption**: qemu-rdp offers only NLA (CredSSP, with NTLM, over TLS); the
  client must send the configured user name and password before it gets a picture, and a client
  without NLA (plain RDP or TLS-only security) is refused. One user name and password per VM; the
  domain is ignored. Without a password qemu-rdp would refuse every client, so the unit won't start
  without one. qemu-rdp has no other access control (no per-user accounts, no client certificates),
  hence the default of listening on the node only.
- **Sound**: with `audio0: ...,driver=dbus` the guest's playback goes to the client through rdpsnd,
  as Opus where the client offers it (FreeRDP does) or PCM, at 48 kHz: qemu-server gives the
  audio driver `dbus` `out.frequency=48000` and QEMU resamples the guest's rate to it (qemu-rdp
  passes QEMU's samples on unconverted and has only 48 kHz formats; at QEMU's default 44.1 kHz it
  dropped every buffer). Tested with AC97 on x86 and the SS-5's CS4231. No recording (the guest's
  microphone).
- **Mouse**: with an absolute pointer in the guest (PVE's default USB tablet, `tablet: 1`, or
  virtio's) the client's pointer positions are passed as they are. With only a relative mouse (a
  PS/2 mouse with `tablet: 0`, Windows 9x and DOS VMs, the SPARCstation's Sun mouse), the change
  from the last position is passed (our patch; upstream passed nothing then), and the guest's own
  pointer acceleration applies, so its pointer drifts from the client's as with VNC's relative mode.
  The buttons and the wheel work either way.
- **Resize**: when the guest changes its mode, the client's window follows (firmware text mode to
  the kernel's framebuffer, for instance). A client that asks for a size of its own (FreeRDP's
  `/dynamic-resolution`) passes it to QEMU as the display's size hint, which only a guest driver
  that reads it acts on (virtio-gpu's; not tested).
- **Speed**: in the tests (TCG, no GPU, client on the same node), a key typed in FreeRDP reached
  the guest's serial line in 15-17 ms, and a full-screen picture change reached the client's window
  within about 0.2 s; RemoteFX at that screen came through pixel for pixel.
- **Not there**: H.264/AVC (RemoteFX and bitmaps only, so a full-screen game moves a lot of data;
  fine on a LAN, heavy over the Internet), USB redirection (in newer qemu-rdp, from crates not on
  crates.io yet), audio recording, multiple monitors, the clipboard: the VM's bus lets QEMU answer
  calls but not call qemu-rdp's clipboard object (the policy allows method calls to `org.qemu`
  only), and QEMU would need a clipboard agent in the VM too.

To test a VM's server from the node itself (FreeRDP 3 from Debian, `freerdp3-x11`):

```sh
xfreerdp3 /v:127.0.0.1:20130 /u:rdp /p:"$(sed -n 's/^RDP_PASSWORD=//p' /etc/wsh-qemu-rdp/130.conf)" \
  /cert:tofu /sound
```

## Streaming sources (GStreamer)

The optional package `wsh-gst-qemu-dbus` has the pieces a streaming server on the node takes a VM's
D-Bus display from: two GStreamer sources and an input bridge (`packages/wsh-gst-qemu-dbus` in
wsh-pve). They are the first part of the Moonlight streaming path (stage 3 in the ROADMAP); the
server built on them, Wolf, is in [Streaming to Moonlight](#streaming-to-moonlight). They need no
GPU.

```sh
apt install wsh-gst-qemu-dbus gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good
qm set 130 --vga std,display=dbus --audio0 device=AC97,driver=dbus
gst-launch-1.0 qemudbussrc vmid=130 ! videoconvert ! autovideosink        # the picture
gst-launch-1.0 qemudbusaudiosrc vmid=130 ! audioconvert ! autoaudiosink   # the sound
qemu-dbus-input --vmid 130                                                 # input, one command per line
```

- **Who may**: root, a member of `wsh-display`, or a uid in the VM's `dbus-display-uids` (the bus's
  policy, see [D-Bus display](#d-bus-display)). The clients authenticate without naming a uid
  (GLib's `CROSS_NAMESPACE`), so they also work from a user namespace (an unprivileged container),
  where the uid they see isn't the one the bus sees.
  `vmid=` is short for `address=unix:path=/run/wsh-dbus-display/<vmid>.sock`; `console=` picks
  another console than 0. Each element registers its own listener, so they run next to each other,
  next to qemu-rdp and next to VNC.
- **`qemudbussrc`** gives raw video in the console's own format (`BGRx` for the usual 32-bit
  consoles, at the guest's resolution; a mode change renegotiates), one buffer per change of the
  picture, timestamped when it was taken (a live source with a variable frame rate: put `videorate`
  after it for a fixed one). Without GL it takes the console's surface through a shared memory map
  (or, with `shared-map=false`, the pixels in each update). With GL (`mesa-display=dbus`) QEMU hands
  it each frame as a dmabuf; it copies the changed part out and answers at once, since QEMU holds
  the guest's GL frames until the client answers (0.07-0.4 ms on average in the tests, single frames
  up to 14 ms on a busy host). A linear dmabuf (Mesa's software renderer through `/dev/udmabuf`) is
  mapped; a GPU's tiled one (NVIDIA's block-linear) is imported through EGL on the GPU's render
  node, drawn into a framebuffer and read back (`glReadPixels`, 0.7 ms on average for 1280x800 on a
  GTX 1080), and the rows are read once more 20 ms later, since NVIDIA's driver doesn't make the
  read wait for QEMU's drawing (without that the last frame missed rows now and then). The
  property `dmabuf-import` is `auto` (that), `mmap` (linear only, other frames dropped) or `egl`
  (all through EGL); `render-node=` picks the GPU when there are several. The element needs the
  GPU's EGL library where it runs (NVIDIA's, in a container: see [On a node](#on-a-node)). The
  mouse cursor isn't drawn into the picture. When the VM stops it ends the stream (EOS); with
  `reconnect=true` it doesn't: it keeps the last picture, tries every half second to listen on the
  VM's bus again (qemu-server gives the VM's next run a new bus on the same socket path), and goes
  on with the next run's picture (renegotiating if its size changed). It then also starts while the
  VM isn't running and waits for it. Meanwhile downstream gets one buffer, the offline picture
  (`offline-overlay=true`, the default): the last picture dimmed, with red text such as
  `win98 is off - waiting for it to start` and the local time it went away (the name is QEMU's
  `-name`, read from the VM's bus; `offline-text=` changes the text, `%n` the name, `%t` the time,
  `|` a new line), or a dark 1024x768 frame when it has sent no picture yet. A VM whose bus refuses
  the client (it runs, but its `dbus-display-uids` doesn't list the container's uid) gets
  `<name>: its D-Bus display refused this container` and `check the VM's dbus-display-uids`
  instead (`refused-text=`, the same format), and the picture is sent again when that answer
  changes while the element waits. A live `compositor`
  after it (as in Wolf's apps) repeats that until the next run's first picture replaces it, so a
  stream survives a VM restart and the client can see that the VM is off. A reboot keeps QEMU and
  its connection, so it shows no offline picture; a paused VM (`qm suspend`) can't be told from a
  still picture over D-Bus and shows its last picture.
- **`qemudbusaudiosrc`** gives the guest's playback as raw PCM as QEMU sends it (48 kHz signed
  16-bit stereo with qemu-server's audio driver `dbus`), in 10 ms buffers. QEMU passes the guest
  mixer's volume and mute separately; the element applies them (`apply-volume=false` passes the
  samples as they are). A listener that registers while the guest has muted its codec gets that
  mute with the stream (pve-qemu `wsh/0396`; before it a new listener played everything at full
  volume until the guest changed the volume again, so a fresh `gst-launch` could hear sound a
  running Wolf session, which had the mute, kept silent). The guest plays at its rate when the
  host runs QEMU's audio timer late (pve-qemu `wsh/0434`; before it the backend's mixing buffer
  was one 10 ms Write, and a timer 2 ms late at every run played 48 kHz at 40 kHz). A Solaris 10
  guest on the Ultra 5/10's CS4231 played its 72 s demo in 84.5 s behind the D-Bus display for
  another reason, the codec's gap after each buffer once the mixer has one buffer loaded
  (`wsh/0436`, see `submodules/SPARC.md`). QEMU sends nothing while the guest
  plays nothing; the element fills that with silence in real time (`silence=false` doesn't), so
  the stream has no gaps and its timestamps
  run on without jumping back: a gap made Wolf's `audiorate` push the whole pause as silence at
  once when the sound came, and the leaky queue before it dropped the sound's start meanwhile.
  `reconnect=true` works as for `qemudbussrc`: silence goes on while the VM is stopped, and the
  next run's sound follows.
- **`qemu-dbus-input`** reads lines like `key 30 1` (Linux key code, press) and `key 30 0`
  (release), `btn left 1`, `wheel -1`, `rel 10 5` and `abs 640 400` (or `abs X Y W H`, scaled from a
  W x H client window), and sends them to the console's keyboard and mouse. QEMU takes absolute
  positions only from an absolute pointer in the guest (PVE's USB tablet, `tablet: 1`, or virtio's)
  and relative motion only from a relative one (PS/2 with `tablet: 0`, the Sun mouse); the bridge
  converts either to what the guest has, and says `mode absolute` or `mode relative`. `query` gives
  the mode and the console's size, `sync` waits for QEMU's answers. Keys still down when its input
  ends are released. When QEMU leaves the bus (the VM stopped) it prints `closed` and exits with
  status 3, so a caller can start it again for the VM's next run (as `wolf-input-bridge` does).
  `man qemu-dbus-input` has the whole protocol.
- **Tested** (`packages/wsh-gst-qemu-dbus/test.sh`, in CI; TCG, no GPU): wisp's framebuffer
  kernels on x86 (std VGA, PS/2, AC97), on aarch64's virt (virtio tablet, AC97), on the SS-5 (cg3,
  CS4231, Sun mouse) and on x86 with `dbus,gl=on` (the dmabufs mapped, and again through EGL on
  Mesa's software device): the frame identical to QEMU's screendump, keys in the guest 5 ms after
  the bridge read them, relative and absolute motion and buttons, a 440 Hz tone of 2.00 s at
  440.0 Hz without a dropout, the end of stream when QEMU quits, and with `reconnect=true` a VM
  stopped and started again with its bus (both elements started before the VM, kept running while
  it was stopped and went on with its next run; the bridge exited 3). Also through PVE (`qm start` of a
  `display=dbus` and a `mesa-display=dbus` VM), and on a node with an NVIDIA GPU: a
  `mesa-display=dbus` VM's block-linear dmabufs through EGL, the frame identical to QEMU's
  screendump in four runs out of four.

## Streaming to Moonlight

A [Moonlight](https://moonlight-stream.org/) client (PC, phone, TV) can stream a VM's D-Bus display,
picture, sound, keyboard and mouse in one H.264/Opus connection, through
[Wolf](https://github.com/games-on-whales/wolf) (games-on-whales) on the node. This is stage 3d of
the ROADMAP's 3dfx/streaming plan, a working prototype: `e2e/streaming` in wsh-pve builds it, runs it
and measures it, and the steps for a node are below. It needs no GPU (x264, software encoding).

Wolf was chosen over Sunshine because Wolf takes any GStreamer pipeline as an app's video and audio
source (`[profiles.apps.video] source = ...` in its configuration), while Sunshine captures from KMS,
X11, Wayland or NvFBC and would need a capture backend of its own. Each VM is one Moonlight app:

```text
qemudbussrc address=unix:path=/run/wsh-dbus-display/<vmid>.sock reconnect=true
  ! videoscale ! video/x-raw,width={width},height={height} ! compositor ! video/x-raw,framerate={fps}/1
  ! videoconvertscale ! videorate ! video/x-raw,width={width},height={height},format=I420,...
  ! x264enc tune=zerolatency ...                      (Wolf's software H.264 encoder settings)
qemudbusaudiosrc address=... reconnect=true ! ... ! opusenc ...      (Wolf's Opus settings)
runner: wolf-input-bridge --address ...               (Moonlight's keyboard and mouse into the VM)
```

- **Video**: `qemudbussrc` sends a buffer only when the picture changes, but Moonlight ends a session
  that gets no video for 10 seconds, so a `compositor` repeats the newest picture at the client's
  frame rate. The picture is scaled to the client's size before it, since the compositor keeps
  the size it negotiated first. With NVENC both can be done on the GPU ("Scaling on the GPU" under
  [On a node](#on-a-node)).
- **VM restarts**: the sources have `reconnect=true` and the bridge starts its `qemu-dbus-input`
  again when the VM comes back, so a stream (or a paused session, resumed) follows the VM through
  `qm stop`/`qm start` or `qm reboot`. While the VM is stopped the client shows its last picture
  dimmed, with "<name> is off - waiting for it to start" in red (`qemudbussrc`'s offline picture).
- **Sound**: `qemudbusaudiosrc` (the VM needs `audio0: ...,driver=dbus`).
- **Input**: Wolf turns the client's keyboard and mouse into virtual Linux input devices
  (`/dev/uinput`): "Wolf (virtual) keyboard" (Moonlight's Windows key codes already mapped to Linux
  key codes), "Wolf mouse virtual device" (relative motion, buttons, wheel) and "... (absolute)"
  (positions on a 19200 x 12000 area). The app's runner, `wolf-input-bridge`, grabs those devices
  and writes `qemu-dbus-input` lines: `key CODE 1|0`, `btn`, `wheel`, `rel DX DY`, and
  `abs X Y 19200 12000` for positions, which `qemu-dbus-input` scales to the console and converts to
  what the guest's pointer takes. Wolf starts the runner with the session and stops it after.
- **Apps without a compositor**: an app with `start_virtual_compositor = false` (ours, and Wolf's
  own "Test ball" example) never started in Wolf (it waited for a Wayland socket that no compositor
  makes); the `wsh-wolf` package's `patches/0001-no-compositor.patch` fixes that. Wolf also crashed at start without a
  PulseAudio server to connect to, even though these apps don't use one, so one runs next to it.
- **Files** (`e2e/streaming` in wsh-pve): `Dockerfile` (the `wsh-wolf` package, which builds Wolf
  from source at a pinned commit, installed on Debian 13 with moonlight-embedded and the probe
  client, also from source; its `ct` stage is a container template for a node),
  `wolf-config.py` (writes Wolf's `config.toml` with an app per VM, titled `<vmid> <name>`, from
  Wolf's defaults, keeping paired clients; unit tests in `tests/`), `wolf-input-bridge`,
  `wolf-pair` (enters a client's PIN through Wolf's API socket; these three are installed by the
  package, in `/usr/lib/wsh-wolf`), `node.sh`, `moonlight-probe.c`, `stream3d.py` and `test.sh`.
  `packages/wsh-wolf` holds the package: `wsh-wolf.service` and `wsh-wolf-run` start PulseAudio
  and Wolf in the container, with it.

### Measured

`e2e/streaming/test.sh` in the lab: the published pve-qemu-kvm (TCG) with wisp's framebuffer kernel
(1280x800, std VGA, AC97, PS/2 mouse) and Wolf in one container, moonlight-embedded (pairing) and
`wsh-moonlight-probe` (a Moonlight client on moonlight-embedded's libraries that decodes every frame
in software and reports it with its times) in another, H.264 1280x800 at 60 frames/s, about 7 Mbit/s.
All checks passed in five runs (QEMU's refresh 30, 16 and 8 ms without GL, 30 and 8 ms with
`dbus,gl=on` through `/dev/udmabuf`):

| | refresh 30 ms | 16 ms | 8 ms | GL, 30 ms | GL, 8 ms |
| --- | --- | --- | --- | --- | --- |
| Guest draws -> decoded at the client, median (min-max), 10 samples | 55 ms (43-70) | 48 ms (39-63) | 51 ms (29-65) | 61 ms (43-72) | 49 ms (36-62) |
| New pictures per second at the client while the guest draws without a pause | 33.2 | 37.9 | 40.6 | 32.2 | 41.8 |
| Key: client -> the guest's serial line, median | 1.5 ms | 1.7 ms | 1.3 ms | 1.3 ms | 1.3 ms |

A second series on the same host gave 62, 51 and 54 ms median (30 ms, 8 ms, GL at 30 ms) and the
same rates within a picture a second. The host was shared with other jobs. With the
wsh-gst-qemu-dbus of the audio fix and the EGL import (built from the branch, `WSH_GST_DEB`), two
series: 50-52, 53 and 50 ms median at 30, 16 and 8 ms, 54-59 ms with GL at 30 ms, 60-64 ms with
GL read through EGL (`x86_64-egl`, Mesa's software device), every check passed.

- **Picture**: the decoded frame against QEMU's screendump: mean difference 1.6 of 255 per channel,
  1.4% of the pixels off by more than 48 (the colour edges of 4:2:0 chroma).
- **Latency**: from the guest's report that it drew (`fbtest` on its serial line) to the first
  decoded frame that shows it; the client's own decoding is 0.7 ms of that. The rest is QEMU's
  refresh (the wait for the next look at the screen), the compositor's frame, x264 and the network.
- **Frame pacing**: the client gets a steady 60 frames/s (median interval 17-19 ms, but spread from
  5 to 35 ms: standard deviation 8-9 ms). New pictures come at QEMU's refresh at 30 ms (33.3 a
  second at most) and are bound by how fast the guest draws below that.
- **Input**: keys A, B, Esc and the mouse buttons reach the guest 1.3-2.2 ms after the client sends
  them; 0.3 ms of that is the way through Wolf to its virtual keyboard. Absolute positions and
  relative motion add up exactly on the guest's PS/2 mouse (+70, +30 for a position, `move 10 0`
  and a position 60, 30 away).
- **Sound**: `soundtest 440 2000` in the client's decoded Opus audio: 440.0 Hz, 2.03 s without a
  dropout, the first sound at the client 38-56 ms after the command was typed. Before the fix in
  `qemudbusaudiosrc`: 1.93-1.98 s with one dropout of 50-85 ms just after the tone's start in most
  runs, the first sound 90-160 ms after the command. The cause: the source sent nothing until the
  guest played, so Wolf's audio pipeline (`queue max-size-buffers=3 leaky=downstream ! audiorate !
  audioconvert ! opusenc`) got its first buffer at the running time the tone started; `audiorate`
  filled everything from the stream's start (11-12 s by then) with silence in one go, and while
  that went through Opus (about 80 ms) the leaky queue dropped the tone's first five 10 ms buffers,
  which `audiorate` then filled with silence too (its log: offset 573638, then 576038). How long
  that took grew with the session's length, so it showed in the runs with the input checks (which
  come before the sound), and only when the host was busy enough (four of seven runs with the old
  package had no dropout). The client got that silence as one burst (11.6 s of audio at once). Now the
  source sends silence in real time while the guest plays nothing; the check fails on a dropout
  inside the tone and when more than 250 ms of audio reach the client at once (5 ms now).

### On a node

Tested on a PVE node (pve-qemu-kvm 11.1.3-4, qemu-server with the D-Bus display, an NVIDIA GPU on
NVIDIA's own driver): Wolf in a **privileged** container, and in an **unprivileged** one (with
`dbus-display-uids` and a udev rule on the node, below), the VM started with `qm start`.

**The privileged container.** The template is `e2e/streaming/Dockerfile`'s `ct` stage (Debian 13
with systemd, the `wsh-wolf` package with Wolf, its scripts and `wsh-wolf.service`,
`wsh-gst-qemu-dbus`, x264, GStreamer's nvcodec, PulseAudio, and the probe client), exported with
Docker. `e2e/streaming/test.sh` assembles the build context and builds and boots the template as
its last check. The template installs the published package from the apt repository, or a build
that `test.sh` puts in the context's `debs/` (`WSH_WOLF_DEB=<file>`, or `WSH_WOLF_DEB=build` to
build it from the checkout):

```sh
docker build --target ct -t wsh-stream3d-ct <context>     # the context test.sh assembles
docker create --name ct-export wsh-stream3d-ct /bin/true
docker export ct-export | gzip > wsh-stream3d-ct.tar.gz
```

On the node, as root (`<vmid>` the VM, `<ctid>` the container):

```sh
qm set <vmid> --vga std,display=dbus --audio0 device=AC97,driver=dbus
qm start <vmid>              # the VM's bus in /run/wsh-dbus-display (qemu-server's tmpfiles.d makes it at boot)
pct create <ctid> wsh-stream3d-ct.tar.gz --hostname wolf --unprivileged 0 --ostype debian \
  --rootfs local:4 --memory 1536 --cores 4 --features nesting=1 --net0 name=eth0,bridge=vmbr0,ip=dhcp \
  --dev0 /dev/uinput
cat >> /etc/pve/lxc/<ctid>.conf <<EOF
lxc.mount.entry: /run/wsh-dbus-display srv/wsh-dbus-display none bind,create=dir 0 0
lxc.mount.entry: /dev/input dev/input none bind,create=dir 0 0
lxc.cgroup2.devices.allow: c 13:* rwm
EOF
pct start <ctid>
pct exec <ctid> -- sed -i "s/^#WOLF_HOSTNAME=.*/WOLF_HOSTNAME=\"$(hostname)\"/" /etc/wsh-wolf/wsh-wolf.conf
pct exec <ctid> -- wsh-wolf add-vm <vmid> --restart   # checks the VM's bus, adds it to WOLF_VMIDS, starts Wolf
pct exec <ctid> -- wsh-wolf status                    # what is still missing, each with what to do
```

Moonlight lists the host as `WOLF_HOSTNAME` names it: the node's name with the command above
(`$(hostname)` is expanded by the node's shell, e.g. `pve1`), `wsh-pve` without it (the container
can't see the node's name). Each VM is one app titled with its id and name, e.g. `101 win98`:
`wolf-config.py` reads the name from the VM's D-Bus display bus when Wolf starts (QEMU's `-name`,
which qemu-server sets to the VM's name). A VM that isn't running then, or has no name, is titled
with its id alone (`101`), and Wolf's log names it. A VM renamed or started later keeps its title
until Wolf's next start (`wsh-wolf restart` in the container; `wsh-wolf status` says
when Wolf's apps differ from `WOLF_VMIDS`).

The container's `/etc/wsh-wolf/wsh-wolf.conf` holds the VMs (`WOLF_VMIDS="101 102"`, separated by
spaces; `wsh-wolf add-vm` and `remove-vm` change it) and the settings (`WOLF_HOSTNAME`,
`H264_ENCODER`, `SCALER`, `ASPECT`, `SRC_PROPS`, below; the template
`/usr/share/wsh-wolf/wsh-wolf.conf` describes each). `wsh-wolf.service` is enabled in
the template, so Wolf comes up with the container with those apps; it doesn't start Wolf while no VM
is listed. After a change, `wsh-wolf restart` (`--restart` with `add-vm` and `remove-vm`; a restart
ends open streams). Wolf logs to
the journal (`journalctl -u wsh-wolf`). The VMs needn't be running when Wolf starts, and an app
follows its VM through a stop and a start (see [Streaming to Moonlight](#streaming-to-moonlight)):
Wolf needn't be restarted for that. Asked to stop, Wolf sometimes didn't exit (below, "Open
issues"); the unit kills it after 15 seconds. The host's uuid (the `uniqueid` Moonlight knows the
host by) is made at Wolf's first start in the container (`/var/lib/wsh-wolf/uuid`; the template has
none, so that two containers made from it are two hosts to a client).

`wsh-wolf vms` (above) tells whether each VM's bus lets the container's root in: it joins the bus
as `qemudbussrc` does, and reads the VM's name from it. A VM that isn't running is only noted (its
app waits for it) in a privileged container; in an unprivileged one the node closes the socket
directory to the container's uid while no running VM names it, so a stopped VM shows as
`refused` with an "access was denied" message that says the VM may not be running (check `qm
status <vmid>` first) or doesn't list the uid. A bus that refuses the container (an unprivileged container whose root the VM's
`dbus-display-uids` doesn't list, below) is named with the uid as the node sees it (from the
container's `/proc/self/uid_map`) and the fix:

```text
  VMID  title                    bus      Wolf  issues
   100  100                      refused  -     Its bus refused this container (uid 300000 on the node): the bus closed the connection after authenticating it. On the node, as root: qm set 100 --dbus-display-uids 300000 (uids separated by ';' if it lists others), then restart the VM
   101  101 win98                ok       yes
```

The unit runs the same check at each start and only warns, in Wolf's log, so that the other VMs
still stream. Without the check Wolf starts, Moonlight lists the app and the session fails
("something went wrong"), with only `qemudbussrc`'s message in Wolf's log.

- The bus directory goes to `/srv/wsh-dbus-display`, not `/run/...`: the container's systemd
  mounts its own `/run` over a bind mount there. The directory must exist when the container
  starts (a D-Bus VM started once since the node booted).
- `/dev/input` is the node's: Wolf's virtual keyboard and mice appear there when a session starts,
  and `wolf-input-bridge` grabs them (EVIOCGRAB), so the node's own desktop doesn't get the
  client's keys. The node's real keyboard and mouse are visible in the container too (it is
  privileged); the bridge takes only Wolf's devices.
- When a Moonlight client pairs, it shows a PIN: `pct exec <ctid> -- wsh-wolf pair <pin>`.
  Restarting Wolf (other VMs, another encoder) keeps the paired clients; `wsh-wolf clients` lists
  them and `wsh-wolf unpair <client-id>` removes one. `pct exec` passes the node shell's
  environment on (`XDG_RUNTIME_DIR=/run/user/0` among it); `wsh-wolf` uses Wolf's socket in
  `/run/wsh-wolf` whatever it says, and the unit never sees it.
- Moonlight reaches Wolf on TCP 47984, 47989 and 48010 and UDP 47999, 48100 and 48200 of the
  container's address.

**An unprivileged container** (the same template) streams with `dbus-display-uids` and a udev rule
on the node for Wolf's input devices. Tested end to end on the node above (qemu-server 9.2.24+wsh3,
pve-qemu-kvm 11.1.3-4+wsh29, wsh-gst-qemu-dbus 0.3): picture, sound, keyboard and mouse, from the
container's loopback and from a client on another machine (measured below). Give the container a
uid range of its own, so that no other container's root is the uid the VM's bus and the input
devices are given to. On the node, as root (`<uid>` the container's root on the node, here 300000):

```sh
echo 'root:<uid>:65536' >> /etc/subuid      # once per node, for the container's lxc.idmap
echo 'root:<uid>:65536' >> /etc/subgid
cat > /etc/udev/rules.d/90-wsh-wolf-uinput.rules <<EOF
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="Wolf *", OWNER="<uid>", GROUP="<uid>", MODE="0660", ENV{LIBINPUT_IGNORE_DEVICE}="1"
EOF
udevadm verify /etc/udev/rules.d/90-wsh-wolf-uinput.rules && udevadm control --reload
qm set <vmid> --vga std,display=dbus --audio0 device=AC97,driver=dbus --dbus-display-uids <uid>
qm start <vmid>
pct create <ctid> wsh-stream3d-ct.tar.gz --hostname wolf --unprivileged 1 --ostype debian \
  --rootfs local:4 --memory 2048 --cores 4 --features nesting=1 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp --dev0 /dev/uinput
cat >> /etc/pve/lxc/<ctid>.conf <<EOF
lxc.idmap: u 0 <uid> 65536
lxc.idmap: g 0 <uid> 65536
lxc.mount.entry: /run/wsh-dbus-display srv/wsh-dbus-display none bind,create=dir 0 0
lxc.mount.entry: /dev/input dev/input none bind,create=dir 0 0
lxc.cgroup2.devices.allow: c 13:* rwm
EOF
pct mount <ctid>    # shift the template's owners from 100000+ to <uid>+ (see below)
python3 - /var/lib/lxc/<ctid>/rootfs <uid> <<'EOF'
import os, stat, sys
root, uid = sys.argv[1], int(sys.argv[2])
def shift(i): return i - 100000 + uid if 100000 <= i < 165536 else i
for d, dirs, files in os.walk(root):
    dirs[:] = [x for x in dirs if not os.path.ismount(os.path.join(d, x))]
    for p in [d] + [os.path.join(d, f) for f in files]:
        st = os.lstat(p)
        if (shift(st.st_uid), shift(st.st_gid)) != (st.st_uid, st.st_gid):
            os.lchown(p, shift(st.st_uid), shift(st.st_gid))
            if not stat.S_ISLNK(st.st_mode):
                os.chmod(p, stat.S_IMODE(st.st_mode))   # chown clears set-uid bits
EOF
pct unmount <ctid>
pct start <ctid>
pct exec <ctid> -- sed -i "s/^#WOLF_HOSTNAME=.*/WOLF_HOSTNAME=\"$(hostname)\"/" /etc/wsh-wolf/wsh-wolf.conf
pct exec <ctid> -- wsh-wolf add-vm <vmid> --restart   # refused, with the fix, until the VM's bus lets the container in
pct exec <ctid> -- wsh-wolf status
```

- **Which uid**: the host uid of the container's root: what its `lxc.idmap` maps 0 to (`100000`
  with PVE's default mapping, which every unprivileged container shares). No group mapping is
  needed for the bus.
- **The owners before the first start**: `pct create` unpacks the template with PVE's default
  mapping (owners 100000 and up) before the `lxc.idmap` lines are in the configuration, so the
  container would then fail to start (`Permission denied` creating its mount points). The Python
  between `pct mount` and `pct unmount` adds `<uid> - 100000` to every uid and gid from 100000 to
  165535 under the container's root file system, without following symbolic links, and sets each
  mode again (`chown` clears set-uid bits).
- **What the uid gets on the bus**: this VM's screen, sound, keyboard and mouse, as a VNC console
  would give them. Every container whose root is that host uid and which has the directory
  bind-mounted gets them. Tested: the container's root reaches the VM's bus (picture, the sound
  listener, input); a user of the container (uid 1000, 301000 on the node) is refused at the
  socket directory (`Could not connect: Permission denied`), and so is uid 200000 on the node; the
  container's root on another VM's bus that doesn't list it gets through the directory but is
  refused by that bus (`The connection is closed`).
- **What stays on the node**: the user `wsh-display-<uid>` (locked, no home, `nologin`; `useradd`
  warns that the uid is above `SYS_UID_MAX`, which is harmless) is kept after the VM stops
  (`userdel wsh-display-<uid>` removes it); it lets that uid be named, nothing more (dbus-daemons
  accept a uid only with a user). The ACL entry goes when no running VM names the uid.
- **Input: the udev rule.** The container's root opens `/dev/uinput` (PVE makes the node `root:root
  0660` inside) and Wolf creates its keyboard and mice, but the event devices they become appear in
  the node's `/dev/input` as `root:input 0660`, which the bind mount shows the container as
  `nobody:nogroup`: opening them is refused (`EACCES`), so `wolf-input-bridge` gets nothing. The
  rule gives the devices named `Wolf ...` to the container's root and tells libinput (a desktop on
  the node) to leave them alone. What it changes on the node: those devices only, while they exist
  (Wolf makes them per session); the node's real keyboard and mouse stay `root:input`. Any process
  on the node that may write `/dev/uinput` (root) can make a device with such a name, which then
  goes to that uid. No way without a node change was found: the container's root can't `chown` a
  device node that belongs to the node's root, a bind mount of single device nodes keeps their
  owner, and mapping the node's `input` group into the container would hand it every input device
  of the node, its real keyboard included. A bridge on the node (reading Wolf's devices there)
  would be a node service and is not part of this design.
- **A DHCP client**: the `ct` template has `dhcpcd-base`, so `ip=dhcp` works (the first templates
  had no DHCP client and `ifup` failed with `No DHCP client software found!`).
- **`stream3d.py` with an unprivileged container**: a directory under `/root` on the node can't be
  bind-mounted into it (the mount is made inside the container's user namespace, which may not
  pass `/root`'s `0700`). Use the container's own directory through the node's `/proc`: `pct exec
  <ctid> -- sh -c 'mkdir -p /shared && chmod 1777 /shared'`, then `--shared
  /proc/$(lxc-info -n <ctid> -p -H)/root/shared` and an `--outdir` below it (made `0777` first, so
  the probe in the container may write there) with `--probe-outdir /shared/<name>`.
- **Without `dbus-display-uids`** on the VM: when no running VM names the uid, the socket's
  directory is closed to it (`Could not connect: Permission denied` on `/run/wsh-dbus-display`,
  `root:wsh-display 0750`; so with a qemu-server older than the option); when another VM names it,
  the directory lets it through and this VM's bus drops it right after it joined, which GLib reports
  only as `The connection is closed`. Either way `wsh-wolf vms` names the fix (above),
  and `qemudbussrc`, `qemudbusaudiosrc` and `qemu-dbus-input` (wsh-gst-qemu-dbus after
  0.4) say the bus refused them: `Can't listen to QEMU's D-Bus display: the VM's bus refused
  this client`, with `qm set <vmid> --dbus-display-uids <uid>` and the uid in the details (with
  `reconnect=true`, which `wolf-config.py` sets, a warning, and the element keeps trying). Set the
  option and restart the VM: its bus's policy is written when it starts.

**A Moonlight client on the network.** Wolf listens on the container's address: TCP 47984 (HTTPS,
pairing), 47989 (HTTP) and 48010 (RTSP), UDP 47999 (control), 48100 (video) and 48200 (audio), and
mDNS on UDP 5353 (Wolf's ports, not Sunshine's 47998-48010). Put the container's `net0` on the
bridge and VLAN the clients reach (`bridge=vmbr0,tag=<vlan>` on a VLAN-aware bridge) with DHCP or
a fixed address. PVE's firewall filters a container only when its `net0` has `firewall=1` (and the
datacenter's firewall is enabled); then the container's `/etc/pve/firewall/<ctid>.fw` needs:

```text
[OPTIONS]
enable: 1

[RULES]
IN ACCEPT -p tcp -dport 47984,47989,48010
IN ACCEPT -p udp -dport 47999,48100,48200
IN ACCEPT -p udp -dport 5353
```

(the last for mDNS discovery only: a client can add the host by its address). To pair a client
(Moonlight on a PC, TV or phone): add the host by the container's address (or pick it when mDNS
finds it, named as `WOLF_HOSTNAME` says, e.g. `pve1`, or `wsh-pve`), select it, and Moonlight
shows a four-digit PIN. Enter it on the node:

```sh
pct exec <ctid> -- wsh-wolf pair <pin>
```

`wsh-wolf pair` waits up to 60 seconds (`--timeout`) for the request and answers it; the client then lists one app
per VM, `<vmid> <name>` (e.g. `101 win98`). On startup Wolf uses the live D-Bus name if available,
then the saved name, then the name from the previous app title. With no name available, the
title is `<vmid>` alone. The node's Streaming panel passes the names of the node's VMs with the
D-Bus display (`wsh-wolf names`) before it adds a VM or starts or restarts Wolf, so a VM that is
stopped then still gets its name. By hand, pass the name from `qm config <vmid>` on the node, for
example `pct exec <ctid> -- wsh-wolf names 101=win98 --restart` (or with `add-vm 101=win98`).
Pairings are kept in the container's `/var/lib/wsh-wolf/config.toml`, also when Wolf
restarts. `wsh-wolf clients` lists the paired clients by their client id (Wolf's, a hash of the
client's certificate: Moonlight sends no name) and `wsh-wolf unpair <client-id>` removes one (its
first digits are enough when no other id starts with them); that client must then pair again.
Changing `WOLF_HOSTNAME` later should only rename the host in a paired client (Moonlight is
thought to know a host by the `uniqueid` Wolf reports, not by its name; not verified with a real
client), which may show the new name only after it next reaches Wolf. Wolf starts with the
container (`wsh-wolf.service`, enabled in the template).

**The `wsh-wolf` package (optional, in the apt repository; the `ct` template has it).** It goes
into the streaming container, not onto the node: a Debian 13 container with the wsh-pve
repository set up as in [Setup](/guides/setup/) (the signing key and `wsh-pve.sources`; the
`pve-qemu-kvm` pin isn't needed, QEMU runs on the node), then

```sh
apt update && apt install wsh-wolf     # in the container; PulseAudio and x264 come with it
wsh-wolf status                        # what is missing, with what to do
```

An upgrade is `apt upgrade` in the container; it restarts `wsh-wolf.service` (open streams end). Each
release is also a GitHub release `wsh-wolf-<version>` with the `.deb`. The version is
`<Wolf release>+git<date>.<sha7>.wsh<N>`: Wolf's release and the date and commit of the Wolf
source it is built from, and N, which every wsh-pve change to the package raises. The
package puts Wolf and its scripts in `/usr/lib/wsh-wolf` (nothing in `/usr/local/bin` or
`/usr/bin`) and runs it with
`wsh-wolf.service`: the VMs and settings in `/etc/wsh-wolf/wsh-wolf.conf` (`WOLF_VMIDS="101 102"`,
`WOLF_HOSTNAME`, `H264_ENCODER`, ...; `wsh-wolf restart` after a change; the unit doesn't
start Wolf while no VM is listed), Wolf's state in `/var/lib/wsh-wolf` (`config.toml` with the
paired clients, the server's `key.pem` and `cert.pem`, `uuid`, and saved VM names in `vm-names/`),
its log in the journal
(`journalctl -u wsh-wolf`). Pair a client with `wsh-wolf pair <pin>` (below). The unit is
sandboxed (read-only `/usr` and `/etc`, its own `/tmp`, no kernel tunables or modules) but may use
every device the container has; the sandbox needs the container's `nesting=1`, which the recipes
above set. Installed in a container made from an older `ct` template (Wolf in `/usr/local/bin`,
started by `wolf-start` and its own `wsh-wolf.service`), the package first copies that hand-made
setup:
`/etc/wolf/cfg/config.toml`, `key.pem` and `cert.pem` into `/var/lib/wsh-wolf` and
`/etc/default/wsh-wolf` into `/etc/wsh-wolf/wsh-wolf.conf`, and keeps the host's uuid (empty, as
`wolf-start`'s Wolf reported it), so paired clients stay paired; the originals are left as they
are (`/var/lib/wsh-wolf/migration.log` lists what was copied). It is a copy made once: an upgrade
leaves the package's state alone. While the hand-made `wsh-wolf.service` is in
`/etc/systemd/system` (it takes the package's place) or its Wolf runs, the package neither enables
nor starts its unit and prints how to switch:

```sh
wolf-start --stop
mv /etc/systemd/system/wsh-wolf.service /etc/systemd/system/wsh-wolf.service.hand-made
systemctl daemon-reload && systemctl enable --now wsh-wolf.service
wsh-wolf status          # the package's unit in use, Wolf running, the paired clients
```

Purging the package removes `/var/lib/wsh-wolf` and `/etc/wsh-wolf`, never the hand-made files.

**The `wsh-wolf` command** (in the package, as root in the container; from the node
`pct exec <ctid> -- wsh-wolf status`) shows and changes the package's Wolf:

| Command | What it does |
| --- | --- |
| `wsh-wolf status` | The unit, whether a hand-made Wolf is in the way, whether the package's Wolf runs and answers on its API socket (`/run/wsh-wolf/wolf.sock`), the host's name and uuid, the VMs in `WOLF_VMIDS` and those Wolf has apps for (a restart is needed when they differ), the paired clients, what is missing (checks, each with what to do) and what else to know |
| `wsh-wolf vms` | Each VM in `WOLF_VMIDS`: its name and whether its bus lets the container in, with the `qm set` command when it doesn't |
| `wsh-wolf clients` | The clients Wolf paired, each by its client id (Wolf's, a hash of the client's certificate: Moonlight sends no name), and the pair requests that wait for a PIN |
| `wsh-wolf pair <pin> [--timeout S] [--client-ip IP]` | Waits up to 60 s (or `S`) for a pair request (the newest, or the one from `IP`) and answers it with the client's PIN |
| `wsh-wolf unpair <client-id>` | Removes the paired client with that id (as `clients` lists it, or its first digits, at least 4, when no other id starts with them): Wolf forgets its certificate, also in its `config.toml`, and the client must pair again. A stream it has open isn't ended |
| `wsh-wolf migrate [--restart]` | Takes the hand-made setup again, as the first installation did: each of `/etc/wolf/cfg/config.toml`, `key.pem`, `cert.pem` and `/etc/default/wsh-wolf` that is there replaces the package's file, and the uuid becomes the hand-made config's again (empty). The replaced files are kept in `/var/lib/wsh-wolf/before-migrate-<time>`; clients paired with the package's Wolf since are no longer paired. Refused while the package's Wolf runs, unless `--restart` (stopped for it, started again) |
| `wsh-wolf new-uuid [--force] [--restart]` | A new random uuid for a host whose uuid is empty (migrated). Moonlight clients then see a new host and must add it again; Wolf keeps their pairing (the certificates). `--force` replaces a uuid that isn't empty. Wolf takes it when it next starts (`--restart`) |
| `wsh-wolf add-vm <vmid>[=NAME]... [--force] [--restart]` | Adds the VMs to `WOLF_VMIDS`: only that line of `wsh-wolf.conf` is written again (comments and the other settings kept, the file replaced in one step). Each VM's bus is checked first, as `vms` does: a bus that refuses the container stops it with the `qm set` command, and nothing is changed (`--force` adds it anyway). A stopped VM's app waits for its bus. Supply `=NAME` to save a name for use when the bus can't give one, including for an already listed VM. `--restart` applies app changes immediately and ends open streams |
| `wsh-wolf remove-vm <vmid>... [--restart]` | Removes the VMs from `WOLF_VMIDS` (one that isn't listed is only noted); `--restart` as for `add-vm` (with no VM left, Wolf stops and the unit doesn't start it) |
| `wsh-wolf names <vmid>=NAME... [--restart]` | Saves each VM's name (from `qm config` on the node: the container can't read it) for its app's title while its bus can't give one, as `add-vm <vmid>=NAME` does, without changing `WOLF_VMIDS` or checking a bus. The node's Streaming panel runs it before it adds a VM or starts or restarts Wolf. `--restart` restarts Wolf when a listed VM's app has another title |
| `wsh-wolf start`, `stop`, `restart` | `systemctl start`, `stop` or `restart wsh-wolf.service`, refused while a hand-made Wolf is in the way. The unit stays enabled, so a stopped Wolf starts again with the container |

`--output-format json` (or `json-pretty`) prints one JSON object, the form the node's Streaming
panel uses; `text` is the default. Each object has `"api-version": 1`; a command that fails
prints `{"api-version": 1, "error": "<text>"}` and exits 1. Fields are only added within an API
version. `status`:

```json
{
  "api-version": 1,
  "version": "2026.11+git20261101.db709cf.wsh5",
  "unit": { "name": "wsh-wolf.service", "active": "active", "enabled": "enabled" },
  "collision": null,
  "running": true,
  "api": true,
  "hostname": "pve1",
  "uuid": "3f2a1b4c-5d6e-4f70-8192-a3b4c5d6e7f8",
  "vmids": [101],
  "streamed-vmids": [101],
  "restart-needed": false,
  "paired-clients": 1,
  "pending-pairings": 0,
  "hand-made": [],
  "checks": [
    { "id": "unit", "ok": true, "text": "The package's wsh-wolf.service is the one in use" },
    { "id": "uinput", "ok": false, "text": "...", "fix": "..." }
  ],
  "issues": [{ "level": "info", "text": "..." }]
}
```

- `unit`: `active` and `enabled` as `systemctl is-active` and `is-enabled` say, `unknown` without
  systemd. `collision`: why the package's unit isn't the one in use (the hand-made unit of the
  same name, a mask, or a hand-made Wolf that runs), else `null`.
- `running`: the package's Wolf (`/usr/lib/wsh-wolf/wolf`) runs; `api`: its API socket answers.
- `uuid`: the host's uuid (Moonlight's `uniqueid`), `""` for a migrated host, `null` without a
  state. `streamed-vmids` and `paired-clients` come from Wolf's `config.toml` (`null` without one);
  `restart-needed` is true when Wolf runs with other VMs than `vmids`, or when an app is titled with
  its vmid alone (its VM had no bus when Wolf started) and the VM's bus gives a name now; an `info`
  issue then names the title a restart gives. `pending-pairings` needs the
  API (`null` without it). `hand-made`: the hand-made setup's files that are still there.
- `checks` (`id`, `ok`, `text`, `fix` when it failed; the ids `unit`, `vms`, `wolf`, `uinput`,
  `buses`) and `issues` (`level` `info`, `warning` or `error`, and `text`) are as in
  `wsh-streaming`'s `status`. A VM in `vmids` whose bus is there and refuses the container gets an
  `error` issue, `VM <vmid>: ` and the text `vms` gives it (with the `qm set` command): Wolf runs,
  but that VM's app shows only the offline picture. Only sockets that exist are tried, so a VM that
  isn't running costs nothing; when the buses' directory is closed to the container (no running VM
  lists its uid) none can be seen, and `vms` says why.

`vms`: `{"api-version": 1, "bus-dir": "/srv/wsh-dbus-display", "vms": [...], "invalid": [...]}`,
each VM `{"vmid", "name", "title", "bus", "socket", "streamed", "issues"}`, with `bus` one of `ok`,
`missing` (the VM isn't running), `refused` (its `dbus-display-uids` doesn't list the container's
uid) or `unknown`. `name` can come from the bus, the saved name or the previous app title.
`streamed` says whether Wolf has its app
(`null` while Wolf isn't running); `invalid` lists words in `WOLF_VMIDS` that aren't VM ids.
`clients`: `{"clients": [{"client-id", "app-state-folder"}], "pending": [{"client-ip"}]}`.
`pair`: `{"paired": true, "client-ip"}`. `unpair`: `{"unpaired": true, "client-id",
"app-state-folder"}` (an id no paired client has, or the first digits of several, is an error).
`migrate`: `{"uuid", "backup", "restarted",
"restart-needed", "log"}`. `new-uuid`: `{"uuid", "previous", "restarted", "restart-needed",
"log"}`. `add-vm`: `{"vmids", "added", "unchanged", "vms", "restarted", "restart-needed"}`, with
`vmids` the new `WOLF_VMIDS`, `unchanged` the VMs that were listed already, and `vms` the added VMs
as `vms` lists them (a VM that isn't running has `bus` `missing`). `remove-vm`: `{"vmids",
"removed", "unchanged", "restarted", "restart-needed"}` (`unchanged`: not listed). `names`:
`{"names", "saved", "unchanged", "stale", "restarted", "restart-needed"}`, with `names` the names
by VM id, `saved` the VMs whose saved name changed and `stale` the listed VMs whose app has
another title until Wolf starts again. `start`, `stop`
and `restart`: `{"action", "unit", "vmids", "issues"}`, `unit` as in `status`. `wsh-wolf --help` and `man wsh-wolf` have the rest.

**NVIDIA GPU: NVENC.** Add the GPU's devices and NVIDIA's libraries of the node's driver version
(here installed with NVIDIA's installer, not packages; copy them from the node), then start Wolf
with NVENC:

```sh
pct set <ctid> --dev1 /dev/dri/renderD128 --dev2 /dev/nvidia0 --dev3 /dev/nvidiactl --dev4 /dev/nvidia-modeset \
  --dev5 /dev/nvidia-uvm --dev6 /dev/nvidia-uvm-tools
for l in libcuda libnvidia-encode libnvcuvid libnvidia-ptxjitcompiler libnvidia-nvvm libnvidia-gpucomp; do
  pct push <ctid> /usr/lib/x86_64-linux-gnu/$l.so.<version> /usr/lib/x86_64-linux-gnu/$l.so.<version>
done
pct exec <ctid> -- sh -c 'cd /usr/lib/x86_64-linux-gnu && for l in libcuda.so.1 libnvidia-encode.so.1 \
  libnvcuvid.so.1 libnvidia-ptxjitcompiler.so.1; do ln -sf ${l%.so.1}.so.<version> $l; done &&
  ln -sf libnvidia-nvvm.so.<version> libnvidia-nvvm.so.4 && ldconfig'
pct exec <ctid> -- sh -c 'echo H264_ENCODER=\"nvenc\" >> /etc/wsh-wolf/wsh-wolf.conf && wsh-wolf restart'
pct exec <ctid> -- wsh-wolf status
```

Wolf doesn't pick NVENC by itself here: its NVIDIA pipeline also needs `cudaconvertscale`, which
needs the CUDA toolkit's runtime compiler (`libnvrtc`), not part of the driver. `H264_ENCODER=nvenc`
gives the apps `nvh264enc` (Wolf's settings: CBR, zero latency, preset p1, ultra-low-latency tune).
`nvh264enc` and the CUDA elements are GStreamer's `nvcodec` plugin, in `gstreamer1.0-plugins-bad`
(the `ct` template has it; the `wsh-wolf` package recommends it).

**NVENC with the `wsh-wolf` package in a container of its own** (a Debian 13 template, not the `ct`
template) needs, besides the GPU's devices and NVIDIA's libraries above: `gstreamer1.0-plugins-bad`
(a recommendation of the package, so installed unless recommendations are off) and Debian's
`libnvrtc12` (non-free, only suggested; the command below). Then `H264_ENCODER="nvenc"` in
`/etc/wsh-wolf/wsh-wolf.conf` and `wsh-wolf restart`; Wolf's log says `Using h264 encoder:
nvcodec` and `wolf-config.py` `SCALER=cuda` (without `libnvrtc12`, NVENC with `SCALER=cpu`). Tested on a GTX 1080 node (driver 580.105.08) in a fresh
unprivileged Debian 13 container. Debian 13's container template lists `contrib main` on its
`Components:` line, so the command adds `non-free` to whatever is there.

**Scaling on the GPU.** The guest's picture is often small (640x480, 800x600) and changes size with
the guest's mode; the client wants its own (1920x1080, 2560x1440). Without the CUDA elements the
apps scale it to the client's size, repeat it and convert it to NV12 on the CPU, at the client's
size (`videoscale`, `compositor`, `videoconvertscale`), then copy that to the GPU for `nvh264enc`.
With them (`SCALER=cuda`, the default with NVENC when they are there) only the guest's picture at
its own size goes to the GPU, and everything after it stays there:

```text
qemudbussrc ... ! videoconvert ! cudaupload
  ! cudacompositor sink_0::width={width} sink_0::height={height}
  ! video/x-raw(memory:CUDAMemory),width={width},height={height},framerate={fps}/1
  ! cudaconvertscale ! video/x-raw(memory:CUDAMemory),format=NV12,... ! nvh264enc ...
```

(`videoconvert` passes the picture through unless `cudaupload` can't take its format, such as a
16-bit mode's RGB16.) The CUDA elements compile their kernels at run time with NVIDIA's runtime
compiler: install Debian's `libnvrtc12` (non-free; the `ct` template has it) in the container.
The unit (`wsh-wolf-run`) points GStreamer at it (`GST_CUDA_NVRTC_LIBNAME=libnvrtc.so.12`) and keeps
GStreamer's plugin registry in `/run/wsh-wolf`, so that it is made again at each start (a cached one
keeps what an older scan found, without the CUDA elements):

```sh
pct exec <ctid> -- sh -c 'sed -i "/^Components:/{/non-free/!s/$/ non-free/}" /etc/apt/sources.list.d/debian.sources && apt-get update && apt-get install -y --no-install-recommends libnvrtc12'
pct exec <ctid> -- wsh-wolf restart                    # with H264_ENCODER="nvenc" in wsh-wolf.conf
```

`wolf-config.py` says which it picked (`SCALER=cuda` or `cpu`) in Wolf's log; `SCALER=cpu` keeps the
CPU path. `ASPECT=keep` keeps the guest's aspect ratio with black borders (a 4:3 guest on a 16:9
client) instead of stretching it (`ASPECT=stretch`, the default), on either path.

**NVIDIA GPU: `dbus,gl=on`.** A VM with `mesa=1,mesa-display=dbus` (the 3dfx binary) hands the
console to `qemudbussrc` as dmabufs in NVIDIA's block-linear layout (`XB24`, modifier
`0x300000000cdb014` on the GTX 1080), which it reads through EGL on the render node. The container
needs `/dev/dri/renderD128` (and `/dev/dri/card0`, `/dev/nvidia0`, `/dev/nvidiactl`, as above) and
NVIDIA's EGL and GLES libraries with glvnd's vendor file:

```sh
pct set <ctid> --dev7 /dev/dri/card0
for l in libEGL_nvidia libGLESv2_nvidia libnvidia-eglcore libnvidia-glsi libnvidia-glcore libnvidia-tls \
    libnvidia-gpucomp libnvidia-glvkspirv libnvidia-allocator; do
  pct push <ctid> /usr/lib/x86_64-linux-gnu/$l.so.<version> /usr/lib/x86_64-linux-gnu/$l.so.<version>
done
pct exec <ctid> -- mkdir -p /usr/share/glvnd/egl_vendor.d
pct push <ctid> /usr/share/glvnd/egl_vendor.d/10_nvidia.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json
pct exec <ctid> -- sh -c 'cd /usr/lib/x86_64-linux-gnu && ln -sf libEGL_nvidia.so.<version> libEGL_nvidia.so.0 &&
  ln -sf libGLESv2_nvidia.so.<version> libGLESv2_nvidia.so.2 &&
  ln -sf libnvidia-allocator.so.<version> libnvidia-allocator.so.1 && ldconfig'
```

`GST_DEBUG=qemudbussrc:4` then logs `dmabufs through EGL device /dev/dri/renderD128, EGL 1.5
(NVIDIA), GL renderer NVIDIA GeForce GTX 1080/PCIe/SSE2`. Without NVIDIA's EGL in the container
the element finds no GPU device and warns once that it can't read the console's dmabufs.

**Measured on the node** (TCG guest, wisp's framebuffer kernel at 1280x800, PS/2 mouse; the probe
client in the container on the loopback, so no network in the numbers; 10 latency samples each):

| | x264, refresh 30 ms | x264, refresh 8 ms | NVENC, refresh 30 ms |
| --- | --- | --- | --- |
| Guest draws -> decoded at the client, median (min-max) | 54 ms (41-73) | 47 ms (43-60) | 50 ms (39-65) |
| New pictures per second while the guest draws | 32.6 | 38.6 | (not comparable, see below) |
| Key: client -> the guest's serial line, median | 1.1 ms | 1.3 ms | 1.5 ms |
| Sound: `soundtest 440 2000` | 440.0 Hz, 1.93 s | 440.0 Hz, 1.93 s | 440.0 Hz, 1.93 s |

Every check passed in those three runs (picture against QEMU's screendump, keyboard, mouse,
sound), with the same dropout just after the tone's start as in the lab (fixed since, see below).
NVENC saved about 4 ms of the median against x264. Its CBR stream keeps refining a still picture
for a few frames, which the probe counts as changes (51 "new" pictures a second at a 30 ms
refresh), so its picture rate isn't comparable.

**With `dbus,gl=on`** (the tiled dmabufs through EGL; pve-qemu-kvm 11.1.3-4+wsh27 on the node, the
same VM switched between `vga: std,display=dbus` and `vga: std,mesa=1,mesa-display=dbus`, one
session, refresh 30 ms, every check passed in each run):

| | x264, no GL | x264, GL | NVENC, no GL | NVENC, GL |
| --- | --- | --- | --- | --- |
| Guest draws -> decoded at the client, median (min-max) | 53 ms (39-74), 71 ms (48-81) | 89 ms (74-110), 92 ms (77-110), 96 ms (78-111) | 55 ms (36-63) | 77 ms (59-87) |
| Sound: `soundtest 440 2000` | 440.0 Hz, 2.03 s | 440.0 Hz, 2.03 s | 440.0 Hz, 2.03 s | 440.0 Hz, 2.03 s |

GL costs 22-36 ms of the median here (in the lab, with Mesa's llvmpipe, 5-10 ms). It isn't the
read: `UpdateDMABUF` is answered in 0.7 ms on average (at most 6-12 ms), the second read 20 ms
later changed the picture once in about 66 updates, and reading the frames as `BGRx` instead of
`RGBx` changed nothing. QEMU's updates came 9-27 ms after the guest's report that it drew, as
without GL; where the rest goes is open.

**The unprivileged container, measured** (qemu-server 9.2.24+wsh3, pve-qemu-kvm 11.1.3-4+wsh29,
wsh-gst-qemu-dbus 0.3; KVM guest, wisp's framebuffer kernel at 1280x800, PS/2 mouse, refresh 30 ms,
x264; 10 latency samples each). Over the network the probe ran on another machine in the same
VLAN (0.2-0.4 ms ping) and `stream3d.py` on the node read its output; the two clocks agreed within
about 1 ms (ICMP timestamps), which is the error of those numbers:

| | loopback (probe in the container) | network (probe on another machine) |
| --- | --- | --- |
| Guest draws -> decoded at the client, median (min-max) | 61.3 ms (50.6-79.3) | 60.6 ms (41.4-72.4) |
| Frames per second at the client while the guest draws; new pictures | 60.5; 23.0 | 59.8; 28.8 |
| Key: client -> the guest's serial line, median | 2.6 ms | 3.0 ms |
| Key: client -> Wolf's virtual keyboard (the bridge reads it), median | 0.2 ms | 0.7 ms |
| Left button: client -> the guest's serial line | 3.7 ms | 4.2 ms |
| Sound: `soundtest 440 2000` | 440.0 Hz, 2.03 s, no dropout, first sound 28 ms after the command | not checked (the client's WAV stays on that machine) |

Every check passed (the picture 1.59/255 from QEMU's screendump on the loopback). The network adds
about half a millisecond to input; the picture's latency is the same within the spread, which is
QEMU's 30 ms refresh. The Windows 98 Glide guest of the next section through the same unprivileged
container (Glide read back, x264, the probe on the loopback, `SRC_PROPS=shared-map=false`, see
there): guest swap to decoded frame 26.1 ms median (20.8-34.7, 597 frames), 59.8 new guest
frames a second, keys A, B, Z and the tablet exact, input to picture 42.0 ms, as in the privileged
container. These runs were paired and streamed by moonlight-embedded's libraries only. The owner has
since streamed [a Solaris desktop](#a-solaris-desktop-on-an-ss-5) to a Moonlight client by hand,
without measuring anything. A Glide guest: below.

### Streaming panel

A node's **Streaming** panel in the web UI (below Ceph) shows what the node still needs for the
recipe above. It comes with pve-manager, and its data from the optional package `wsh-streaming`,
which every node you want to see there needs, and also the node whose web interface you use:

```sh
apt install wsh-streaming
```

Without it the panel says so and shows this command. The same on the command line, as root:
`wsh-streaming status` and `wsh-streaming vms` (`--all` for every VM, `--output-format json`). The
API is `/nodes/<node>/wsh-streaming` (`status` and `vms`, and under `containers/<ctid>` the calls
that manage Wolf, below).

- **Status**: whether qemu-server has the D-Bus display and `dbus-display-uids`, whether
  `/run/wsh-dbus-display` and `/dev/uinput` exist, or what is missing and what to do. Wolf's
  configuration is always shown as manual setup.
- **Streaming containers**: the node's containers whose configuration bind-mounts
  `/run/wsh-dbus-display` (an `lxc.mount.entry` or a mount point), with the uid their root has on
  the node: what `lxc.idmap` maps 0 to, `100000` with PVE's default mapping, `0` for a privileged
  one, or unknown when its `lxc.idmap` lines don't say. For an unprivileged one, the `/etc/subuid`
  and `/etc/subgid` lines its `lxc.idmap` needs, and the udev rule for that uid in
  `/etc/udev/rules.d`.
- **Virtual machines**: this node's VMs with the D-Bus display (**Show all VMs** adds the others;
  templates are left out), whether the VM's bus is there and lets a container's uid in, and why not:
  a uid that isn't in `dbus-display-uids`, with the `qm set` command that adds it and keeps the
  others; a running VM whose bus was started before the uid was added; pending changes; a
  configuration the VM can't start with; no sound.
- **Several containers**: one container with access to a VM is enough, and the others are only
  noted, without a command. When none has access, choose one and run only its command: `qm set`
  replaces the whole list, so a second command would remove the uid the first one added. Containers
  with the same uid, such as all with PVE's default mapping (`100000`), get access together. A
  privileged container always has access, as root on the node, which isn't recommended.
- **Who sees what**: the calls need `Sys.Audit` on the node. They list only VMs and containers the
  user has `VM.Audit` on; of the other containers they only give the number, and don't name their
  IDs and uids.
- **Wolf in each container (root only)**: logged in as `root@pam`, the panel also shows Wolf's
  state in each running streaming container with the `wsh-wolf` package (whether Wolf runs, its
  VMs, what is missing), and the buttons above the containers act on the selected one: **Start
  Wolf**, **Stop Wolf** and **Restart Wolf** (stop and restart ask first: open streams end), **Add
  VM** (one of the node's VMs with the D-Bus display that Wolf hasn't got) and **Remove VM**. Each
  runs the container's `wsh-wolf` (`start`, `stop`, `restart`, `add-vm <vmid> --restart`,
  `remove-vm <vmid> --restart`) through `pct exec` as a task, whose log the panel shows; a VM whose
  bus refuses the container fails the task with the `qm set` command. Only `root@pam` may do this
  for now, not a privilege that a role could grant; other users, also with every privilege, see the
  panel as before and get 403 from those calls.

| Call | What it does |
| --- | --- |
| `GET containers/<ctid>/wolf` | What the container's `wsh-wolf status --output-format json` says |
| `POST containers/<ctid>/wolf` (`action`: `start`, `stop`, `restart`) | `wsh-wolf <action>`, as a task; `start` and `restart` run `wsh-wolf names` first with the names of the node's VMs with the D-Bus display (a container whose wsh-wolf has no `names` only gets a line in the task's log) |
| `POST containers/<ctid>/vms` (`vmid`) | `wsh-wolf names` as for `start`, then `wsh-wolf add-vm <vmid> --restart`, as a task. The VM must be on the node, not a template, with the D-Bus display (now or after its pending changes) |
| `DELETE containers/<ctid>/vms/<vmid>` | `wsh-wolf remove-vm <vmid> --restart`, as a task (also for a VM that is gone) |

The container must be a running streaming container of the node; `status` has `can-manage`, true
for a user who may use these calls.

Apart from those calls it only reads: it changes nothing on the node and doesn't look into
containers. It doesn't check the GPU, Wolf's ports or a container's firewall. It can't install
`wsh-streaming` or `wsh-wolf`, set up a container, change a VM or pair a client: use the steps above
for that. A container that doesn't have the directory in its configuration isn't found.

### A Windows 98 guest with Glide

Stage 3f: a Windows 98 SE VM drawing through Glide (qemu-3dfx), streamed through Wolf in the
privileged container above, with `e2e/streaming/stream3dfx.py` measuring. No game is needed: the
guest runs `w3dstrm.exe` (`e2e/3dfx/win98/w3dstrm.c`, built with the other Windows 98 test programs
by `e2e/3dfx/win98/build.sh`), a Glide program that takes commands on COM1 and animates at 60
frames a second: a white bar moving across the 640x480 picture and, in its bottom tenth, eight
cells with the frame number's low eight bits (white 1, black 0), where the probe client reads its
eight points. It reports every swap on COM1 (`F <frame> <ms>`), so each decoded frame at the
client says which guest frame it shows and the serial line says when the guest swapped it; that
gives the latency of every guest frame that reaches the client, and the pacing. B held down shows
colour bars instead (input to picture); keys and the mouse are reported as the program's window
gets them; `tone HZ MS` plays through WinMM; `run S PROGRAM` starts another program from
`C:\WIN3DFX` (the demos: `WSHDEMO.EXE`, `WSHSPACE.EXE`).

**The VM.** The guest's disk is the operator's own installed Windows 98 SE (a full clone of one; no
Windows file is in wsh-pve). With the VM stopped, put on its FAT partition (mtools, from the
streaming container with the image's directory bind-mounted, or anywhere else) qemu-3dfx's guest
drivers of the node's revision (`qemu-system-x86_64-3dfx --version` names it; the
`qemu-3dfx-drivers-<rev>` release: `FXMEMMAP.VXD`, `GLIDE.DLL`, `GLIDE2X.DLL`, `GLIDE3X.DLL` in
`C:\WINDOWS\SYSTEM`, `GLIDE2X.OVL` in `C:\WINDOWS`), `W3DSTRM.EXE`, `WSHDEMO.EXE` and
`WSHSPACE.EXE` in `C:\WIN3DFX`, and `W3DSTRM.EXE` once more in the Start menu's StartUp folder.
Then, on the node:

```sh
qm set <vmid> --vga std,memory=128,mesa=1,mesa-display=dbus --audio0 device=AC97,driver=dbus \
  --serial0 socket                       # or std,memory=128,mesa=1,display=dbus: Glide read back, no GL
qm start <vmid>
pct exec <ctid> -- wsh-wolf add-vm <vmid> --restart   # with H264_ENCODER="nvenc" in wsh-wolf.conf
python3 stream3dfx.py --node 127.0.0.1 --keydir /root/.cache/moonlight --app <vmid> \
  --outdir <dir>/<name> --probe-outdir /shared/<name> --shared <dir> \
  --serial unix:/var/run/qemu-server/<vmid>.serial0 --qmp unix:/var/run/qemu-server/<vmid>.qmp \
  --probe-prefix "pct exec <ctid> -- env -i HOME=/root PATH=/usr/local/bin:/usr/bin:/bin" \
  --enter-after 45 --demo
```

`stream3dfx.py` and `stream3d.py` (it imports it) run on the node, where the VM's serial socket
and QMP are; `<dir>` is bind-mounted into the container at `/shared` (the probe writes its frames
and the client's sound there). The probe is paired in the container, on the loopback (`moonlight
pair -pin <pin> 127.0.0.1` there, then `wsh-wolf pair <pin>`). `--enter-after` presses Enter in the
guest while `w3dstrm.exe` doesn't answer: the clone stopped at Windows' network logon dialog at
every boot, and at the first boot with these devices at two new-hardware wizards (the PCI bridge
and AC97 at its new address), which Enter took through. `--api glide3` uses Glide 3.
`--skip glide` leaves out the Glide window and the checks that need it, so a guest without
qemu-3dfx's drivers can still be checked for the stream and its sound.
`--tap-address unix:path=/srv/wsh-dbus-display/<vmid>.sock` adds a second listener in the
container during the latency seconds, which splits the latency at `qemudbussrc`.

**Glide read back needs `SRC_PROPS=shared-map=false`.** With `display=dbus` (no GL) and the shared
map that `qemudbussrc` offers by default, the client kept the first picture of the Glide window:
QEMU sent one `ScanoutMap` for the 640x480 surface and then no `UpdateMap` while the program swapped
60 times a second (on pve-qemu-kvm 11.1.3-4+wsh29; the Windows desktop before it came as plain
`Scanout`s). Without the map every swap came as a `Scanout` (240 in 4 s) and every check passed.
Start Wolf for such a VM with `SRC_PROPS="shared-map=false"` in the container's
`/etc/wsh-wolf/wsh-wolf.conf` and `wsh-wolf restart` (it applies to all the apps of that
Wolf; wisp's VGA picture streams either way).

**A mode change and Wolf's compositor.** The first runs showed the 640x480 Glide picture unscaled in
the top left corner of the client's 1280x800, on a checkerboard: the `compositor` that repeats the
newest picture keeps the size it negotiated first (the 1280x1024 desktop) and draws a smaller input
as it is. `wolf-config.py` now scales the picture to the client's size before the compositor
(stretched, as before) and gives the compositor a black background.

**Measured on the node** (the GTX 1080 node above; KVM, `cpu: pentium3`, 512 MB; Windows' desktop
1280x1024, the Glide window 640x480; the probe in the container on the loopback, H.264 1280x800 at
60 frames/s; 10 s of animation per run, 570-650 latency samples each; every check passed except
the sound, which works since `wsh/0170`, see below):

| | read back, x264 | read back, NVENC | GL, x264 | GL, NVENC |
| --- | --- | --- | --- | --- |
| Guest swap -> decoded at the client, median (min-max) | 25.7 ms (21.9-35.0); Glide 3: 25.5 ms (22.0-32.9) | 23.6 ms (20.5-28.2) | 28.6 ms (23.6-37.8); 33.1 ms (22.6-46.7) with the second listener | 24.9 ms (20.5-30.9), with the second listener |
| Guest swap -> `qemudbussrc` (the second listener), median | 0.7 ms | | 2.6 ms | 2.0 ms |
| New guest frames per second at the client (the guest: 60) | 59.9 | 60.0 | 59.2; 58.8 | 60.1 |
| Interval between new pictures, stdev | 2.1 ms | 1.8 ms | 2.7 ms; 7.3 ms | 1.8 ms |
| Key B -> the program's `WM_KEYDOWN`, median | 4.0 ms | 2.9 ms | 3.3-3.9 ms | 3.6 ms |
| Key B held -> the bars decoded at the client (input to picture), median | 39.7 ms | 41.7 ms | 41.5-43.8 ms | 40.1 ms |

- **Picture**: a still frame decoded at the client against the frame `w3dstrm.exe` drew (its known
  content, scaled to 1280x800): mean difference 2.3/255, 0.23-0.26% of the pixels off by more than
  48; against QEMU's screendump (read back only) 1.1/255. With GL, QEMU's screendump has no
  surface (`no surface`: the console scans a dmabuf out and no VNC client makes QEMU read it back),
  so the known frame is the reference there.
- **Latency**: from the guest's swap (its `F` line on the serial line) to the first decoded frame
  that shows that frame number. Glide frames go out at each swap, not at QEMU's refresh: they reach
  `qemudbussrc` 0.7 ms (read back) or 2.0-2.6 ms (GL, through EGL) after the swap. The rest, 23-30
  ms, is the compositor's next tick, the encoder, the loopback and the client's decode. That is
  half of wisp's 47-55 ms, whose VGA drawing waits for QEMU's refresh.
- **Where GL's cost went in stage 3e**: here `dbus,gl=on` adds 2-5 ms over the read back, not the
  22-36 ms of wisp's VGA picture. The EGL import and the read are the same, so the cost sits on
  the VGA path: with GL, QEMU uploads the VGA surface into a texture at the display refresh and
  hands that over, and NVIDIA's driver doesn't make the read wait for the upload, so a first read
  that misses it shows only in the read 20 ms later (in a Glide run 168 of 3488 second reads
  changed the picture, about 5%; a Glide frame read too early is replaced by the next swap 17 ms
  later anyway). Not measured on the VGA path itself: a fence from QEMU, or a read once the upload
  is done, would show whether that is all of it.
- **Pacing**: the guest's 60 swaps a second reach the client as 58.8-60.1 new pictures a second
  out of 60 frames; with NVENC every guest frame arrived and the intervals spread by 1.8 ms
  (stdev), with x264 a few frames were skipped (one guest frame in 40-80) and the spread was 2-7
  ms. The demos, unpaced: `WSHDEMO.EXE` (tunnel) at 90 frames/s in the guest (median of its FPS
  lines) gave the client a new picture in each of its 60 frames (stdev 4.8 ms); `WSHSPACE.EXE
  -auto` at 23-103 frames/s (median 60) gave 42 new pictures a second (stdev 9.1 ms).
- **Keyboard and mouse**: A, B, Z arrive as virtual keys 65, 66, 90 with scan codes 30, 48, 44,
  down and up, 2.9-4.0 ms after the client sent them. The VM's USB tablet takes absolute positions
  exactly (the client's centre is 639,511 of Windows' 1280x1024; +60,+30 on 1280x800 lands at
  699,550). Relative motion is moved in the console's pixels, which are the Glide window's
  640x480 while a game runs: `move 10 0` moved Windows' pointer by 20 and `move 0 10` by 21. The
  buttons reach the program 8-18 ms after the client.
- **Sound** (pve-qemu-kvm 11.1.3-4+wsh29 with `wsh/0170` on top, wsh-gst-qemu-dbus 0.3, x264;
  `stream3dfx.py --skip glide` on a clone without the Glide drivers; before `wsh/0170`, see
  below): `tone 440 2000` (one 2 s
  `waveOutWrite` at 22050 Hz) through AC97 and the guest's SigmaTel STAC97 driver arrives at the
  client as 1.99 s at 443.0 Hz without a dropout, the first loud packet 75-93 ms after the command
  (three runs); `tone 440 3000` as 2.98-2.99 s, 87-98 ms (one run 205 ms), and in two runs of five
  the client's audio had one gap of about 30 ms some 2.7 s into the tone, with all of the tone there
  (late, not lost; QEMU's own stream, recorded with `qemudbusaudiosrc` in the container, had none in
  four runs). `WSHSPACE.EXE -audiotest` passes `wavcheck.py --signature` on QEMU's stream: eight
  segments, 3.97 s, the largest gap 0.1 ms. Every frequency is 0.68% high (443.0 for 440, 402.7 and
  604.1 for 400 and 600) and the signature 0.68% short, in the guest's data already: the codec runs
  at 48000 Hz (the driver never changes its rate) and QEMU passes that on unchanged, so it comes
  from Windows' conversion from 22050 Hz (not checked with a 48000 Hz sound).
- **Sound before `wsh/0170`**: the 2 s tone was done after 0.32 s (0.6-0.8 s with pve-qemu-kvm
  wsh27), the client got 0.28 s of it at 458.7 Hz with five dropouts, and QEMU's stream carried 0.05
  s. A trace of the guest's accesses to the AC97 (QEMU's `memory_region_ops_*` trace events, enabled
  with QMP `trace-event-set-state` around the tone) shows the cause: after each new buffer the
  driver writes LVI and then the control register again with RPBM (run) set, and QEMU's AC97 started
  the engine afresh at every such write, moving it to the next buffer. So each new buffer skipped
  the one playing, the current index stayed at the last valid one, and WinMM got its buffers back
  long before they had played. On the ICH writing RPBM while it is set changes nothing; `wsh/0170`
  starts the engine only when RPBM goes from 0 to 1 (and resumes a paused engine in its buffer).
  Microsoft's AC97 sample driver, which the codec vendors' Windows 98 drivers are built on, does the
  same, so other WDM AC97 drivers should behave alike (only STAC97 tested). The AC97's bus, the
  tablet's interrupt and the D-Bus audio path were not the cause.
- **`WSHSPACE.EXE -audiotest` never finished** in stage 3f for another reason: on Windows it asked
  for a renderer first (Glide 2, Glide 3 or OpenGL) and waited at that menu; it now starts no
  renderer with `-audiotest`.
- **Other sound cards**: qemu-server (with the wsh patch) offers `sb16` (ISA) besides AC97 and the
  Intel HDA cards; Windows 98 SE has a driver for it in its CAB files (`SB16AWE.INF`, the legacy
  `*PNPB003`, found by the Add New Hardware wizard), not tried here. It has none for the ES1370
  (no `VEN_1274` in its INFs), which qemu-server doesn't offer either.

The VM above was started with `qm start` and a qemu-server that didn't pass `accel=kvm` to the 3dfx
binary, so "KVM" there was most likely TCG: QEMU picks TCG by default for a binary whose name
doesn't end in `kvm` (see [KVM in the 3dfx guide](/guides/3dfx/#kvm)). Check a VM with `info kvm` in
its monitor.

### A Solaris desktop on an SS-5

The sparc32 desktop of an SS-5 VM streams the same way, with picture, sound and mouse. You need:

- A Wolf container set up as in [On a node](#on-a-node). An unprivileged one also needs the udev
  rule described there for its keyboard and mouse.
- An SS-5 VM with OpenBIOS and Solaris on a cg3. The SS-5 is the only sparc32 machine with sound
  (the CS4231): qemu-server refuses `audio0` on the others. Sound there is covered in
  [Sound on the SS-5](/guides/sparc/#sound-on-the-ss-5); Solaris 8 and 9 have known sound problems
  (ROADMAP, "Known and not fixed").

**A new VM** (`sol26-ss5` or `sol7-ss5`). The lab installs Solaris on the serial console, then sets
`vga: cg3,display=dbus` and `audio0: device=cs4231,driver=dbus`. It does not set
`dbus-display-uids`. `SUNWaudmo` (optional) adds the audio demo programs and sounds:

```sh
wsh-lab install sol26-ss5 --vmid <vmid> --disk-size 9G --vga cg3 --dbus-display --packages SUNWaudmo
```

**An installed VM** on the serial console or a TCX: run `touch /reconfigure` in Solaris as root,
shut it down, and make the change with the VM stopped:

```sh
qm set <vmid> --vga cg3,display=dbus --audio0 device=cs4231,driver=dbus
```

In the lab, the reconfigure boot made `/dev/fb` on Solaris 2.6 and 7 under OpenBIOS (see
[A framebuffer after the install](/guides/lab-install/#a-framebuffer-after-the-install)).

**Start it**, on the node as root. The first command is only for an unprivileged container. `<uid>`
is its root's uid on the node: `100000` with PVE's default mapping, or what its `lxc.idmap` maps 0
to. The option replaces the VM's list, so include any uids already there, separated by `;` (in
quotes):

```sh
qm set <vmid> --dbus-display-uids <uid>    # with the VM stopped
qm start <vmid>
pct exec <ctid> -- wsh-wolf add-vm <vmid> --restart   # checks the bus, adds the VM, restarts Wolf
```

- **The uid:** if the VM is already running, stop and start it after changing the option, because
  its bus's policy is written when it starts. If the bus refuses the container, `wsh-wolf vms`
  names the uid and the fix.
- **The order:** the VM's socket exists only while the VM runs, so start the VM first if you want
  to check its bus. If the VM isn't running, the check only says so, and the app waits for it,
  titled with the VM's id alone until Wolf's next start (with the VM running, it gets the VM's
  name). The bus directory must exist when the container starts.
- **Other VMs:** `WOLF_VMIDS` lists every VM Wolf streams, separated by spaces; add this one to it.
  The restart ends any open streams. Pairings are kept.
- **Console:** with a framebuffer, OpenBIOS gives Solaris the screen as its console instead of ttya,
  so `serial0` normally has no login. Log in on the screen.
- **Mouse:** the Sun mouse is relative, and SPARC VMs have no tablet. `wolf-input-bridge` passes
  Moonlight's motion to `qemu-dbus-input`, which converts absolute positions to relative motion.

**Tested by hand** (the owner, 30 November 2026, on a PVE node): Solaris 2.6 on an SS-5 with
OpenBIOS, 256 MB and the cg3 and CS4231 settings above, pve-qemu-kvm 11.1.3-4+wsh39, and Wolf in an
unprivileged container listed in `dbus-display-uids`. It was installed with `sol26-ss5` and switched
to the cg3 by hand. The owner reports that the stream to a Moonlight client worked well, and that
sound and mouse worked fine. This is one person's report on one setup: nothing was measured, and it
says nothing about other machines, guests or graphics cards.

**Tested automatically**, without Wolf, Moonlight or Solaris: `e2e/tests/dbus-display.spec.ts`
checks the command qemu-server builds for an SS-5 with a cg3 and the CS4231 on the D-Bus display,
and that QEMU accepts it. The `wsh-gst-qemu-dbus` CI checks picture, sound, keyboard and mouse on
an SS-5 running wisp ([Streaming sources](#streaming-sources-gstreamer)).

**Not tested:** `--vga`, `--dbus-display` and `--packages` through PVE. `--vga` and `--packages`
were tested in the lab's own QEMU; `--dbus-display` only has unit tests.

### Open issues seen on a node

Seen while streaming a Windows 98 Glide VM through Wolf on a PVE node (November 2026). (a), (d)
and (e) have changes in wsh-pve (not yet run on the node); (b) is reproduced but not
understood yet, (c) not understood yet.

- **(a) Wolf's apps kept the old VM bus after a VM restart, and Wolf didn't start with its
  container.** After `qm stop` and `qm start` of the VM, `wolf-input-bridge` stayed connected to the
  D-Bus socket of the VM's previous run (its `qemu-dbus-input` didn't notice the bus going away), so
  the client's keyboard and mouse no longer reached the guest, and `qemudbussrc` ended the video
  pipeline (EOS) when the VM stopped. Now: `qemu-dbus-input` exits (3) when QEMU leaves the bus and
  the bridge starts it again until the VM's next run is there; the sources run with
  `reconnect=true`; and `wsh-wolf.service` starts Wolf with the container (see
  [On a node](#on-a-node)). Tested in containers without Wolf (`packages/wsh-gst-qemu-dbus/test.sh`,
  and the bridge's restart loop against a VM stopped and started); not yet through Wolf and
  Moonlight on the node.
- **(b) A Windows 98 guest with the USB tablet stops responding after its desktop loaded** while
  Moonlight sends input early. Seen twice on the node, under TCG and KVM; reproduced on 2026-12-08
  in the streaming e2e setup (pve-qemu-kvm wsh43; the operator's Windows 98 SE disk with the PVE
  device set, UHCI at 00:01.2, `-display dbus`, Wolf, the probe client; `w3dstrm.exe` in the
  StartUp folder answering `ping` on COM1 every 2 s for 60 s, a stall being no answer within 8 s or
  no `w3dstrm.exe` within 240 s; input from the first second of the boot, the VM continued just
  after the session started):

  | | USB tablet | PS/2 mouse (`tablet: 0`) |
  | --- | --- | --- |
  | TCG, 50 positions/s, 5 relative moves/s, Shift 1/s, a left click every 3 s | 14 of 45 (one more: the pointer stopped following after 60 s of answers) | 0 of 22 |
  | TCG, the same at 10 positions/s | 3 of 6 | |
  | TCG, positions only (50/s) / Shift only / clicks only | 0 of 4 / 0 of 4 / 1 of 4 | |
  | TCG, no input | 0 of 6 | |
  | KVM, the 50/s mix | 0 of 12 | 0 of 10 |
  | KVM, about 1000 motion events/s, wheel, keys, right and middle clicks | 3 of 8 | 0 of 4 |

  A stall came 3-25 s after `w3dstrm.exe` started, while the rest of the StartUp folder and the
  tray loaded. Most ended when the input stopped (KVM within 0.1 s, TCG 0-29 s); three of 14
  checked stayed for 240 s. During a stall Windows still draws the pointer where the tablet puts it,
  UHCI keeps the tablet's interrupt transfer in its schedule (active, NAK while nothing changes) and
  completes a report for each new position; QEMU's monitor shows the CPU in VMM (`0028:c000xxxx`)
  and 16-bit ring-3 code. The stalls that stay sit either in `hlt` at one ring-0 address with
  interrupts on (the system idle: something waits for good) or in 16-bit ring-3 code; a stall in the
  StartUp's full-screen DOS shortcut stayed in text mode. Every stalled run had mouse buttons in its
  input. So the stalls need the tablet and the input, but QEMU's UHCI and HID model behave as the
  traces should show: no QEMU change. Not narrowed further: which guest driver waits, and whether buttons alone do
  it (too few runs per input kind). A USB mouse (`usb-mouse`) instead of the tablet starts Windows'
  new-hardware wizard on this disk, so it wasn't compared; Windows 98 has no xHCI driver.
  Until then, give such a VM `tablet: 0`; Moonlight's absolute positions then move the PS/2 mouse
  by the difference (`qemu-dbus-input`).
- **(c) A fatal exception 0E in VWIN32** when `WSHSPACE.EXE` was quit with Escape, under TCG. Not
  reproduced under KVM yet.
- **(d) Scaling and conversion on the CPU.** With Moonlight at the client's native resolution, the
  apps scaled and converted the picture on the CPU (`videoscale`, `compositor`,
  `videoconvertscale`) at the client's size before `nvh264enc`. Now `SCALER=cuda` (the default
  with NVENC when GStreamer's CUDA elements are there, which needs `libnvrtc12` in the container)
  does it on the GPU ("Scaling on the GPU" above). Not yet run on a GPU: the pipeline's syntax and
  the CUDA elements' properties are from GStreamer 1.26's documentation, not from a run.
- **(e) Wolf didn't exit when asked to stop.** After a VM reset, `wolf-start` waited for good after
  `pkill -x wolf`; a `SIGKILL` ended it. Wolf's crash dump (`/root/backtrace.<time>.dump` in the
  container, printed by the next Wolf at its start) shows a `SIGSEGV` in an HTTP server thread
  logging a request (`endpoints::serverinfo`, in `boost::log`'s `core::get_logging_enabled`): the
  main thread had returned after its graceful shutdown and the process was running its exit
  handlers (static destructors) while Wolf's other threads still ran. Wolf's `SIGSEGV` handler then
  dumps the stack and calls `exit()` again from the signal handler, which can block for good, as
  here. The burst of `EVP_EncryptInit_ex failed` / `EVP_EncryptUpdate failed` lines just before
  fits the same exit: Wolf's crypto helpers only print OpenSSL's errors (they don't stop), and its
  audio payloader encrypts every packet with a fresh cipher context, which fails once OpenSSL's
  exit handler has cleaned up while that thread still streams (not proven: those lines have no
  time stamps). Two earlier dumps in the container (November 26) look the same. Now
  `wsh-wolf.service` (as `wolf-start` did) kills a Wolf that hasn't exited 15 seconds after
  `SIGTERM`.
  The fix in Wolf itself would be to leave without running the exit handlers once the sessions
  are stopped (`_exit`), or to join its threads first: an upstream report.

## VGA retrace

`retrace=precise` (x86 only) switches QEMU to its precise VGA retrace emulation: reading the input
status register (port 3DAh) reports display enable and vertical retrace with the timing of a real
CRT. QEMU's default, `dumb`, flips both bits together on every read, so a program that waits for
several reads in a row of "display blanked, not in vertical retrace" (a horizontal blank) never sees
it. Wolfenstein 3D (and likely other id and Apogee games of its
time) then stays on a black mode-13h screen; see the [DOS guide](/guides/dos/#vga-retrace-games).

```sh
qm set 130 --vga std,retrace=precise
```

In the web UI it is **Hardware > Display > VGA retrace: Precise (DOS games)**, shown for x86 VMs with a
display type that has it.

- QEMU has no device property for it, only the `-vga` option, and it applies to every VGA device of
  the VM. qemu-server adds `-vga none,retrace=precise` (`none` adds no device) next to the usual
  `-device` (with a `server`, the `-vga` it already passes gets `,retrace=precise`).
- Accepted for the types whose QEMU device is built on QEMU's VGA core: `std` (`VGA`), `cirrus`
  (`cirrus-vga`), `vmware` (`vmware-svga`), `qxl*` (`qxl-vga`), `virtio` and `virtio-gl`
  (`virtio-vga`, `virtio-vga-gl`). Refused at create, update and start with `none`, `serial*`, the
  sparc `tcx` and `cg3`, and on other architectures.
- `retrace=dumb` is QEMU's default and adds nothing to the command line.

## Cirrus fixes from LEMU

pve-qemu patches `wsh/0227`-`0235` (not in a published package yet) bring the `cirrus` card's
fixes from [LEMU](https://github.com/tenox7/lemu) (list and sources: `upstream/lemu-port.md` in the
repository, "x86"). On by default, with nothing to set:

- packed pixels whenever SR7 selects them, whatever GR05's shift mode says (`wsh/0227`-`0228`; an
  8 bpp driver that leaves GR05 at 0 showed planar garbage);
- the hardware cursor redrawn when its image changes in place (`wsh/0229`; a stale hourglass
  under NT);
- system-to-screen colour expansion with dword granularity counts its source lines in bytes
  (`wsh/0230`; XFree86 3.3.6 text as scattered dots);
- CR17 bit 2 (the vertical counter counts pairs of lines) doubles the height, and in interlaced modes
  line compare counts the lines of one field (`wsh/0231`, `wsh/0235`; XFree86's 1280x1024 and
  1600x1200 showed their top half or wrapped at line 1024);
- clock x2 8 bpp modes (SR7 16 bpp clocking, hidden DAC 0x4a) show at full width, with the cursor
  where the guest put it (`wsh/0234`; XFree86 3.2 at 1280x1024).

Off by default: the `cirrus-vga` property `colorexpand-packed` (`wsh/0232`-`0233`) checks a
colour-expanding BLT from video memory by its packed source size instead of its source pitch, which
drivers leave at 0 (BeOS fills rectangles that way; QEMU drops such a BLT). qemu-server doesn't set
it; `args: -global cirrus-vga.colorexpand-packed=on` turns it on.

## How this is tested

`e2e/display/` in the repository, run by the `x86 display matrix` workflow on GitHub-hosted runners
(weekly, on demand and on pull requests that touch it) against the published packages. Two guests,
no third-party drivers:

- **DOS**: FreeDOS 1.4's boot floppy (the same pinned zip as the audio matrix) running
  `DISPTEST.COM`, a small program written for the test (`disptest.asm`, nasm). It draws 16 colour
  bars in text mode 03h and in mode 13h, asks the video BIOS for its VBE information (`4F00h`) and
  sets VBE modes 101h (640x480x8), 111h (640x480x16), 114h (800x600x16) and 117h (1024x768x16)
  through the banked window, drawing the bars into the first bank. It tells the harness on COM1
  what it set and waits there until the pictures are taken.
- **Linux**: Debian 13's kernel with a busybox initramfs and `kmstest` (`kmstest.c`, plain DRM
  ioctls): it loads the device's DRM driver, then sets the connector's preferred mode, 640x480
  and 1024x768 with a 32-bit dumb buffer and the same bars. On QXL with two to four monitors
  (`qxl2`-`qxl4`) it then forces that many connectors on (sysfs `status`) and shows the bars on
  each head at once, one 1024x768 buffer per CRTC (`kmstest heads N`).
- **Linux with fbdev**: the same kernel with the older framebuffer drivers instead of DRM and
  `fbtest` (`fbtest.c`): the bars in the mode the driver starts in, then 640x480x8, 800x600x16 and
  1024x768x16 through `FBIOPUT_VSCREENINFO` (8 bpp and planar through the palette): `cirrusfb` on
  the Cirrus, `uvesafb` (the video BIOS through Debian's `v86d`) and `vga16fb` on the standard
  VGA, and `vesafb` (built in; the kernel's boot sets VBE mode 117h, `vga=0x317`) on all five
  devices.
- **ReactOS**: ReactOS 0.4.16's release CD (its live environment, nothing installed) and
  `wintest.exe` (`wintest.c`, built with mingw-w64) from a floppy. The harness gets there with keys
  (QMP `send-key`): Enter twice on the welcome dialog (language, then "Run ReactOS Live CD"), then
  Win+R and `A:\WINTEST.EXE` on the desktop. `wintest` draws the same bars in a topmost window over
  the whole screen in the mode the live system starts in, then in 640x480, 800x600x16, 1024x768
  and 1280x1024 through `ChangeDisplaySettings` (each size in the deepest colour depth the driver
  lists, 800x600 at 16 bits where listed), and reports the adapter and its mode list
  (`EnumDisplayDevices`, `EnumDisplaySettings`). A mode the driver doesn't list is a note; a listed
  one that is refused, or set but not what was asked for, is a failure.

Each picture is checked three ways: QEMU's `screendump` (size and the colour of each bar), a VNC
client (`rfb.py`: RFB 3.8, Raw and DesktopSize like noVNC, one connection for the whole run, so every
mode change has to reach it as a new desktop size; the frame has to match the screendump), and a
SPICE client (`spice_probe.py`, spice-gtk's GLib library as in `remote-viewer`): every size the
guest set has to appear as the display channel's primary surface, and with QXL heads turned on the
channel's monitors configuration has to list them (1024x768 each, side by side).

Through qemu-server, each x86 `vga:` value is created and checked with `qm showcmd` (also that VNC
is `-vnc unix:...,password=on` and SPICE `tls-port` on 127.0.0.1), and std, cirrus, vmware, qxl and
virtio start both guests with `qm start`, `qxl2`-`qxl4` the Linux guest with its heads. The
clients come in the way the web UI sends them (`pveconsole.py`): VNC as noVNC, through `POST
.../vncproxy` (`websocket=1`) and pveproxy's `vncwebsocket` with the API ticket as cookie, answering
the VNC authentication with the returned ticket (VNC uses its first 8 characters, the password
qemu-server set; a wrong password has to be refused); SPICE as `remote-viewer` from the console
menu, through `POST .../spiceproxy` and its settings: the HTTP proxy (`spiceproxy`, port 3128), the
`pvespiceproxy:` host, the TLS port, password, CA and certificate subject. std, cirrus and vmware
have no SPICE server in qemu-server.

| `vga:` | QEMU device | DOS: text, 13h | DOS: VBE (video BIOS) | Linux DRM driver | Linux KMS modes set |
|---|---|---|---|---|---|
| `std` | `VGA` | yes | 3.0, 16 MiB; 101h, 111h, 114h, 117h | `bochs-drm` | 1280x800, 640x480, 1024x768 |
| `cirrus` | `cirrus-vga` | yes | 3.0, 4 MiB; 101h, 111h, 114h, 117h | `cirrus-qemu` | 1024x768, 640x480 |
| `vmware` | `vmware-svga` | yes | 3.0, 16 MiB; 101h, 111h, 114h, 117h | `vmwgfx` refuses the device | none (text console) |
| `qxl`, `qxl2`-`qxl4` | `qxl-vga` (+ SPICE) | yes | 3.0, 16 MiB; 101h, 111h, 114h, 117h | `qxl` | 1024x768, 640x480; 2-4 heads of 1024x768 |
| `virtio` | `virtio-vga` (+ SPICE) | yes | 3.0, 8 MiB; 101h, 111h, 114h, 117h | `virtio_gpu` | 1280x800, 640x480, 1024x768 |
| `virtio-gl` | `virtio-vga-gl` | - | - | - | refused without a render node (`/dev/dri/renderD*`) |
| `none`, `serial0`-`3` | none (`-nographic`) | - | - | - | - |

Mode 13h is 320x200; QEMU shows it doubled across, 640x400, as a real VGA sends it, and that is
the size VNC and SPICE clients get. `qxl2`-`qxl4` (two to four monitors) are, for a Linux or
"other" guest, the same single `qxl-vga` (`max_outputs=4`) with more video memory (`-global
qxl-vga.ram_size`/`vram_size`); a Windows guest gets one `qxl` device per monitor instead (checked
with `qm showcmd` only). QXL reports only the first head connected until a SPICE client asks for
more (with a guest agent), so the guest forces the others on. The heads' buffers go side by side
into QXL's one primary surface: the screendump and the VNC frame are 2048, 3072 or 4096x768 with
the bars on each head, and the SPICE client gets the heads as monitors of its one display channel
(the channel's maximum is 4). The heads need one buffer each: with one shared buffer and CRTC
offsets, Linux's `qxl` driver lays out each head as wide as the whole buffer (4096x768 for two
heads) and four heads hang the guest.

On the PVE path, Linux guests use KVM when the runner has `/dev/kvm`, DOS guests TCG.

ReactOS 0.4.16 has a driver of its own only for the standard VGA (`bochsmp`, PCI 1234:1111); on
the other four it uses its VESA driver (`vga.sys` through the card's VBE BIOS). There is no Cirrus,
VMware, QXL or virtio display driver in ReactOS. Directly on QEMU (KVM) and through qemu-server
(`vga: std` and `qxl`, `qm start` with the CD and the floppy as `ide2` and `floppy0`; on qxl also
the SPICE client through spiceproxy):

| `vga:` | ReactOS adapter | modes listed | starts in | modes set (bars right in screendump, VNC and SPICE) |
|---|---|---|---|---|
| `std` | Bochs Graphics Adapter | 19, 32 bits only (640x480 to 2560x1600) | 800x600x32 | 640x480x32, 1024x768x32, 1280x1024x32; 800x600x16 not listed |
| `cirrus` | Generic VESA Adapter | 11, 8/16/24 bits up to 1280x1024 (24 bits up to 1024x768) | 800x600x24 | 640x480x24, 800x600x16, 1024x768x24, 1280x1024x16 |
| `vmware` | Generic VESA Adapter | 61, 8-32 bits up to 3840x2160x16 | 800x600x32 | 640x480x32, 800x600x16, 1024x768x32, 1280x1024x32 |
| `qxl` | Generic VESA Adapter | 61, as vmware | 800x600x32 | as vmware |
| `virtio` | Generic VESA Adapter | 55, 8-32 bits up to 2560x1600 | 800x600x32 | as vmware |

The live system reaches the desktop and `wintest` about 42 s after power-on under KVM; a case
takes about 50 s.

| fbdev driver | device | modes shown |
|---|---|---|
| `cirrusfb` | `cirrus-vga` | 640x480x8, 800x600x16, 1024x768x16 |
| `uvesafb` (`v86d`) | `VGA` | 640x480 (start), 640x480x8, 800x600x16, 1024x768x16 |
| `vesafb` (`vga=0x317`) | all five | 1024x768x16 (keeps the boot's mode) |
| `vga16fb` (`vga=0x112`) | `VGA` | none with Debian 13's 6.12: does not bind (below); 640x480x4 with 7.3 |

Known:

- Linux's `vmwgfx` refuses QEMU's `vmware-svga`: "Hardware has no pitchlock" (probe error -38;
  QEMU's SVGA II offers no `SVGA_CAP_PITCHLOCK`), after warning that it runs on an unsupported
  hypervisor. The console stays in VGA text mode; X's `vmware` driver and Windows drivers use the
  device without it. Not fixed: `vga: std` or `virtio` are better choices for Linux guests.
- Through PVE, the serial socket stopped delivering the Linux guest's last lines when the guest
  powered off right after them, while the chardev's logfile had them (stage 1, with a reader every
  50 ms: most likely bytes still waiting in the UART for a full socket, which the logfile had only
  because QEMU logged them on `EAGAIN`). The harness now reads the socket promptly and takes the
  lines after the last one the socket gave from the logfile.
- Debian 13's `vga16fb` (6.12) does not bind: the module loads, the boot sets mode 12h (the kernel's
  `screen_info` has mode 12h) and sysfb makes `vga-framebuffer.0`, but no `/dev/fb0` appears and
  nothing is logged. The case passes while that holds and fails once it binds. With the kernel
  of trixie-backports (7.3.4) it binds ("VGA16 VGA", 640x480x4, the bars right in the screendump,
  VNC and SPICE; 8 and 16 bits refused, as the driver has only the planar mode), so this is the 6.12
  kernel, not QEMU's VGA. The matrix keeps Debian 13's kernel.
- A SPICE client asking the guest for more monitors or another size: the client sends its monitors
  configuration only while a guest agent is connected, and Debian's `spice-vdagent` applies it
  through X (XRandR, from the X session part of the agent; it needs GTK 3, X11, D-Bus and
  `libsystemd`). It doesn't fit the matrix's initramfs without an X server, so it isn't tested:
  `qxl2`-`qxl4` turn the heads on from the guest instead. A small agent of our own (announcing
  `VD_AGENT_CAP_MONITORS_CONFIG` on the `com.redhat.spice.0` port, with `kmstest` following the
  hotplugged preferred mode) would be the way to test it without X.
- The DOS guest's COM1 lines were damaged in CI (stage 1), in two ways. QEMU's chardev logfile,
  which the harness read, had a byte twice whenever the socket was full: the 16550 sends one byte
  per write, each a socket buffer of its own, so a reader that came every 50 ms let QEMU's send
  buffer fill after about 280 bytes (the VBE mode list is ~500); the write got `EAGAIN`, QEMU
  logged the byte anyway, kept it in the shift register and logged it again when the watch sent it.
  The socket itself got every byte once. And `DISPTEST.COM` gave up on a byte after a count of
  `THRE` polls while QEMU held the next byte in THR, so bytes were lost. Fixed: QEMU no longer logs
  a byte the backend refused with `EAGAIN` (pve-qemu `wsh/0394`, qtest `wsh/0395`),
  `DISPTEST.COM` waits up to ten seconds of BIOS ticks for `THRE`, and the harness reads the socket
  as soon as data comes (the logfile only for the lines after the last one the socket gave, at the
  end of a run). Since pve-qemu-kvm 11.1.3-4+wsh102 (the first package with `wsh/0394`) a VBE line
  whose size disagrees with its mode number fails the phase; before, it was a note.

Not covered yet: Windows guests (the stored Windows 3.1 and WfW 3.11 disks with std VGA, the
`-modern` targets with WINVBE at 1024x768x16, Windows 9x and XP) need Microsoft media and run in
the lab only; the SPICE client asking for more monitors (needs a guest agent, above);
`qxl2`-`qxl4` with a Windows guest (one device per monitor) beyond `qm showcmd`; ReactOS through
qemu-server on cirrus, vmware and virtio, and installed ReactOS (the lab's `reactos0416`).

## Further reading

- Read [about SPARC platform graphics combinations](https://wiki.qemu.org/Documentation/Platforms/SPARC) in QEMU documentation
