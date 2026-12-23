/*
 * Wafer Deep: headless platform layer on OSMesa (Mesa's off-screen
 * software renderer). No input and no sound; for screenshots, benchmarks
 * and automated runs.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <GL/gl.h>
#include <GL/osmesa.h>

#include "plat.h"

static OSMesaContext ctx;
static unsigned char *buffer;

const char *plat_name(void)
{
    return "osmesa";
}

int plat_headless(void)
{
    return 1;
}

double plat_seconds(void)
{
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

void plat_sleep_ms(int ms)
{
    struct timespec ts;

    if (ms <= 0)
        return;
    ts.tv_sec = ms / 1000;
    ts.tv_nsec = (long)(ms % 1000) * 1000000L;
    nanosleep(&ts, NULL);
}

int plat_open(const struct plat_config *cfg)
{
    ctx = OSMesaCreateContextExt(OSMESA_RGBA, 24, 0, 0, NULL);
    if (ctx == NULL)
        return -1;
    buffer = (unsigned char *)malloc((size_t)cfg->width * cfg->height * 4);
    if (buffer == NULL)
        return -1;
    if (!OSMesaMakeCurrent(ctx, buffer, GL_UNSIGNED_BYTE, cfg->width, cfg->height))
        return -1;
    return 0;
}

void plat_close(void)
{
    if (ctx)
        OSMesaDestroyContext(ctx);
    ctx = NULL;
    free(buffer);
    buffer = NULL;
}

int plat_poll(struct plat_event *ev)
{
    (void)ev;
    return 0;
}

void plat_swap(void)
{
    glFinish();
}

void plat_grab(int on)
{
    (void)on;
}

int plat_audio_open(int rate)
{
    (void)rate;
    return 0;
}

int plat_audio_queued(void)
{
    return -1;
}

void plat_audio_write(const short *pcm, int n)
{
    (void)pcm;
    (void)n;
}

void plat_audio_close(void)
{
}

int main(int argc, char **argv)
{
    return game_main(argc, argv);
}
