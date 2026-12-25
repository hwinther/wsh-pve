/*
 * Wafer Deep: the platform layer. One file per platform implements these
 * functions and main(), which calls game_main(). plat_x11.c: X11 + GLX (Linux,
 * Solaris 8-10 on the Creator3D); plat_osmesa.c: headless, for tests;
 * plat_win32.c: Win32 + WGL + waveOut (64-bit Windows).
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#ifndef WD_PLAT_H
#define WD_PLAT_H

/* Keys: printable keys are their lower-case ASCII code; the rest follow. */
enum {
    K_ESC = 27, K_SPACE = ' ', K_TAB = 9, K_RETURN = 13,
    K_UP = 256, K_DOWN, K_LEFT, K_RIGHT, K_SHIFT, K_CTRL, K_F1, K_F2, K_F3, K_F5,
    K_F9, K_PGUP, K_PGDN, K_MAX = 300
};

enum { EV_KEYDOWN = 1, EV_KEYUP, EV_MOTION, EV_BUTTONDOWN, EV_BUTTONUP, EV_RESIZE, EV_QUIT };

struct plat_event {
    int type;
    int key;        /* EV_KEY*: K_* */
    int button;     /* EV_BUTTON*: 1 left, 2 middle, 3 right, 4/5 wheel */
    int dx, dy;     /* EV_MOTION: relative motion while grabbed */
    int w, h;       /* EV_RESIZE */
};

struct plat_config {
    const char *title;
    int width, height, fullscreen;
};

/* Opens the window (or off-screen buffer) with a double-buffered RGB visual
 * with a depth buffer and makes its GL context current. 0 ok. */
int plat_open(const struct plat_config *cfg);
void plat_close(void);
int plat_poll(struct plat_event *ev);   /* 1 while events are pending */
void plat_swap(void);
void plat_grab(int on);                 /* relative mouse (pointer warp) */
int plat_headless(void);                /* 1: no window, no input */
double plat_seconds(void);              /* monotonic */
void plat_sleep_ms(int ms);
const char *plat_name(void);

/* Sound: mono signed 16-bit native-endian at the rate asked for. open
 * returns the rate it got, 0 without sound; queued is the number of samples
 * written but not played yet (-1 if unknown). Writes never block. */
int plat_audio_open(int rate);
int plat_audio_queued(void);
void plat_audio_write(const short *pcm, int n);
void plat_audio_close(void);

/* provided by the game */
int game_main(int argc, char **argv);

#endif
