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
`-r fps` sets the frame rate cap, 1 to 60 (default 20). `-s` shows two
statistics lines in the top left corner. The first has frames per second
against the current cap (`FPS 20/20`), the samples per second that the
device played against the 16,000 target (`AUDIO`), and the share of the
time spent drawing and swapping (`DRAW`). The second has the smallest
queue ahead of the device in the last second in milliseconds (`LEAD`),
the mean time a sleep overshot its timeout (`LATE`, ms), the program's
own queue underruns from `play.error` (`UNDER`), the stream restarts
(`RESET`, see [Device clock](#device-clock)) and the detail level. The F
key toggles the lines while the demo runs. They are off by default so
the pictures stay clean. With the lines on, the program also prints
`DEMO_STATS` once a second with the same fields and the samples played.
`-R` turns the stream restarts on; they are off by default, and `-n`
keeps them off.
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
16,000 Hz. One loop polls `AUDIO_GETINFO`, feeds about a second ahead
with nonblocking writes and animates from `play.samples`. The program
drains the last sixteenth before closing and flushes queued data on
early exit. The sample count selects the scene and the beat. A missed
swap skips ahead in the animation.

The loop keeps two seconds queued ahead of `play.samples`, whatever the
frame rate, and draws at most at the frame rate cap (20 FPS), and only
after new samples have played. Frames follow absolute deadlines from
`gethrtime()`. Solaris rounds a `poll()` timeout up to the next 10 ms
clock tick, so the loop sleeps until one tick before the deadline and
draws from there. A late frame moves the next deadline only when it is
a whole frame behind. Once a second it measures the time spent drawing
and swapping. When that takes over 60% of two seconds in a row, or when
the queue ahead of the device falls under a quarter second, it lowers
the detail one of four levels, and the cap with it (to 3/4, 1/2 and 1/4
of the cap, at least 4 FPS). When the next level up would stay under 45%
for three seconds, it raises them a level. Lower detail draws fewer
segments, stars, knot facets, aurora strips and lettering passes. Every
scene keeps its composition. The rate of the device does not change the
detail: on the emulated codec it can drop to 57% with the CPU idle (see
[Device clock](#device-clock)).
The clear covers the window in eight horizontal strips (`CLEAR_STRIPS`),
so no single fill blocks the emulated CPU for long. The synth advances
phase accumulators per sample instead of multiplying; its output is
bit-identical to the earlier version.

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
exit status. Divide `samples` by `time` on the final `DEMO_FPS` line to
get the playback rate in guest seconds. Both values are read after the
drain. The lab records this as `demo_samples_per_s`.

Once QEMU has exited, the lab checks the length of `audio.wav`
(72 seconds within one second), sample width and variation in each
complete second. It also checks for more than 50 ms of continuous
near-silence (amplitude at most 0.0005 of full scale) between the first
and last audible samples, and for an exact replay of 50 ms of audio
within 250 ms. The checks operate across second boundaries. A WAV can
contain all 72 seconds of music even when delivery takes much longer:
the WAV backend leaves out the time the codec stood still, so a
device that plays at half rate passes the gap check (see
[Device clock](#device-clock)). Use both the rate and the WAV checks to
judge a run.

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

## Device clock

`AUDIO` in the statistics is `play.samples` per second: what the device
has played, not what the program has written. The program keeps two
seconds queued (`LEAD 2000`) at every frame rate, so a rate under
16,000 means the device itself played slowly. On the lab's QEMU (series
through wsh/0369) that rate locks at about 9,000 samples/s (57%) after
one late playback interrupt and stays there for the rest of the stream,
with the CPU mostly idle.

The Solaris 10 mixer plays 48 kHz stereo to the codec in 1,096-byte
buffers (5.7 ms at `play-interrupts=175`) and loads the next buffer
from each terminal count (TC) interrupt. The model of the Ultra 5/10's
EBus DMA (`cs4231-ebus.c`) raises TC when the codec has played a
buffer, and takes the following buffer only after that TC. Each TC
therefore has to be answered within one buffer, 5.7 ms. When an answer
comes later, the codec has stopped, and the model takes the late buffer
only at the next audio backend tick (10 ms). From then on every buffer
is loaded after its predecessor has played and waits for a tick: one
5.7 ms buffer per 10 ms. The driver loads two buffers only when it
starts the DMA, so the stream doesn't recover. A listener hears a
100 Hz chop with 43% of the time silent, and the tempo halves. The
WAV backend writes only what the codec plays, so `audio.wav` still
holds all 72 seconds without a gap, and the lab's gap check cannot see
it.

With `-R` the demo recognises this state: under 75% of the rate for
two seconds while over a second stays queued and drawing takes under
70% of the time. It then flushes its queue (`I_FLUSH`), which stops the
driver's DMA, and writes again from `play.samples`. The driver starts
with two buffers and the stream plays at the full rate until the next
late interrupt. A restart costs one short gap (at most 92 ms in the
trials below) and happens at most every four seconds. The frame rate
and detail no longer follow the device rate, so a slow device no
longer drops the pictures to 10 FPS.

The restart is opt-in. On a Solaris 10 VM with D-Bus audio, streamed
to a remote client, the device played about 13,000 samples a second
with `-n` on a build with PR #836: no lock any more, but the model lost
a little time on every buffer. QEMU's timers run late on a busy host,
and with one buffer loaded the codec waits for the driver's answer to
each TC (PR #839 takes care of the first). Without `-n` the restart, at
the old 90% threshold, fired six times in 30 s and only added gaps. The
threshold is now 75%: under the 81% of that case and above the 57% of
the lock. The trials below used the restart at 90%, the default then.

QEMU's model needed the real fix: take a buffer loaded after the codec
has stopped at once instead of at the next tick. PR #836 did that, so a
locked stream now loses only the driver's answer time per buffer, not
a tick. The model still raises TC when the codec has played a buffer,
not a FIFO's worth earlier when the engine has fetched it as the
hardware does. Larger buffers soften the effect from the guest side:
with `play-interrupts=50` each buffer lasts 20 ms.

### Trace measurement

The rows below ran in two Solaris 10 boots on the lab runner, one TCG
CPU, 1920×1200 with high-resolution 3D, CDE, the 640×480 window and
`-w -s`. QEMU traced `cs4231_ebus_tc` and `cs4231_ebus_load` with
`-msg timestamp=on`. Each TC marks the end of a played buffer in host
time, so the time between two TCs less the buffer's length is the
silence before it: the real-time output a listener hears. Gaps count
silences over 1 ms. The previous loop is the version at 1690f7e. A
hiccup is a 0.4 CPU quota on the lab container for 15 s, 8 s into the
run; half CPU is a 0.5 quota for the whole run.

| Trial | Time s | Samples/s | FPS | Gaps | Silence s | Longest ms | Restarts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous loop, first run after boot | 127.9 | 9,009 | 12.50 | 12,583 | 55.84 | 14.6 | — |
| New loop, second run | 74.1 | 15,552 | 17.33 | 305 | 0.75 | 6.1 | 0 |
| New loop, first run after boot | 75.7 | 15,212 | 17.26 | 672 | 2.41 | 44.4 | 2 |
| Previous loop, hiccup | 118.7 | 9,703 | 12.46 | 10,617 | 46.53 | 27.5 | — |
| New loop, hiccup | 83.1 | 13,859 | 17.06 | 1,852 | 9.92 | 57.5 | 5 |
| Previous loop, half CPU | 126.5 | 9,105 | 12.42 | 12,295 | 54.48 | 18.7 | — |
| New loop, half CPU | 100.3 | 11,488 | 19.17 | 5,211 | 27.52 | 92.0 | 15 |

In the locked runs the previous loop played 55–57% of the time in every
scene after the first and ran at 10 FPS with detail 2 through Gyre,
Portal and Aurora, with drawing at 20–26% of the time: its detail rule
read the slow device as load. The new loop's second run played 94% of
the time in Sunrise and 97–98% in the other scenes, at 15–20 FPS with
detail 0–1. On its first run after boot it locked in Gyre (87% there),
restarted twice and was back at 97–98% from Portal on. After the hiccup the
previous loop stayed at 56–57% in all five later scenes; the new loop
was back at 97–98% from Portal on. At half CPU the lock comes back
within seconds of each restart, so the new loop only gets to 72%; it
keeps 20 FPS at detail 0.

In a third boot, without trace timing, the previous loop locked on its
first run as well (127.8 s) and played at the full rate on two later
runs (73.8 s each), as the new loop did (74.0 and 74.1 s). Whether a
run locks depends on one late interrupt, not on the loop. `LEAD` stayed at
two seconds in every run. `play.error` reported an underrun only twice,
in the half-CPU run with its 15 restarts. Sleeps overshot their timeout
by 1–2 ms on average (`LATE`), and by up to 28 ms on average in a
second under the CPU quota.

## Playback experiments

These tests used one emulated CPU, 1 GiB of guest RAM, the mixer enabled
and the same 640×480 window throughout. Full speed used no quota or
synthetic load. For half CPU, three busy workers shared four host CPUs
with the lab container. The lab got 2,000 µs per 4,000 µs period, or
0.5 CPU. The short period limits the time the quota itself can keep the
codec idle. The slowdown on a particular PVE host may differ.

### Format cost

For each row, a guest probe played 12 seconds of Gyre without drawing.
The timed loop synthesized once at 16 kHz, averaged pairs for 8 kHz or
repeated samples three times for 48 kHz, duplicating them for stereo.
The CPU figures are the guest-wide change in user plus kernel nanoseconds
from `kstat`, divided by 12 and expressed in milliseconds per second of
music. They include other guest activity and measurement overhead.
Elapsed seconds include the drain. The same 16 kHz run on a later trial
took 21.12 s even without drawing. These timings show the variability of
the device clock as well as the cost of conversion.

| PCM | Full CPU ms/s | Full elapsed s | Half CPU ms/s | Half elapsed s |
| --- | ---: | ---: | ---: | ---: |
| 16 kHz mono | 134 | 12.25 | 231 | 12.58 |
| 48 kHz stereo | 169 | 21.49 | 323 | 22.13 |
| 8 kHz mono | 154 | 19.40 | 296 | 13.22 |
| 48 kHz mono | 152 | 17.96 | 320 | 21.27 |

Generating the original 12 seconds took 0.17 s at full CPU and 0.35 s
at half CPU. The demo keeps the original synth and 16 kHz stream.
Disabling the mixer in the disposable guest still left a 12-second
16 kHz trial taking 19.08 s. During a test that cut drawing to one
frame per second of music, the queue still held over 16,000 samples.
Increasing the queue or promoting a writer cannot speed up consumption
of samples already queued.

### 1920×1200 with high-resolution 3D

Rates below are samples per guest second over all six scenes, including
the final drain. The baseline has the same elapsed-time reporting as
the new loop. A zero in the gaps column means neither silence nor a
repeated buffer failed the check. The longest internal quiet run was
11.27 ms. Trials sharing a boot used separate invocations and the byte
offsets of the WAV at each start and finish, with up to one output
buffer of uncertainty at the ends.

| Trial | Full samples/s | FPS | Gaps | Half samples/s | FPS | Gaps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original loop, lab OCR | 8,825 | 18.96 | 0 | 4,716 | 8.47 | 0 |
| Fixed 15 FPS cap, lab OCR | 8,948 | 8.06 | 0 | 5,478 | 4.94 | 0 |
| Cap falling to 1 FPS, lab OCR | 9,750 | 0.82 | 0 | — | — | — |
| Original loop, no scene capture | — | — | — | 7,344 | 15.47 | 0 |
| Paced loop, no scene capture | — | — | — | 7,857 | 11.25 | 0 |
| Paced, 50 playback interrupts/s | 15,763 | 18.42 | 0 | 13,077 | 11.45 | 0 |
| Paced, 15 playback interrupts/s | 14,814 | 13.86 | 0 | — | — | — |
| Paced, 10 playback interrupts/s | 15,424 | 9.65 | 0 | 14,871 | 8.83 | 0 |

The last three rows also omit scene capture. They vary `play-interrupts`
in the disposable guest's `audiocs.conf` from the Solaris default of
175, reloading the driver between trials. The original loop at 15
interrupts/s reached 14,892 samples/s and 13.95 FPS with no gaps at
full CPU. The lower interrupt rates make the sample counter advance in
larger steps. None met the rate target in this series.

OCR and QEMU competed for the same quota. At half CPU both OCR trials
missed the Night screenshot while processing earlier captures. The demo
now requests PPM screenshots, stores them as PNG outside QEMU and skips
OCR for these six captures. The checks still read the PNG pixels directly.

### Frame cap and detail levels

The previous section's trials measured earlier loops. These ran in one
Solaris 10 boot under CDE at 1920×1200 with high-resolution 3D, the
640×480 window placed by `dtwm`, one emulated CPU and no scene capture.
Each row is one whole run, alternating old and new binaries. The rate is
1,152,000 samples divided by the guest seconds to the final drain (for
the previous loop, frames divided by FPS). Half CPU used a 0.5 CPU quota
on the lab container.

| Trial | Samples/s | FPS | Detail |
| --- | ---: | ---: | --- |
| Previous loop, full CPU | 15,100 | 29.55 | — |
| New loop, full CPU | 15,660 | 15.18 | 1 |
| Previous loop, full CPU | 15,320 | 29.44 | — |
| New loop, full CPU | 15,800 | 19.97 | 0 |
| Previous loop, 50 interrupts/s | 15,760 | 30.62 | — |
| New loop, 50 interrupts/s | 15,800 | 19.97 | 0 |
| Previous loop, half CPU | 9,010 | 19.34 | — |
| New loop, half CPU | 9,040 | 19.24 | 0 |

The new loop reaches 98–99% of the rate at full CPU with a third fewer
frames. At half CPU both loops stall at about 9,000 samples/s while the
new one spends only 20–30% of the time drawing. Drawing less does not
help there. That rate is the locked state described under
[Device clock](#device-clock), not a lack of CPU. An earlier version that lowered the detail on the audio rate
alone fell to 5 FPS at the lowest detail and still played at about
9,000 samples/s, which is why the drawing share now gates the change.
A loop that spins on `AUDIO_GETINFO` instead of sleeping in `poll()`
measured the same as the sleeping loop.

On a slow host, set fewer, longer playback buffers in the guest. In
`/kernel/drv/audiocs.conf`, change `play-interrupts=175;` to
`play-interrupts=50;` and run `update_drv -f audiocs` as an
administrator. The earlier table shows 13,077 samples/s at half CPU
with 50 interrupts/s.

## Earlier graphics measurements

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
