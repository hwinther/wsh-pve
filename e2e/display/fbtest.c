/* fbtest: the Linux fbdev side of the x86 display matrix (e2e/display/display_matrix.py), in the
 * initramfs of build-guests.sh, for the older drivers that drive the card without DRM: cirrusfb,
 * vga16fb (planar 16 colours), vesafb (the VBE mode the kernel's boot set, vga=) and uvesafb (VBE
 * through the v86d helper). Draws the same
 * 16 colour bars as kmstest and DISPTEST.COM on /dev/fb0 and waits for a line on stdin (the serial
 * console) after each picture so the harness can take a screendump and a VNC frame.
 *
 * Pictures: the mode the driver starts in, then 640x480x8, 800x600x16 and 1024x768x16 through
 * FBIOPUT_VSCREENINFO when they differ from it (a driver refuses, set=-errno, or keeps another mode,
 * set=kept). The console is put in graphics
 * mode (KD_GRAPHICS) first, so fbcon doesn't draw over the bars. 8 bpp and the planar 4 bpp use
 * palette entries 0-15 set to the CGA colours (FBIOPUTCMAP); true colour packs the CGA colours by
 * the driver's bitfields. Output, one line each (decimal):
 *   DISPLAYTEST fb id=<fix.id> type=<fix.type> visual=<fix.visual> mem=<smem_len>
 *   DISPLAYTEST phase=fb<N> w=<W> h=<H> bpp=<bpp> pitch=<line_length> set=<0, -errno or kept> ready
 *   DISPLAYTEST fb=none <why>
 *
 * Build: gcc -static -Os -o fbtest fbtest.c (Debian's gcc and linux-libc-dev). Own code. */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/io.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <linux/fb.h>
#include <linux/kd.h>

static const uint8_t cga[16][3] = {
    { 0x00, 0x00, 0x00 }, { 0x00, 0x00, 0xaa }, { 0x00, 0xaa, 0x00 }, { 0x00, 0xaa, 0xaa },
    { 0xaa, 0x00, 0x00 }, { 0xaa, 0x00, 0xaa }, { 0xaa, 0x55, 0x00 }, { 0xaa, 0xaa, 0xaa },
    { 0x55, 0x55, 0x55 }, { 0x55, 0x55, 0xff }, { 0x55, 0xff, 0x55 }, { 0x55, 0xff, 0xff },
    { 0xff, 0x55, 0x55 }, { 0xff, 0x55, 0xff }, { 0xff, 0xff, 0x55 }, { 0xff, 0xff, 0xff },
};

static int fd;

static void wait_line(void)
{
    char buf[64];
    fflush(stdout);
    if (!fgets(buf, sizeof buf, stdin))
        sleep(5);
}

static void palette(void)
{
    uint16_t r[16], g[16], b[16];
    for (int i = 0; i < 16; i++) {
        r[i] = cga[i][0] * 0x101;
        g[i] = cga[i][1] * 0x101;
        b[i] = cga[i][2] * 0x101;
    }
    struct fb_cmap cmap = { .start = 0, .len = 16, .red = r, .green = g, .blue = b };
    ioctl(fd, FBIOPUTCMAP, &cmap);
}

static uint32_t pack(const struct fb_var_screeninfo *v, int i)
{
    return ((uint32_t)(cga[i][0] >> (8 - v->red.length)) << v->red.offset)
         | ((uint32_t)(cga[i][1] >> (8 - v->green.length)) << v->green.offset)
         | ((uint32_t)(cga[i][2] >> (8 - v->blue.length)) << v->blue.offset);
}

/* VGA planar (vga16fb): write mode 0, all bits, each plane through the sequencer's map mask */
static void planar(uint8_t *p, const struct fb_fix_screeninfo *f, const struct fb_var_screeninfo *v)
{
    if (iopl(3)) {
        printf("DISPLAYTEST note: iopl: %s\n", strerror(errno));
        return;
    }
    outb(5, 0x3ce); outb(0x00, 0x3cf);   /* mode: write mode 0 */
    outb(3, 0x3ce); outb(0x00, 0x3cf);   /* no rotate, replace */
    outb(1, 0x3ce); outb(0x00, 0x3cf);   /* no set/reset */
    outb(8, 0x3ce); outb(0xff, 0x3cf);   /* bit mask: all */
    int bytes = v->xres / 8, bw = bytes / 16;
    for (int plane = 0; plane < 4; plane++) {
        outb(2, 0x3c4); outb(1 << plane, 0x3c5);
        for (int y = 0; y < (int)v->yres; y++) {
            volatile uint8_t *row = p + (size_t)y * f->line_length;
            for (int x = 0; x < bytes; x++) {
                int bar = x / bw > 15 ? 15 : x / bw;
                row[x] = (bar >> plane) & 1 ? 0xff : 0x00;
            }
        }
    }
    outb(2, 0x3c4); outb(0x0f, 0x3c5);
}

static void draw(int phase, int set)
{
    struct fb_fix_screeninfo f;
    struct fb_var_screeninfo v;
    ioctl(fd, FBIOGET_FSCREENINFO, &f);
    ioctl(fd, FBIOGET_VSCREENINFO, &v);
    uint8_t *p = mmap(0, f.smem_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) {
        printf("DISPLAYTEST note: mmap: %s\n", strerror(errno));
    } else if (f.type == FB_TYPE_VGA_PLANES) {
        palette();
        planar(p, &f, &v);
    } else {
        int bw = v.xres / 16, bpp = v.bits_per_pixel;
        if (f.visual == FB_VISUAL_PSEUDOCOLOR)
            palette();
        for (int y = 0; y < (int)v.yres && (size_t)(y + 1) * f.line_length <= f.smem_len; y++) {
            uint8_t *row = p + (size_t)y * f.line_length;
            for (int x = 0; x < (int)v.xres; x++) {
                int bar = x / bw > 15 ? 15 : x / bw;
                uint32_t c = f.visual == FB_VISUAL_PSEUDOCOLOR ? (uint32_t)bar : pack(&v, bar);
                if (bpp == 8)
                    row[x] = c;
                else if (bpp == 16 || bpp == 15)
                    ((uint16_t *)row)[x] = c;
                else if (bpp == 24)
                    memcpy(row + x * 3, &c, 3);
                else
                    ((uint32_t *)row)[x] = c;
            }
        }
    }
    if (p != MAP_FAILED)
        munmap(p, f.smem_len);
    printf("DISPLAYTEST phase=fb%d w=%u h=%u bpp=%u pitch=%u set=%d ready\n", phase, v.xres, v.yres,
           f.type == FB_TYPE_VGA_PLANES ? 4 : v.bits_per_pixel, f.line_length, set);
    wait_line();
}

int main(void)
{
    fd = open("/dev/fb0", O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        printf("DISPLAYTEST fb=none open /dev/fb0: %s\n", strerror(errno));
        return 1;
    }
    int tty = open("/dev/tty0", O_RDWR | O_CLOEXEC);
    if (tty >= 0)
        ioctl(tty, KDSETMODE, KD_GRAPHICS);
    struct fb_fix_screeninfo f;
    struct fb_var_screeninfo v0;
    ioctl(fd, FBIOGET_FSCREENINFO, &f);
    ioctl(fd, FBIOGET_VSCREENINFO, &v0);
    printf("DISPLAYTEST fb id=%.16s type=%u visual=%u mem=%u\n", f.id, f.type, f.visual, f.smem_len);

    int phase = 0;
    draw(phase++, 0);
    /* vesafb keeps the mode the boot set (it refuses others); the rest program the card */
    {
        static const int want[][3] = { { 640, 480, 8 }, { 800, 600, 16 }, { 1024, 768, 16 } };
        for (unsigned i = 0; i < sizeof want / sizeof want[0]; i++) {
            if ((int)v0.xres == want[i][0] && (int)v0.yres == want[i][1] && (int)v0.bits_per_pixel == want[i][2])
                continue;
            struct fb_var_screeninfo v = v0;
            char err[16];
            v.xres = v.xres_virtual = want[i][0];
            v.yres = v.yres_virtual = want[i][1];
            v.bits_per_pixel = want[i][2];
            v.xoffset = v.yoffset = 0;
            v.activate = FB_ACTIVATE_NOW | FB_ACTIVATE_FORCE;
            int set = ioctl(fd, FBIOPUT_VSCREENINFO, &v) ? -errno : 0;
            /* a driver may keep the mode it has (vesafb) or pick another: not the one asked for */
            if (set == 0 && (ioctl(fd, FBIOGET_VSCREENINFO, &v) || (int)v.xres != want[i][0] ||
                             (int)v.yres != want[i][1] || (int)v.bits_per_pixel != want[i][2]))
                set = 1;
            if (set) {
                printf("DISPLAYTEST phase=fb%d w=%d h=%d bpp=%d pitch=0 set=%s ready\n", phase++, want[i][0],
                       want[i][1], want[i][2], set == 1 ? "kept" : (snprintf(err, sizeof err, "%d", set), err));
                wait_line();
                continue;
            }
            draw(phase++, 0);
        }
    }
    if (tty >= 0)
        ioctl(tty, KDSETMODE, KD_TEXT);
    printf("DISPLAYTEST fb done\n");
    return 0;
}
