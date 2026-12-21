/* SPDX-License-Identifier: GPL-3.0-only */
#include "glx-window.h"

#include <math.h>
#include <sys/time.h>
#include <unistd.h>

static void gear(int teeth, double radius, double hole)
{
    const double turn = 6.283185307179586;
    const float front = 0.24f, back = -0.24f;
    const double fraction[] = { 0.0, 0.22, 0.62, 0.84, 1.0 };
    int tooth, edge;

    glBegin(GL_QUADS);
    for (tooth = 0; tooth < teeth; tooth++) {
        for (edge = 0; edge < 4; edge++) {
            double a = turn * (tooth + fraction[edge]) / teeth;
            double b = turn * (tooth + fraction[edge + 1]) / teeth;
            double ra = (edge == 1 || edge == 2) ? radius : radius - 0.22;
            double rb = (edge == 0 || edge == 1) ? radius : radius - 0.22;
            double ca = cos(a), sa = sin(a), cb = cos(b), sb = sin(b);
            float ax = ra * ca, ay = ra * sa, bx = rb * cb, by = rb * sb;
            float iax = hole * ca, iay = hole * sa;
            float ibx = hole * cb, iby = hole * sb;

            glNormal3f(0, 0, 1);
            glVertex3f(iax, iay, front);
            glVertex3f(ax, ay, front);
            glVertex3f(bx, by, front);
            glVertex3f(ibx, iby, front);

            glNormal3f(0, 0, -1);
            glVertex3f(ibx, iby, back);
            glVertex3f(bx, by, back);
            glVertex3f(ax, ay, back);
            glVertex3f(iax, iay, back);

            glNormal3f(by - ay, ax - bx, 0);
            glVertex3f(ax, ay, front);
            glVertex3f(ax, ay, back);
            glVertex3f(bx, by, back);
            glVertex3f(bx, by, front);

            glNormal3f(iay - iby, ibx - iax, 0);
            glVertex3f(ibx, iby, front);
            glVertex3f(ibx, iby, back);
            glVertex3f(iax, iay, back);
            glVertex3f(iax, iay, front);
        }
    }
    glEnd();
}

static void frame(GLWindow win, GLuint meshes, double angle)
{
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    glPushMatrix();
    glRotatef(25, 1, 0, 0);
    glRotatef(-16, 0, 1, 0);

    glPushMatrix();
    glTranslatef(-1.55f, -0.6f, 0);
    glRotatef(angle, 0, 0, 1);
    glColor3f(0.9f, 0.14f, 0.08f);
    glCallList(meshes);
    glPopMatrix();

    glPushMatrix();
    glTranslatef(1.55f, -0.6f, 0);
    glRotatef(14 - angle * 20 / 14, 0, 0, 1);
    glColor3f(0.1f, 0.76f, 0.16f);
    glCallList(meshes + 1);
    glPopMatrix();

    glPushMatrix();
    glTranslatef(0.8f, 1.62f, 0);
    glRotatef(8 + angle * 20 / 12, 0, 0, 1);
    glColor3f(0.14f, 0.36f, 0.98f);
    glCallList(meshes + 2);
    glPopMatrix();

    glPopMatrix();
    glXSwapBuffers(win.display, win.window);
    glFinish();
}

int main(void)
{
    const GLfloat light[] = { -3, 4, 6, 0 };
    GLWindow win = open_window("FFB gears", 0);
    GLuint meshes = glGenLists(3);
    unsigned frames = 0;
    hrtime_t start;
    double seconds = 0;

    if (!meshes) {
        close_window(win);
        return 1;
    }
    glNewList(meshes, GL_COMPILE);
    gear(20, 1.98, 0.64);
    glEndList();
    glNewList(meshes + 1, GL_COMPILE);
    gear(14, 1.32, 0.43);
    glEndList();
    glNewList(meshes + 2, GL_COMPILE);
    gear(12, 1.15, 0.38);
    glEndList();
    glMatrixMode(GL_PROJECTION);
    glOrtho(-4.4, 4.4, -3.3, 3.3, -8, 8);
    glMatrixMode(GL_MODELVIEW);
    glLightfv(GL_LIGHT0, GL_POSITION, light);
    glEnable(GL_LIGHT0);
    glEnable(GL_LIGHTING);
    glEnable(GL_COLOR_MATERIAL);
    glEnable(GL_NORMALIZE);
    glEnable(GL_DEPTH_TEST);
    glShadeModel(GL_FLAT);

    start = gethrtime();
    do {
        frame(win, meshes, 52 * seconds);
        frames++;
        seconds = (gethrtime() - start) / 1e9;
    } while (seconds < 12);

    /* Leave a reproducible pose on screen for the host pixel check. */
    frame(win, meshes, 23);
    if (glGetError() != GL_NO_ERROR) {
        close_window(win);
        return 1;
    }
    printf("GEARS_FPS %.3f (%u frames in %.3f s)\n",
           frames / seconds, frames, seconds);
    fflush(stdout);
    sleep(30);
    glDeleteLists(meshes, 3);
    close_window(win);
    return 0;
}
