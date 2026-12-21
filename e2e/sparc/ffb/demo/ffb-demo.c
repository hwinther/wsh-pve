/* SPDX-License-Identifier: GPL-3.0-only */

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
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

/* Keep a second queued, preserving byte offsets on short STREAMS writes.
 * Calling AUDIO_DRAIN in a separate process can block AUDIO_GETINFO on
 * the shared stream for the entire queued tail. Drain only at the end. */
static int feed(int fd, unsigned int samples, unsigned int *sent, short *pcm)
{
    while (*sent < LENGTH && *sent < samples + RATE) {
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

static int run(Display *display, Window window, Atom wm_delete)
{
    audio_info_t info;
    short pcm[STEP];
    int fd = open_audio();
    int frames = 0, cue = 0, result = 1;
    unsigned int samples = 0, sent = 0, next = 0;
    hrtime_t started = gethrtime(), progress = started;

    if (fd == -1)
        return 1;
    for (;;) {
        while (XPending(display)) {
            XEvent event;
            XNextEvent(display, &event);
            if (event.type == ConfigureNotify)
                resize(event.xconfigure.width, event.xconfigure.height);
            if ((event.type == ClientMessage &&
                 (Atom)event.xclient.data.l[0] == wm_delete) ||
                (event.type == KeyPress &&
                 (XLookupKeysym(&event.xkey, 0) == XK_Escape ||
                  XLookupKeysym(&event.xkey, 0) == XK_q))) {
                result = 0;
                goto done;
            }
        }
        if (gethrtime() - progress > 10000000000LL) {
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
            progress = gethrtime();
        samples = info.play.samples;
        if (feed(fd, samples, &sent, pcm) < 0)
            break;
        if (sent == LENGTH && samples >= LENGTH - STEP) {
            do {
                result = ioctl(fd, AUDIO_DRAIN, 0);
            } while (result == -1 && errno == EINTR);
            if (result != 0)
                perror("AUDIO_DRAIN");
            break;
        }
        /* Don't spend a retrace rendering nearly the same audio position.
         * Leave time for the mixer when the FFB holds up the guest. */
        if (samples < next) {
            poll(NULL, 0, 10);
            continue;
        }
        next = samples + RATE / 36;
        draw(samples);
        glXSwapBuffers(display, window);
        frames++;
        if (samples >= cue * SCENE + 4 * RATE) {
            printf("DEMO_SCENE %d samples=%u frames=%d time=%.2f\n",
                   cue, samples, frames, (gethrtime() - started) / 1e9);
            fflush(stdout);
            cue++;
        }
    }
    printf("DEMO_FPS %.2f frames=%d samples=%u\n",
           frames * 1e9 / (gethrtime() - started), frames, samples);

done:
    if (sent != LENGTH || samples < LENGTH - STEP || result)
        ioctl(fd, I_FLUSH, FLUSHW);
    close(fd);
    return result;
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
    int fullscreen = 0, width = 640, height = 480;
    GLint depth, stencil;
    int result = 1;

    if (display == NULL) {
        fprintf(stderr, "cannot open DISPLAY\n");
        return 1;
    }
    if (argc == 2 && strcmp(argv[1], "-f") == 0)
        fullscreen = 1;
    else if (argc > 1 && (argc != 2 || strcmp(argv[1], "-w") != 0)) {
        fprintf(stderr, "usage: %s [-w|-f]\n", argv[0]);
        XCloseDisplay(display);
        return 1;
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
