/*
 * d3dtest.exe: Direct3D in a Windows 98 guest with SoftGPU over qemu-3dfx (WineD3D, Windows'
 * OPENGL32.DLL, the qemu-3dfx ICD qmfxgl32.dll, the host's GPU), with no game. Like a full-screen
 * game it opens a 640x480 window, makes a full-screen Direct3D device on it, draws the scene of
 * packages/wsh-openglide/tests/scene.h (the test scene of every 3dfx test: a dark blue clear, a red,
 * a green and a Gouraud triangle) with pre-transformed vertices, reads the back buffer of the second
 * frame back before it is presented, checks the probes and prints
 *
 *   <TAG>: ADAPTER <description> | <driver> | ...   what WineD3D made of the OpenGL renderer it got
 *   <TAG>: FRAME                                    the frame is up: the host checks the console now
 *
 * then holds it (hold=<s>, 5 by default), draws bench=<n> more frames for a frame rate (<TAG>: BENCH
 * ...), releases the device and prints its verdict: <TAG>: PASS | FAIL <n> | ERROR <what>, then
 * <TAG>: CLOSED. The API (api=):
 *
 *   d3d9   (tag D3D9) Direct3DCreate9 of WINED9.DLL, WineD3D's Direct3D 9 (dll= another DLL, such as
 *          the D3D9.DLL of a DirectX 9 runtime, which VMHAL9x sends to WineD3D)
 *   d3d8   (tag D3D8) Direct3DCreate8 of WINED8.DLL, the same for Direct3D 8
 *   ddraw7 (tag DDRAW7) DirectDrawCreate of WINEDD.DLL, WineD3D's DirectDraw, then IDirectDraw7 and
 *          IDirect3D7 of the object it returns, the way Direct3D 6 and 7 games take (dll=DDRAW.DLL:
 *          Windows' own, which VMHAL9x sends to WineD3D)
 *
 * Each version is in a file of its own (d3d9part.c, d3d8part.c, ddraw7part.c; mingw-w64's Direct3D
 * headers clash with each other). Exit status 0 PASS, 1 FAIL, 2 ERROR. Built with build.sh (no C
 * runtime, the Direct3D DLL loaded at run time). Copyright 2026 WsHosting ENK, GPL-3.
 */
#include "w3d.h"
#define printf w3d_printf
#include "scene.h"
#include "d3dpart.h"

int (*d3d_log)(const char *fmt, ...) = w3d_printf;

static const struct d3dpart *part;
static HMODULE lib;
static HWND wnd;
static int opened;

static void finish(const char *verdict, int status)
{
	if (opened)
		part->close();
	opened = 0;
	if (wnd)
		DestroyWindow(wnd);
	wnd = NULL;
	w3d_printf("%s", verdict);
	w3d_printf("CLOSED");
	w3d_com_release();
	ExitProcess(status);
}

static void error(const char *what)
{
	char v[300];
	wsprintfA(v, "ERROR %s", what);
	finish(v, 2);
}

/* --- the scene, as pre-transformed vertices -------------------------------------------------------- */

static struct tlvertex verts[9];
#define CLEAR_COLOR 0xff000080u /* scene.h's SCENE_CLEAR */

static DWORD argb(const float rgb[3])
{
	return 0xff000000u | ((DWORD)(int)rgb[0] << 16) | ((DWORD)(int)rgb[1] << 8) | (DWORD)(int)rgb[2];
}

static void scene_vertices(void)
{
	const float(*pos[3])[2] = {red_tri, green_tri, gouraud_tri};
	const float(*col[3])[3] = {red_rgb, green_rgb, gouraud_rgb};
	for (int t = 0; t < 3; t++)
		for (int i = 0; i < 3; i++) {
			struct tlvertex *v = &verts[t * 3 + i];
			/* Direct3D 9 and before sample at the pixel's corner, scene.h (as OpenGL) at its centre */
			v->x = pos[t][i][0] - 0.5f;
			v->y = pos[t][i][1] - 0.5f;
			v->z = 0.5f;
			v->rhw = 1;
			v->color = argb(col[t][i]);
		}
}

/* --- the read-back ---------------------------------------------------------------------------------- */

static const uint8_t *rb_bits;
static int rb_pitch, rb_bpp;

static uint8_t read_px(int x, int y, int c)
{
	const uint8_t *row = rb_bits + y * rb_pitch;
	if (rb_bpp == 16)
		return rgb565_channel((uint16_t)(row[x * 2] | row[x * 2 + 1] << 8), c);
	return row[x * 4 + 2 - c]; /* B, G, R, X */
}

static int read_back(void)
{
	char err[200];
	if (!part->lock(&rb_bits, &rb_pitch, &rb_bpp, err))
		error(err);
	w3d_printf("back buffer: %d bpp, pitch %d", rb_bpp, rb_pitch);
	/* WineD3D reads a locked back buffer back with OpenGL calls that the qemu-3dfx pass-through
	 * doesn't return to the guest: such a buffer reads as all black. The frame itself is checked
	 * in the console by the host then (the scene is never black anywhere). */
	int lit = 0;
	for (int y = 0; y < H && !lit; y += 8)
		for (int x = 0; x < W && !lit; x += 8)
			lit = read_px(x, y, 0) | read_px(x, y, 1) | read_px(x, y, 2);
	if (!lit) {
		w3d_printf("info: the back buffer reads back black (WineD3D's read isn't returned through the "
			   "pass-through); the host checks the frame in the console");
		part->unlock();
		return 0;
	}
	int bad = scene_check("guest back buffer", read_px, 1);
	if (bad)
		w3d_print_map("back buffer", read_px, W, H);
	part->unlock();
	return bad;
}

/* --- the arguments ------------------------------------------------------------------------------------ */

/* the value of name=... in the arguments, into out */
static void arg_str(const char *name, const char *def, char *out, int n)
{
	const char *a = w3d_args();
	int len = lstrlenA(name);
	lstrcpynA(out, def, n);
	for (const char *p = a; *p; p++) {
		if ((p == a || p[-1] == ' ') && !memcmp(p, name, (size_t)len) && p[len] == '=') {
			p += len + 1;
			int i = 0;
			while (p[i] && p[i] != ' ' && i < n - 1) {
				out[i] = p[i];
				i++;
			}
			out[i] = 0;
			return;
		}
	}
}

static LRESULT CALLBACK wndproc(HWND h, UINT m, WPARAM w, LPARAM l)
{
	if (m == WM_SETCURSOR) {
		SetCursor(NULL);
		return TRUE;
	}
	return DefWindowProcA(h, m, w, l);
}

void WinMainCRTStartup(void)
{
	char verdict[160], which[16], dll[64], err[300], path[MAX_PATH];
	int hold = w3d_arg_int("hold", 5), bench = w3d_arg_int("bench", 0);
	arg_str("api", "d3d9", which, sizeof(which));
	const char *def_dll;
	if (!lstrcmpiA(which, "d3d8")) {
		part = &d3d8_part, w3d_tag = "D3D8", def_dll = "WINED8.DLL";
	} else if (!lstrcmpiA(which, "ddraw7")) {
		part = &ddraw7_part, w3d_tag = "DDRAW7", def_dll = "WINEDD.DLL";
	} else {
		part = &d3d9_part, w3d_tag = "D3D9", def_dll = "WINED9.DLL";
		lstrcpyA(which, "d3d9");
	}
	arg_str("dll", def_dll, dll, sizeof(dll));
	w3d_com_hold();
	w3d_printf("START %s from %s, 640x480 full screen, hold %d s, bench %d frames", which, dll, hold, bench);

	WNDCLASSA wc;
	memset(&wc, 0, sizeof(wc));
	wc.lpfnWndProc = wndproc;
	wc.hInstance = GetModuleHandleA(NULL);
	wc.lpszClassName = "W3DD3D";
	RegisterClassA(&wc);
	wnd = CreateWindowExA(WS_EX_TOPMOST, "W3DD3D", "d3dtest", WS_POPUP | WS_VISIBLE, 0, 0, W, H, NULL, NULL,
			      wc.hInstance, NULL);
	if (!wnd)
		error("CreateWindow");
	SetForegroundWindow(wnd);
	w3d_pump(200);

	uint32_t t0 = w3d_ms();
	lib = LoadLibraryA(dll);
	if (!lib) {
		wsprintfA(err, "LoadLibrary %s: error %lu", dll, GetLastError());
		error(err);
	}
	GetModuleFileNameA(lib, path, sizeof(path));
	w3d_printf("loaded %s in %u ms", path, w3d_ms() - t0);
	if (!GetProcAddress(lib, part->entry)) {
		wsprintfA(err, "%s has no %s", dll, part->entry);
		error(err);
	}
	t0 = w3d_ms();
	if (!part->open(lib, wnd, W, H, err)) {
		opened = 1;
		error(err);
	}
	opened = 1;
	w3d_printf("device made in %u ms", w3d_ms() - t0);

	scene_vertices();
	int failed = 0;
	for (int frame = 0; frame < 2; frame++) {
		part->draw(CLEAR_COLOR, verts, 3);
		if (frame == 1)
			failed += read_back();
		HRESULT hr = part->present();
		if (FAILED(hr)) {
			wsprintfA(err, "Present: 0x%08lx", (unsigned long)hr);
			error(err);
		}
	}
	/* the frame stays in the console until the next one: check it now */
	w3d_printf("FRAME");
	w3d_pump((uint32_t)hold * 1000);
	if (bench > 0) {
		t0 = w3d_ms();
		for (int frame = 0; frame < bench; frame++) {
			part->draw(CLEAR_COLOR, verts, 3);
			part->present();
		}
		uint32_t ms = w3d_ms() - t0, fps10 = w3d_fps10((uint32_t)bench, ms);
		w3d_printf("BENCH %d frames in %u ms, %u.%u fps", bench, ms, fps10 / 10, fps10 % 10);
	}
	if (failed)
		wsprintfA(verdict, "FAIL %d", failed);
	else
		lstrcpyA(verdict, "PASS");
	finish(verdict, failed ? 1 : 0);
}
