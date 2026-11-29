/*
 * Commit Wars (wshcnc): Procedural 3D Real-Time Strategy game for 3dfx Glide 2, Glide 3,
 * and OpenGL 1.1 across DOS, Windows (95..11 + -hostgl), and Linux.
 * Mine AI Tokens, power up GPU Racks, deploy LLM interface structures, and command autonomous
 * AI Agent armies as The Frontier Collective or The Open Weights Syndicate.
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_CNC_H
#define WSH_CNC_H

#include <stdint.h>

enum {
	TEX_FONT = 0,
	TEX_GROUND = 1,
	TEX_CRYSTAL = 2,
	TEX_BLDG = 3,
	TEX_UNIT = 4,
	TEX_WATER = 5,
	TEX_FLARE = 6,
	TEX_COUNT = 7,
};

enum { BLEND_NONE = 0, BLEND_ALPHA = 1, BLEND_ADD = 2 };
enum { DEPTH_OFF = 0, DEPTH_RW = 1, DEPTH_RO = 2 };
enum { CLAMP_WRAP = 0, CLAMP_ALL = 1, CLAMP_S_WRAP_T = 2 };

struct dvtx {
	float x, y;       /* screen pixels, upper-left origin */
	float oow;        /* 1/vz for Glide W-buffer & perspective UVs */
	float vx, vy, vz; /* view-space coords (vz > 0 in front of camera) */
	float r, g, b, a; /* 0..255 */
	float s, t;       /* normalized 0..1 */
};

struct rstate {
	int tex; /* -1 for untextured */
	uint8_t blend, depth, fog, filter, clamp, mode2d;
};

struct view {
	int w, h;   /* full display resolution */
	int vp_w;   /* 3D battlefield viewport width (w - sidebar_w) */
	float f, znear, zfar;
};

extern struct view cnc_view;

struct backend {
	const char *name;
	int (*open)(int w, int h);
	void (*close)(int final);
	const char *(*version)(void);
	void (*clear)(uint32_t rgb);
	void (*tex_load)(int id, int size, int levels, const uint32_t *argb, int alpha);
	void (*tex_update)(int id, const uint32_t *argb);
	void (*state)(const struct rstate *s);
	void (*fog)(float start, float end, uint32_t rgb);
	void (*tris)(const struct dvtx *v, int n);
	void (*swap)(int vsync);
	int (*read)(void);
	void (*pixel)(int x, int y, uint8_t rgb[3]);
	int (*gamma)(float g);
	int (*res_ok)(int w, int h);
};

#define MAX_PIXELS (1920 * 1080)

enum {
	CKEY_ESC = 27,
	CKEY_SPACE = ' ',
	CKEY_ENTER = 13,
	CKEY_TAB = 9,
	CKEY_UP = 0x100,
	CKEY_DOWN = 0x101,
	CKEY_LEFT = 0x102,
	CKEY_RIGHT = 0x103,
	CKEY_F1 = 0x110,
	CKEY_F2 = 0x111,
	CKEY_F3 = 0x112,
	CKEY_F4 = 0x113,
	CKEY_F5 = 0x114,
	CKEY_F6 = 0x115,
};

struct plat_input {
	int mx, my;                   /* screen cursor coordinates [0..w-1, 0..h-1] */
	uint8_t mb_l, mb_r;           /* currently held mouse buttons */
	uint8_t click_l, click_r;     /* rising-edge clicks since last frame */
	uint8_t rel_l;                /* falling-edge left release since last frame */
	int wheel;                    /* zoom wheel delta */
	uint8_t cam_u, cam_d, cam_l, cam_r;
	uint8_t rot_l, rot_r;
	uint8_t shift, ctrl;
};

int cnc_main(int argc, char **argv, const struct backend *be);
void cnc_log(const char *fmt, ...);
int cnc_fmt(char *buf, int cap, const char *fmt, ...);
int cnc_find_buildstr(const uint8_t *buf, uint32_t len, char *out, int outlen);

/* Procedural 16-bit stereo industrial synth-rock + RTS SFX mixer */
void cnc_audio_mix(int16_t *stereo_pcm, int frames, int rate);

/* Platform-supplied services */
uint32_t plat_us(void);
int plat_key(void);
void plat_poll_input(struct plat_input *in);
void plat_out(const char *line);
void plat_sleep(int ms);
int plat_wrapper_rev(char *buf, int n);

void plat_audio_init(int enable);
void plat_audio_tick(void);
void plat_audio_close(void);

static inline uint16_t argb_to_565(uint32_t c)
{
	return (uint16_t)((((c >> 19) & 0x1f) << 11) | (((c >> 10) & 0x3f) << 5) | ((c >> 3) & 0x1f));
}
static inline uint16_t argb_to_4444(uint32_t c)
{
	return (uint16_t)((((c >> 28) & 0xf) << 12) | (((c >> 20) & 0xf) << 8) |
			  (((c >> 12) & 0xf) << 4) | ((c >> 4) & 0xf));
}

#endif
