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
static int show_stats;      /* -s, or the F key: the statistics lines */
static int restart_on;      /* -R: restart a locked device stream (off; -n too) */

/* The cap at each detail level: full, 3/4, 1/2, 1/4 (at least 4 FPS). */
static int frame_cap(int level)
{
    int cap = max_fps * (DETAIL_LEVELS - level) / DETAIL_LEVELS;
    return cap < 4 ? 4 : cap;
}

/*
 * Drop what is queued and go on from what has played. When the queue is
 * empty the Solaris driver stops its DMA; the next write starts it again
 * with two buffers queued. See "Device clock" in NOTES.md for why the
 * emulated Ultra 5/10 needs it.
 */
static void restart(int fd, unsigned int *sent, short *pcm)
{
    audio_info_t info;

    ioctl(fd, I_FLUSH, FLUSHW);
    if (ioctl(fd, AUDIO_GETINFO, &info) == -1)
        return;
    if (info.play.samples < *sent) {
        *sent = info.play.samples;
        synth(pcm, *sent - *sent % STEP);
    }
}

/*
 * The sample counter of the device is the clock: the pictures follow it.
 * The audio is fed from that counter alone, two seconds ahead of what has
 * played, so the frame rate never decides how much is synthesised.
 *
 * Frames are paced against absolute deadlines from gethrtime(). Solaris
 * rounds a poll() timeout up to the next clock tick (10 ms), so the loop
 * sleeps until one tick before the deadline and draws from there; a late
 * frame moves the next deadline only when it is a whole frame behind.
 *
 * Once a second the loop measures the share of the time spent drawing
 * and swapping. Above 60% for two seconds, or when the queue ahead of the
 * device falls under a quarter second, it lowers the detail and the frame
 * cap a level; when the next level up would still stay under 45% for
 * three seconds it raises them. The device's own rate does not move the
 * detail: on the emulated codec it can run slow with the CPU idle.
 *
 * With -R, a device that plays under 75% of the rate for two seconds
 * while the queue holds over a second and drawing leaves the CPU free is
 * starved by its DMA, not by the program: the loop restarts the stream
 * (restart()), at most every four seconds. It is off by default: a
 * restart costs a gap of its own, and a device that is only a little
 * slow (a model that loses a little time per buffer) does not get faster
 * from it.
 */
static int run(Display *display, Window window, Atom wm_delete)
{
    audio_info_t info;
    short pcm[STEP];
    char line[64];
    int fd = open_audio();
    int frames = 0, cue = 0, result = 1, level = 0, windows = 0;
    int window_frames = 0, fps = 0, rate = 0, load = 0, lead = 0;
    int hot = 0, calm = 0, slow = 0, underruns = 0, restarts = 0;
    int late_ms = 0, late_max = 0, sleeps = 0;
    unsigned int samples = 0, sent = 0, drawn = ~0u, window_samples = 0;
    unsigned int min_lead = ~0u;
    hrtime_t tick = 1000000000LL / sysconf(_SC_CLK_TCK);
    hrtime_t started = gethrtime(), progress = started, last_restart = started;
    hrtime_t window_start = started, due = started, busy = 0, late = 0;
    double elapsed;

    if (fd == -1)
        return 1;
    set_detail(0);
    for (;;) {
        hrtime_t now, period = 1000000000LL / frame_cap(level);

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
        if (info.play.error) {
            /* the program's queue ran dry: count it and clear the flag */
            underruns++;
            AUDIO_INITINFO(&info);
            info.play.error = 0;
            ioctl(fd, AUDIO_SETINFO, &info);
        }
        if (feed(fd, samples, &sent, pcm) < 0)
            break;
        if (sent - samples < min_lead)
            min_lead = sent - samples;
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
            hrtime_t span = now - window_start;
            double seconds = span / 1e9;

            fps = (int)((frames - window_frames) / seconds + 0.5);
            rate = (int)((samples - window_samples) / seconds + 0.5);
            load = (int)(busy * 100 / span);
            lead = (int)(min_lead * 1000LL / RATE);
            late_ms = sleeps ? (int)(late / sleeps / 1000000) : 0;
            /* The first second includes the start of playback. */
            if (++windows > 1) {
                int up = level > 0 ? load * frame_cap(level - 1) / frame_cap(level) : 100;

                hot = load > 60 || (sent < LENGTH && lead < 250) ? hot + 1 : 0;
                calm = up < 45 && lead >= 250 ? calm + 1 : 0;
                if (hot >= 2 && level < DETAIL_LEVELS - 1) {
                    set_detail(++level);
                    hot = calm = 0;
                } else if (calm >= 3 && level > 0) {
                    set_detail(--level);
                    hot = calm = 0;
                }
                slow = rate < RATE * 3 / 4 && lead > 1000 && load < 70 ? slow + 1 : 0;
                if (restart_on && slow >= 2 && sent < LENGTH - 2 * RATE &&
                    now - last_restart > 4000000000LL) {
                    restart(fd, &sent, pcm);
                    restarts++;
                    last_restart = now;
                    slow = 0;
                }
            }
            if (show_stats) {
                printf("DEMO_STATS fps=%d cap=%d samples_per_s=%d lead_ms=%d draw=%d detail=%d"
                       " late_ms=%d late_max_ms=%d underruns=%d restarts=%d played=%u\n",
                       fps, frame_cap(level), rate, lead, load, level, late_ms, late_max,
                       underruns, restarts, samples);
                fflush(stdout);
            }
            window_start = now;
            window_samples = samples;
            window_frames = frames;
            busy = late = 0;
            sleeps = late_max = 0;
            min_lead = ~0u;
            period = 1000000000LL / frame_cap(level);
        }
        /* Sleep to one tick before the deadline; draw only once new samples have played. */
        if (due - now > tick || samples == drawn) {
            hrtime_t want = due - now > tick ? due - now - tick : tick;
            int ms = (int)(want / 1000000);
            hrtime_t woke, asked;

            if (ms < 1)
                ms = 1;
            asked = ms * 1000000LL;
            poll(NULL, 0, ms);
            woke = gethrtime() - now;
            if (woke > asked) {
                late += woke - asked;
                if ((woke - asked) / 1000000 > late_max)
                    late_max = (int)((woke - asked) / 1000000);
            }
            sleeps++;
            continue;
        }
        due = now - due > period ? now + period : due + period;
        drawn = samples;
        draw(samples);
        if (show_stats) {
            sprintf(line, "FPS %d/%d  AUDIO %d/%d  DRAW %d%%", fps, frame_cap(level), rate,
                    RATE, load);
            draw_stats(line, 0);
            sprintf(line, "LEAD %d  LATE %d  UNDER %d  RESET %d  DETAIL %d", lead, late_ms,
                    underruns, restarts, level);
            draw_stats(line, 1);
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
    fprintf(stderr, "usage: %s [-w|-f] [-s] [-R|-n] [-r fps]\n"
            "  -w  a 640x480 window (the default)  -f  full screen\n"
            "  -s  show the statistics lines (key F toggles)\n"
            "  -R  restart a locked audio stream (I_FLUSH)  -n  never (the default)\n"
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
        } else if (strcmp(argv[i], "-R") == 0) {
            restart_on = 1;
        } else if (strcmp(argv[i], "-n") == 0) {
            restart_on = 0;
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
