/*
 * Commit Wars (wshcnc): Main 3D Battlefield Renderer, RTS Mouse/Sidebar Controller,
 * Deterministic -check / -bench / -audiotest Suite, and Cross-Platform Game Loop.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

#include "cnc.h"
#include "font.h"
#include "audiosig.h"

void *memset(void *d, int c, size_t n);
void *memcpy(void *d, const void *s, size_t n);
int memcmp(const void *a, const void *b, size_t n);

struct view cnc_view = {640, 480, 468, 415.69f, 2.0f, 560.0f};

static const int RES[][2] = {
	{640, 480}, {800, 600}, {856, 480}, {960, 720}, {1024, 768},
	{1280, 960}, {1280, 1024}, {1600, 1200}, {1920, 1080},
};
enum { NRES = (int)(sizeof(RES) / sizeof(RES[0])) };

static const char *log_tag = "WSHCNC";

static int str_eq(const char *a, const char *b)
{
	while (*a && *a == *b)
		a++, b++;
	return *a == *b;
}

static void str_copy(char *dst, const char *src, int cap)
{
	if (cap <= 0)
		return;
	int i = 0;
	while (src[i] && i + 1 < cap) {
		dst[i] = src[i];
		i++;
	}
	dst[i] = 0;
}

static int parse_int(const char *s, int *out)
{
	int sign = 1, v = 0, any = 0;
	if (*s == '-')
		sign = -1, s++;
	while (*s >= '0' && *s <= '9')
		v = v * 10 + (*s++ - '0'), any = 1;
	if (!any || *s)
		return -1;
	*out = v * sign;
	return 0;
}

static uint32_t parse_uint_any(const char *s)
{
	uint32_t v = 0;
	if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) {
		s += 2;
		for (; *s; s++) {
			int d = (*s >= '0' && *s <= '9') ? *s - '0' :
				(*s >= 'a' && *s <= 'f') ? *s - 'a' + 10 :
				(*s >= 'A' && *s <= 'F') ? *s - 'A' + 10 : -1;
			if (d < 0)
				break;
			v = (v << 4) | (uint32_t)d;
		}
		return v;
	}
	while (*s >= '0' && *s <= '9')
		v = v * 10U + (uint32_t)(*s++ - '0');
	return v;
}

static float parse_float_or(const char *s, float def)
{
	float sign = 1.0f, v = 0.0f, frac = 0.1f;
	int any = 0;
	if (*s == '-')
		sign = -1.0f, s++;
	while (*s >= '0' && *s <= '9')
		v = v * 10.0f + (float)(*s++ - '0'), any = 1;
	if (*s == '.') {
		s++;
		while (*s >= '0' && *s <= '9')
			v += (float)(*s++ - '0') * frac, frac *= 0.1f, any = 1;
	}
	return any ? v * sign : def;
}

static int parse_res(const char *s, int *w, int *h)
{
	int vw = 0, vh = 0;
	while (*s >= '0' && *s <= '9')
		vw = vw * 10 + (*s++ - '0');
	if (*s != 'x' && *s != 'X')
		return -1;
	s++;
	while (*s >= '0' && *s <= '9')
		vh = vh * 10 + (*s++ - '0');
	if (*s || vw <= 0 || vh <= 0)
		return -1;
	*w = vw, *h = vh;
	return 0;
}

static void put_ch(char *buf, int cap, int *pos, char c)
{
	if (*pos + 1 < cap)
		buf[*pos] = c;
	(*pos)++;
}

static void put_uint(char *buf, int cap, int *pos, uint32_t v, int base, int width)
{
	char tmp[16];
	int n = 0;
	if (!v)
		tmp[n++] = '0';
	while (v) {
		int d = (int)(v % (uint32_t)base);
		tmp[n++] = (char)(d < 10 ? '0' + d : 'a' + d - 10);
		v /= (uint32_t)base;
	}
	while (n < width)
		tmp[n++] = '0';
	while (n > 0)
		put_ch(buf, cap, pos, tmp[--n]);
}

static int vfmt(char *buf, int cap, const char *fmt, va_list ap)
{
	int pos = 0;
	for (; *fmt; fmt++) {
		if (*fmt != '%') {
			put_ch(buf, cap, &pos, *fmt);
			continue;
		}
		fmt++;
		int left = 0, width = 0, prec = -1;
		if (*fmt == '-')
			left = 1, fmt++;
		if (*fmt == '0')
			fmt++;
		while (*fmt >= '0' && *fmt <= '9')
			width = width * 10 + (*fmt++ - '0');
		if (*fmt == '.') {
			fmt++, prec = 0;
			while (*fmt >= '0' && *fmt <= '9')
				prec = prec * 10 + (*fmt++ - '0');
		}
		if (*fmt == 's') {
			const char *s = va_arg(ap, const char *);
			if (!s)
				s = "(null)";
			int len = 0;
			while (s[len] && (prec < 0 || len < prec))
				len++;
			if (!left)
				for (int p = len; p < width; p++)
					put_ch(buf, cap, &pos, ' ');
			for (int i = 0; i < len; i++)
				put_ch(buf, cap, &pos, s[i]);
			if (left)
				for (int p = len; p < width; p++)
					put_ch(buf, cap, &pos, ' ');
		} else if (*fmt == 'd') {
			int v = va_arg(ap, int);
			if (v < 0) {
				put_ch(buf, cap, &pos, '-');
				put_uint(buf, cap, &pos, (uint32_t)(-v), 10, width > 0 ? width - 1 : 0);
			} else {
				put_uint(buf, cap, &pos, (uint32_t)v, 10, width);
			}
		} else if (*fmt == 'u') {
			put_uint(buf, cap, &pos, va_arg(ap, uint32_t), 10, width);
		} else if (*fmt == 'x') {
			put_uint(buf, cap, &pos, va_arg(ap, uint32_t), 16, width);
		} else if (*fmt == 'f') {
			double fv = va_arg(ap, double);
			if (fv < 0)
				put_ch(buf, cap, &pos, '-'), fv = -fv;
			int pr = prec < 0 ? 2 : prec;
			double mul = 1.0;
			for (int i = 0; i < pr; i++)
				mul *= 10.0;
			uint32_t whole = (uint32_t)(fv + 0.5 / mul);
			uint32_t fr = (uint32_t)((fv - (double)(uint32_t)fv) * mul + 0.5);
			if (fr >= (uint32_t)mul)
				fr -= (uint32_t)mul;
			put_uint(buf, cap, &pos, whole, 10, 0);
			if (pr > 0) {
				put_ch(buf, cap, &pos, '.');
				put_uint(buf, cap, &pos, fr, 10, pr);
			}
		} else if (*fmt == '%') {
			put_ch(buf, cap, &pos, '%');
		}
	}
	if (cap > 0)
		buf[pos < cap ? pos : cap - 1] = 0;
	return pos;
}

int cnc_fmt(char *buf, int cap, const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	int n = vfmt(buf, cap, fmt, ap);
	va_end(ap);
	return n;
}

void cnc_log(const char *fmt, ...)
{
	char body[240], line[280];
	va_list ap;
	va_start(ap, fmt);
	vfmt(body, sizeof(body), fmt, ap);
	va_end(ap);
	cnc_fmt(line, sizeof(line), "%s: %s", log_tag, body);
	plat_out(line);
}

int cnc_find_buildstr(const uint8_t *buf, uint32_t len, char *out, int outlen)
{
	static const char needle[] = "qemu-3dfx";
	for (uint32_t i = 0; i + 16 < len; i++) {
		int ok = 1;
		for (int k = 0; k < 9; k++)
			if (buf[i + (uint32_t)k] != (uint8_t)needle[k])
				ok = 0;
		if (!ok)
			continue;
		uint32_t s = i;
		while (s > 0 && i - s < 32 && buf[s - 1] >= 32 && buf[s - 1] < 127)
			s--;
		int k = 0;
		while (s + (uint32_t)k < len && k + 1 < outlen && buf[s + (uint32_t)k] >= 32 && buf[s + (uint32_t)k] < 127) {
			out[k] = (char)buf[s + (uint32_t)k];
			k++;
		}
		out[k] = 0;
		return 1;
	}
	return 0;
}

#include "gen.h"
#include "render.h"
#include "sim.h"
#include "ui.h"

/* --- 3D Battlefield Rendering --- */
static uint32_t team_color_of(int team)
{
	return side_color_rgb(team);
}

static float fow_brightness(int gx, int gz, int check_mode)
{
	if (check_mode || gs.player_ai)
		return 1.0f;
	uint8_t f = fow_view_at(0, gx, gz);
	return f == FOW_VISIBLE ? 1.0f : f == FOW_SHROUD ? 0.44f : 0.08f;
}

static void render_battlefield(float world_t, const char *api_name, float fps,
			       int show_hud, int show_fps, int cursor_type, int check_mode,
			       struct menu_cfg *menu_ptr)
{
	int N = gs.map_n;
	cnc_view.vp_w = (show_hud && !menu_ptr) ? (cnc_view.w - sidebar_width(cnc_view.h)) : cnc_view.w;
	uint32_t sky_fog = 0x0e1420U;
	R->clear(sky_fog);
	R->fog(320.0f, 650.0f, sky_fog);
	reset_state();

	/* Gather dynamic lights from active beams, explosions & rich Golden Gem clusters */
	clear_dlights();
	for (int i = 0; i < MAX_BEAMS; i++) {
		if (gs.beams[i].active) {
			uint32_t c = gs.beams[i].col;
			add_dlight(gs.beams[i].x1, gs.beams[i].y1 + 2.0f, gs.beams[i].z1,
				   ((c >> 16) & 0xff) / 180.0f, ((c >> 8) & 0xff) / 180.0f, (c & 0xff) / 180.0f, 28.0f);
		}
	}
	for (int i = 0; i < MAX_PARTS && n_dlights < MAX_DLIGHTS; i++) {
		if (gs.parts[i].active && gs.parts[i].additive && gs.parts[i].rad > 1.8f)
			add_dlight(gs.parts[i].x, gs.parts[i].y, gs.parts[i].z, 0.95f, 0.55f, 0.18f, 22.0f);
	}

	int cx = (int)(cam.tx / CELL), cz = (int)(cam.tz / CELL);
	int r_tiles = (int)(cam.dist * 0.18f) + 10;
	if (r_tiles > 62)
		r_tiles = 62;
	int gz0 = cz - r_tiles < 0 ? 0 : cz - r_tiles;
	int gz1 = cz + r_tiles >= N ? N - 1 : cz + r_tiles;
	int gx0 = cx - r_tiles < 0 ? 0 : cx - r_tiles;
	int gx1 = cx + r_tiles >= N ? N - 1 : cx + r_tiles;

	/* Pass 1: 3D Terrain Heightfield & Bridges (TEX_GROUND) */
	set_state(TEX_GROUND, BLEND_NONE, DEPTH_RW, 1, 1, CLAMP_WRAP, 0);
	for (int gz = gz0; gz <= gz1; gz++) {
		for (int gx = gx0; gx <= gx1; gx++) {
			uint8_t tt = gs.ttype[gz][gx];
			if (tt == TT_WATER)
				continue;
			float fb = fow_brightness(gx, gz, check_mode);
			if (fb <= 0.09f) {
				/* Shrouded unexplored border tile */
				float x0 = gx * CELL, z0 = gz * CELL;
				struct cvtx q[4];
				float px[4] = {x0, x0 + CELL, x0 + CELL, x0};
				float pz[4] = {z0, z0, z0 + CELL, z0 + CELL};
				for (int k = 0; k < 4; k++) {
					world_to_view(px[k], 0.0f, pz[k], &q[k].vx, &q[k].vy, &q[k].vz);
					q[k].r = 12, q[k].g = 15, q[k].b = 22, q[k].a = 255;
					q[k].s = 0, q[k].t = 0;
				}
				emit_view_poly(q, 4);
				continue;
			}
			float x0 = gx * CELL, x1 = x0 + CELL, z0 = gz * CELL, z1 = z0 + CELL;
			float y00 = gs.hgt[gz][gx], y10 = gs.hgt[gz][gx + 1];
			float y11 = gs.hgt[gz + 1][gx + 1], y01 = gs.hgt[gz + 1][gx];
			/* Slope shading */
			float slope = 1.0f + (y00 - y11) * 0.14f;
			if (slope < 0.65f) slope = 0.65f;
			if (slope > 1.25f) slope = 1.25f;

			float br = 96.0f, bg = 124.0f, bb = 84.0f; /* lush temperate olive-steppe */
			if (tt == TT_CLIFF) {
				br = 132.0f, bg = 122.0f, bb = 112.0f;
			} else if (tt == TT_BRIDGE) {
				br = 148.0f, bg = 146.0f, bb = 140.0f;
			} else if (gs.shards[gz][gx] > 0) {
				br = 72.0f, bg = 122.0f, bb = 110.0f;
			}
			float lr, lg, lb;
			eval_dlight(x0 + CELL * 0.5f, y00 + 0.5f, z0 + CELL * 0.5f, &lr, &lg, &lb);
			float mul = fb * slope;
			float cr = br * mul * lr, cg = bg * mul * lg, cb = bb * mul * lb;

			struct cvtx q[4];
			float px[4] = {x0, x1, x1, x0}, py[4] = {y00, y10, y11, y01}, pz[4] = {z0, z0, z1, z1};
			float us[4] = {(gx & 3) * 0.25f, ((gx & 3) + 1) * 0.25f, ((gx & 3) + 1) * 0.25f, (gx & 3) * 0.25f};
			float vt[4] = {(gz & 3) * 0.25f, (gz & 3) * 0.25f, ((gz & 3) + 1) * 0.25f, ((gz & 3) + 1) * 0.25f};
			for (int k = 0; k < 4; k++) {
				world_to_view(px[k], py[k], pz[k], &q[k].vx, &q[k].vy, &q[k].vz);
				q[k].r = cr, q[k].g = cg, q[k].b = cb, q[k].a = 255.0f;
				q[k].s = us[k], q[k].t = vt[k];
			}
			emit_view_poly(q, 4);
		}
	}

	/* Pass 2: Animated Data-Coolant Rivers (TEX_WATER) */
	set_state(TEX_WATER, BLEND_NONE, DEPTH_RW, 1, 1, CLAMP_WRAP, 0);
	float wshift = check_mode ? 0.0f : world_t * 0.16f;
	for (int gz = gz0; gz <= gz1; gz++) {
		for (int gx = gx0; gx <= gx1; gx++) {
			if (gs.ttype[gz][gx] != TT_WATER)
				continue;
			float fb = fow_brightness(gx, gz, check_mode);
			float x0 = gx * CELL, x1 = x0 + CELL, z0 = gz * CELL, z1 = z0 + CELL, wy = -0.75f;
			struct cvtx q[4];
			float px[4] = {x0, x1, x1, x0}, pz[4] = {z0, z0, z1, z1};
			float us[4] = {wshift, wshift + 0.5f, wshift + 0.5f, wshift};
			float vt[4] = {wshift, wshift, wshift + 0.5f, wshift + 0.5f};
			float c = 255.0f * fb;
			for (int k = 0; k < 4; k++) {
				world_to_view(px[k], wy, pz[k], &q[k].vx, &q[k].vy, &q[k].vz);
				q[k].r = c, q[k].g = c, q[k].b = c, q[k].a = 255.0f;
				q[k].s = us[k], q[k].t = vt[k];
			}
			emit_view_poly(q, 4);
		}
	}

	/* Pass 3: Crystalline AI Token Shards & Golden Context Gems (TEX_CRYSTAL) */
	set_state(TEX_CRYSTAL, BLEND_NONE, DEPTH_RW, 1, 1, CLAMP_WRAP, 0);
	for (int gz = gz0; gz <= gz1; gz++) {
		for (int gx = gx0; gx <= gx1; gx++) {
			uint16_t amt = gs.shards[gz][gx];
			if (!amt)
				continue;
			float fb = fow_brightness(gx, gz, check_mode);
			if (fb <= 0.1f)
				continue;
			float sc = 0.45f + (amt > 600 ? 600 : amt) * (0.70f / 600.0f);
			uint32_t col = gs.gems[gz][gx] ? 0xffcc28U : 0x28f8b8U;
			float yaw = ((gx * 7 + gz * 13) & 15) * 0.39f;
			draw_mesh_rts(MESH_SHARDS, (gx + 0.5f) * CELL, tile_h(gx, gz), (gz + 0.5f) * CELL,
				      yaw, sc, col, col, fb, 0.0f, 1.0f);
		}
	}

	/* Pass 3.5: Soft Projected 3D Ground Shadows beneath Buildings & Units */
	if (!check_mode) {
		set_state(TEX_FLARE, BLEND_ALPHA, DEPTH_RO, 0, 1, CLAMP_ALL, 0);
		for (int i = 0; i < MAX_BLDGS; i++) {
			const struct bldg *b = &gs.bldgs[i];
			if (!b->active)
				continue;
			if (b->gx < gx0 - 3 || b->gx > gx1 + 3 || b->gz < gz0 - 3 || b->gz > gz1 + 3)
				continue;
			float fb = are_allies(0, b->team) ? 1.0f : fow_brightness(b->gx, b->gz, 0);
			if (fb <= 0.1f)
				continue;
			float sr = binfo[b->type].size * 4.5f * (0.35f + 0.65f * b->build_anim);
			draw_ground_shadow(b->x, b->y, b->z, sr, sr, 0.52f * fb);
		}
		for (int i = 0; i < MAX_UNITS; i++) {
			const struct unit *u = &gs.units[i];
			if (!u->active || u->cloaked)
				continue;
			int ugx = (int)(u->x / CELL), ugz = (int)(u->z / CELL);
			if (ugx < gx0 - 2 || ugx > gx1 + 2 || ugz < gz0 - 2 || ugz > gz1 + 2)
				continue;
			if (!gs.player_ai && !are_allies(0, u->team) && fow_view_at(0, ugx, ugz) != FOW_VISIBLE)
				continue;
			float sr = uinfo[u->type].rad * 1.50f;
			draw_ground_shadow(u->x, u->y, u->z, sr, sr, 0.46f);
		}
	}

	/* Pass 4: LLM Interface Buildings & Defense Towers (TEX_BLDG) */
	set_state(TEX_BLDG, BLEND_NONE, DEPTH_RW, 1, 1, CLAMP_WRAP, 0);
	for (int i = 0; i < MAX_BLDGS; i++) {
		const struct bldg *b = &gs.bldgs[i];
		if (!b->active)
			continue;
		if (b->gx < gx0 - 3 || b->gx > gx1 + 3 || b->gz < gz0 - 3 || b->gz > gz1 + 3)
			continue;
		float fb = are_allies(0, b->team) ? 1.0f : fow_brightness(b->gx, b->gz, check_mode);
		if (fb <= 0.1f)
			continue;
		uint32_t tcol = team_color_of(b->team);
		uint32_t glow = (gs.sides[b->team].faction == FACTION_FRONTIER) ? 0x48f8ffU : 0xff5838U;
		float fl = b->flash > 0.0f ? 1.0f : 0.0f;
		float by = (b->build_anim < 1.0f) ? (b->y - (1.0f - b->build_anim) * 5.4f) : b->y;
		draw_mesh_rts(binfo[b->type].mesh, b->x, by, b->z, 0.0f, 1.0f, tcol, glow, fb, fl, 1.0f);
		if (b->type == BT_RADAR) {
			float spin = check_mode ? 0.5f : world_t * 1.6f;
			draw_mesh_rts(MESH_RADAR_DISH, b->x, by + 8.8f, b->z, spin, 1.0f, tcol, glow, fb, fl, 1.0f);
		} else if (b->type == BT_TURRET) {
			draw_mesh_rts(MESH_TURRET_GUN, b->x, by + 2.8f, b->z, b->turret_yaw, 1.0f, tcol, glow, fb, fl, 1.0f);
		}
	}

	/* Pass 5: Autonomous AI Agent Units & Rotating Vehicle Turrets (TEX_UNIT) */
	set_state(TEX_UNIT, BLEND_NONE, DEPTH_RW, 1, 1, CLAMP_WRAP, 0);
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *u = &gs.units[i];
		if (!u->active)
			continue;
		if (u->cloaked && (are_allies(0, u->team) || gs.player_ai))
			continue;
		int ugx = (int)(u->x / CELL), ugz = (int)(u->z / CELL);
		if (ugx < gx0 - 2 || ugx > gx1 + 2 || ugz < gz0 - 2 || ugz > gz1 + 2)
			continue;
		if (!gs.player_ai && !are_allies(0, u->team) && (fow_view_at(0, ugx, ugz) != FOW_VISIBLE || u->cloaked))
			continue;
		uint32_t tcol = team_color_of(u->team);
		uint32_t glow = (u->rank >= 2) ? 0xffdf40U :
				(gs.sides[u->team].faction == FACTION_FRONTIER) ? 0x48f8ffU : 0xff5838U;
		float fl = u->flash > 0.0f ? 1.0f : 0.0f;
		draw_mesh_rts(uinfo[u->type].mesh, u->x, u->y, u->z, u->yaw, 1.0f, tcol, glow, 1.0f, fl, 1.0f);
		if (uinfo[u->type].turret_mesh) {
			float ty = u->type == UT_JUGGERNAUT ? 2.7f : u->type == UT_TANK ? 2.15f : 2.0f;
			draw_mesh_rts(uinfo[u->type].turret_mesh, u->x, u->y + ty, u->z, u->turret_yaw,
				      1.0f, tcol, glow, 1.0f, fl, 1.0f);
		}
		if (u->type == UT_HARVESTER && u->cargo > 40) {
			float lsc = (float)u->cargo / (float)HARV_CAP;
			if (lsc > 1.0f) lsc = 1.0f;
			uint32_t ccol = u->gem_cargo > 0 ? 0xffd030U : 0x38f8c8U;
			draw_mesh_rts(MESH_HOPPER_LOAD, u->x, u->y, u->z, u->yaw, 0.55f + 0.45f * lsc,
				      ccol, ccol, 1.0f, 0.0f, 1.0f);
		}
	}

	/* Cloaked Quantized Raiders (shimmering translucent pass for player/ally or all in Spectator!) */
	set_state(TEX_UNIT, BLEND_ALPHA, DEPTH_RW, 1, 1, CLAMP_WRAP, 0);
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *u = &gs.units[i];
		if (!u->active || !u->cloaked || (!gs.player_ai && !are_allies(0, u->team)))
			continue;
		draw_mesh_rts(uinfo[u->type].mesh, u->x, u->y, u->z, u->yaw, 1.0f,
			      team_color_of(u->team), 0xff6858U, 1.0f, 0.0f, 0.42f);
	}

	/* Pass 6: Smoke Particles (Alpha) + Additive Projectiles, Laser/Arc Beams & Explosions */
	set_state(TEX_FLARE, BLEND_ALPHA, DEPTH_RO, 0, 1, CLAMP_ALL, 0);
	for (int i = 0; i < MAX_PARTS; i++) {
		const struct part *pt = &gs.parts[i];
		if (pt->active && !pt->additive)
			draw_billboard(pt->x, pt->y, pt->z, pt->rad, pt->col, (pt->life / pt->max_life) * 0.65f);
	}

	set_state(TEX_FLARE, BLEND_ADD, DEPTH_RO, 0, 1, CLAMP_ALL, 0);
	for (int i = 0; i < MAX_PROJS; i++) {
		const struct proj *p = &gs.projs[i];
		if (!p->active)
			continue;
		float px = p->x + (p->tx - p->x) * p->prog;
		float pz = p->z + (p->tz - p->z) * p->prog;
		float py = p->y + (p->ty - p->y) * p->prog + sinf(p->prog * PI) * p->arc;
		draw_billboard(px, py, pz, p->splash ? 1.65f : 1.05f, p->col, 0.95f);
		draw_billboard(px, py, pz, 0.6f, 0xffffffU, 0.95f);
	}
	for (int i = 0; i < MAX_BEAMS; i++) {
		const struct beam *bm = &gs.beams[i];
		if (!bm->active)
			continue;
		float a = bm->life / bm->max_life;
		if (bm->zap) {
			/* Multi-segment jagged lightning arc for Overclock Coil! */
			float lx = bm->x0, ly = bm->y0, lz = bm->z0;
			for (int s = 1; s <= 4; s++) {
				float f = s * 0.25f;
				float nx = bm->x0 + (bm->x1 - bm->x0) * f + (s < 4 ? (rndf() - 0.5f) * 3.2f : 0.0f);
				float ny = bm->y0 + (bm->y1 - bm->y0) * f + (s < 4 ? (rndf() - 0.5f) * 2.4f : 0.0f);
				float nz = bm->z0 + (bm->z1 - bm->z0) * f + (s < 4 ? (rndf() - 0.5f) * 3.2f : 0.0f);
				draw_beam_3d(lx, ly, lz, nx, ny, nz, 0.75f, bm->col, a);
				draw_beam_3d(lx, ly, lz, nx, ny, nz, 0.28f, 0xffffffU, a);
				lx = nx, ly = ny, lz = nz;
			}
		} else {
			draw_beam_3d(bm->x0, bm->y0, bm->z0, bm->x1, bm->y1, bm->z1, 1.15f, bm->col, a);
			draw_beam_3d(bm->x0, bm->y0, bm->z0, bm->x1, bm->y1, bm->z1, 0.42f, 0xffffffU, a);
		}
	}
	for (int i = 0; i < MAX_PARTS; i++) {
		const struct part *pt = &gs.parts[i];
		if (pt->active && pt->additive)
			draw_billboard(pt->x, pt->y, pt->z, pt->rad, pt->col, pt->life / pt->max_life);
	}

	/* Pass 7: 2D Battlefield Overlays + Classic Right Sidebar (or Skirmish Command Menu) + Cursor */
	if (menu_ptr) {
		skirmish_menu_ui(menu_ptr, gs.mx, gs.my, 1, 0);
		draw_rts_cursor(gs.mx, gs.my, CURSOR_NORMAL, 0);
	} else {
		draw_battlefield_overlays(gs.player_ai ? (gs.spec_team % gs.num_teams) : 0, check_mode);
		if (show_hud) {
			draw_selection_name_chip(gs.player_ai ? (gs.spec_team % gs.num_teams) : 0, check_mode);
			draw_sidebar_and_hud(api_name, fps, show_fps, check_mode);
		}
		draw_rts_cursor(gs.mx, gs.my, cursor_type, check_mode);
	}
	flush();
}

/* --- RTS Selection, Picking & Command Dispatch --- */
static void clear_selection(void)
{
	for (int i = 0; i < MAX_UNITS; i++)
		gs.units[i].selected = 0;
	for (int i = 0; i < MAX_BLDGS; i++)
		gs.bldgs[i].selected = 0;
}

static int num_selected_units(void)
{
	int c = 0;
	for (int i = 0; i < MAX_UNITS; i++)
		if (gs.units[i].active && gs.units[i].team == 0 && gs.units[i].selected)
			c++;
	return c;
}

static int pick_unit_near_screen(int mx, int my, int only_team, int hostile_to)
{
	int best = -1;
	float best_d2 = 22.0f * 22.0f * ui_scale() * ui_scale();
	for (int i = 0; i < MAX_UNITS; i++) {
		const struct unit *u = &gs.units[i];
		if (!u->active)
			continue;
		if (only_team >= 0 && u->team != only_team)
			continue;
		if (hostile_to >= 0 && !are_enemies(hostile_to, u->team))
			continue;
		int gx = (int)(u->x / CELL), gz = (int)(u->z / CELL);
		if (!gs.player_ai && !are_allies(0, u->team) && (fow_view_at(0, gx, gz) != FOW_VISIBLE || u->cloaked))
			continue;
		float sx, sy;
		if (!world_to_screen(u->x, u->y + 1.8f, u->z, &sx, &sy))
			continue;
		float dx = sx - mx, dy = sy - my;
		if (dx * dx + dy * dy < best_d2) {
			best_d2 = dx * dx + dy * dy;
			best = i;
		}
	}
	return best;
}

static int pick_bldg_at_world(float wx, float wz)
{
	int gx = (int)(wx / CELL), gz = (int)(wz / CELL);
	if (gx < 0 || gx >= gs.map_n || gz < 0 || gz >= gs.map_n)
		return -1;
	int bid = gs.bldg_occ[gz][gx];
	if (bid >= 0 && gs.bldgs[bid].active) {
		if (!gs.player_ai && !are_allies(0, gs.bldgs[bid].team) && fow_view_at(0, gx, gz) == FOW_UNSEEN)
			return -1;
		return bid;
	}
	return -1;
}

static void deploy_selected_init_rig(void)
{
	for (int i = 0; i < MAX_UNITS; i++) {
		struct unit *u = &gs.units[i];
		if (!u->active || u->team != 0 || !u->selected || u->type != UT_INIT_RIG)
			continue;
		int gx = (int)(u->x / CELL) - 1, gz = (int)(u->z / CELL) - 1;
		u->active = 0; /* temporarily clear self so tile_buildable succeeds */
		if (can_place_at(0, BT_HUB, gx, gz)) {
			place_building(0, BT_HUB, gx, gz, 0);
			cnc_sfx(SFX_PLACE);
			set_toast("INIT RIG DEPLOYED INTO MAIN BRANCH HUB!");
			return;
		}
		u->active = 1;
		set_toast("CANNOT DEPLOY HERE - CLEAR FLAT GROUND NEEDED!");
		return;
	}
}

static void issue_world_order(float wx, float wz, int mx, int my, int force_amove)
{
	int enemy_u = pick_unit_near_screen(mx, my, -1, 0);
	int hit_b = pick_bldg_at_world(wx, wz);
	int gx = (int)(wx / CELL), gz = (int)(wz / CELL);
	int on_shards = (gx >= 0 && gx < gs.map_n && gz >= 0 && gz < gs.map_n && gs.shards[gz][gx] > 0);

	/* Set rally point if a friendly Prompt CLI / Agent Foundry is selected */
	int any_unit = 0;
	for (int i = 0; i < MAX_BLDGS; i++) {
		struct bldg *b = &gs.bldgs[i];
		if (b->active && b->team == 0 && b->selected && (b->type == BT_CLI || b->type == BT_FOUNDRY)) {
			b->rally_x = wx;
			b->rally_z = wz;
		}
	}

	int idx = 0;
	for (int i = 0; i < MAX_UNITS; i++) {
		struct unit *u = &gs.units[i];
		if (!u->active || u->team != 0 || !u->selected)
			continue;
		any_unit = 1;
		if (u->type == UT_HARVESTER) {
			if (hit_b >= 0 && gs.bldgs[hit_b].team == 0 && gs.bldgs[hit_b].type == BT_REFINERY) {
				u->order = UORDER_RETURN;
			} else if (on_shards) {
				u->order = UORDER_HARVEST;
				u->harv_gx = gx, u->harv_gz = gz;
				u->goal_x = (gx + 0.5f) * CELL;
				u->goal_z = (gz + 0.5f) * CELL;
			} else {
				u->order = UORDER_MOVE;
				u->goal_x = wx, u->goal_z = wz;
			}
		} else if (u->type == UT_ENGINEER && hit_b >= 0) {
			u->order = UORDER_ENTER_B;
			u->target_id = hit_b;
			u->goal_x = gs.bldgs[hit_b].x;
			u->goal_z = gs.bldgs[hit_b].z;
		} else if (!force_amove && enemy_u >= 0 && uinfo[u->type].range > 1.0f) {
			u->order = UORDER_ATTACK_U;
			u->target_id = enemy_u;
		} else if (!force_amove && hit_b >= 0 && are_enemies(0, gs.bldgs[hit_b].team) && uinfo[u->type].range > 1.0f) {
			u->order = UORDER_ATTACK_B;
			u->target_id = hit_b;
		} else {
			/* Formation spread so squads arrive side-by-side cleanly */
			float ox = ((idx % 4) - 1.5f) * 4.5f;
			float oz = ((idx / 4) - 1.0f) * 4.5f;
			u->order = force_amove ? UORDER_AMOVE : UORDER_MOVE;
			u->goal_x = wx + ox;
			u->goal_z = wz + oz;
			idx++;
		}
		u->repath_t = 0.0f;
	}
	if (any_unit)
		cnc_sfx(SFX_ORDER);
}

static int eval_cursor_type(int mx, int my)
{
	if (mx >= cnc_view.vp_w)
		return CURSOR_NORMAL;
	if (gs.cursor_mode == MODE_REPAIR) return CURSOR_REPAIR;
	if (gs.cursor_mode == MODE_SELL)   return CURSOR_SELL;
	if (gs.cursor_mode == MODE_SUPER)  return CURSOR_SUPER;
	if (gs.cursor_mode == MODE_AMOVE)  return CURSOR_ATTACK;
	if (num_selected_units() == 0)
		return CURSOR_NORMAL;

	float wx, wz;
	if (!screen_to_plane(mx, my, 0.0f, &wx, &wz))
		return CURSOR_NORMAL;
	if (pick_unit_near_screen(mx, my, -1, 0) >= 0)
		return CURSOR_ATTACK;
	int bid = pick_bldg_at_world(wx, wz);
	if (bid >= 0) {
		for (int i = 0; i < MAX_UNITS; i++)
			if (gs.units[i].active && gs.units[i].team == 0 && gs.units[i].selected && gs.units[i].type == UT_ENGINEER)
				return CURSOR_ENTER;
		if (are_enemies(0, gs.bldgs[bid].team))
			return CURSOR_ATTACK;
	}
	int gx = (int)(wx / CELL), gz = (int)(wz / CELL);
	if (gx >= 0 && gx < gs.map_n && gz >= 0 && gz < gs.map_n && gs.shards[gz][gx] > 0) {
		for (int i = 0; i < MAX_UNITS; i++)
			if (gs.units[i].active && gs.units[i].team == 0 && gs.units[i].selected && gs.units[i].type == UT_HARVESTER)
				return CURSOR_HARVEST;
	}
	return CURSOR_MOVE;
}

/* --- Deterministic -check Scene & Pixel Probes --- */
struct probe {
	const char *name;
	int x, y;
	uint8_t rgb[3];
	int ok;
};

static void setup_check_scene(void)
{
	sim_init_match(FACTION_FRONTIER, 1, 1, 0x434e4331U, 0);
	/* Build a flourishing Frontier Collective base on 128x128 SW plateau */
	place_building(0, BT_REFINERY, 19, 108, 1);
	place_building(0, BT_RADAR, 10, 105, 0);
	place_building(0, BT_SPIRE, 23, 106, 0);
	update_fow(0);
	cam_setup(17.5f * CELL, 0.0f, 108.5f * CELL, 0.0f, -0.92f, 108.0f);
}

static int collect_probes(const struct backend *be, struct probe out[5])
{
	int W = cnc_view.w, H = cnc_view.h;
	int sbw = sidebar_width(H);
	int sbx = W - sbw;
	float u = H * (1.0f / 480.0f);

	out[0] = (struct probe){"sidebar-chassis", W - (int)(12.0f * u), H - (int)(60.0f * u), {0}, 0};
	out[1] = (struct probe){"sidebar-bezel", sbx + (int)(3.5f * u), H / 2, {0}, 0};
	out[2] = (struct probe){"minimap-radar", sbx + sbw / 2, (int)(75.0f * u), {0}, 0};
	out[3] = (struct probe){"battlefield-terrain", (W - sbw) / 5, (H * 4) / 5, {0}, 0};
	out[4] = (struct probe){"hub-center", (W - sbw) / 2, H / 2, {0}, 0};

	for (int i = 0; i < 5; i++)
		be->pixel(out[i].x, out[i].y, out[i].rgb);

	/* 0: Dark slate sidebar chassis */
	out[0].ok = (out[0].rgb[0] < 90 && out[0].rgb[2] >= 16 && out[0].rgb[2] < 110);
	/* 1: Bright cyan Frontier Collective sidebar accent stripe */
	out[1].ok = (out[1].rgb[2] >= 160 && out[1].rgb[1] >= 120);
	/* 2: Active Minimap Radar terrain / blips */
	out[2].ok = ((int)out[2].rgb[0] + out[2].rgb[1] + out[2].rgb[2] >= 40);
	/* 3: Lush illuminated 3D terrain grass/regolith */
	out[3].ok = (out[3].rgb[1] >= 55 && out[3].rgb[1] >= out[3].rgb[2]);
	/* 4: Lit 3D Main Branch Hub / base geometry */
	out[4].ok = ((int)out[4].rgb[0] + out[4].rgb[1] + out[4].rgb[2] >= 90);

	int bad = 0;
	for (int i = 0; i < 5; i++)
		if (!out[i].ok)
			bad++;
	return bad;
}

static void list_res_for(const struct backend *be, char *buf, int cap)
{
	int p = 0;
	buf[0] = 0;
	for (int i = 0; i < NRES; i++)
		if (be->res_ok(RES[i][0], RES[i][1]))
			p += cnc_fmt(buf + p, cap - p, "%s%dx%d", p ? ", " : "", RES[i][0], RES[i][1]);
}

static int run_audiotest(void)
{
	atest.on = 1;
	atest.rate = 0;
	atest.sig_frames = 0;
	plat_audio_init(1);
	uint32_t t0 = plat_us(), done = 0;
	int status = 1;
	/* signed: DJGPP's uclock() can step back by 55 ms (see wshdemo's run_audiotest()) */
	for (;;) {
		plat_audio_tick();
		uint32_t now = plat_us();
		if (!done && atest.rate && atest.sig_frames >= (uint32_t)AUDIOSIG_FRAMES(atest.rate))
			done = now ? now : 1;
		if (done && (int32_t)(now - done) >= 500000) {
			status = 0;
			break;
		}
		if ((!atest.rate && (int32_t)(now - t0) > 2000000) || (int32_t)(now - t0) > 20000000 || plat_key() == CKEY_ESC)
			break;
		plat_sleep(5);
	}
	plat_audio_close();
	cnc_log("AUDIOTEST rate=%d frames=%u of %d secs=%.2f", atest.rate, atest.sig_frames,
		AUDIOSIG_FRAMES(atest.rate), (uint32_t)(plat_us() - t0) / 1e6);
	cnc_log(!atest.rate ? "FAIL no audio device" : status ? "FAIL the signature did not play to the end" : "PASS");
	cnc_log("CLOSED");
	return status;
}

static void setup_showcase_scene(int sc, float *cam_tx, float *cam_tz, float *cam_yaw, float *cam_dist)
{
	if (sc == 1) {
		/* Scene 1: Frontier Collective Hyperscale Base, Token Mining & Opus Juggernaut Squad */
		sim_init_match(FACTION_FRONTIER, 1, 1, 0x434e4331U, 0);
		place_building(0, BT_RACK, 10, 105, 0);
		place_building(0, BT_RACK, 10, 111, 0);
		place_building(0, BT_RACK, 14, 112, 0);
		place_building(0, BT_REFINERY, 20, 108, 1);
		place_building(0, BT_CLI, 14, 104, 0);
		place_building(0, BT_FOUNDRY, 18, 103, 0);
		place_building(0, BT_RADAR, 10, 102, 0);
		place_building(0, BT_LAB, 15, 100, 0);
		place_building(0, BT_SPIRE, 24, 105, 0);
		place_building(0, BT_TURRET, 24, 109, 0);
		place_building(0, BT_SAM, 26, 107, 0);
		int m1 = spawn_unit(0, UT_JUGGERNAUT, 22.5f * CELL, 107.0f * CELL);
		int t1 = spawn_unit(0, UT_TANK, 20.5f * CELL, 106.0f * CELL);
		int t2 = spawn_unit(0, UT_TANK, 24.0f * CELL, 107.5f * CELL);
		int o1 = spawn_unit(0, UT_ORBITER, 27.5f * CELL, 104.0f * CELL);
		if (o1 >= 0) gs.units[o1].selected = 1;
		if (m1 >= 0) gs.units[m1].selected = 1, gs.units[m1].rank = 2;
		if (t1 >= 0) gs.units[t1].selected = 1, gs.units[t1].rank = 1;
		if (t2 >= 0) gs.units[t2].selected = 1;
		gs.alert_x = 26.0f * CELL, gs.alert_z = 98.0f * CELL, gs.alert_ping_t = 3.2f;
		for (int i = 0; i < MAX_UNITS; i++)
			if (gs.units[i].active && gs.units[i].type == UT_HARVESTER && gs.units[i].team == 0)
				gs.units[i].cargo = 560;
		gs.sides[0].tokens = 3850.0f;
		gs.sides[0].b_queue = BT_SPIRE;
		gs.sides[0].b_prog = 0.68f;
		set_toast("SCRAPER RIG MINING AI TOKENS - OPUS JUGGERNAUT READY!");
		update_fow(0);
		*cam_tx = 19.0f * CELL, *cam_tz = 106.5f * CELL, *cam_yaw = 0.18f, *cam_dist = 108.0f;
	} else if (sc == 2) {
		/* Scene 2: Open Weights Syndicate Bare-Metal Base, Overclock Arcs & Cloaked Raiders */
		sim_init_match(FACTION_SYNDICATE, 1, 2, 0x53594e44U, 0);
		place_building(0, BT_RACK, 10, 105, 0);
		place_building(0, BT_RACK, 10, 102, 0);
		place_building(0, BT_RACK, 10, 111, 0);
		place_building(0, BT_REFINERY, 20, 108, 1);
		place_building(0, BT_CLI, 14, 104, 0);
		place_building(0, BT_FOUNDRY, 18, 103, 0);
		place_building(0, BT_RADAR, 14, 101, 0);
		place_building(0, BT_LAB, 18, 99, 0);
		place_building(0, BT_COIL, 23, 104, 0);
		place_building(0, BT_COIL, 25, 107, 0);
		place_building(0, BT_SAM, 27, 105, 0);
		int r1 = spawn_unit(0, UT_STEALTH, 21.5f * CELL, 105.5f * CELL);
		int r2 = spawn_unit(0, UT_STEALTH, 23.0f * CELL, 106.0f * CELL);
		spawn_unit(0, UT_ORBITER, 28.0f * CELL, 102.0f * CELL);
		spawn_unit(1, UT_ORBITER, 30.5f * CELL, 100.5f * CELL);
		if (r1 >= 0) gs.units[r1].cloaked = 1, gs.units[r1].selected = 1;
		if (r2 >= 0) gs.units[r2].cloaked = 1, gs.units[r2].selected = 1;
		spawn_unit(1, UT_TANK, 26.5f * CELL, 102.5f * CELL);
		spawn_unit(1, UT_TANK, 27.8f * CELL, 104.2f * CELL);
		spawn_unit(1, UT_JUGGERNAUT, 27.2f * CELL, 103.0f * CELL);
		spawn_unit(1, UT_BOT, 25.8f * CELL, 103.6f * CELL);
		gs.sides[0].super_ready = 1;
		gs.sides[0].tokens = 4420.0f;
		set_toast("OVERCLOCK COILS FIRING - QUANTIZED RAIDERS CLOAKED!");
		update_fow(0);
		*cam_tx = 22.5f * CELL, *cam_tz = 104.5f * CELL, *cam_yaw = -0.22f, *cam_dist = 98.0f;
	} else if (sc == 3) {
		/* Scene 3: Central Golden Context Gem & Coolant Bridge Armor Clash (128x128 center) */
		sim_init_match(FACTION_FRONTIER, 2, 1, 0x42524447U, 0);
		place_building(0, BT_RADAR, 10, 105, 0);
		float cx = 63.5f * CELL, cz = 63.5f * CELL;
		int m0 = spawn_unit(0, UT_JUGGERNAUT, cx - 18.0f, cz + 14.0f);
		int m1 = spawn_unit(0, UT_JUGGERNAUT, cx - 10.0f, cz + 20.0f);
		spawn_unit(0, UT_TANK, cx - 24.0f, cz + 8.0f);
		spawn_unit(0, UT_TANK, cx - 6.0f, cz + 12.0f);
		spawn_unit(0, UT_ARTY, cx - 30.0f, cz + 22.0f);
		spawn_unit(0, UT_SAPPER, cx - 15.0f, cz + 6.0f);
		spawn_unit(0, UT_SAPPER, cx - 12.0f, cz + 9.0f);
		if (m0 >= 0) gs.units[m0].selected = 1;
		if (m1 >= 0) gs.units[m1].selected = 1;
		spawn_unit(1, UT_TANK, cx + 14.0f, cz - 10.0f);
		spawn_unit(1, UT_TANK, cx + 20.0f, cz - 14.0f);
		spawn_unit(1, UT_TANK, cx + 8.0f, cz - 18.0f);
		spawn_unit(1, UT_BUGGY, cx + 10.0f, cz - 6.0f);
		spawn_unit(1, UT_BUGGY, cx + 18.0f, cz - 4.0f);
		spawn_unit(1, UT_SAPPER, cx + 15.0f, cz - 16.0f);
		spawn_unit(1, UT_ARTY, cx + 26.0f, cz - 20.0f);
		set_toast("CONTESTED GOLDEN CONTEXT GEMS - 2X TOKEN YIELD!");
		update_fow(0);
		*cam_tx = cx, *cam_tz = cz, *cam_yaw = 0.25f, *cam_dist = 104.0f;
	} else if (sc == 4) {
		/* Scene 4: Alignment Spire Laser Tower + Live Valid Building Placement Footprint */
		sim_init_match(FACTION_FRONTIER, 2, 1, 0x4f42454cU, 0);
		place_building(0, BT_RACK, 10, 105, 0);
		place_building(0, BT_RACK, 10, 102, 0);
		place_building(0, BT_REFINERY, 19, 108, 1);
		place_building(0, BT_RADAR, 14, 104, 0);
		place_building(0, BT_LAB, 14, 101, 0);
		place_building(0, BT_SPIRE, 23, 104, 0);
		place_building(0, BT_SPIRE, 24, 106, 0);
		spawn_unit(1, UT_TANK, 26.5f * CELL, 102.2f * CELL);
		spawn_unit(1, UT_TANK, 27.6f * CELL, 103.8f * CELL);
		spawn_unit(1, UT_BUGGY, 25.8f * CELL, 103.0f * CELL);
		gs.sides[0].b_queue = BT_RACK;
		gs.sides[0].b_ready = 1;
		gs.sides[0].b_prog = 1.0f;
		gs.cursor_mode = MODE_PLACE;
		set_toast("ALIGNMENT SPIRE FIRING - PLACE GPU COMPUTE RACK");
		update_fow(0);
		*cam_tx = 19.0f * CELL, *cam_tz = 105.5f * CELL, *cam_yaw = -0.10f, *cam_dist = 98.0f;
	} else if (sc == 5) {
		/* Scene 5: `git push --force` Orbital Superweapon Strike on Enemy NE Base! */
		sim_init_match(FACTION_FRONTIER, 2, 3, 0x464f5243U, 0);
		place_building(0, BT_RADAR, 10, 105, 0);
		place_building(1, BT_REFINERY, 103, 18, 1);
		place_building(1, BT_CLI, 108, 20, 0);
		place_building(1, BT_FOUNDRY, 103, 22, 0);
		place_building(1, BT_COIL, 101, 20, 0);
		spawn_unit(1, UT_TANK, 106.0f * CELL, 19.5f * CELL);
		spawn_unit(1, UT_TANK, 108.0f * CELL, 18.0f * CELL);
		for (int z = 8; z < 34; z++)
			for (int x = 94; x < 120; x++)
				fow_team_set(0, x, z, FOW_VISIBLE);
		gs.sides[0].super_ready = 1;
		fire_superweapon(0, 107.5f * CELL, 18.5f * CELL);
		*cam_tx = 107.0f * CELL, *cam_tz = 19.0f * CELL, *cam_yaw = 0.30f, *cam_dist = 106.0f;
	}
}

int cnc_main(int argc, char **argv, const struct backend *be)
{
	int w = 800, h = 600, res_set = 0;
	int check = 0, bench = 0, auto_mode = 0, sound_on = 1, hud_on = 1, audiotest = 0;
	int hold_s = 0, wait_s = 0, time_lim = 0, scene_id = 0;
	int quick_start = 0, force_menu = 0, cli_match_cfg = 0;
	int start_faction = FACTION_FRONTIER, start_diff = 1, start_map = 1;
	int start_map_n = 128, start_players = 2, start_team_mode = TEAM_MODE_FFA, players_explicit = 0;
	int start_campaign = -1, start_mission = 0;
	uint32_t seed = 0x434e4331U;
	float gamma_v = 1.0f;

	for (int i = 1; i < argc; i++) {
		const char *a = argv[i];
		if (str_eq(a, "-res") && i + 1 < argc) {
			res_set = 1;
			if (parse_res(argv[++i], &w, &h) != 0)
				w = -1, h = -1;
		} else if (str_eq(a, "-check")) {
			check = 1;
		} else if (str_eq(a, "-bench") && i + 1 < argc) {
			if (parse_int(argv[++i], &bench) != 0 || bench < 1)
				bench = 1;
		} else if (str_eq(a, "-auto") || str_eq(a, "-spectator")) {
			auto_mode = 1;
		} else if (str_eq(a, "-quick") || str_eq(a, "-nomenu")) {
			quick_start = 1;
		} else if (str_eq(a, "-menu")) {
			force_menu = 1;
		} else if (str_eq(a, "-classic")) {
			gs.classic_mouse = 1;
		} else if (str_eq(a, "-faction") && i + 1 < argc) {
			const char *fv = argv[++i];
			start_faction = (str_eq(fv, "syndicate") || str_eq(fv, "2")) ? FACTION_SYNDICATE : FACTION_FRONTIER;
			cli_match_cfg = 1;
		} else if (str_eq(a, "-diff") && i + 1 < argc) {
			const char *dv = argv[++i];
			start_diff = str_eq(dv, "easy") ? 0 : str_eq(dv, "hard") ? 2 : 1;
			cli_match_cfg = 1;
		} else if (str_eq(a, "-map") && i + 1 < argc) {
			parse_int(argv[++i], &start_map);
			cli_match_cfg = 1;
		} else if (str_eq(a, "-size") && i + 1 < argc) {
			parse_int(argv[++i], &start_map_n);
			cli_match_cfg = 1;
		} else if (str_eq(a, "-players") && i + 1 < argc) {
			parse_int(argv[++i], &start_players);
			players_explicit = 1;
			cli_match_cfg = 1;
		} else if (str_eq(a, "-teams") && i + 1 < argc) {
			const char *tv = argv[++i];
			if (str_eq(tv, "2v2") || str_eq(tv, "2")) {
				start_team_mode = TEAM_MODE_2V2;
				if (!players_explicit)
					start_players = 4;
			} else {
				start_team_mode = TEAM_MODE_FFA;
			}
			cli_match_cfg = 1;
		} else if (str_eq(a, "-scene") && i + 1 < argc) {
			parse_int(argv[++i], &scene_id);
		} else if (str_eq(a, "-seed") && i + 1 < argc) {
			seed = parse_uint_any(argv[++i]);
		} else if (str_eq(a, "-nosound")) {
			sound_on = 0;
		} else if (str_eq(a, "-hud")) {
			hud_on = 1;
		} else if (str_eq(a, "-nohud")) {
			hud_on = 0;
		} else if (str_eq(a, "-gamma") && i + 1 < argc) {
			gamma_v = parse_float_or(argv[++i], 1.0f);
		} else if (str_eq(a, "-hold") && i + 1 < argc) {
			parse_int(argv[++i], &hold_s);
		} else if (str_eq(a, "-wait") && i + 1 < argc) {
			parse_int(argv[++i], &wait_s);
		} else if (str_eq(a, "-time") && i + 1 < argc) {
			parse_int(argv[++i], &time_lim);
		} else if (str_eq(a, "-tag") && i + 1 < argc) {
			log_tag = argv[++i];
		} else if (str_eq(a, "-log") && i + 1 < argc) {
			i++;
		} else if (str_eq(a, "-audiotest")) {
			audiotest = 1;
		} else if (str_eq(a, "-campaign") && i + 1 < argc) {
			const char *cv = argv[++i];
			start_campaign = (str_eq(cv, "syndicate") || str_eq(cv, "2") || str_eq(cv, "s")) ?
					 CAMP_SYNDICATE : CAMP_FRONTIER;
			cli_match_cfg = 1;
			quick_start = 1;
		} else if (str_eq(a, "-mission") && i + 1 < argc) {
			parse_int(argv[++i], &start_mission);
			if (start_mission < 1) start_mission = 1;
			if (start_mission > CAMP_MISSIONS) start_mission = CAMP_MISSIONS;
			start_mission -= 1; /* CLI is 1-based */
			cli_match_cfg = 1;
		}
	}
	/* Default to 640x480 when -check/-bench is run without explicit -res for harness parity */
	if (!res_set && (check || bench)) {
		w = 640, h = 480;
	}

	if (audiotest)
		return run_audiotest();
	if (wait_s > 0)
		plat_sleep(wait_s * 1000);

	const char *mode = (check && bench) ? "check+bench" : check ? "check" : bench ? "bench" : auto_mode ? "auto" : "game";
	cnc_log("START api=%s res=%dx%d mode=%s", be->name, w, h, mode);

	if (!be->res_ok(w, h)) {
		char ok_list[128];
		list_res_for(be, ok_list, sizeof(ok_list));
		cnc_log("ERROR %s can't open %dx%d (it can: %s)", be->name, w, h, ok_list);
		cnc_log("CLOSED");
		return 2;
	}

	R = be;
	cnc_view.w = w, cnc_view.h = h;
	cnc_view.vp_w = w - sidebar_width(h);
	cnc_view.f = (float)(h * 0.866);
	cnc_view.znear = 2.0f, cnc_view.zfar = 680.0f;

	uint32_t t_open0 = plat_us();
	if (be->open(w, h) != 0) {
		cnc_log("ERROR %s open %dx%d failed", be->name, w, h);
		cnc_log("CLOSED");
		return 2;
	}
	uint32_t open_ms = (plat_us() - t_open0) / 1000U;
	char wrev[80] = "host";
	if (!plat_wrapper_rev(wrev, sizeof(wrev)))
		str_copy(wrev, "native", sizeof(wrev));
	cnc_log("VERSION %s, wrapper %s, opened %dx%d in %u ms", be->version(), wrev, w, h, open_ms);

	build_meshes();
	build_textures(be);
	if (gamma_v != 1.0f)
		be->gamma(gamma_v);

	int rc = 0;

	/* 1. Optional -check verification */
	if (check) {
		setup_check_scene();
		render_battlefield(0.0f, be->name, 60.0f, 1, 0, CURSOR_NORMAL, 1, NULL);
		if (!be->read()) {
			cnc_log("CHECK part=battlefield FAIL backbuffer read failed");
			rc = 1;
		} else {
			struct probe pr[5];
			int bad = collect_probes(be, pr);
			for (int i = 0; i < 5; i++) {
				if (!pr[i].ok)
					cnc_log("PROBE_FAIL %s at (%d,%d) rgb=%02x%02x%02x",
						pr[i].name, pr[i].x, pr[i].y, pr[i].rgb[0], pr[i].rgb[1], pr[i].rgb[2]);
			}
			if (bad == 0)
				cnc_log("CHECK part=battlefield PASS 5 probes");
			else {
				cnc_log("CHECK part=battlefield FAIL %d of 5 probes", bad);
				rc = 1;
			}
			if (hold_s > 0 && !bench) {
				be->swap(1);
				for (int i = 0; i < 5; i++)
					cnc_log("PROBE %d %d %02x%02x%02x", pr[i].x, pr[i].y,
						pr[i].rgb[0], pr[i].rgb[1], pr[i].rgb[2]);
				cnc_log("FRAME");
				plat_sleep(hold_s * 1000);
			}
		}
		if (!bench) {
			cnc_log(rc == 0 ? "PASS" : "FAIL check failed");
			be->close(1);
			cnc_log("CLOSED");
			return rc;
		}
	}

	/* 2. Optional -bench N unthrottled benchmark */
	if (bench > 0) {
		sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed, 1);
		cam_setup(20.0f * CELL, 0.0f, (float)(gs.map_n - 22) * CELL, 0.0f, -0.92f, 118.0f);
		uint32_t tb0 = plat_us();
		for (int f = 0; f < bench; f++) {
			sim_tick(1.0f / 30.0f);
			render_battlefield(f * (1.0f / 60.0f), be->name, 60.0f, hud_on, 0, CURSOR_NORMAL, 0, NULL);
			be->swap(0);
		}
		double secs = (plat_us() - tb0) * 1e-6;
		if (secs < 1e-6) secs = 1e-6;
		cnc_log("BENCH part=battlefield frames=%d secs=%.2f fps=%.1f", bench, secs, bench / secs);
		if (hold_s > 0)
			plat_sleep(hold_s * 1000);
		cnc_log(rc == 0 ? "PASS" : "FAIL check failed");
		be->close(1);
		cnc_log("CLOSED");
		return rc;
	}

	/* 3. Interactive / Skirmish RTS Game Loop */
	int open_startup_menu = force_menu || (!quick_start && !auto_mode && scene_id == 0 && time_lim == 0 && !cli_match_cfg);
	struct menu_cfg mcfg = {
		start_faction, start_map, start_map_n, start_players, start_team_mode, start_diff, seed,
		start_campaign >= 0 ? 1 : 0,
		start_campaign >= 0 ? start_campaign :
			(start_faction == FACTION_SYNDICATE ? CAMP_SYNDICATE : CAMP_FRONTIER),
		start_mission
	};
	if (start_campaign >= 0 && !auto_mode && scene_id == 0) {
		/* Unlock selected mission for CLI smoke / continue-from */
		if (camp_progress[start_campaign] < start_mission + 1)
			camp_progress[start_campaign] = start_mission + 1;
		campaign_begin(start_campaign, start_mission);
		gs.menu_open = 0;
		gs.match_started = 1;
		open_startup_menu = 0;
	} else {
		sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode,
				  seed, open_startup_menu ? 1 : auto_mode);
		gs.menu_open = open_startup_menu ? 1 : 0;
		gs.match_started = open_startup_menu ? 0 : 1;
	}
	float cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
	float cam_yaw = 0.0f, cam_pitch = -0.92f, cam_dist = auto_mode ? 156.0f : 118.0f;
	if (scene_id >= 1 && scene_id <= 5)
		setup_showcase_scene(scene_id, &cam_tx, &cam_tz, &cam_yaw, &cam_dist);
	gs.mx = open_startup_menu ? (cnc_view.w / 2) : (cnc_view.vp_w / 2);
	gs.my = cnc_view.h / 2;

	if (sound_on)
		plat_audio_init(1);

	int res_idx = 0;
	for (int i = 0; i < NRES; i++)
		if (RES[i][0] == w && RES[i][1] == h)
			res_idx = i;

	int show_fps = 0, running = 1;
	int last_group_key = -1;
	uint32_t last_group_us = 0, last_click_us = 0;
	uint32_t t_start = plat_us(), t_prev = t_start;
	float fps_smooth = 60.0f, world_t = 0.0f;

	while (running) {
		uint32_t now = plat_us();
		float dt = (now - t_prev) * 1e-6f;
		t_prev = now;
		if (dt < 0.0005f) dt = 0.0005f;
		if (dt > 0.08f) dt = 0.08f;
		world_t += dt;

		fps_smooth = fps_smooth * 0.92f + (1.0f / dt) * 0.08f;
		frame_ms_hist[frame_ms_idx++ % 120] = dt * 1000.0f;

		if (time_lim > 0 && (now - t_start) >= (uint32_t)time_lim * 1000000U)
			break;

		struct plat_input in;
		memset(&in, 0, sizeof(in));
		plat_poll_input(&in);
		gs.mx = in.mx < 0 ? 0 : in.mx >= cnc_view.w ? cnc_view.w - 1 : in.mx;
		gs.my = in.my < 0 ? 0 : in.my >= cnc_view.h ? cnc_view.h - 1 : in.my;

		/* Interactive Skirmish Command Menu Mode (Live 3D Backdrop + Tactical Setup) */
		if (gs.menu_open) {
			int menu_act = 0;
			int mkey;
			while ((mkey = plat_key()) != 0) {
				if (mkey == CKEY_ESC) {
					if (gs.match_started)
						menu_act = 3;
					else
						menu_act = 4;
				} else if (mkey == 'm' || mkey == 'M') {
					if (gs.match_started)
						menu_act = 3;
				} else if (mkey == CKEY_ENTER) {
					menu_act = (mcfg.mode == 1) ? 5 : 1;
				} else if (mkey == 'p' || mkey == 'P') {
					if (mcfg.mode == 0)
						menu_act = 2;
				} else if (mkey == 'f' || mkey == 'F') {
					show_fps = !show_fps;
				} else if (mkey == 'g' || mkey == 'G') {
					gamma_v += 0.2f;
					if (gamma_v > 1.85f) gamma_v = 1.0f;
					be->gamma(gamma_v);
				} else if (mkey == 'r' || mkey == 'R') {
					for (int step = 1; step <= NRES; step++) {
						int ni = (res_idx + step) % NRES;
						if (!be->res_ok(RES[ni][0], RES[ni][1]))
							continue;
						be->close(0);
						if (be->open(RES[ni][0], RES[ni][1]) == 0) {
							res_idx = ni;
							cnc_view.w = RES[ni][0], cnc_view.h = RES[ni][1];
							cnc_view.vp_w = cnc_view.w - sidebar_width(cnc_view.h);
							cnc_view.f = (float)(cnc_view.h * 0.866);
							build_textures(be);
							be->gamma(gamma_v);
						} else {
							be->open(cnc_view.w, cnc_view.h);
							build_textures(be);
						}
						break;
					}
				}
			}
			if (in.click_l) {
				int ca = skirmish_menu_ui(&mcfg, gs.mx, gs.my, 0, 1);
				if (ca != 0)
					menu_act = ca;
			}
			if (menu_act == 10) {
				cnc_sfx(SFX_SELECT);
				if (!gs.match_started) {
					sim_init_match_ex(mcfg.faction, mcfg.diff, mcfg.map_id, mcfg.map_n,
							  mcfg.players, mcfg.team_mode, mcfg.seed, 1);
					gs.menu_open = 1;
					gs.match_started = 0;
				}
			} else if (menu_act == 5) {
				if (!camp_mission_unlocked(mcfg.camp_side, mcfg.camp_mission))
					mcfg.camp_mission = 0;
				campaign_begin(mcfg.camp_side, mcfg.camp_mission);
				start_faction = mcfg.faction;
				start_map = camp_missions[mcfg.camp_side][mcfg.camp_mission].map_id;
				start_map_n = camp_missions[mcfg.camp_side][mcfg.camp_mission].map_n;
				start_diff = camp_missions[mcfg.camp_side][mcfg.camp_mission].ai_diff;
				start_players = 2;
				start_team_mode = TEAM_MODE_FFA;
				gs.menu_open = 0;
				gs.match_started = 1;
				cam_tx = 18.0f * CELL;
				cam_tz = (float)(gs.map_n - 21) * CELL;
				cam_yaw = 0.0f;
				cam_dist = 118.0f;
				cnc_sfx(SFX_PLACE);
			} else if (menu_act == 1 || menu_act == 2) {
				start_faction = mcfg.faction;
				start_diff = mcfg.diff;
				start_map = mcfg.map_id;
				start_map_n = mcfg.map_n;
				start_players = mcfg.players;
				start_team_mode = mcfg.team_mode;
				seed = mcfg.seed;
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n,
						  start_players, start_team_mode, seed, menu_act == 2 ? 1 : 0);
				gs.menu_open = 0;
				gs.match_started = 1;
				cam_tx = 18.0f * CELL;
				cam_tz = (float)(gs.map_n - 21) * CELL;
				cam_yaw = 0.0f;
				cam_dist = (menu_act == 2) ? 156.0f : 118.0f;
				cnc_sfx(SFX_PLACE);
			} else if (menu_act == 3) {
				gs.menu_open = 0;
				cnc_sfx(SFX_SELECT);
			} else if (menu_act == 4) {
				running = 0;
			}
			if (!running)
				break;
			if (gs.menu_open) {
				if (!gs.match_started) {
					float c_rad = gs.map_n * 0.16f * CELL;
					float oy = world_t * 0.14f;
					float otx = gs.map_n * 0.5f * CELL + cosf(oy) * c_rad;
					float otz = gs.map_n * 0.5f * CELL + sinf(oy) * c_rad;
					cam_setup(otx, terrain_y(otx, otz), otz, oy + 1.57f, -0.86f, 152.0f);
					sim_tick(dt);
				} else {
					cam_setup(cam_tx, terrain_y(cam_tx, cam_tz), cam_tz, cam_yaw, cam_pitch, cam_dist);
				}
				if (sound_on)
					plat_audio_tick();
				render_battlefield(world_t, be->name, fps_smooth, 0, show_fps, CURSOR_NORMAL, 0, &mcfg);
				be->swap(1);
				continue;
			}
		}

		/* Mission briefing gate — freeze input until acknowledged */
		if (gs.briefing_open) {
			int bkey;
			while ((bkey = plat_key()) != 0) {
				if (bkey == CKEY_ENTER || bkey == CKEY_ESC || bkey == ' ') {
					gs.briefing_open = 0;
					cnc_sfx(SFX_SELECT);
				}
			}
			if (in.click_l || in.click_r) {
				gs.briefing_open = 0;
				cnc_sfx(SFX_SELECT);
			}
			cam_setup(cam_tx, terrain_y(cam_tx, cam_tz), cam_tz, cam_yaw, cam_pitch, cam_dist);
			if (sound_on)
				plat_audio_tick();
			render_battlefield(world_t, be->name, fps_smooth, hud_on, show_fps, CURSOR_NORMAL, 0, NULL);
			be->swap(1);
			continue;
		}

		/* One-shot Hotkeys */
		int key;
		while ((key = plat_key()) != 0) {
			if (key == CKEY_ESC) {
				if (gs.cursor_mode != MODE_NORMAL)
					gs.cursor_mode = MODE_NORMAL;
				else
					running = 0;
			} else if (key == CKEY_ENTER && gs.camp_active && gs.victory != 0) {
				campaign_begin(gs.camp_side, gs.camp_mission);
				cam_tx = 18.0f * CELL;
				cam_tz = (float)(gs.map_n - 21) * CELL;
				cnc_sfx(SFX_PLACE);
			} else if (key == 'm' || key == 'M') {
				mcfg.faction = start_faction;
				mcfg.map_id = start_map;
				mcfg.map_n = start_map_n;
				mcfg.players = start_players;
				mcfg.team_mode = start_team_mode;
				mcfg.diff = start_diff;
				if (gs.camp_active) {
					mcfg.mode = 1;
					mcfg.camp_side = gs.camp_side;
					mcfg.camp_mission = gs.camp_mission;
					if (gs.victory > 0 && gs.camp_mission + 1 < CAMP_MISSIONS &&
					    camp_mission_unlocked(gs.camp_side, gs.camp_mission + 1))
						mcfg.camp_mission = gs.camp_mission + 1;
				}
				gs.cursor_mode = MODE_NORMAL;
				gs.menu_open = 1;
				cnc_sfx(SFX_SELECT);
			} else if (key == CKEY_F1) {
				start_faction = FACTION_FRONTIER;
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed ^ now, gs.player_ai);
				cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
			} else if (key == CKEY_F2) {
				start_faction = FACTION_SYNDICATE;
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed ^ now, gs.player_ai);
				cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
			} else if (key == CKEY_F3) {
				start_map = (start_map % 5) + 1;
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed ^ now, gs.player_ai);
				cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
				char mb[64];
				cnc_fmt(mb, sizeof(mb), "MAP %d: %s (%dx%d)", start_map, map_title_of(start_map), gs.map_n, gs.map_n);
				set_toast(mb);
			} else if (key == CKEY_F4) {
				start_map_n = (start_map_n < 160) ? 192 : (start_map_n < 224) ? 256 : 128;
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed ^ now, gs.player_ai);
				cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
				char sb[64];
				cnc_fmt(sb, sizeof(sb), "MAP SIZE: %dx%d %s",
					gs.map_n, gs.map_n, gs.map_n == 256 ? "(MEGA MAP!)" : gs.map_n == 192 ? "(LARGE)" : "(STANDARD)");
				set_toast(sb);
			} else if (key == CKEY_F5) {
				/* Cycle: 2P (1v1) -> 4P FFA -> 4P 2v2 Coalitions -> 3P FFA -> 2P */
				if (start_players == 2) {
					start_players = 4, start_team_mode = TEAM_MODE_FFA;
				} else if (start_players == 4 && start_team_mode == TEAM_MODE_FFA) {
					start_players = 4, start_team_mode = TEAM_MODE_2V2;
				} else if (start_players == 4 && start_team_mode == TEAM_MODE_2V2) {
					start_players = 3, start_team_mode = TEAM_MODE_FFA;
				} else {
					start_players = 2, start_team_mode = TEAM_MODE_FFA;
				}
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed ^ now, gs.player_ai);
				cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
			} else if (key == CKEY_F6) {
				start_diff = (start_diff + 1) % 3;
				sim_init_match_ex(start_faction, start_diff, start_map, start_map_n, start_players, start_team_mode, seed ^ now, gs.player_ai);
				cam_tx = 18.0f * CELL, cam_tz = (float)(gs.map_n - 21) * CELL;
				set_toast(start_diff == 2 ? "AI DIFFICULTY: HARD" : start_diff == 0 ? "AI DIFFICULTY: EASY" : "AI DIFFICULTY: NORMAL");
			} else if (key == CKEY_TAB) {
				if (gs.player_ai) {
					gs.spec_team = (gs.spec_team + 1) % gs.num_teams;
					char tb[64];
					cnc_fmt(tb, sizeof(tb), "SIDEBAR INSPECTING: PLAYER %d (%s)",
						gs.spec_team + 1, side_corner_tag(gs.spec_team));
					set_toast(tb);
				}
			} else if (key == 'c' || key == 'C') {
				if (gs.player_ai) {
					gs.auto_cam = !gs.auto_cam;
					set_toast(gs.auto_cam ? "SPECTATOR AUTO-DIRECTOR CAM: ON [C]" : "SPECTATOR FREE CAMERA: ON");
				}
			} else if (key == 'h' || key == 'H') {
				int ht = gs.player_ai ? (gs.spec_team % gs.num_teams) : 0;
				for (int i = 0; i < MAX_BLDGS; i++) {
					if (gs.bldgs[i].active && gs.bldgs[i].team == ht && gs.bldgs[i].type == BT_HUB) {
						cam_tx = gs.bldgs[i].x, cam_tz = gs.bldgs[i].z;
						gs.auto_cam = 0;
						break;
					}
				}
			} else if (key == CKEY_SPACE) {
				cam_tx = gs.alert_x, cam_tz = gs.alert_z;
				gs.auto_cam = 0;
			} else if (key == 'd' || key == 'D') {
				if (!gs.player_ai)
					deploy_selected_init_rig();
			} else if (key == 'a' || key == 'A') {
				if (!gs.player_ai && num_selected_units() > 0 && !in.cam_l)
					gs.cursor_mode = MODE_AMOVE;
			} else if (key == 'x' || key == 'X') {
				if (!gs.player_ai) {
					for (int i = 0; i < MAX_UNITS; i++)
						if (gs.units[i].active && gs.units[i].team == 0 && gs.units[i].selected)
							gs.units[i].order = UORDER_IDLE;
				}
			} else if (key == 't' || key == 'T') {
				/* Select all visible friendly units matching first selected type */
				int ut = -1, tm = 0;
				for (int i = 0; i < MAX_UNITS; i++)
					if (gs.units[i].active && (gs.player_ai || gs.units[i].team == 0) && gs.units[i].selected) {
						ut = gs.units[i].type;
						tm = gs.units[i].team;
						break;
					}
				if (ut >= 0) {
					for (int i = 0; i < MAX_UNITS; i++)
						if (gs.units[i].active && gs.units[i].team == tm && gs.units[i].type == ut)
							gs.units[i].selected = 1;
					cnc_sfx(SFX_SELECT);
				}
			} else if (key == 'p' || key == 'P') {
				gs.player_ai = !gs.player_ai;
				gs.auto_cam = 0;
				gs.cursor_mode = MODE_NORMAL;
				if (!gs.player_ai)
					clear_selection();
				set_toast(gs.player_ai ? "SPECTATOR MODE - FULL MAP & RADAR [WASD:FREE CAM  TAB:SIDE]" :
							 "MANUAL COMMAND RESTORED (FOG OF WAR ACTIVE)");
			} else if (key == 'k' || key == 'K') {
				gs.classic_mouse = !gs.classic_mouse;
				set_toast(gs.classic_mouse ? "CLASSIC LEFT-CLICK CONTROLS" : "MODERN RIGHT-CLICK RTS CONTROLS");
			} else if (key == 'f' || key == 'F') {
				show_fps = !show_fps;
			} else if (key == 'g' || key == 'G') {
				gamma_v += 0.2f;
				if (gamma_v > 1.85f) gamma_v = 1.0f;
				be->gamma(gamma_v);
			} else if (key == '=' || key == '+') {
				cam_dist -= 14.0f;
			} else if (key == '-' || key == '_') {
				cam_dist += 14.0f;
			} else if (key == 'r' || key == 'R') {
				for (int step = 1; step <= NRES; step++) {
					int ni = (res_idx + step) % NRES;
					if (!be->res_ok(RES[ni][0], RES[ni][1]))
						continue;
					be->close(0);
					if (be->open(RES[ni][0], RES[ni][1]) == 0) {
						res_idx = ni;
						cnc_view.w = RES[ni][0], cnc_view.h = RES[ni][1];
						cnc_view.vp_w = cnc_view.w - sidebar_width(cnc_view.h);
						cnc_view.f = (float)(cnc_view.h * 0.866);
						build_textures(be);
						be->gamma(gamma_v);
					} else {
						be->open(cnc_view.w, cnc_view.h);
						build_textures(be);
					}
					break;
				}
			} else if (key >= '1' && key <= '9') {
				int grp = key - '0';
				if (in.ctrl) {
					for (int i = 0; i < MAX_UNITS; i++)
						if (gs.units[i].active && gs.units[i].team == 0) {
							if (gs.units[i].selected)
								gs.units[i].group = (uint8_t)grp;
							else if (gs.units[i].group == grp)
								gs.units[i].group = 0;
						}
					set_toast("CONTROL GROUP ASSIGNED");
				} else {
					clear_selection();
					float gx_sum = 0, gz_sum = 0;
					int n = 0;
					for (int i = 0; i < MAX_UNITS; i++) {
						if (gs.units[i].active && gs.units[i].team == 0 && gs.units[i].group == grp) {
							gs.units[i].selected = 1;
							gx_sum += gs.units[i].x, gz_sum += gs.units[i].z;
							n++;
						}
					}
					if (n > 0) {
						cnc_sfx(SFX_SELECT);
						if (last_group_key == grp && (now - last_group_us) < 400000U) {
							cam_tx = gx_sum / n;
							cam_tz = gz_sum / n;
						}
						last_group_key = grp;
						last_group_us = now;
					}
				}
			}
		}

		/* Camera Scrolling (WASD / Arrows + Screen-Edge Scroll + Q/E Yaw + Zoom) */
		if (in.rot_l) cam_yaw -= 1.6f * dt;
		if (in.rot_r) cam_yaw += 1.6f * dt;
		if (in.wheel != 0) cam_dist -= in.wheel * 14.0f;
		float max_zoom = gs.player_ai ? 380.0f : 300.0f;
		if (cam_dist < 56.0f) cam_dist = 56.0f;
		if (cam_dist > max_zoom) cam_dist = max_zoom;

		float scr_spd = 115.0f * (cam_dist / 110.0f) * dt;
		float sx_in = (float)in.cam_r - (float)in.cam_l;
		float sz_in = (float)in.cam_d - (float)in.cam_u;
		/* Screen-edge scroll when mouse is at the edges (and not dragging band-box) */
		if (!gs.drag_active) {
			if (gs.mx <= 4) sx_in -= 1.0f;
			else if (gs.mx >= cnc_view.w - 5) sx_in += 1.0f;
			if (gs.my <= 4) sz_in -= 1.0f;
			else if (gs.my >= cnc_view.h - 5) sz_in += 1.0f;
		}
		if (sx_in != 0.0f || sz_in != 0.0f)
			gs.auto_cam = 0; /* immediately hand full camera control to user on pan! */
		float cy = cosf(cam_yaw), sy = sinf(cam_yaw);
		/* Up (sz_in < 0) moves North (-Z at yaw=0), Down (sz_in > 0) moves South (+Z), matching Minimap! */
		cam_tx += (cy * sx_in - sy * sz_in) * scr_spd;
		cam_tz += (sy * sx_in + cy * sz_in) * scr_spd;

		/* Optional Spectator Auto-Director Cam [C] (OFF by default — spectator camera is 100% independent!) */
		if (gs.player_ai && gs.auto_cam) {
			int focus_t = ((int)(world_t * 0.08f)) % gs.num_teams;
			for (int k = 0; k < gs.num_teams && gs.sides[focus_t].eliminated; k++)
				focus_t = (focus_t + 1) % gs.num_teams;
			float sx_u = 0.0f, sz_u = 0.0f;
			int nu = 0;
			for (int i = 0; i < MAX_UNITS; i++) {
				if (gs.units[i].active && gs.units[i].team == focus_t && gs.units[i].type != UT_HARVESTER) {
					sx_u += gs.units[i].x, sz_u += gs.units[i].z, nu++;
				}
			}
			float tx = nu > 0 ? (sx_u / nu) : gs.alert_x;
			float tz = nu > 0 ? (sz_u / nu) : gs.alert_z;
			cam_tx += (tx - cam_tx) * dt * 1.5f;
			cam_tz += (tz - cam_tz) * dt * 1.5f;
		}

		if (cam_tx < 6.0f * CELL) cam_tx = 6.0f * CELL;
		if (cam_tx > (gs.map_n - 6) * CELL) cam_tx = (gs.map_n - 6) * CELL;
		if (cam_tz < 6.0f * CELL) cam_tz = 6.0f * CELL;
		if (cam_tz > (gs.map_n - 6) * CELL) cam_tz = (gs.map_n - 6) * CELL;

		cam_setup(cam_tx, terrain_y(cam_tx, cam_tz), cam_tz, cam_yaw, cam_pitch, cam_dist);

		/* Update hovered world tile + unit/building under cursor (for name hints) */
		gs.hover_gx = -1, gs.hover_gz = -1;
		gs.hover_uid = -1;
		gs.hover_bid = -1;
		float hwx = 0, hwz = 0;
		if (gs.mx < cnc_view.vp_w && screen_to_plane(gs.mx, gs.my, 0.0f, &hwx, &hwz)) {
			int sz = (gs.cursor_mode == MODE_PLACE && gs.sides[0].b_queue > 0) ? binfo[gs.sides[0].b_queue].size : 1;
			gs.hover_gx = (int)(hwx / CELL) - sz / 2;
			gs.hover_gz = (int)(hwz / CELL) - sz / 2;
			if (!gs.menu_open && gs.cursor_mode == MODE_NORMAL && !gs.drag_active) {
				gs.hover_uid = pick_unit_near_screen(gs.mx, gs.my, -1, -1);
				if (gs.hover_uid < 0)
					gs.hover_bid = pick_bldg_at_world(hwx, hwz);
			}
		}

		/* Handle Mouse Clicks on Sidebar vs 3D Battlefield */
		compute_ui_layout(gs.player_ai ? (gs.spec_team % gs.num_teams) : 0);
		if (gs.mx >= cnc_view.vp_w && hud_on) {
			struct ui_hit uh = ui_hit_test(gs.mx, gs.my);
			if (uh.kind == 1 && (in.mb_l || in.click_l)) {
				/* Left-click/drag on Minimap jumps independent camera! */
				cam_tx = uh.rx * gs.map_n * CELL;
				cam_tz = uh.ry * gs.map_n * CELL;
				gs.auto_cam = 0;
			} else if (!gs.player_ai && uh.kind == 1 && in.click_r) {
				issue_world_order(uh.rx * gs.map_n * CELL, uh.ry * gs.map_n * CELL, -100, -100, 1);
			} else if (!gs.player_ai && in.click_l) {
				if (uh.kind == 2) {
					gs.cursor_mode = (gs.cursor_mode == MODE_REPAIR) ? MODE_NORMAL : MODE_REPAIR;
				} else if (uh.kind == 3) {
					gs.cursor_mode = (gs.cursor_mode == MODE_SELL) ? MODE_NORMAL : MODE_SELL;
				} else if (uh.kind == 4 && gs.sides[0].super_ready) {
					gs.cursor_mode = MODE_SUPER;
					set_toast("SELECT TARGET FOR SUPERWEAPON!");
				} else if (uh.kind == 5) {
					int locked = 0;
					for (int r = 0; r < ui_lay.n_bldg_btns; r++)
						if (ui_lay.bldg_list[r] == uh.id) {
							locked = ui_lay.bldg_locked[r];
							break;
						}
					if (locked) {
						set_toast(bldg_req(uh.id));
						cnc_sfx(SFX_SELECT);
					} else if (gs.sides[0].b_queue == uh.id && gs.sides[0].b_ready) {
						gs.cursor_mode = MODE_PLACE;
					} else {
						start_bldg_prod(0, uh.id);
						cnc_sfx(SFX_SELECT);
					}
				} else if (uh.kind == 6) {
					int locked = 0;
					for (int r = 0; r < ui_lay.n_unit_btns; r++)
						if (ui_lay.unit_list[r] == uh.id) {
							locked = ui_lay.unit_locked[r];
							break;
						}
					if (locked) {
						set_toast(unit_req(uh.id));
						cnc_sfx(SFX_SELECT);
					} else {
						queue_unit_prod(0, uh.id, in.shift ? 5 : 1);
						cnc_sfx(SFX_SELECT);
					}
				}
			} else if (!gs.player_ai && in.click_r) {
				if (uh.kind == 5 && gs.sides[0].b_queue == uh.id)
					cancel_bldg_prod(0);
				else if (uh.kind == 6)
					cancel_unit_prod(0, uh.id);
			}
		} else {
			/* 3D Battlefield Mouse Handling */
			if (in.click_r) {
				if (gs.cursor_mode != MODE_NORMAL) {
					gs.cursor_mode = MODE_NORMAL;
				} else if (gs.player_ai || gs.classic_mouse) {
					clear_selection();
				} else if (screen_to_plane(gs.mx, gs.my, 0.0f, &hwx, &hwz)) {
					issue_world_order(hwx, hwz, gs.mx, gs.my, 0);
				}
			}
			if (in.click_l) {
				if (!gs.player_ai && gs.cursor_mode == MODE_PLACE && gs.sides[0].b_ready) {
					int bt = gs.sides[0].b_queue;
					if (can_place_at(0, bt, gs.hover_gx, gs.hover_gz)) {
						place_building(0, bt, gs.hover_gx, gs.hover_gz, 1);
						gs.sides[0].b_queue = 0;
						gs.sides[0].b_ready = 0;
						gs.sides[0].b_prog = 0.0f;
						/* Shift+place wall/gate keeps chaining the fortification line */
						if (in.shift && bldg_is_fort(bt) && can_build_bldg(0, bt)) {
							start_bldg_prod(0, bt);
							gs.cursor_mode = MODE_PLACE;
							set_toast("FORT LINE - KEEP PLACING (SHIFT)");
						} else {
							gs.cursor_mode = MODE_NORMAL;
						}
						cnc_sfx(SFX_PLACE);
					} else {
						set_toast("CANNOT DEPLOY HERE!");
					}
				} else if (!gs.player_ai && gs.cursor_mode == MODE_REPAIR) {
					int bid = pick_bldg_at_world(hwx, hwz);
					if (bid >= 0 && gs.bldgs[bid].team == 0) {
						gs.bldgs[bid].repairing = !gs.bldgs[bid].repairing;
						cnc_sfx(SFX_SELECT);
					}
				} else if (!gs.player_ai && gs.cursor_mode == MODE_SELL) {
					int bid = pick_bldg_at_world(hwx, hwz);
					if (bid >= 0 && gs.bldgs[bid].team == 0) {
						gs.sides[0].tokens += binfo[gs.bldgs[bid].type].cost * 0.5f;
						destroy_building(bid);
						cnc_sfx(SFX_CASH);
						gs.cursor_mode = MODE_NORMAL;
					}
				} else if (!gs.player_ai && gs.cursor_mode == MODE_SUPER && gs.sides[0].super_ready) {
					fire_superweapon(0, hwx, hwz);
					gs.cursor_mode = MODE_NORMAL;
				} else if (!gs.player_ai && gs.cursor_mode == MODE_AMOVE) {
					issue_world_order(hwx, hwz, gs.mx, gs.my, 1);
					gs.cursor_mode = MODE_NORMAL;
				} else {
					gs.drag_active = 1;
					gs.drag_x0 = gs.mx;
					gs.drag_y0 = gs.my;
				}
			}
			if (in.rel_l && gs.drag_active) {
				gs.drag_active = 0;
				int dx = abs(gs.mx - gs.drag_x0), dy = abs(gs.my - gs.drag_y0);
				if (dx > 6 || dy > 6) {
					/* Band-box multi-select (own units in 1P, or inspect units in Spectator!) */
					if (!in.shift)
						clear_selection();
					int x0 = gs.drag_x0 < gs.mx ? gs.drag_x0 : gs.mx;
					int x1 = gs.drag_x0 > gs.mx ? gs.drag_x0 : gs.mx;
					int y0 = gs.drag_y0 < gs.my ? gs.drag_y0 : gs.my;
					int y1 = gs.drag_y0 > gs.my ? gs.drag_y0 : gs.my;
					int any = 0;
					for (int i = 0; i < MAX_UNITS; i++) {
						struct unit *u = &gs.units[i];
						if (!u->active || (!gs.player_ai && u->team != 0))
							continue;
						float sx, sy2;
						if (world_to_screen(u->x, u->y + 1.5f, u->z, &sx, &sy2) &&
						    sx >= x0 && sx <= x1 && sy2 >= y0 && sy2 <= y1) {
							u->selected = 1;
							any = 1;
						}
					}
					if (any)
						cnc_sfx(SFX_SELECT);
				} else {
					/* Point click: select unit/building (or inspect either AI in Spectator!) */
					int u_hit = pick_unit_near_screen(gs.mx, gs.my, gs.player_ai ? -1 : 0, -1);
					int b_hit = pick_bldg_at_world(hwx, hwz);
					if (!gs.player_ai && gs.classic_mouse && num_selected_units() > 0 && u_hit < 0 &&
					    (b_hit < 0 || gs.bldgs[b_hit].team != 0)) {
						issue_world_order(hwx, hwz, gs.mx, gs.my, 0);
					} else {
						int dbl = (now - last_click_us) < 320000U;
						last_click_us = now;
						if (!in.shift)
							clear_selection();
						if (u_hit >= 0) {
							gs.units[u_hit].selected = 1;
							if (gs.player_ai)
								gs.spec_team = gs.units[u_hit].team;
							if (dbl) {
								if (!gs.player_ai && gs.units[u_hit].type == UT_INIT_RIG) {
									deploy_selected_init_rig();
								} else {
									int ut = gs.units[u_hit].type, tm = gs.units[u_hit].team;
									for (int i = 0; i < MAX_UNITS; i++)
										if (gs.units[i].active && gs.units[i].team == tm && gs.units[i].type == ut)
											gs.units[i].selected = 1;
								}
							}
							cnc_sfx(SFX_SELECT);
						} else if (b_hit >= 0) {
							gs.bldgs[b_hit].selected = 1;
							if (gs.player_ai)
								gs.spec_team = gs.bldgs[b_hit].team;
							cnc_sfx(SFX_SELECT);
						}
					}
				}
			}
		}

		sim_tick(dt);
		if (sound_on)
			plat_audio_tick();

		int ctype = eval_cursor_type(gs.mx, gs.my);
		render_battlefield(world_t, be->name, fps_smooth, hud_on, show_fps, ctype, 0, NULL);
		be->swap(1);
	}

	if (sound_on)
		plat_audio_close();
	be->close(1);
	cnc_log("CLOSED");
	return 0;
}
