# fbDOOM build inputs

Run `python3 e2e/wisp/doom/fetch.py DIRECTORY` with Python 3.11 or newer. It verifies new
and cached archives before extracting only `freedoom1.wad` and `freedoom2.wad` (Phase 1 and
Phase 2, both in the one Freedoom archive). The source, archives, executables and WADs are build
products.

| Input | Pin | SHA-256 of the archive |
| --- | --- | --- |
| [fbDOOM](https://github.com/maximevince/fbDOOM/commit/e52885ff8a4cba99586c33b09339a9a56a69c041), GPL-2.0 | `e52885ff8a4cba99586c33b09339a9a56a69c041` | `216901bd4afeb0d37fd0100e986c909d8b4300d9c4eb9feeabe569b1e8b0551e` (computed here for the codeload tar.gz) |
| Freedoom, BSD-3-Clause | `v0.13.0`, `freedoom-0.13.0.zip` | `3f9b264f3e3ce503b4fb7f6bdcb1f419d93c7b546f4df3e874dd878db9688f59` from the [official signed CHECKSUM](https://github.com/freedoom/freedoom/releases/download/v0.13.0/freedoom-0.13.0-CHECKSUM) |

`sh doom/build.sh ARCH VERIFIED_TARBALL OUTPUT` needs make, patch, and the architecture's
compiler. It applies the following diffs in order and links a stripped static binary without SDL.

| Patch | Purpose |
| --- | --- |
| 01-byte-order | Swap signed 16- and 32-bit WAD fields on big-endian targets. |
| 02-exit | Print the timed line and exit successfully on completion. Propagate engine errors to PID 1. |
| 03-framebuffer | Mount devtmpfs when needed, install the indexed palette or convert to native bitfields, and center the integer-scaled frame (the largest factor that fits, or fbDOOM's `-scaling N`; `doom.py --scale` passes it) using the device stride. Copy each expanded row vertically. Mark frame 70 for QMP. |
| 04-keyboard | Read the VT keyboard type as one byte, probe the correct descriptor and skip polling an unavailable keyboard. |
| 05-response-file | Enable and bound the upstream response-file parser so the OpenBIOS boot arguments stay short. |
| 06-oss-sound | Mix eight DMX effect channels with integer resampling, volume and stereo separation. Stream 44.1 kHz signed little-endian stereo to OSS from the game loop. |
| 07-fps-overlay | Count the frames shown per second (`CLOCK_MONOTONIC`) in `I_FinishUpdate` and, with `-fps` or the `` ` `` key (`KEY_GRAVE`, left of 1), draw the number with a 3x5 digit font in the frame's top-left corner after the frame is scaled into the framebuffer buffer (DOOM's 320x200 buffer is untouched), white on black: the nearest palette entries at 8 bpp, composed from the bitfields in truecolour. Print `fbdoom: fps N (F in M ms)`, the rounded rate and the frames and time behind it, once a second while it is on (with a frame slower than that, after each frame). |
| 08-sun-creator-dfb24 | On Sun's Creator and Elite 3D (`fix.accel` `FB_ACCEL_SUN_CREATOR`, Linux's `ffb`), `mmap()` the card's 24-bit view (dfb24, offset `FFB_DFB24_VOFF`, a 32-bit word a pixel) as the X server does, and store whole pixels, only those that changed since the last frame. The driver's `mmap()` at offset 0 is its 8-bit view of the red channel, and its `write()` reaches the 24-bit view a byte at a time. Other framebuffers keep `write()`. |
| 09-slow-sound | `-slowsnd`, for a machine whose frames take longer than patch 06's 46 ms of buffer (the Browser SPARC page): mix at 11,025 Hz, the effects' usual rate, into 743 ms of buffer, and keep about twice the time of a frame in it. Without the option the sound is as before. |

The [wisp timedemo instructions](../README.md#freedoom-framebuffer-timedemo) cover building
the XZ squashfs data disk, booting and interpreting the measurements, and
[the games disk](../README.md#the-games-disk) (`games.py`: fbDOOM for each architecture and both
WADs on one reproducible image).
