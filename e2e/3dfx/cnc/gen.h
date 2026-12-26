/*
 * Procedural asset & audio synthesizer for Commit Wars (wshcnc):
 *   - 7 complete mipmapped textures (HUD font, tactical ground, Token crystal, building armor,
 *     unit plating, coolant water, radial explosion/beam flare)
 *   - 26 sculpted 3D meshes (12 buildings + rotating radar/turret tops, Token Shard cluster,
 *     10 AI Agent hulls + rotating tank/buggy/juggernaut turrets + harvester crystal load)
 *   - Real-time 126 BPM industrial synth-rock RTS soundtrack + tactical announcer/weapon SFX
 * All math is freestanding Pentium-safe x87 (-march=pentium, no P6/CMOV/SSE, no libm/MSVCRT).
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_CNC_GEN_H
#define WSH_CNC_GEN_H

#define PI 3.14159265f
#define TAU 6.28318530f

/* --- Pentium-safe freestanding x87 math --- */
static double c_sin(double x)
{
	int k = (int)(x * (1.0 / 6.28318530717958647692));
	x -= k * 6.28318530717958647692;
	if (x > 3.14159265358979323846)
		x -= 6.28318530717958647692;
	if (x < -3.14159265358979323846)
		x += 6.28318530717958647692;
	double x2 = x * x, r = x, t = x;
	for (int i = 1; i <= 9; i++) {
		t *= -x2 / ((2 * i) * (2 * i + 1));
		r += t;
	}
	return r;
}
static float c_sinf(float x) { return (float)c_sin((double)x); }
static float c_cosf(float x) { return (float)c_sin((double)x + 1.57079632679489661923); }
static float c_fabsf(float x) { return x < 0.0f ? -x : x; }
static int c_abs(int x) { return x < 0 ? -x : x; }
static float c_sqrtf(float x)
{
	if (x <= 0.0f)
		return 0.0f;
#if defined(__i386__) || defined(__x86_64__)
	float r;
	__asm__("fsqrt" : "=t"(r) : "0"(x));
	return r;
#else
	float g = x > 1.0f ? x * 0.5f : 1.0f;
	for (int i = 0; i < 6; i++)
		g = 0.5f * (g + x / g);
	return g;
#endif
}
static float c_atan2f(float y, float x)
{
#if defined(__i386__) || defined(__x86_64__)
	float r;
	__asm__("fpatan" : "=t"(r) : "0"(x), "u"(y) : "st(1)");
	return r;
#else
	if (x == 0.0f && y == 0.0f)
		return 0.0f;
	float ay = c_fabsf(y) + 1e-10f, r, ang;
	if (x >= 0.0f) {
		r = (x - ay) / (x + ay);
		ang = 0.78539816f;
	} else {
		r = (x + ay) / (ay - x);
		ang = 2.35619449f;
	}
	ang += (0.1963f * r * r - 0.9817f) * r;
	return y < 0.0f ? -ang : ang;
#endif
}
#define sinf c_sinf
#define cosf c_cosf
#define sqrtf c_sqrtf
#define fabsf c_fabsf
#define atan2f c_atan2f
#define abs c_abs

static uint32_t rng_s = 0x434e4331U;
static uint32_t rnd(void)
{
	rng_s ^= rng_s << 13;
	rng_s ^= rng_s >> 17;
	rng_s ^= rng_s << 5;
	return rng_s;
}
static float rndf(void)
{
	return (rnd() & 0xffffff) * (1.0f / 16777216.0f);
}

static uint32_t hash2(int x, int y, uint32_t seed)
{
	uint32_t h = (uint32_t)x * 374761393U + (uint32_t)y * 668265263U + seed * 2246822519U;
	h = (h ^ (h >> 13)) * 1274126177U;
	return h ^ (h >> 16);
}

static float vnoise(float x, float y, int period, uint32_t seed)
{
	int ix = (int)(x + 4096.0f) - 4096;
	int iy = (int)(y + 4096.0f) - 4096;
	float fx = x - ix, fy = y - iy;
	fx = fx * fx * (3.0f - 2.0f * fx);
	fy = fy * fy * (3.0f - 2.0f * fy);
	int m = period - 1;
	float a = (hash2(ix & m, iy & m, seed) & 0xffff) * (1.0f / 65535.0f);
	float b = (hash2((ix + 1) & m, iy & m, seed) & 0xffff) * (1.0f / 65535.0f);
	float c = (hash2(ix & m, (iy + 1) & m, seed) & 0xffff) * (1.0f / 65535.0f);
	float d = (hash2((ix + 1) & m, (iy + 1) & m, seed) & 0xffff) * (1.0f / 65535.0f);
	return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy;
}

static float fbm_tile(int px, int py, int size, int base_p, int octaves, uint32_t seed)
{
	float sum = 0, amp = 0.5f;
	int p = base_p;
	for (int o = 0; o < octaves; o++) {
		sum += amp * vnoise((float)px * p / size, (float)py * p / size, p, seed + (uint32_t)o * 97U);
		amp *= 0.5f;
		p <<= 1;
	}
	return sum;
}

static uint8_t clamp8(int v)
{
	return (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
}
static uint32_t pack_argb(int a, int r, int g, int b)
{
	return ((uint32_t)clamp8(a) << 24) | ((uint32_t)clamp8(r) << 16) | ((uint32_t)clamp8(g) << 8) | clamp8(b);
}

static uint32_t mipbuf[256 * 256 * 4 / 3 + 16];

/* Complete mipmap chain down to 1x1 (required by OpenGL GL_LINEAR_MIPMAP_NEAREST and Glide) */
static int gen_mipmaps(uint32_t *buf, int size)
{
	int levels = 1;
	uint32_t *src = buf, *dst = buf + size * size;
	for (int s = size; s > 1; s >>= 1) {
		int h = s >> 1;
		for (int y = 0; y < h; y++) {
			for (int x = 0; x < h; x++) {
				uint32_t p0 = src[(y * 2) * s + (x * 2)];
				uint32_t p1 = src[(y * 2) * s + (x * 2 + 1)];
				uint32_t p2 = src[(y * 2 + 1) * s + (x * 2)];
				uint32_t p3 = src[(y * 2 + 1) * s + (x * 2 + 1)];
				uint32_t c = 0;
				for (int sh = 0; sh <= 24; sh += 8) {
					uint32_t avg = (((p0 >> sh) & 0xff) + ((p1 >> sh) & 0xff) +
							((p2 >> sh) & 0xff) + ((p3 >> sh) & 0xff) + 2) >> 2;
					c |= avg << sh;
				}
				dst[y * h + x] = c;
			}
		}
		src = dst;
		dst += h * h;
		levels++;
	}
	return levels;
}

static void build_textures(const struct backend *be)
{
	/* 0: TEX_FONT (128x128 ARGB shadowed pixel fonts: 5x7 in the upper half, 4x7 in the lower) */
	memset(mipbuf, 0, 128 * 128 * 4);
	for (int i = 0; i < 128; i++) {
		int narrow = i >> 6, cols = narrow ? 4 : 5;
		int gx = (i & 15) * 8, gy = (i >> 4) * 16;
		const uint8_t *gl = font_glyph(32 + (i & 63), narrow);
		for (int ry = 0; ry < 7; ry++) {
			for (int rx = 0; rx < cols; rx++) {
				if ((gl[ry] >> (cols - 1 - rx)) & 1) {
					int px = gx + 1 + rx, py = gy + 2 + ry;
					if (!mipbuf[(py + 1) * 128 + px + 1])
						mipbuf[(py + 1) * 128 + px + 1] = 0xe0000000U;
					mipbuf[py * 128 + px] = 0xffffffffU;
				}
			}
		}
	}
	be->tex_load(TEX_FONT, 128, 1, mipbuf, 1);

	/* 1: TEX_GROUND (256x256 mipmapped tactical soil/rock/regolith grain, vertex-tinted per biome) */
	for (int y = 0; y < 256; y++) {
		for (int x = 0; x < 256; x++) {
			float n1 = fbm_tile(x, y, 256, 8, 4, 101);
			float n2 = fbm_tile(x, y, 256, 32, 3, 211);
			float grit = ((hash2(x, y, 313) & 255) - 128) * (1.0f / 128.0f);
			int lum = 152 + (int)((n1 - 0.5f) * 68.0f + (n2 - 0.5f) * 40.0f + grit * 14.0f);
			/* Subtle tactical tile micro-grid */
			if ((x & 63) == 0 || (y & 63) == 0)
				lum -= 10;
			mipbuf[y * 256 + x] = pack_argb(255, lum + 3, lum + 2, lum - 3);
		}
	}
	be->tex_load(TEX_GROUND, 256, gen_mipmaps(mipbuf, 256), mipbuf, 0);

	/* 2: TEX_CRYSTAL (128x128 mipmapped faceted crystalline sheen for AI Token Shards & Gems) */
	for (int y = 0; y < 128; y++) {
		for (int x = 0; x < 128; x++) {
			float n1 = fbm_tile(x * 2, y, 128, 8, 3, 401);
			int facet = (((x + y * 2) >> 4) + ((x * 2 - y) >> 4)) & 3;
			int lum = 165 + facet * 22 + (int)((n1 - 0.5f) * 55.0f);
			mipbuf[y * 128 + x] = pack_argb(255, lum, lum, lum);
		}
	}
	be->tex_load(TEX_CRYSTAL, 128, gen_mipmaps(mipbuf, 128), mipbuf, 0);

	/* 3: TEX_BLDG (256x256 mipmapped server-rack louvers, steel plating, rivets & status seams) */
	for (int y = 0; y < 256; y++) {
		for (int x = 0; x < 256; x++) {
			float n = fbm_tile(x, y, 256, 16, 3, 509);
			int px = x & 63, py = y & 63;
			int seam = (px < 2 || py < 2 || px == 63 || py == 63);
			int vent = (px >= 14 && px <= 50 && py >= 16 && py <= 48 && (py & 3) == 0);
			int lum = 176 + (int)((n - 0.5f) * 36.0f);
			if (seam)
				lum -= 52;
			else if (px == 3 || py == 3)
				lum += 24;
			if (vent)
				lum -= 46;
			mipbuf[y * 256 + x] = pack_argb(255, lum, lum + 2, lum + 5);
		}
	}
	be->tex_load(TEX_BLDG, 256, gen_mipmaps(mipbuf, 256), mipbuf, 0);

	/* 4: TEX_UNIT (128x128 mipmapped armored hull plates & tread ribs) */
	for (int y = 0; y < 128; y++) {
		for (int x = 0; x < 128; x++) {
			float n = fbm_tile(x, y, 128, 8, 3, 617);
			int seam = ((x & 31) == 0 || (y & 31) == 0);
			int lum = 180 + (int)((n - 0.5f) * 40.0f) - (seam ? 44 : 0);
			mipbuf[y * 128 + x] = pack_argb(255, lum, lum, lum + 3);
		}
	}
	be->tex_load(TEX_UNIT, 128, gen_mipmaps(mipbuf, 128), mipbuf, 0);

	/* 5: TEX_WATER (128x128 mipmapped shimmering data-coolant river ripples) */
	for (int y = 0; y < 128; y++) {
		for (int x = 0; x < 128; x++) {
			float n1 = fbm_tile(x, y, 128, 4, 4, 709);
			float n2 = fbm_tile(x + 29, y + 43, 128, 8, 3, 733);
			float d = fabsf(n1 - n2);
			float spec = 1.0f - d * 3.4f;
			if (spec < 0.0f)
				spec = 0.0f;
			int r = 34 + (int)(n1 * 32.0f + spec * spec * 120.0f);
			int g = 92 + (int)(n1 * 56.0f + spec * spec * 135.0f);
			int b = 158 + (int)(n1 * 64.0f + spec * spec * 95.0f);
			mipbuf[y * 128 + x] = pack_argb(255, r, g, b);
		}
	}
	be->tex_load(TEX_WATER, 128, gen_mipmaps(mipbuf, 128), mipbuf, 0);

	/* 6: TEX_FLARE (64x64 ARGB soft radial plasma/explosion/laser glow) */
	for (int y = 0; y < 64; y++) {
		for (int x = 0; x < 64; x++) {
			float dx = (x - 31.5f) * (1.0f / 31.5f);
			float dy = (y - 31.5f) * (1.0f / 31.5f);
			float d = sqrtf(dx * dx + dy * dy);
			float core = d < 1.0f ? (1.0f - d) : 0.0f;
			float a = core * core * (1.35f - 0.35f * core);
			if (a > 1.0f)
				a = 1.0f;
			int c = 205 + (int)(core * 50.0f);
			mipbuf[y * 64 + x] = pack_argb((int)(a * 255.0f), c, c, c);
		}
	}
	be->tex_load(TEX_FLARE, 64, 1, mipbuf, 1);
}

/* --- Sculpted 3D RTS Buildings, Turrets, Crystals & AI Agent Meshes --- */
enum {
	MESH_SHARDS = 0,
	/* Buildings */
	MESH_HUB = 1,
	MESH_RACK = 2,
	MESH_REFINERY = 3,
	MESH_SILO = 4,
	MESH_CLI = 5,
	MESH_FOUNDRY = 6,
	MESH_RADAR_BASE = 7,
	MESH_RADAR_DISH = 8,
	MESH_LAB = 9,
	MESH_TURRET_BASE = 10,
	MESH_TURRET_GUN = 11,
	MESH_SPIRE = 12,
	MESH_COIL = 13,
	MESH_WALL = 14,
	/* Units & Rotating Vehicle Turrets */
	MESH_INIT_RIG = 15,
	MESH_BOT = 16,
	MESH_SAPPER = 17,
	MESH_ENGINEER = 18,
	MESH_HARVESTER = 19,
	MESH_HOPPER_LOAD = 20,
	MESH_BUGGY = 21,
	MESH_BUGGY_GUN = 22,
	MESH_TANK = 23,
	MESH_TANK_TURRET = 24,
	MESH_ARTY = 25,
	MESH_JUGGERNAUT = 26,
	MESH_JUGGERNAUT_TURRET = 27,
	MESH_STEALTH = 28,
	MESH_SAM = 29,
	MESH_ORBITER = 30,
	MESH_GATE = 31,
	MESH_COUNT = 32,
};

enum { MFLAG_NONE = 0, MFLAG_TEAM = 1, MFLAG_GLOW = 2 };

struct mtri {
	float v[3][3];
	float u[3], t[3];
	uint8_t r, g, b, flags;
};

struct mesh_span {
	int first, count;
};

#define MAX_MTRIS 4096
static struct mtri mtris[MAX_MTRIS];
static int n_mtris;
static struct mesh_span meshes[MESH_COUNT];

static void m_tri(const float a[3], const float b[3], const float c[3], uint32_t rgb, uint8_t flags)
{
	if (n_mtris >= MAX_MTRIS)
		return;
	float ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
	float vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
	float nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
	float nl = sqrtf(nx * nx + ny * ny + nz * nz);
	float shade = 0.85f;
	if (nl > 1e-6f && !(flags & MFLAG_GLOW)) {
		nx /= nl, ny /= nl, nz /= nl;
		/* Crisp directional sunlight from upper-SW so camera-facing (+Z) 3D faces pop! */
		float d = -nx * 0.42f + ny * 0.78f + nz * 0.46f;
		shade = 0.56f + 0.44f * (d < -0.45f ? -0.45f : d);
	} else if (flags & MFLAG_GLOW) {
		shade = 1.0f;
	}
	struct mtri *t = &mtris[n_mtris++];
	for (int k = 0; k < 3; k++) {
		const float *p = k == 0 ? a : k == 1 ? b : c;
		t->v[k][0] = p[0], t->v[k][1] = p[1], t->v[k][2] = p[2];
		t->u[k] = (p[0] + p[2]) * 0.14f + 0.5f;
		t->t[k] = p[1] * 0.16f + 0.5f;
	}
	t->r = clamp8((int)(((rgb >> 16) & 0xff) * shade));
	t->g = clamp8((int)(((rgb >> 8) & 0xff) * shade));
	t->b = clamp8((int)((rgb & 0xff) * shade));
	t->flags = flags;
}

static void m_quad(const float a[3], const float b[3], const float c[3], const float d[3], uint32_t rgb, uint8_t flags)
{
	m_tri(a, b, c, rgb, flags);
	m_tri(a, c, d, rgb, flags);
}

static void m_box(float cx, float cy, float cz, float hx, float hy, float hz, uint32_t rgb, uint8_t flags)
{
	float p[8][3] = {
		{cx - hx, cy - hy, cz - hz}, {cx + hx, cy - hy, cz - hz},
		{cx + hx, cy + hy, cz - hz}, {cx - hx, cy + hy, cz - hz},
		{cx - hx, cy - hy, cz + hz}, {cx + hx, cy - hy, cz + hz},
		{cx + hx, cy + hy, cz + hz}, {cx - hx, cy + hy, cz + hz},
	};
	static const uint8_t f[6][4] = {
		{4, 5, 6, 7}, {1, 0, 3, 2}, {0, 4, 7, 3},
		{5, 1, 2, 6}, {3, 7, 6, 2}, {0, 1, 5, 4},
	};
	for (int i = 0; i < 6; i++)
		m_quad(p[f[i][0]], p[f[i][1]], p[f[i][2]], p[f[i][3]], rgb, flags);
}

static void m_frustum(float cx, float y0, float y1, float cz, float r0, float r1, int sides, uint32_t rgb, uint8_t flags)
{
	for (int i = 0; i < sides; i++) {
		float a0 = i * (TAU / sides), a1 = (i + 1) * (TAU / sides);
		float c0 = cosf(a0), s0 = sinf(a0), c1 = cosf(a1), s1 = sinf(a1);
		float p0[3] = {cx + c0 * r0, y0, cz + s0 * r0};
		float p1[3] = {cx + c1 * r0, y0, cz + s1 * r0};
		float p2[3] = {cx + c1 * r1, y1, cz + s1 * r1};
		float p3[3] = {cx + c0 * r1, y1, cz + s0 * r1};
		m_quad(p0, p1, p2, p3, rgb, flags);
		if (r1 > 0.02f) {
			float top[3] = {cx, y1, cz};
			m_tri(top, p3, p2, rgb, flags);
		}
	}
}

static void m_crystal(float cx, float cy, float cz, float r, float h, int sides, uint32_t rgb, uint8_t flags)
{
	float top[3] = {cx, cy + h, cz}, bot[3] = {cx, cy - h * 0.4f, cz};
	for (int i = 0; i < sides; i++) {
		float a0 = i * (TAU / sides), a1 = (i + 1) * (TAU / sides);
		float m0[3] = {cx + cosf(a0) * r, cy, cz + sinf(a0) * r};
		float m1[3] = {cx + cosf(a1) * r, cy, cz + sinf(a1) * r};
		m_tri(m0, m1, top, rgb, flags);
		m_tri(m1, m0, bot, rgb, flags);
	}
}

/* Horizontal barrel/tube along +Z (for tank cannons, rockets, crane booms) */
static void m_barrel(float cx, float cy, float z0, float z1, float r, uint32_t rgb, uint8_t flags)
{
	m_box(cx, cy, (z0 + z1) * 0.5f, r, r, (z1 - z0) * 0.5f, rgb, flags);
}

static void begin_mesh(int id) { meshes[id].first = n_mtris; }
static void end_mesh(int id) { meshes[id].count = n_mtris - meshes[id].first; }

static void build_meshes(void)
{
	n_mtris = 0;

	/* 0: MESH_SHARDS — Multi-crystal AI Token Shard cluster (tinted cyan or gold at draw time) */
	begin_mesh(MESH_SHARDS);
	m_frustum(0.0f, 0.0f, 3.6f, 0.0f, 0.95f, 0.08f, 5, 0xffffff, MFLAG_GLOW);
	m_frustum(-1.3f, 0.0f, 2.5f, 0.8f, 0.72f, 0.06f, 5, 0xd8f8ff, MFLAG_GLOW);
	m_frustum(1.2f, 0.0f, 2.8f, -0.7f, 0.78f, 0.06f, 5, 0xe8ffff, MFLAG_GLOW);
	m_frustum(0.5f, 0.0f, 2.0f, 1.3f, 0.62f, 0.05f, 5, 0xc8f0ff, MFLAG_GLOW);
	m_frustum(-0.9f, 0.0f, 1.9f, -1.2f, 0.58f, 0.05f, 5, 0xc8f0ff, MFLAG_GLOW);
	end_mesh(MESH_SHARDS);

	/* 1: MESH_HUB — Main Branch Hub (3x3 tiles = ~27x27 world units, base yard) */
	begin_mesh(MESH_HUB);
	m_box(0.0f, 0.5f, 0.0f, 12.2f, 0.5f, 12.2f, 0x58606c, 0);              /* concrete pad */
	m_box(-3.2f, 3.8f, -2.0f, 7.2f, 2.8f, 7.6f, 0xb8c2d0, 0);              /* main command hall */
	m_box(-3.2f, 6.9f, -2.0f, 6.2f, 0.45f, 6.6f, 0xffffff, MFLAG_TEAM);    /* faction roof plate */
	m_box(5.8f, 2.6f, 3.5f, 4.2f, 1.6f, 5.5f, 0x86909e, 0);                /* sub-bay */
	m_crystal(-3.2f, 9.2f, -2.0f, 1.8f, 2.1f, 6, 0x50f4ff, MFLAG_GLOW);    /* glowing repo core */
	m_box(7.2f, 5.2f, -6.5f, 0.9f, 4.5f, 0.9f, 0xe8b838, 0);               /* yellow gantry mast */
	m_box(4.2f, 9.4f, -6.5f, 4.2f, 0.55f, 0.65f, 0xe8b838, 0);             /* crane boom */
	end_mesh(MESH_HUB);

	/* 2: MESH_RACK — GPU Rack (2x2 tiles = ~18x18 world units, Power Plant) */
	begin_mesh(MESH_RACK);
	m_box(0.0f, 0.45f, 0.0f, 8.2f, 0.45f, 8.2f, 0x525864, 0);
	m_box(-3.4f, 4.8f, -0.8f, 3.1f, 4.0f, 5.6f, 0x98a4b4, 0);              /* blade tower L */
	m_box(3.4f, 4.8f, -0.8f, 3.1f, 4.0f, 5.6f, 0x98a4b4, 0);               /* blade tower R */
	m_box(-3.4f, 9.1f, -0.8f, 2.6f, 0.35f, 4.8f, 0xffffff, MFLAG_TEAM);
	m_box(3.4f, 9.1f, -0.8f, 2.6f, 0.35f, 4.8f, 0xffffff, MFLAG_TEAM);
	m_box(-3.4f, 5.0f, 4.9f, 2.0f, 2.8f, 0.2f, 0x38f4b8, MFLAG_GLOW);      /* glowing GPU LED rack */
	m_box(3.4f, 5.0f, 4.9f, 2.0f, 2.8f, 0.2f, 0x38f4b8, MFLAG_GLOW);
	m_frustum(0.0f, 0.9f, 6.2f, -4.5f, 2.2f, 1.6f, 8, 0x747e8c, 0);        /* coolant condenser */
	end_mesh(MESH_RACK);

	/* 3: MESH_REFINERY — Token Refinery (3x2 / 3x3 pad with south unloading bay) */
	begin_mesh(MESH_REFINERY);
	m_box(0.0f, 0.45f, 0.0f, 12.0f, 0.45f, 11.5f, 0x585e6a, 0);
	m_box(0.0f, 0.75f, 5.8f, 6.5f, 0.25f, 4.6f, 0xd8a428, 0);              /* hazard-yellow dock pad */
	m_box(0.0f, 4.4f, -3.4f, 9.6f, 3.6f, 5.2f, 0xa8b2c0, 0);               /* processing hall */
	m_box(0.0f, 8.3f, -3.4f, 8.6f, 0.45f, 4.4f, 0xffffff, MFLAG_TEAM);
	m_frustum(-7.2f, 1.0f, 12.2f, -4.5f, 1.8f, 1.3f, 8, 0x7e8896, 0);      /* twin refinery stacks */
	m_frustum(7.2f, 1.0f, 12.2f, -4.5f, 1.8f, 1.3f, 8, 0x7e8896, 0);
	m_box(0.0f, 2.8f, 2.0f, 4.2f, 2.0f, 0.5f, 0x38f4d0, MFLAG_GLOW);       /* glowing token hopper */
	end_mesh(MESH_REFINERY);

	/* 4: MESH_SILO — Context Token Silo (1x1 tile) */
	begin_mesh(MESH_SILO);
	m_box(0.0f, 0.4f, 0.0f, 4.0f, 0.4f, 4.0f, 0x565c68, 0);
	m_frustum(0.0f, 0.8f, 6.8f, 0.0f, 3.2f, 2.9f, 8, 0xb4beca, 0);
	m_frustum(0.0f, 6.8f, 8.4f, 0.0f, 2.9f, 0.6f, 8, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 4.2f, 3.05f, 1.2f, 1.8f, 0.2f, 0x48f4c8, MFLAG_GLOW);
	end_mesh(MESH_SILO);

	/* 5: MESH_CLI — Prompt CLI Barracks (2x2 tiles) */
	begin_mesh(MESH_CLI);
	m_box(0.0f, 0.45f, 0.0f, 8.0f, 0.45f, 8.0f, 0x545a66, 0);
	m_box(0.0f, 3.4f, -1.2f, 6.8f, 2.6f, 5.4f, 0xa8b2c2, 0);
	m_box(0.0f, 6.3f, -1.2f, 6.0f, 0.45f, 4.6f, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 2.6f, 4.3f, 3.2f, 2.0f, 0.3f, 0x30f898, MFLAG_GLOW);       /* glowing CLI prompt door */
	m_frustum(4.6f, 6.0f, 11.4f, -3.5f, 0.35f, 0.08f, 5, 0xd0dae8, 0);     /* comm antenna */
	end_mesh(MESH_CLI);

	/* 6: MESH_FOUNDRY — Agent Foundry / vehicle factory (3x3 tiles) */
	begin_mesh(MESH_FOUNDRY);
	m_box(0.0f, 0.5f, 0.0f, 12.2f, 0.5f, 12.2f, 0x565c68, 0);
	m_box(0.0f, 4.8f, -1.5f, 10.4f, 4.0f, 8.8f, 0xa8b2c0, 0);
	m_box(-5.2f, 9.3f, -1.5f, 4.6f, 0.65f, 8.0f, 0xffffff, MFLAG_TEAM);    /* sawtooth factory roof */
	m_box(5.2f, 9.3f, -1.5f, 4.6f, 0.65f, 8.0f, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 3.2f, 7.4f, 5.4f, 2.7f, 0.35f, 0x2c323c, 0);               /* wide vehicle bay door */
	m_box(0.0f, 6.2f, 7.5f, 5.8f, 0.45f, 0.45f, 0xf0bc30, MFLAG_GLOW);     /* hazard bay header */
	m_frustum(-8.2f, 8.5f, 13.8f, -6.5f, 1.15f, 0.9f, 6, 0x707884, 0);
	m_frustum(-8.2f, 8.5f, 13.8f, -2.5f, 1.15f, 0.9f, 6, 0x707884, 0);
	end_mesh(MESH_FOUNDRY);

	/* 7 & 8: MESH_RADAR_BASE + MESH_RADAR_DISH — Observability Array (2x2 tiles) */
	begin_mesh(MESH_RADAR_BASE);
	m_box(0.0f, 0.45f, 0.0f, 8.0f, 0.45f, 8.0f, 0x545a66, 0);
	m_box(0.0f, 3.2f, 0.0f, 6.4f, 2.4f, 6.4f, 0xa8b4c4, 0);
	m_box(0.0f, 5.9f, 0.0f, 5.4f, 0.4f, 5.4f, 0xffffff, MFLAG_TEAM);
	m_frustum(0.0f, 6.2f, 8.8f, 0.0f, 1.4f, 0.8f, 6, 0x788290, 0);
	end_mesh(MESH_RADAR_BASE);

	begin_mesh(MESH_RADAR_DISH);
	m_box(0.0f, 1.4f, 0.0f, 4.8f, 2.2f, 0.45f, 0xdce6f4, 0);               /* wide radar dish */
	m_box(0.0f, 1.4f, 0.55f, 3.8f, 0.45f, 0.2f, 0xffffff, MFLAG_TEAM);
	m_barrel(0.0f, 1.4f, 0.4f, 2.8f, 0.22f, 0x50f4ff, MFLAG_GLOW);         /* feed horn */
	end_mesh(MESH_RADAR_DISH);

	/* 9: MESH_LAB — Weight Lab / Tech Center (2x2 tiles) */
	begin_mesh(MESH_LAB);
	m_box(0.0f, 0.45f, 0.0f, 8.4f, 0.45f, 8.4f, 0x545a68, 0);
	m_box(0.0f, 3.0f, 0.0f, 6.8f, 2.2f, 6.8f, 0xb8c4d4, 0);
	m_frustum(0.0f, 5.2f, 10.6f, 0.0f, 5.4f, 1.8f, 8, 0xffffff, MFLAG_TEAM);
	m_crystal(0.0f, 12.6f, 0.0f, 1.65f, 2.2f, 6, 0x68f8ff, MFLAG_GLOW);
	m_frustum(-6.2f, 0.8f, 8.8f, -6.2f, 0.9f, 0.5f, 6, 0x8692a2, 0);
	m_frustum(6.2f, 0.8f, 8.8f, -6.2f, 0.9f, 0.5f, 6, 0x8692a2, 0);
	m_frustum(-6.2f, 0.8f, 8.8f, 6.2f, 0.9f, 0.5f, 6, 0x8692a2, 0);
	m_frustum(6.2f, 0.8f, 8.8f, 6.2f, 0.9f, 0.5f, 6, 0x8692a2, 0);
	end_mesh(MESH_LAB);

	/* 10 & 11: MESH_TURRET_BASE + MESH_TURRET_GUN — Guardrail Turret (1x1 tile) */
	begin_mesh(MESH_TURRET_BASE);
	m_frustum(0.0f, 0.0f, 2.8f, 0.0f, 3.8f, 2.6f, 8, 0x7a8290, 0);
	end_mesh(MESH_TURRET_BASE);

	begin_mesh(MESH_TURRET_GUN);
	m_box(0.0f, 1.1f, -0.3f, 2.1f, 1.1f, 2.2f, 0xffffff, MFLAG_TEAM);
	m_barrel(-0.75f, 1.2f, 1.2f, 5.0f, 0.28f, 0xc8d2e0, 0);
	m_barrel(0.75f, 1.2f, 1.2f, 5.0f, 0.28f, 0xc8d2e0, 0);
	end_mesh(MESH_TURRET_GUN);

	/* 12: MESH_SPIRE — Alignment Spire (Frontier signature laser tower) */
	begin_mesh(MESH_SPIRE);
	m_box(0.0f, 0.5f, 0.0f, 4.0f, 0.5f, 4.0f, 0x586070, 0);
	m_frustum(0.0f, 1.0f, 12.8f, 0.0f, 2.6f, 0.65f, 4, 0x2c384c, 0);
	m_box(0.0f, 5.5f, 0.0f, 1.85f, 0.35f, 1.85f, 0xffffff, MFLAG_TEAM);
	m_crystal(0.0f, 14.2f, 0.0f, 1.35f, 1.9f, 6, 0x58f8ff, MFLAG_GLOW);
	end_mesh(MESH_SPIRE);

	/* 13: MESH_COIL — Overclock Coil (Syndicate signature lightning tower) */
	begin_mesh(MESH_COIL);
	m_frustum(0.0f, 0.0f, 3.0f, 0.0f, 3.8f, 2.4f, 8, 0x4e525c, 0);
	m_frustum(0.0f, 3.0f, 12.4f, 0.0f, 0.95f, 0.45f, 6, 0x8e96a4, 0);
	m_frustum(0.0f, 5.2f, 5.7f, 0.0f, 2.4f, 2.4f, 8, 0xd87c38, 0);         /* copper inductor rings */
	m_frustum(0.0f, 7.8f, 8.3f, 0.0f, 2.0f, 2.0f, 8, 0xd87c38, 0);
	m_frustum(0.0f, 10.2f, 10.7f, 0.0f, 1.6f, 1.6f, 8, 0xffffff, MFLAG_TEAM);
	m_crystal(0.0f, 13.4f, 0.0f, 1.45f, 1.45f, 8, 0xff6848, MFLAG_GLOW);
	end_mesh(MESH_COIL);

	/* 14: MESH_WALL — Airgap Wall (1x1 tile) */
	begin_mesh(MESH_WALL);
	m_box(0.0f, 2.1f, 0.0f, 4.4f, 2.1f, 4.4f, 0x9aa2b0, 0);
	m_box(0.0f, 4.35f, 0.0f, 3.6f, 0.25f, 3.6f, 0xffffff, MFLAG_TEAM);
	end_mesh(MESH_WALL);

	/* 15: MESH_INIT_RIG — Init Rig (mobile base vehicle) */
	begin_mesh(MESH_INIT_RIG);
	m_box(-2.6f, 1.1f, 0.0f, 0.8f, 1.1f, 4.4f, 0x383c44, 0);
	m_box(2.6f, 1.1f, 0.0f, 0.8f, 1.1f, 4.4f, 0x383c44, 0);
	m_box(0.0f, 2.6f, -0.8f, 2.8f, 1.6f, 3.6f, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 2.4f, 3.6f, 2.4f, 1.3f, 1.4f, 0xb8c4d4, 0);
	m_crystal(0.0f, 4.8f, -0.8f, 1.1f, 1.1f, 6, 0x58f8ff, MFLAG_GLOW);
	end_mesh(MESH_INIT_RIG);

	/* 16: MESH_BOT — Autocomplete Bot (Fast scout / pulse infantry) */
	begin_mesh(MESH_BOT);
	m_box(-0.55f, 0.8f, 0.0f, 0.28f, 0.8f, 0.35f, 0x5e6674, 0);
	m_box(0.55f, 0.8f, 0.0f, 0.28f, 0.8f, 0.35f, 0x5e6674, 0);
	m_box(0.0f, 2.1f, 0.0f, 0.85f, 0.85f, 0.62f, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 3.3f, 0.05f, 0.58f, 0.48f, 0.55f, 0xd0dae8, 0);
	m_box(0.0f, 3.35f, 0.62f, 0.42f, 0.16f, 0.08f, 0x48f8ff, MFLAG_GLOW);
	m_barrel(0.85f, 2.1f, 0.2f, 2.1f, 0.16f, 0x8e98a8, 0);
	end_mesh(MESH_BOT);

	/* 17: MESH_SAPPER — Regex Sapper (Anti-armor rocket bot) */
	begin_mesh(MESH_SAPPER);
	m_box(-0.6f, 0.85f, 0.0f, 0.32f, 0.85f, 0.38f, 0x525864, 0);
	m_box(0.6f, 0.85f, 0.0f, 0.32f, 0.85f, 0.38f, 0x525864, 0);
	m_box(0.0f, 2.2f, 0.0f, 0.95f, 0.9f, 0.68f, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 3.45f, 0.0f, 0.62f, 0.50f, 0.58f, 0xb8c2d0, 0);
	m_barrel(0.95f, 3.25f, -0.9f, 2.4f, 0.34f, 0xd8a434, 0);               /* shoulder rocket tube */
	end_mesh(MESH_SAPPER);

	/* 18: MESH_ENGINEER — Merge Engineer (Captures enemy buildings / repairs own) */
	begin_mesh(MESH_ENGINEER);
	m_box(-0.5f, 0.8f, 0.0f, 0.26f, 0.8f, 0.32f, 0x606876, 0);
	m_box(0.5f, 0.8f, 0.0f, 0.26f, 0.8f, 0.32f, 0x606876, 0);
	m_box(0.0f, 2.1f, 0.0f, 0.82f, 0.82f, 0.58f, 0xf4f8ff, 0);
	m_box(0.0f, 3.35f, 0.0f, 0.66f, 0.48f, 0.66f, 0xf8c830, MFLAG_GLOW);   /* bright gold hard-hat */
	m_box(0.95f, 1.75f, 0.3f, 0.22f, 0.52f, 0.62f, 0xffffff, MFLAG_TEAM);  /* merge toolkit */
	end_mesh(MESH_ENGINEER);

	/* 19 & 20: MESH_HARVESTER + MESH_HOPPER_LOAD — Scraper Rig (Token Harvester) */
	begin_mesh(MESH_HARVESTER);
	m_box(-2.35f, 1.05f, 0.0f, 0.72f, 1.05f, 3.8f, 0x363a42, 0);           /* heavy caterpillar treads */
	m_box(2.35f, 1.05f, 0.0f, 0.72f, 1.05f, 3.8f, 0x363a42, 0);
	m_box(0.0f, 2.1f, 1.5f, 2.2f, 1.25f, 1.9f, 0xffffff, MFLAG_TEAM);      /* armored cab */
	m_box(0.0f, 1.65f, -1.6f, 2.3f, 0.95f, 2.0f, 0x7c8694, 0);             /* rear crystal hopper bed */
	m_box(-1.55f, 0.95f, 4.1f, 0.35f, 0.55f, 1.15f, 0xe8b428, 0);          /* front mining claws */
	m_box(1.55f, 0.95f, 4.1f, 0.35f, 0.55f, 1.15f, 0xe8b428, 0);
	end_mesh(MESH_HARVESTER);

	begin_mesh(MESH_HOPPER_LOAD);
	m_crystal(0.0f, 2.9f, -1.6f, 1.6f, 1.4f, 6, 0x40f8c8, MFLAG_GLOW);
	end_mesh(MESH_HOPPER_LOAD);

	/* 21 & 22: MESH_BUGGY + MESH_BUGGY_GUN — Hotfix Buggy */
	begin_mesh(MESH_BUGGY);
	m_box(-1.55f, 0.75f, 1.4f, 0.42f, 0.75f, 0.85f, 0x32363e, 0);
	m_box(1.55f, 0.75f, 1.4f, 0.42f, 0.75f, 0.85f, 0x32363e, 0);
	m_box(-1.55f, 0.75f, -1.4f, 0.42f, 0.75f, 0.85f, 0x32363e, 0);
	m_box(1.55f, 0.75f, -1.4f, 0.42f, 0.75f, 0.85f, 0x32363e, 0);
	m_box(0.0f, 1.35f, 0.0f, 1.35f, 0.68f, 2.45f, 0xffffff, MFLAG_TEAM);
	end_mesh(MESH_BUGGY);

	begin_mesh(MESH_BUGGY_GUN);
	m_box(0.0f, 0.45f, -0.2f, 0.65f, 0.45f, 0.75f, 0xb8c4d2, 0);
	m_barrel(0.0f, 0.55f, 0.3f, 2.6f, 0.18f, 0xd8e2ee, 0);
	end_mesh(MESH_BUGGY_GUN);

	/* 23 & 24: MESH_TANK + MESH_TANK_TURRET — Refactor Tank (Main Battle Tank) */
	begin_mesh(MESH_TANK);
	m_box(-1.95f, 0.90f, 0.0f, 0.62f, 0.90f, 3.1f, 0x383c44, 0);
	m_box(1.95f, 0.90f, 0.0f, 0.62f, 0.90f, 3.1f, 0x383c44, 0);
	m_box(0.0f, 1.45f, 0.0f, 1.75f, 0.72f, 2.85f, 0xffffff, MFLAG_TEAM);
	end_mesh(MESH_TANK);

	begin_mesh(MESH_TANK_TURRET);
	m_box(0.0f, 0.68f, -0.35f, 1.35f, 0.62f, 1.55f, 0xc8d2e0, 0);
	m_box(0.0f, 1.32f, -0.35f, 1.05f, 0.12f, 1.15f, 0xffffff, MFLAG_TEAM);
	m_barrel(0.0f, 0.68f, 1.0f, 4.4f, 0.26f, 0xd8e2f0, 0);
	end_mesh(MESH_TANK_TURRET);

	/* 25: MESH_ARTY — Prompt Injector (Long-range Siege Artillery) */
	begin_mesh(MESH_ARTY);
	m_box(-1.85f, 0.85f, 0.0f, 0.58f, 0.85f, 2.9f, 0x383c44, 0);
	m_box(1.85f, 0.85f, 0.0f, 0.58f, 0.85f, 2.9f, 0x383c44, 0);
	m_box(0.0f, 1.45f, -0.4f, 1.65f, 0.68f, 2.5f, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 2.4f, -1.2f, 1.15f, 0.85f, 1.25f, 0x9aa4b4, 0);
	/* Angled siege mortar tube */
	{
		float a0[3] = {-0.32f, 2.4f, -0.6f}, a1[3] = {0.32f, 2.4f, -0.6f};
		float a2[3] = {0.28f, 4.9f, 3.6f}, a3[3] = {-0.28f, 4.9f, 3.6f};
		float b0[3] = {-0.32f, 3.0f, -0.9f}, b1[3] = {0.32f, 3.0f, -0.9f};
		float b2[3] = {0.28f, 5.45f, 3.3f}, b3[3] = {-0.28f, 5.45f, 3.3f};
		m_quad(b0, b1, b2, b3, 0xd8e2f0, 0);
		m_quad(a1, a0, a3, a2, 0x98a2b0, 0);
		m_quad(a0, b0, b3, a3, 0xb8c2d0, 0);
		m_quad(b1, a1, a2, b2, 0xb8c2d0, 0);
	}
	end_mesh(MESH_ARTY);

	/* 26 & 27: MESH_JUGGERNAUT + MESH_JUGGERNAUT_TURRET — Opus Juggernaut (Frontier Tier 3 Heavy Tank) */
	begin_mesh(MESH_JUGGERNAUT);
	m_box(-2.55f, 1.05f, 1.9f, 0.75f, 1.05f, 1.85f, 0x343840, 0);          /* quad treads! */
	m_box(2.55f, 1.05f, 1.9f, 0.75f, 1.05f, 1.85f, 0x343840, 0);
	m_box(-2.55f, 1.05f, -1.9f, 0.75f, 1.05f, 1.85f, 0x343840, 0);
	m_box(2.55f, 1.05f, -1.9f, 0.75f, 1.05f, 1.85f, 0x343840, 0);
	m_box(0.0f, 1.75f, 0.0f, 2.35f, 0.95f, 3.85f, 0xffffff, MFLAG_TEAM);
	end_mesh(MESH_JUGGERNAUT);

	begin_mesh(MESH_JUGGERNAUT_TURRET);
	m_box(0.0f, 0.95f, -0.4f, 1.85f, 0.85f, 2.15f, 0xd8e2f0, 0);
	m_box(-2.15f, 1.15f, -0.5f, 0.45f, 0.65f, 1.35f, 0xffffff, MFLAG_TEAM); /* twin missile pods */
	m_box(2.15f, 1.15f, -0.5f, 0.45f, 0.65f, 1.35f, 0xffffff, MFLAG_TEAM);
	m_barrel(-0.68f, 0.95f, 1.4f, 5.5f, 0.32f, 0xe4eefc, 0);               /* twin heavy barrels */
	m_barrel(0.68f, 0.95f, 1.4f, 5.5f, 0.32f, 0xe4eefc, 0);
	end_mesh(MESH_JUGGERNAUT_TURRET);

	/* 28: MESH_STEALTH — Quantized Raider (Syndicate Tier 3 Cloaking Tank) */
	begin_mesh(MESH_STEALTH);
	m_box(-1.85f, 0.75f, 0.0f, 0.52f, 0.75f, 3.1f, 0x2c3038, 0);
	m_box(1.85f, 0.75f, 0.0f, 0.52f, 0.75f, 3.1f, 0x2c3038, 0);
	m_frustum(0.0f, 0.85f, 2.05f, 0.0f, 2.2f, 1.05f, 6, 0xffffff, MFLAG_TEAM);
	m_barrel(-0.55f, 1.65f, 0.5f, 4.1f, 0.20f, 0xff6858, MFLAG_GLOW);
	m_barrel(0.55f, 1.65f, 0.5f, 4.1f, 0.20f, 0xff6858, MFLAG_GLOW);
	end_mesh(MESH_STEALTH);

	/* 29: MESH_SAM — Packet Filter SAM (anti-air battery) */
	begin_mesh(MESH_SAM);
	m_box(0.0f, 0.45f, 0.0f, 2.1f, 0.45f, 2.1f, 0x586070, 0);
	m_frustum(0.0f, 0.9f, 3.4f, 0.0f, 1.35f, 0.85f, 6, 0xffffff, MFLAG_TEAM);
	m_box(0.0f, 4.2f, 0.0f, 1.1f, 0.55f, 1.1f, 0xa8b4c4, 0);
	m_barrel(-0.55f, 4.6f, 0.2f, 3.6f, 0.22f, 0x58ff98, MFLAG_GLOW);
	m_barrel(0.55f, 4.6f, 0.2f, 3.6f, 0.22f, 0x58ff98, MFLAG_GLOW);
	m_crystal(0.0f, 5.4f, 0.0f, 0.55f, 0.7f, 6, 0x48f8ff, MFLAG_GLOW);
	end_mesh(MESH_SAM);

	/* 30: MESH_ORBITER — Inference Orbiter (flying scout / raider) */
	begin_mesh(MESH_ORBITER);
	m_box(0.0f, 0.55f, 0.0f, 2.4f, 0.35f, 1.1f, 0xffffff, MFLAG_TEAM);   /* fuselage */
	m_box(0.0f, 0.95f, -0.2f, 1.1f, 0.35f, 0.85f, 0xc8d4e4, 0);          /* cockpit canopy */
	m_box(-2.6f, 0.45f, 0.0f, 1.35f, 0.12f, 0.55f, 0x6a7484, 0);         /* stub wings */
	m_box(2.6f, 0.45f, 0.0f, 1.35f, 0.12f, 0.55f, 0x6a7484, 0);
	m_crystal(0.0f, -0.35f, 0.0f, 0.7f, 0.45f, 6, 0x48f8ff, MFLAG_GLOW); /* underside thruster glow */
	m_barrel(0.0f, 0.55f, 0.9f, 2.2f, 0.16f, 0xd8e4f4, 0);
	end_mesh(MESH_ORBITER);

	/* 31: MESH_GATE — Firewall Gate (opens for allies, blocks enemies) */
	begin_mesh(MESH_GATE);
	m_box(-3.2f, 2.2f, 0.0f, 1.0f, 2.2f, 4.2f, 0x8a929e, 0); /* left pillar */
	m_box(3.2f, 2.2f, 0.0f, 1.0f, 2.2f, 4.2f, 0x8a929e, 0);  /* right pillar */
	m_box(0.0f, 4.6f, 0.0f, 4.4f, 0.55f, 3.6f, 0xffffff, MFLAG_TEAM); /* lintel */
	m_crystal(0.0f, 2.4f, 0.0f, 0.7f, 1.1f, 6, 0x48f8ff, MFLAG_GLOW); /* open portal glow */
	end_mesh(MESH_GATE);
}

/* --- 126 BPM Industrial Synth-Rock RTS Soundtrack + Tactical Announcer/Combat SFX --- */
enum {
	SFX_SELECT = 0,
	SFX_ORDER = 1,
	SFX_BUILD_READY = 2,
	SFX_PLACE = 3,
	SFX_CASH = 4,
	SFX_GUN = 5,
	SFX_CANNON = 6,
	SFX_LASER = 7,
	SFX_ZAP = 8,
	SFX_EXPLODE = 9,
	SFX_SUPER = 10,
};

static struct {
	int on, rate;
	uint32_t sig_frames;
	struct audiosig sig;
} atest;

static struct {
	volatile float combat; /* 0..1 battle intensity */
	volatile int sfx_type;
	volatile float sfx_t;
	uint32_t step, tick_rem, lfsr;
	uint32_t ph_bass, ph_lead, ph_chord, ph_drum, ph_sfx;
	float env_bass, env_lead, env_kick, env_snare;
	int16_t echo_l[4096], echo_r[4096];
	int echo_pos;
} snd = {0.0f, -1, 0.0f, 0, 0, 0x13579bdfU, 0, 0, 0, 0, 0, 0, 0, 0, 0, {0}, {0}, 0};

static void cnc_sfx(int type)
{
	/* Keep higher-priority combat/superweapon SFX from being masked by rapid gunfire */
	if (snd.sfx_type >= SFX_LASER && type < SFX_CANNON && snd.sfx_t < 0.18f)
		return;
	snd.sfx_type = type;
	snd.sfx_t = 0.001f;
	snd.ph_sfx = 0;
}

static uint32_t hz_inc(float hz, int rate)
{
	return (uint32_t)(hz * (65536.0f * 65536.0f / (float)rate));
}

static int32_t tri_wave(uint32_t ph)
{
	int32_t x = (int32_t)(ph >> 16);
	return x < 32768 ? (x * 2 - 32768) : (98304 - x * 2);
}

void cnc_audio_mix(int16_t *stereo_pcm, int frames, int rate)
{
	if (rate <= 0)
		return;
	if (atest.on) {
		if (!atest.rate) {
			atest.rate = rate;
			audiosig_init(&atest.sig, (unsigned)rate);
		}
		for (int i = 0; i < frames; i++) {
			int l, r;
			atest.sig_frames += (uint32_t)audiosig_next(&atest.sig, &l, &r);
			stereo_pcm[i * 2] = (int16_t)l;
			stereo_pcm[i * 2 + 1] = (int16_t)r;
		}
		return;
	}

	/* Driving 126 BPM E-Phrygian industrial RTS march (16th-note = ~119ms) */
	static const float bass_riff[16] = {
		82.41f, 82.41f, 164.81f, 82.41f, 98.00f, 82.41f, 110.00f, 87.31f,
		82.41f, 82.41f, 146.83f, 82.41f, 123.47f, 116.54f, 98.00f, 87.31f,
	};
	static const float lead_mel[16] = {
		329.63f, 0.0f, 392.00f, 440.00f, 466.16f, 440.00f, 392.00f, 349.23f,
		329.63f, 0.0f, 493.88f, 466.16f, 440.00f, 392.00f, 349.23f, 329.63f,
	};
	uint32_t sp_step = (uint32_t)(rate * 119 / 1000);
	float combat = snd.combat;
	float dt = 1.0f / (float)rate;

	for (int i = 0; i < frames; i++) {
		if (snd.tick_rem == 0) {
			snd.tick_rem = sp_step;
			uint32_t st = snd.step++;
			snd.env_bass = 1.0f;
			if (lead_mel[st & 15] > 1.0f && ((st & 32) || combat > 0.25f))
				snd.env_lead = 0.85f;
			if ((st & 3) == 0) {
				snd.env_kick = 1.0f;
				snd.ph_drum = 0;
			}
			if ((st & 7) == 4)
				snd.env_snare = 0.9f;
		}
		snd.tick_rem--;

		uint32_t st = snd.step - 1;
		float bhz = bass_riff[st & 15] * (((st >> 5) & 1) ? 1.12246f : 1.0f);
		snd.ph_bass += hz_inc(bhz, rate);
		snd.ph_chord += hz_inc(bhz * 1.5f, rate);
		float lhz = lead_mel[st & 15];
		if (lhz > 1.0f)
			snd.ph_lead += hz_inc(lhz, rate);

		snd.lfsr = (snd.lfsr >> 1) ^ (-(int32_t)(snd.lfsr & 1U) & 0xd0000001U);
		int32_t noise = (int32_t)(int16_t)(snd.lfsr & 0xffff);

		/* Gritty industrial saw + clipped power-fifth bass */
		int32_t saw = (int32_t)(snd.ph_bass >> 16) - 32768;
		int32_t fifth = ((snd.ph_chord & 0x80000000U) ? 14000 : -14000);
		int32_t bass = (int32_t)((saw * 0.65f + fifth * 0.35f) * snd.env_bass * 0.20f);
		snd.env_bass *= 0.9991f;

		/* Telemetry synth lead */
		int32_t lead = (int32_t)(tri_wave(snd.ph_lead) * snd.env_lead * (0.11f + 0.08f * combat));
		snd.env_lead *= 0.9994f;

		/* Industrial kick + metallic snare */
		snd.ph_drum += hz_inc(52.0f + 115.0f * snd.env_kick * snd.env_kick, rate);
		int32_t kick = (int32_t)(tri_wave(snd.ph_drum) * snd.env_kick * 0.28f);
		snd.env_kick *= 0.9987f;
		int32_t snare = (int32_t)(noise * snd.env_snare * 0.16f);
		snd.env_snare *= 0.9988f;

		/* Tactical RTS SFX */
		int32_t sfx = 0;
		int stype = snd.sfx_type;
		if (stype >= 0) {
			float t = snd.sfx_t;
			snd.sfx_t = t + dt;
			if (stype == SFX_SELECT || stype == SFX_ORDER) {
				if (t < 0.12f) {
					float f = (stype == SFX_SELECT) ? (t < 0.06f ? 740.0f : 987.77f) : (t < 0.06f ? 587.33f : 880.0f);
					snd.ph_sfx += hz_inc(f, rate);
					sfx = (int32_t)(tri_wave(snd.ph_sfx) * (1.0f - t * 7.5f) * 0.36f);
				} else
					snd.sfx_type = -1;
			} else if (stype == SFX_BUILD_READY || stype == SFX_CASH) {
				if (t < 0.28f) {
					float f = stype == SFX_CASH ? (t < 0.09f ? 1046.5f : 1318.5f) :
						  (t < 0.09f ? 523.25f : t < 0.18f ? 659.25f : 783.99f);
					snd.ph_sfx += hz_inc(f, rate);
					sfx = (int32_t)(tri_wave(snd.ph_sfx) * (1.0f - t * 3.4f) * 0.42f);
				} else
					snd.sfx_type = -1;
			} else if (stype == SFX_PLACE || stype == SFX_CANNON || stype == SFX_EXPLODE) {
				float dur = stype == SFX_EXPLODE ? 0.42f : 0.22f;
				if (t < dur) {
					float f = (stype == SFX_CANNON ? 140.0f : 95.0f) - t * 180.0f;
					snd.ph_sfx += hz_inc(f < 36.0f ? 36.0f : f, rate);
					float env = 1.0f - t / dur;
					sfx = (int32_t)((tri_wave(snd.ph_sfx) * 0.55f + noise * 0.65f) * env * 0.52f);
				} else
					snd.sfx_type = -1;
			} else if (stype == SFX_GUN) {
				if (t < 0.09f) {
					snd.ph_sfx += hz_inc(320.0f - t * 2200.0f, rate);
					sfx = (int32_t)((noise * 0.7f + tri_wave(snd.ph_sfx) * 0.3f) * (1.0f - t * 10.5f) * 0.32f);
				} else
					snd.sfx_type = -1;
			} else if (stype == SFX_LASER) {
				/* Iconic Spire charge-hum + searing beam zap! */
				if (t < 0.38f) {
					float f = t < 0.14f ? (220.0f + t * 4200.0f) : (1280.0f - (t - 0.14f) * 2800.0f);
					snd.ph_sfx += hz_inc(f, rate);
					int32_t sq = (snd.ph_sfx & 0x80000000U) ? 22000 : -22000;
					sfx = (int32_t)(sq * (1.0f - t * 2.4f) * 0.42f);
				} else
					snd.sfx_type = -1;
			} else if (stype == SFX_ZAP) {
				if (t < 0.30f) {
					float f = 620.0f + ((int)(t * 140.0f) & 3) * 310.0f;
					snd.ph_sfx += hz_inc(f, rate);
					sfx = (int32_t)((tri_wave(snd.ph_sfx) * 0.6f + noise * 0.6f) * (1.0f - t * 3.2f) * 0.48f);
				} else
					snd.sfx_type = -1;
			} else if (stype == SFX_SUPER) {
				if (t < 0.65f) {
					float f = 440.0f + sinf(t * 28.0f) * 180.0f - t * 320.0f;
					snd.ph_sfx += hz_inc(f, rate);
					sfx = (int32_t)((tri_wave(snd.ph_sfx) * 0.7f + noise * 0.45f) * (1.0f - t * 1.45f) * 0.58f);
				} else
					snd.sfx_type = -1;
			} else {
				snd.sfx_type = -1;
			}
		}

		int ep = snd.echo_pos;
		int32_t el = snd.echo_l[ep], er = snd.echo_r[ep];
		int32_t dry_l = bass + kick + snare + sfx + lead;
		int32_t dry_r = bass + kick + snare + sfx + (lead >> 1);
		int32_t out_l = dry_l + (er >> 2);
		int32_t out_r = dry_r + (el >> 2);
		snd.echo_l[ep] = (int16_t)(out_l < -32000 ? -32000 : out_l > 32000 ? 32000 : out_l);
		snd.echo_r[ep] = (int16_t)(out_r < -32000 ? -32000 : out_r > 32000 ? 32000 : out_r);
		snd.echo_pos = (ep + 1) & 4095;

		stereo_pcm[i * 2] = snd.echo_l[ep];
		stereo_pcm[i * 2 + 1] = snd.echo_r[ep];
	}
}

#endif
