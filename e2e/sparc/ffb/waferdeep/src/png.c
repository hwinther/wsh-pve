/*
 * Wafer Deep: minimal PNG writer (RGB 8-bit, zlib stored blocks, no zlib).
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "wd.h"

static int chunk(FILE *f, const char *type, const unsigned char *data, unsigned long n)
{
    unsigned char hdr[8], crc[4];
    unsigned long c;

    put32(hdr, n);
    memcpy(hdr + 4, type, 4);
    c = wd_crc32(0, hdr + 4, 4);
    c = wd_crc32(c, data, n);
    put32(crc, c);
    return fwrite(hdr, 1, 8, f) == 8 && (n == 0 || fwrite(data, 1, n, f) == n) &&
           fwrite(crc, 1, 4, f) == 4;
}

int png_write(const char *path, const unsigned char *rgb, int w, int h)
{
    static const unsigned char sig[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
    unsigned long row = (unsigned long)w * 3 + 1, raw_n = row * (unsigned long)h;
    unsigned long blocks = (raw_n + 65534) / 65535, z_n = 2 + raw_n + blocks * 5 + 4;
    unsigned char ihdr[13], *raw, *z, *p;
    unsigned long a = 1, b = 0, i;
    FILE *f;
    int y, ok;

    raw = (unsigned char *)malloc(raw_n);
    z = (unsigned char *)malloc(z_n);
    if (raw == NULL || z == NULL) {
        free(raw);
        free(z);
        return -1;
    }
    for (y = 0; y < h; y++) {
        raw[row * y] = 0;   /* filter: none */
        memcpy(raw + row * y + 1, rgb + (unsigned long)w * 3 * y, (size_t)w * 3);
    }
    p = z;
    *p++ = 0x78;
    *p++ = 0x01;
    for (i = 0; i < raw_n; i += 65535) {
        unsigned int n = (unsigned int)(raw_n - i < 65535 ? raw_n - i : 65535);

        *p++ = (unsigned char)(i + n == raw_n);
        *p++ = (unsigned char)n;
        *p++ = (unsigned char)(n >> 8);
        *p++ = (unsigned char)~n;
        *p++ = (unsigned char)(~n >> 8);
        memcpy(p, raw + i, n);
        p += n;
    }
    for (i = 0; i < raw_n; i++) {
        a = (a + raw[i]) % 65521;
        b = (b + a) % 65521;
    }
    put32(p, (b << 16) | a);
    p += 4;

    put32(ihdr, (unsigned long)w);
    put32(ihdr + 4, (unsigned long)h);
    ihdr[8] = 8;    /* bit depth */
    ihdr[9] = 2;    /* RGB */
    ihdr[10] = ihdr[11] = ihdr[12] = 0;
    f = fopen(path, "wb");
    ok = f != NULL && fwrite(sig, 1, 8, f) == 8 && chunk(f, "IHDR", ihdr, 13) &&
         chunk(f, "IDAT", z, (unsigned long)(p - z)) && chunk(f, "IEND", NULL, 0);
    if (f != NULL && fclose(f) != 0)
        ok = 0;
    free(raw);
    free(z);
    return ok ? 0 : -1;
}
