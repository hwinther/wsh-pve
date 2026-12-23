/*
 * Wafer Deep: procedural sound effects. Four voices, mono 16-bit at any rate
 * (8000 or 16000 Hz on the Sun). Integer synthesis: noise from an LFSR, tones
 * from phase accumulators, linear decay envelopes. No tables, no libm.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <string.h>

#include "wd.h"

#define VOICES 4

struct voice {
    int id, left, length;
    unsigned long phase, inc, inc_end;  /* 16.16 cycles per sample */
    int lp;                             /* one-pole low-pass state */
    int cutoff;                         /* 0..256 */
};

static struct voice voices[VOICES];
static int rate = 8000;
static unsigned long lfsr = 0xace1UL;

void sfx_init(int r)
{
    rate = r > 0 ? r : 8000;
    memset(voices, 0, sizeof(voices));
}

static unsigned long hz(int f)
{
    return (unsigned long)(((unsigned long)f << 16) / (unsigned long)rate);
}

void sfx_play(int id, int variant)
{
    struct voice *v = &voices[0];
    int i;

    /* take a free voice, else the one closest to its end */
    for (i = 0; i < VOICES; i++)
        if (voices[i].left < v->left)
            v = &voices[i];
    memset(v, 0, sizeof(*v));
    v->id = id;
    switch (id) {
    case SFX_DIG:       /* a gritty crunch: low-passed noise, pitch by block */
        v->length = rate / 7;
        v->cutoff = 40 + (variant & 7) * 12;
        break;
    case SFX_PLACE:     /* a short wooden knock: a falling square tone */
        v->length = rate / 14;
        v->inc = hz(420 + (variant & 7) * 30);
        v->inc_end = hz(160);
        break;
    case SFX_STEP:      /* a soft scuff */
        v->length = rate / 20;
        v->cutoff = 24 + (variant & 3) * 6;
        break;
    default:            /* the socket chime: a rising triangle */
        v->length = rate / 2;
        v->inc = hz(523);
        v->inc_end = hz(1046);
        break;
    }
    v->left = v->length;
}

static int noise(void)
{
    /* 16-bit Galois LFSR */
    lfsr = (lfsr >> 1) ^ (-(long)(lfsr & 1) & 0xb400UL);
    lfsr &= 0xffffUL;
    return (int)lfsr - 32768;
}

/* the phase step, gliding from inc to inc_end over the sound */
static unsigned long sweep(const struct voice *v)
{
    long d = (long)v->inc_end - (long)v->inc;

    return (unsigned long)((long)v->inc + d * (v->length - v->left) / v->length);
}

void sfx_mix(short *pcm, int n)
{
    int i, k;

    memset(pcm, 0, (size_t)n * sizeof(*pcm));
    for (k = 0; k < VOICES; k++) {
        struct voice *v = &voices[k];

        for (i = 0; i < n && v->left > 0; i++, v->left--) {
            long env = (long)v->left * 256 / v->length;   /* 256 -> 0 */
            long s, out;

            switch (v->id) {
            case SFX_DIG:
            case SFX_STEP:
                v->lp += (noise() - v->lp) * v->cutoff / 256;
                s = v->lp;
                env = v->id == SFX_STEP ? env / 3 : env;
                break;
            case SFX_PLACE:
                s = (v->phase & 0x8000UL) ? 9000 : -9000;
                v->phase += sweep(v);
                break;
            default: {
                long ph = (long)(v->phase & 0xffffUL);

                s = (ph < 32768 ? ph : 65535 - ph) - 16384;
                v->phase += sweep(v);
                break;
            }
            }
            out = pcm[i] + s * env / 256;
            pcm[i] = (short)(out > 32767 ? 32767 : out < -32768 ? -32768 : out);
        }
    }
}
