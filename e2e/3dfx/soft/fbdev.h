/*
 * Showing the software renderer's frames (soft.h) on Linux's plain framebuffer, /dev/fb0: 8-bit
 * pseudocolour (SS-5 cg3 and tcx) through a fixed 6x7x6 colour cube and a 4x4 ordered dither,
 * 16- and 32-bit truecolour (bochs DRM on the pc and sun4u, virtio-gpu on virt; the cg3 and
 * sun4u's Creator3D through their mapped memory, fbdev.c). The frame is shown at the largest integer scale that
 * fits the screen (or less, fbdev_open's max_scale), centred, as fbDOOM does. For a Linux front
 * end such as wshdemo's plat_wisp.c (static, the kernel's nolibc).
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * GPL-3.
 */
#ifndef WSH_FBDEV_H
#define WSH_FBDEV_H

#include <stdint.h>

/* printf-like, one line (the program's log: demo_log) */
typedef void (*fbdev_log_fn)(const char *fmt, ...);

/* Opens /dev/fb0 and puts the console into graphics mode (fbcon stops drawing its cursor over the
 * frame). max_scale 0: the largest that fits. 0 ok; -1 with the reason logged */
int fbdev_open(int max_scale, fbdev_log_fn log);
/* Shows a w x h frame (0x00RRGGBB); the first frame of a size logs the layout */
void fbdev_present(const uint32_t *rgb, int w, int h);
/* Text mode again; logs the average time a frame took to show */
void fbdev_close(void);

#endif
