/*
 * The wsh software renderer (soft.c): the back end of the 3dfx programs (e2e/3dfx) on machines
 * without 3D hardware, such as wisp's framebuffer tier (e2e/wisp, kernel-fb). It draws into a
 * 32-bit frame in memory; the front end shows each finished frame.
 *
 * soft.c is built once per program with SOFT_HEADER naming the program's header, its "shim", which
 * must provide what the program's back ends implement: struct dvtx, struct rstate, BLEND_NONE,
 * BLEND_ALPHA and BLEND_ADD, TEX_COUNT and struct backend with the members of wshdemo's demo.h (see
 * there for what each means), and uint32_t/uint8_t. wshdemo's shim is demo.h itself:
 *
 *   cc -DSOFT_HEADER='"demo.h"' -Idemo ... soft/soft.c
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * GPL-3.
 */
#ifndef WSH_SOFT_H
#define WSH_SOFT_H

#include <stdint.h>

/* The largest frame (the colour and depth buffers are static) */
#define SOFT_MAX_W 640
#define SOFT_MAX_H 480

/* The back end, for the program's main (demo_main(argc, argv, &soft_backend)) */
extern const struct backend soft_backend;

/* Front-end knob: point sampling even where the program asks for bilinear filtering (cheaper) */
extern int soft_force_point;

/* Provided by the front end: show a finished w x h frame, 0x00RRGGBB per pixel, rows top first */
void plat_present(const uint32_t *rgb, int w, int h);

#endif
