/* SPDX-License-Identifier: GPL-3.0-only */
#include "glx-window.h"

static void rect(float left, float right, float z)
{
    glBegin(GL_TRIANGLE_STRIP);
    glVertex3f(left, -1, z);
    glVertex3f(right, -1, z);
    glVertex3f(left, 1, z);
    glVertex3f(right, 1, z);
    glEnd();
}

static int sample(int x, unsigned char red, unsigned char green)
{
    unsigned char rgb[3] = { 0 };

    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(x, HEIGHT / 2, 1, 1, GL_RGB, GL_UNSIGNED_BYTE, rgb);
    printf("STENCIL_PIXEL %d %u %u %u\n", x, rgb[0], rgb[1], rgb[2]);
    return rgb[0] == red && rgb[1] == green && rgb[2] == 0;
}

int main(void)
{
    GLWindow win = open_window("FFB stencil", 4);
    GLint bits = 0;
    int left_ok, right_ok;
    GLenum error;

    glGetIntegerv(GL_STENCIL_BITS, &bits);
    printf("STENCIL_BITS=%d\n", bits);
    glClearStencil(0);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT);
    glEnable(GL_STENCIL_TEST);
    glEnable(GL_DEPTH_TEST);

    /* Tag the left half without writing colour or depth. */
    glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
    glDepthMask(GL_FALSE);
    glStencilFunc(GL_ALWAYS, 1, 0xf);
    glStencilOp(GL_KEEP, GL_KEEP, GL_REPLACE);
    rect(-1, 0, 0);

    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDepthMask(GL_TRUE);
    glStencilOp(GL_KEEP, GL_KEEP, GL_KEEP);
    glStencilFunc(GL_EQUAL, 1, 0xf);
    glColor3ub(255, 0, 0);
    rect(-1, 1, 0);

    /* Green can reach the other half. On the left the stencil and depth
     * tests each reject a separate draw. */
    glColor3ub(0, 255, 0);
    rect(-1, 1, 0.5);
    glStencilFunc(GL_NOTEQUAL, 1, 0xf);
    rect(-1, 1, -0.5);

    left_ok = sample(WIDTH / 4, 255, 0);
    right_ok = sample(3 * WIDTH / 4, 0, 255);
    error = glGetError();
    close_window(win);
    if (bits < 4 || !left_ok || !right_ok || error != GL_NO_ERROR) {
        fprintf(stderr, "Stencil check failed (GL error %#x)\n", error);
        return 1;
    }
    puts("STENCIL_PASS");
    return 0;
}
