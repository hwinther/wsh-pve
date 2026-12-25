/*
 * Wafer Deep: save files. Big-endian fields written byte by byte, so files
 * move between SPARC and x86 hosts; no struct is ever written whole.
 *
 *   "WDSV" u16 version u16 sx u16 sy u16 sz u32 seed u32 tod
 *   s32 x y z (1/256 block) s32 yaw pitch (1/10000 rad) u8 fly u8 selected
 *   u16 inv[16]
 *   version 2 only: u8 won u8 deepest u32 play_ms won_ms ticks won_ticks dug placed
 *   u32 runs, runs x (u8 type, u16 length) in column order
 *   (z, x, then y upwards), u32 CRC-32 of all preceding bytes
 *
 * The runs hold the difference from the world the seed generates: type 0xff
 * means "as generated", so an untouched world is a few hundred bytes and
 * each edit costs about six. A new generator needs a new version number.
 * Version 1 files (before the ending) still load: not won, statistics zero.
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "wd.h"

#define SAVE_VERSION 2
#define SAME 0xff
#define STATS_AT (4 + 2 * 4 + 4 * 2 + 4 * 5 + 2 + 2 * B_COUNT)   /* 74 */
#define STATS_SIZE (2 + 4 * 6)
#define HEADER_V1 (STATS_AT + 4)
#define HEADER_SIZE (STATS_AT + STATS_SIZE + 4)

void put16(unsigned char *p, unsigned int v)
{
    p[0] = (unsigned char)(v >> 8);
    p[1] = (unsigned char)v;
}

void put32(unsigned char *p, unsigned long v)
{
    p[0] = (unsigned char)(v >> 24);
    p[1] = (unsigned char)(v >> 16);
    p[2] = (unsigned char)(v >> 8);
    p[3] = (unsigned char)v;
}

unsigned int get16(const unsigned char *p)
{
    return ((unsigned int)p[0] << 8) | p[1];
}

unsigned long get32(const unsigned char *p)
{
    return ((unsigned long)p[0] << 24) | ((unsigned long)p[1] << 16) |
           ((unsigned long)p[2] << 8) | p[3];
}

static long sget32(const unsigned char *p)
{
    unsigned long v = get32(p);

    return v & 0x80000000UL ? -(long)(0xffffffffUL - v) - 1 : (long)v;
}

static void sput32(unsigned char *p, long v)
{
    put32(p, (unsigned long)v & 0xffffffffUL);
}

unsigned long wd_crc32(unsigned long crc, const unsigned char *p, size_t n)
{
    static unsigned long table[256];
    static int ready;
    size_t i;

    if (!ready) {
        unsigned long c;
        int k, j;

        for (k = 0; k < 256; k++) {
            c = (unsigned long)k;
            for (j = 0; j < 8; j++)
                c = c & 1 ? 0xedb88320UL ^ (c >> 1) : c >> 1;
            table[k] = c;
        }
        ready = 1;
    }
    crc = ~crc & 0xffffffffUL;
    for (i = 0; i < n; i++)
        crc = table[(crc ^ p[i]) & 0xff] ^ (crc >> 8);
    return ~crc & 0xffffffffUL;
}

static long fix(float v, float scale)
{
    float s = v * scale;

    return (long)(s < 0.0f ? s - 0.5f : s + 0.5f);
}

/* the world as the seed made it */
static struct world *generated(unsigned long seed)
{
    struct world *r = (struct world *)malloc(sizeof(*r));

    if (r == NULL)
        return NULL;
    if (world_alloc(r) != 0) {
        free(r);
        return NULL;
    }
    world_generate(r, seed);
    return r;
}

static void release(struct world *r)
{
    world_free(r);
    free(r);
}

size_t save_encode(const struct game_state *g, unsigned char **out)
{
    const struct world *w = g->world;
    unsigned char *buf, *p;
    unsigned long runs = 0;
    int x, y, z, i, cur = -1;
    unsigned int len = 0;
    /* worst case one run per block */
    size_t cap = HEADER_SIZE + (size_t)WORLD_VOL * 3 + 4;
    struct world *ref = generated(w->seed);

    if (ref == NULL)
        return 0;
    buf = (unsigned char *)malloc(cap);
    if (buf == NULL) {
        release(ref);
        return 0;
    }
    p = buf;
    memcpy(p, "WDSV", 4);
    put16(p + 4, SAVE_VERSION);
    put16(p + 6, WORLD_X);
    put16(p + 8, WORLD_H);
    put16(p + 10, WORLD_Z);
    put32(p + 12, w->seed);
    put32(p + 16, g->tod & 0xffff);
    sput32(p + 20, fix(g->player.x, 256.0f));
    sput32(p + 24, fix(g->player.y, 256.0f));
    sput32(p + 28, fix(g->player.z, 256.0f));
    sput32(p + 32, fix(g->player.yaw, 10000.0f));
    sput32(p + 36, fix(g->player.pitch, 10000.0f));
    p[40] = (unsigned char)g->player.fly;
    p[41] = (unsigned char)g->selected;
    for (i = 0; i < B_COUNT; i++)
        put16(p + 42 + 2 * i, g->inv[i]);
    p[STATS_AT] = (unsigned char)(g->stats.won != 0);
    p[STATS_AT + 1] = (unsigned char)(g->stats.deepest < 0 ? 0 : g->stats.deepest > WORLD_H
                                      ? WORLD_H : g->stats.deepest);
    put32(p + STATS_AT + 2, g->stats.play_ms);
    put32(p + STATS_AT + 6, g->stats.won_ms);
    put32(p + STATS_AT + 10, g->stats.ticks);
    put32(p + STATS_AT + 14, g->stats.won_ticks);
    put32(p + STATS_AT + 18, g->stats.dug);
    put32(p + STATS_AT + 22, g->stats.placed);
    p += HEADER_SIZE;   /* run count filled in below */

    for (z = 0; z < WORLD_Z; z++)
        for (x = 0; x < WORLD_X; x++)
            for (y = 0; y < WORLD_H; y++) {
                long k = world_index(x, y, z);
                int t = w->blocks[k] == ref->blocks[k] ? SAME : w->blocks[k];

                if (t == cur && len < 65535) {
                    len++;
                    continue;
                }
                if (cur >= 0) {
                    p[0] = (unsigned char)cur;
                    put16(p + 1, len);
                    p += 3;
                    runs++;
                }
                cur = t;
                len = 1;
            }
    p[0] = (unsigned char)cur;
    put16(p + 1, len);
    p += 3;
    runs++;
    put32(buf + HEADER_SIZE - 4, runs);
    put32(p, wd_crc32(0, buf, (size_t)(p - buf)));
    p += 4;
    release(ref);
    *out = buf;
    return (size_t)(p - buf);
}

int save_decode(struct game_state *g, const unsigned char *buf, size_t n)
{
    struct world *w = g->world;
    unsigned long runs, r;
    const unsigned char *p;
    unsigned char *tmp;
    struct world *ref;
    long pos = 0;
    int i, version;
    size_t hs;

    if (n < HEADER_V1 + 4 || memcmp(buf, "WDSV", 4) != 0)
        return -1;
    version = (int)get16(buf + 4);
    hs = version == 1 ? HEADER_V1 : HEADER_SIZE;
    if ((version != 1 && version != SAVE_VERSION) || n < hs + 4 || get16(buf + 6) != WORLD_X ||
        get16(buf + 8) != WORLD_H || get16(buf + 10) != WORLD_Z)
        return -1;
    if (wd_crc32(0, buf, n - 4) != get32(buf + n - 4))
        return -2;
    runs = get32(buf + hs - 4);
    if (hs + runs * 3 + 4 != n || (version > 1 && buf[STATS_AT + 1] > WORLD_H))
        return -3;
    /* decode into a fresh copy of the generated world, so a bad file
     * leaves the current world alone */
    ref = generated(get32(buf + 12));
    if (ref == NULL)
        return -3;
    tmp = ref->blocks;
    p = buf + hs;
    for (r = 0; r < runs; r++, p += 3) {
        unsigned int len = get16(p + 1);

        if ((p[0] >= B_COUNT && p[0] != SAME) || pos + (long)len > WORLD_VOL) {
            release(ref);
            return -3;
        }
        while (len--) {
            int y = (int)(pos % WORLD_H), col = (int)(pos / WORLD_H);

            if (p[0] != SAME)
                tmp[world_index(col % WORLD_X, y, col / WORLD_X)] = p[0];
            pos++;
        }
    }
    if (pos != WORLD_VOL) {
        release(ref);
        return -3;
    }
    memcpy(w->blocks, tmp, (size_t)WORLD_VOL);
    release(ref);
    w->seed = get32(buf + 12);
    g->tod = get32(buf + 16) & 0xffff;
    memset(&g->player, 0, sizeof(g->player));
    g->player.x = (float)sget32(buf + 20) / 256.0f;
    g->player.y = (float)sget32(buf + 24) / 256.0f;
    g->player.z = (float)sget32(buf + 28) / 256.0f;
    g->player.yaw = (float)sget32(buf + 32) / 10000.0f;
    g->player.pitch = (float)sget32(buf + 36) / 10000.0f;
    g->player.fly = buf[40] != 0;
    g->selected = buf[41];
    for (i = 0; i < B_COUNT; i++)
        g->inv[i] = (unsigned short)get16(buf + 42 + 2 * i);
    stats_reset(&g->stats);
    if (version > 1) {
        g->stats.won = buf[STATS_AT] != 0;
        g->stats.deepest = buf[STATS_AT + 1];
        g->stats.play_ms = get32(buf + STATS_AT + 2);
        g->stats.won_ms = get32(buf + STATS_AT + 6);
        g->stats.ticks = get32(buf + STATS_AT + 10);
        g->stats.won_ticks = get32(buf + STATS_AT + 14);
        g->stats.dug = get32(buf + STATS_AT + 18);
        g->stats.placed = get32(buf + STATS_AT + 22);
    }
    /* the spire position follows from the world: the socket ring's centre */
    w->spawn_x = WORLD_X / 2;
    w->spawn_z = WORLD_Z / 2;
    for (i = WORLD_H - 1; i > 0; i--)
        if (w->blocks[world_index(WORLD_X / 2, i, WORLD_Z / 2)] == B_WAFER)
            break;
    w->spawn_y = i - 3;
    world_recompute_heights(w);
    world_mark_all_dirty(w);
    return 0;
}

int save_file(const struct game_state *g, const char *path)
{
    unsigned char *buf;
    size_t n = save_encode(g, &buf);
    FILE *f;
    int ok;

    if (n == 0)
        return -1;
    f = fopen(path, "wb");
    if (f == NULL) {
        free(buf);
        return -1;
    }
    ok = fwrite(buf, 1, n, f) == n;
    ok = (fclose(f) == 0) && ok;
    free(buf);
    return ok ? 0 : -1;
}

int load_file(struct game_state *g, const char *path)
{
    FILE *f = fopen(path, "rb");
    unsigned char *buf;
    long n;
    int r;

    if (f == NULL)
        return -1;
    if (fseek(f, 0, SEEK_END) != 0 || (n = ftell(f)) <= 0 || fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return -1;
    }
    buf = (unsigned char *)malloc((size_t)n);
    if (buf == NULL || fread(buf, 1, (size_t)n, f) != (size_t)n) {
        free(buf);
        fclose(f);
        return -1;
    }
    fclose(f);
    r = save_decode(g, buf, (size_t)n);
    free(buf);
    return r;
}
