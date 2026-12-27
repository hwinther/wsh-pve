/*
 * The Linux sound backend of the 3dfx programs (wshspace, wshdemo): OSS /dev/dsp (snd-pcm-oss on
 * ALSA), 16-bit stereo, opened non-blocking, polled from the main loop, with plain ioctl()s so the
 * program needs nothing newer than glibc 2.0 and no other library; silent without the device.
 * Included by the program's plat_linux.c (after <fcntl.h>, <sys/ioctl.h>, <unistd.h>), which defines
 * SND_MIX(pcm, frames, rate) to its mixer first. Copyright 2026 WsHosting ENK, GPL-3.
 *
 * Also for other Linux machines (wshdemo on wisp, e2e/3dfx/demo/plat_wisp.c), which include
 * <linux/soundcard.h> first: its ioctl numbers are the machine's own (sparc encodes the direction
 * differently), the numbers below are x86's. On a big-endian machine (sparc) the mixer's samples
 * are swapped to little-endian: without the OSS emulation's conversion plugins (wisp has none)
 * SETFMT takes AFMT_S16_BE even where the device then plays little-endian (AC97 on sun4u), and
 * GETFMTS lists every format; both AC97 and the SS-5's CS4231 play AFMT_S16_LE. With
 * SND_OSS_MIXER defined, the PCM and master volume go to 100 first, as wisp's soundtest and fbDOOM
 * set them (on wisp nothing else sets the mixer).
 */
#ifndef WSH_SND_OSS_H
#define WSH_SND_OSS_H

#ifndef SNDCTL_DSP_SPEED
#define SNDCTL_DSP_SPEED       0xc0045002UL
#define SNDCTL_DSP_SETFMT      0xc0045005UL
#define SNDCTL_DSP_CHANNELS    0xc0045006UL
#define SNDCTL_DSP_SETFRAGMENT 0xc004500aUL
#define SNDCTL_DSP_GETOSPACE   0x8010500cUL
#define SNDCTL_DSP_SETTRIGGER  0x40045010UL
#endif
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__
#define SND_OSS_BE 1
#endif

static int dsp_fd = -1, dsp_rate = 22050;
static int dsp_want = 22050; /* the rate to ask for */
static int dsp_flags = O_WRONLY | O_NONBLOCK;
static int dsp_frags = 4, dsp_frag_shift = 12; /* 4 fragments of 4096 bytes, 46 ms each at 22050 Hz */
static uint32_t dsp_last_us;
static int16_t dsp_buf[1024 * 2];
#define DSP_LEAD 2048 /* frames kept queued: two fragments, 93 ms */
/* The card waits (SETTRIGGER) until the lead is queued. ALSA starts it at the first fragment otherwise,
 * and stops it again (an underrun) when the second one, from the next poll, is late for a card that
 * reads ahead: on QEMU's SS-5 that lost 44 ms of sound a time, in half of the runs. */
static int dsp_held;

void plat_audio_init(int enable)
{
	if (!enable || dsp_fd >= 0)
		return;
	dsp_fd = open("/dev/dsp", dsp_flags);
	if (dsp_fd < 0)
		return;
	int frag = (dsp_frags << 16) | dsp_frag_shift;
	int fmt = 0x10;            /* AFMT_S16_LE */
	int ch = 2;
	int rate = dsp_want;
#ifdef SND_OSS_MIXER
	int mixer = open("/dev/mixer", O_RDWR), level = 0x6464;
	if (mixer >= 0) {
		ioctl(mixer, SOUND_MIXER_WRITE_PCM, &level);
		level = 0x6464;
		ioctl(mixer, SOUND_MIXER_WRITE_VOLUME, &level);
		close(mixer);
	}
#endif
	ioctl(dsp_fd, SNDCTL_DSP_SETFRAGMENT, &frag);
	if (ioctl(dsp_fd, SNDCTL_DSP_SETFMT, &fmt) < 0 || fmt != 0x10 ||
	    ioctl(dsp_fd, SNDCTL_DSP_CHANNELS, &ch) < 0 || ch != 2 ||
	    ioctl(dsp_fd, SNDCTL_DSP_SPEED, &rate) < 0) {
		close(dsp_fd);
		dsp_fd = -1;
		return;
	}
	dsp_rate = rate;
	dsp_last_us = plat_us() - 50000U;
	/* polled only: a blocking writer (wshdemo's -player) fills the buffer at once itself */
	int trigger = 0;
	dsp_held = (dsp_flags & O_NONBLOCK) && ioctl(dsp_fd, SNDCTL_DSP_SETTRIGGER, &trigger) == 0;
}

void plat_audio_tick(void)
{
	if (dsp_fd < 0)
		return;
	uint32_t now = plat_us();
	uint32_t dt_us = now - dsp_last_us;
	if (dt_us > 100000U)
		dt_us = 100000U;
	int frames = (int)((double)dt_us * (double)dsp_rate * 1e-6);
	/* With the device's fill level: whole fragments, until DSP_LEAD frames and what a poll as late as
	 * this one takes are queued, and no more than fits (frames mixed and then not written would be
	 * lost). ALSA gives the card whole fragments only: the start of one counts as queued, but the card
	 * plays silence in its place when it gets there first. QEMU's AC97 reads 23 ms ahead, so with
	 * 2048 frames queued and half of them such a start, a poll 20 ms late left a gap of 4-10 ms. */
	struct { int fragments, fragstotal, fragsize, bytes; } space;
	if (ioctl(dsp_fd, SNDCTL_DSP_GETOSPACE, &space) == 0 && space.fragsize >= 4) {
		int queued = (space.fragstotal * space.fragsize - space.bytes) / 4, frag = space.fragsize / 4;
		int want = DSP_LEAD + frames - queued;
		dsp_last_us = now;
		frames = want > 0 ? (want + frag - 1) / frag * frag : 0;
		if (frames > space.bytes / 4 / frag * frag)
			frames = space.bytes / 4 / frag * frag;
	}
	if (frames < 128)
		return;
	/* 1024 frames at a time */
	while (frames > 0) {
		int n = frames > 1024 ? 1024 : frames;
		SND_MIX(dsp_buf, n, dsp_rate);
#ifdef SND_OSS_BE
		for (int i = 0; i < n * 2; i++)
			dsp_buf[i] = (int16_t)(((uint16_t)dsp_buf[i] << 8) | ((uint16_t)dsp_buf[i] >> 8));
#endif
		if (write(dsp_fd, dsp_buf, (size_t)n * 4) <= 0)
			break;
		dsp_last_us = now;
		frames -= n;
	}
	if (dsp_held) {
		int trigger = 2; /* PCM_ENABLE_OUTPUT */
		ioctl(dsp_fd, SNDCTL_DSP_SETTRIGGER, &trigger);
		dsp_held = 0;
	}
}

void plat_audio_close(void)
{
	if (dsp_fd >= 0) {
		close(dsp_fd);
		dsp_fd = -1;
	}
}

#endif
