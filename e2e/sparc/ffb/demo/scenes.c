/* SPDX-License-Identifier: GPL-3.0-only */
#include <math.h>
#include <string.h>
#include <GL/gl.h>
#include "demo.h"

#define TAU 6.283185307179586
#define MINT 0x57ffec
#define ICE  0xe7ffff
#define ROSE 0xff427c
#define GOLD 0xffcc65
#define INK  0x090c26

/* A 900-unit high stage, origin at centre. Extra sky at the sides on
 * widescreen displays. Positive Z comes towards the viewer. */
static float edge;
static GLuint knot;
static int detail, view_width, view_height;

static void color(unsigned int rgb)
{
    glColor3ub(rgb >> 16, rgb >> 8, rgb);
}

static void band(float left, float right, float y, float top, int lo, int hi)
{
    glBegin(GL_TRIANGLE_STRIP);
    color(lo);
    glVertex2f(left, y);
    glVertex2f(right, y);
    color(hi);
    glVertex2f(left, top);
    glVertex2f(right, top);
    glEnd();
}

static void disc(float x, float y, float r, int rgb)
{
    int i, n = detail ? 32 : 64;
    color(rgb);
    glBegin(GL_TRIANGLE_FAN);
    glVertex2f(x, y);
    for (i = 0; i <= n; i++)
        glVertex2f(x + r * cos(i * TAU / n), y + r * sin(i * TAU / n));
    glEnd();
}

static void arc(float r, float start, float span, int rgb)
{
    int i, n = 1 + (int)(span * 20 / (1 + detail));
    color(rgb);
    glBegin(GL_LINE_STRIP);
    for (i = 0; i <= n; i++) {
        double a = start + span * i / n;
        glVertex2f(r * cos(a), r * sin(a));
    }
    glEnd();
}

static void smooth(int on)
{
    if (on) {
        glEnable(GL_BLEND);
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
        glEnable(GL_LINE_SMOOTH);
    } else {
        glDisable(GL_LINE_SMOOTH);
        glDisable(GL_BLEND);
    }
}

/* Pen paths on a 4 by 6 grid. Pairs give x,y and a space lifts the pen. */
static const char *const font[] = {
    "000516364540 0343", "00063645443303 3342413000", "461605011040",
    "00062644422000", "46060040 0333", "000646 0333", "4616050110404323",
    "0006 0343 4046", "0646 2620 0040", "0646411001", "0006 460340",
    "060040", "0006234640", "00064046", "011030414536160501",
    "00063645443303", "011030414536160501 2240", "00063645443303 2340",
    "46160504133342413000", "0646 2620", "060110304146", "062046",
    "0600234046", "0640 0046", "062346 2320", "06460040"
};
static const char *const digits[] = {
    "0006464000 0046", "1526 2620 1030", "064643030040", "06464000 0343",
    "060343 4640", "460603434000", "460600404303", "064640",
    "0006464000 0343", "430306464000"
};

static const char *glyph(int c)
{
    if (c >= 'A' && c <= 'Z')
        return font[c - 'A'];
    if (c >= '0' && c <= '9')
        return digits[c - '0'];
    if (c == '%')
        return "0046 06051516 30314140";
    return c == '/' ? "0046" : 0;
}

static void lettering(const char *s, float x, float y, float size, float wave, int rgb)
{
    int i;
    color(rgb);
    for (i = 0; s[i]; i++, x += 6 * size) {
        float bottom = y + wave * sin(x * 0.009);
        const char *p;
        if (x < -edge - 6 * size || x > edge || !(p = glyph(s[i])))
            continue;
        glBegin(GL_LINE_STRIP);
        while (*p) {
            if (*p == ' ') {
                glEnd();
                glBegin(GL_LINE_STRIP);
                p++;
            } else {
                float h = p[1] - '0';
                glVertex2f(x + (p[0] - '0' + h * 0.15f) * size, bottom + h * size);
                p += 2;
            }
        }
        glEnd();
    }
}

static void title(const char *s, float y, float size, int rgb)
{
    float x = (0.5f - 3 * (int)strlen(s)) * size;
    int i;
    smooth(1);
    for (i = 7; i > 0; i -= detail ? 4 : 2)
        lettering(s, x - i, y - 2 * i, size, 0, i > 4 ? ROSE : 0x724ada);
    for (i = -2; i <= 2; i++)
        lettering(s, x + i, y - i, size, 0, i ? rgb : ICE);
    smooth(0);
}

static void stars(double t)
{
    int i;
    glBegin(GL_LINES);
    for (i = 1; i < 145; i += 1 + detail) {
        float x = fmod(i * 1031 + (12 + i % 34) * t, 2 * edge) - edge;
        float y = (i * i * 7 + i * 19) % 887 - 443;
        int r = 1 + i % 3;
        color(i % 5 == 0 ? ICE : 0x717fc6);
        glVertex2f(x - r, y);
        glVertex2f(x + r, y);
        glVertex2f(x, y - r);
        glVertex2f(x, y + r);
    }
    glEnd();
}

static void sunrise(double t, float beat)
{
    int i;
    float y = 153 + 22 * sin(t * 0.8);
    band(-edge, edge, 350, 450, INK, INK);
    band(-edge, edge, -160, 350, 0xaf285a, INK);
    stars(t);
    /* Split the sun into progressively wider scan lines. */
    for (i = -9; i < 10; i++) {
        float w = sqrt(190 * 190 - i * i * 361);
        int c = 0xff3658 + (i + 9) * 0xa00;
        band(-w, w, y + 19 * i, y + 19 * i + 13 + i * 0.55, c, c + 0xa00);
    }
    band(-edge, edge, -450, -144, INK, 0x221153);
    glBegin(GL_LINES);
    color(0x8950da);
    for (i = -15; i <= 15; i++) {
        glVertex2f(i * 46, -144);
        glVertex2f(i * 228, -450);
    }
    for (i = 0; i < 14; i++) {
        float d = (i + fmod(2 * t, 1)) / 14;
        color(i == 11 ? MINT : 0x7759db);
        glVertex2f(-edge, -144 - 306 * d * d);
        glVertex2f(edge, -144 - 306 * d * d);
    }
    glEnd();
    band(-edge, edge, -141, -137 + 4 * beat, ROSE, GOLD);
    title("TIDAL LOCK", -89 + 9 * sin(2 * t), 19, MINT);
    smooth(1);
    lettering("S O L A R I S", -191, -246, 5, 0, ICE);
    smooth(0);
}

/* Sweep a tube round a (2,3) torus knot. The normal of the underlying
 * torus is perpendicular to the path, so it gives a continuous frame. */
static void tube(double u, double v)
{
    double c = cos(2 * u), s = sin(2 * u), a = cos(3 * u), b = sin(3 * u);
    double r = 190 + 86 * a, speed = sqrt(4 * r * r + 258 * 258);
    double along = 258 * sin(v) / speed, across = 2 * r * sin(v) / speed;
    double radial = a * cos(v) - b * across;
    double nx = c * radial + s * along, ny = s * radial - c * along;
    double nz = b * cos(v) + a * across;
    glNormal3d(nx, ny, nz);
    glVertex3d(r * c + 49 * nx, r * s + 49 * ny, 86 * b + 49 * nz);
}

int init_scenes(void)
{
    static const GLfloat key[] = {-1, 1, 1, 0}, rim[] = {1, -1, 0.3f, 0};
    static const GLfloat pink[] = {1, 0.13f, 0.35f, 1}, blue[] = {0.1f, 0.9f, 1, 1};
    static const GLfloat fog[] = {0.035f, 0.047f, 0.149f, 1};
    static const GLfloat shine[] = {1, 1, 1, 1};
    int i, j, k;

    glClearColor(fog[0], fog[1], fog[2], 1);
    glEnable(GL_LIGHT0);
    glEnable(GL_LIGHT1);
    glLightfv(GL_LIGHT0, GL_POSITION, key);
    glLightfv(GL_LIGHT0, GL_DIFFUSE, blue);
    glLightfv(GL_LIGHT1, GL_POSITION, rim);
    glLightfv(GL_LIGHT1, GL_DIFFUSE, pink);
    glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, shine);
    glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, 18);
    glFogi(GL_FOG_MODE, GL_LINEAR);
    glFogf(GL_FOG_START, 950);
    glFogf(GL_FOG_END, 1360);
    glFogfv(GL_FOG_COLOR, fog);
    /* The knot at three tessellations, for the detail levels. */
    knot = glGenLists(3);
    if (!knot)
        return 0;
    for (k = 0; k < 3; k++) {
        int around = 72 - 18 * k, across = 10 - 2 * k;
        glNewList(knot + k, GL_COMPILE);
        for (i = 0; i < around; i++) {
            glBegin(GL_QUAD_STRIP);
            for (j = 0; j <= across; j++) {
                tube(TAU * i / around, TAU * j / across);
                tube(TAU * (i + 1) / around, TAU * j / across);
            }
            glEnd();
        }
        glEndList();
    }
    return 1;
}

static void gyre(double t, float beat)
{
    int i;
    stars(t);
    smooth(1);
    for (i = 0; i < 3; i++) {
        double a = TAU * i / 3 + t;
        arc(360, a, 1.9, 0x358dc9);
        disc(360 * cos(a), 360 * sin(a), 7 + beat * 5, GOLD);
    }
    smooth(0);
    glEnable(GL_DEPTH_TEST);
    glEnable(GL_LIGHTING);
    glEnable(GL_FOG);
    glPushMatrix();
    glTranslatef(0, 0, -950 + 50 * beat);
    glRotatef(60 * sin(t), 1, 0, 0);
    glRotatef(t * 41, 0, 1, 0);
    glRotatef(t * 70, 0, 0, 1);
    glCallList(knot + (detail < 2 ? detail : 2));
    glPopMatrix();
    glDisable(GL_FOG);
    glDisable(GL_LIGHTING);
    glDisable(GL_DEPTH_TEST);
}

/* A second sky, drawn in wide strips across the circular stencil. */
static void portal(double t, float beat)
{
    int i;
    float x = 133 * sin(t * 0.53);
    stars(t);
    glEnable(GL_STENCIL_TEST);
    glStencilFunc(GL_ALWAYS, 1, 15);
    glStencilOp(GL_KEEP, GL_KEEP, GL_REPLACE);
    disc(0, 0, 307, INK);
    glStencilFunc(GL_EQUAL, 1, 15);
    glStencilOp(GL_KEEP, GL_KEEP, GL_KEEP);
    band(-340, 340, -30, 320, 0xff7757, 0x5320a0);
    disc(x, 75, 102, 0xffe490);
    disc(x + 61 * cos(t * 0.51), 96, 92, 0x391454);
    for (i = 0; i < 2; i++) {
        int j;
        glBegin(GL_TRIANGLE_STRIP);
        for (j = -16; j <= 16; j++) {
            double u = j + t * (i + 1);
            color(i ? 0x170f45 : 0x872650);
            glVertex2f(22 * j, -30);
            glVertex2f(22 * j, 19 - i * 21 + 15 * sin(u) + 22 * sin(u * 0.45));
        }
        glEnd();
    }
    band(-350, 350, -320, -30, 0x181753, 0xfa4176);
    for (i = 0; i < 31; i += 1 + detail) {
        float w = 15 + (1 + sin(0.9 * i + 4 * t)) * (50 - i);
        float y = -34 - 8 * i;
        float mid = x + 22 * cos(i + t * 2.7);
        band(mid - w, mid + w, y, y + 4, ROSE, GOLD);
    }
    glDisable(GL_STENCIL_TEST);
    smooth(1);
    arc(314, 0, TAU, ICE);
    for (i = 0; i < 12; i++) {
        arc(329 + 8 * beat, t * 0.44 + TAU * i / 12, 0.38, MINT);
        arc(360, -t + TAU * i / 12, 0.052, GOLD);
    }
    smooth(0);
}

static void aurora(double t, float beat)
{
    int i, j;
    stars(t);
    disc(174, 153, 84, ICE);
    disc(146, 183, 75, INK);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE);
    /* The thin bright edge of each curtain faces down. */
    for (j = 0; j < 3; j++) {
        glBegin(GL_TRIANGLE_STRIP);
        for (i = -40; i <= 40; i += 1 << (detail < 2 ? detail : 2)) {
            double u = i * 0.12 + t * (j + 1) * 0.7;
            float x = i * edge / 40;
            float y = -70 + 92 * sin(u) + 58 * cos(i * 0.32 - t + j);
            glColor4ub(j == 1 ? 255 : 24, j == 1 ? 40 : 205, 191, 155 + 56 * beat);
            glVertex2f(x, y);
            glColor4ub(27, 36, 255, 0);
            glVertex2f(x + 42 * sin(u), y + 215 + 61 * cos(i + t));
        }
        glEnd();
    }
    glDisable(GL_BLEND);
    smooth(1);
    for (j = 0; j < 15; j += 1 + detail) {
        color(j % 4 ? 0x5362ed : MINT);
        glBegin(GL_LINE_STRIP);
        for (i = -27; i <= 27; i++) {
            float x = edge * i / 27;
            double u = i * 0.24 + j * 0.17 + t;
            glVertex2f(x, -236 - j * 14 + 40 * sin(u) + 2 * i * cos(u * 1.7));
        }
        glEnd();
    }
    smooth(0);
}

static void current(double t, float beat)
{
    static const char msg[] = "RIDE THE TIDE   FROM SILICON TO SEA   HELLO SPARC";
    float size = 14, distance = 6 * size * strlen(msg) + 2 * edge;
    float x = edge - distance * t / 12;
    int i, j;
    smooth(1);
    for (i = 0; i < 24; i += 1 + detail) {
        double d = (i + fmod(4 * t, 1)) / 24;
        float r = 27 + d * d * 840;
        float cx = 188 * sin(t * 1.45 - d * 2);
        float cy = 109 * cos(t * 1.2 - d * 2);
        int stripe = i + 48 - (int)(4 * t);
        color(stripe % 4 == 0 ? ROSE : (stripe % 2 ? 0x5145c6 : 0x277da4));
        glBegin(GL_LINE_LOOP);
        for (j = 0; j < 6; j++) {
            double a = j * TAU / 6 + d * 1.7 + t * 0.57;
            glVertex2f(cx + r * cos(a), cy + r * sin(a));
        }
        glEnd();
    }
    for (j = -7; j <= 3; j += 1 + detail)
        lettering(msg, x + j, j * 2 - 31, size, 88 + 12 * beat,
                  j < -3 ? ROSE : (j < 0 ? GOLD : ICE));
    smooth(0);
}

static void night(double t)
{
    int i;
    stars(t);
    disc(0, 0, 252, 0x211455);
    disc(17, 17, 236, INK);
    smooth(1);
    for (i = 0; i < 4; i++) {
        glPushMatrix();
        glRotatef(26 + i * 4 + 8 * sin(t), 0, 0, 1);
        glScalef(1, 0.38, 1);
        arc(400 + 15 * i, t + i * 0.2, 5.4, i ? 0x5673ce : MINT);
        disc(400 * cos(t), 400 * sin(t), 9, GOLD);
        glPopMatrix();
    }
    smooth(0);
    title("GOOD NIGHT", -38, 15, GOLD);
    smooth(1);
    lettering("T I D A L   L O C K", -285, -333, 5, 0, MINT);
    smooth(0);
}

/* Lower levels skip stars, rings, strips and outline passes and use the
 * coarser knots. The scenes keep their elements, colours and motion. */
void set_detail(int level)
{
    detail = level < 0 ? 0 : (level < DETAIL_LEVELS ? level : DETAIL_LEVELS - 1);
}

/* A line of text at the top left, over a dark bar: row 0 at the top. */
void draw_stats(const char *text, int row)
{
    float size = 4, x = -edge + 12, y = 410 - 36 * row;
    band(x - 6, x + (6 * strlen(text) + 1) * size, y - 6, y + 30, INK, INK);
    lettering(text, x, y, size, 0, MINT);
}

void resize(int width, int height)
{
    view_width = width;
    view_height = height;
    edge = 450.0f * width / height;
    glViewport(0, 0, width, height);
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glOrtho(-edge, edge, -450, 450, -1, 2000);
    glMatrixMode(GL_MODELVIEW);
}

/* Clear in strips. Each is one fill on the card, and the CPU can take
 * the audio interrupt between them; a whole-window fill keeps it from
 * doing so for as long as the fill takes in an emulator. */
#ifndef CLEAR_STRIPS
#define CLEAR_STRIPS 8
#endif

static void clear(GLbitfield mask)
{
    int i;
    glEnable(GL_SCISSOR_TEST);
    for (i = 0; i < CLEAR_STRIPS; i++) {
        int bottom = view_height * i / CLEAR_STRIPS;
        glScissor(0, bottom, view_width,
                  view_height * (i + 1) / CLEAR_STRIPS - bottom);
        glClear(mask);
    }
    glDisable(GL_SCISSOR_TEST);
}

void draw(unsigned int frame)
{
    int scene = frame / SCENE;
    double t = (double)(frame % SCENE) / RATE;
    float beat = 1 - fmod(2 * t, 1);
    GLbitfield buffers = GL_COLOR_BUFFER_BIT;
    if (scene == 1)
        buffers |= GL_DEPTH_BUFFER_BIT;
    if (scene == 2)
        buffers |= GL_STENCIL_BUFFER_BIT;
    /* The sky and grid already cover the whole sunrise frame. */
    if (scene != 0)
        clear(buffers);
    switch (scene) {
    case 0: sunrise(t, beat); break;
    case 1: gyre(t, beat); break;
    case 2: portal(t, beat); break;
    case 3: aurora(t, beat); break;
    case 4: current(t, beat); break;
    case 5: night(t); break;
    }
}
