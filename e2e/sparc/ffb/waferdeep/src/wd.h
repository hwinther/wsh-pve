/*
 * Wafer Deep: a small voxel sandbox engine for old OpenGL 1.1 hardware.
 * Shared definitions: world size, block ids, the engine modules' interfaces.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#ifndef WD_H
#define WD_H

#include <stddef.h>

/* ---- world geometry ------------------------------------------------------ */

#define CH_X 16                 /* chunk width (x) */
#define CH_Z 16                 /* chunk depth (z) */
#define WORLD_H 48              /* world and chunk height (y) */
#define WORLD_CX 8              /* chunks along x */
#define WORLD_CZ 8              /* chunks along z */
#define WORLD_X (CH_X * WORLD_CX)
#define WORLD_Z (CH_Z * WORLD_CZ)
#define WORLD_VOL ((long)WORLD_X * WORLD_Z * WORLD_H)
#define NCHUNKS (WORLD_CX * WORLD_CZ)

/* ---- blocks -------------------------------------------------------------- */

enum {
    B_AIR, B_BASALT, B_SLATE, B_OCHRE, B_LOAM, B_TURF, B_SILT, B_VERDITE,
    B_QUARTZ, B_LUMEN, B_STALK, B_FROND, B_BRICK, B_SOCKET, B_SOCKET_LIT,
    B_WAFER, B_COUNT
};

enum {
    BF_SOLID = 1,       /* collides and hides neighbour faces */
    BF_EMIT = 2,        /* drawn unlit (glows at night) */
    BF_FIXED = 4        /* cannot be dug */
};

struct block_info {
    const char *name;
    unsigned char top[3];   /* +y face colour */
    unsigned char side[3];  /* the other faces */
    unsigned char flags;
};

extern const struct block_info block_table[B_COUNT];

#define block_solid(t) (block_table[(t)].flags & BF_SOLID)

/* ---- world --------------------------------------------------------------- */

struct world {
    unsigned char *blocks;          /* WORLD_VOL bytes, index world_index() */
    unsigned char height[WORLD_Z][WORLD_X]; /* highest solid y + 1 (0 = none) */
    unsigned long seed;
    unsigned char dirty[NCHUNKS];   /* chunk needs a new mesh */
    int spawn_x, spawn_y, spawn_z;  /* spire centre, top of its platform */
};

/* y-major layout: each horizontal layer is contiguous */
#define world_index(x, y, z) (((long)(y) * WORLD_Z + (z)) * WORLD_X + (x))

int world_alloc(struct world *w);
void world_free(struct world *w);
void world_generate(struct world *w, unsigned long seed);
/* Outside the world: below y 0 is solid basalt, everything else air. */
int world_get(const struct world *w, int x, int y, int z);
/* Sets a block, updates the column height and marks the touched chunks dirty. */
void world_set(struct world *w, int x, int y, int z, int type);
void world_recompute_heights(struct world *w);
void world_mark_all_dirty(struct world *w);
unsigned long world_hash(const struct world *w);   /* FNV-1a over the blocks */
int world_count(const struct world *w, int type);
int world_sockets_lit(const struct world *w);
void world_clear(struct world *w);                 /* all air, heights 0 */

/* integer noise, identical on every host (no floating point) */
unsigned long wd_hash3(long x, long y, long z, unsigned long seed);
int wd_noise2(long x, long z, int shift, unsigned long seed);          /* 0..65535 */
int wd_noise3(long x, long y, long z, int shift, unsigned long seed);  /* 0..65535 */

/* ---- mesher -------------------------------------------------------------- */

struct mvert {
    short x, y, z;
    unsigned char rgb[3];
    unsigned char pad;
};

struct mbuf {
    struct mvert *v;    /* four vertices a quad, counter-clockwise from outside */
    int quads;
    int cap;            /* in quads */
    int dir_start[7];   /* quads of face direction d (+x -x +y -y +z -z): [d], [d+1]) */
};

struct mesh {
    struct mbuf lit;    /* faces shaded by the day/night ambient */
    struct mbuf glow;   /* faces of emitting blocks, drawn without lighting */
};

void mesh_init(struct mesh *m);
void mesh_free(struct mesh *m);
/* Greedy mesh of chunk (cx, cz); greedy = 0 gives one quad per face. Returns 0, or -1 on OOM. */
int mesh_chunk(const struct world *w, int cx, int cz, int greedy, struct mesh *m);

/* ---- ray picking (DDA) --------------------------------------------------- */

struct ray_hit {
    int hit;
    int x, y, z;        /* the solid block */
    int nx, ny, nz;     /* face normal: the free cell is (x+nx, y+ny, z+nz) */
    float dist;
};

void ray_cast(const struct world *w, const float origin[3], const float dir[3],
              float max_dist, struct ray_hit *hit);

/* ---- player -------------------------------------------------------------- */

struct player {
    float x, y, z;      /* feet centre */
    float vx, vy, vz;
    float yaw, pitch;   /* radians; yaw 0 looks along -z */
    int on_ground, fly;
    float step_dist;    /* distance walked since the last step sound */
};

#define PLAYER_HALF 0.3f
#define PLAYER_TALL 1.7f
#define PLAYER_EYE 1.55f

void player_spawn(struct player *p, const struct world *w);
/* fwd, side: -1..1 wish; jump, down: buttons. Returns 1 when a step sound is due. */
int player_update(struct player *p, const struct world *w, float dt,
                  float fwd, float side, int jump, int down);
int player_overlaps(const struct player *p, int bx, int by, int bz);
void player_look_dir(const struct player *p, float dir[3]);

/* ---- save files (big-endian, own format) --------------------------------- */

struct game_state {
    struct world *world;
    struct player player;
    unsigned long tod;              /* time of day, 0..65535 */
    unsigned short inv[B_COUNT];    /* inventory counts */
    int selected;                   /* hotbar slot */
};

void put16(unsigned char *p, unsigned int v);
void put32(unsigned char *p, unsigned long v);
unsigned int get16(const unsigned char *p);
unsigned long get32(const unsigned char *p);
unsigned long wd_crc32(unsigned long crc, const unsigned char *p, size_t n);

/* Serialises into a malloc'd buffer; returns its size, 0 on error. */
size_t save_encode(const struct game_state *g, unsigned char **out);
/* 0 ok; -1 bad magic/version/size, -2 bad CRC, -3 bad data */
int save_decode(struct game_state *g, const unsigned char *buf, size_t n);
int save_file(const struct game_state *g, const char *path);
int load_file(struct game_state *g, const char *path);

/* ---- sound effects (mono 16-bit) ----------------------------------------- */

enum { SFX_DIG, SFX_PLACE, SFX_STEP, SFX_SOCKET, SFX_COUNT };

void sfx_init(int rate);
void sfx_play(int id, int variant);
void sfx_mix(short *pcm, int n);    /* n samples; silence when nothing plays */

/* ---- PNG writer (stored deflate, no zlib) -------------------------------- */

/* rgb: w*h*3 bytes, top row first. 0 ok. */
int png_write(const char *path, const unsigned char *rgb, int w, int h);

#endif
