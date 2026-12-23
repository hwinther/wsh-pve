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
`shots/cave.png`, `shots/overview-dusk.png`; the CI workflow keeps them as
an artifact.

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
socket (use/place on a socket). `SPIRE n/8` is always on screen; at 8/8 the
spire glows and the game says so. Digging gives the block; placing uses it
(`-c` creative: endless blocks). Day and night pass every 8 minutes (`-day`),
and the night is dark enough that glowing blocks are your landmarks.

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
  as runs (type 0xff = "as generated"): an untouched world is 121 bytes,
  each edit about 3-6 more. Positions are fixed point (1/256 block),
  angles 1/10000 rad. CRC-32 at the end; a bad file leaves the world as
  it was. A change to the generator needs a new save version.
- **Sound**: four voices, mono 16-bit, integer synthesis: dig (low-passed
  noise, pitch by block), place (falling square knock), step (soft
  scuff), socket chime (rising triangle). 16 kHz, which the CS4231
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

Mesh build per chunk: mesher alone 0.64 ms on x86-64 and 6.5 ms under
qemu-user sparc64; with display list compile 1.6-2.4 ms average on x86-64.
World generation: 130 ms x86-64, 650 ms qemu-user sparc64.

Budget for the Sun: Tidal Lock reaches 15-20 FPS on TCG with a few thousand
primitives. Our default view sends ~6 000 quads (12 000 triangles), so
expect view distance 2 or less at first; the adaptive loop will find it.
If transform is the limit, the next steps are in the stage-2 plan.

## Stage 2: Solaris + Creator3D

1. Build `plat_x11.c` on Solaris 8-10 with GCC 5.5 (or the Solaris 10 disk's
   GCC 3.4.3) as a 32-bit program: `-m32 -I/usr/openwin/include
   -L/usr/openwin/lib -R/usr/openwin/lib -lGL -lX11 -lm`, like Tidal Lock's
   `build.sh`. `gethrtime` is already used on `__sun`.
2. Sound: replace the OSS block with Tidal Lock's `/dev/audio` code
   (`AUDIO_SETINFO` 8000 Hz, mono, 16-bit linear; room from
   `AUDIO_GETINFO` `play.samples` against the samples written; nonblocking
   writes; `I_FLUSH` on exit).
3. GLX: the window already sets its own border pixel for the deeper visual
   on an 8-bit Xsun root.
4. Lab scenario next to `sol10-obp-ffb-demo`: install the FFB and OpenGL
   packages, build from the source CD, run `waferdeep -s -frames N` (plus a
   fixed camera run for screenshots) and record the `WD_STATS` lines.
5. If transform-bound: vertical sections (16 high) with their own frustum
   test, a lower world height, and lists without per-vertex colour changes
   for flat runs. If fill-bound: a smaller window and clearing in strips.
6. Mesh time on TCG may reach tens of ms a chunk: mesh only the touched
   direction lists, or spread a rebuild over two frames.

What it will stress in the FFB model:

- **Z buffer**: every frame clears and tests depth over the whole window,
  many small overlapping quads at grazing angles (terrain steps), and
  `GL_LEQUAL` against coplanar edges.
- **Double buffering**: one `glXSwapBuffers` a frame at the cap, with a full
  colour + depth clear before it.
- **Many polygons**: 6 000-7 000 Gouraud quads a frame (Sun OpenGL splits
  them into triangles), mostly small, and short display lists called up
  to 250 times a frame.
- **Fog**: linear fog on every world polygon. If Sun OpenGL maps it to the
  Creator's depth cueing, it reaches a part of the model the demo never
  touched (Tidal Lock's fog was on one display list).
- **Lines** for the selection box and flat 2D quads for the HUD.
- **Lighting state** changes inside display lists (ambient only, no lights);
  `-L` turns GL lighting off if it costs too much.

## Tests

- `make check`: `tests/test.c`, 57 checks: byte order helpers and CRC,
  noise range, generation determinism and golden hash, lumen/socket counts,
  mesher face counts (single block, cube, two types, sky-light split, chunk
  border, dirty flags, winding), golden world quad count, ray picking
  (straight, diagonal, negative, out of reach), landing and collision, save
  round trip in memory and through a file, golden save bytes, corrupt and
  wrong-version files, sound effects audible and silent after.
- `make check-sparc64`: the same tests built with Debian's
  `sparc64-linux-gnu-gcc` (static) and run with `qemu-sparc64`: big-endian,
  strict alignment. Golden values match. Also passes as an ILP32 x86 build
  (`gcc -m32`), with `-O0`, and under ASan + UBSan.
- `scripts/shots.sh`: four fixed-camera screenshots, each rendered twice and
  compared byte for byte; pixel comparisons for the culling options; the
  sound effects as `shots/sfx.wav`; benchmarks.
- `scripts/xinput-test.sh`: the X11 build under Xvfb driven by xdotool
  (walk, look, dig, place, grab the mouse and turn, save, quit), then the
  save is loaded by the headless build.
