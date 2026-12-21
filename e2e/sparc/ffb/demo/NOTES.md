# Tidal Lock

A 72-second OpenGL and CS4231 demo for Solaris 10 on sun4u. The geometry,
lettering and four voices are generated in C. No asset files are needed.

## Build and run

On Solaris 10 1/13 SPARC, use the disk's GCC 3.4.3 and development headers.
Install the Creator driver, configuration tool and Xsun module
(`SUNWffb.u SUNWffbcf SUNWffbw`) and Sun OpenGL (`SUNWglrt SUNWglh`) from
`Solaris_10/Product` on the DVD. Run `devfsadm -i ffb` and
`devfsadm -i audiocs` as an administrator. Start a fresh Xsun on
`/dev/fbs/ffb0`. Use a local X session with access to `/dev/audio`.

From this directory, run the following commands.

```sh
sh build.sh
./ffb-demo
```

The default (`-w`) is a resizable 640×480 window for lower fill cost
on the lab's TCG. Use `-f` for fullscreen at the current display size.
Escape, Q and the window manager close command end playback early.
`build.sh` accepts the output path as its argument and a compiler via
`CC`. It builds a 32-bit executable with the OpenWindows headers, library
directory and runtime search path. It links libGL, libX11 and libm.
For read-only media, run `sh build.sh /tmp/tidal` and then `/tmp/tidal`.

## Score and pictures

The score in [music.c](music.c) runs at 120 BPM. Each sixteenth has 2,000
samples. Six bars make one scene. A variable-duty pulse plays the hook
over a narrow pulse arpeggio and a triangle bass. The percussion voice
switches between a falling square-wave kick, noise snare and short hats.
The last bar fades out.

| Seconds | Scene | Drawing commands in [scenes.c](scenes.c) |
| --- | --- | --- |
| 0–12 | Sunrise | A striped sun rises over a moving perspective grid. Offset passes of smoothed, blended line strips draw the title using a hand-built stroke alphabet. |
| 12–24 | Gyre | A trefoil tube rotates between two coloured lights. A display list reuses the mesh, with per-vertex lighting, Gouraud shading, Z testing and linear fog. Three satellites pulse on the beat. |
| 24–36 | Portal | A triangle fan writes 1 into the cleared stencil. An equality test clips an eclipse, moving ridges, water and reflected light to that circle. The stars and instrument rings stay outside. |
| 36–48 | Aurora | Three flowing triangle strips use interpolated alpha and additive blending over a crescent moon. Smoothed wave lines cross the foreground. |
| 48–60 | Current | A sine-wave text scroller flies through a tunnel of rotating hexagons. |
| 60–72 | Night | A gold vector sign-off and four inclined satellite tracks close the loop. |

The playback stream uses native-endian 16-bit linear PCM, mono, at
16,000 Hz. The stored disk reported the CS4231 mixer enabled. The main
loop polls `AUDIO_GETINFO`, feeds up to a second ahead with nonblocking
writes and animates from `play.samples`. A missed swap skips ahead in
the animation. The time from `gethrtime()` measures FPS and detects a
stalled device. It never selects a scene. The program drains the last
sixteenth before closing and flushes queued data on early exit. To avoid
drawing near-identical frames when audio falls behind, the loop waits
for at least 1/36 second of new samples between swaps.

## Lab

[sol10-obp-ffb-demo](../../matrix.py) is in `openboot-features`.
It reuses [solaris-ffb-gl.py](../../scenarios/solaris-ffb-gl.py) to
install the packages, check the FFB and Xsun, locate the compiler and
mount the generated source CD. The demo takes the place of the install
check and CDE in this case. It uses `-w` to limit the number of pixels
filled under TCG. The window occupies the upper left 640×480 pixels of
the Xsun screen. To run the case alone, use the
[Solaris 10 FFB command](../../README.md#solaris-10-ffb) with
`--var GLX_PROBES=demo --var AUDIO=wav` in place of `--var X=cde`.
For the large mode add `--var FFB_RES=1920x1200x75` and
`--var 'EXTRA=-global sun-ffb.hires-3d=on'`.

The probes in [_ffb_demo.py](../../scenarios/_ffb_demo.py) check direct
Creator rendering, depth and stencil sizes, colour counts and changes
between screenshots. The demo announces each capture after a swap four
seconds into that scene. The case waits for the final FPS line and a zero
exit status. Once QEMU has exited, it checks the length of `audio.wav`
(72 seconds within one second), sample width and variation in each
complete second.

## Model and timing observations

- Tests used the branch's QEMU 11.1.3 series through wsh/0369, the FFB
  FCode from this tree, Sun OpenBoot 3.31, one TCG CPU and 1 GiB of
  guest memory. Xsun reported an 8-bit root. The program explicitly sets
  the border pixel for its deeper GLX visual. Sun OpenGL reported direct
  `Creator-3D, VIS`, 28 depth bits and four stencil bits.
- The FFB accepts screen-space primitives. Sun OpenGL handles transforms
  and lighting on the guest CPU. No texture unit is modelled. This demo
  uses vertex colours, gradients and line work. The blend modes use
  source alpha and either one or one minus source alpha. Only stencil values
  0 and 1 are needed. At high resolution, normal FFB mode aliases the two
  colour banks and loses buffer C. Use the high-resolution 3D option for
  separate colour banks, Z and stencil.
- Xsun can refuse a second connection immediately after the first client
  disconnects. Both lab screen checks now read one successful `xdpyinfo`
  result. The Solaris CD driver sometimes returned "no such device" on
  the first mount after a disc swap. A retry worked on the same slice.
- The initial three-torus program ran in a 640×480 window on the
  1152×900 display. It completed at 28.80 FPS with about 30 seconds of
  sound. Its frame counter barely advanced over the tail of playback
  with a separate writer draining the shared stream. The bounded queue
  in the final version keeps the last scene moving.
- Reproduced the [QEMU WAV header bug](../../../../upstream/qemu-audio-wav-header-sizes.md).
  The RIFF and data lengths were both zero even after a clean guest
  shutdown. The case uses the lab's [wavcheck](../../../audio/wavcheck.py)
  reader, which measures the PCM payload when those lengths are missing.
  The exported excerpt has a standard header.

## Measurements

| Xsun display | Drawing area | Swaps | FPS | Guest elapsed |
| --- | --- | ---: | ---: | ---: |
| 1152×900 | 640×480 matrix case | 2,470 | 19.03 | 129.8 s |
| 1152×900 | 640×480 after resize | 2,456 | 30.09 | 81.6 s |
| 1152×900 | 800×600 | 2,460 | 18.62 | 132.1 s |
| 1152×900 | fullscreen | 2,489 | 15.63 | 159.2 s |
| 1920×1200, high-resolution 3D | fullscreen | 2,318 | 10.85 | 213.6 s |

FPS counts swaps divided by guest elapsed time from opening the audio
stream through the final drain. The high-resolution run also took video
frames over QMP. Both fullscreen runs used the same drawing code as
`-f`, before the default changed to a small window. Separate fullscreen
runs exited with status zero on Q and Escape sent through QMP.

The 72-second score takes longer to play under graphics load. Both
`play.samples` and the WAV payload grew more slowly than elapsed time.
For example, on the 1152×900 display the 40-second cue arrived after
90.47 seconds fullscreen, 72.28 seconds in the matrix case and 42.36
seconds in the resized window. The resize trial followed a change from
high resolution back to 1152×900 with `ffbconfig` and ran without
background framebuffer recording. Its 81.6-second result did not repeat
on a fresh boot. These runs do not isolate the slowdown to the FFB or
the codec. No emulator patches were changed.

The final matrix case passed. The WAV held 71.999 seconds of 16-bit
stereo at 44.1 kHz. Peak amplitude was 0.202 of full scale (−13.9 dBFS).
The sample clock keeps cuts aligned even when the 60–90 second target
is exceeded in guest time.

The high-resolution video uses 12 frames per second of captured sound,
sampled from QEMU as the WAV grew. It shows the intended pace. All five
cuts fell within one video frame of their beat. A 12-second excerpt
starts with Gyre. The proof WAV is mono at 16 kHz, converted from the
lab's 44.1 kHz stereo output.
