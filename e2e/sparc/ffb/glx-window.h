/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef GLX_WINDOW_H
#define GLX_WINDOW_H

#include <GL/gl.h>
#include <GL/glx.h>
#include <stdio.h>
#include <stdlib.h>

enum { WIDTH = 320, HEIGHT = 240 };

typedef struct {
    Display *display;
    Window window;
    GLXContext context;
    Colormap colormap;
} GLWindow;

static GLWindow open_window(const char *name, int stencil_bits)
{
    int attributes[] = {
        GLX_RGBA, GLX_DOUBLEBUFFER,
        GLX_RED_SIZE, 8, GLX_GREEN_SIZE, 8, GLX_BLUE_SIZE, 8,
        GLX_DEPTH_SIZE, 1, GLX_STENCIL_SIZE, stencil_bits, None
    };
    GLWindow win;
    int screen;
    XVisualInfo *visual;
    XSetWindowAttributes wa;
    XEvent event;

    win.display = XOpenDisplay(NULL);
    if (!win.display) {
        fprintf(stderr, "Cannot open DISPLAY\n");
        exit(1);
    }
    screen = DefaultScreen(win.display);
    visual = glXChooseVisual(win.display, screen, attributes);
    if (!visual) {
        fprintf(stderr, "No suitable GLX visual (requested %d stencil bits)\n",
                stencil_bits);
        exit(1);
    }
    wa.colormap = XCreateColormap(win.display, RootWindow(win.display, screen),
                                 visual->visual, AllocNone);
    wa.border_pixel = 0;
    wa.event_mask = StructureNotifyMask;
    win.colormap = wa.colormap;
    win.window = XCreateWindow(win.display, RootWindow(win.display, screen),
                               0, 0, WIDTH, HEIGHT, 0, visual->depth,
                               InputOutput, visual->visual,
                               CWColormap | CWBorderPixel | CWEventMask, &wa);
    XStoreName(win.display, win.window, name);
    XMapWindow(win.display, win.window);
    do {
        XWindowEvent(win.display, win.window, StructureNotifyMask, &event);
    } while (event.type != MapNotify);
    win.context = glXCreateContext(win.display, visual, NULL, True);
    XFree(visual);
    if (!win.context || !glXMakeCurrent(win.display, win.window, win.context)) {
        fprintf(stderr, "Cannot make GLX context current\n");
        exit(1);
    }
    printf("GL_VERSION=%s GL_RENDERER=%s GLX_DIRECT=%d\n",
           (const char *)glGetString(GL_VERSION),
           (const char *)glGetString(GL_RENDERER),
           glXIsDirect(win.display, win.context));
    glViewport(0, 0, WIDTH, HEIGHT);
    return win;
}

static void close_window(GLWindow win)
{
    glXMakeCurrent(win.display, None, NULL);
    glXDestroyContext(win.display, win.context);
    XDestroyWindow(win.display, win.window);
    XFreeColormap(win.display, win.colormap);
    XCloseDisplay(win.display);
}

#endif
