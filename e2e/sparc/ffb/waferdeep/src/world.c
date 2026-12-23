/*
 * Wafer Deep: block table, integer noise and world generation.
 * Everything here uses integer arithmetic only, so a seed gives the same world
 * on x86-64, SPARC and anything else (tests compare a golden hash).
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <stdlib.h>
#include <string.h>

#include "wd.h"

/* The palette: muted strata under a dusk sky, with warm glowing crystal. */
const struct block_info block_table[B_COUNT] = {
    {"air",        {0, 0, 0},       {0, 0, 0},       0},
    {"basalt",     {0x2a, 0x2d, 0x3a}, {0x2a, 0x2d, 0x3a}, BF_SOLID | BF_FIXED},
    {"slate",      {0x6a, 0x72, 0x88}, {0x5b, 0x63, 0x78}, BF_SOLID},
    {"ochre",      {0xc0, 0x7c, 0x44}, {0xb0, 0x6e, 0x3c}, BF_SOLID},
    {"loam",       {0x6a, 0x4b, 0x38}, {0x5c, 0x40, 0x30}, BF_SOLID},
    {"turf",       {0x84, 0xa2, 0x40}, {0x62, 0x6a, 0x3a}, BF_SOLID},
    {"silt",       {0xd8, 0xc8, 0xa0}, {0xc8, 0xb6, 0x8e}, BF_SOLID},
    {"verdite",    {0x40, 0xb0, 0xa0}, {0x38, 0xa0, 0x92}, BF_SOLID},
    {"quartz",     {0xe8, 0xd8, 0xf4}, {0xd4, 0xc0, 0xe6}, BF_SOLID | BF_EMIT},
    {"lumen",      {0xff, 0xcc, 0x48}, {0xf0, 0xb0, 0x30}, BF_SOLID | BF_EMIT},
    {"stalk",      {0x80, 0x5a, 0x80}, {0x6e, 0x4a, 0x6e}, BF_SOLID},
    {"frond",      {0x52, 0xc8, 0xcc}, {0x44, 0xac, 0xb4}, BF_SOLID},
    {"brick",      {0xb4, 0x60, 0x48}, {0xa8, 0x55, 0x3f}, BF_SOLID},
    {"socket",     {0x3a, 0x3e, 0x48}, {0x30, 0x34, 0x3c}, BF_SOLID | BF_FIXED},
    {"socket-lit", {0xff, 0xf0, 0xa0}, {0xf8, 0xd8, 0x80}, BF_SOLID | BF_FIXED | BF_EMIT},
    {"wafer",      {0x9a, 0xa2, 0xae}, {0x8c, 0x95, 0xa0}, BF_SOLID},
};

/* ---- integer noise ------------------------------------------------------- */

static unsigned long mix32(unsigned long h)
{
    h &= 0xffffffffUL;
    h ^= h >> 16;
    h = (h * 0x7feb352dUL) & 0xffffffffUL;
    h ^= h >> 15;
    h = (h * 0x846ca68bUL) & 0xffffffffUL;
    h ^= h >> 16;
    return h;
}

unsigned long wd_hash3(long x, long y, long z, unsigned long seed)
{
    unsigned long h = mix32(seed ^ 0x9e3779b9UL);
    h = mix32(h ^ ((unsigned long)x & 0xffffffffUL));
    h = mix32(h ^ (((unsigned long)y * 0x85ebca6bUL) & 0xffffffffUL));
    h = mix32(h ^ (((unsigned long)z * 0xc2b2ae35UL) & 0xffffffffUL));
    return h;
}

/* smoothstep on an 8-bit fraction, result 0..256 */
static int smooth8(int t)
{
    return (int)(((long)t * t * (768 - 2 * t)) >> 16);
}

static int lerp16(int a, int b, int s)
{
    return a + (int)(((long)(b - a) * s) >> 8);
}

static int lattice2(long x, long z, unsigned long seed)
{
    return (int)(wd_hash3(x, 0x5a5a, z, seed) & 0xffff);
}

int wd_noise2(long x, long z, int shift, unsigned long seed)
{
    long cx = x >> shift, cz = z >> shift;
    int fx = (int)((x & ((1L << shift) - 1)) << (8 - shift));
    int fz = (int)((z & ((1L << shift) - 1)) << (8 - shift));
    int sx = smooth8(fx), sz = smooth8(fz);
    int a = lerp16(lattice2(cx, cz, seed), lattice2(cx + 1, cz, seed), sx);
    int b = lerp16(lattice2(cx, cz + 1, seed), lattice2(cx + 1, cz + 1, seed), sx);
    return lerp16(a, b, sz);
}

int wd_noise3(long x, long y, long z, int shift, unsigned long seed)
{
    long cx = x >> shift, cy = y >> shift, cz = z >> shift;
    long m = (1L << shift) - 1;
    int sx = smooth8((int)((x & m) << (8 - shift)));
    int sy = smooth8((int)((y & m) << (8 - shift)));
    int sz = smooth8((int)((z & m) << (8 - shift)));
    int c[2][2];
    int j, k;

    for (j = 0; j < 2; j++)
        for (k = 0; k < 2; k++)
            c[j][k] = lerp16((int)(wd_hash3(cx, cy + j, cz + k, seed) & 0xffff),
                             (int)(wd_hash3(cx + 1, cy + j, cz + k, seed) & 0xffff), sx);
    return lerp16(lerp16(c[0][0], c[1][0], sy), lerp16(c[0][1], c[1][1], sy), sz);
}

/* ---- storage ------------------------------------------------------------- */

int world_alloc(struct world *w)
{
    memset(w, 0, sizeof(*w));
    w->blocks = (unsigned char *)calloc((size_t)WORLD_VOL, 1);
    return w->blocks ? 0 : -1;
}

void world_free(struct world *w)
{
    free(w->blocks);
    w->blocks = NULL;
}

void world_clear(struct world *w)
{
    memset(w->blocks, 0, (size_t)WORLD_VOL);
    memset(w->height, 0, sizeof(w->height));
    world_mark_all_dirty(w);
}

int world_get(const struct world *w, int x, int y, int z)
{
    if (y < 0)
        return B_BASALT;
    if (y >= WORLD_H || x < 0 || z < 0 || x >= WORLD_X || z >= WORLD_Z)
        return B_AIR;
    return w->blocks[world_index(x, y, z)];
}

static void column_height(struct world *w, int x, int z)
{
    int y;

    for (y = WORLD_H - 1; y >= 0; y--)
        if (block_solid(w->blocks[world_index(x, y, z)]))
            break;
    w->height[z][x] = (unsigned char)(y + 1);
}

void world_recompute_heights(struct world *w)
{
    int x, z;

    for (z = 0; z < WORLD_Z; z++)
        for (x = 0; x < WORLD_X; x++)
            column_height(w, x, z);
}

void world_mark_all_dirty(struct world *w)
{
    memset(w->dirty, 1, sizeof(w->dirty));
}

static void mark(struct world *w, int x, int z)
{
    if (x >= 0 && z >= 0 && x < WORLD_X && z < WORLD_Z)
        w->dirty[(z / CH_Z) * WORLD_CX + x / CH_X] = 1;
}

void world_set(struct world *w, int x, int y, int z, int type)
{
    if (y < 0 || y >= WORLD_H || x < 0 || z < 0 || x >= WORLD_X || z >= WORLD_Z)
        return;
    w->blocks[world_index(x, y, z)] = (unsigned char)type;
    column_height(w, x, z);
    /* neighbours' faces and the sky light of faces looking into this column */
    mark(w, x, z);
    mark(w, x - 1, z);
    mark(w, x + 1, z);
    mark(w, x, z - 1);
    mark(w, x, z + 1);
}

unsigned long world_hash(const struct world *w)
{
    unsigned long h = 2166136261UL;
    long i;

    for (i = 0; i < WORLD_VOL; i++) {
        h ^= w->blocks[i];
        h = (h * 16777619UL) & 0xffffffffUL;
    }
    return h;
}

int world_count(const struct world *w, int type)
{
    long i;
    int n = 0;

    for (i = 0; i < WORLD_VOL; i++)
        n += w->blocks[i] == type;
    return n;
}

int world_sockets_lit(const struct world *w)
{
    return world_count(w, B_SOCKET_LIT);
}

/* ---- generation ---------------------------------------------------------- */

static int terrain_height(long x, long z, unsigned long seed)
{
    long n = (long)wd_noise2(x, z, 5, seed) * 16 + (long)wd_noise2(x, z, 4, seed + 1) * 7 +
             (long)wd_noise2(x, z, 3, seed + 2) * 3;
    return 13 + (int)(n / 65536 / 1);   /* 13..38 */
}

static void put(struct world *w, int x, int y, int z, int t)
{
    if (y >= 0 && y < WORLD_H && x >= 0 && z >= 0 && x < WORLD_X && z < WORLD_Z)
        w->blocks[world_index(x, y, z)] = (unsigned char)t;
}

static int air_next_to(const struct world *w, int x, int y, int z)
{
    return world_get(w, x + 1, y, z) == B_AIR || world_get(w, x - 1, y, z) == B_AIR ||
           world_get(w, x, y + 1, z) == B_AIR || world_get(w, x, y - 1, z) == B_AIR ||
           world_get(w, x, y, z + 1) == B_AIR || world_get(w, x, y, z - 1) == B_AIR;
}

static void grow_stalk(struct world *w, int x, int y, int z, unsigned long r)
{
    int tall = 3 + (int)(r % 3), i, dx, dz;

    for (i = 0; i < tall; i++)
        put(w, x, y + i, z, B_STALK);
    for (dz = -1; dz <= 1; dz++)
        for (dx = -1; dx <= 1; dx++)
            put(w, x + dx, y + tall, z + dz, B_FROND);
    put(w, x, y + tall + 1, z, B_FROND);
}

static void build_spire(struct world *w)
{
    static const int ring[8][2] = {
        {-2, -2}, {0, -2}, {2, -2}, {2, 0}, {2, 2}, {0, 2}, {-2, 2}, {-2, 0}
    };
    int cx = WORLD_X / 2, cz = WORLD_Z / 2, top = 0, x, y, z, i;

    for (z = cz - 3; z <= cz + 3; z++)
        for (x = cx - 3; x <= cx + 3; x++)
            if (w->height[z][x] > top)
                top = w->height[z][x];
    if (top > WORLD_H - 10)
        top = WORLD_H - 10;
    /* a 7x7 wafer platform on a brick plinth down to the ground */
    for (z = cz - 3; z <= cz + 3; z++)
        for (x = cx - 3; x <= cx + 3; x++) {
            for (y = 1; y < top; y++)
                if (w->blocks[world_index(x, y, z)] == B_AIR)
                    put(w, x, y, z, B_BRICK);
            put(w, x, top, z, B_WAFER);
            for (y = top + 1; y < WORLD_H; y++)
                put(w, x, y, z, B_AIR);
        }
    for (i = 0; i < 8; i++)
        put(w, cx + ring[i][0], top + 1, cz + ring[i][1], B_SOCKET);
    for (y = top + 1; y <= top + 4; y++)
        put(w, cx, y, cz, B_WAFER);
    w->spawn_x = cx;
    w->spawn_y = top + 1;
    w->spawn_z = cz;
}

void world_generate(struct world *w, unsigned long seed)
{
    int x, y, z, h, lumen = 0;
    unsigned long r;

    seed &= 0xffffffffUL;
    w->seed = seed;
    memset(w->blocks, 0, (size_t)WORLD_VOL);

    /* strata: basalt floor, slate with ochre bands, soil or silt on top */
    for (z = 0; z < WORLD_Z; z++)
        for (x = 0; x < WORLD_X; x++) {
            int band = wd_noise2(x, z, 5, seed + 7) * 5 / 65536;

            int slope, top, soil;

            h = terrain_height(x, z, seed);
            /* steep ground shows bare clay, the high tops bare slate, low basins silt */
            slope = abs(terrain_height(x + 1, z, seed) - terrain_height(x - 1, z, seed)) +
                    abs(terrain_height(x, z + 1, seed) - terrain_height(x, z - 1, seed));
            if (h >= 33) {
                top = B_SLATE;
                soil = B_SLATE;
            } else if (slope >= 3) {
                top = B_OCHRE;
                soil = B_OCHRE;
            } else if (h < 19) {
                top = B_SILT;
                soil = B_SILT;
            } else {
                top = B_TURF;
                soil = B_LOAM;
            }
            for (y = 0; y < h; y++) {
                int t;

                if (y == 0)
                    t = B_BASALT;
                else if (y >= h - 1)
                    t = top;
                else if (y >= h - 4)
                    t = soil;
                else if ((y + band) % 9 == 0 || (y + band) % 9 == 1)
                    t = B_OCHRE;
                else
                    t = B_SLATE;
                w->blocks[world_index(x, y, z)] = (unsigned char)t;
            }
        }

    /* caves: a band of 3D noise makes winding tunnels */
    for (y = 2; y < WORLD_H - 2; y++)
        for (z = 0; z < WORLD_Z; z++)
            for (x = 0; x < WORLD_X; x++) {
                long c;

                if (y >= terrain_height(x, z, seed) - 3)
                    continue;
                c = wd_noise3(x, y * 2, z, 5, seed + 11) + wd_noise3(x, y, z, 4, seed + 12) / 2;
                if (c > 46000 && c < 52000)
                    w->blocks[world_index(x, y, z)] = B_AIR;
            }

    /* minerals: verdite veins, quartz on cave walls, rare lumen deep down */
    for (y = 1; y < WORLD_H; y++)
        for (z = 0; z < WORLD_Z; z++)
            for (x = 0; x < WORLD_X; x++) {
                long i = world_index(x, y, z);

                if (w->blocks[i] != B_SLATE)
                    continue;
                r = wd_hash3(x, y, z, seed + 21);
                if (r % 1000 < 12) {
                    w->blocks[i] = B_VERDITE;
                } else if (air_next_to(w, x, y, z)) {
                    if (y < 14 && r % 1000 >= 996) {
                        w->blocks[i] = B_LUMEN;
                        lumen++;
                    } else if (r % 1000 >= 950) {
                        w->blocks[i] = B_QUARTZ;
                    }
                }
            }

    /* the game needs eight shards: bury more under the surface if caves had too few */
    for (r = 0; lumen < 12 && r < 4096; r++) {
        unsigned long p = wd_hash3((long)r, 77, 0, seed + 31);

        x = (int)(p % WORLD_X);
        z = (int)((p >> 8) % WORLD_Z);
        h = terrain_height(x, z, seed);
        y = 2 + (int)((p >> 16) % 6);
        if (y < h - 5 && w->blocks[world_index(x, y, z)] != B_LUMEN) {
            w->blocks[world_index(x, y, z)] = B_LUMEN;
            lumen++;
        }
    }

    world_recompute_heights(w);

    /* stalk groves on turf, away from the spire and the world edge */
    for (z = 3; z < WORLD_Z - 3; z++)
        for (x = 3; x < WORLD_X - 3; x++) {
            int dx = x - WORLD_X / 2, dz = z - WORLD_Z / 2;

            h = w->height[z][x];
            if (h < 1 || h > WORLD_H - 9 || dx * dx + dz * dz < 18 * 18)
                continue;
            if (w->blocks[world_index(x, h - 1, z)] != B_TURF)
                continue;
            r = wd_hash3(x, 99, z, seed + 41);
            if ((long)(r % 1000) < 9 + (wd_noise2(x, z, 5, seed + 42) >> 12))
                grow_stalk(w, x, h, z, r >> 12);
        }

    world_recompute_heights(w);
    build_spire(w);
    world_recompute_heights(w);
    world_mark_all_dirty(w);
}
