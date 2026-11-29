/*
 * Host-side Mesa surfaceless EGL runner for Commit Wars (wshcnc),
 * used to run -check, -bench, -audiotest and automated RTS skirmish screenshot captures:
 *
 *   gcc -O2 -I../../wisp -o wshcnc-egl cnc.c be_gl.c plat_egl.c \
 *       /usr/lib/x86_64-linux-gnu/libEGL.so.1 /usr/lib/x86_64-linux-gnu/libGL.so.1
 *   ./wshcnc-egl -check
 *   ./wshcnc-egl -bench 300
 *   WSHCNC_SHOWCASE=1 WSHCNC_SHOTS=/tmp ./wshcnc-egl -auto -res 1024x768
 *
 * Copyright 2026 WsHosting ENK, GPL-3.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>

#include "cnc.h"
#include "gl11.h"

#define DECL(ret, name, args) ret name args;
GL_FUNCS(DECL)
#define FILL(ret, name, args) glf.name = name;

typedef void *EGLDisplay, *EGLConfig, *EGLSurface, *EGLContext;
typedef int32_t EGLint;
EGLDisplay eglGetPlatformDisplay(unsigned platform, void *native, const intptr_t *attribs);
unsigned eglInitialize(EGLDisplay d, EGLint *major, EGLint *minor);
unsigned eglChooseConfig(EGLDisplay d, const EGLint *attribs, EGLConfig *configs, EGLint n, EGLint *num);
EGLSurface eglCreatePbufferSurface(EGLDisplay d, EGLConfig c, const EGLint *attribs);
unsigned eglBindAPI(unsigned api);
EGLContext eglCreateContext(EGLDisplay d, EGLConfig c, EGLContext share, const EGLint *attribs);
unsigned eglMakeCurrent(EGLDisplay d, EGLSurface draw, EGLSurface read, EGLContext ctx);
unsigned eglSwapBuffers(EGLDisplay d, EGLSurface s);
unsigned eglDestroySurface(EGLDisplay d, EGLSurface s);
unsigned eglDestroyContext(EGLDisplay d, EGLContext c);
unsigned eglTerminate(EGLDisplay d);

#define EGL_PLATFORM_SURFACELESS_MESA 0x31dd
#define EGL_SURFACE_TYPE 0x3033
#define EGL_PBUFFER_BIT 0x0001
#define EGL_RENDERABLE_TYPE 0x3040
#define EGL_OPENGL_BIT 0x0008
#define EGL_RED_SIZE 0x3024
#define EGL_GREEN_SIZE 0x3023
#define EGL_BLUE_SIZE 0x3022
#define EGL_DEPTH_SIZE 0x3025
#define EGL_WIDTH 0x3057
#define EGL_HEIGHT 0x3056
#define EGL_NONE 0x3038
#define EGL_OPENGL_API 0x30a2

static EGLDisplay dpy;
static EGLSurface surf;
static EGLContext ctx;
static int sim_frame;
static int showcase_mode;
static int aud_enabled;
static uint32_t aud_us;
static FILE *logf;

uint32_t plat_us(void)
{
	if (showcase_mode)
		return (uint32_t)sim_frame * 50000U; /* 20 FPS deterministic time step = fast RTS build-up! */
	struct timeval tv;
	gettimeofday(&tv, 0);
	return (uint32_t)tv.tv_sec * 1000000U + (uint32_t)tv.tv_usec;
}
void plat_out(const char *line)
{
	printf("%s\n", line);
	fflush(stdout);
	if (logf) {
		fprintf(logf, "%s\n", line);
		fflush(logf);
	}
}

int plat_key(void)
{
	static int last_f = -1;
	int stop_f = getenv("WSHCNC_SHOT_ONE") ? 8 : 920;
	if (showcase_mode && last_f != sim_frame) {
		last_f = sim_frame;
		if (sim_frame == 1)   return 'f'; /* Show live FPS / frametime badge */
		if (!getenv("WSHCNC_SHOT_ONE") && sim_frame == 360) return CKEY_SPACE;
		if (sim_frame >= stop_f) return CKEY_ESC;
	}
	return 0;
}

void plat_poll_input(struct plat_input *in)
{
	memset(in, 0, sizeof(*in));
	in->mx = cnc_view.vp_w / 2 + 42;
	in->my = cnc_view.h / 2 - 18;
	if (showcase_mode) {
		/* Drag band-box selection on frame 45..52 for an authentic RTS action shot! */
		if (sim_frame >= 45 && sim_frame <= 52) {
			in->mx = cnc_view.vp_w / 3 + (sim_frame - 45) * 28;
			in->my = cnc_view.h / 3 + (sim_frame - 45) * 22;
			in->mb_l = 1;
			in->click_l = (sim_frame == 45) ? 1 : 0;
		} else if (sim_frame == 53) {
			in->mx = cnc_view.vp_w / 3 + 8 * 28;
			in->my = cnc_view.h / 3 + 8 * 22;
			in->rel_l = 1;
		}
	}
}
void plat_sleep(int ms)
{
	usleep((useconds_t)ms * 1000);
}
int plat_wrapper_rev(char *buf, int n)
{
	(void)buf, (void)n;
	return 0;
}
void plat_audio_init(int enable)
{
	aud_enabled = enable;
	aud_us = plat_us();
}
void plat_audio_tick(void)
{
	static int16_t dummy[1024 * 2];
	if (!aud_enabled)
		return;
	uint32_t now = plat_us();
	uint32_t dt = now - aud_us;
	if (showcase_mode) {
		cnc_audio_mix(dummy, 512, 22050);
		aud_us = now;
		return;
	}
	int frames = (int)((double)dt * 22050.0 * 1e-6);
	if (frames < 64)
		return;
	if (frames > 1024)
		frames = 1024;
	cnc_audio_mix(dummy, frames, 22050);
	aud_us = now;
}
void plat_audio_close(void)
{
	aud_enabled = 0;
}

int glw_open(int w, int h)
{
	EGLint major, minor, num;
	EGLConfig cfg;
	static const EGLint cattr[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT,
				       EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_DEPTH_SIZE, 24, EGL_NONE};
	if (!dpy && (!(dpy = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, 0, 0)) || !eglInitialize(dpy, &major, &minor)))
		return -1;
	if (!eglChooseConfig(dpy, cattr, &cfg, 1, &num) || num < 1)
		return -1;
	EGLint sattr[] = {EGL_WIDTH, w, EGL_HEIGHT, h, EGL_NONE};
	if (!(surf = eglCreatePbufferSurface(dpy, cfg, sattr)) || !eglBindAPI(EGL_OPENGL_API) ||
	    !(ctx = eglCreateContext(dpy, cfg, 0, 0)) || !eglMakeCurrent(dpy, surf, surf, ctx))
		return -1;
	return 0;
}
void glw_close(int final)
{
	eglMakeCurrent(dpy, 0, 0, 0);
	eglDestroyContext(dpy, ctx);
	eglDestroySurface(dpy, surf);
	if (final)
		eglTerminate(dpy), dpy = 0;
}
void glw_swap(int vsync)
{
	static uint8_t px[MAX_PIXELS * 4];
	const char *dir = getenv("WSHCNC_SHOTS");
	const char *tag = getenv("WSHCNC_SHOT_TAG");
	(void)vsync;
	int save = 0;
	if (dir) {
		if (getenv("WSHCNC_SHOT_ONE"))
			save = (sim_frame == 6);
		else if (showcase_mode)
			save = (sim_frame == 50 || sim_frame == 240 || sim_frame == 480 || sim_frame == 720 || sim_frame == 880);
		else
			save = (sim_frame % 60 == 0);
	}
	if (dir && save) {
		int w = cnc_view.w, h = cnc_view.h;
		char path[256];
		snprintf(path, sizeof(path), "%s/%sframe-%04d.ppm", dir, tag ? tag : "", sim_frame);
		glf.glFinish();
		glf.glReadBuffer(GL_BACK);
		glf.glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, px);
		FILE *f = fopen(path, "wb");
		if (f) {
			fprintf(f, "P6\n%d %d\n255\n", w, h);
			for (int y = h - 1; y >= 0; y--)
				for (int x = 0; x < w; x++)
					fwrite(px + (y * w + x) * 4, 1, 3, f);
			fclose(f);
		}
	}
	sim_frame++;
	eglSwapBuffers(dpy, surf);
}
int glw_gamma(const uint16_t ramp[3][256])
{
	(void)ramp;
	return 0;
}

int main(int argc, char **argv)
{
	if (getenv("WSHCNC_SHOWCASE"))
		showcase_mode = 1;
	for (int i = 1; i + 1 < argc; i++)
		if (!strcmp(argv[i], "-log"))
			logf = fopen(argv[i + 1], "w");
	GL_FUNCS(FILL)
	int rc = cnc_main(argc, argv, &gl_backend);
	if (logf)
		fclose(logf);
	return rc;
}
