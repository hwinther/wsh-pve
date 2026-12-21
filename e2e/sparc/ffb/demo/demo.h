/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef FFB_DEMO_H
#define FFB_DEMO_H

/* 120 BPM, four sixteenths per beat, six bars per scene. */
enum {
    RATE = 16000, STEP = RATE / 8, BAR = 16 * STEP,
    SCENE = 6 * BAR, SCENES = 6, LENGTH = SCENES * SCENE
};

void synth(short *pcm, unsigned int frame);
int init_scenes(void);
void resize(int width, int height);
void draw(unsigned int frame);

#endif
