/* kmstest: the Linux side of the x86 display matrix (e2e/display/display_matrix.py), in the
 * initramfs of build-guests.sh. Sets display modes through DRM/KMS on /dev/dri/card0 (plain
 * ioctls, no libdrm), each a 32-bit dumb buffer with the same 16 colour bars as DISPTEST.COM
 * (width / 16 pixels each, the CGA colours, the full height), and waits for a line on stdin (the
 * serial console) after each so the harness can take a screendump and a VNC frame.
 *
 * Modes: the connector's preferred one, then 640x480 and 1024x768 when the connector lists them
 * and they differ from it, so the picture changes size at least once (a VNC client must follow).
 * Output, one line each (decimal):
 *   DISPLAYTEST kms driver=<name> connector=<type>-<id> modes=<WxH,...>
 *   DISPLAYTEST phase=kms<N> w=<W> h=<H> refresh=<Hz> set=<0 or -errno> dirty=<0 or -errno> ready
 *   DISPLAYTEST kms=none <why>
 *
 * `kmstest heads N`: several monitors at once, as a desktop spans them: the first N connectors
 * (guest-init.sh forces them on first: QXL reports only head 0 connected until a SPICE client asks
 * for more) each on its own CRTC with its own 1024x768 dumb buffer showing the 16 bars (QXL lays the
 * heads' buffers out side by side in its one primary surface, N x 1024 wide):
 *   DISPLAYTEST heads connectors=<type>-<id>:<status>:<has 1024x768>,...
 *   DISPLAYTEST phase=heads<N> w=<N*1024> h=768 heads=<N> set=<0 or -errno> dirty=<0 or -errno> ready
 *
 * Build: gcc -static -Os -o kmstest kmstest.c (Debian's gcc and linux-libc-dev). Own code. */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <drm/drm.h>
#include <drm/drm_mode.h>

static const uint32_t cga[16] = {
    0x000000, 0x0000aa, 0x00aa00, 0x00aaaa, 0xaa0000, 0xaa00aa, 0xaa5500, 0xaaaaaa,
    0x555555, 0x5555ff, 0x55ff55, 0x55ffff, 0xff5555, 0xff55ff, 0xffff55, 0xffffff,
};

static int fd;

static int io(unsigned long req, void *arg)
{
    for (;;) {
        if (ioctl(fd, req, arg) == 0)
            return 0;
        if (errno != EINTR && errno != EAGAIN)
            return -errno;
    }
}

static void wait_line(void)
{
    char buf[64];
    fflush(stdout);
    if (!fgets(buf, sizeof buf, stdin))
        sleep(5);
}

static void *u64ptr(uint64_t v) { return (void *)(uintptr_t)v; }
static uint64_t ptru64(void *p) { return (uint64_t)(uintptr_t)p; }

static int find_mode(struct drm_mode_modeinfo *modes, int n, int w, int h)
{
    for (int i = 0; i < n; i++)
        if (modes[i].hdisplay == w && modes[i].vdisplay == h)
            return i;
    return -1;
}

static void show(struct drm_mode_modeinfo *m, uint32_t crtc, uint32_t conn, int phase)
{
    struct drm_mode_create_dumb cd = { .width = m->hdisplay, .height = m->vdisplay, .bpp = 32 };
    int set = -1, dirty = -1, r;
    uint32_t fb = 0;

    r = io(DRM_IOCTL_MODE_CREATE_DUMB, &cd);
    if (r == 0) {
        struct drm_mode_map_dumb md = { .handle = cd.handle };
        r = io(DRM_IOCTL_MODE_MAP_DUMB, &md);
        uint8_t *p = r ? MAP_FAILED : mmap(0, cd.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, md.offset);
        if (p != MAP_FAILED) {
            int bw = m->hdisplay / 16;
            for (int y = 0; y < m->vdisplay; y++) {
                uint32_t *row = (uint32_t *)(p + (size_t)y * cd.pitch);
                for (int x = 0; x < m->hdisplay; x++) {
                    int b = x / bw;
                    row[x] = cga[b > 15 ? 15 : b];
                }
            }
            munmap(p, cd.size);
        }
        struct drm_mode_fb_cmd f = { .width = m->hdisplay, .height = m->vdisplay, .pitch = cd.pitch,
                                     .bpp = 32, .depth = 24, .handle = cd.handle };
        r = io(DRM_IOCTL_MODE_ADDFB, &f);
        fb = f.fb_id;
    }
    if (r == 0) {
        struct drm_mode_crtc c = { .crtc_id = crtc, .fb_id = fb, .set_connectors_ptr = ptru64(&conn),
                                   .count_connectors = 1, .mode = *m, .mode_valid = 1 };
        set = io(DRM_IOCTL_MODE_SETCRTC, &c);
        /* virtio-gpu, qxl and vmwgfx copy a dumb buffer to the host on a flush: the whole buffer */
        struct drm_mode_fb_dirty_cmd d = { .fb_id = fb };
        dirty = io(DRM_IOCTL_MODE_DIRTYFB, &d);
    } else {
        set = r;
    }
    printf("DISPLAYTEST phase=kms%d w=%d h=%d refresh=%u set=%d dirty=%d ready\n", phase, m->hdisplay,
           m->vdisplay, m->vrefresh, set, dirty);
    wait_line();
}

/* `kmstest heads N` (see the top) */
static int heads(struct drm_mode_card_res *res, uint32_t *crtcs, uint32_t *conns, int n)
{
    const int W = 1024, H = 768;
    struct drm_mode_modeinfo mode[8];
    uint32_t ids[8];
    int got = 0;
    printf("DISPLAYTEST heads connectors=");
    for (uint32_t i = 0; i < res->count_connectors && got < n && got < 8; i++) {
        struct drm_mode_get_connector c = { .connector_id = conns[i] };
        if (io(DRM_IOCTL_MODE_GETCONNECTOR, &c))
            continue;
        struct drm_mode_modeinfo *modes = calloc(c.count_modes + 1, sizeof *modes);
        uint32_t *e = calloc(c.count_encoders + 1, 4), *props = calloc(c.count_props + 1, 4);
        uint64_t *vals = calloc(c.count_props + 1, 8);
        c.modes_ptr = ptru64(modes);
        c.encoders_ptr = ptru64(e);
        c.props_ptr = ptru64(props);
        c.prop_values_ptr = ptru64(vals);
        if (io(DRM_IOCTL_MODE_GETCONNECTOR, &c))
            continue;
        int m = find_mode(modes, c.count_modes, W, H);
        printf("%s%u-%u:%u:%d", i ? "," : "", c.connector_type, c.connector_type_id, c.connection, m >= 0);
        if (m >= 0) {
            mode[got] = modes[m];
            ids[got++] = c.connector_id;
        }
    }
    printf("\n");
    if (got < n || (uint32_t)n > res->count_crtcs) {
        printf("DISPLAYTEST phase=heads%d w=%d h=%d heads=%d set=%d dirty=-1 ready\n", n, n * W, H, got, -ENODEV);
        wait_line();
        return 1;
    }
    int set = 0, dirty = -1;
    uint32_t fb[8] = { 0 };
    for (int i = 0; i < n && set == 0; i++) {
        struct drm_mode_create_dumb cd = { .width = W, .height = H, .bpp = 32 };
        set = io(DRM_IOCTL_MODE_CREATE_DUMB, &cd);
        if (set)
            break;
        struct drm_mode_map_dumb md = { .handle = cd.handle };
        set = io(DRM_IOCTL_MODE_MAP_DUMB, &md);
        uint8_t *p = set ? MAP_FAILED : mmap(0, cd.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, md.offset);
        if (p != MAP_FAILED) {
            for (int y = 0; y < H; y++) {
                uint32_t *row = (uint32_t *)(p + (size_t)y * cd.pitch);
                for (int x = 0; x < W; x++)
                    row[x] = cga[x / (W / 16)];
            }
            munmap(p, cd.size);
        }
        struct drm_mode_fb_cmd f = { .width = W, .height = H, .pitch = cd.pitch, .bpp = 32, .depth = 24,
                                     .handle = cd.handle };
        if (set == 0)
            set = io(DRM_IOCTL_MODE_ADDFB, &f);
        fb[i] = f.fb_id;
        if (set == 0) {
            struct drm_mode_crtc c = { .crtc_id = crtcs[i], .fb_id = fb[i], .set_connectors_ptr = ptru64(&ids[i]),
                                       .count_connectors = 1, .mode = mode[i], .mode_valid = 1 };
            set = io(DRM_IOCTL_MODE_SETCRTC, &c);
        }
    }
    for (int i = 0; i < n && set == 0; i++) {
        struct drm_mode_fb_dirty_cmd d = { .fb_id = fb[i] };
        dirty = io(DRM_IOCTL_MODE_DIRTYFB, &d);
    }
    printf("DISPLAYTEST phase=heads%d w=%d h=%d heads=%d set=%d dirty=%d ready\n", n, n * W, H, got, set, dirty);
    wait_line();
    return set != 0;
}

int main(int argc, char **argv)
{
    fd = open("/dev/dri/card0", O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        printf("DISPLAYTEST kms=none open /dev/dri/card0: %s\n", strerror(errno));
        return 1;
    }
    char name[64] = { 0 };
    struct drm_version v = { .name_len = sizeof name - 1, .name = name };
    io(DRM_IOCTL_VERSION, &v);
    io(DRM_IOCTL_SET_MASTER, 0);

    struct drm_mode_card_res res = { 0 };
    if (io(DRM_IOCTL_MODE_GETRESOURCES, &res) || !res.count_crtcs || !res.count_connectors) {
        printf("DISPLAYTEST kms=none driver=%s: no CRTC or connector\n", name);
        return 1;
    }
    uint32_t *crtcs = calloc(res.count_crtcs, 4), *conns = calloc(res.count_connectors, 4);
    uint32_t *encs = calloc(res.count_encoders + 1, 4), *fbs = calloc(res.count_fbs + 1, 4);
    res.crtc_id_ptr = ptru64(crtcs);
    res.connector_id_ptr = ptru64(conns);
    res.encoder_id_ptr = ptru64(encs);
    res.fb_id_ptr = ptru64(fbs);
    io(DRM_IOCTL_MODE_GETRESOURCES, &res);
    if (argc > 2 && strcmp(argv[1], "heads") == 0)
        return heads(&res, crtcs, conns, atoi(argv[2]));

    struct drm_mode_get_connector c = { 0 };
    struct drm_mode_modeinfo *modes = NULL;
    int found = 0;
    for (uint32_t i = 0; i < res.count_connectors && !found; i++) {
        memset(&c, 0, sizeof c);
        c.connector_id = conns[i];
        if (io(DRM_IOCTL_MODE_GETCONNECTOR, &c))
            continue;
        modes = calloc(c.count_modes + 1, sizeof *modes);
        uint32_t *e = calloc(c.count_encoders + 1, 4), *props = calloc(c.count_props + 1, 4);
        uint64_t *vals = calloc(c.count_props + 1, 8);
        c.modes_ptr = ptru64(modes);
        c.encoders_ptr = ptru64(e);
        c.props_ptr = ptru64(props);
        c.prop_values_ptr = ptru64(vals);
        if (io(DRM_IOCTL_MODE_GETCONNECTOR, &c) == 0 && c.connection == 1 && c.count_modes > 0)
            found = 1;
    }
    if (!found) {
        printf("DISPLAYTEST kms=none driver=%s: no connected connector with modes\n", name);
        return 1;
    }
    /* the CRTC: the connector's encoder's, else the first the encoder can drive, else the first */
    uint32_t crtc = crtcs[0];
    if (c.encoder_id) {
        struct drm_mode_get_encoder en = { .encoder_id = c.encoder_id };
        if (io(DRM_IOCTL_MODE_GETENCODER, &en) == 0) {
            if (en.crtc_id)
                crtc = en.crtc_id;
            else
                for (uint32_t i = 0; i < res.count_crtcs; i++)
                    if (en.possible_crtcs & (1u << i)) {
                        crtc = crtcs[i];
                        break;
                    }
        }
    }

    printf("DISPLAYTEST kms driver=%s connector=%u-%u modes=", name, c.connector_type, c.connector_type_id);
    for (uint32_t i = 0; i < c.count_modes && i < 40; i++)
        printf("%s%dx%d", i ? "," : "", modes[i].hdisplay, modes[i].vdisplay);
    printf("\n");

    int pref = 0;
    for (uint32_t i = 0; i < c.count_modes; i++)
        if (modes[i].type & DRM_MODE_TYPE_PREFERRED) {
            pref = i;
            break;
        }
    int pick[3] = { pref, find_mode(modes, c.count_modes, 640, 480), find_mode(modes, c.count_modes, 1024, 768) };
    int phase = 0;
    for (int i = 0; i < 3; i++) {
        if (pick[i] < 0)
            continue;
        if (i > 0 && modes[pick[i]].hdisplay == modes[pref].hdisplay && modes[pick[i]].vdisplay == modes[pref].vdisplay)
            continue;
        show(&modes[pick[i]], crtc, c.connector_id, phase++);
    }
    printf("DISPLAYTEST kms done\n");
    return 0;
}
