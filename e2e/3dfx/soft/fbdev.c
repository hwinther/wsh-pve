/*
 * The software renderer's frames on /dev/fb0 (fbdev.h).
 *
 * Each row of the frame is converted once (palette index with dither, or the truecolour pixel),
 * widened to the scale and copied down for the other scale - 1 rows. The rows go straight into the
 * mapped framebuffer where that is plain memory (views[]), else into a band in memory that is written
 * with one write() at the frame's first line.
 *
 * Linux's Sun drivers map a card's memory by the offsets of its own views (sbusfb_mmap_helper), as X
 * uses them, not by offset 0. On the Creator and Elite 3D (ffb) write() goes through the 24-bit
 * view (dfb24) a byte at a time; the 32-bit view (dfb32) takes a big-endian word a pixel, X B G R,
 * the colours where the driver's fb_var_screeninfo says (red at bit 0). The X byte is the window ID;
 * the frame keeps the one the console left at its top left corner, as dfb24 would.
 *
 * A DRM driver's /dev/fb0 (bochs on the pc and sun4u) is not mapped: its deferred I/O takes a write
 * fault for every page of every frame, which costs more under TCG than write()'s copy (web/README.md,
 * "Machines and modes", has the numbers).
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * GPL-3.
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/fb.h>
#include <linux/kd.h>

#include "fbdev.h"

static fbdev_log_fn log_;
static int fb_fd = -1, tty_fd = -1, max_scale_, bpp, scale, left, top, lw, lh;
static struct fb_var_screeninfo var;
static struct fb_fix_screeninfo fix;
static uint8_t *band;     /* the rows of the scaled frame, the whole line length each */
static int band_rows;
/* The framebuffers that are mapped, and the mmap() offset of the view (drivers/video/fbdev/ffb.c,
 * cg3.c); mapped from there to the screen's last line, as the drivers map only from a view's start */
static const struct view {
	uint32_t accel;
	int bpp;
	long voff;
	const char *name;
} views[] = {
	{FB_ACCEL_SUN_CREATOR, 32, 0x06004000, "32-bit view (dfb32)"},
	{FB_ACCEL_SUN_CGTHREE, 8, 0x04000000, "framebuffer"},
};
static const struct view *view;
static uint8_t *map;
static size_t map_size;
static uint32_t dfb32_x;  /* dfb32: the X byte (window ID) of every pixel stored */

/* 8-bit: a 6x7x6 colour cube (252 entries), and per channel, dither threshold and value the
 * channel's part of the palette index */
#define CR 6
#define CG 7
#define CB 6
static uint8_t dith[3][16][256];
static const uint8_t bayer[4][4] = {{0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
/* truecolour: each channel's value in its place in the pixel */
static uint32_t tc[3][256];
static int tc_direct;     /* 32-bit 0x00RRGGBB as it is */

static uint32_t now_us(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (uint32_t)ts.tv_sec * 1000000U + (uint32_t)ts.tv_nsec / 1000U;
}

static void palette(void)
{
	static uint16_t red[256], green[256], blue[256];
	struct fb_cmap cmap = {0, 256, red, green, blue, 0};
	for (int i = 0; i < 256; i++) {
		int r = i / (CG * CB), g = (i / CB) % CG, b = i % CB;
		if (i >= CR * CG * CB)
			r = CR - 1, g = CG - 1, b = CB - 1;
		red[i] = (uint16_t)(r * 65535 / (CR - 1));
		green[i] = (uint16_t)(g * 65535 / (CG - 1));
		blue[i] = (uint16_t)(b * 65535 / (CB - 1));
	}
	if (ioctl(fb_fd, FBIOPUTCMAP, &cmap) < 0)
		log_("INFO fb: FBIOPUTCMAP failed, the colours will be wrong");
	static const int levels[3] = {CR, CG, CB}, mul[3] = {CG * CB, CB, 1};
	/* level = floor(v * (levels - 1) / 255 + threshold / 16): an ordered dither between the two
	 * nearest levels */
	for (int c = 0; c < 3; c++)
		for (int d = 0; d < 16; d++)
			for (int v = 0; v < 256; v++) {
				int l = (v * (levels[c] - 1) * 16 + d * 255) / (255 * 16);
				dith[c][d][v] = (uint8_t)(l * mul[c]);
			}
}

int fbdev_open(int max_scale, fbdev_log_fn log)
{
	log_ = log;
	max_scale_ = max_scale;
	fb_fd = open("/dev/fb0", O_RDWR);
	if (fb_fd < 0 || ioctl(fb_fd, FBIOGET_VSCREENINFO, &var) < 0 || ioctl(fb_fd, FBIOGET_FSCREENINFO, &fix) < 0) {
		log_("ERROR no /dev/fb0 (wisp's kernel-fb has it)");
		return -1;
	}
	bpp = (int)var.bits_per_pixel;
	if (!(bpp == 8 && fix.visual == FB_VISUAL_PSEUDOCOLOR) && !((bpp == 16 || bpp == 32) && fix.visual == FB_VISUAL_TRUECOLOR)) {
		log_("ERROR fb: %d bits per pixel, visual %d: neither 8-bit pseudocolour nor 16/32-bit truecolour", bpp, (int)fix.visual);
		return -1;
	}
	tty_fd = open("/dev/tty0", O_RDWR);
	if (tty_fd >= 0)
		ioctl(tty_fd, KDSETMODE, KD_GRAPHICS);
	if (bpp == 8) {
		palette();
	} else {
		const struct fb_bitfield *f[3] = {&var.red, &var.green, &var.blue};
		for (int c = 0; c < 3; c++)
			for (int v = 0; v < 256; v++)
				tc[c][v] = f[c]->length > 8 || f[c]->length == 0 ? 0 : (uint32_t)(v >> (8 - f[c]->length)) << f[c]->offset;
		tc_direct = bpp == 32 && var.red.offset == 16 && var.green.offset == 8 && var.blue.offset == 0 && var.red.length == 8 &&
			    var.green.length == 8 && var.blue.length == 8;
	}
	for (unsigned i = 0; i < sizeof(views) / sizeof(views[0]); i++) {
		view = &views[i];
		if (fix.accel != view->accel || bpp != view->bpp)
			continue;
		map_size = (size_t)(var.yoffset + var.yres) * fix.line_length;
		void *m = mmap(0, map_size, PROT_READ | PROT_WRITE, MAP_SHARED, fb_fd, view->voff);
		char id[sizeof(fix.id) + 1] = {0};
		memcpy(id, fix.id, sizeof(fix.id));
		if (m == MAP_FAILED)
			log_("INFO fb: %s: mapping the %s failed, writing /dev/fb0 instead", id, view->name);
		else
			map = m;
		break;
	}
	lw = lh = 0;
	return 0;
}

static uint32_t present_us, present_frames;

static int layout(int w, int h)
{
	int sx = (int)var.xres / w, sy = (int)var.yres / h;
	scale = sx < sy ? sx : sy;
	if (max_scale_ > 0 && max_scale_ < scale)
		scale = max_scale_;
	if (scale < 1) {
		log_("ERROR fb: %ux%u is smaller than the frame, %dx%d", var.xres, var.yres, w, h);
		return -1;
	}
	left = ((int)var.xoffset + ((int)var.xres - w * scale) / 2) * (bpp / 8);
	top = (int)var.yoffset + ((int)var.yres - h * scale) / 2;
	free(band);
	band = 0;
	band_rows = h * scale;
	dfb32_x = 0;
	if (map) {
		if (view->accel == FB_ACCEL_SUN_CREATOR)
			dfb32_x = *(const uint32_t *)(map + (size_t)top * fix.line_length + left) & 0xff000000U;
	} else {
		band = calloc((size_t)band_rows, fix.line_length);
		if (!band) {
			log_("ERROR fb: no memory for %d rows", band_rows);
			return -1;
		}
	}
	log_("INFO fb %ux%u %d bpp, line %u bytes, frame %dx%d at %dx (%dx%d), %s%s%s", var.xres, var.yres, bpp, fix.line_length, w, h, scale,
	     w * scale, h * scale, bpp == 8 ? "6x7x6 cube, ordered dither" : tc_direct ? "direct" : "converted",
	     map ? ", into the mapped " : "", map ? view->name : "");
	return 0;
}

void fbdev_present(const uint32_t *rgb, int w, int h)
{
	if (fb_fd < 0)
		return;
	uint32_t t0 = now_us();
	if (w != lw || h != lh) {
		lw = w, lh = h;
		if (layout(w, h) < 0) {
			lw = lh = -1;
			return;
		}
	}
	if (!band && !map)
		return;
	size_t ll = fix.line_length;
	/* the rows go into the band for write(), or straight to the screen through the map */
	uint8_t *dst = map ? map + (size_t)top * ll : band;
	for (int y = 0; y < h; y++) {
		uint8_t *row = dst + (size_t)y * (size_t)scale * ll + left;
		const uint32_t *s = rgb + y * w;
		if (bpp == 8) {
			const uint8_t *b = bayer[y & 3];
			uint8_t *o = row;
			for (int x = 0; x < w; x++) {
				uint32_t c = s[x];
				int d = b[x & 3];
				uint8_t i = (uint8_t)(dith[0][d][(c >> 16) & 0xff] + dith[1][d][(c >> 8) & 0xff] + dith[2][d][c & 0xff]);
				for (int k = 0; k < scale; k++)
					*o++ = i;
			}
		} else if (bpp == 32) {
			uint32_t *o = (uint32_t *)row;
			for (int x = 0; x < w; x++) {
				uint32_t c = s[x];
				uint32_t px = tc_direct ? c : tc[0][(c >> 16) & 0xff] | tc[1][(c >> 8) & 0xff] | tc[2][c & 0xff] | dfb32_x;
				for (int k = 0; k < scale; k++)
					*o++ = px;
			}
		} else {
			uint16_t *o = (uint16_t *)row;
			for (int x = 0; x < w; x++) {
				uint32_t c = s[x];
				uint16_t px = (uint16_t)(tc[0][(c >> 16) & 0xff] | tc[1][(c >> 8) & 0xff] | tc[2][c & 0xff]);
				for (int k = 0; k < scale; k++)
					*o++ = px;
			}
		}
		for (int k = 1; k < scale; k++)
			memcpy(row + (size_t)k * ll, row, (size_t)(w * scale * (bpp / 8)));
	}
	size_t size = (size_t)band_rows * ll;
	if (band && (lseek(fb_fd, (off_t)top * (off_t)ll, SEEK_SET) < 0 || write(fb_fd, band, size) != (ssize_t)size)) {
		static int warned;
		if (!warned++)
			log_("INFO fb: writing /dev/fb0 failed");
	}
	present_us += now_us() - t0;
	present_frames++;
}

void fbdev_close(void)
{
	if (present_frames)
		log_("INFO fb: %u frames shown, %.2f ms a frame to convert, scale and %s", present_frames,
		     present_us / 1000.0 / present_frames, map ? "store" : "write");
	present_us = present_frames = 0;
	if (tty_fd >= 0) {
		ioctl(tty_fd, KDSETMODE, KD_TEXT);
		close(tty_fd);
		tty_fd = -1;
	}
	if (map)
		munmap(map, map_size);
	map = 0;
	if (fb_fd >= 0)
		close(fb_fd);
	fb_fd = -1;
	free(band);
	band = 0;
}
