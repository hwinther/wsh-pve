/* SPDX-License-Identifier: GPL-3.0-only */
#include "demo.h"

/* Frequencies in tenths of a Hz, starting on D2. */
static int pitch(int note)
{
    static const int notes[] = {
        734, 778, 824, 873, 925, 980, 1038, 1100, 1165, 1235, 1308, 1386
    };
    return notes[note % 12] << (note / 12);
}

static int envelope(int age, int length)
{
    if (age < 64)
        return age * 4;
    return (length - age) * 256 / length;
}

/* One sixteenth. Pulse melody, narrow counterpoint, triangle and percussion.
 * Let the bass and lead ring over step boundaries. All voices restart at
 * zero gain so a change of pitch doesn't leave a click. */
void synth(short *pcm, unsigned int frame)
{
    enum { PERIOD = RATE * 10 };
    static const int roots[SCENES][6] = {
        {0, 0, 8, 10, 0, 0}, {0, 8, 3, 10, 5, 7},
        {8, 10, 0, 3, 8, 10}, {5, 0, 10, 3, 8, 7},
        {0, 3, 8, 10, 5, 7}, {8, 10, 0, 5, 0, 0}
    };
    static const int hook[][8] = {
        {7, 12, 0, 7, 15, 12, 7, 0}, {12, 0, 7, 12, 0, 19, 15, 7},
        {15, 12, 7, 0, 12, 7, 0, 7}, {7, 0, 12, 15, 19, 0, 12, 7}
    };
    static const int arp[8] = {0, 3, 7, 12, 15, 7, 12, 3};
    static unsigned int noise = 17;
    int scene = frame / SCENE, bar = frame % SCENE / BAR;
    int step = frame % BAR / STEP, root = roots[scene][bar];
    int major = root == 3 || root == 8 || root == 10;
    int note = hook[(scene + bar) % 4][step / 2];
    int high = arp[(step + 2 * bar) % 8];
    int pulse = pitch(24 + root + note + (major && note == 15));
    int bell = pitch(24 + root + high + (major && high % 12 == 3));
    int bass = pitch(root + (step / 4 == 3 ? 7 : 0));
    int kick = step == 0 || step == 8 || (scene == 4 && step == 11);
    int snare = step == 4 || step == 12;
    int lead = note && scene != 0 && !(scene == 5 && bar >= 4);
    int chime = scene != 3 || step % 2 == 0;
    int i, drum_phase = 0, a0 = step % 2 * STEP, b0 = step % 4 * STEP;
    /* Phase accumulators: the same values as (n * pitch) % PERIOD for
     * sample n, without a multiply and a remainder per sample. */
    int phase = b0 * bass % PERIOD, pulse_phase = a0 * pulse % PERIOD;
    int bell_phase = 0;

    for (i = 0; i < STEP; i++) {
        int a = i + a0, b = i + b0;
        int triangle = (phase < PERIOD / 2 ? phase : PERIOD - phase) - PERIOD / 4;
        int mix = triangle * envelope(b, 4 * STEP) / 1600;
        int drum;

        if (lead)
            mix += (pulse_phase < PERIOD / 6 + a * 12 ? 16 : -16) * envelope(a, 2 * STEP);
        if (chime)
            mix += (bell_phase < PERIOD / 5 ? 12 : -3) * envelope(i, STEP);
        if ((phase += bass) >= PERIOD)
            phase -= PERIOD;
        if ((pulse_phase += pulse) >= PERIOD)
            pulse_phase -= PERIOD;
        if ((bell_phase += bell) >= PERIOD)
            bell_phase -= PERIOD;

        noise ^= noise << 13;
        noise ^= noise >> 17;
        noise ^= noise << 5;
        drum = (int)(noise & 8191) - 4096;
        if (kick) {
            drum_phase = (drum_phase + 480 + 2400 * 160 / (160 + i)) % PERIOD;
            drum = (drum_phase < PERIOD / 2 ? 5600 : -5600);
        } else if (!snare) {
            drum = (step % 2 || i >= 480) ? 0 : drum * (480 - i) / 720;
        }
        if (scene != 5 && (scene != 0 || bar >= 2))
            mix += drum * envelope(i, STEP) / 256;
        if (frame + i >= LENGTH - BAR)
            mix = mix * (int)(LENGTH - frame - i) / BAR;
        pcm[i] = (short)mix;
    }
}
