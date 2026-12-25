/*
 * Wafer Deep: the game loop, input, HUD, and the headless shot/bench modes.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <GL/gl.h>

#include "wd.h"
#include "plat.h"
#include "render.h"

#define REACH 6.0f
#define AUDIO_RATE 16000   /* the CS4231 and /dev/audio take it as it is */
#define BEAM_RISE_S 4.0     /* the beam climbs into the sky this long */
#define SUMMARY_DELAY_S 2.5 /* the summary comes up once the beam is well on its way */
#define SUMMARY_S 12.0      /* and goes after this long, or at a key */
#define SUMMARY_GUARD_S 0.8 /* keys held from setting the shard don't close it */

static const int hotbar[] = {
    B_BRICK, B_WAFER, B_SLATE, B_OCHRE, B_LOAM, B_TURF,
    B_SILT, B_VERDITE, B_QUARTZ, B_LUMEN, B_STALK, B_FROND
};
#define HOTBAR_N ((int)(sizeof(hotbar) / sizeof(hotbar[0])))

static struct world world;
static struct game_state game;
static struct ray_hit target;

/* options */
static int opt_w = 640, opt_h = 480, opt_full, opt_stats, opt_cap = 20, opt_vd = 3;
static int opt_mesh = 1, opt_creative, opt_frames, opt_sound = 1, opt_cam = -1;
static unsigned long opt_seed = 1993;
static long opt_tod = -1;
static int opt_day = 480;  /* seconds per day */
static const char *opt_save = "wafer.wds", *opt_load, *opt_shot, *opt_wav;
static int opt_bench, opt_lit, opt_hold, opt_ending;

/* runtime */
static int keys[K_MAX];
static int buttons[6];
static int grabbed, view_dist;
static char message[64];
static double message_until, now_s;
static float dig_cool;
/* the ending: when the spire was lit in this session (-1: not, or before
 * it, from a save), and the summary's time on screen */
static double lit_at = -1.0, summary_from = -1.0, summary_until = -1.0;
static int summary_logged;

static void say(const char *s)
{
    strncpy(message, s, sizeof(message) - 1);
    message[sizeof(message) - 1] = 0;
    message_until = now_s + 3.0;
    printf("WD_MSG %s\n", message);
    fflush(stdout);
}

static void new_game(void)
{
    int i;

    world_generate(&world, opt_seed);
    game.world = &world;
    player_spawn(&game.player, &world);
    game.tod = 12000;   /* mid-morning */
    game.selected = 0;
    memset(game.inv, 0, sizeof(game.inv));
    game.inv[B_BRICK] = 64;
    game.inv[B_WAFER] = 32;
    stats_reset(&game.stats);
    if (opt_creative)
        for (i = 0; i < B_COUNT; i++)
            game.inv[i] = 999;
}

static void camera_of(const struct player *p, struct camera *c)
{
    c->x = p->x;
    c->y = p->y + PLAYER_EYE;
    c->z = p->z;
    c->yaw = p->yaw;
    c->pitch = p->pitch;
}

static void pick(void)
{
    float o[3], d[3];

    o[0] = game.player.x;
    o[1] = game.player.y + PLAYER_EYE;
    o[2] = game.player.z;
    player_look_dir(&game.player, d);
    ray_cast(&world, o, d, REACH, &target);
}

/* ---- actions ------------------------------------------------------------- */

static void dig(void)
{
    int t;

    if (!target.hit || (t = play_dig(&game, target.x, target.y, target.z)) == 0)
        return;
    sfx_play(SFX_DIG, t);
    if (opt_stats) {
        printf("WD_DIG %s %d %d %d\n", block_table[t].name, target.x, target.y, target.z);
        fflush(stdout);
    }
    if (t == B_LUMEN)
        say("A LUMEN SHARD. SET IT IN A SPIRE SOCKET");
}

static void place(void)
{
    int t = hotbar[game.selected], x, y, z, r;
    char line[48];

    if (!target.hit)
        return;
    r = play_socket(&game, target.x, target.y, target.z, opt_creative);
    if (r == PLAY_NO_SHARD) {
        say("THE SOCKET NEEDS A LUMEN SHARD");
        return;
    }
    if (r != PLAY_NOT_SOCKET) {
        sprintf(line, "SPIRE %d/%d", world_sockets_lit(&world), SPIRE_SOCKETS);
        say(line);
        if (r == PLAY_SET) {
            sfx_play(SFX_SOCKET, 0);
            return;
        }
        /* the eighth shard: the ending */
        sfx_play(SFX_FANFARE, 0);
        say("THE SPIRE IS LIT!");
        lit_at = now_s;
        summary_from = now_s + SUMMARY_DELAY_S;
        summary_until = summary_from + SUMMARY_S;
        summary_logged = 0;
        printf("WD_WIN time_ms=%lu ticks=%lu dug=%lu placed=%lu deepest=%d shards=%d\n",
               game.stats.won_ms, game.stats.won_ticks, game.stats.dug, game.stats.placed,
               game.stats.deepest, world_sockets_lit(&world));
        fflush(stdout);
        return;
    }
    x = target.x + target.nx;
    y = target.y + target.ny;
    z = target.z + target.nz;
    if (player_overlaps(&game.player, x, y, z) || !play_place(&game, x, y, z, t, opt_creative))
        return;
    sfx_play(SFX_PLACE, t);
    if (opt_stats) {
        printf("WD_PLACE %s %d %d %d\n", block_table[t].name, x, y, z);
        fflush(stdout);
    }
}

/* ---- the ending ---------------------------------------------------------- */

/* How far the beam has climbed: 0 none, 1 all the way. */
static float beam_level(void)
{
    double f;

    if (!game.stats.won)
        return 0.0f;
    if (lit_at < 0.0)
        return 1.0f;
    f = (now_s - lit_at) / BEAM_RISE_S;
    if (f >= 1.0)
        return 1.0f;
    if (f <= 0.0)
        return 0.0f;
    return (float)(f * f * (3.0 - 2.0 * f));   /* eases in and out */
}

static int summary_visible(void)
{
    return summary_from >= 0.0 && now_s >= summary_from && now_s < summary_until;
}

static void summary_close(const char *why)
{
    if (summary_from < 0.0)
        return;
    summary_from = summary_until = -1.0;
    printf("WD_ENDING %s\n", why);
    fflush(stdout);
}

static void draw_summary(void)
{
    static const unsigned char ink[3] = {0x14, 0x15, 0x22}, gold[3] = {0xff, 0xcc, 0x48};
    static const unsigned char white[3] = {0xf4, 0xf0, 0xe6}, dim[3] = {0x9a, 0x94, 0x86};
    static const char *title = "THE SPIRE IS LIT", *foot = "PRESS ANY KEY TO PLAY ON";
    char lines[8][32];
    int n = play_summary(&game, lines, 8), w = render_width(), h = render_height();
    int pw = 24 * 12 + 40, ph = 16 + 21 + 16 + n * 20 + 10 + 7 + 14, x0, y0, i;

    x0 = (w - pw) / 2;
    y0 = (h - ph) / 2;
    render_rect(x0, y0, pw, ph, ink);
    render_frame_rect(x0 + 3, y0 + 3, pw - 6, ph - 6, gold);
    render_text(x0 + (pw - (int)strlen(title) * 18) / 2, y0 + 16, 3, title, gold);
    for (i = 0; i < n; i++)
        render_text(x0 + 20, y0 + 53 + i * 20, 2, lines[i], white);
    render_text(x0 + (pw - (int)strlen(foot) * 6) / 2, y0 + ph - 21, 1, foot, dim);
    if (!summary_logged) {
        summary_logged = 1;
        printf("WD_ENDING shown\n");
        for (i = 0; i < n; i++)
            printf("WD_SUMMARY %s\n", lines[i]);
        fflush(stdout);
    }
}

/* ---- HUD ----------------------------------------------------------------- */

static void draw_hud(const char *stats)
{
    static const unsigned char white[3] = {0xf4, 0xf0, 0xe6}, ink[3] = {0x18, 0x1a, 0x24};
    static const unsigned char gold[3] = {0xff, 0xcc, 0x48};
    int w = render_width(), h = render_height(), i, slot = 26, x0;
    char line[32];

    render_hud_begin();
    /* crosshair */
    render_rect(w / 2 - 6, h / 2, 13, 1, white);
    render_rect(w / 2, h / 2 - 6, 1, 13, white);
    /* hotbar: swatches with counts */
    x0 = w / 2 - HOTBAR_N * slot / 2;
    for (i = 0; i < HOTBAR_N; i++) {
        int t = hotbar[i], x = x0 + i * slot, y = h - slot - 6;

        render_rect(x, y, slot - 2, slot - 2, ink);
        render_rect(x + 3, y + 3, slot - 8, slot - 8, block_table[t].top);
        if (i == game.selected) {
            render_frame_rect(x - 2, y - 2, slot + 2, slot + 2, white);
            render_frame_rect(x - 1, y - 1, slot, slot, white);
        }
        if (!opt_creative) {
            sprintf(line, "%d", game.inv[t]);
            render_text(x + 2, y - 10, 1, line, game.inv[t] ? white : ink);
        }
    }
    sprintf(line, "SPIRE %d/%d", world_sockets_lit(&world), SPIRE_SOCKETS);
    render_text(w - 6 * 2 * 10 - 6, 6, 2, line, gold);
    if (message[0] && now_s < message_until)
        render_text(w / 2 - (int)strlen(message) * 6, h / 2 + 30, 2, message, white);
    if (stats != NULL) {
        render_rect(4, 4, (int)strlen(stats) * 6 + 6, 13, ink);
        render_text(7, 7, 1, stats, white);
    }
    if (summary_visible())
        draw_summary();
    render_hud_end();
}

static void draw(const char *stats, int hud)
{
    struct camera cam;
    struct sky sky;
    float beam = beam_level();

    camera_of(&game.player, &cam);
    sky_at(game.tod, &sky);
    sky_lit(&sky, beam);
    render_world(&world, &cam, &sky, view_dist, hud ? &target : NULL);
    if (beam > 0.0f)
        render_beam(&cam, &sky, world.spawn_x + 0.5f, world.spawn_y + 4.0f, world.spawn_z + 0.5f,
                    beam, (float)now_s);
    if (hud)
        draw_hud(stats);
}

/* ---- sound --------------------------------------------------------------- */

static int audio_rate;
static float frame_dt = 0.05f;  /* the last frame's length, for the audio lead */

static void audio_pump(void)
{
    short pcm[512];
    int queued, room;
    float lead;

    if (!audio_rate)
        return;
    /* Keep enough queued to last until the next frame (on a slow emulated CPU
     * a frame can take a fifth of a second), but no more than that, so the
     * effects follow the action: 1.5 frames, at least 0.1 s, at most 0.5 s. */
    lead = 1.5f * frame_dt;
    if (lead < 0.1f)
        lead = 0.1f;
    if (lead > 0.5f)
        lead = 0.5f;
    queued = plat_audio_queued();
    if (queued < 0)
        return;
    room = (int)(lead * (float)audio_rate) - queued;
    while (room > 0) {
        int n = room > 512 ? 512 : room;

        sfx_mix(pcm, n);
        plat_audio_write(pcm, n);
        room -= n;
    }
}

/* ---- input --------------------------------------------------------------- */

/* A loaded game: a spire lit in a save from before the ending (version 1)
 * still shines, without a summary. */
static void after_load(void)
{
    if (world_sockets_lit(&world) == SPIRE_SOCKETS)
        game.stats.won = 1;
    lit_at = -1.0;
    summary_close("closed");
    if (opt_stats) {
        printf("WD_LOAD won=%d play_ms=%lu dug=%lu placed=%lu deepest=%d\n", game.stats.won,
               game.stats.play_ms, game.stats.dug, game.stats.placed, game.stats.deepest);
        fflush(stdout);
    }
}

static int handle_events(void)
{
    struct plat_event ev;

    while (plat_poll(&ev)) {
        switch (ev.type) {
        case EV_QUIT:
            return 0;
        case EV_RESIZE:
            render_resize(ev.w, ev.h);
            break;
        case EV_MOTION:
            if (grabbed) {
                game.player.yaw += ev.dx * 0.0035f;
                game.player.pitch -= ev.dy * 0.0035f;
            }
            break;
        case EV_BUTTONDOWN:
            if (summary_visible() && now_s >= summary_from + SUMMARY_GUARD_S) {
                summary_close("dismissed");
                break;
            }
            if (!grabbed) {
                grabbed = 1;
                plat_grab(1);
                break;
            }
            if (ev.button == 4)
                game.selected = (game.selected + HOTBAR_N - 1) % HOTBAR_N;
            else if (ev.button == 5)
                game.selected = (game.selected + 1) % HOTBAR_N;
            else if (ev.button < 6) {
                buttons[ev.button] = 1;
                if (ev.button == 1) {
                    dig();
                    dig_cool = 0.3f;
                } else if (ev.button == 3) {
                    place();
                }
            }
            break;
        case EV_BUTTONUP:
            if (ev.button < 6)
                buttons[ev.button] = 0;
            break;
        case EV_KEYUP:
            if (ev.key >= 0 && ev.key < K_MAX)
                keys[ev.key] = 0;
            break;
        case EV_KEYDOWN:
            if (summary_visible() && now_s >= summary_from + SUMMARY_GUARD_S) {
                summary_close("dismissed");
                break;  /* the key only closes it */
            }
            if (ev.key >= 0 && ev.key < K_MAX)
                keys[ev.key] = 1;
            switch (ev.key) {
            case K_ESC:
                if (!grabbed)
                    return 0;
                grabbed = 0;
                plat_grab(0);
                break;
            case 'q':
                return 0;
            case 'f':
                opt_stats = !opt_stats;
                break;
            case 'g':
                game.player.fly = !game.player.fly;
                say(game.player.fly ? "FLYING" : "WALKING");
                break;
            case 'm':
                grabbed = !grabbed;
                plat_grab(grabbed);
                break;
            case 'x':
                dig();
                break;
            case 'c':
                place();
                break;
            case 'k':
            case K_F5:
                say(save_file(&game, opt_save) == 0 ? "SAVED" : "SAVE FAILED");
                break;
            case 'l':
            case K_F9:
                if (load_file(&game, opt_save) == 0) {
                    after_load();
                    say("LOADED");
                } else {
                    say("LOAD FAILED");
                }
                break;
            case 'n':
                game.tod = (game.tod + 8192) & 0xffff;
                stats_tick(&game.stats, 0, 8192, game.player.y);
                break;
            case K_PGUP:
                if (opt_vd < 6)
                    opt_vd++;
                view_dist = opt_vd;
                break;
            case K_PGDN:
                if (opt_vd > 1)
                    opt_vd--;
                view_dist = opt_vd;
                break;
            default:
                if (ev.key >= '1' && ev.key <= '9')
                    game.selected = ev.key - '1';
                else if (ev.key == '0')
                    game.selected = 9;
                else if (ev.key == '-')
                    game.selected = 10;
                else if (ev.key == '=')
                    game.selected = 11;
                else if (ev.key == K_TAB)
                    game.selected = (game.selected + 1) % HOTBAR_N;
                break;
            }
            break;
        }
    }
    return 1;
}

static void update(float dt, float real_dt)
{
    struct player *p = &game.player;
    float fwd = (float)(keys['w'] - keys['s']), side = (float)(keys['d'] - keys['a']);
    float turn = 2.2f * dt;
    int steps, i;

    p->yaw += (float)(keys[K_RIGHT] - keys[K_LEFT]) * turn;
    p->pitch += (float)(keys[K_UP] - keys[K_DOWN]) * turn * 0.7f;
    if (p->pitch > 1.55f)
        p->pitch = 1.55f;
    if (p->pitch < -1.55f)
        p->pitch = -1.55f;
    if (p->yaw > 6.2831853f)
        p->yaw -= 6.2831853f;
    if (p->yaw < 0.0f)
        p->yaw += 6.2831853f;
    /* physics in steps of at most 1/50 s */
    steps = (int)(dt * 50.0f) + 1;
    for (i = 0; i < steps; i++)
        if (player_update(p, &world, dt / steps, fwd, side, keys[K_SPACE],
                          keys[K_SHIFT] || keys['z']))
            sfx_play(SFX_STEP, (int)(p->x + p->z));
    pick();
    if (buttons[1] && grabbed) {
        dig_cool -= dt;
        if (dig_cool <= 0.0f) {
            dig();
            dig_cool = 0.3f;
        }
    }
    {
        unsigned long ticks = (unsigned long)(dt * 65536.0f / (float)opt_day);
        static double ms_left;
        unsigned long ms;

        game.tod = (game.tod + ticks) & 0xffff;
        /* real time in whole milliseconds; the fraction is carried */
        ms_left += real_dt * 1000.0;
        ms = (unsigned long)ms_left;
        ms_left -= (double)ms;
        stats_tick(&game.stats, ms, ticks, p->y);
    }
    if (summary_from >= 0.0 && now_s >= summary_until)
        summary_close("timeout");
}

/* ---- interactive loop ---------------------------------------------------- */

static int run_interactive(void)
{
    double last = plat_seconds(), window_start = last, busy = 0.0, due = last, t0;
    int frames = 0, window_frames = 0, windows = 0, calm = 0, fps = 0, load = 0;
    char stats[96];

    stats[0] = 0;
    for (;;) {
        double t;
        float dt, real_dt;

        t0 = now_s = plat_seconds();
        if (!handle_events())
            break;
        dt = (float)(t0 - last);
        frame_dt = dt;
        /* played time counts slow frames in full, but not a stopped process */
        real_dt = dt > 1.0f ? 1.0f : dt;
        if (dt > 0.1f)
            dt = 0.1f;
        last = t0;
        update(dt, real_dt);
        render_build(&world, game.player.x, game.player.z, view_dist, opt_mesh);
        if (opt_stats)
            sprintf(stats, "FPS %d  TRIS %ld  CH %d  VD %d  LOAD %d%%  MESH %.1fMS",
                    fps, render_stats.tris, render_stats.chunks_drawn, view_dist, load,
                    render_stats.build_ms_last);
        draw(opt_stats ? stats : NULL, 1);
        audio_pump();
        plat_swap();
        t = plat_seconds();
        busy += t - t0;
        frames++;
        if (opt_frames && frames >= opt_frames)
            break;

        /* once a second: measure, adapt the view distance like Tidal Lock's detail */
        if (t - window_start >= 1.0) {
            double secs = t - window_start;

            fps = (int)((frames - window_frames) / secs + 0.5);
            load = (int)(busy * 100.0 / secs);
            if (++windows > 2 && fps < opt_cap * 9 / 10 && load > 60) {
                if (view_dist > 1)
                    view_dist--;
                calm = 0;
            } else if (windows > 2 && load < 45 && view_dist < opt_vd) {
                if (++calm >= 4) {
                    view_dist++;
                    calm = 0;
                }
            } else {
                calm = 0;
            }
            if (opt_stats) {
                printf("WD_STATS fps=%d tris=%ld chunks=%d vd=%d load=%d mesh_ms=%.2f builds=%d\n",
                       fps, render_stats.tris, render_stats.chunks_drawn, view_dist, load,
                       render_stats.builds ? render_stats.build_ms_total / render_stats.builds
                                           : 0.0,
                       render_stats.builds);
                fflush(stdout);
            }
            window_start = t;
            window_frames = frames;
            busy = 0.0;
        }
        /* the frame cap */
        due += 1.0 / opt_cap;
        if (due < t - 0.25)
            due = t;
        if (due > t)
            plat_sleep_ms((int)((due - t) * 1000.0) + 0);
    }
    printf("WD_EXIT frames=%d\n", frames);
    return 0;
}

/* ---- headless: fixed cameras, screenshots, benchmark --------------------- */

static void look_at(struct player *p, float x, float y, float z, float tx, float ty, float tz)
{
    float dx = tx - x, dy = ty - y, dz = tz - z;

    p->x = x;
    p->y = y - PLAYER_EYE;
    p->z = z;
    p->yaw = (float)atan2(dx, -dz);
    p->pitch = (float)atan2(dy, sqrt(dx * dx + dz * dz));
}

/* Camera presets: 0 the spire from the south-east, 1 a lumen seam in a cave,
 * 2 a high view over the land, 3 where a new game starts. */
static void preset(int n)
{
    struct player *p = &game.player;
    float sx = world.spawn_x + 0.5f, sy = (float)world.spawn_y, sz = world.spawn_z + 0.5f;

    if (n == 3) {
        player_spawn(p, &world);
        return;
    }

    if (n == 1) {
        int best = -1, bx = 0, by = 0, bz = 0, x, y, z;

        /* the lumen block nearest to the spire with three air cells in front */
        for (y = 1; y < WORLD_H - 4; y++)
            for (z = 4; z < WORLD_Z - 4; z++)
                for (x = 4; x < WORLD_X - 4; x++) {
                    int d, k, dir;

                    if (world.blocks[world_index(x, y, z)] != B_LUMEN)
                        continue;
                    for (dir = 0; dir < 4; dir++) {
                        int ox = dir == 0 ? 1 : dir == 1 ? -1 : 0;
                        int oz = dir == 2 ? 1 : dir == 3 ? -1 : 0;

                        for (k = 1; k <= 3; k++)
                            if (world_get(&world, x + ox * k, y, z + oz * k) != B_AIR)
                                break;
                        if (k <= 3)
                            continue;
                        d = (x - world.spawn_x) * (x - world.spawn_x) +
                            (z - world.spawn_z) * (z - world.spawn_z);
                        if (best < 0 || d < best) {
                            best = d;
                            bx = x + ox * 3;
                            by = y;
                            bz = z + oz * 3;
                            look_at(p, bx + 0.5f, by + 0.6f, bz + 0.5f, x + 0.5f, y + 0.5f,
                                    z + 0.5f);
                        }
                    }
                }
        if (best >= 0) {
            printf("WD_CAM 1 cave at %d %d %d\n", bx, by, bz);
            return;
        }
        n = 0;
    }
    if (n == 2)
        look_at(p, 6.0f, (float)WORLD_H + 6.0f, 6.0f, sx, sy - 6.0f, sz);
    else
        look_at(p, sx + 11.0f, sy + 7.0f, sz + 13.0f, sx, sy + 1.5f, sz);
}

static void headless_frame(void)
{
    pick();
    draw(NULL, 1);
    glFinish();
}

static int run_shot(void)
{
    unsigned char *rgb;
    int w = render_width(), h = render_height();
    double t0 = plat_seconds();
    int n;

    preset(opt_cam < 0 ? 0 : opt_cam);
    if (opt_tod >= 0)
        game.tod = (unsigned long)opt_tod;
    now_s = 0.0;
    if (opt_ending) {
        summary_from = 0.0;
        summary_until = 1e9;
    }
    n = render_build(&world, game.player.x, game.player.z, view_dist, -1);
    printf("WD_BUILD chunks=%d total_ms=%.1f avg_ms=%.2f max_ms=%.2f\n", n,
           (plat_seconds() - t0) * 1000.0, render_stats.build_ms_total / (n ? n : 1),
           render_stats.build_ms_max);
    headless_frame();
    rgb = (unsigned char *)malloc((size_t)w * h * 3);
    if (rgb == NULL)
        return 2;
    render_read(rgb);
    if (png_write(opt_shot, rgb, w, h) != 0) {
        fprintf(stderr, "cannot write %s\n", opt_shot);
        free(rgb);
        return 2;
    }
    printf("WD_SHOT %s cam=%d tod=%lu tris=%ld culled_deep=%ld culled_dir=%ld chunks=%d fog=%d\n",
           opt_shot, opt_cam, game.tod, render_stats.tris, render_stats.tris_culled_deep,
           render_stats.tris_culled_dir, render_stats.chunks_drawn, render_fog);
    free(rgb);
    fflush(stdout);
    if (opt_hold > 0 && !plat_headless()) {
        /* show it: the same frame again, swapped to the front, for a screen capture */
        double until;

        headless_frame();
        plat_swap();
        glFinish();
        printf("WD_SHOWN %s\n", opt_shot);
        fflush(stdout);
        until = plat_seconds() + opt_hold;
        while (plat_seconds() < until) {
            struct plat_event ev;

            while (plat_poll(&ev))
                if (ev.type == EV_KEYDOWN && (ev.key == 'q' || ev.key == K_ESC))
                    until = 0.0;
            plat_sleep_ms(100);
        }
    }
    return 0;
}

/* An orbit around the spire. Every fifth frame digs the block under the
 * crosshair, so one chunk mesh is rebuilt during the run, like play. */
static int run_bench(void)
{
    double t_render = 0.0, t_build = 0.0;
    long tris_sum = 0, tris_max = 0;
    int f, rebuilt = 0, c, digs = 0;
    long quads_greedy = 0, quads_naive = 0, quads_deep = 0;
    struct mesh m;

    /* greedy against one quad per face, over the whole world */
    mesh_init(&m);
    for (c = 0; c < NCHUNKS; c++) {
        int minh = WORLD_H, x, z, q;

        for (z = 0; z < CH_Z; z++)
            for (x = 0; x < CH_X; x++)
                if (world.height[(c / WORLD_CX) * CH_Z + z][(c % WORLD_CX) * CH_X + x] < minh)
                    minh = world.height[(c / WORLD_CX) * CH_Z + z][(c % WORLD_CX) * CH_X + x];
        mesh_chunk(&world, c % WORLD_CX, c / WORLD_CX, 1, &m);
        quads_greedy += m.lit.quads + m.glow.quads;
        /* quads wholly below the lowest surface of their chunk: cave walls */
        for (q = 0; q < m.lit.quads; q++) {
            const struct mvert *v = m.lit.v + 4 * q;

            if (v[0].y < minh - 1 && v[1].y < minh - 1 && v[2].y < minh - 1 && v[3].y < minh - 1)
                quads_deep++;
        }
        mesh_chunk(&world, c % WORLD_CX, c / WORLD_CX, 0, &m);
        quads_naive += m.lit.quads + m.glow.quads;
    }
    mesh_free(&m);
    printf("WD_MESH world quads greedy=%ld naive=%ld ratio=%.2f deep=%ld\n", quads_greedy,
           quads_naive, (double)quads_naive / (double)(quads_greedy ? quads_greedy : 1), quads_deep);

    game.tod = opt_tod >= 0 ? (unsigned long)opt_tod : 14000;
    preset(0);
    render_build(&world, game.player.x, game.player.z, view_dist, -1);
    render_stats.build_ms_total = 0.0;
    render_stats.build_ms_max = 0.0;
    render_stats.builds = 0;
    for (f = 0; f < opt_bench; f++) {
        float a = (float)f / (float)opt_bench * 6.2831853f;
        float cx = world.spawn_x + 0.5f, cz = world.spawn_z + 0.5f;
        double t0, t1;

        look_at(&game.player, cx + (float)sin(a) * 22.0f, world.spawn_y + 9.0f,
                cz + (float)cos(a) * 22.0f, cx, (float)world.spawn_y - 2.0f, cz);
        pick();
        if (f % 5 == 4 && target.hit) {
            dig();
            digs++;
        }
        t0 = plat_seconds();
        rebuilt += render_build(&world, game.player.x, game.player.z, view_dist, opt_mesh);
        t1 = plat_seconds();
        draw(NULL, 1);
        plat_swap();    /* glFinish in the headless layer */
        t_build += t1 - t0;
        t_render += plat_seconds() - t1;
        tris_sum += render_stats.tris;
        if (render_stats.tris > tris_max)
            tris_max = render_stats.tris;
    }
    printf("WD_BENCH frames=%d vd=%d size=%dx%d ms_per_frame=%.2f build_ms_per_frame=%.2f "
           "tris_avg=%ld tris_max=%ld chunks_last=%d cave_cull=%d dir_cull=%d\n",
           opt_bench, view_dist, render_width(), render_height(),
           t_render * 1000.0 / opt_bench, t_build * 1000.0 / opt_bench,
           tris_sum / (opt_bench ? opt_bench : 1), tris_max, render_stats.chunks_drawn,
           render_cave_cull, render_dir_cull);
    printf("WD_REBUILD digs=%d rebuilt=%d avg_ms=%.2f max_ms=%.2f\n", digs, rebuilt,
           render_stats.builds ? render_stats.build_ms_total / render_stats.builds : 0.0,
           render_stats.build_ms_max);
    return 0;
}

/* Writes each effect into a WAV file (mono 16-bit little-endian), for listening tests. */
static int write_wav(const char *path)
{
    int rate = AUDIO_RATE, n = rate * 5, i;
    short *pcm = (short *)malloc((size_t)n * sizeof(short));
    unsigned char hdr[44];
    FILE *f;

    if (pcm == NULL)
        return 2;
    sfx_init(rate);
    /* the four short effects 0.75 s apart, then the fanfare */
    for (i = 0; i < SFX_FANFARE; i++) {
        sfx_play(i, 3);
        sfx_mix(pcm + i * rate * 3 / 4, rate * 3 / 4);
    }
    sfx_play(SFX_FANFARE, 0);
    sfx_mix(pcm + rate * 3, rate * 2);
    f = fopen(path, "wb");
    if (f == NULL) {
        free(pcm);
        return 2;
    }
    memcpy(hdr, "RIFF\0\0\0\0WAVEfmt \x10\0\0\0\x01\0\x01\0\0\0\0\0\0\0\0\0\x02\0\x10\0data", 40);
#define LE32(p, v) ((p)[0] = (unsigned char)(v), (p)[1] = (unsigned char)((v) >> 8), \
                    (p)[2] = (unsigned char)((v) >> 16), (p)[3] = (unsigned char)((v) >> 24))
    LE32(hdr + 4, 36 + n * 2);
    LE32(hdr + 24, rate);
    LE32(hdr + 28, rate * 2);
    LE32(hdr + 40, n * 2);
    fwrite(hdr, 1, 44, f);
    for (i = 0; i < n; i++) {
        unsigned char b[2];

        b[0] = (unsigned char)(pcm[i] & 0xff);
        b[1] = (unsigned char)((pcm[i] >> 8) & 0xff);
        fwrite(b, 1, 2, f);
    }
    fclose(f);
    free(pcm);
    printf("WD_WAV %s samples=%d rate=%d\n", path, n, rate);
    return 0;
}

static void usage(void)
{
    fprintf(stderr,
            "usage: waferdeep [options]\n"
            "  -w WxH      window size (640x480)       -f   full screen\n"
            "  -s          statistics line (F toggles)  -r N frame rate cap (20)\n"
            "  -v N        view distance in chunks (3)  -m N chunk meshes built a frame (1)\n"
            "  -seed N     world seed                   -c   creative (endless blocks)\n"
            "  -o FILE     save file (wafer.wds)        -load FILE  start from a save\n"
            "  -L          no GL lighting (no day/night dimming)\n"
            "  -naive      one quad per face (no greedy merge)\n"
            "  -u          no cave culling (draw deep cave faces from above ground)\n"
            "  -D          no direction culling (send faces turned away too)\n"
            "  -nofog      no fog\n"
            "  -q          no sound                     -day N  seconds per day (480)\n"
            "  -frames N   quit after N frames\n");
    fprintf(stderr,
            "headless:  -shot FILE.png [-cam 0-3] [-tod 0..65535] [-lit N] [-ending]\n"
            "           -bench N   -wav FILE\n"
            "           -lit N: N spire sockets lit (8: the spire is lit); the socket in front\n"
            "           of the start is lit last.  -ending: the shot shows the summary.\n"
            "           -hold N: with a window, also show the shot for N seconds\n");
}

int game_main(int argc, char **argv)
{
    struct plat_config cfg;
    int i, r;

    for (i = 1; i < argc; i++) {
        const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : NULL;

        if (!strcmp(a, "-f"))
            opt_full = 1;
        else if (!strcmp(a, "-s"))
            opt_stats = 1;
        else if (!strcmp(a, "-c"))
            opt_creative = 1;
        else if (!strcmp(a, "-L"))
            render_lighting = 0;
        else if (!strcmp(a, "-u"))
            render_cave_cull = 0;
        else if (!strcmp(a, "-D"))
            render_dir_cull = 0;
        else if (!strcmp(a, "-nofog"))
            render_fog = 0;
        else if (!strcmp(a, "-naive"))
            render_greedy = 0;
        else if (!strcmp(a, "-ending"))
            opt_ending = 1;
        else if (!strcmp(a, "-q"))
            opt_sound = 0;
        else if (v && !strcmp(a, "-w") && sscanf(v, "%dx%d", &opt_w, &opt_h) == 2)
            i++;
        else if (v && !strcmp(a, "-r") && atoi(v) >= 1 && atoi(v) <= 60)
            opt_cap = atoi(argv[++i]);
        else if (v && !strcmp(a, "-v") && atoi(v) >= 1 && atoi(v) <= 6)
            opt_vd = atoi(argv[++i]);
        else if (v && !strcmp(a, "-m") && atoi(v) >= 1)
            opt_mesh = atoi(argv[++i]);
        else if (v && !strcmp(a, "-seed"))
            opt_seed = strtoul(argv[++i], NULL, 0);
        else if (v && !strcmp(a, "-o"))
            opt_save = argv[++i];
        else if (v && !strcmp(a, "-load"))
            opt_load = argv[++i];
        else if (v && !strcmp(a, "-day") && atoi(v) > 0)
            opt_day = atoi(argv[++i]);
        else if (v && !strcmp(a, "-frames"))
            opt_frames = atoi(argv[++i]);
        else if (v && !strcmp(a, "-shot"))
            opt_shot = argv[++i];
        else if (v && !strcmp(a, "-cam"))
            opt_cam = atoi(argv[++i]);
        else if (v && !strcmp(a, "-tod"))
            opt_tod = atol(argv[++i]) & 0xffff;
        else if (v && !strcmp(a, "-bench"))
            opt_bench = atoi(argv[++i]);
        else if (v && !strcmp(a, "-lit"))
            opt_lit = atoi(argv[++i]);
        else if (v && !strcmp(a, "-hold"))
            opt_hold = atoi(argv[++i]);
        else if (v && !strcmp(a, "-wav"))
            opt_wav = argv[++i];
        else {
            usage();
            return 1;
        }
    }
    if (opt_wav)
        return write_wav(opt_wav);
    if (world_alloc(&world) != 0) {
        fprintf(stderr, "out of memory\n");
        return 2;
    }
    new_game();
    if (opt_load) {
        if ((r = load_file(&game, opt_load)) != 0)
            fprintf(stderr, "cannot load %s (%d), new world\n", opt_load, r);
        else
            after_load();
    }
    view_dist = opt_vd;
    /* -lit N: light N spire sockets (for screenshots and tests). The socket
     * right in front of the start comes last, so -lit 7 leaves the player
     * facing the last one. */
    {
        int x, z, pass;

        for (pass = 0; pass < 2; pass++)
            for (z = world.spawn_z - 2; z <= world.spawn_z + 2 && opt_lit > 0; z++)
                for (x = world.spawn_x - 2; x <= world.spawn_x + 2 && opt_lit > 0; x++) {
                    int front = x == world.spawn_x && z == world.spawn_z + 2;

                    if (front == pass && world_get(&world, x, world.spawn_y, z) == B_SOCKET) {
                        world_set(&world, x, world.spawn_y, z, B_SOCKET_LIT);
                        opt_lit--;
                    }
                }
        if (world_sockets_lit(&world) == SPIRE_SOCKETS)
            game.stats.won = 1;
    }

    cfg.title = "Wafer Deep";
    cfg.width = opt_w;
    cfg.height = opt_h;
    cfg.fullscreen = opt_full;
    if (plat_open(&cfg) != 0) {
        fprintf(stderr, "cannot open the display\n");
        return 2;
    }
    if (render_init() != 0) {
        fprintf(stderr, "cannot allocate display lists\n");
        plat_close();
        return 2;
    }
    render_resize(opt_w, opt_h);
    printf("WD_START platform=%s gl=%s/%s size=%dx%d seed=%lu greedy=%d lighting=%d\n",
           plat_name(), (const char *)glGetString(GL_RENDERER),
           (const char *)glGetString(GL_VERSION), opt_w, opt_h, opt_seed, render_greedy,
           render_lighting);
    fflush(stdout);

    if (opt_shot)
        r = run_shot();
    else if (opt_bench)
        r = run_bench();
    else {
        double t0 = plat_seconds();
        int n;

        audio_rate = opt_sound ? plat_audio_open(AUDIO_RATE) : 0;
        sfx_init(audio_rate ? audio_rate : AUDIO_RATE);
        printf("WD_AUDIO rate=%d\n", audio_rate);
        n = render_build(&world, game.player.x, game.player.z, view_dist, -1);
        printf("WD_BUILD chunks=%d total_ms=%.1f\n", n, (plat_seconds() - t0) * 1000.0);
        say("FIND LUMEN SHARDS, LIGHT THE SPIRE");
        if (plat_headless())
            grabbed = 0;
        r = run_interactive();
        if (audio_rate)
            plat_audio_close();
    }
    plat_close();
    world_free(&world);
    return r;
}
