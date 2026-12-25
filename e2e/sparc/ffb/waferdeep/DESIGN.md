# Wafer Deep: design

A small voxel sandbox for the emulated Sun workstations: Solaris 8, 9 and 10
on sun4u with a Creator3D (FFB) and Sun OpenGL, sound through the CS4231. It
is where the FFB and Solaris GCC work meet. The engineering model is "small,
fast C engine on OpenGL 1.x behind a thin platform layer"; the game, art,
blocks, formats and names are its own.

Stage 1 was the engine on Linux: X11/GLX and headless OSMesa builds, unit
tests that also run big-endian under qemu-user sparc64, deterministic
screenshots and a benchmark. Stage 2 (this tree) adds Solaris: the platform
layer, cross builds for Solaris 8 and 9/10, an in-guest build, and the lab
case on the emulated Creator3D.

## Name

**Wafer Deep** (binary `waferdeep`, save files `.wds`, output lines
`WD_*`). The world is a thin wafer of rock strata, 48 blocks deep, with the
caves below it; the name also nods to the silicon in the workstation it runs
on. The spire's platform and pillar are made of `wafer` blocks. The working
title was "Lumen Quarry"; the lumen shards kept their name.

## Art direction

"Dusk strata": flat, vertex-coloured blocks with no textures at all (the FFB
model has no texture unit, and Sun OpenGL would texture on the CPU). The
look comes from colour alone:

- A muted palette of rock layers (blue-grey slate, ochre clay bands, dark
  basalt floor), olive turf, pale silt basins, teal frond groves on violet
  stalks, and warm glowing crystal (gold lumen, lilac quartz).
- Per face direction shading (top bright, sides 80/69 %, bottom 55 %).
- A vertical gradient: every vertex is darkened with depth (69-100 % over
  the 48-block height). It is linear in y, so merged quads look the same as
  single faces.
- Sky light: a face that looks into a covered cell (caves, under
  overhangs) is drawn at 59 %. Free: it is part of the greedy-merge key.
- Patchwork: each merged rectangle gets a small hash tint (90-100 %). The
  greedy mesher's slabs become a deliberate faceted look instead of an
  artefact.
- Day and night scale the colours through the GL ambient term, so display
  lists never change with time. Quartz, lumen and lit sockets are drawn
  without lighting and glow at night. The sky is one clear colour that
  doubles as the fog colour (day cyan, dusk rose, night indigo); sun and
  moon are flat octagons.
- 8-bit safe: all colours are `glColor3ub`, and the scene reads with few
  shades. A 5x7 pixel font drawn as quads (runs merged) for the HUD.

`scripts/shots.sh` renders the reference pictures (640x480, llvmpipe):
`shots/spire-day.png`, `shots/spire-night.png` (five sockets lit),
`shots/cave.png`, `shots/overview-dusk.png`, and the ending:
`shots/spire-lit-day.png`, `shots/spire-lit-night.png`,
`shots/overview-lit-night.png` (the beam from the world's corner) and
`shots/ending-summary.png`; the CI workflow keeps them as an artifact.

## Blocks

| Id | Name | Notes |
| --- | --- | --- |
| 1 | basalt | floor at y 0, cannot be dug |
| 2 | slate | the main rock; bare on high tops |
| 3 | ochre | clay bands in the slate, bare on steep slopes |
| 4 | loam | soil under turf |
| 5 | turf | grassland surface |
| 6 | silt | low basins |
| 7 | verdite | green mineral veins |
| 8 | quartz | lilac crystal on cave walls and peaks, glows |
| 9 | lumen | rare gold crystal deep in caves, glows; the goal item |
| 10 | stalk | grove trunks |
| 11 | frond | teal grove canopies |
| 12 | brick | building block (start inventory 64) |
| 13 | socket | the spire's eight sockets, fixed |
| 14 | socket-lit | a socket with a lumen shard set in it, glows |
| 15 | wafer | silicon-grey building block; the spire platform and pillar (start 32) |

All blocks are opaque cubes: no transparency sorting, no alpha.

## Loop

Sandbox with one goal. The world has a spire at its centre: a wafer
platform with a ring of eight dark sockets. Lumen shards grow only deep in
caves (below y 14, on walls next to air). Dig them out and set one into each
socket (use/place on a socket). `SPIRE n/8` is always on screen. Digging gives the block; placing uses it
(`-c` creative: endless blocks). Day and night pass every 8 minutes (`-day`),
and the night is dark enough that glowing blocks are your landmarks.

### The ending

The eighth shard lights the spire:

- **A fanfare** instead of the socket chime: a rising G major arpeggio
  (G4 B4 D5 G5, one note every 130 ms) that rings on as a chord for 1.8 s.
  Each note is a triangle with a quarter of its octave on top; integer
  synthesis like the other effects, in one voice.
- **A beam of light** climbs from the top of the pillar into the sky over
  4 s (eased), then stays, with a slow shimmer. It is two camera-facing
  bands of 8 quads each, drawn after the world with the depth test on and
  depth writes, fog and lighting off: a gold halo blended additively
  (`GL_SRC_ALPHA, GL_ONE`) and a pale core blended over the sky
  (`GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA`), so it reads by day as well as
  by night. Each vertex further than 90 % of the far plane is pulled in
  along its line of sight to that distance: its place on the screen stays
  the same, the terrain that is drawn still hides it, and the beam shows
  through the fog and from anywhere in the world, even at view distance 1.
  Far off it widens a little (1.2 % of the distance) to stay more than a
  hairline.
- **A summary** comes up 2.5 s after the shard is set: time played (real
  time, `H:MM:SS`), days passed (game time), blocks dug and placed, the
  deepest y the player's feet reached, and the shards set. Any key or button
  closes it (keys in its first 0.8 s are ignored, so the held place key
  doesn't), and it goes by itself after 12 s. Play goes on.
- **The world answers**: once lit, nights are lighter (ambient 0.28 ->
  0.45) and the night sky warmer and less dark, faded in with the beam.
  Day is unchanged.

The win and the statistics are kept in the save. A game loaded with all
eight sockets lit shows the beam at once, without the summary; that includes
version 1 saves, which load as not won with zero statistics. `-lit 8` lights
the spire for screenshots (`-ending` adds the summary), and `-lit 7` leaves
the socket in front of the start for last.

## Controls

| Input | Action |
| --- | --- |
| W A S D | walk |
| mouse (after a click grabs it) or arrow keys | look |
| Space / Shift or Z | jump; fly up / down |
| left button or X | dig (held: repeat) |
| right button or C | place, or set a shard into a socket |
| 1-9, 0, -, =, wheel, Tab | pick a block |
| G | fly on/off |
| F | statistics line (`-s` at start) |
| K or F5 / L or F9 | save / load (`-o file`, default `wafer.wds`) |
| N | skip time ahead |
| PgUp / PgDn | view distance limit |
| Esc | release the mouse; again to quit. Q quits. |

## Engine

C99 in a conservative subset (no VLAs, declarations at block start, no C11,
single-threaded; `-std=c89 -pedantic` reports only one long string).
Dependencies: libc, libm, GL 1.1, and the platform layer.

| File | Contents |
| --- | --- |
| `src/wd.h` | world size, block ids, module interfaces |
| `src/world.c` | block table, integer noise, generation, edits |
| `src/mesh.c` | greedy mesher (GL-free) |
| `src/player.c` | DDA ray picking, player physics and collision |
| `src/play.c` | the rules: digging, placing, the spire's sockets, the win, statistics |
| `src/save.c` | save files, CRC-32, big-endian helpers |
| `src/sfx.c` | procedural sound effects, integer synthesis |
| `src/png.c` | PNG writer (stored deflate) |
| `src/render.c` | OpenGL 1.1 renderer, HUD, font |
| `src/game.c` | game loop, input, HUD, headless shot and bench modes |
| `src/plat.h` | the platform interface |
| `src/plat_x11.c` | X11/GLX; OSS sound on Linux, `/dev/audio` and `gethrtime` on Solaris |
| `src/plat_osmesa.c` | headless OSMesa |
| `tests/test.c` | unit tests |

- **World**: 128x128x48 blocks, one byte each (768 KiB), 8x8 chunk columns
  of 16x16x48. Fixed size keeps memory and saves predictable on the Sun.
  Outside the world is air (sides, top) or basalt (below).
- **Generation** is integer-only (hash-based value noise with a fixed-point
  smoothstep), so a seed gives the same world on SPARC and x86; the tests
  check a golden hash. Height from three octaves; strata bands from a 2D
  noise offset; caves where a 3D noise sum falls in a narrow band (winding
  tunnels); minerals by hash; groves by hash and noise; the spire last.
- **Mesher**: per face direction and slice, a mask keyed by (block type,
  sky light), merged greedily into rectangles; four vertices a quad,
  counter-clockwise from outside, `short` positions and byte colours.
  Glowing faces go to a second buffer. Integer only.
- **Renderer**: per chunk, 2 parts x 6 face directions = 12 display lists
  of `GL_QUADS` with `glColor3ub` + `glVertex3s`. Culling before anything is
  sent to GL:
  - view distance (chunk circle) and the frustum (chunk boxes);
  - *direction culling*: a list whose faces all point away from the
    camera is skipped (we keep each list's plane range). Sun OpenGL
    transforms on the CPU and GL back-face culling only acts after the
    transform, so this saves the expensive part. Pixel-identical.
  - *cave culling*: faces wholly below the lowest open-sky column of their
    chunk are a separate part, drawn only within one chunk of the camera or
    when the camera is under a wide roof (5x5 columns covered). From above
    ground this changes 1-2 pixels of 307 200 in the test views.
  Then linear fog ending at the view distance, a sun or moon disc, the
  selection box (`GL_LINES`) and the HUD in `glOrtho`. Back-face culling
  and the depth test (`GL_LEQUAL`) are on.
- **Incremental rebuilds**: an edit marks its chunk and the neighbours it
  touches dirty; the loop rebuilds at most `-m` (1) dirty chunks a frame,
  nearest first. Chunks come into range the same way.
- **Frame loop**: as in the Tidal Lock demo: a frame cap (`-r`, 20), and once a
  second the frame rate and the share of time spent working decide the
  view distance: below 90 % of the cap with over 60 % load lowers it, four
  calm seconds under 45 % load raise it again (to `-v`, 3). `-s` / F shows
  `FPS TRIS CH VD LOAD MESH` and prints `WD_STATS` lines once a second.
- **Picking**: Amanatides-Woo grid DDA to 6 blocks, returning the block and
  the face normal (the cell to place into).
- **Player**: 0.6 x 1.7 box, axis-separated moves with a binary search to
  the contact, gravity, jump, fly; fixed sub-steps of at most 1/50 s.
- **Saves**: big-endian fields written byte by byte, never a struct. The
  file stores the seed and only the difference from the generated world
  as runs (type 0xff = "as generated"): an untouched world is 147 bytes,
  each edit about 3-6 more. Positions are fixed point (1/256 block),
  angles 1/10000 rad. Version 2 adds 26 bytes after the inventory: won,
  deepest y, and as u32 the play time in ms, the game ticks (65536 a day),
  both again at the win, blocks dug and placed. Version 1 files (121
  bytes untouched) still load. CRC-32 at the end; a bad file leaves the
  world as it was. A change to the generator needs a new save version.
- **Sound**: four voices, mono 16-bit, integer synthesis: dig (low-passed
  noise, pitch by block), place (falling square knock), step (soft
  scuff), socket chime (rising triangle), and the fanfare for the eighth
  shard (above). 16 kHz, which the CS4231
  takes as it is. The loop keeps 1.5 frames of sound queued (0.1-0.5 s),
  so a slow frame on the emulated CPU doesn't run the device dry.

## Performance

Measured on the shared runner (llvmpipe, 640x480, 2 CPUs, other jobs
running, so milliseconds vary by about 2x between runs). The benchmark
orbits the spire for 120 frames and digs every fifth frame.

| Configuration (view distance 3) | Triangles a frame (avg / max) |
| --- | --- |
| one quad per face, no culling | 62 900 / 68 200 |
| greedy | 26 600 / 29 000 |
| greedy + cave culling | 17 000 / 19 500 |
| greedy + cave + direction culling (default) | 11 800 / 13 700 |

| View distance (default culling) | Triangles avg / max | ms a frame (llvmpipe) |
| --- | --- | --- |
| 2 | 8 900 / 10 900 | 8-15 |
| 3 | 11 800 / 13 700 | 8-15 |
| 4 | 14 800 / 17 200 | 8-16 |

Over the whole world greedy meshing gives 39 800 quads against 102 400 (2.6x).

The beam adds 16 quads (32 triangles, 64 vertices) and one blended band
across the screen: on llvmpipe the orbit at view distance 1 measured 2.9-3.3
ms a frame without it and 3.2-3.5 ms with it, within the runs' noise. On
the Creator3D, where Sun OpenGL transforms on the CPU, 64 vertices are under
2 % of the 4 150 triangles at view distance 1; not measured in the guest yet.

Mesh build per chunk: mesher alone 0.64 ms on x86-64 and 6.5 ms under
qemu-user sparc64; with display list compile 1.6-2.4 ms average on x86-64.
World generation: 130 ms x86-64, 650 ms qemu-user sparc64.

On the emulated Sun the loop settles at view distance 1: see "Lab
results" below.

## Solaris and the Creator3D

### Port

- `plat_x11.c` builds unchanged in its X11/GLX part: OpenWindows' Xlib and
  Sun OpenGL's GLX. The window sets its own border pixel for the 24-bit GLX
  visual on Xsun's 8-bit root. On its first `MapNotify` it takes the
  keyboard focus, because a bare Xsun has no window manager to give it.
- Time comes from `gethrtime()`.
- Sound: `/dev/audio` with `AUDIO_SETINFO` (16-bit linear, mono, 16 kHz),
  nonblocking writes, the queue measured as samples written minus
  `play.samples`, `I_FLUSH` on exit.
- `sun` is a predefined macro on Solaris (GCC's `-std=gnu99`): the sky's
  sun direction is `sun_dir`.
- Builds: `build.sh` in the guest (Solaris 10's GCC 3.4.3: 27 s for the
  whole game under TCG), or `cross/` with the toolchain's GCC 7.5.0 (`x75`
  for Solaris 9 and 10, `x75s8` for Solaris 8), 52 KB stripped. The cross
  binaries link only `libGL.so.1`, `libX11.so.4`, `libm.so.1` and
  `libc.so.1`, with `/usr/openwin/lib` as the run path and libgcc static.

### Lab results

`solaris-ffb-waferdeep.py` on the lab's QEMU (pve-qemu-kvm 11.1.3-4+wsh103:
FFB vblank, depth cueing, stencil), Sun OpenBoot 3.31, one TCG CPU, 1 GiB,
Xsun at 1152x900 with the game's 640x480 window at the top left. Frame cap 20.

| Guest | OpenGL | Binary | Result | Settled |
| --- | --- | --- | --- | --- |
| Solaris 10 1/13 | `Creator-3D, VIS` 1.3, Sun OpenGL 1.5 (patch 120812-32) | built in the guest, GCC 3.4.3 | passed (911 s) | view distance 1, 17.5 FPS, 4 150 triangles, load 99 % |
| Solaris 9 9/05 | `Creator-3D, VIS` 1.2, Sun OpenGL 1.2.2 (DVD) | cross `x75` | passed (529 s) | view distance 1, 20 FPS (the cap), 4 150 triangles, load 93 % |
| Solaris 9 9/05, `-r 15` | as above | cross `x75` | passed (415 s, no pictures) | view distance 2, 15 FPS (the cap), 5 900 triangles, load 84-96 % |
| Solaris 8 2/02 | Sun OpenGL 1.2.1 (8 1/01 supplement CD) | cross `x75s8` | Xsun hangs on the FFB (below) | - |

The frame loop starts at view distance 3 (8 830 triangles, 19 chunks):
10 FPS on Solaris 10 and 13 FPS on Solaris 9. Both are below 90 % of the
cap with the CPU busy, so the loop steps down to 2 (5 900 triangles,
11-17 FPS) and then 1 (4 150 triangles, 13-22 FPS). The loop never has
spare time on TCG (load stays above 85 %), so it does not step up again.
A chunk mesh takes 37-44 ms with GCC 3.4.3 and 24-28 ms with GCC 7.5.0;
the start (46 chunks in range at once) 1.7 s and 1.1 s.

Pictures. The four fixed-camera views drawn by Sun OpenGL on the
emulated Creator3D match the llvmpipe references from `scripts/shots.sh`
almost exactly: 0.1-1.0 % of the pixels differ by more than 24 levels in
a channel, mean differences 0.5-1.8 levels (edges, the X pointer, and a
slightly redder far fog). Solaris 9 and 10 give the same pictures. Triangle
counts are the same as on Linux (13 180 for the spire views, 8 426 for
the overview).

Fog. Sun OpenGL draws GL linear fog with the Creator's depth cueing
(pve-qemu wsh/0366): the dusk overview with fog differs from the same view
without it in 33 % of the window, and matches the llvmpipe fog to within
2 levels on average. Night (glowing quartz, lumen and lit sockets drawn
unlit) is right too.

Keyboard-only play: C placed a brick on the pillar, X dug it and the
pillar block behind it (each heard in the guest's audio: three effects at
16 kHz), the left arrow turned the view, G switched to flying, K saved
(124 bytes), Q quit. A QMP screendump stalls the guest for about a second
(the one-second stats line around a screenshot shows 1-8 FPS).

Solaris 8: the Solaris 8 1/01 FFB driver (`ffb` 1.28) attaches on the
2/02 disk, but when Xsun starts the kernel prints `invalid vector intr:
number 0x7f3, pil 0x0` and Xsun never draws or answers. Solaris 9 and 10
don't print it. The Solaris 8 binary is built and on the CD, but untested
on the card. It may be the FFB's vertical retrace interrupt
on a vector the older driver doesn't register, or the 1/01 packages on a
2/02 system; see the fix list.

### Next steps for speed

- The frame cap: at `-r 15` the loop keeps view distance 2 on Solaris 9
  (above). A softer step-down rule (for example 75 % of the cap) would
  do the same at 20.
- Transform: Sun OpenGL transforms on the guest CPU, so fewer vertices
  per frame count most: vertical sections (16 high) with their own frustum
  test, and a lower world height.
- Mesh time (25-45 ms a chunk on TCG): mesh only the touched direction
  lists, or spread a rebuild over two frames.

## Tests

- `make check`: `tests/test.c`, 98 checks: byte order helpers and CRC,
  noise range, generation determinism and golden hash, lumen/socket counts,
  mesher face counts (single block, cube, two types, sky-light split, chunk
  border, dirty flags, winding), golden world quad count, ray picking
  (straight, diagonal, negative, out of reach), landing and collision, save
  round trip in memory and through a file, golden save bytes, corrupt and
  wrong-version files, the statistics and the win through a save, a
  version 1 file written by the game before the ending, the dig and place
  counters, the sockets and the win, the summary's text, sound effects
  audible and silent after, and the fanfare (golden samples, loud but not
  clipped, notes entering in turn, the same every time).
- `make check-sparc64`: the same tests built with Debian's
  `sparc64-linux-gnu-gcc` (static) and run with `qemu-sparc64`: big-endian,
  strict alignment. Golden values match. Also passes as an ILP32 x86 build
  (`gcc -m32`), with `-O0`, and under ASan + UBSan.
- `scripts/shots.sh`: eight fixed-camera screenshots (four of them the
  ending), each rendered twice and compared byte for byte; pixel comparisons for the culling options; the
  sound effects as `shots/sfx.wav`; benchmarks.
- `scripts/xinput-test.sh`: the X11 build under Xvfb driven by xdotool
  (walk, look, dig, place, grab the mouse and turn, save, quit); the
  `WD_DIG`, `WD_PLACE` and `WD_MSG SAVED` lines and the save's size are
  checked. A second run plays the ending: `-c -lit 7`, look down at the
  last socket, set the shard (`WD_WIN`, `WD_ENDING shown`, the summary's
  `WD_SUMMARY` lines), close the summary with a key (`WD_ENDING
  dismissed`), place and dig a block, save and load (`WD_LOAD won=1`, and
  the file's version and won bytes).
- The `Wafer Deep` workflow runs all of the above on each pull request
  that touches the game, and `tests/test_waferdeep.py` (in `e2e/sparc`)
  checks the lab case's picture and stats parsing offline.
- The lab case `solaris-ffb-waferdeep.py` (above) on Solaris 9 and 10.
