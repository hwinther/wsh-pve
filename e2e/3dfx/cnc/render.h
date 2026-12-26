/*
 * Tilted 3D RTS camera, exact screen-to-terrain raycast picking, 6-plane frustum clipper
 * (scissored cleanly to cnc_view.vp_w so the 3D battlefield never bleeds into the sidebar),
 * dynamic explosion/beam lighting, 3D laser/arc beams, and 2D HUD helpers.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_CNC_RENDER_H
#define WSH_CNC_RENDER_H

static const struct backend *R;
static struct dvtx batch[2048];
static int n_batch;
static struct rstate cur_st = {-2, 0, 0, 0, 0, 0, 0};

static void flush(void)
{
	if (n_batch > 0) {
		R->tris(batch, n_batch);
		n_batch = 0;
	}
}

static void set_state(int tex, uint8_t blend, uint8_t depth, uint8_t fog, uint8_t filter, uint8_t clamp, uint8_t mode2d)
{
	if (cur_st.tex == tex && cur_st.blend == blend && cur_st.depth == depth && cur_st.fog == fog &&
	    cur_st.filter == filter && cur_st.clamp == clamp && cur_st.mode2d == mode2d)
		return;
	flush();
	cur_st.tex = tex, cur_st.blend = blend, cur_st.depth = depth, cur_st.fog = fog;
	cur_st.filter = filter, cur_st.clamp = clamp, cur_st.mode2d = mode2d;
	R->state(&cur_st);
}

static void reset_state(void)
{
	n_batch = 0;
	cur_st.tex = -2;
}

/* --- Dynamic Point Lights (Token Shards, explosions, Spire beams, Coil arcs) --- */
#define MAX_DLIGHTS 24
struct dlight {
	float x, y, z;
	float r, g, b, rad2;
};
static struct dlight dlights[MAX_DLIGHTS];
static int n_dlights;

static void clear_dlights(void) { n_dlights = 0; }

static void add_dlight(float x, float y, float z, float r, float g, float b, float radius)
{
	if (n_dlights >= MAX_DLIGHTS)
		return;
	struct dlight *dl = &dlights[n_dlights++];
	dl->x = x, dl->y = y, dl->z = z;
	dl->r = r, dl->g = g, dl->b = b;
	dl->rad2 = radius * radius;
}

static void eval_dlight(float wx, float wy, float wz, float *lr, float *lg, float *lb)
{
	float r = 1.0f, g = 1.0f, b = 1.0f;
	for (int i = 0; i < n_dlights; i++) {
		const struct dlight *dl = &dlights[i];
		float dx = dl->x - wx, dy = dl->y - wy, dz = dl->z - wz;
		float d2 = dx * dx + dy * dy + dz * dz;
		if (d2 > dl->rad2 * 2.0f)
			continue;
		float att = dl->rad2 / (d2 + 0.35f * dl->rad2) - 0.36f;
		if (att > 0.0f) {
			r += dl->r * att;
			g += dl->g * att;
			b += dl->b * att;
		}
	}
	*lr = r > 1.55f ? 1.55f : r;
	*lg = g > 1.55f ? 1.55f : g;
	*lb = b > 1.55f ? 1.55f : b;
}

/* --- Tilted 3D RTS Camera & Exact Screen <-> World Raycast --- */
static struct {
	float tx, tz;   /* ground target focus point */
	float dist;     /* camera boom distance (zoom) */
	float yaw, pitch;
	float x, y, z;
	float rx[3], ux[3], fx[3];
} cam;

static void cam_setup(float tx, float ty_ground, float tz, float yaw, float pitch, float dist)
{
	cam.tx = tx, cam.tz = tz, cam.yaw = yaw, cam.pitch = pitch, cam.dist = dist;
	float cy = cosf(yaw), sy = sinf(yaw), cp = cosf(pitch), sp = sinf(pitch);
	/* Right-handed RTS camera: at yaw=0, +X is Right (East) and -Z is Up (North), matching Minimap! */
	cam.fx[0] = sy * cp, cam.fx[1] = sp, cam.fx[2] = -cy * cp;
	cam.rx[0] = cy, cam.rx[1] = 0.0f, cam.rx[2] = sy;
	cam.ux[0] = -sy * sp, cam.ux[1] = cp, cam.ux[2] = cy * sp;
	cam.x = tx - cam.fx[0] * dist;
	cam.y = ty_ground - cam.fx[1] * dist;
	cam.z = tz - cam.fx[2] * dist;
}

static void world_to_view(float wx, float wy, float wz, float *vx, float *vy, float *vz)
{
	float dx = wx - cam.x, dy = wy - cam.y, dz = wz - cam.z;
	*vx = dx * cam.rx[0] + dy * cam.rx[1] + dz * cam.rx[2];
	*vy = dx * cam.ux[0] + dy * cam.ux[1] + dz * cam.ux[2];
	*vz = dx * cam.fx[0] + dy * cam.fx[1] + dz * cam.fx[2];
}

/* Project a 3D world point to 2D battlefield screen pixels; returns 1 if in front of camera */
static int world_to_screen(float wx, float wy, float wz, float *sx, float *sy)
{
	float vx, vy, vz;
	world_to_view(wx, wy, wz, &vx, &vy, &vz);
	if (vz <= cnc_view.znear)
		return 0;
	float inv = cnc_view.f / vz;
	*sx = cnc_view.vp_w * 0.5f + vx * inv;
	*sy = cnc_view.h * 0.5f - vy * inv;
	return 1;
}

/* Unproject 2D screen pixel (mx, my) onto plane y = plane_y in world coordinates */
static int screen_to_plane(int mx, int my, float plane_y, float *out_wx, float *out_wz)
{
	float nx = ((float)mx - cnc_view.vp_w * 0.5f) / cnc_view.f;
	float ny = (cnc_view.h * 0.5f - (float)my) / cnc_view.f;
	float dx = cam.fx[0] + nx * cam.rx[0] + ny * cam.ux[0];
	float dy = cam.fx[1] + nx * cam.rx[1] + ny * cam.ux[1];
	float dz = cam.fx[2] + nx * cam.rx[2] + ny * cam.ux[2];
	if (dy >= -0.02f)
		return 0;
	float t = (plane_y - cam.y) / dy;
	if (t <= 0.0f)
		return 0;
	*out_wx = cam.x + dx * t;
	*out_wz = cam.z + dz * t;
	return 1;
}

/* --- 6-Plane View-Space Sutherland-Hodgman Clipper (clips horizontally to cnc_view.vp_w) --- */
struct cvtx {
	float vx, vy, vz;
	float r, g, b, a;
	float s, t;
};

static int clip_plane(const struct cvtx *in, int n, struct cvtx *out, int p, float k)
{
	if (n < 3)
		return 0;
	int m = 0;
	const struct cvtx *prev = &in[n - 1];
	float dp = p == 0 ? prev->vz - k : p == 1 ? k - prev->vz :
		   p == 2 ? prev->vx + k * prev->vz : p == 3 ? k * prev->vz - prev->vx :
		   p == 4 ? prev->vy + k * prev->vz : k * prev->vz - prev->vy;
	for (int i = 0; i < n; i++) {
		const struct cvtx *cur = &in[i];
		float dc = p == 0 ? cur->vz - k : p == 1 ? k - cur->vz :
			   p == 2 ? cur->vx + k * cur->vz : p == 3 ? k * cur->vz - cur->vx :
			   p == 4 ? cur->vy + k * cur->vz : k * cur->vz - cur->vy;
		if ((dp >= 0.0f) != (dc >= 0.0f)) {
			float f = dp / (dp - dc);
			struct cvtx *q = &out[m++];
			q->vx = prev->vx + (cur->vx - prev->vx) * f;
			q->vy = prev->vy + (cur->vy - prev->vy) * f;
			q->vz = prev->vz + (cur->vz - prev->vz) * f;
			q->r = prev->r + (cur->r - prev->r) * f;
			q->g = prev->g + (cur->g - prev->g) * f;
			q->b = prev->b + (cur->b - prev->b) * f;
			q->a = prev->a + (cur->a - prev->a) * f;
			q->s = prev->s + (cur->s - prev->s) * f;
			q->t = prev->t + (cur->t - prev->t) * f;
		}
		if (dc >= 0.0f)
			out[m++] = *cur;
		prev = cur;
		dp = dc;
	}
	return m;
}

static void emit_view_poly(const struct cvtx *in, int n)
{
	struct cvtx b0[16], b1[16];
	float kx = (cnc_view.vp_w * 0.5f) / cnc_view.f;
	float ky = (cnc_view.h * 0.5f) / cnc_view.f;
	int c = clip_plane(in, n, b0, 0, cnc_view.znear);
	c = clip_plane(b0, c, b1, 1, cnc_view.zfar);
	c = clip_plane(b1, c, b0, 2, kx);
	c = clip_plane(b0, c, b1, 3, kx);
	c = clip_plane(b1, c, b0, 4, ky);
	c = clip_plane(b0, c, b1, 5, ky);
	if (c < 3)
		return;
	float cx = cnc_view.vp_w * 0.5f, cy = cnc_view.h * 0.5f;
	struct dvtx pv[16];
	for (int i = 0; i < c; i++) {
		float oow = 1.0f / b1[i].vz;
		pv[i].vx = b1[i].vx, pv[i].vy = b1[i].vy, pv[i].vz = b1[i].vz;
		pv[i].oow = oow;
		pv[i].x = cx + b1[i].vx * cnc_view.f * oow;
		pv[i].y = cy - b1[i].vy * cnc_view.f * oow;
		pv[i].r = b1[i].r < 0 ? 0 : b1[i].r > 255 ? 255 : b1[i].r;
		pv[i].g = b1[i].g < 0 ? 0 : b1[i].g > 255 ? 255 : b1[i].g;
		pv[i].b = b1[i].b < 0 ? 0 : b1[i].b > 255 ? 255 : b1[i].b;
		pv[i].a = b1[i].a < 0 ? 0 : b1[i].a > 255 ? 255 : b1[i].a;
		pv[i].s = b1[i].s;
		pv[i].t = b1[i].t;
	}
	for (int i = 1; i + 1 < c; i++) {
		if (n_batch + 3 > (int)(sizeof(batch) / sizeof(batch[0])))
			flush();
		batch[n_batch++] = pv[0];
		batch[n_batch++] = pv[i];
		batch[n_batch++] = pv[i + 1];
	}
}

/* Draw a sculpted 3D mesh with team color, Fog-of-War brightness, damage flash, and optional cloak alpha */
static void draw_mesh_rts(int id, float wx, float wy, float wz, float yaw, float scale,
			  uint32_t team_rgb, uint32_t glow_override, float fow_mul, float flash, float alpha)
{
	float vx0, vy0, vz0;
	world_to_view(wx, wy + 2.0f, wz, &vx0, &vy0, &vz0);
	if (vz0 < cnc_view.znear - 20.0f || vz0 > cnc_view.zfar + 20.0f)
		return;
	float kx = (cnc_view.vp_w * 0.5f) / cnc_view.f;
	if (fabsf(vx0) > kx * (vz0 > 10.0f ? vz0 : 10.0f) + 28.0f)
		return;

	float lr, lg, lb;
	eval_dlight(wx, wy + 2.0f, wz, &lr, &lg, &lb);
	lr *= fow_mul, lg *= fow_mul, lb *= fow_mul;

	float tr = ((team_rgb >> 16) & 0xff) * (1.0f / 255.0f);
	float tg = ((team_rgb >> 8) & 0xff) * (1.0f / 255.0f);
	float tb = (team_rgb & 0xff) * (1.0f / 255.0f);

	float cy = cosf(yaw), sy = sinf(yaw);
	float a255 = alpha * 255.0f;
	const struct mesh_span *ms = &meshes[id];
	for (int i = 0; i < ms->count; i++) {
		const struct mtri *mt = &mtris[ms->first + i];
		struct cvtx cv[3];
		float mr = mt->r, mg = mt->g, mb = mt->b;
		if (mt->flags & MFLAG_TEAM) {
			mr *= tr, mg *= tg, mb *= tb;
		}
		if (mt->flags & MFLAG_GLOW) {
			if (glow_override) {
				mr = (float)((glow_override >> 16) & 0xff);
				mg = (float)((glow_override >> 8) & 0xff);
				mb = (float)(glow_override & 0xff);
			}
			mr *= fow_mul, mg *= fow_mul, mb *= fow_mul;
		} else {
			mr = mr * lr + flash * 140.0f;
			mg = mg * lg + flash * 100.0f;
			mb = mb * lb + flash * 80.0f;
		}
		for (int k = 0; k < 3; k++) {
			float lx = mt->v[k][0] * scale, ly = mt->v[k][1] * scale, lz = mt->v[k][2] * scale;
			float px = wx + lx * cy + lz * sy;
			float py = wy + ly;
			float pz = wz - lx * sy + lz * cy;
			world_to_view(px, py, pz, &cv[k].vx, &cv[k].vy, &cv[k].vz);
			cv[k].r = mr, cv[k].g = mg, cv[k].b = mb, cv[k].a = a255;
			cv[k].s = mt->u[k], cv[k].t = mt->t[k];
		}
		emit_view_poly(cv, 3);
	}
}

/* Soft dark ground-hugging shadow disc (projected slightly NE away from upper-SW sun) */
static void draw_ground_shadow(float wx, float wy, float wz, float rx, float rz, float alpha)
{
	float cx = wx + 0.85f, cy = wy + 0.12f, cz = wz - 0.75f;
	struct cvtx q[4];
	float px[4] = {cx - rx, cx + rx, cx + rx, cx - rx};
	float pz[4] = {cz - rz, cz - rz, cz + rz, cz + rz};
	float us[4] = {0, 1, 1, 0}, vt[4] = {0, 0, 1, 1};
	float a = alpha * 255.0f;
	for (int k = 0; k < 4; k++) {
		world_to_view(px[k], cy, pz[k], &q[k].vx, &q[k].vy, &q[k].vz);
		q[k].r = 0.0f, q[k].g = 0.0f, q[k].b = 0.0f, q[k].a = a;
		q[k].s = us[k], q[k].t = vt[k];
	}
	emit_view_poly(q, 4);
}

/* Camera-facing 3D billboard flare (explosions, muzzle flashes, smoke puffs) */
static void draw_billboard(float wx, float wy, float wz, float rad, uint32_t rgb, float alpha)
{
	float vx, vy, vz;
	world_to_view(wx, wy, wz, &vx, &vy, &vz);
	if (vz <= cnc_view.znear || vz >= cnc_view.zfar)
		return;
	float r = (float)((rgb >> 16) & 0xff), g = (float)((rgb >> 8) & 0xff), b = (float)(rgb & 0xff);
	float a = alpha * 255.0f;
	struct cvtx q[4] = {
		{vx - rad, vy + rad, vz, r, g, b, a, 0, 0},
		{vx + rad, vy + rad, vz, r, g, b, a, 1, 0},
		{vx + rad, vy - rad, vz, r, g, b, a, 1, 1},
		{vx - rad, vy - rad, vz, r, g, b, a, 0, 1},
	};
	emit_view_poly(q, 4);
}

/* Glowing 3D beam ribbon between two world points (Alignment Spire laser & Overclock Coil arcs!) */
static void draw_beam_3d(float x0, float y0, float z0, float x1, float y1, float z1,
			 float width, uint32_t rgb, float alpha)
{
	float vx0, vy0, vz0, vx1, vy1, vz1;
	world_to_view(x0, y0, z0, &vx0, &vy0, &vz0);
	world_to_view(x1, y1, z1, &vx1, &vy1, &vz1);
	if (vz0 <= cnc_view.znear && vz1 <= cnc_view.znear)
		return;
	float dx = vx1 - vx0, dy = vy1 - vy0;
	float l = sqrtf(dx * dx + dy * dy);
	float nx = l > 1e-4f ? (-dy / l * width) : 0.0f;
	float ny = l > 1e-4f ? (dx / l * width) : width;
	float r = (float)((rgb >> 16) & 0xff), g = (float)((rgb >> 8) & 0xff), b = (float)(rgb & 0xff);
	float a = alpha * 255.0f;
	struct cvtx q[4] = {
		{vx0 + nx, vy0 + ny, vz0, r, g, b, a, 0, 0.5f},
		{vx1 + nx, vy1 + ny, vz1, r, g, b, a, 1, 0.5f},
		{vx1 - nx, vy1 - ny, vz1, r, g, b, a, 1, 0.5f},
		{vx0 - nx, vy0 - ny, vz0, r, g, b, a, 0, 0.5f},
	};
	emit_view_poly(q, 4);
}

/* --- 2D HUD & Sidebar Primitives --- */
static void hud_quad(float x0, float y0, float x1, float y1, uint32_t argb)
{
	set_state(-1, ((argb >> 24) < 255) ? BLEND_ALPHA : BLEND_NONE, DEPTH_OFF, 0, 0, CLAMP_ALL, 1);
	if (n_batch + 6 > (int)(sizeof(batch) / sizeof(batch[0])))
		flush();
	float a = (float)((argb >> 24) & 0xff), r = (float)((argb >> 16) & 0xff);
	float g = (float)((argb >> 8) & 0xff), b = (float)(argb & 0xff);
	struct dvtx v[4] = {
		{x0, y0, 1.0f, 0, 0, 1, r, g, b, a, 0, 0},
		{x1, y0, 1.0f, 0, 0, 1, r, g, b, a, 1, 0},
		{x1, y1, 1.0f, 0, 0, 1, r, g, b, a, 1, 1},
		{x0, y1, 1.0f, 0, 0, 1, r, g, b, a, 0, 1},
	};
	batch[n_batch++] = v[0], batch[n_batch++] = v[1], batch[n_batch++] = v[2];
	batch[n_batch++] = v[0], batch[n_batch++] = v[2], batch[n_batch++] = v[3];
}

static void hud_box_outline(float x0, float y0, float x1, float y1, float t, uint32_t argb)
{
	hud_quad(x0, y0, x1, y0 + t, argb);
	hud_quad(x0, y1 - t, x1, y1, argb);
	hud_quad(x0, y0, x0 + t, y1, argb);
	hud_quad(x1 - t, y0, x1, y1, argb);
}

static void hud_line(float x0, float y0, float x1, float y1, float w, uint32_t argb)
{
	float dx = x1 - x0, dy = y1 - y0;
	float l = sqrtf(dx * dx + dy * dy);
	if (l < 0.2f)
		return;
	float nx = -dy / l * (w * 0.5f), ny = dx / l * (w * 0.5f);
	set_state(-1, ((argb >> 24) < 255) ? BLEND_ALPHA : BLEND_NONE, DEPTH_OFF, 0, 0, CLAMP_ALL, 1);
	if (n_batch + 6 > (int)(sizeof(batch) / sizeof(batch[0])))
		flush();
	float a = (float)((argb >> 24) & 0xff), r = (float)((argb >> 16) & 0xff);
	float g = (float)((argb >> 8) & 0xff), b = (float)(argb & 0xff);
	struct dvtx v[4] = {
		{x0 + nx, y0 + ny, 1.0f, 0, 0, 1, r, g, b, a, 0, 0},
		{x1 + nx, y1 + ny, 1.0f, 0, 0, 1, r, g, b, a, 1, 0},
		{x1 - nx, y1 - ny, 1.0f, 0, 0, 1, r, g, b, a, 1, 1},
		{x0 - nx, y0 - ny, 1.0f, 0, 0, 1, r, g, b, a, 0, 1},
	};
	batch[n_batch++] = v[0], batch[n_batch++] = v[1], batch[n_batch++] = v[2];
	batch[n_batch++] = v[0], batch[n_batch++] = v[2], batch[n_batch++] = v[3];
}

/*
 * The font is point sampled, so a glyph pixel has to be a whole number of screen pixels, on whole
 * pixels: scaled by anything else, strokes are doubled, and below 1 dropped. sc is the size a text
 * should have (1: 6 pixels a character); it is drawn in the widest face at a whole scale that is at
 * most an eighth wider: 5x7 (6 pixels a character) or 4x7 (5 pixels), which is also the smallest.
 */
struct text_face {
	int narrow, k, adv; /* the 4x7 face; screen pixels a glyph pixel and a character */
};

static struct text_face text_face(float sc)
{
	int lim = (int)(6.0f * 1.12f * sc);
	int w = lim / 6, n = lim / 5;
	if (w * 6 >= n * 5 && w > 0)
		return (struct text_face){0, w, w * 6};
	if (n < 1)
		n = 1;
	return (struct text_face){1, n, n * 5};
}

static void hud_text(float x, float y, float sc, uint32_t argb, const char *s)
{
	set_state(TEX_FONT, BLEND_ALPHA, DEPTH_OFF, 0, 0, CLAMP_ALL, 1);
	float a = (float)((argb >> 24) & 0xff), r = (float)((argb >> 16) & 0xff);
	float g = (float)((argb >> 8) & 0xff), b = (float)(argb & 0xff);
	struct text_face f = text_face(sc);
	float w = 7.0f * f.k, h = 10.0f * f.k;
	float cx = (float)(int)(x + 0.5f);
	y = (float)(int)(y + 0.5f);
	for (; *s; s++) {
		int c = (unsigned char)*s;
		if (c >= 'a' && c <= 'z')
			c -= 'a' - 'A';
		if (c == '|')
			c = '!';
		if (c < 32 || c > 95)
			c = '?';
		int idx = c - 32 + (f.narrow ? 64 : 0);
		float u0 = ((idx & 15) * 8) * (1.0f / 128.0f), u1 = u0 + 7.0f / 128.0f;
		float v0 = ((idx >> 4) * 16 + 1) * (1.0f / 128.0f), v1 = v0 + 10.0f / 128.0f;
		if (n_batch + 6 > (int)(sizeof(batch) / sizeof(batch[0])))
			flush();
		struct dvtx q[4] = {
			{cx, y, 1.0f, 0, 0, 1, r, g, b, a, u0, v0},
			{cx + w, y, 1.0f, 0, 0, 1, r, g, b, a, u1, v0},
			{cx + w, y + h, 1.0f, 0, 0, 1, r, g, b, a, u1, v1},
			{cx, y + h, 1.0f, 0, 0, 1, r, g, b, a, u0, v1},
		};
		batch[n_batch++] = q[0], batch[n_batch++] = q[1], batch[n_batch++] = q[2];
		batch[n_batch++] = q[0], batch[n_batch++] = q[2], batch[n_batch++] = q[3];
		cx += f.adv;
	}
}

static float text_w(const char *s, float sc)
{
	int n = 0;
	while (s[n])
		n++;
	return (float)(n * text_face(sc).adv);
}

#endif
