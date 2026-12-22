/* SPDX-License-Identifier: GPL-3.0-only */

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/audioio.h>
#include <sys/ioctl.h>
#include <sys/stropts.h>
#include <sys/time.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <GL/gl.h>
#include <GL/glx.h>

#include "demo.h"

static int open_audio(void)
{
    audio_info_t info;
    int fd = open("/dev/audio", O_WRONLY | O_NONBLOCK);

    if (fd == -1) {
        perror("open /dev/audio");
        return -1;
    }
    AUDIO_INITINFO(&info);
    info.play.sample_rate = RATE;
    info.play.channels = 1;
    info.play.precision = 16;
    info.play.encoding = AUDIO_ENCODING_LINEAR;
    info.play.samples = 0;
    info.play.pause = 0;
    if (ioctl(fd, AUDIO_SETINFO, &info) == -1) {
        perror("configure /dev/audio");
        close(fd);
        return -1;
    }
    return fd;
}

/* Keep two seconds queued, preserving byte offsets on short STREAMS
 * writes. Calling AUDIO_DRAIN in a separate process can block
 * AUDIO_GETINFO on the shared stream for the entire queued tail. Drain
 * only at the end. */
static int feed(int fd, unsigned int samples, unsigned int *sent, short *pcm)
{
    while (*sent < LENGTH && *sent < samples + 2 * RATE) {
        int offset = *sent % STEP;
        ssize_t n;

        if (!offset)
            synth(pcm, *sent);
        n = write(fd, pcm + offset, (STEP - offset) * sizeof(*pcm));
        if (n == -1 && (errno == EINTR || errno == EAGAIN))
            return 0;
        if (n < 0) {
            perror("write /dev/audio");
            return -1;
        }
        if (n == 0 || n % sizeof(*pcm)) {
            fprintf(stderr, "incomplete sample write\n");
            return -1;
        }
        *sent += n / sizeof(*pcm);
    }
    return 0;
}

static int max_fps = 20;    /* -r: the frame rate cap at full detail */
static int show_stats;      /* -s, or the F key: the statistics line */

/* The cap at each detail level: full, 3/4, 1/2, 1/4 (at least 4 FPS). */
static int frame_cap(int level)
{
    int cap = max_fps * (DETAIL_LEVELS - level) / DETAIL_LEVELS;
    return cap < 4 ? 4 : cap;
}

/*
 * The sample counter of the device is the clock: the pictures follow it
 * and the frame rate gives way to it. Each second the loop compares the
 * samples played with the time passed, and the time spent drawing with
 * the second. When playback falls below 95% of the rate while drawing
 * takes over 40% of the time, it lowers the detail and the frame cap a
 * level. After four seconds above 99%, or with drawing under 20%, it
 * raises them a level: a slow device clock that drawing doesn't cause
 * leaves the pictures alone. The queue holds two seconds, so a slow
 * frame doesn't let the device run dry.
 */
static int run(Display *display, Window window, Atom wm_delete)
{
    audio_info_t info;
    short pcm[STEP];
    char line[64];
    int fd = open_audio();
    int frames = 0, cue = 0, result = 1, level = 0, calm = 0, windows = 0;
    int window_frames = 0, fps = 0, rate = 0, load = 0;
    unsigned int samples = 0, sent = 0, next = 0, window_samples = 0;
    hrtime_t started = gethrtime(), progress = started;
    hrtime_t window_start = started, due = started, busy = 0;
    double elapsed;

    if (fd == -1)
        return 1;
    set_detail(0);
    for (;;) {
        hrtime_t now;

        while (XPending(display)) {
            XEvent event;
            KeySym key;

            XNextEvent(display, &event);
            if (event.type == ConfigureNotify)
                resize(event.xconfigure.width, event.xconfigure.height);
            if (event.type == ClientMessage &&
                (Atom)event.xclient.data.l[0] == wm_delete) {
                result = 0;
                goto done;
            }
            if (event.type != KeyPress)
                continue;
            key = XLookupKeysym(&event.xkey, 0);
            if (key == XK_Escape || key == XK_q) {
                result = 0;
                goto done;
            }
            if (key == XK_f)
                show_stats = !show_stats;
        }
        now = gethrtime();
        if (now - progress > 10000000000LL) {
            fprintf(stderr, "audio playback stalled\n");
            break;
        }
        if (ioctl(fd, AUDIO_GETINFO, &info) == -1) {
            if (errno == EINTR)
                continue;
            perror("AUDIO_GETINFO");
            break;
        }
        if (info.play.samples > samples)
            progress = now;
        samples = info.play.samples;
        if (feed(fd, samples, &sent, pcm) < 0)
            break;
        if (sent == LENGTH && samples >= LENGTH - STEP) {
            do {
                result = ioctl(fd, AUDIO_DRAIN, 0);
            } while (result == -1 && errno == EINTR);
            if (result != 0)
                perror("AUDIO_DRAIN");
            else if (ioctl(fd, AUDIO_GETINFO, &info) == 0)
                samples = info.play.samples;
            break;
        }
        if (now - window_start >= 1000000000LL) {
            double seconds = (now - window_start) / 1e9;

            fps = (int)((frames - window_frames) / seconds + 0.5);
            rate = (int)((samples - window_samples) / seconds + 0.5);
            load = (int)(busy * 100 / (now - window_start));
            /* The first second includes the start of playback. */
            if (++windows > 1 && rate < RATE * 95 / 100 && load > 40) {
                if (level < DETAIL_LEVELS - 1)
                    set_detail(++level);
                calm = 0;
            } else if (windows > 1 && (rate > RATE * 99 / 100 || load < 20)) {
                if (++calm >= 4 && level > 0) {
                    set_detail(--level);
                    calm = 0;
                }
            } else {
                calm = 0;
            }
            if (show_stats) {
                printf("DEMO_STATS fps=%d samples_per_s=%d draw=%d detail=%d\n",
                       fps, rate, load, level);
                fflush(stdout);
            }
            window_start = now;
            window_samples = samples;
            window_frames = frames;
            busy = 0;
        }
        /* Wait for the next frame time and for new samples to show. */
        if (now < due || samples < next) {
            hrtime_t wait = now < due ? due - now : 10000000;
            poll(NULL, 0, wait < 20000000 ? (int)(wait / 1000000) + 1 : 20);
            continue;
        }
        due = (now - due > 1000000000LL / frame_cap(level) ? now : due) +
              1000000000LL / frame_cap(level);
        next = samples + RATE / (2 * frame_cap(level));
        draw(samples);
        if (show_stats) {
            sprintf(line, "FPS %d  AUDIO %d/%d  DRAW %d%%  DETAIL %d",
                    fps, rate, RATE, load, level);
            draw_stats(line);
        }
        glXSwapBuffers(display, window);
        busy += gethrtime() - now;
        frames++;
        if (samples >= cue * SCENE + 4 * RATE) {
            printf("DEMO_SCENE %d samples=%u frames=%d time=%.2f\n",
                   cue, samples, frames, (gethrtime() - started) / 1e9);
            fflush(stdout);
            cue++;
        }
    }
    elapsed = (gethrtime() - started) / 1e9;
    printf("DEMO_FPS %.2f frames=%d samples=%u time=%.3f\n",
           frames / elapsed, frames, samples, elapsed);

done:
    if (sent != LENGTH || samples < LENGTH - STEP || result)
        ioctl(fd, I_FLUSH, FLUSHW);
    close(fd);
    return result;
}

static void usage(const char *name)
{
    fprintf(stderr, "usage: %s [-w|-f] [-s] [-r fps]\n"
            "  -w  a 640x480 window (the default)  -f  full screen\n"
            "  -s  show frames/s, audio samples/s, drawing load and detail (key F toggles)\n"
            "  -r  the frame rate cap, 1-60 (20)\n", name);
}

int main(int argc, char **argv)
{
    int attrs[] = {GLX_RGBA, GLX_RED_SIZE, 1, GLX_GREEN_SIZE, 1,
                   GLX_BLUE_SIZE, 1, GLX_DEPTH_SIZE, 16, GLX_STENCIL_SIZE, 4,
                   GLX_DOUBLEBUFFER, None};
    Display *display = XOpenDisplay(NULL);
    XVisualInfo *visual;
    GLXContext context;
    XSetWindowAttributes attr;
    Window root, window;
    Atom wm_delete;
    int fullscreen = 0, width = 640, height = 480, i;
    GLint depth, stencil;
    int result = 1;

    if (display == NULL) {
        fprintf(stderr, "cannot open DISPLAY\n");
        return 1;
    }
    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-f") == 0) {
            fullscreen = 1;
        } else if (strcmp(argv[i], "-w") == 0) {
            fullscreen = 0;
        } else if (strcmp(argv[i], "-s") == 0) {
            show_stats = 1;
        } else if (strcmp(argv[i], "-r") == 0 && i + 1 < argc &&
                   atoi(argv[i + 1]) >= 1 && atoi(argv[i + 1]) <= 60) {
            max_fps = atoi(argv[++i]);
        } else {
            usage(argv[0]);
            XCloseDisplay(display);
            return 1;
        }
    }
    visual = glXChooseVisual(display, DefaultScreen(display), attrs);
    if (visual == NULL) {
        fprintf(stderr, "no double-buffered RGB GLX visual with depth and stencil\n");
        XCloseDisplay(display);
        return 1;
    }
    root = RootWindow(display, visual->screen);
    attr.colormap = XCreateColormap(display, root, visual->visual, AllocNone);
    attr.event_mask = StructureNotifyMask | KeyPressMask;
    attr.border_pixel = 0;
    attr.override_redirect = fullscreen;
    if (fullscreen) {
        width = DisplayWidth(display, visual->screen);
        height = DisplayHeight(display, visual->screen);
    }
    window = XCreateWindow(display, root, 0, 0, width, height, 0, visual->depth,
                           InputOutput, visual->visual, CWColormap | CWBorderPixel |
                           CWEventMask | CWOverrideRedirect, &attr);
    XStoreName(display, window, "Tidal Lock");
    wm_delete = XInternAtom(display, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(display, window, &wm_delete, 1);
    if (fullscreen) {
        XColor black = {0};
        Pixmap blank = XCreateBitmapFromData(display, window, "\0", 1, 1);
        Cursor hidden = XCreatePixmapCursor(display, blank, blank, &black, &black, 0, 0);
        XDefineCursor(display, window, hidden);
        XFreeCursor(display, hidden);
        XFreePixmap(display, blank);
    }
    XMapRaised(display, window);
    if (fullscreen)
        XSetInputFocus(display, window, RevertToPointerRoot, CurrentTime);
    context = glXCreateContext(display, visual, NULL, True);
    XFree(visual);
    if (context != NULL && glXMakeCurrent(display, window, context)) {
        glGetIntegerv(GL_DEPTH_BITS, &depth);
        glGetIntegerv(GL_STENCIL_BITS, &stencil);
        printf("GL_RENDERER=%s direct=%s depth=%d stencil=%d size=%dx%d\n",
               (const char *)glGetString(GL_RENDERER),
               glXIsDirect(display, context) ? "yes" : "no", depth, stencil, width, height);
        fflush(stdout);
        resize(width, height);
        if (init_scenes())
            result = run(display, window, wm_delete);
        else
            fprintf(stderr, "cannot allocate display list\n");
        glXMakeCurrent(display, None, NULL);
    } else {
        fprintf(stderr, "cannot activate GLX context\n");
    }
    if (context != NULL)
        glXDestroyContext(display, context);
    XDestroyWindow(display, window);
    XFreeColormap(display, attr.colormap);
    XCloseDisplay(display);
    return result;
}
