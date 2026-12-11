/*
 * The wsh software renderer: a scanline rasterizer into a 32-bit frame in memory, behind the back
 * end interface of the 3dfx programs (struct backend, see soft.h for the program's header), for
 * machines without 3D hardware (wisp's framebuffer tier: SS-5 cg3/tcx, sun4u and pc std VGA). The
 * front end shows each finished frame with plat_present().
 *
 * What the programs use of Glide, and nothing more: triangles in screen space with a W-buffer (1/w
 * interpolated, nearer = larger), perspective-correct texture coordinates (exact at every 16th
 * pixel, linear between), Gouraud colour times texture colour and alpha, point sampling or bilinear
 * filtering with one mipmap level per triangle (the nearest), wrap or clamp, linear fog on w, and
 * three blend modes (none, source alpha, additive). The per-pixel loops are integer only (TCG runs
 * floating point through helper calls, and the SS-5's FPU is slow) and the compiler makes one copy
 * of them per render state. No C library beyond memset and memcpy.
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * GPL-3.
 */
#include <stddef.h>

#ifndef SOFT_HEADER
#error "SOFT_HEADER: the program's header (soft.h)"
#endif
#include SOFT_HEADER
#include "soft.h"

void *memset(void *d, int c, size_t n);
void *memcpy(void *d, const void *s, size_t n);

int soft_force_point;

static uint32_t cbuf[SOFT_MAX_W * SOFT_MAX_H];
static int32_t zbuf[SOFT_MAX_W * SOFT_MAX_H];
static int W, H;

/* Textures: ARGB 8888, square, the mipmap levels one after the other, largest first (256 at most) */
#define TEX_MAX 256
#define MIPWORDS(s) ((s) * (s) * 4 / 3 + 1)
#define LEVELS_MAX 9
static uint32_t texmem[TEX_COUNT][MIPWORDS(TEX_MAX)];
static struct {
	int size, levels;
	uint32_t *lvl[LEVELS_MAX];
} tex[TEX_COUNT];

static struct rstate st;
static float fog_start = 1, fog_end = 2;
static uint32_t fog_rgb;

/* 1/w in fixed point: 2^28 is w = 1 (the programs keep w >= 0.5 and 2D at w = 1) */
#define ZONE 268435456.0f

/* float to int, saturating: a sliver of a triangle can have huge gradients, which a plain
 * conversion turns into undefined behaviour */
static inline int32_t sat(float x)
{
	if (x >= 1073741824.0f)
		return 1073741824;
	if (x <= -1073741824.0f)
		return -1073741824;
	return (int32_t)x;
}

static int soft_res_ok(int w, int h)
{
	return w >= 64 && h >= 48 && w <= SOFT_MAX_W && h <= SOFT_MAX_H;
}

static int soft_open(int w, int h)
{
	if (!soft_res_ok(w, h))
		return -1;
	W = w, H = h;
	return 0;
}

static void soft_close(int final)
{
	(void)final;
}

static const char *soft_version(void)
{
	return "wsh soft 1.0";
}

static void soft_clear(uint32_t rgb)
{
	uint32_t c = rgb & 0xffffff;
	int n = W * H;
	for (int i = 0; i < n; i++)
		cbuf[i] = c;
	memset(zbuf, 0, (size_t)n * sizeof(zbuf[0]));
}

static int ilog2(uint32_t x)
{
	int l = 0;
	while (x > 1)
		x >>= 1, l++;
	return l;
}

static void soft_tex_load(int id, int size, int levels, const uint32_t *argb, int alpha)
{
	(void)alpha; /* the alpha channel is used as it is */
	if (id < 0 || id >= TEX_COUNT || size < 1 || size > TEX_MAX || (size & (size - 1)))
		return;
	if (levels > ilog2((uint32_t)size) + 1)
		levels = ilog2((uint32_t)size) + 1;
	uint32_t n = 0;
	for (int s = size, l = 0; l < levels; l++, s >>= 1) {
		tex[id].lvl[l] = texmem[id] + n;
		n += (uint32_t)(s * s);
	}
	memcpy(texmem[id], argb, n * 4);
	tex[id].size = size, tex[id].levels = levels;
}

static void soft_tex_update(int id, const uint32_t *argb)
{
	if (id >= 0 && id < TEX_COUNT && tex[id].size)
		memcpy(texmem[id], argb, (size_t)tex[id].size * (size_t)tex[id].size * 4);
}

static void soft_state(const struct rstate *s)
{
	st = *s;
}

static void soft_fog(float start, float end, uint32_t rgb)
{
	fog_start = start, fog_end = end > start ? end : start + 1;
	fog_rgb = rgb & 0xffffff;
}

/* --- spans ------------------------------------------------------------------------------------ */

struct span {
	/* the triangle's texture level */
	const uint32_t *t;
	int tshift;          /* log2 of the level's size */
	uint32_t tmask;      /* size - 1 */
	/* per pixel, 16.16 fixed point, 0..255 */
	int32_t r, g, b, a, dr, dg, db, da;
	int32_t z, dz;       /* 1/w, ZONE = 1 */
	/* perspective: the values at the span's start and their x gradients, texels of this level */
	float oow, uow, vow, doow, duow, dvow;
};

static inline uint32_t texel(const uint32_t *t, int sh, uint32_t m, int clamp, int32_t iu, int32_t iv)
{
	if (clamp) {
		iu = iu < 0 ? 0 : iu > (int32_t)m ? (int32_t)m : iu;
		iv = iv < 0 ? 0 : iv > (int32_t)m ? (int32_t)m : iv;
		return t[((uint32_t)iv << sh) + (uint32_t)iu];
	}
	return t[(((uint32_t)iv & m) << sh) + ((uint32_t)iu & m)];
}

/* Bilinear: two channels at once in the lanes of 0x00ff00ff */
static inline uint32_t sample(const struct span *p, int filt, int clamp, int32_t u, int32_t v)
{
	if (!filt)
		return texel(p->t, p->tshift, p->tmask, clamp, u >> 16, v >> 16);
	u -= 0x8000, v -= 0x8000;
	int32_t iu = u >> 16, iv = v >> 16;
	uint32_t fu = ((uint32_t)u >> 8) & 0xff, fv = ((uint32_t)v >> 8) & 0xff;
	uint32_t a = texel(p->t, p->tshift, p->tmask, clamp, iu, iv);
	uint32_t b = texel(p->t, p->tshift, p->tmask, clamp, iu + 1, iv);
	uint32_t c = texel(p->t, p->tshift, p->tmask, clamp, iu, iv + 1);
	uint32_t d = texel(p->t, p->tshift, p->tmask, clamp, iu + 1, iv + 1);
	uint32_t top_rb = (a & 0xff00ff) * (256 - fu) + (b & 0xff00ff) * fu;
	uint32_t top_ag = ((a >> 8) & 0xff00ff) * (256 - fu) + ((b >> 8) & 0xff00ff) * fu;
	uint32_t bot_rb = (c & 0xff00ff) * (256 - fu) + (d & 0xff00ff) * fu;
	uint32_t bot_ag = ((c >> 8) & 0xff00ff) * (256 - fu) + ((d >> 8) & 0xff00ff) * fu;
	top_rb = (top_rb >> 8) & 0xff00ff, top_ag = (top_ag >> 8) & 0xff00ff;
	bot_rb = (bot_rb >> 8) & 0xff00ff, bot_ag = (bot_ag >> 8) & 0xff00ff;
	uint32_t rb = ((top_rb * (256 - fv) + bot_rb * fv) >> 8) & 0xff00ff;
	uint32_t ag = ((top_ag * (256 - fv) + bot_ag * fv) >> 8) & 0xff00ff;
	return rb | (ag << 8);
}

/* Perspective is exact at every SEG-th pixel and linear between */
#define SEG 16

/* One span of n pixels; every flag is a compile-time constant in the copies span_any() makes */
static inline __attribute__((always_inline)) void span_t(struct span *p, uint32_t *c, int32_t *z, int n, const int TEX,
							 const int FILT, const int CLAMP, const int BL, const int DEP,
							 const int FOG, const int PERSP)
{
	int32_t r = p->r, g = p->g, b = p->b, a = p->a, zz = p->z;
	float oow = p->oow, uow = p->uow, vow = p->vow;
	int32_t u = 0, v = 0, du = 0, dv = 0, f = 0, df = 0;
	float w0 = 0;
	if (TEX || FOG) {
		w0 = 1.0f / oow;
		if (TEX) {
			u = sat(uow * w0 * 65536.0f), v = sat(vow * w0 * 65536.0f);
			if (!PERSP)
				du = sat(p->duow * w0 * 65536.0f), dv = sat(p->dvow * w0 * 65536.0f);
		}
	}
	float fs = fog_start, fk = FOG ? 256.0f / (fog_end - fog_start) : 0;
	while (n > 0) {
		int len = n;
		if (PERSP || FOG) {
			len = n < SEG ? n : SEG;
			oow += p->doow * len, uow += p->duow * len, vow += p->dvow * len;
			float w1 = 1.0f / oow;
			if (TEX && PERSP) {
				int32_t u1 = sat(uow * w1 * 65536.0f), v1 = sat(vow * w1 * 65536.0f);
				du = (u1 - u) / len, dv = (v1 - v) / len;
			}
			if (FOG) {
				float fa = (w0 - fs) * fk, fb = (w1 - fs) * fk;
				fa = fa < 0 ? 0 : fa > 256 ? 256 : fa;
				fb = fb < 0 ? 0 : fb > 256 ? 256 : fb;
				f = (int32_t)(fa * 256), df = ((int32_t)(fb * 256) - f) / len;
			}
			w0 = w1;
		}
		n -= len;
		for (; len > 0; len--, c++, z++) {
			if (DEP && zz <= *z)
				goto next;
			{
				uint32_t sr = (uint32_t)r >> 16, sg = (uint32_t)g >> 16, sb = (uint32_t)b >> 16, sa = (uint32_t)a >> 16;
				if (TEX) {
					uint32_t t = sample(p, FILT, CLAMP, u, v);
					sr = (((t >> 16) & 0xff) * (sr + 1)) >> 8;
					sg = (((t >> 8) & 0xff) * (sg + 1)) >> 8;
					sb = ((t & 0xff) * (sb + 1)) >> 8;
					sa = ((t >> 24) * (sa + 1)) >> 8;
				}
				if (FOG) {
					uint32_t k = (uint32_t)f >> 8;
					sr = (sr * (256 - k) + ((fog_rgb >> 16) & 0xff) * k) >> 8;
					sg = (sg * (256 - k) + ((fog_rgb >> 8) & 0xff) * k) >> 8;
					sb = (sb * (256 - k) + (fog_rgb & 0xff) * k) >> 8;
				}
				if (BL == BLEND_NONE) {
					*c = (sr << 16) | (sg << 8) | sb;
				} else {
					uint32_t d = *c, k = sa + (sa >> 7);
					uint32_t dr = (d >> 16) & 0xff, dg = (d >> 8) & 0xff, db = d & 0xff;
					if (BL == BLEND_ALPHA) {
						dr = (sr * k + dr * (256 - k)) >> 8;
						dg = (sg * k + dg * (256 - k)) >> 8;
						db = (sb * k + db * (256 - k)) >> 8;
					} else {
						dr += (sr * k) >> 8, dg += (sg * k) >> 8, db += (sb * k) >> 8;
						dr = dr > 255 ? 255 : dr, dg = dg > 255 ? 255 : dg, db = db > 255 ? 255 : db;
					}
					*c = (dr << 16) | (dg << 8) | db;
				}
				if (DEP)
					*z = zz;
			}
next:
			r += p->dr, g += p->dg, b += p->db, a += p->da;
			if (DEP)
				zz += p->dz;
			if (TEX)
				u += du, v += dv;
			if (FOG)
				f += df;
		}
	}
}

/* The state key: TEX | FILT << 1 | CLAMP << 2 | BL << 3 (two bits) | DEP << 5 | FOG << 6 | PERSP << 7 */
#define K_TEX 1
#define K_FILT 2
#define K_CLAMP 4
#define K_DEP 32
#define K_FOG 64
#define K_PERSP 128
#define SPAN_CASE(k)                                                                                                      \
	case k:                                                                                                           \
		span_t(p, c, z, n, (k) & 1, ((k) >> 1) & 1, ((k) >> 2) & 1, ((k) >> 3) & 3, ((k) >> 5) & 1, ((k) >> 6) & 1, \
		       ((k) >> 7) & 1);                                                                                   \
		break;
#define SPAN_8(k) SPAN_CASE(k) SPAN_CASE(k + 1) SPAN_CASE(k + 2) SPAN_CASE(k + 3) SPAN_CASE(k + 4) SPAN_CASE(k + 5) SPAN_CASE(k + 6) SPAN_CASE(k + 7)
/* BL is 0..2: the eight keys with BL 3 in each 32 are left out */
#define SPAN_32(k) SPAN_8(k) SPAN_8(k + 8) SPAN_8(k + 16)
static void span_any(int key, struct span *p, uint32_t *c, int32_t *z, int n)
{
	switch (key) {
	SPAN_32(0) SPAN_32(32) SPAN_32(64) SPAN_32(96)
	SPAN_32(128) SPAN_32(160) SPAN_32(192) SPAN_32(224)
	default:
		break;
	}
}

/* --- triangles -------------------------------------------------------------------------------- */

static inline float fabsf_(float x)
{
	return x < 0 ? -x : x;
}

/* ceil, for screen coordinates (clamped far outside the screen) */
static inline int iceil(float x)
{
	if (x < -65536.0f)
		return -65536;
	if (x > 65536.0f)
		return 65536;
	int i = (int)x;
	return (float)i < x ? i + 1 : i;
}

static inline float ffloor(float x)
{
	if (x < -1e6f || x > 1e6f)
		return 0;
	int i = (int)x;
	return (float)((float)i > x ? i - 1 : i);
}

/* A 16.16 colour channel's start and step over n pixels, both ends kept in 0..255: rounding can
 * put a pixel centre a little outside the triangle's colours, and the span loop doesn't clamp */
static void chan(int32_t *v, int32_t *d, int n)
{
	if (*v < 0)
		*v = 0;
	if (*v > 0xffffff)
		*v = 0xffffff;
	if (n > 1) {
		int64_t end = (int64_t)*v + (int64_t)*d * (n - 1);
		if (end < 0)
			*d = -*v / (n - 1);
		else if (end > 0xffffff)
			*d = (0xffffff - *v) / (n - 1);
	}
}

static void tri(const struct dvtx *v0, const struct dvtx *v1, const struct dvtx *v2)
{
	float x0 = v0->x, y0 = v0->y, x1 = v1->x, y1 = v1->y, x2 = v2->x, y2 = v2->y;
	float area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0);
	if (fabsf_(area) < 1e-6f)
		return;
	float ia = 1.0f / area;
	struct span p;
	int t = st.tex >= 0 && st.tex < TEX_COUNT && tex[st.tex].size;
	int filt = 0, persp = 0;
	float tsz = 0, s_off = 0, t_off = 0;
	if (t) {
		/* the nearest mipmap level for the whole triangle, from its texel and pixel areas */
		int lvl = 0;
		if (st.filter && tex[st.tex].levels > 1) {
			float s0 = v0->s, t0 = v0->t;
			float ta = (v1->s - s0) * (v2->t - t0) - (v2->s - s0) * (v1->t - t0);
			float sz = (float)tex[st.tex].size;
			float ratio = fabsf_(ta) * sz * sz / fabsf_(area);
			uint32_t ri = ratio > 65536 ? 65536u : (uint32_t)ratio;
			lvl = (ilog2(ri) + 1) / 2; /* log4, rounded */
			if (lvl > tex[st.tex].levels - 1)
				lvl = tex[st.tex].levels - 1;
		}
		int size = tex[st.tex].size >> lvl;
		p.t = tex[st.tex].lvl[lvl];
		p.tshift = ilog2((uint32_t)size);
		p.tmask = (uint32_t)size - 1;
		tsz = (float)size;
		filt = st.filter && !soft_force_point;
		persp = !(v0->oow == v1->oow && v1->oow == v2->oow);
		/* wrapping: whole repeats off the coordinates, so they stay small in 16.16 */
		if (!st.clamp) {
			s_off = ffloor(v0->s), t_off = ffloor(v0->t);
		}
	}
	/* the plane of each attribute: its value at vertex 0 and its gradients in x and y */
#define GRAD(A0, A1, A2, DX, DY)                                \
	do {                                                    \
		float d1 = (A1) - (A0), d2 = (A2) - (A0);       \
		DX = (d1 * (y2 - y0) - d2 * (y1 - y0)) * ia;     \
		DY = (d2 * (x1 - x0) - d1 * (x2 - x0)) * ia;     \
	} while (0)
	float zx, zy, ux = 0, uy = 0, vx = 0, vy = 0, rx, ry, gx, gy, bx, by, ax, ay;
	float u0 = (v0->s - s_off) * tsz * v0->oow, u1 = (v1->s - s_off) * tsz * v1->oow, u2 = (v2->s - s_off) * tsz * v2->oow;
	float w0 = (v0->t - t_off) * tsz * v0->oow, w1 = (v1->t - t_off) * tsz * v1->oow, w2 = (v2->t - t_off) * tsz * v2->oow;
	GRAD(v0->oow, v1->oow, v2->oow, zx, zy);
	if (t) {
		GRAD(u0, u1, u2, ux, uy);
		GRAD(w0, w1, w2, vx, vy);
	}
	GRAD(v0->r, v1->r, v2->r, rx, ry);
	GRAD(v0->g, v1->g, v2->g, gx, gy);
	GRAD(v0->b, v1->b, v2->b, bx, by);
	GRAD(v0->a, v1->a, v2->a, ax, ay);
#undef GRAD
	int32_t dr = sat(rx * 65536), dg = sat(gx * 65536), db = sat(bx * 65536), da = sat(ax * 65536);
	p.dz = sat(zx * ZONE);
	p.doow = zx, p.duow = ux, p.dvow = vx;
	int key = (t ? K_TEX : 0) | (filt ? K_FILT : 0) | (st.clamp ? K_CLAMP : 0) | (st.blend & 3) << 3 | (st.depth ? K_DEP : 0) |
		  (st.fog ? K_FOG : 0) | (persp ? K_PERSP : 0);
	if (!t)
		key &= ~(K_FILT | K_CLAMP | K_PERSP);

	/* sort by y */
	const struct dvtx *a = v0, *b = v1, *c = v2, *tmp;
	if (b->y < a->y)
		tmp = a, a = b, b = tmp;
	if (c->y < a->y)
		tmp = a, a = c, c = tmp;
	if (c->y < b->y)
		tmp = b, b = c, c = tmp;
	/* the rows whose pixel centre y + 0.5 is in [a.y, c.y) */
	int ys = iceil(a->y - 0.5f), ye = iceil(c->y - 0.5f);
	if (ys < 0)
		ys = 0;
	if (ye > H)
		ye = H;
	/* the long edge a-c, the short edges a-b then b-c */
	float lx = c->x - a->x, ly = c->y - a->y;
	for (int y = ys; y < ye; y++) {
		float yc = y + 0.5f;
		float xl = a->x + lx * (yc - a->y) / ly, xr;
		if (yc < b->y)
			xr = a->x + (b->x - a->x) * (yc - a->y) / (b->y - a->y);
		else
			xr = b->x + (c->x - b->x) * (yc - b->y) / (c->y - b->y);
		if (xr < xl) {
			float sw = xl;
			xl = xr, xr = sw;
		}
		/* the pixel centres x + 0.5 in [xl, xr) */
		int xs = iceil(xl - 0.5f), xe = iceil(xr - 0.5f);
		if (xs < 0)
			xs = 0;
		if (xe > W)
			xe = W;
		if (xs >= xe)
			continue;
		int n = xe - xs;
		float dx = xs + 0.5f - x0, dy = yc - y0;
		float zv = v0->oow + zx * dx + zy * dy;
		p.z = sat(zv * ZONE);
		p.r = sat((v0->r + rx * dx + ry * dy) * 65536), p.dr = dr;
		p.g = sat((v0->g + gx * dx + gy * dy) * 65536), p.dg = dg;
		p.b = sat((v0->b + bx * dx + by * dy) * 65536), p.db = db;
		p.a = sat((v0->a + ax * dx + ay * dy) * 65536), p.da = da;
		chan(&p.r, &p.dr, n);
		chan(&p.g, &p.dg, n);
		chan(&p.b, &p.db, n);
		chan(&p.a, &p.da, n);
		p.oow = zv;
		if (t) {
			p.uow = u0 + ux * dx + uy * dy;
			p.vow = w0 + vx * dx + vy * dy;
		}
		span_any(key, &p, cbuf + y * W + xs, zbuf + y * W + xs, n);
	}
}

static void soft_tris(const struct dvtx *v, int n)
{
	for (int i = 0; i + 2 < n; i += 3)
		tri(&v[i], &v[i + 1], &v[i + 2]);
}

static void soft_swap(int vsync)
{
	(void)vsync;
	plat_present(cbuf, W, H);
}

/* The frame is in memory: reading it back is free */
static int soft_read(void)
{
	return 1;
}

static void soft_pixel(int x, int y, uint8_t rgb[3])
{
	uint32_t c = x >= 0 && y >= 0 && x < W && y < H ? cbuf[y * W + x] : 0;
	rgb[0] = (uint8_t)(c >> 16), rgb[1] = (uint8_t)(c >> 8), rgb[2] = (uint8_t)c;
}

static int soft_gamma(float g)
{
	(void)g;
	return 0;
}

const struct backend soft_backend = {
	"Software", soft_open, soft_close, soft_version, soft_clear, soft_tex_load, soft_tex_update, soft_state, soft_fog,
	soft_tris, soft_swap, soft_read, soft_pixel, soft_gamma, soft_res_ok,
};
