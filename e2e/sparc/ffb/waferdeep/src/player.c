/*
 * Wafer Deep: ray picking (grid DDA) and player movement with box collision.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <math.h>
#include <string.h>

#include "wd.h"

/* ---- DDA ray cast -------------------------------------------------------- */

void ray_cast(const struct world *w, const float origin[3], const float dir[3],
              float max_dist, struct ray_hit *hit)
{
    int cell[3], step[3], last = -1, i;
    float tmax[3], tdelta[3], t = 0.0f;

    memset(hit, 0, sizeof(*hit));
    for (i = 0; i < 3; i++) {
        cell[i] = (int)floor(origin[i]);
        if (dir[i] > 0.0f) {
            step[i] = 1;
            tdelta[i] = 1.0f / dir[i];
            tmax[i] = ((float)cell[i] + 1.0f - origin[i]) * tdelta[i];
        } else if (dir[i] < 0.0f) {
            step[i] = -1;
            tdelta[i] = -1.0f / dir[i];
            tmax[i] = (origin[i] - (float)cell[i]) * tdelta[i];
        } else {
            step[i] = 0;
            tdelta[i] = 1e30f;
            tmax[i] = 1e30f;
        }
    }
    for (;;) {
        if (block_solid(world_get(w, cell[0], cell[1], cell[2])) && cell[1] >= 0) {
            hit->hit = 1;
            hit->x = cell[0];
            hit->y = cell[1];
            hit->z = cell[2];
            if (last >= 0) {
                int *n = last == 0 ? &hit->nx : last == 1 ? &hit->ny : &hit->nz;
                *n = -step[last];
            }
            hit->dist = t;
            return;
        }
        last = tmax[0] < tmax[1] ? (tmax[0] < tmax[2] ? 0 : 2) : (tmax[1] < tmax[2] ? 1 : 2);
        t = tmax[last];
        if (t > max_dist)
            return;
        cell[last] += step[last];
        tmax[last] += tdelta[last];
    }
}

/* ---- player -------------------------------------------------------------- */

void player_spawn(struct player *p, const struct world *w)
{
    memset(p, 0, sizeof(*p));
    p->x = (float)w->spawn_x + 0.5f;
    p->y = (float)w->spawn_y;
    p->z = (float)w->spawn_z + 4.5f - 1.0f;   /* inside the socket ring, south side */
    p->yaw = 0.0f;                             /* facing the pillar */
}

void player_look_dir(const struct player *p, float dir[3])
{
    float cp = (float)cos(p->pitch);

    dir[0] = (float)sin(p->yaw) * cp;
    dir[1] = (float)sin(p->pitch);
    dir[2] = -(float)cos(p->yaw) * cp;
}

int player_overlaps(const struct player *p, int bx, int by, int bz)
{
    return p->x + PLAYER_HALF > bx && p->x - PLAYER_HALF < bx + 1 &&
           p->y + PLAYER_TALL > by && p->y < by + 1 &&
           p->z + PLAYER_HALF > bz && p->z - PLAYER_HALF < bz + 1;
}

static int blocked(const struct world *w, float x, float y, float z)
{
    int x0 = (int)floor(x - PLAYER_HALF), x1 = (int)floor(x + PLAYER_HALF - 1e-4f);
    int y0 = (int)floor(y), y1 = (int)floor(y + PLAYER_TALL - 1e-4f);
    int z0 = (int)floor(z - PLAYER_HALF), z1 = (int)floor(z + PLAYER_HALF - 1e-4f);
    int bx, by, bz;

    /* the world edge is a wall */
    if (x - PLAYER_HALF < 0.0f || z - PLAYER_HALF < 0.0f ||
        x + PLAYER_HALF > (float)WORLD_X || z + PLAYER_HALF > (float)WORLD_Z)
        return 1;
    for (by = y0; by <= y1; by++)
        for (bz = z0; bz <= z1; bz++)
            for (bx = x0; bx <= x1; bx++)
                if (block_solid(world_get(w, bx, by, bz)))
                    return 1;
    return 0;
}

/* Move along one axis; on contact stop at the block face. */
static int move_axis(const struct world *w, struct player *p, int axis, float d)
{
    float *c = axis == 0 ? &p->x : axis == 1 ? &p->y : &p->z;
    float from = *c;

    *c = from + d;
    if (!blocked(w, p->x, p->y, p->z))
        return 0;
    /* back off to the boundary in small steps (d is at most a few tenths) */
    *c = from;
    {
        float lo = 0.0f, hi = 1.0f;
        int k;

        for (k = 0; k < 10; k++) {
            float mid = (lo + hi) * 0.5f;

            *c = from + d * mid;
            if (blocked(w, p->x, p->y, p->z))
                hi = mid;
            else
                lo = mid;
        }
        *c = from + d * lo;
    }
    return 1;
}

int player_update(struct player *p, const struct world *w, float dt,
                  float fwd, float side, int jump, int down)
{
    float speed = p->fly ? 8.0f : 4.3f;
    float s = (float)sin(p->yaw), c = (float)cos(p->yaw);
    float wx = (s * fwd + c * side) * speed, wz = (-c * fwd + s * side) * speed;
    float ox = p->x, oz = p->z;
    int step = 0;

    /* responsive ground control, softer in the air */
    {
        float k = p->on_ground || p->fly ? 12.0f : 3.0f;
        float a = k * dt > 1.0f ? 1.0f : k * dt;

        p->vx += (wx - p->vx) * a;
        p->vz += (wz - p->vz) * a;
    }
    if (p->fly) {
        p->vy = (jump ? 6.0f : 0.0f) - (down ? 6.0f : 0.0f);
    } else {
        if (jump && p->on_ground)
            p->vy = 7.2f;
        p->vy -= 22.0f * dt;
        if (p->vy < -40.0f)
            p->vy = -40.0f;
    }
    if (move_axis(w, p, 0, p->vx * dt))
        p->vx = 0.0f;
    if (move_axis(w, p, 2, p->vz * dt))
        p->vz = 0.0f;
    p->on_ground = 0;
    if (move_axis(w, p, 1, p->vy * dt)) {
        if (p->vy < 0.0f)
            p->on_ground = 1;
        p->vy = 0.0f;
    }
    if (p->y < -10.0f) {   /* fell out of the world */
        p->y = (float)WORLD_H;
        p->vy = 0.0f;
    }
    if (p->on_ground) {
        float dx = p->x - ox, dz = p->z - oz;

        p->step_dist += (float)sqrt(dx * dx + dz * dz);
        if (p->step_dist > 2.0f) {
            p->step_dist = 0.0f;
            step = 1;
        }
    }
    return step;
}
