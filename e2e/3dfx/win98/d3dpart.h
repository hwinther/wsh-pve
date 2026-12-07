/*
 * d3dpart.h: what d3dtest.c needs from each Direct3D version (d3d9part.c, d3d8part.c, ddraw7part.c).
 * Each part includes only its own mingw-w64 Direct3D header (their types clash with each other) and
 * gives d3dtest.c these functions, with no Direct3D type in them. Copyright 2026 WsHosting ENK, GPL-3.
 */
#ifndef WSH_D3DPART_H
#define WSH_D3DPART_H

#include <windows.h>
#include <stdint.h>

/* a pre-transformed, coloured vertex (D3DFVF_XYZRHW | D3DFVF_DIFFUSE; D3DTLVERTEX's first fields) */
struct tlvertex {
	float x, y, z, rhw;
	DWORD color;
};

struct d3dpart {
	/* makes the full-screen w x h device on wnd from the DLL's entry point; on an error writes what
	 * failed into err (and returns 0) */
	int (*open)(HMODULE lib, HWND wnd, int w, int h, char *err);
	/* clears to clear (ARGB) and draws n triangles */
	void (*draw)(DWORD clear, const struct tlvertex *v, int n);
	HRESULT (*present)(void);
	/* locks the back buffer for reading: its bits, pitch and bits per pixel (16: RGB565, 32: XRGB) */
	int (*lock)(const uint8_t **bits, int *pitch, int *bpp, char *err);
	void (*unlock)(void);
	void (*close)(void);
	const char *entry; /* the DLL's function open() takes */
};

/* d3dtest.c's output (w3d_printf), for the parts */
extern int (*d3d_log)(const char *fmt, ...);

extern const struct d3dpart d3d9_part, d3d8_part, ddraw7_part;

#endif
