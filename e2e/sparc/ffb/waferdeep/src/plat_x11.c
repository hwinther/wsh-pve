/*
 * Wafer Deep: X11 + GLX platform layer for Linux and for Solaris 8-10
 * (OpenWindows Xlib, Sun OpenGL on the Creator3D). Sound goes to OSS on
 * Linux and to /dev/audio (audioio, 16-bit linear mono) on Solaris; time
 * comes from gethrtime() on Solaris.
 * Relative mouse look grabs the pointer, hides it and warps it back to the
 * window centre after each motion event.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/time.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <GL/gl.h>
#include <GL/glx.h>
#ifdef __linux__
#include <sys/soundcard.h>
#endif
#ifdef __sun
#include <sys/audioio.h>
#include <sys/stropts.h>
#endif

#include "plat.h"

static Display *dpy;
static Window win;
static GLXContext ctx;
static Colormap cmap;
static Atom wm_delete;
static Cursor blank_cursor;
static int win_w, win_h, grab_on, mapped;

const char *plat_name(void)
{
    return "x11-glx";
}

int plat_headless(void)
{
    return 0;
}

double plat_seconds(void)
{
#ifdef __sun
    return (double)gethrtime() / 1e9;
#elif defined(CLOCK_MONOTONIC)
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
#else
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return (double)tv.tv_sec + (double)tv.tv_usec / 1e6;
#endif
}

void plat_sleep_ms(int ms)
{
    struct timeval tv;

    if (ms <= 0)
        return;
    tv.tv_sec = ms / 1000;
    tv.tv_usec = (ms % 1000) * 1000;
    select(0, NULL, NULL, NULL, &tv);
}

int plat_open(const struct plat_config *cfg)
{
    int attrs[] = {GLX_RGBA, GLX_RED_SIZE, 1, GLX_GREEN_SIZE, 1, GLX_BLUE_SIZE, 1,
                   GLX_DEPTH_SIZE, 16, GLX_DOUBLEBUFFER, None};
    XSetWindowAttributes attr;
    XVisualInfo *vi;
    Window root;
    Pixmap pm;
    XColor black;
    static char nodata[8];

    dpy = XOpenDisplay(NULL);
    if (dpy == NULL) {
        fprintf(stderr, "cannot open DISPLAY\n");
        return -1;
    }
    vi = glXChooseVisual(dpy, DefaultScreen(dpy), attrs);
    if (vi == NULL) {
        fprintf(stderr, "no double-buffered RGB visual with a depth buffer\n");
        return -1;
    }
    root = RootWindow(dpy, vi->screen);
    win_w = cfg->width;
    win_h = cfg->height;
    if (cfg->fullscreen) {
        win_w = DisplayWidth(dpy, vi->screen);
        win_h = DisplayHeight(dpy, vi->screen);
    }
    cmap = XCreateColormap(dpy, root, vi->visual, AllocNone);
    attr.colormap = cmap;
    attr.border_pixel = 0;  /* the deeper GLX visual needs its own border pixel on Xsun */
    attr.override_redirect = cfg->fullscreen;
    attr.event_mask = StructureNotifyMask | KeyPressMask | KeyReleaseMask | ButtonPressMask |
                      ButtonReleaseMask | PointerMotionMask | FocusChangeMask;
    win = XCreateWindow(dpy, root, 0, 0, (unsigned)win_w, (unsigned)win_h, 0, vi->depth,
                        InputOutput, vi->visual,
                        CWColormap | CWBorderPixel | CWEventMask | CWOverrideRedirect, &attr);
    XStoreName(dpy, win, cfg->title);
    wm_delete = XInternAtom(dpy, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(dpy, win, &wm_delete, 1);
    memset(&black, 0, sizeof(black));
    pm = XCreateBitmapFromData(dpy, win, nodata, 8, 8);
    blank_cursor = XCreatePixmapCursor(dpy, pm, pm, &black, &black, 0, 0);
    XFreePixmap(dpy, pm);
    XMapRaised(dpy, win);
    ctx = glXCreateContext(dpy, vi, NULL, True);
    XFree(vi);
    if (ctx == NULL || !glXMakeCurrent(dpy, win, ctx)) {
        fprintf(stderr, "cannot activate a GLX context\n");
        return -1;
    }
    if (cfg->fullscreen)
        XSetInputFocus(dpy, win, RevertToPointerRoot, CurrentTime);
    printf("WD_GLX direct=%s\n", glXIsDirect(dpy, ctx) ? "yes" : "no");
    return 0;
}

void plat_close(void)
{
    if (dpy == NULL)
        return;
    plat_grab(0);
    glXMakeCurrent(dpy, None, NULL);
    if (ctx)
        glXDestroyContext(dpy, ctx);
    XFreeCursor(dpy, blank_cursor);
    XDestroyWindow(dpy, win);
    XFreeColormap(dpy, cmap);
    XCloseDisplay(dpy);
    dpy = NULL;
}

void plat_swap(void)
{
    glXSwapBuffers(dpy, win);
}

void plat_grab(int on)
{
    if (on && !grab_on) {
        XDefineCursor(dpy, win, blank_cursor);
        XGrabPointer(dpy, win, True, PointerMotionMask | ButtonPressMask | ButtonReleaseMask,
                     GrabModeAsync, GrabModeAsync, win, None, CurrentTime);
        XWarpPointer(dpy, None, win, 0, 0, 0, 0, win_w / 2, win_h / 2);
    } else if (!on && grab_on) {
        XUngrabPointer(dpy, CurrentTime);
        XUndefineCursor(dpy, win);
    }
    grab_on = on;
}

static int map_key(KeySym k)
{
    switch (k) {
    case XK_Escape: return K_ESC;
    case XK_space: return K_SPACE;
    case XK_Tab: return K_TAB;
    case XK_Return: return K_RETURN;
    case XK_Up: return K_UP;
    case XK_Down: return K_DOWN;
    case XK_Left: return K_LEFT;
    case XK_Right: return K_RIGHT;
    case XK_Shift_L: case XK_Shift_R: return K_SHIFT;
    case XK_Control_L: case XK_Control_R: return K_CTRL;
    case XK_F1: return K_F1;
    case XK_F2: return K_F2;
    case XK_F3: return K_F3;
    case XK_F5: return K_F5;
    case XK_F9: return K_F9;
    case XK_Prior: return K_PGUP;
    case XK_Next: return K_PGDN;
    default:
        if (k >= XK_A && k <= XK_Z)
            return (int)(k - XK_A) + 'a';
        if (k >= 0x20 && k < 0x7f)
            return (int)k;
        return -1;
    }
}

int plat_poll(struct plat_event *ev)
{
    while (XPending(dpy)) {
        XEvent e;

        XNextEvent(dpy, &e);
        memset(ev, 0, sizeof(*ev));
        switch (e.type) {
        case MapNotify:
            /* Without a window manager (a bare X server) nothing gives the window the
             * keyboard; take it once, so the game can be played from the keyboard alone. */
            if (!mapped)
                XSetInputFocus(dpy, win, RevertToParent, CurrentTime);
            mapped = 1;
            continue;
        case ConfigureNotify:
            if (e.xconfigure.width == win_w && e.xconfigure.height == win_h)
                continue;
            win_w = e.xconfigure.width;
            win_h = e.xconfigure.height;
            ev->type = EV_RESIZE;
            ev->w = win_w;
            ev->h = win_h;
            return 1;
        case ClientMessage:
            if ((Atom)e.xclient.data.l[0] != wm_delete)
                continue;
            ev->type = EV_QUIT;
            return 1;
        case KeyRelease:
            /* auto-repeat sends release + press with one time stamp: keep the key down */
            if (XEventsQueued(dpy, QueuedAfterReading)) {
                XEvent next;

                XPeekEvent(dpy, &next);
                if (next.type == KeyPress && next.xkey.time == e.xkey.time &&
                    next.xkey.keycode == e.xkey.keycode)
                    continue;
            }
            ev->type = EV_KEYUP;
            ev->key = map_key(XLookupKeysym(&e.xkey, 0));
            if (ev->key < 0)
                continue;
            return 1;
        case KeyPress:
            ev->type = EV_KEYDOWN;
            ev->key = map_key(XLookupKeysym(&e.xkey, 0));
            if (ev->key < 0)
                continue;
            return 1;
        case ButtonPress:
        case ButtonRelease:
            ev->type = e.type == ButtonPress ? EV_BUTTONDOWN : EV_BUTTONUP;
            ev->button = (int)e.xbutton.button;
            return 1;
        case MotionNotify:
            if (!grab_on)
                continue;
            ev->dx = e.xmotion.x - win_w / 2;
            ev->dy = e.xmotion.y - win_h / 2;
            if (ev->dx == 0 && ev->dy == 0)
                continue;   /* our own warp */
            XWarpPointer(dpy, None, win, 0, 0, 0, 0, win_w / 2, win_h / 2);
            ev->type = EV_MOTION;
            return 1;
        case FocusOut:
            if (grab_on) {
                plat_grab(0);
            }
            continue;
        default:
            continue;
        }
    }
    return 0;
}

/* ---- sound: OSS on Linux, /dev/audio (audioio) on Solaris ----------------- */

static int audio_fd = -1;

#ifdef __sun
static unsigned long audio_sent;    /* samples written since open */

int plat_audio_open(int rate)
{
    audio_info_t info;

    audio_fd = open("/dev/audio", O_WRONLY | O_NONBLOCK);
    if (audio_fd < 0)
        return 0;
    AUDIO_INITINFO(&info);
    info.play.sample_rate = (unsigned)rate;
    info.play.channels = 1;
    info.play.precision = 16;
    info.play.encoding = AUDIO_ENCODING_LINEAR;
    info.play.samples = 0;
    info.play.pause = 0;
    if (ioctl(audio_fd, AUDIO_SETINFO, &info) < 0 || ioctl(audio_fd, AUDIO_GETINFO, &info) < 0 ||
        info.play.precision != 16 || info.play.channels != 1) {
        close(audio_fd);
        audio_fd = -1;
        return 0;
    }
    audio_sent = 0;
    return (int)info.play.sample_rate;
}

int plat_audio_queued(void)
{
    audio_info_t info;

    if (audio_fd < 0 || ioctl(audio_fd, AUDIO_GETINFO, &info) < 0)
        return -1;
    /* play.samples counts what the device has played since the count was reset at open */
    if ((unsigned long)info.play.samples >= audio_sent)
        return 0;
    return (int)(audio_sent - info.play.samples);
}

void plat_audio_write(const short *pcm, int n)
{
    ssize_t r;

    if (audio_fd < 0)
        return;
    r = write(audio_fd, pcm, (size_t)n * sizeof(*pcm));
    if (r < 0) {
        if (errno != EAGAIN)
            perror("audio write");
        return;
    }
    audio_sent += (unsigned long)r / sizeof(*pcm);
}

void plat_audio_close(void)
{
    if (audio_fd >= 0) {
        ioctl(audio_fd, I_FLUSH, FLUSHW);
        close(audio_fd);
    }
    audio_fd = -1;
}

#else

int plat_audio_open(int rate)
{
#ifdef __linux__
    int fmt = AFMT_S16_NE, ch = 1, r = rate;

    audio_fd = open("/dev/dsp", O_WRONLY | O_NONBLOCK);
    if (audio_fd < 0)
        return 0;
    if (ioctl(audio_fd, SNDCTL_DSP_SETFMT, &fmt) < 0 || fmt != AFMT_S16_NE ||
        ioctl(audio_fd, SNDCTL_DSP_CHANNELS, &ch) < 0 || ch != 1 ||
        ioctl(audio_fd, SNDCTL_DSP_SPEED, &r) < 0) {
        close(audio_fd);
        audio_fd = -1;
        return 0;
    }
    return r;
#else
    (void)rate;
    return 0;
#endif
}

int plat_audio_queued(void)
{
#ifdef __linux__
    int queued = 0;

    if (audio_fd < 0 || ioctl(audio_fd, SNDCTL_DSP_GETODELAY, &queued) < 0)
        return -1;
    return queued / 2;
#else
    return -1;
#endif
}

void plat_audio_write(const short *pcm, int n)
{
    if (audio_fd >= 0 && write(audio_fd, pcm, (size_t)n * sizeof(*pcm)) < 0 && errno != EAGAIN)
        perror("audio write");
}

void plat_audio_close(void)
{
    if (audio_fd >= 0)
        close(audio_fd);
    audio_fd = -1;
}

#endif

int main(int argc, char **argv)
{
    return game_main(argc, argv);
}
