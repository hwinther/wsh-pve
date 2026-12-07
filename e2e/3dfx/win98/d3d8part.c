/*
 * d3d8part.c: d3dtest.exe's Direct3D 8 (Direct3DCreate8 of WineD3D's WINED8.DLL, or of a D3D8.DLL).
 * See d3dpart.h and d3dtest.c. Copyright 2026 WsHosting ENK, GPL-3.
 */
#define COBJMACROS
#include "d3dpart.h"
#include <d3d8.h>

static IDirect3D8 *d3d;
static IDirect3DDevice8 *dev;
static IDirect3DSurface8 *locked;

static int open8(HMODULE lib, HWND wnd, int w, int h, char *err)
{
	IDirect3D8 *(WINAPI * create)(UINT);
	*(FARPROC *)&create = GetProcAddress(lib, "Direct3DCreate8");
	if (!create || !(d3d = create(D3D_SDK_VERSION))) {
		lstrcpyA(err, "Direct3DCreate8 returned NULL");
		return 0;
	}
	D3DADAPTER_IDENTIFIER8 id;
	ZeroMemory(&id, sizeof(id));
	IDirect3D8_GetAdapterIdentifier(d3d, 0, D3DENUM_NO_WHQL_LEVEL, &id);
	d3d_log("ADAPTER %s | %s | vendor %04lx device %04lx", id.Description, id.Driver, (unsigned long)id.VendorId,
		(unsigned long)id.DeviceId);
	D3DDISPLAYMODE dm;
	IDirect3D8_GetAdapterDisplayMode(d3d, 0, &dm);
	D3DPRESENT_PARAMETERS pp;
	ZeroMemory(&pp, sizeof(pp));
	pp.BackBufferWidth = (UINT)w;
	pp.BackBufferHeight = (UINT)h;
	pp.BackBufferFormat = (dm.Format == D3DFMT_R5G6B5) ? D3DFMT_R5G6B5 : D3DFMT_X8R8G8B8;
	pp.BackBufferCount = 1;
	pp.SwapEffect = D3DSWAPEFFECT_DISCARD;
	pp.hDeviceWindow = wnd;
	pp.Windowed = FALSE;
	pp.Flags = D3DPRESENTFLAG_LOCKABLE_BACKBUFFER;
	pp.FullScreen_PresentationInterval = D3DPRESENT_INTERVAL_IMMEDIATE;
	d3d_log("display %ux%u format %u: full screen %dx%d format %u", dm.Width, dm.Height, (unsigned)dm.Format, w, h,
		(unsigned)pp.BackBufferFormat);
	HRESULT hr = IDirect3D8_CreateDevice(d3d, 0, D3DDEVTYPE_HAL, wnd, D3DCREATE_SOFTWARE_VERTEXPROCESSING, &pp, &dev);
	if (FAILED(hr)) {
		wsprintfA(err, "CreateDevice (HAL, full screen): 0x%08lx", (unsigned long)hr);
		return 0;
	}
	IDirect3DDevice8_SetRenderState(dev, D3DRS_LIGHTING, FALSE);
	IDirect3DDevice8_SetRenderState(dev, D3DRS_CULLMODE, D3DCULL_NONE);
	IDirect3DDevice8_SetRenderState(dev, D3DRS_ZENABLE, D3DZB_FALSE);
	IDirect3DDevice8_SetRenderState(dev, D3DRS_SHADEMODE, D3DSHADE_GOURAUD);
	IDirect3DDevice8_SetVertexShader(dev, D3DFVF_XYZRHW | D3DFVF_DIFFUSE);
	return 1;
}

static void draw8(DWORD clear, const struct tlvertex *v, int n)
{
	IDirect3DDevice8_Clear(dev, 0, NULL, D3DCLEAR_TARGET, clear, 1.0f, 0);
	IDirect3DDevice8_BeginScene(dev);
	IDirect3DDevice8_DrawPrimitiveUP(dev, D3DPT_TRIANGLELIST, (UINT)n, v, sizeof(*v));
	IDirect3DDevice8_EndScene(dev);
}

static HRESULT present8(void)
{
	return IDirect3DDevice8_Present(dev, NULL, NULL, NULL, NULL);
}

static int lock8(const uint8_t **bits, int *pitch, int *bpp, char *err)
{
	D3DLOCKED_RECT lr;
	D3DSURFACE_DESC sd;
	HRESULT hr = IDirect3DDevice8_GetBackBuffer(dev, 0, D3DBACKBUFFER_TYPE_MONO, &locked);
	if (FAILED(hr)) {
		wsprintfA(err, "GetBackBuffer: 0x%08lx", (unsigned long)hr);
		return 0;
	}
	IDirect3DSurface8_GetDesc(locked, &sd);
	if (FAILED(hr = IDirect3DSurface8_LockRect(locked, &lr, NULL, D3DLOCK_READONLY))) {
		wsprintfA(err, "LockRect of the back buffer: 0x%08lx", (unsigned long)hr);
		IDirect3DSurface8_Release(locked);
		locked = NULL;
		return 0;
	}
	*bits = lr.pBits;
	*pitch = lr.Pitch;
	*bpp = (sd.Format == D3DFMT_R5G6B5) ? 16 : 32;
	return 1;
}

static void unlock8(void)
{
	if (locked) {
		IDirect3DSurface8_UnlockRect(locked);
		IDirect3DSurface8_Release(locked);
	}
	locked = NULL;
}

static void close8(void)
{
	if (dev)
		IDirect3DDevice8_Release(dev);
	if (d3d)
		IDirect3D8_Release(d3d);
	dev = NULL;
	d3d = NULL;
}

const struct d3dpart d3d8_part = {open8, draw8, present8, lock8, unlock8, close8, "Direct3DCreate8"};
