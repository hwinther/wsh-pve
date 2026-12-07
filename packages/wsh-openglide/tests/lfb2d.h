/*
 * The Glide LFB test scene (2D over 3D), shared by glide-render.c --lfb (the host library alone) and
 * e2e/3dfx/win98's glidetst.exe lfb (the whole pass-through, from a Windows 98 guest): what a game's
 * menu does when it draws its panels, pictures and labels as bitmaps into the frame buffer.
 *
 * 640x480, origin upper left. The caller clears the screen to SCENE_CLEAR (scene.h), sets a clip
 * window (LFB_CLIP: the "map"), clears it to LFB_CLIP_CLEAR and draws a green triangle in it
 * (lfb_tri) with its own triangle function; then lfb_draw() writes the 2D parts of the back buffer
 * (lfb_parts[] with buffer GR_BUFFER_BACKBUFFER), the caller swaps, and lfb_draw() writes the parts
 * of the front buffer. The clip window stays set the whole time, as a game leaves it.
 *
 * Every part is a solid rectangle of its own colour written in one of the ways a game writes 2D
 * content: grLfbLock() with each 16-bit and 32-bit write mode (565, 555, 1555 with the alpha bit set
 * and clear, 888, 8888), grLfbWriteRegion() (565, 1555), a lower-left origin, the front buffer.
 * With the pixel pipeline off (all of them) a Voodoo writes the colour as it is: no clip window, no
 * fog, no alpha test, the 1555 alpha bit only stored. Most parts lie outside the clip window. The
 * probes (lfb_probes()) are each part's centre, plus the clear colour outside the clip window, the
 * clip window's clear colour and the triangle: those must survive the 2D writes untouched.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_GLIDE_LFB2D_H
#define WSH_GLIDE_LFB2D_H

#include "scene.h"

/* The calling convention of the Glide entry points: __stdcall for a Windows guest's GLIDE2X.DLL */
#ifndef LFB_CALL
#define LFB_CALL
#endif

/* Glide 2/3 SDK constants (sdk2_glide.h) */
#define GR_ORIGIN_LOWER_LEFT 0x1
#define GR_LFB_READ_ONLY 0x00
#define GR_LFB_WRITE_ONLY 0x01
#define GR_LFBWRITEMODE_565 0x0
#define GR_LFBWRITEMODE_555 0x1
#define GR_LFBWRITEMODE_1555 0x2
#define GR_LFBWRITEMODE_888 0x4
#define GR_LFBWRITEMODE_8888 0x5
#define GR_LFB_SRC_FMT_565 0x00
#define GR_LFB_SRC_FMT_1555 0x02

/* GrLfbInfo_t */
typedef struct {
	int32_t size;
	void *lfbPtr;
	uint32_t strideInBytes;
	uint32_t writeMode;
	uint32_t origin;
} LfbInfo;

/* The clip window (minx, miny, maxx, maxy) and what is drawn in it */
static const int lfb_clip[4] = {200, 120, 440, 360};
#define LFB_CLIP_CLEAR 0xff404040 /* ARGB */
static const float lfb_tri[3][2] = {{240, 340}, {320, 140}, {400, 340}};
static const float lfb_tri_rgb[3][3] = {{0, 255, 0}, {0, 255, 0}, {0, 255, 0}};

enum { LFB_LOCK, LFB_WRITE_REGION };
#define LFB_SET_ALPHA 0x100 /* mode flag: the 1555 alpha bit set */

struct lfb_part {
	const char *what;
	int x0, y0, x1, y1; /* screen coordinates, upper left, x1/y1 exclusive */
	uint8_t r, g, b;    /* written, before the write mode's quantisation */
	int how, mode, buffer, origin;
};

static const struct lfb_part lfb_parts[] = {
	{"lock 565", 20, 20, 100, 60, 0xff, 0xff, 0x00,
	 LFB_LOCK, GR_LFBWRITEMODE_565, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 555", 120, 20, 200, 60, 0xff, 0x00, 0xff,
	 LFB_LOCK, GR_LFBWRITEMODE_555, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 1555 alpha 1", 220, 20, 300, 60, 0xff, 0x80, 0x00,
	 LFB_LOCK, GR_LFBWRITEMODE_1555 | LFB_SET_ALPHA, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 1555 alpha 0", 320, 20, 400, 60, 0xc0, 0xc0, 0xc0,
	 LFB_LOCK, GR_LFBWRITEMODE_1555, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 8888", 420, 20, 500, 60, 0xff, 0x80, 0xc0,
	 LFB_LOCK, GR_LFBWRITEMODE_8888, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 888", 520, 20, 600, 60, 0x80, 0xff, 0x80,
	 LFB_LOCK, GR_LFBWRITEMODE_888, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 565 lower-left origin", 20, 300, 100, 340, 0x80, 0x80, 0xff,
	 LFB_LOCK, GR_LFBWRITEMODE_565, GR_BUFFER_BACKBUFFER, GR_ORIGIN_LOWER_LEFT},
	{"lock 565 in the clip window", 280, 160, 360, 200, 0x00, 0xc0, 0xff,
	 LFB_LOCK, GR_LFBWRITEMODE_565, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"write region 565", 20, 400, 100, 440, 0xff, 0xff, 0xff,
	 LFB_WRITE_REGION, GR_LFB_SRC_FMT_565, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"write region 1555", 120, 400, 200, 440, 0x80, 0x00, 0x00,
	 LFB_WRITE_REGION, GR_LFB_SRC_FMT_1555 | LFB_SET_ALPHA, GR_BUFFER_BACKBUFFER, GR_ORIGIN_UPPER_LEFT},
	{"lock 565 front buffer", 520, 400, 600, 440, 0xc0, 0xff, 0x00,
	 LFB_LOCK, GR_LFBWRITEMODE_565, GR_BUFFER_FRONTBUFFER, GR_ORIGIN_UPPER_LEFT},
};
#define LFB_NPARTS ((int)(sizeof(lfb_parts) / sizeof(lfb_parts[0])))
#define LFB_PART_W 80
#define LFB_PART_H 40

/* The entry points lfb_draw() uses: WriteRegion2 for Glide 2, WriteRegion3 (with its pixel
 * pipeline argument) for Glide 3 */
struct lfb_api {
	int (LFB_CALL *Lock)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, LfbInfo *);
	int (LFB_CALL *Unlock)(uint32_t, uint32_t);
	int (LFB_CALL *WriteRegion2)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, int32_t, const void *);
	int (LFB_CALL *WriteRegion3)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, int32_t,
				     const void *);
};

/* A colour in a write mode (16 or 32 bits) */
static inline uint32_t lfb_pixel(int mode, uint8_t r, uint8_t g, uint8_t b)
{
	switch (mode & 0xff) {
	case GR_LFBWRITEMODE_555:
		return (uint32_t)((r >> 3) << 10 | (g >> 3) << 5 | (b >> 3));
	case GR_LFBWRITEMODE_1555:
		return (uint32_t)((mode & LFB_SET_ALPHA ? 0x8000 : 0) | (r >> 3) << 10 | (g >> 3) << 5 | (b >> 3));
	case GR_LFBWRITEMODE_888:
		return (uint32_t)r << 16 | (uint32_t)g << 8 | b;
	case GR_LFBWRITEMODE_8888:
		return 0xff000000u | (uint32_t)r << 16 | (uint32_t)g << 8 | b;
	default: /* 565 */
		return (uint32_t)((r >> 3) << 11 | (g >> 2) << 5 | (b >> 3));
	}
}

/* What the screen shows for it: the colour quantised to the write mode */
static inline void lfb_expect(const struct lfb_part *p, uint8_t rgb[3])
{
	const uint8_t in[3] = {p->r, p->g, p->b};
	int mode = p->mode & 0xff;
	for (int c = 0; c < 3; c++) {
		if (mode == GR_LFBWRITEMODE_888 || mode == GR_LFBWRITEMODE_8888)
			rgb[c] = in[c];
		else if (mode == GR_LFBWRITEMODE_565 && c == 1)
			rgb[c] = (uint8_t)((in[c] >> 2) * 255 / 63);
		else
			rgb[c] = (uint8_t)((in[c] >> 3) * 255 / 31);
	}
}

/* Write part p; 0 when the library took it */
static inline int lfb_draw_part(const struct lfb_api *api, int glide3, const struct lfb_part *p)
{
	static uint16_t region[LFB_PART_W * LFB_PART_H];
	uint32_t px = lfb_pixel(p->mode, p->r, p->g, p->b);
	int w = p->x1 - p->x0, h = p->y1 - p->y0;
	if (p->how == LFB_WRITE_REGION) {
		for (int i = 0; i < w * h; i++)
			region[i] = (uint16_t)px;
		if (glide3)
			return !api->WriteRegion3((uint32_t)p->buffer, (uint32_t)p->x0, (uint32_t)p->y0, (uint32_t)(p->mode & 0xff),
						  (uint32_t)w, (uint32_t)h, 0, w * 2, region);
		return !api->WriteRegion2((uint32_t)p->buffer, (uint32_t)p->x0, (uint32_t)p->y0, (uint32_t)(p->mode & 0xff),
					  (uint32_t)w, (uint32_t)h, w * 2, region);
	}
	LfbInfo info;
	memset(&info, 0, sizeof(info));
	info.size = sizeof(info);
	if (!api->Lock(GR_LFB_WRITE_ONLY, (uint32_t)p->buffer, (uint32_t)(p->mode & 0xff), (uint32_t)p->origin, 0, &info) ||
	    !info.lfbPtr)
		return 1;
	int bpp = ((p->mode & 0xff) == GR_LFBWRITEMODE_888 || (p->mode & 0xff) == GR_LFBWRITEMODE_8888) ? 4 : 2;
	for (int y = p->y0; y < p->y1; y++) {
		/* the row in the locked buffer: from the bottom with a lower-left origin */
		int row = p->origin == GR_ORIGIN_LOWER_LEFT ? H - 1 - y : y;
		uint8_t *line = (uint8_t *)info.lfbPtr + (size_t)row * info.strideInBytes + (size_t)p->x0 * bpp;
		for (int x = 0; x < w; x++) {
			if (bpp == 4)
				((uint32_t *)line)[x] = px;
			else
				((uint16_t *)line)[x] = (uint16_t)px;
		}
	}
	return !api->Unlock(GR_LFB_WRITE_ONLY, (uint32_t)p->buffer);
}

/* Write the parts of one buffer (GR_BUFFER_BACKBUFFER before the swap, GR_BUFFER_FRONTBUFFER after
 * it); the number the library refused */
static inline int lfb_draw(const struct lfb_api *api, int glide3, int buffer)
{
	int refused = 0;
	for (int i = 0; i < LFB_NPARTS; i++) {
		if (lfb_parts[i].buffer != buffer)
			continue;
		if (lfb_draw_part(api, glide3, &lfb_parts[i])) {
			printf("FAIL LFB %s: the library refused it\n", lfb_parts[i].what);
			refused++;
		}
	}
	return refused;
}

/* The probes: each part's centre, then the pixels the 2D writes must leave alone */
struct lfb_probe {
	const char *what;
	int x, y;
	uint8_t rgb[3];
	int front; /* only in the front buffer (written after the swap) */
};
#define LFB_NPROBES (LFB_NPARTS + 5)
static inline int lfb_probes(struct lfb_probe *out)
{
	int n = 0;
	for (int i = 0; i < LFB_NPARTS; i++, n++) {
		const struct lfb_part *p = &lfb_parts[i];
		out[n].what = p->what;
		out[n].x = (p->x0 + p->x1) / 2;
		out[n].y = (p->y0 + p->y1) / 2;
		out[n].front = p->buffer == GR_BUFFER_FRONTBUFFER;
		lfb_expect(p, out[n].rgb);
	}
	static const struct {
		const char *what;
		int x, y;
		uint32_t rgb;
	} keep[] = {
		{"clear, left of the clip window", 60, 160, SCENE_CLEAR},
		{"clear, right of the clip window", 600, 240, SCENE_CLEAR},
		{"clear, below the clip window", 320, 460, SCENE_CLEAR},
		{"clip window's clear", 215, 350, LFB_CLIP_CLEAR},
		{"triangle in the clip window", 320, 300, 0x00ff00},
	};
	for (int i = 0; i < 5; i++, n++) {
		out[n].what = keep[i].what;
		out[n].x = keep[i].x;
		out[n].y = keep[i].y;
		out[n].rgb[0] = (uint8_t)(keep[i].rgb >> 16);
		out[n].rgb[1] = (uint8_t)(keep[i].rgb >> 8);
		out[n].rgb[2] = (uint8_t)keep[i].rgb;
		out[n].front = 0;
	}
	return n;
}

/* Check the probes against px(x, y, channel), one line each; with_front = 0 leaves out the
 * front-buffer parts (a read of the back buffer). counted = 0 reports mismatches as "info". Returns
 * the number of counted mismatches. */
static inline int lfb_check(const char *source, uint8_t (*px)(int, int, int), int with_front, int counted)
{
	struct lfb_probe pr[LFB_NPROBES];
	int n = lfb_probes(pr), failed = 0;
	for (int i = 0; i < n; i++) {
		if (pr[i].front && !with_front)
			continue;
		int r = px(pr[i].x, pr[i].y, 0), g = px(pr[i].x, pr[i].y, 1), b = px(pr[i].x, pr[i].y, 2);
		int ok = abs(r - pr[i].rgb[0]) <= TOLERANCE && abs(g - pr[i].rgb[1]) <= TOLERANCE &&
			 abs(b - pr[i].rgb[2]) <= TOLERANCE;
		printf("%-4s %-15s %-40s (%3d,%3d) got #%02x%02x%02x want #%02x%02x%02x\n", ok ? "ok" : counted ? "FAIL" : "info",
		       source, pr[i].what, pr[i].x, pr[i].y, r, g, b, pr[i].rgb[0], pr[i].rgb[1], pr[i].rgb[2]);
		failed += !ok && counted;
	}
	return failed;
}

#endif
