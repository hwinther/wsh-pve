/*
 * Wafer Deep: greedy chunk mesher.
 * Per face direction and slice, a mask holds the visible faces keyed by block
 * type and sky light; equal neighbours merge into rectangles. Vertex colours
 * carry the face shade and a height gradient that is linear in y, so merged
 * quads look the same as single faces. Integer only.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <stdlib.h>
#include <string.h>

#include "wd.h"

void mesh_init(struct mesh *m)
{
    memset(m, 0, sizeof(*m));
}

void mesh_free(struct mesh *m)
{
    free(m->lit.v);
    free(m->glow.v);
    mesh_init(m);
}

static struct mvert *grow(struct mbuf *b)
{
    if (b->quads == b->cap) {
        int cap = b->cap ? b->cap * 2 : 1024;
        struct mvert *v = (struct mvert *)realloc(b->v, (size_t)cap * 4 * sizeof(*v));

        if (v == NULL)
            return NULL;
        b->v = v;
        b->cap = cap;
    }
    return b->v + 4 * b->quads++;
}

/* face shade per direction: +x -x +y -y +z -z (of 255) */
static const int face_shade[6] = {204, 204, 255, 140, 176, 176};

static void colour(unsigned char out[3], int type, int dir, int lit, int y)
{
    const struct block_info *b = &block_table[type];
    const unsigned char *c = dir == 2 ? b->top : b->side;
    int k, i;

    if (b->flags & BF_EMIT) {
        /* glowing blocks keep their colour; only a little face shade */
        k = 192 + face_shade[dir] / 4;
        for (i = 0; i < 3; i++)
            out[i] = (unsigned char)(c[i] * k / 255);
        return;
    }
    /* face shade x sky light x height gradient (176..255 over the world height) */
    k = face_shade[dir] * (lit ? 255 : 150) / 255;
    k = k * (176 + 79 * y / WORLD_H) / 255;
    for (i = 0; i < 3; i++)
        out[i] = (unsigned char)(c[i] * k / 255);
}

/* sky light: the cell a face looks into is above the highest solid block */
static int sky(const struct world *w, int x, int y, int z)
{
    if (x < 0 || z < 0 || x >= WORLD_X || z >= WORLD_Z)
        return 1;
    return y >= w->height[z][x];
}

int mesh_chunk(const struct world *w, int cx, int cz, int greedy, struct mesh *m)
{
    static unsigned short mask[WORLD_H * CH_X];  /* largest slice: 48 x 16 */
    const int size[3] = {CH_X, WORLD_H, CH_Z};
    int org[3], dir;

    org[0] = cx * CH_X;
    org[1] = 0;
    org[2] = cz * CH_Z;

    m->lit.quads = 0;
    m->glow.quads = 0;
    for (dir = 0; dir < 6; dir++) {
        int d = dir >> 1, sign = (dir & 1) ? -1 : 1;
        int u = (d + 1) % 3, v = (d + 2) % 3;
        int i;

        m->lit.dir_start[dir] = m->lit.quads;
        m->glow.dir_start[dir] = m->glow.quads;

        for (i = 0; i < size[d]; i++) {
            int a, b, p[3];

            /* the visible faces of this slice */
            for (b = 0; b < size[v]; b++)
                for (a = 0; a < size[u]; a++) {
                    int t, n;

                    p[d] = org[d] + i;
                    p[u] = org[u] + a;
                    p[v] = org[v] + b;
                    t = world_get(w, p[0], p[1], p[2]);
                    mask[b * size[u] + a] = 0;
                    if (!block_solid(t))
                        continue;
                    p[d] += sign;
                    n = world_get(w, p[0], p[1], p[2]);
                    if (block_solid(n))
                        continue;
                    mask[b * size[u] + a] =
                        (unsigned short)(t | (sky(w, p[0], p[1], p[2]) << 8));
                }

            /* merge into rectangles */
            for (b = 0; b < size[v]; b++)
                for (a = 0; a < size[u];) {
                    unsigned short key = mask[b * size[u] + a];
                    int wd, ht, k, ok, type, lit, q[3], du[3] = {0, 0, 0}, dv[3] = {0, 0, 0};
                    struct mvert *out, *vx;
                    int c, tint;

                    if (!key) {
                        a++;
                        continue;
                    }
                    wd = 1;
                    if (greedy)
                        while (a + wd < size[u] && mask[b * size[u] + a + wd] == key)
                            wd++;
                    ht = 1;
                    if (greedy)
                        for (ok = 1; ok && b + ht < size[v]; ht += ok)
                            for (k = 0; k < wd; k++)
                                if (mask[(b + ht) * size[u] + a + k] != key) {
                                    ok = 0;
                                    break;
                                }
                    for (k = 0; k < ht; k++)
                        memset(mask + (b + k) * size[u] + a, 0, wd * sizeof(mask[0]));

                    type = key & 0xff;
                    lit = key >> 8;
                    out = grow((block_table[type].flags & BF_EMIT) ? &m->glow : &m->lit);
                    if (out == NULL)
                        return -1;
                    q[d] = org[d] + i + (sign > 0 ? 1 : 0);
                    q[u] = org[u] + a;
                    q[v] = org[v] + b;
                    du[u] = wd;
                    dv[v] = ht;
                    /* a small per-rectangle tint: merged faces read as patchwork slabs */
                    tint = 230 + (int)(wd_hash3(q[0], q[1] * 8 + dir, q[2], 0x51ab) % 26);
                    if (block_table[type].flags & BF_EMIT)
                        tint = 255;
                    /* counter-clockwise seen from outside: e_u x e_v = e_d */
                    for (c = 0; c < 4; c++) {
                        int corner = sign > 0 ? c : (4 - c) & 3;
                        int fu = corner == 1 || corner == 2, fv = corner >= 2;

                        vx = out + c;
                        vx->x = (short)(q[0] + fu * du[0] + fv * dv[0]);
                        vx->y = (short)(q[1] + fu * du[1] + fv * dv[1]);
                        vx->z = (short)(q[2] + fu * du[2] + fv * dv[2]);
                        colour(vx->rgb, type, dir, lit, vx->y);
                        vx->rgb[0] = (unsigned char)(vx->rgb[0] * tint / 255);
                        vx->rgb[1] = (unsigned char)(vx->rgb[1] * tint / 255);
                        vx->rgb[2] = (unsigned char)(vx->rgb[2] * tint / 255);
                        vx->pad = 0;
                    }
                    a += wd;
                }
        }
    }
    m->lit.dir_start[6] = m->lit.quads;
    m->glow.dir_start[6] = m->glow.quads;
    return 0;
}
