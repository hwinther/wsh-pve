/*
 * ddraw7part.c: d3dtest.exe's DirectDraw 7 and Direct3D 7, from DirectDrawCreate of WineD3D's
 * WINEDD.DLL (or of a DDRAW.DLL that VMHAL9x, the display driver's DirectDraw HAL, routes to it).
 * See d3dpart.h and d3dtest.c. Copyright 2026 WsHosting ENK, GPL-3.
 */
#define COBJMACROS
#define INITGUID
#include "d3dpart.h"
#include <ddraw.h>
#include <d3d.h>

static IDirectDraw7 *dd;
static IDirectDrawSurface7 *primary, *back;
static IDirect3D7 *d3d;
static IDirect3DDevice7 *dev;
static HWND window;

static int open7(HMODULE lib, HWND wnd, int w, int h, char *err)
{
	HRESULT(WINAPI * create)(GUID *, IDirectDraw **, IUnknown *);
	*(FARPROC *)&create = GetProcAddress(lib, "DirectDrawCreate");
	if (!create) {
		lstrcpyA(err, "no DirectDrawCreate");
		return 0;
	}
	window = wnd;
	HRESULT hr = E_FAIL;
	/* twice: the first DirectDraw object loads the display driver's HAL (VMHAL9x), which may route
	 * DirectDraw to WineD3D only from then on */
	for (int attempt = 1; attempt <= 2 && !dd; attempt++) {
		IDirectDraw *dd1 = NULL;
		if (FAILED(hr = create(NULL, &dd1, NULL))) {
			wsprintfA(err, "DirectDrawCreate: 0x%08lx", (unsigned long)hr);
			return 0;
		}
		hr = IDirectDraw_QueryInterface(dd1, &IID_IDirectDraw7, (void **)&dd);
		d3d_log("DirectDrawCreate %d: IDirectDraw7 %s (0x%08lx)", attempt, SUCCEEDED(hr) ? "yes" : "no",
			(unsigned long)hr);
		IDirectDraw_Release(dd1);
		if (FAILED(hr))
			dd = NULL;
	}
	if (!dd) {
		lstrcpyA(err, "the DirectDraw object has no IDirectDraw7 (not WineD3D's)");
		return 0;
	}
	DDDEVICEIDENTIFIER2 id;
	ZeroMemory(&id, sizeof(id));
	if (SUCCEEDED(IDirectDraw7_GetDeviceIdentifier(dd, &id, 0)))
		d3d_log("ADAPTER %s | %s | vendor %04lx device %04lx", id.szDescription, id.szDriver,
			(unsigned long)id.dwVendorId, (unsigned long)id.dwDeviceId);
	if (FAILED(hr = IDirectDraw7_SetCooperativeLevel(dd, wnd, DDSCL_EXCLUSIVE | DDSCL_FULLSCREEN))) {
		wsprintfA(err, "SetCooperativeLevel: 0x%08lx", (unsigned long)hr);
		return 0;
	}
	DDSURFACEDESC2 sd;
	ZeroMemory(&sd, sizeof(sd));
	sd.dwSize = sizeof(sd);
	IDirectDraw7_GetDisplayMode(dd, &sd);
	DWORD bpp = sd.ddpfPixelFormat.dwRGBBitCount == 16 ? 16 : 32;
	d3d_log("display %lux%lu %lu bpp: full screen %dx%d %lu bpp", (unsigned long)sd.dwWidth, (unsigned long)sd.dwHeight,
		(unsigned long)sd.ddpfPixelFormat.dwRGBBitCount, w, h, (unsigned long)bpp);
	if (FAILED(hr = IDirectDraw7_SetDisplayMode(dd, (DWORD)w, (DWORD)h, bpp, 0, 0))) {
		wsprintfA(err, "SetDisplayMode: 0x%08lx", (unsigned long)hr);
		return 0;
	}
	ZeroMemory(&sd, sizeof(sd));
	sd.dwSize = sizeof(sd);
	sd.dwFlags = DDSD_CAPS | DDSD_BACKBUFFERCOUNT;
	sd.ddsCaps.dwCaps = DDSCAPS_PRIMARYSURFACE | DDSCAPS_FLIP | DDSCAPS_COMPLEX | DDSCAPS_3DDEVICE;
	sd.dwBackBufferCount = 1;
	if (FAILED(hr = IDirectDraw7_CreateSurface(dd, &sd, &primary, NULL))) {
		wsprintfA(err, "CreateSurface (primary, one back buffer): 0x%08lx", (unsigned long)hr);
		return 0;
	}
	DDSCAPS2 caps;
	ZeroMemory(&caps, sizeof(caps));
	caps.dwCaps = DDSCAPS_BACKBUFFER;
	if (FAILED(hr = IDirectDrawSurface7_GetAttachedSurface(primary, &caps, &back))) {
		wsprintfA(err, "GetAttachedSurface (back buffer): 0x%08lx", (unsigned long)hr);
		return 0;
	}
	if (FAILED(hr = IDirectDraw7_QueryInterface(dd, &IID_IDirect3D7, (void **)&d3d))) {
		wsprintfA(err, "QueryInterface IDirect3D7: 0x%08lx", (unsigned long)hr);
		return 0;
	}
	if (FAILED(hr = IDirect3D7_CreateDevice(d3d, &IID_IDirect3DHALDevice, back, &dev))) {
		wsprintfA(err, "CreateDevice (HAL): 0x%08lx", (unsigned long)hr);
		return 0;
	}
	D3DVIEWPORT7 vp = {0, 0, (DWORD)w, (DWORD)h, 0.0f, 1.0f};
	IDirect3DDevice7_SetViewport(dev, &vp);
	IDirect3DDevice7_SetRenderState(dev, D3DRENDERSTATE_LIGHTING, FALSE);
	IDirect3DDevice7_SetRenderState(dev, D3DRENDERSTATE_CULLMODE, D3DCULL_NONE);
	IDirect3DDevice7_SetRenderState(dev, D3DRENDERSTATE_ZENABLE, D3DZB_FALSE);
	IDirect3DDevice7_SetRenderState(dev, D3DRENDERSTATE_SHADEMODE, D3DSHADE_GOURAUD);
	return 1;
}

static void draw7(DWORD clear, const struct tlvertex *v, int n)
{
	IDirect3DDevice7_BeginScene(dev);
	IDirect3DDevice7_Clear(dev, 0, NULL, D3DCLEAR_TARGET, clear, 1.0f, 0);
	IDirect3DDevice7_DrawPrimitive(dev, D3DPT_TRIANGLELIST, D3DFVF_XYZRHW | D3DFVF_DIFFUSE, (void *)v, (DWORD)n * 3, 0);
	IDirect3DDevice7_EndScene(dev);
}

static HRESULT present7(void)
{
	return IDirectDrawSurface7_Flip(primary, NULL, DDFLIP_WAIT);
}

static int lock7(const uint8_t **bits, int *pitch, int *bpp, char *err)
{
	DDSURFACEDESC2 sd;
	ZeroMemory(&sd, sizeof(sd));
	sd.dwSize = sizeof(sd);
	HRESULT hr = IDirectDrawSurface7_Lock(back, NULL, &sd, DDLOCK_WAIT | DDLOCK_READONLY, NULL);
	if (FAILED(hr)) {
		wsprintfA(err, "Lock of the back buffer: 0x%08lx", (unsigned long)hr);
		return 0;
	}
	*bits = sd.lpSurface;
	*pitch = (int)sd.lPitch;
	*bpp = (int)sd.ddpfPixelFormat.dwRGBBitCount;
	return 1;
}

static void unlock7(void)
{
	IDirectDrawSurface7_Unlock(back, NULL);
}

static void close7(void)
{
	if (dev)
		IDirect3DDevice7_Release(dev);
	if (d3d)
		IDirect3D7_Release(d3d);
	if (back)
		IDirectDrawSurface7_Release(back);
	if (primary)
		IDirectDrawSurface7_Release(primary);
	if (dd) {
		IDirectDraw7_RestoreDisplayMode(dd);
		IDirectDraw7_SetCooperativeLevel(dd, window, DDSCL_NORMAL);
		IDirectDraw7_Release(dd);
	}
	dev = NULL, d3d = NULL, back = NULL, primary = NULL, dd = NULL;
}

const struct d3dpart ddraw7_part = {open7, draw7, present7, lock7, unlock7, close7, "DirectDrawCreate"};
