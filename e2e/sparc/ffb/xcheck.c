/* SPDX-License-Identifier: GPL-3.0-only */
/*
 * X checks on the Creator3D (scenarios/solaris-ffb-x.py, XTESTS):
 *
 *   xcheck poly N SEED    N random polygons and 14 diamonds (the mark of a CDE
 *                         toggle), each filled in a window (the card draws it)
 *                         and in a pixmap (the X server's own code), compared
 *                         pixel by pixel, at the screen's depth and at depth 24
 *   xcheck lines N SEED   the same with zero width lines
 *   xcheck window NAME    a 24 bit window with stripes, until killed
 *   xcheck move NAME N MS moves the window NAME N times, every MS milliseconds
 */
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

enum { SIZE = 160, DIAMONDS = 14, MAX_CORNERS = 7 };

static Display *dpy;
static Window root;

static Visual *visual24(void)
{
    XVisualInfo want, *list;
    int n;

    want.screen = DefaultScreen(dpy);
    want.depth = 24;
    want.class = TrueColor;
    list = XGetVisualInfo(dpy, VisualScreenMask | VisualDepthMask |
                          VisualClassMask, &want, &n);
    return n ? list[0].visual : NULL;
}

/* How many pixels differ; the first three of them are printed if show is set */
static int compare(Window win, Pixmap pix, int show, const char *what)
{
    XImage *a, *b;
    int x, y, n = 0;

    XSync(dpy, False);
    a = XGetImage(dpy, win, 0, 0, SIZE, SIZE, AllPlanes, ZPixmap);
    b = XGetImage(dpy, pix, 0, 0, SIZE, SIZE, AllPlanes, ZPixmap);
    for (y = 0; y < SIZE; y++) {
        for (x = 0; x < SIZE; x++) {
            unsigned long u = XGetPixel(a, x, y) & 0xffffff;
            unsigned long v = XGetPixel(b, x, y) & 0xffffff;

            if (u != v && n++ < 3 && show) {
                printf("  %s at %d,%d: window %lx pixmap %lx\n",
                       what, x, y, u, v);
            }
        }
    }
    XDestroyImage(a);
    XDestroyImage(b);
    return n;
}

/* Only triangles and quadrilaterals are ever called convex */
static int convex(const XPoint *p, int n)
{
    int i, sign = 0;

    if (n > 4) {
        return 0;
    }
    for (i = 0; i < n; i++) {
        const XPoint *a = p + i, *b = p + (i + 1) % n, *c = p + (i + 2) % n;
        int z = (b->x - a->x) * (c->y - b->y) - (b->y - a->y) * (c->x - b->x);

        if (z && sign && (z > 0) != (sign > 0)) {
            return 0;
        }
        if (z) {
            sign = z;
        }
    }
    return sign != 0;
}

static void shapes(int n, int seed, int depth, Visual *visual, int lines)
{
    unsigned long fg = depth == 24 ? 0x40c0ff : 1;
    XSetWindowAttributes at;
    Window win;
    Pixmap pix;
    GC gc;
    int i, j, bad = 0, pixels = 0;

    at.override_redirect = True;
    at.border_pixel = at.background_pixel = 0;
    at.colormap = XCreateColormap(dpy, root, visual, AllocNone);
    win = XCreateWindow(dpy, root, 700, 300, SIZE, SIZE, 0, depth, InputOutput,
                        visual, CWOverrideRedirect | CWBorderPixel |
                        CWBackPixel | CWColormap, &at);
    XMapRaised(dpy, win);
    XSync(dpy, False);
    sleep(2);
    pix = XCreatePixmap(dpy, win, SIZE, SIZE, depth);
    gc = XCreateGC(dpy, win, 0, NULL);
    srand(seed);
    for (i = -DIAMONDS; i < n; i++) {
        XPoint p[MAX_CORNERS];
        int corners = 3 + rand() % (MAX_CORNERS - 2), shape, differ;
        char what[80];

        if (i < 0) {
            corners = 4;
            p[0].x = p[2].x = p[1].y = p[3].y = 40;
            p[0].y = p[3].x = 40 + i;
            p[1].x = p[2].y = 40 - i;
        } else {
            int range = i % 3 ? 140 : 20;

            for (j = 0; j < corners; j++) {
                p[j].x = 5 + rand() % range;
                p[j].y = 5 + rand() % range;
            }
        }
        XSetForeground(dpy, gc, 0);
        XFillRectangle(dpy, win, gc, 0, 0, SIZE, SIZE);
        XFillRectangle(dpy, pix, gc, 0, 0, SIZE, SIZE);
        XSetForeground(dpy, gc, fg);
        if (lines) {
            XDrawLine(dpy, win, gc, p[0].x, p[0].y, p[1].x, p[1].y);
            XDrawLine(dpy, pix, gc, p[0].x, p[0].y, p[1].x, p[1].y);
        } else {
            shape = convex(p, corners) ? Convex : Complex;
            XFillPolygon(dpy, win, gc, p, corners, shape, CoordModeOrigin);
            XFillPolygon(dpy, pix, gc, p, corners, shape, CoordModeOrigin);
        }
        sprintf(what, "shape %d, %d corners from %d,%d %d,%d", i, corners,
                p[0].x, p[0].y, p[1].x, p[1].y);
        differ = compare(win, pix, bad < 4, what);
        bad += differ != 0;
        pixels += differ;
    }
    printf("XCHECK %s depth %d: %d shapes, %d differ (%d pixels)\n",
           lines ? "lines" : "poly", depth, n + DIAMONDS, bad, pixels);
    XDestroyWindow(dpy, win);
}

static int striped_window(const char *name)
{
    static const unsigned long stripe[] = {
        0x604020, 0xa0e0e0, 0x202080, 0x30a030,
        0xf0f0f0, 0x101010, 0xd05050, 0x3080c0
    };
    Visual *visual = visual24();
    XSetWindowAttributes at;
    XSizeHints hints;
    XEvent event;
    Window win;
    GC gc;
    int i;

    if (!visual) {
        printf("XCHECK no 24 bit visual\n");
        return 1;
    }
    at.border_pixel = 0;
    at.background_pixel = stripe[4];
    at.colormap = XCreateColormap(dpy, root, visual, AllocNone);
    win = XCreateWindow(dpy, root, 200, 150, 320, 240, 0, 24, InputOutput,
                        visual, CWBorderPixel | CWBackPixel | CWColormap, &at);
    XStoreName(dpy, win, name);
    hints.flags = USPosition | USSize;
    hints.x = 200;
    hints.y = 150;
    hints.width = 320;
    hints.height = 240;
    XSetWMNormalHints(dpy, win, &hints);
    XSelectInput(dpy, win, ExposureMask);
    XMapWindow(dpy, win);
    gc = XCreateGC(dpy, win, 0, NULL);
    for (;;) {
        XNextEvent(dpy, &event);
        for (i = 0; event.type == Expose && i < 40; i++) {
            XSetForeground(dpy, gc, stripe[i % 8]);
            XFillRectangle(dpy, win, gc, i * 8, 0, 8, 240);
        }
    }
}

static Window by_name(Window win, const char *name)
{
    Window parent, top, *child, found = 0;
    unsigned int i, n;
    char *s = NULL;

    if (XFetchName(dpy, win, &s) && s) {
        int same = !strcmp(s, name);

        XFree(s);
        if (same) {
            return win;
        }
    }
    if (!XQueryTree(dpy, win, &top, &parent, &child, &n)) {
        return 0;
    }
    for (i = 0; i < n && !found; i++) {
        found = by_name(child[i], name);
    }
    if (child) {
        XFree(child);
    }
    return found;
}

static int move(const char *name, int n, int ms)
{
    Window win = by_name(root, name);
    int i;

    if (!win) {
        printf("XCHECK no window %s\n", name);
        return 1;
    }
    for (i = 0; i < n; i++) {
        XMoveWindow(dpy, win, 200 + i * 37 % 400, 150 + i * 23 % 300);
        XSync(dpy, False);
        usleep(ms * 1000);
    }
    printf("XCHECK moved %d times\n", n);
    return 0;
}

int main(int argc, char **argv)
{
    dpy = XOpenDisplay(getenv("DISPLAY") ? NULL : ":0");
    if (!dpy) {
        printf("XCHECK no display\n");
        return 1;
    }
    root = DefaultRootWindow(dpy);
    if (argc == 4 && (!strcmp(argv[1], "poly") || !strcmp(argv[1], "lines"))) {
        int lines = argv[1][0] == 'l', screen = DefaultScreen(dpy);
        int n = atoi(argv[2]), seed = atoi(argv[3]);
        int depth = DefaultDepth(dpy, screen);

        shapes(n, seed, depth, DefaultVisual(dpy, screen), lines);
        if (depth != 24 && visual24()) {
            shapes(n, seed + 1, 24, visual24(), lines);
        }
        return 0;
    }
    if (argc == 3 && !strcmp(argv[1], "window")) {
        return striped_window(argv[2]);
    }
    if (argc == 5 && !strcmp(argv[1], "move")) {
        return move(argv[2], atoi(argv[3]), atoi(argv[4]));
    }
    printf("usage: xcheck poly|lines N SEED | window NAME | move NAME N MS\n");
    return 1;
}
