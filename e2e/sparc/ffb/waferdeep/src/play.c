/*
 * Wafer Deep: the rules of play. Digging, placing, setting lumen shards into
 * the spire, and the statistics the ending shows. No GL, so the unit tests
 * check them; game.c adds the sound, the messages and the pictures.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <stdio.h>
#include <string.h>

#include "wd.h"

#define INV_MAX 999

void stats_reset(struct game_stats *s)
{
    memset(s, 0, sizeof(*s));
    s->deepest = WORLD_H;
}

void stats_tick(struct game_stats *s, unsigned long ms, unsigned long ticks, float feet_y)
{
    int y = feet_y < 0.0f ? -1 : (int)feet_y;

    s->play_ms = (s->play_ms + ms) & 0xffffffffUL;
    s->ticks = (s->ticks + ticks) & 0xffffffffUL;
    if (y < 0)
        y = 0;
    if (y < s->deepest)
        s->deepest = y;
}

int play_dig(struct game_state *g, int x, int y, int z)
{
    int t = world_get(g->world, x, y, z);

    if (t == B_AIR || (block_table[t].flags & BF_FIXED))
        return 0;
    world_set(g->world, x, y, z, B_AIR);
    if (g->inv[t] < INV_MAX)
        g->inv[t]++;
    g->stats.dug++;
    return t;
}

int play_place(struct game_state *g, int x, int y, int z, int t, int creative)
{
    if (t <= B_AIR || t >= B_COUNT || g->inv[t] == 0 || y < 0 || y >= WORLD_H ||
        world_get(g->world, x, y, z) != B_AIR)
        return 0;
    world_set(g->world, x, y, z, t);
    if (!creative)
        g->inv[t]--;
    g->stats.placed++;
    return 1;
}

int play_socket(struct game_state *g, int x, int y, int z, int creative)
{
    if (world_get(g->world, x, y, z) != B_SOCKET)
        return PLAY_NOT_SOCKET;
    if (g->inv[B_LUMEN] == 0)
        return PLAY_NO_SHARD;
    world_set(g->world, x, y, z, B_SOCKET_LIT);
    if (!creative)
        g->inv[B_LUMEN]--;
    if (world_sockets_lit(g->world) < SPIRE_SOCKETS || g->stats.won)
        return PLAY_SET;
    g->stats.won = 1;
    g->stats.won_ms = g->stats.play_ms;
    g->stats.won_ticks = g->stats.ticks;
    return PLAY_LIT;
}

int play_summary(const struct game_state *g, char lines[][32], int max)
{
    const struct game_stats *s = &g->stats;
    unsigned long secs = (s->won ? s->won_ms : s->play_ms) / 1000UL;
    unsigned long ticks = s->won ? s->won_ticks : s->ticks;
    /* days in tenths, rounded down: 65536 ticks a day */
    unsigned long tenths = (ticks / 65536UL) * 10UL + (ticks % 65536UL) * 10UL / 65536UL;
    char tmp[6][32], val[16];
    int n = 0, i;

    sprintf(tmp[n++], "TIME PLAYED   %4lu:%02lu:%02lu", secs / 3600UL, secs / 60UL % 60UL,
            secs % 60UL);
    sprintf(tmp[n++], "DAYS PASSED   %8lu.%lu", tenths / 10UL, tenths % 10UL);
    sprintf(tmp[n++], "BLOCKS DUG    %10lu", s->dug % 1000000000UL);
    sprintf(tmp[n++], "BLOCKS PLACED %10lu", s->placed % 1000000000UL);
    if (s->deepest < WORLD_H)
        sprintf(val, "Y %d", s->deepest);
    else
        strcpy(val, "-");
    sprintf(tmp[n++], "DEEPEST       %10s", val);
    sprintf(tmp[n++], "SHARDS SET    %8d/%d", world_sockets_lit(g->world), SPIRE_SOCKETS);
    for (i = 0; i < n && i < max; i++)
        strcpy(lines[i], tmp[i]);
    return i;
}
