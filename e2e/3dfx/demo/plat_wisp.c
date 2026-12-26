/*
 * wshdemo's wisp front end: the software renderer (e2e/3dfx/soft) on Linux's plain framebuffer,
 * for wisp's framebuffer tier (e2e/wisp, kernel-fb) on the pc, the SS-5 (cg3, tcx), sun4u and virt.
 * Built static against the kernel's nolibc, as wisp's PID 1 is (build-wisp.sh), and started by PID 1
 * from a squashfs data disk with wisp_run= (e2e/wisp/wshdemo.py).
 *
 * The frame is drawn at a small size (-res, 320x240 by default) and shown on /dev/fb0 at the
 * largest integer scale that fits, centred (soft/fbdev.c). Keys come from the machine's keyboard
 * (evdev, /dev/input/event*) and from the serial console (standard input, without echo or line
 * buffering while the demo runs); the music goes to OSS /dev/dsp (e2e/3dfx/audio/snd_oss.h) in the
 * machine's byte order. Output lines go to standard output, the serial console.
 *
 * Front-end options, taken out before the core sees the rest:
 *   @FILE       more arguments from FILE (OpenBIOS keeps the kernel command line short)
 *   -scale N    show the frame at N times at most (default: the largest that fits)
 *   -point      point sampling everywhere (cheaper than bilinear)
 *   -headless   no framebuffer: draw, check and benchmark without showing anything
 *   -player     the music in a process of its own (below), for a machine that takes longer to draw a
 *               frame than /dev/dsp's buffer lasts
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * GPL-3.
 */
#ifdef __sparc__
/* nolibc's _start out of the way, see below */
#define _start wisp_nolibc_start
#endif
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
/* nolibc uses 64-bit time_t on 32-bit targets: the evdev wire layout to match (as e2e/wisp/init.c) */
#if defined(NOLIBC) && __SIZEOF_LONG__ == 4
#define __USE_TIME_BITS64
#endif
#include <linux/input.h>
#include <linux/termios.h>

#include "demo.h"
#include "../soft/soft.h"
#include "../soft/fbdev.h"

#ifdef __sparc__
#undef _start
#endif
#if defined(NOLIBC) && defined(__sparc__)
/* nolibc's sparc _start gets a prologue from gcc and reads argc 96 bytes too low: the same asm
 * without one (e2e/wisp/init.c explains it) */
__asm__(".pushsection .text\n"
	".global _start\n"
	".type _start, #function\n"
	"_start:\n"
#ifdef __arch64__
	"	add %sp, 128 + 2047, %o0\n"
#else
	"	add %sp, 64, %o0\n"
#endif
	"	b,a _start_c\n"
	".size _start, . - _start\n"
	".popsection\n");
#endif

static int headless;

uint32_t plat_us(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (uint32_t)ts.tv_sec * 1000000U + (uint32_t)ts.tv_nsec / 1000U;
}

static void write_all(int fd, const char *s, size_t n)
{
	while (n) {
		ssize_t w = write(fd, s, n);
		if (w <= 0)
			return;
		s += w, n -= (size_t)w;
	}
}

void plat_out(const char *line)
{
	write_all(1, line, strlen(line));
	write_all(1, "\n", 1);
}

void plat_sleep(int ms)
{
	struct timespec ts = {ms / 1000, (ms % 1000) * 1000000L};
	nanosleep(&ts, 0);
}

/* No Glide wrapper here */
int plat_wrapper_rev(char *buf, int n)
{
	(void)buf, (void)n;
	return 0;
}

void plat_present(const uint32_t *rgb, int w, int h)
{
	if (!headless)
		fbdev_present(rgb, w, h);
}

/* --- keys: evdev (the machine's keyboard) and the serial console ------------------------------ */

#define MAXKBD 8
static struct pollfd pfd[MAXKBD + 1];
static int npfd, shift;
static struct termios tty_saved;
static int tty_raw;

static void keys_open(void)
{
	if (ioctl(0, TCGETS, &tty_saved) == 0) {
		struct termios t = tty_saved;
		t.c_lflag &= ~(tcflag_t)(ICANON | ECHO | ISIG);
		t.c_cc[VMIN] = 1, t.c_cc[VTIME] = 0;
		tty_raw = ioctl(0, TCSETS, &t) == 0;
	}
	pfd[npfd].fd = 0, pfd[npfd].events = POLLIN, npfd++;
	char path[] = "/dev/input/event0";
	for (int i = 0; i < MAXKBD; i++) {
		path[sizeof(path) - 2] = (char)('0' + i);
		int fd = open(path, O_RDONLY | O_NONBLOCK);
		if (fd >= 0)
			pfd[npfd].fd = fd, pfd[npfd].events = POLLIN, npfd++;
	}
}

static void keys_close(void)
{
	if (tty_raw)
		ioctl(0, TCSETS, &tty_saved);
	for (int i = 1; i < npfd; i++)
		close(pfd[i].fd);
	npfd = 0;
}

/* The keys wshdemo knows, as the ASCII the core wants */
static int key_ascii(int code)
{
	static const struct {
		uint16_t code;
		char c;
	} map[] = {{KEY_ESC, 27}, {KEY_SPACE, ' '}, {KEY_ENTER, '\r'}, {KEY_Q, 'q'}, {KEY_F, 'f'},
		   {KEY_G, 'g'}, {KEY_R, 'r'}, {KEY_M, 'm'}};
	for (unsigned i = 0; i < sizeof(map) / sizeof(map[0]); i++)
		if (map[i].code == code) {
			int c = map[i].c;
			return shift && c >= 'a' && c <= 'z' ? c - 32 : c;
		}
	return -1;
}

static int kq[32], kq_head, kq_tail;

static void push_key(int c)
{
	if (((kq_head + 1) & 31) != kq_tail)
		kq[kq_head] = c, kq_head = (kq_head + 1) & 31;
}

/* Serial bytes: an escape sequence (arrow keys, function keys: ESC [ or ESC O, then up to a final
 * letter or ~) is dropped, not taken for Esc; Ctrl-C quits as Esc does */
static void serial_bytes(const unsigned char *b, int n)
{
	for (int i = 0; i < n; i++) {
		if (b[i] == 27 && i + 1 < n && (b[i + 1] == '[' || b[i + 1] == 'O')) {
			for (i += 2; i < n && !((b[i] >= 'A' && b[i] <= 'Z') || (b[i] >= 'a' && b[i] <= 'z') || b[i] == '~'); i++)
				;
			continue;
		}
		if (b[i] == 3)
			push_key(27);
		else if (b[i] != '\n' && b[i] != '\r')
			push_key(b[i]);
	}
}

static void pump(void)
{
	if (!npfd || poll(pfd, npfd, 0) <= 0)
		return;
	for (int i = 0; i < npfd; i++) {
		if (!(pfd[i].revents & POLLIN))
			continue;
		if (i == 0) {
			unsigned char b[16];
			ssize_t n = read(0, b, sizeof(b));
			if (n > 0)
				serial_bytes(b, (int)n);
			continue;
		}
		struct input_event ev;
		while (read(pfd[i].fd, &ev, sizeof(ev)) == (ssize_t)sizeof(ev)) {
			if (ev.type != EV_KEY)
				continue;
			if (ev.code == KEY_LEFTSHIFT || ev.code == KEY_RIGHTSHIFT)
				shift = ev.value != 0;
			else if (ev.value == 1) {
				int c = key_ascii(ev.code);
				if (c >= 0)
					push_key(c);
			}
		}
	}
}

int plat_key(void)
{
	pump();
	if (kq_head == kq_tail)
		return -1;
	int c = kq[kq_tail];
	kq_tail = (kq_tail + 1) & 31;
	return c;
}

/* --- sound: OSS /dev/dsp ---------------------------------------------------------------------- */

/* <linux/soundcard.h> first: this machine's ioctl numbers (snd_oss.h's own are x86's) */
#include <linux/soundcard.h>
#define SND_MIX demo_audio_mix
#define SND_OSS_MIXER
/* snd_oss.h's backend under other names: plat_audio_* below pass on to it or to the player */
#define plat_audio_init oss_audio_init
#define plat_audio_tick oss_audio_tick
#define plat_audio_close oss_audio_close
#include "../audio/snd_oss.h"
#undef plat_audio_init
#undef plat_audio_tick
#undef plat_audio_close

/*
 * The player (-player). Polled once a frame, snd_oss.h's 186 ms of buffer last for frames of up to
 * about 45 ms (it mixes at most 1024 frames a poll). An emulated machine takes 80-500 ms for one, and
 * seconds under QEMU's interpreter. So a child process mixes and write()s to /dev/dsp, blocking: it
 * sleeps while the buffer is full and the kernel wakes it when a fragment has played, whatever the
 * renderer is doing. The demo's state (demo_audio_state(): the song's section, mute) goes to it as
 * single bytes through a pipe; the end of the pipe ends it. It runs at the highest nice level, so that
 * the renderer doesn't take its turn. The section changes the buffer's length (0.74 s) later than
 * on the screen at most.
 *
 * The fragments are long for the SS-5: Linux's sun-cs4231 driver ignores a buffer's interrupt when the
 * codec has run dry by the time it reads it, and then loads no buffer again, so an interrupt served a
 * fragment late ends the sound and write() fails with EIO. The player opens the device again then,
 * which starts the driver afresh. That driver has 32 KB, two fragments: at 11,025 Hz, half the other
 * machines' rate, each is 372 ms, and the mixing takes half the time.
 */
#include <sys/syscall.h>
#include <sys/wait.h>

#define PLAYER_FRAGS 4
#define PLAYER_FRAG_SHIFT 14
#if defined(__sparc__) && !defined(__arch64__)
#define PLAYER_RATE 11025
#else
#define PLAYER_RATE 22050
#endif
#define PLAYER_CHUNK 512 /* frames mixed at a time */

static int use_player, player_pid = -1, player_pipe = -1, player_state = -1;

static void player_run(int commands)
{
	struct pollfd p = {commands, POLLIN, 0};
	for (;;) {
		while (poll(&p, 1, dsp_fd < 0 ? 200 : 0) > 0) {
			unsigned char state;
			if (read(commands, &state, 1) != 1)
				return;
			demo_audio_set_state(state);
		}
		if (dsp_fd < 0) {
			oss_audio_init(1);
			continue;
		}
		SND_MIX(dsp_buf, PLAYER_CHUNK, dsp_rate);
#ifdef SND_OSS_BE
		for (int i = 0; i < PLAYER_CHUNK * 2; i++)
			dsp_buf[i] = (int16_t)(((uint16_t)dsp_buf[i] << 8) | ((uint16_t)dsp_buf[i] >> 8));
#endif
		const char *b = (const char *)dsp_buf;
		for (int left = PLAYER_CHUNK * 4; left > 0;) {
			ssize_t w = write(dsp_fd, b, (size_t)left);
			if (w <= 0) {
				ioctl(dsp_fd, SNDCTL_DSP_RESET, 0); /* else close() waits for the rest to play */
				oss_audio_close();
				break;
			}
			b += w, left -= (int)w;
		}
	}
}

void plat_audio_init(int enable)
{
	int ends[2];
	if (!enable || !use_player) {
		oss_audio_init(enable);
		return;
	}
	if (player_pid > 0 || pipe(ends) < 0)
		return;
	dsp_frags = PLAYER_FRAGS;
	dsp_frag_shift = PLAYER_FRAG_SHIFT;
	dsp_want = PLAYER_RATE;
	dsp_flags = O_WRONLY; /* write() waits for room */
	oss_audio_init(1);
	if (dsp_fd >= 0) {
		player_state = demo_audio_state();
		player_pid = fork();
		if (player_pid == 0) {
			close(ends[1]);
			syscall(__NR_setpriority, 0 /* PRIO_PROCESS */, 0, -20); /* it may fail: no matter */
			player_run(ends[0]);
			_exit(0);
		}
		oss_audio_close(); /* the child has it */
	}
	close(ends[0]);
	if (player_pid > 0)
		player_pipe = ends[1];
	else
		close(ends[1]);
}

void plat_audio_tick(void)
{
	if (player_pipe < 0) {
		oss_audio_tick();
		return;
	}
	int state = demo_audio_state();
	if (state != player_state) {
		unsigned char b = (unsigned char)state;
		struct pollfd p = {player_pipe, POLLOUT, 0};
		if (poll(&p, 1, 0) > 0 && (p.revents & POLLERR)) {
			close(player_pipe); /* the player is gone: writing would end the demo too (SIGPIPE) */
			player_pipe = -1;
			use_player = 0;
		} else if (write(player_pipe, &b, 1) == 1)
			player_state = state;
	}
}

void plat_audio_close(void)
{
	if (player_pipe < 0) {
		oss_audio_close();
		return;
	}
	close(player_pipe);
	player_pipe = -1;
	waitpid(player_pid, 0, 0);
	player_pid = -1;
}

/* --- arguments -------------------------------------------------------------------------------- */

#define MAXARGS 64
static char argbuf[2048];
static char *args[MAXARGS];

static int to_int(const char *s)
{
	int v = 0;
	while (*s >= '0' && *s <= '9')
		v = v * 10 + (*s++ - '0');
	return v;
}

/* The words of FILE appended to args (whitespace-separated, no quoting) */
static int read_args(const char *path, int n, size_t *used)
{
	int fd = open(path, O_RDONLY);
	if (fd < 0) {
		demo_log("ERROR can't open the argument file %s", path);
		return n;
	}
	char *buf = argbuf + *used;
	ssize_t len = read(fd, buf, sizeof(argbuf) - 1 - *used);
	close(fd);
	if (len <= 0)
		return n;
	buf[len] = 0;
	*used += (size_t)len + 1;
	for (char *p = buf; *p && n < MAXARGS - 3;) {
		while (*p == ' ' || *p == '\n' || *p == '\t' || *p == '\r')
			*p++ = 0;
		if (!*p)
			break;
		args[n++] = p;
		while (*p && *p != ' ' && *p != '\n' && *p != '\t' && *p != '\r')
			p++;
	}
	return n;
}

int main(int argc, char **argv)
{
	int n = 0;
	size_t used = 0;
	args[n++] = argv[0];
	for (int i = 1; i < argc && n < MAXARGS - 3; i++) {
		if (argv[i][0] == '@')
			n = read_args(argv[i] + 1, n, &used);
		else
			args[n++] = argv[i];
	}
	/* the front end's own options out, -res 320x240 unless asked for another */
	int m = 1, has_res = 0, max_scale = 0, audiotest = 0;
	for (int i = 1; i < n; i++) {
		if (!strcmp(args[i], "-scale") && i + 1 < n)
			max_scale = to_int(args[++i]);
		else if (!strcmp(args[i], "-point"))
			soft_force_point = 1;
		else if (!strcmp(args[i], "-headless"))
			headless = 1;
		else if (!strcmp(args[i], "-player"))
			use_player = 1;
		else {
			has_res |= !strcmp(args[i], "-res");
			audiotest |= !strcmp(args[i], "-audiotest");
			args[m++] = args[i];
		}
	}
	static char res_opt[] = "-res", res_val[] = "320x240";
	if (!has_res)
		args[m++] = res_opt, args[m++] = res_val;
	args[m] = 0;
	if (audiotest)
		use_player = 0; /* it counts the frames it mixes, which the player would do elsewhere */
	/* -audiotest opens no display */
	if (!headless && !audiotest && fbdev_open(max_scale, demo_log) < 0)
		return 2;
	keys_open();
	int status = demo_main(m, args, &soft_backend);
	keys_close();
	if (!headless && !audiotest)
		fbdev_close();
	return status;
}
