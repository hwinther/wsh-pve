/*
 * Wafer Deep: the OpenGL 1.1 renderer (display lists per chunk, fog,
 * vertex colours, no textures).
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#ifndef WD_RENDER_H
#define WD_RENDER_H

#include "wd.h"

struct render_stats {
    int chunks_drawn;       /* last frame */
    long tris;              /* last frame: world triangles drawn */
    long tris_culled_deep;  /* last frame: cave triangles skipped */
    long tris_culled_dir;   /* last frame: triangles facing away, not sent */
    int builds;             /* chunk meshes built so far */
    double build_ms_total, build_ms_max, build_ms_last;
    long quads_built_last;
};

struct camera {
    float x, y, z, yaw, pitch;
};

struct sky {
    float rgb[3];           /* clear and fog colour */
    float ambient;          /* 0..1, scales lit faces */
    float sun_dir[3];         /* direction towards the sun (or the moon at night) */
    int night;
};

extern struct render_stats render_stats;
extern int render_lighting;     /* 1: ambient via GL lighting; 0: fixed colours */
extern int render_greedy;       /* mesher mode */
extern int render_cave_cull;    /* skip deep cave faces from above ground */
extern int render_dir_cull;     /* skip face directions turned away from the camera */
extern int render_fog;          /* linear fog to the sky colour at the view distance */

int render_init(void);
void render_resize(int w, int h);
/* Builds up to max dirty chunks within vd chunks of (px, pz), nearest first.
 * max < 0: all of them. Returns the number built. */
int render_build(struct world *w, float px, float pz, int vd, int max);
void render_world(const struct world *w, const struct camera *cam, const struct sky *sky, int vd,
                  const struct ray_hit *sel);
/* 2D overlay in pixels, origin top left */
void render_hud_begin(void);
void render_rect(int x, int y, int w, int h, const unsigned char rgb[3]);
void render_frame_rect(int x, int y, int w, int h, const unsigned char rgb[3]);
int render_text(int x, int y, int scale, const char *s, const unsigned char rgb[3]);
void render_hud_end(void);
void render_read(unsigned char *rgb);   /* w*h*3, top row first */
int render_width(void);
int render_height(void);
void sky_at(unsigned long tod, struct sky *s);
/* After the spire is lit: nights grow lighter and the night sky warmer.
 * level 0..1 fades it in with the beam. */
void sky_lit(struct sky *s, float level);
/* The light beam from the lit spire: called after render_world, with its
 * matrices. (x, y, z) is the foot of the beam, rise 0..1 how far it has
 * climbed, t seconds for its slow shimmer. Seen through fog and from beyond
 * the view distance. */
void render_beam(const struct camera *cam, const struct sky *sky, float x, float y, float z,
                 float rise, float t);

#endif
