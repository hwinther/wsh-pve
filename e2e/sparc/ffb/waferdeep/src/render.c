/*
 * Wafer Deep: the OpenGL 1.1 renderer.
 *
 * Every chunk column is one display list of GL_QUADS with glColor3ub per
 * vertex (Sun OpenGL turns these into Creator3D primitives; no textures, no
 * extensions). Day and night scale the colours through the ambient term of
 * GL lighting with no lights enabled, so the lists never change with the
 * time of day; glowing blocks sit in a part of the list with lighting off.
 * Linear fog hides the end of the view distance.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <GL/gl.h>

#include "plat.h"
#include "render.h"

struct render_stats render_stats;
int render_lighting = 1;
int render_greedy = 1;
int render_cave_cull = 1;
int render_dir_cull = 1;
int render_fog = 1;

static GLuint list_base;
/* Per chunk, two parts: [0] the surface, [1] the deep part (faces wholly
 * below the chunk's lowest open-sky column), drawn only near or under
 * ground. Each part has one list per face direction, so directions facing
 * away from the camera are never sent: Sun OpenGL transforms on the CPU,
 * and GL back-face culling only acts after the transform. */
struct part_list {
    long tris;
    short lo, hi;       /* the range of the face planes along the direction's axis */
};
static struct part_list lists[NCHUNKS][2][6];
#define LIST(c, part, dir) (list_base + ((c) * 2 + (part)) * 6 + (dir))
static int chunk_built[NCHUNKS];
static struct mesh scratch;
static int view_w = 640, view_h = 480;
static float last_far = 64.0f;     /* render_world's far plane, for the beam */

int render_init(void)
{
    list_base = glGenLists(NCHUNKS * 2 * 6);
    if (list_base == 0)
        return -1;
    mesh_init(&scratch);
    memset(chunk_built, 0, sizeof(chunk_built));
    glShadeModel(GL_SMOOTH);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    glEnable(GL_CULL_FACE);
    glCullFace(GL_BACK);
    glFrontFace(GL_CCW);
    glDisable(GL_DITHER);
    glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE);
    glFogi(GL_FOG_MODE, GL_LINEAR);
    glHint(GL_FOG_HINT, GL_FASTEST);
    return 0;
}

void render_resize(int w, int h)
{
    view_w = w > 0 ? w : 1;
    view_h = h > 0 ? h : 1;
    glViewport(0, 0, view_w, view_h);
}

int render_width(void)
{
    return view_w;
}

int render_height(void)
{
    return view_h;
}

/* ---- chunk lists --------------------------------------------------------- */

static int is_deep(const struct mvert *v, int minh)
{
    return v[0].y < minh - 1 && v[1].y < minh - 1 && v[2].y < minh - 1 && v[3].y < minh - 1;
}

/* quads of direction dir in this part; their plane range into pl */
static long count(const struct mbuf *b, int dir, int minh, int deep, struct part_list *pl)
{
    long n = 0;
    int q, axis = dir >> 1;

    for (q = b->dir_start[dir]; q < b->dir_start[dir + 1]; q++) {
        const struct mvert *v = b->v + 4 * q;
        short p = axis == 0 ? v->x : axis == 1 ? v->y : v->z;

        if (is_deep(v, minh) != deep)
            continue;
        if (pl->tris == 0 && n == 0) {
            pl->lo = p;
            pl->hi = p;
        }
        if (p < pl->lo)
            pl->lo = p;
        if (p > pl->hi)
            pl->hi = p;
        n++;
    }
    return n;
}

static void emit(const struct mbuf *b, int dir, int minh, int deep)
{
    int q, i;

    glBegin(GL_QUADS);
    for (q = b->dir_start[dir]; q < b->dir_start[dir + 1]; q++) {
        const struct mvert *v = b->v + 4 * q;

        if (is_deep(v, minh) != deep)
            continue;
        for (i = 0; i < 4; i++) {
            glColor3ubv(v[i].rgb);
            glVertex3s(v[i].x, v[i].y, v[i].z);
        }
    }
    glEnd();
}

static void build_chunk(const struct world *w, int c)
{
    double t0 = plat_seconds(), ms;
    int cx = c % WORLD_CX, cz = c / WORLD_CX, minh = WORLD_H, x, z, part, dir;

    if (mesh_chunk(w, cx, cz, render_greedy, &scratch) != 0)
        return;
    for (z = 0; z < CH_Z; z++)
        for (x = 0; x < CH_X; x++)
            if (w->height[cz * CH_Z + z][cx * CH_X + x] < minh)
                minh = w->height[cz * CH_Z + z][cx * CH_X + x];
    if (!render_cave_cull)
        minh = 0;   /* nothing is deep */
    for (part = 0; part < 2; part++)
        for (dir = 0; dir < 6; dir++) {
            struct part_list *pl = &lists[c][part][dir];
            long lit, glow;

            pl->tris = 0;
            lit = count(&scratch.lit, dir, minh, part, pl);
            pl->tris = 2 * lit;
            glow = count(&scratch.glow, dir, minh, part, pl);
            pl->tris = 2 * (lit + glow);
            glNewList(LIST(c, part, dir), GL_COMPILE);
            if (lit)
                emit(&scratch.lit, dir, minh, part);
            if (glow) {
                glPushAttrib(GL_ENABLE_BIT);
                glDisable(GL_LIGHTING);
                emit(&scratch.glow, dir, minh, part);
                glPopAttrib();
            }
            glEndList();
        }
    chunk_built[c] = 1;
    ms = (plat_seconds() - t0) * 1000.0;
    render_stats.builds++;
    render_stats.build_ms_total += ms;
    render_stats.build_ms_last = ms;
    render_stats.quads_built_last = scratch.lit.quads + scratch.glow.quads;
    if (ms > render_stats.build_ms_max)
        render_stats.build_ms_max = ms;
}

/* Can the camera see the front of any face in this list? */
static int facing(const struct part_list *pl, int dir, const struct camera *cam)
{
    float p = dir < 2 ? cam->x : dir < 4 ? cam->y : cam->z;

    return (dir & 1) ? p < (float)pl->hi : p > (float)pl->lo;
}

static float chunk_dist2(int c, float px, float pz)
{
    float dx = (float)(c % WORLD_CX) * CH_X + CH_X * 0.5f - px;
    float dz = (float)(c / WORLD_CX) * CH_Z + CH_Z * 0.5f - pz;

    return dx * dx + dz * dz;
}

static int in_range(int c, float px, float pz, int vd)
{
    float r = (float)vd * CH_X + CH_X * 0.75f;

    return chunk_dist2(c, px, pz) <= r * r;
}

int render_build(struct world *w, float px, float pz, int vd, int max)
{
    int n = 0;

    while (max < 0 || n < max) {
        int c, best = -1;
        float bd = 0.0f;

        for (c = 0; c < NCHUNKS; c++) {
            float d;

            if (!w->dirty[c] || !in_range(c, px, pz, vd))
                continue;
            d = chunk_dist2(c, px, pz);
            if (best < 0 || d < bd) {
                best = c;
                bd = d;
            }
        }
        if (best < 0)
            break;
        w->dirty[best] = 0;
        build_chunk(w, best);
        n++;
    }
    return n;
}

/* ---- matrices and culling ------------------------------------------------ */

static void mat_mul(float out[16], const float a[16], const float b[16])
{
    float r[16];
    int i, j, k;

    for (j = 0; j < 4; j++)
        for (i = 0; i < 4; i++) {
            float s = 0.0f;

            for (k = 0; k < 4; k++)
                s += a[k * 4 + i] * b[j * 4 + k];
            r[j * 4 + i] = s;
        }
    memcpy(out, r, sizeof(r));
}

static void perspective(float m[16], float fovy, float aspect, float zn, float zf)
{
    float f = 1.0f / (float)tan(fovy * 0.5f);

    memset(m, 0, 16 * sizeof(float));
    m[0] = f / aspect;
    m[5] = f;
    m[10] = (zf + zn) / (zn - zf);
    m[11] = -1.0f;
    m[14] = 2.0f * zf * zn / (zn - zf);
}

/* view rotation: pitch about x, then yaw about y (yaw 0 looks along -z) */
static void rotation(float m[16], float yaw, float pitch)
{
    float cy = (float)cos(yaw), sy = (float)sin(yaw);
    float cp = (float)cos(pitch), sp = (float)sin(pitch);
    float ry[16] = {0}, rx[16] = {0};

    ry[0] = cy; ry[2] = -sy; ry[5] = 1.0f; ry[8] = sy; ry[10] = cy; ry[15] = 1.0f;
    rx[0] = 1.0f; rx[5] = cp; rx[6] = -sp; rx[9] = sp; rx[10] = cp; rx[15] = 1.0f;
    mat_mul(m, rx, ry);
}

static float planes[6][4];

static void extract_planes(const float m[16])
{
    int i, k;

    for (i = 0; i < 3; i++)
        for (k = 0; k < 2; k++) {
            float *p = planes[i * 2 + k], s = k ? -1.0f : 1.0f;
            int j;

            for (j = 0; j < 4; j++)
                p[j] = m[j * 4 + 3] + s * m[j * 4 + i];
        }
}

static int box_visible(float x0, float y0, float z0, float x1, float y1, float z1)
{
    int i;

    for (i = 0; i < 6; i++) {
        const float *p = planes[i];
        float x = p[0] > 0 ? x1 : x0, y = p[1] > 0 ? y1 : y0, z = p[2] > 0 ? z1 : z0;

        if (p[0] * x + p[1] * y + p[2] * z + p[3] < 0.0f)
            return 0;
    }
    return 1;
}

/* ---- sky ----------------------------------------------------------------- */

static void mix3(float out[3], const float a[3], const float b[3], float t)
{
    int i;

    for (i = 0; i < 3; i++)
        out[i] = a[i] + (b[i] - a[i]) * t;
}

void sky_at(unsigned long tod, struct sky *s)
{
    static const float day[3] = {0.62f, 0.78f, 0.84f};
    static const float dusk[3] = {0.86f, 0.56f, 0.46f};
    static const float night[3] = {0.05f, 0.06f, 0.15f};
    float a = (float)(tod & 0xffff) / 65536.0f * 6.2831853f;
    float e = (float)sin(a);    /* sun elevation: 0 sunrise, 1 noon */

    if (e > 0.3f) {
        memcpy(s->rgb, day, sizeof(day));
        s->ambient = 1.0f;
    } else if (e > 0.0f) {
        mix3(s->rgb, dusk, day, e / 0.3f);
        s->ambient = 0.7f + e;
    } else if (e > -0.2f) {
        mix3(s->rgb, dusk, night, -e / 0.2f);
        s->ambient = 0.7f + e * 2.1f;
    } else {
        memcpy(s->rgb, night, sizeof(night));
        s->ambient = 0.28f;
    }
    s->night = e < 0.0f;
    /* the sun crosses east to west; at night the moon is opposite */
    s->sun_dir[0] = (float)cos(a) * (s->night ? -1.0f : 1.0f);
    s->sun_dir[1] = e < 0.0f ? -e : e;
    s->sun_dir[2] = 0.35f;
}

void sky_lit(struct sky *s, float level)
{
    /* k: 0 by full day, 1 at full night */
    float k = (1.0f - s->ambient) / 0.72f;

    if (level <= 0.0f)
        return;
    if (k < 0.0f)
        k = 0.0f;
    if (k > 1.0f)
        k = 1.0f;
    k *= level;
    s->ambient += 0.17f * k;
    s->rgb[0] += 0.07f * k;
    s->rgb[1] += 0.05f * k;
    s->rgb[2] += 0.06f * k;
}

static void draw_sky_disc(const struct sky *sky, float dist)
{
    float d[3], u[3], v[3], len, r = dist * 0.06f;
    int i;

    len = (float)sqrt(sky->sun_dir[0] * sky->sun_dir[0] + sky->sun_dir[1] * sky->sun_dir[1] +
                      sky->sun_dir[2] * sky->sun_dir[2]);
    for (i = 0; i < 3; i++)
        d[i] = sky->sun_dir[i] / len * dist;
    /* two axes across the direction */
    u[0] = -sky->sun_dir[2]; u[1] = 0.0f; u[2] = sky->sun_dir[0];
    len = (float)sqrt(u[0] * u[0] + u[2] * u[2]);
    u[0] *= r / len; u[2] *= r / len;
    v[0] = d[1] * u[2] - d[2] * u[1];
    v[1] = d[2] * u[0] - d[0] * u[2];
    v[2] = d[0] * u[1] - d[1] * u[0];
    len = (float)sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
    for (i = 0; i < 3; i++)
        v[i] *= r / len;
    glDisable(GL_CULL_FACE);
    if (sky->night)
        glColor3ub(0xd0, 0xd8, 0xf0);
    else
        glColor3ub(0xff, 0xe8, 0xb0);
    /* an octagon reads as a disc without many vertices */
    glBegin(GL_POLYGON);
    for (i = 0; i < 8; i++) {
        float ca = (float)cos(i * 0.7853982f), sa = (float)sin(i * 0.7853982f);

        glVertex3f(d[0] + u[0] * ca + v[0] * sa, d[1] + u[1] * ca + v[1] * sa,
                   d[2] + u[2] * ca + v[2] * sa);
    }
    glEnd();
    glEnable(GL_CULL_FACE);
}

/* ---- the world ----------------------------------------------------------- */

static void draw_selection(const struct ray_hit *sel)
{
    float x0 = sel->x - 0.004f, y0 = sel->y - 0.004f, z0 = sel->z - 0.004f;
    float x1 = sel->x + 1.004f, y1 = sel->y + 1.004f, z1 = sel->z + 1.004f;

    glColor3ub(0x10, 0x10, 0x18);
    glBegin(GL_LINES);
    glVertex3f(x0, y0, z0); glVertex3f(x1, y0, z0);
    glVertex3f(x0, y1, z0); glVertex3f(x1, y1, z0);
    glVertex3f(x0, y0, z1); glVertex3f(x1, y0, z1);
    glVertex3f(x0, y1, z1); glVertex3f(x1, y1, z1);
    glVertex3f(x0, y0, z0); glVertex3f(x0, y1, z0);
    glVertex3f(x1, y0, z0); glVertex3f(x1, y1, z0);
    glVertex3f(x0, y0, z1); glVertex3f(x0, y1, z1);
    glVertex3f(x1, y0, z1); glVertex3f(x1, y1, z1);
    glVertex3f(x0, y0, z0); glVertex3f(x0, y0, z1);
    glVertex3f(x1, y0, z0); glVertex3f(x1, y0, z1);
    glVertex3f(x0, y1, z0); glVertex3f(x0, y1, z1);
    glVertex3f(x1, y1, z0); glVertex3f(x1, y1, z1);
    glEnd();
}

void render_world(const struct world *w, const struct camera *cam, const struct sky *sky, int vd,
                  const struct ray_hit *sel)
{
    float proj[16], rot[16], view[16], clip[16], amb[4];
    float far_z = (float)vd * CH_X + CH_X;
    int c, under, ccx, ccz, part;

    last_far = far_z;
    glClearColor(sky->rgb[0], sky->rgb[1], sky->rgb[2], 1.0f);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);

    perspective(proj, 70.0f * 3.14159265f / 180.0f, (float)view_w / (float)view_h, 0.1f, far_z);
    glMatrixMode(GL_PROJECTION);
    glLoadMatrixf(proj);
    rotation(rot, cam->yaw, cam->pitch);
    glMatrixMode(GL_MODELVIEW);

    /* the sun or moon, at the camera, behind everything */
    glLoadMatrixf(rot);
    glDisable(GL_FOG);
    glDisable(GL_LIGHTING);
    glDepthMask(GL_FALSE);
    if (sky->sun_dir[1] > -0.05f)
        draw_sky_disc(sky, far_z * 0.9f);
    glDepthMask(GL_TRUE);

    memcpy(view, rot, sizeof(view));
    view[12] = rot[0] * -cam->x + rot[4] * -cam->y + rot[8] * -cam->z;
    view[13] = rot[1] * -cam->x + rot[5] * -cam->y + rot[9] * -cam->z;
    view[14] = rot[2] * -cam->x + rot[6] * -cam->y + rot[10] * -cam->z;
    glLoadMatrixf(view);
    mat_mul(clip, proj, view);
    extract_planes(clip);

    glFogf(GL_FOG_START, far_z * 0.4f);
    glFogf(GL_FOG_END, far_z - CH_X * 0.75f);
    glFogfv(GL_FOG_COLOR, sky->rgb);
    if (render_fog)
        glEnable(GL_FOG);
    if (render_lighting) {
        amb[0] = amb[1] = amb[2] = sky->ambient;
        amb[3] = 1.0f;
        glLightModelfv(GL_LIGHT_MODEL_AMBIENT, amb);
        glEnable(GL_COLOR_MATERIAL);
        glEnable(GL_LIGHTING);
    }

    /* under a wide roof (a cave or a tunnel, not a tree canopy): every column
     * of the 5x5 around the camera has ground above it. Then draw the deep
     * parts everywhere. */
    {
        int bx = (int)floor(cam->x), bz = (int)floor(cam->z), x, z, roof = WORLD_H;

        for (z = bz - 2; z <= bz + 2; z++)
            for (x = bx - 2; x <= bx + 2; x++)
                if (x >= 0 && z >= 0 && x < WORLD_X && z < WORLD_Z && w->height[z][x] < roof)
                    roof = w->height[z][x];
        under = cam->y < (float)roof;
        ccx = bx / CH_X;
        ccz = bz / CH_Z;
    }
    render_stats.chunks_drawn = 0;
    render_stats.tris = 0;
    render_stats.tris_culled_deep = 0;
    render_stats.tris_culled_dir = 0;
    for (c = 0; c < NCHUNKS; c++) {
        float x0 = (float)(c % WORLD_CX) * CH_X, z0 = (float)(c / WORLD_CX) * CH_Z;
        int near_cam = abs(c % WORLD_CX - ccx) <= 1 && abs(c / WORLD_CX - ccz) <= 1;

        if (!chunk_built[c] || !in_range(c, cam->x, cam->z, vd))
            continue;
        if (!box_visible(x0, 0.0f, z0, x0 + CH_X, (float)WORLD_H, z0 + CH_Z))
            continue;
        for (part = 0; part < 2; part++) {
            int dir;

            if (part == 1 && !(under || near_cam)) {
                for (dir = 0; dir < 6; dir++)
                    render_stats.tris_culled_deep += lists[c][1][dir].tris;
                continue;
            }
            for (dir = 0; dir < 6; dir++) {
                const struct part_list *pl = &lists[c][part][dir];

                if (!pl->tris)
                    continue;
                if (render_dir_cull && !facing(pl, dir, cam)) {
                    render_stats.tris_culled_dir += pl->tris;
                    continue;
                }
                glCallList(LIST(c, part, dir));
                render_stats.tris += pl->tris;
            }
        }
        render_stats.chunks_drawn++;
    }

    glDisable(GL_LIGHTING);
    glDisable(GL_COLOR_MATERIAL);
    if (sel != NULL && sel->hit)
        draw_selection(sel);
    glDisable(GL_FOG);
}

/* ---- the spire's beam ---------------------------------------------------- */

/* A point of the beam; one past radius r from the eye is pulled in along its
 * line of sight to r. That keeps its place on the screen (the projection of
 * a point does not change along the ray from the eye) but brings it inside
 * the far plane, so the beam shows from anywhere in the world, and the
 * terrain that is drawn still hides it. */
static void beam_vertex(const struct camera *cam, float x, float y, float z, float r)
{
    float dx = x - cam->x, dy = y - cam->y, dz = z - cam->z;
    float d = (float)sqrt(dx * dx + dy * dy + dz * dz);

    if (d > r) {
        dx *= r / d;
        dy *= r / d;
        dz *= r / d;
    }
    glVertex3f(cam->x + dx, cam->y + dy, cam->z + dz);
}

/* One layer: a camera-facing band, bright along its axis and clear at its
 * edges, fading out as it rises. rx, rz: the unit vector across the beam. */
static void beam_layer(const struct camera *cam, float x, float y, float z, float rx, float rz,
                       float half, const unsigned char rgb[3], float alpha, float rise, float r)
{
    /* heights of the band's rows above the foot, and how much light is left there */
    static const float rows[5] = {0.0f, 4.0f, 16.0f, 48.0f, 160.0f};
    static const float fade[5] = {1.0f, 0.9f, 0.65f, 0.3f, 0.0f};
    int i, side;

    glBegin(GL_QUADS);
    for (i = 0; i < 4; i++) {
        float y0 = y + rows[i] * rise, y1 = y + rows[i + 1] * rise;
        float a0 = alpha * fade[i], a1 = alpha * fade[i + 1];

        for (side = -1; side <= 1; side += 2) {
            float ex = x + rx * half * (float)side, ez = z + rz * half * (float)side;

            glColor4ub(rgb[0], rgb[1], rgb[2], (GLubyte)(a0 * 255.0f));
            beam_vertex(cam, x, y0, z, r);
            glColor4ub(rgb[0], rgb[1], rgb[2], 0);
            beam_vertex(cam, ex, y0, ez, r);
            beam_vertex(cam, ex, y1, ez, r);
            glColor4ub(rgb[0], rgb[1], rgb[2], (GLubyte)(a1 * 255.0f));
            beam_vertex(cam, x, y1, z, r);
        }
    }
    glEnd();
}

void render_beam(const struct camera *cam, const struct sky *sky, float x, float y, float z,
                 float rise, float t)
{
    static const unsigned char core[3] = {0xff, 0xf6, 0xd8}, halo[3] = {0xff, 0xd0, 0x70};
    float dx = x - cam->x, dz = z - cam->z, d = (float)sqrt(dx * dx + dz * dz);
    float rx = 1.0f, rz = 0.0f, r = last_far * 0.9f, shimmer, wide;

    if (rise <= 0.0f)
        return;
    if (rise > 1.0f)
        rise = 1.0f;
    if (d > 0.05f) {
        rx = -dz / d;
        rz = dx / d;
    }
    /* a slow breathing of the light, and a flare while it climbs */
    shimmer = 0.9f + 0.1f * (float)sin(t * 1.7f) + 0.6f * (1.0f - rise);
    /* far off it widens a little, so it stays more than a hairline */
    wide = 1.0f + d * 0.012f;
    glDisable(GL_LIGHTING);
    glDisable(GL_FOG);
    glDisable(GL_CULL_FACE);
    glDepthMask(GL_FALSE);
    glEnable(GL_BLEND);
    /* the halo adds light; the core covers the sky, so it reads by day too */
    glBlendFunc(GL_SRC_ALPHA, GL_ONE);
    beam_layer(cam, x, y, z, rx, rz, 1.2f * wide, halo, (sky->night ? 0.5f : 0.4f) * shimmer,
               rise, r);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    beam_layer(cam, x, y, z, rx, rz, 0.45f * wide, core, 0.9f * shimmer > 1.0f ? 1.0f :
               0.9f * shimmer, rise, r);
    glDisable(GL_BLEND);
    glDepthMask(GL_TRUE);
    glEnable(GL_CULL_FACE);
}

/* ---- 2D overlay ---------------------------------------------------------- */

void render_hud_begin(void)
{
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glOrtho(0.0, view_w, view_h, 0.0, -1.0, 1.0);
    glMatrixMode(GL_MODELVIEW);
    glLoadIdentity();
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
}

void render_hud_end(void)
{
    glEnable(GL_DEPTH_TEST);
    glEnable(GL_CULL_FACE);
}

void render_rect(int x, int y, int w, int h, const unsigned char rgb[3])
{
    glColor3ubv(rgb);
    glBegin(GL_QUADS);
    glVertex2i(x, y);
    glVertex2i(x, y + h);
    glVertex2i(x + w, y + h);
    glVertex2i(x + w, y);
    glEnd();
}

void render_frame_rect(int x, int y, int w, int h, const unsigned char rgb[3])
{
    render_rect(x, y, w, 1, rgb);
    render_rect(x, y + h - 1, w, 1, rgb);
    render_rect(x, y, 1, h, rgb);
    render_rect(x + w - 1, y, 1, h, rgb);
}

/* 5x7 glyphs, one byte a row, bit 4 the leftmost pixel */
static const char font_chars[] = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ:./%-=!()+>,";
static const unsigned char font_rows[][7] = {
    {0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E}, {0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E},
    {0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F}, {0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E},
    {0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02}, {0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E},
    {0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E}, {0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08},
    {0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E}, {0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C},
    {0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11}, {0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E},
    {0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E}, {0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C},
    {0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F}, {0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10},
    {0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F}, {0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11},
    {0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E}, {0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C},
    {0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11}, {0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F},
    {0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11}, {0x11, 0x11, 0x19, 0x15, 0x13, 0x11, 0x11},
    {0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E}, {0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10},
    {0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D}, {0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11},
    {0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E}, {0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04},
    {0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E}, {0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04},
    {0x11, 0x11, 0x11, 0x15, 0x15, 0x15, 0x0A}, {0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11},
    {0x11, 0x11, 0x11, 0x0A, 0x04, 0x04, 0x04}, {0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F},
    {0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00}, {0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C},
    {0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x00}, {0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03},
    {0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00}, {0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00},
    {0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04}, {0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02},
    {0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08}, {0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00},
    {0x08, 0x04, 0x02, 0x01, 0x02, 0x04, 0x08}, {0x00, 0x00, 0x00, 0x00, 0x0C, 0x04, 0x08},
};

/* Draws one quad per horizontal run of set pixels. Returns the width drawn. */
int render_text(int x, int y, int scale, const char *s, const unsigned char rgb[3])
{
    int x0 = x;

    glColor3ubv(rgb);
    glBegin(GL_QUADS);
    for (; *s; s++, x += 6 * scale) {
        int ch = *s >= 'a' && *s <= 'z' ? *s - 32 : *s;
        const char *f = ch == ' ' ? NULL : strchr(font_chars, ch);
        int row, col;

        if (f == NULL || ch == 0)
            continue;
        for (row = 0; row < 7; row++) {
            unsigned int bits = font_rows[f - font_chars][row];

            for (col = 0; col < 5;) {
                int run = 0;

                while (col + run < 5 && (bits & (0x10 >> (col + run))))
                    run++;
                if (run) {
                    int px = x + col * scale, py = y + row * scale;

                    glVertex2i(px, py);
                    glVertex2i(px, py + scale);
                    glVertex2i(px + run * scale, py + scale);
                    glVertex2i(px + run * scale, py);
                    col += run;
                } else {
                    col++;
                }
            }
        }
    }
    glEnd();
    return x - x0;
}

void render_read(unsigned char *rgb)
{
    int y;

    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, view_w, view_h, GL_RGB, GL_UNSIGNED_BYTE, rgb);
    /* GL rows run bottom up */
    for (y = 0; y < view_h / 2; y++) {
        unsigned char *a = rgb + (size_t)y * view_w * 3;
        unsigned char *b = rgb + (size_t)(view_h - 1 - y) * view_w * 3;
        int i;

        for (i = 0; i < view_w * 3; i++) {
            unsigned char t = a[i];

            a[i] = b[i];
            b[i] = t;
        }
    }
}
