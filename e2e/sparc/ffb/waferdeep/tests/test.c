/*
 * Wafer Deep: engine unit tests (no GL). Built natively and for sparc64
 * (big-endian, strict alignment) under qemu-user; the golden values must
 * match on both.
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "../src/wd.h"

/* Golden values from the x86-64 build; any host must reproduce them. */
#define GOLDEN_WORLD_HASH 0x6b3fb1f0UL
#define GOLDEN_SAVE_CRC 0x59402ce2UL
#define GOLDEN_SAVE_SIZE 121UL
#define GOLDEN_CHUNK_QUADS 38601L

static int failures, checks;

#define CHECK(cond, ...) do { \
        checks++; \
        if (!(cond)) { \
            failures++; \
            printf("FAIL %s:%d: ", __FILE__, __LINE__); \
            printf(__VA_ARGS__); \
            printf("\n"); \
        } \
    } while (0)

static struct world w;

static long chunk_quads(int cx, int cz, int greedy)
{
    struct mesh m;
    long n;

    mesh_init(&m);
    mesh_chunk(&w, cx, cz, greedy, &m);
    n = m.lit.quads + m.glow.quads;
    mesh_free(&m);
    return n;
}

static void test_endian(void)
{
    unsigned char b[8];
    union { unsigned long l; unsigned char c[sizeof(unsigned long)]; } u;
    static const unsigned char crc_in[] = "123456789";

    u.l = 1;
    printf("host: %s-endian, sizeof(long)=%d\n", u.c[0] ? "little" : "big", (int)sizeof(long));
    put16(b, 0xbeef);
    put32(b + 2, 0x12345678UL);
    CHECK(b[0] == 0xbe && b[1] == 0xef, "put16 byte order");
    CHECK(b[2] == 0x12 && b[3] == 0x34 && b[4] == 0x56 && b[5] == 0x78, "put32 byte order");
    CHECK(get16(b) == 0xbeef, "get16");
    CHECK(get32(b + 2) == 0x12345678UL, "get32");
    /* unaligned reads must work on SPARC: byte access only */
    put32(b + 3, 0xcafef00dUL);
    CHECK(get32(b + 3) == 0xcafef00dUL, "unaligned get32");
    CHECK(wd_crc32(0, crc_in, 9) == 0xcbf43926UL, "crc32 check value %08lx",
          wd_crc32(0, crc_in, 9));
}

static void test_noise(void)
{
    int i, lo = 65535, hi = 0;

    for (i = 0; i < 4096; i++) {
        int n = wd_noise2(i * 7, i * 13, 4, 42);

        if (n < lo)
            lo = n;
        if (n > hi)
            hi = n;
    }
    CHECK(lo >= 0 && hi <= 65535 && hi - lo > 30000, "noise range %d..%d", lo, hi);
    CHECK(wd_hash3(1, 2, 3, 4) == wd_hash3(1, 2, 3, 4), "hash stable");
    CHECK(wd_hash3(1, 2, 3, 4) != wd_hash3(1, 2, 3, 5), "hash seed");
    printf("hash3(1,2,3,4)=%08lx noise2(100,200,5,7)=%d noise3(5,6,7,3,9)=%d\n",
           wd_hash3(1, 2, 3, 4), wd_noise2(100, 200, 5, 7), wd_noise3(5, 6, 7, 3, 9));
}

static void test_worldgen(void)
{
    unsigned long h1, h2, h3;
    int lumen, sockets, x, z, ok = 1;

    world_generate(&w, 1234);
    h1 = world_hash(&w);
    world_generate(&w, 1234);
    h2 = world_hash(&w);
    world_generate(&w, 1235);
    h3 = world_hash(&w);
    CHECK(h1 == h2, "same seed, same world (%08lx %08lx)", h1, h2);
    CHECK(h1 != h3, "other seed, other world");
    printf("world hash seed 1234: %08lx\n", h1);
    if (GOLDEN_WORLD_HASH)
        CHECK(h1 == GOLDEN_WORLD_HASH, "golden world hash %08lx", h1);

    world_generate(&w, 1234);
    lumen = world_count(&w, B_LUMEN);
    sockets = world_count(&w, B_SOCKET);
    CHECK(lumen >= 8, "enough lumen shards (%d)", lumen);
    CHECK(sockets == 8, "eight sockets (%d)", sockets);
    CHECK(world_get(&w, w.spawn_x, w.spawn_y - 1, w.spawn_z) == B_WAFER, "spire platform");
    for (z = 0; z < WORLD_Z; z++)
        for (x = 0; x < WORLD_X; x++)
            if (world_get(&w, x, 0, z) != B_BASALT)
                ok = 0;
    CHECK(ok, "basalt floor");
    printf("lumen=%d quartz=%d verdite=%d stalk=%d spawn=%d,%d,%d\n", lumen,
           world_count(&w, B_QUARTZ), world_count(&w, B_VERDITE), world_count(&w, B_STALK),
           w.spawn_x, w.spawn_y, w.spawn_z);
}

static void test_mesher(void)
{
    long q, g, n;
    int x, y, z;

    world_clear(&w);
    world_set(&w, 5, 10, 5, B_SLATE);
    CHECK(chunk_quads(0, 0, 1) == 6, "single block: 6 quads (%ld)", chunk_quads(0, 0, 1));

    world_clear(&w);
    for (y = 10; y < 13; y++)
        for (z = 2; z < 5; z++)
            for (x = 2; x < 5; x++)
                world_set(&w, x, y, z, B_SLATE);
    CHECK(chunk_quads(0, 0, 1) == 6, "3x3x3 cube greedy: 6 quads (%ld)", chunk_quads(0, 0, 1));
    CHECK(chunk_quads(0, 0, 0) == 54, "3x3x3 cube naive: 54 quads (%ld)", chunk_quads(0, 0, 0));

    world_clear(&w);
    world_set(&w, 3, 10, 3, B_SLATE);
    world_set(&w, 4, 10, 3, B_BRICK);
    CHECK(chunk_quads(0, 0, 1) == 10, "two types side by side: 10 quads (%ld)",
          chunk_quads(0, 0, 1));

    /* a row of three under a roof at one end: the shaded top face splits */
    world_clear(&w);
    world_set(&w, 3, 10, 3, B_SLATE);
    world_set(&w, 4, 10, 3, B_SLATE);
    world_set(&w, 5, 10, 3, B_SLATE);
    CHECK(chunk_quads(0, 0, 1) == 6, "row of three: 6 quads (%ld)", chunk_quads(0, 0, 1));
    world_set(&w, 5, 14, 3, B_WAFER);
    CHECK(chunk_quads(0, 0, 1) == 6 + 1 + 6, "row under a roof: 13 quads (%ld)",
          chunk_quads(0, 0, 1));

    /* a block on the chunk border belongs to its own chunk only */
    world_clear(&w);
    world_set(&w, 15, 10, 0, B_SLATE);
    world_set(&w, 16, 10, 0, B_SLATE);
    CHECK(chunk_quads(0, 0, 1) == 5 && chunk_quads(1, 0, 1) == 5,
          "border pair: 5 + 5 (%ld + %ld)", chunk_quads(0, 0, 1), chunk_quads(1, 0, 1));
    /* dirty flags reach the neighbour chunk */
    memset(w.dirty, 0, sizeof(w.dirty));
    world_set(&w, 16, 11, 0, B_SLATE);
    CHECK(w.dirty[0] && w.dirty[1] && !w.dirty[2], "border edit marks both chunks");

    /* winding: every quad's normal points out of its block */
    world_clear(&w);
    world_set(&w, 8, 20, 8, B_SLATE);
    {
        struct mesh m;
        int i, ok = 1;

        mesh_init(&m);
        mesh_chunk(&w, 0, 0, 1, &m);
        for (i = 0; i < m.lit.quads; i++) {
            const struct mvert *v = m.lit.v + 4 * i;
            long ax = v[1].x - v[0].x, ay = v[1].y - v[0].y, az = v[1].z - v[0].z;
            long bx = v[2].x - v[0].x, by = v[2].y - v[0].y, bz = v[2].z - v[0].z;
            long nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
            /* face centre minus block centre (doubled) */
            long cx = v[0].x + v[2].x - 17, cy = v[0].y + v[2].y - 41, cz = v[0].z + v[2].z - 17;

            if (nx * cx + ny * cy + nz * cz <= 0)
                ok = 0;
        }
        CHECK(ok, "counter-clockwise from outside");
        mesh_free(&m);
    }

    /* the generated world: greedy against naive, and a golden count */
    world_generate(&w, 1234);
    g = chunk_quads(4, 4, 1);
    n = chunk_quads(4, 4, 0);
    q = 0;
    for (x = 0; x < WORLD_CX; x++)
        for (z = 0; z < WORLD_CZ; z++)
            q += chunk_quads(x, z, 1);
    printf("chunk 4,4: greedy %ld naive %ld; world greedy %ld\n", g, n, q);
    CHECK(g < n, "greedy merges");
    if (GOLDEN_CHUNK_QUADS)
        CHECK(q == GOLDEN_CHUNK_QUADS, "golden world quad count %ld", q);
}

static void test_ray(void)
{
    struct ray_hit h;
    float o[3], d[3];

    world_clear(&w);
    world_set(&w, 10, 20, 10, B_SLATE);
    o[0] = 10.5f; o[1] = 20.5f; o[2] = 5.5f;
    d[0] = 0.0f; d[1] = 0.0f; d[2] = 1.0f;
    ray_cast(&w, o, d, 6.0f, &h);
    CHECK(h.hit && h.x == 10 && h.y == 20 && h.z == 10, "straight hit");
    CHECK(h.nx == 0 && h.ny == 0 && h.nz == -1, "face normal -z (%d %d %d)", h.nx, h.ny, h.nz);
    CHECK(fabs(h.dist - 4.5f) < 1e-4, "distance %f", h.dist);

    o[2] = 2.5f;
    ray_cast(&w, o, d, 6.0f, &h);
    CHECK(!h.hit, "out of reach");

    /* from above at an angle onto the top face */
    o[0] = 8.2f; o[1] = 23.7f; o[2] = 10.5f;
    d[0] = 0.6f; d[1] = -0.8f; d[2] = 0.0f;
    ray_cast(&w, o, d, 6.0f, &h);
    CHECK(h.hit && h.x == 10 && h.y == 20 && h.z == 10 && h.ny == 1,
          "diagonal onto the top (%d %d %d n %d %d %d)", h.x, h.y, h.z, h.nx, h.ny, h.nz);

    /* negative direction */
    o[0] = 14.5f; o[1] = 20.5f; o[2] = 10.5f;
    d[0] = -1.0f; d[1] = 0.0f; d[2] = 0.0f;
    ray_cast(&w, o, d, 6.0f, &h);
    CHECK(h.hit && h.x == 10 && h.nx == 1, "negative x hit, normal +x");
}

static void test_player(void)
{
    struct player p;
    int i;

    world_generate(&w, 1234);
    player_spawn(&p, &w);
    for (i = 0; i < 200; i++)
        player_update(&p, &w, 0.02f, 0.0f, 0.0f, 0, 0);
    CHECK(p.on_ground, "player lands");
    CHECK(fabs(p.y - (float)w.spawn_y) < 0.01f, "standing on the platform (y %f, want %d)", p.y,
          w.spawn_y);
    /* walk into the pillar: must not pass through */
    for (i = 0; i < 200; i++)
        player_update(&p, &w, 0.02f, 1.0f, 0.0f, 0, 0);
    CHECK(p.z > w.spawn_z + 1.0f, "pillar blocks (z %f)", p.z);
}

static void test_save(void)
{
    struct game_state a, b;
    struct world w2;
    unsigned char *buf;
    size_t n;
    unsigned long crc;
    int r;

    world_generate(&w, 1234);
    memset(&a, 0, sizeof(a));
    a.world = &w;
    player_spawn(&a.player, &w);
    a.player.yaw = -1.25f;
    a.player.pitch = 0.5f;
    a.player.x += 0.37f;
    a.tod = 40000;
    a.inv[B_BRICK] = 63;
    a.inv[B_LUMEN] = 2;
    a.selected = 4;

    /* golden: a fresh world's file is the same bytes on every host */
    n = save_encode(&a, &buf);
    crc = get32(buf + n - 4);
    printf("save: %lu bytes, crc %08lx\n", (unsigned long)n, crc);
    if (GOLDEN_SAVE_SIZE)
        CHECK(n == GOLDEN_SAVE_SIZE && crc == GOLDEN_SAVE_CRC, "golden save %lu %08lx",
              (unsigned long)n, crc);

    world_set(&w, 3, 30, 3, B_BRICK);
    world_set(&w, 100, 1, 100, B_AIR);
    world_set(&w, w.spawn_x - 2, w.spawn_y, w.spawn_z, B_SOCKET_LIT);
    free(buf);
    n = save_encode(&a, &buf);
    CHECK(n > 0, "encode");

    world_alloc(&w2);
    memset(&b, 0, sizeof(b));
    b.world = &w2;
    r = save_decode(&b, buf, n);
    CHECK(r == 0, "decode (%d)", r);
    CHECK(memcmp(w.blocks, w2.blocks, (size_t)WORLD_VOL) == 0, "blocks round trip");
    CHECK(w2.seed == 1234, "seed");
    CHECK(fabs(b.player.x - a.player.x) < 0.005f && fabs(b.player.y - a.player.y) < 0.005f &&
          fabs(b.player.z - a.player.z) < 0.005f, "position");
    CHECK(fabs(b.player.yaw + 1.25f) < 0.0002f && fabs(b.player.pitch - 0.5f) < 0.0002f,
          "angles (%f %f)", b.player.yaw, b.player.pitch);
    CHECK(b.tod == 40000 && b.inv[B_BRICK] == 63 && b.inv[B_LUMEN] == 2 && b.selected == 4,
          "state");
    CHECK(w2.spawn_x == w.spawn_x && w2.spawn_y == w.spawn_y && w2.spawn_z == w.spawn_z,
          "spire position recovered (%d %d)", w2.spawn_y, w.spawn_y);
    CHECK(world_sockets_lit(&w2) == 1, "lit socket kept");

    /* damage is detected and leaves the world alone */
    buf[n / 2] ^= 0x40;
    CHECK(save_decode(&b, buf, n) == -2, "corrupt file rejected");
    buf[n / 2] ^= 0x40;
    buf[5] = 9;
    CHECK(save_decode(&b, buf, n) == -1, "wrong version rejected");
    CHECK(memcmp(w.blocks, w2.blocks, (size_t)WORLD_VOL) == 0, "world unchanged after errors");

    /* through a file */
    buf[5] = 1;
    {
        struct game_state c;

        CHECK(save_file(&a, "test-save.wds") == 0, "save file");
        memset(&c, 0, sizeof(c));
        c.world = &w2;
        world_clear(&w2);
        CHECK(load_file(&c, "test-save.wds") == 0, "load file");
        CHECK(memcmp(w.blocks, w2.blocks, (size_t)WORLD_VOL) == 0, "file round trip");
        remove("test-save.wds");
    }
    free(buf);
    world_free(&w2);
}

static void test_sfx(void)
{
    short pcm[4000];
    int i, peak = 0, k;

    sfx_init(8000);
    for (k = 0; k < SFX_COUNT; k++) {
        peak = 0;
        sfx_play(k, 2);
        sfx_mix(pcm, 4000);
        for (i = 0; i < 4000; i++)
            if (abs(pcm[i]) > peak)
                peak = abs(pcm[i]);
        CHECK(peak > 1000, "effect %d audible (peak %d)", k, peak);
    }
    sfx_mix(pcm, 4000);
    for (i = 0, peak = 0; i < 4000; i++)
        if (abs(pcm[i]) > peak)
            peak = abs(pcm[i]);
    CHECK(peak == 0, "silence after the effects end (%d)", peak);
}

/* not a check: how long meshing and generation take on this host */
static void timing(void)
{
    struct mesh m;
    clock_t t0 = clock();
    int c, rounds = 0;
    double mesh_ms, gen_ms;

    world_generate(&w, 1234);
    gen_ms = (double)(clock() - t0) * 1000.0 / CLOCKS_PER_SEC;
    mesh_init(&m);
    t0 = clock();
    do {
        for (c = 0; c < NCHUNKS; c++)
            mesh_chunk(&w, c % WORLD_CX, c / WORLD_CX, 1, &m);
        rounds++;
    } while (clock() - t0 < CLOCKS_PER_SEC / 2);
    mesh_ms = (double)(clock() - t0) * 1000.0 / CLOCKS_PER_SEC / (rounds * NCHUNKS);
    mesh_free(&m);
    printf("TIMING worldgen_ms=%.1f mesh_ms_per_chunk=%.3f\n", gen_ms, mesh_ms);
}

int main(void)
{
    if (world_alloc(&w) != 0) {
        printf("out of memory\n");
        return 2;
    }
    test_endian();
    test_noise();
    test_worldgen();
    test_mesher();
    test_ray();
    test_player();
    test_save();
    test_sfx();
    timing();
    world_free(&w);
    printf("%s: %d checks, %d failed\n", failures ? "FAILED" : "PASSED", checks, failures);
    return failures ? 1 : 0;
}
