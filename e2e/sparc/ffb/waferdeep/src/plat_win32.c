/*
 * Wafer Deep: Win32 + WGL platform layer for Windows (x86-64, built with
 * mingw-w64). A plain window with an OpenGL 1.1 context from opengl32.dll,
 * keyboard and mouse from window messages, relative mouse look from raw
 * input while the pointer is grabbed (hidden and clipped to the window, Esc
 * releases it), time from QueryPerformanceCounter and sound through WinMM's
 * waveOut (16-bit mono). F11 or Alt+Enter toggles a borderless full screen.
 * The program is a GUI program; started from a console it writes its output
 * there.
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-3.0-only
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <GL/gl.h>

#include "plat.h"

#ifndef HID_USAGE_PAGE_GENERIC
#define HID_USAGE_PAGE_GENERIC 0x01
#endif
#ifndef HID_USAGE_GENERIC_MOUSE
#define HID_USAGE_GENERIC_MOUSE 0x02
#endif

static HWND win;
static HDC hdc;
static HGLRC ctx;
static int win_w, win_h;       /* client size last reported to the game */
static int grab_on;            /* the game asked for relative mouse */
static int grab_held;          /* pointer actually hidden and clipped */
static int grab_resume;        /* focus came back: the next click grabs again */
static int fullscreen, quit_posted;
static int raw_absolute;       /* raw input gives absolute positions (remote desktop, VMs) */
static unsigned char down[K_MAX];  /* keys down, released when the focus goes */
static WINDOWPLACEMENT placement;
static LARGE_INTEGER perf_freq;

/* events from the window procedure, read by plat_poll */
#define EVQ 256
static struct plat_event evq[EVQ];
static int evq_head, evq_tail;
static int motion_dx, motion_dy;    /* raw input, summed between polls */

static void push(const struct plat_event *ev)
{
    int next = (evq_tail + 1) % EVQ;

    if (next == evq_head)
        return;     /* full: drop */
    evq[evq_tail] = *ev;
    evq_tail = next;
}

static void push_simple(int type, int key, int button)
{
    struct plat_event ev;

    memset(&ev, 0, sizeof(ev));
    ev.type = type;
    ev.key = key;
    ev.button = button;
    push(&ev);
}

const char *plat_name(void)
{
    return "win32-wgl";
}

int plat_headless(void)
{
    return 0;
}

double plat_seconds(void)
{
    LARGE_INTEGER now;

    if (perf_freq.QuadPart == 0)
        QueryPerformanceFrequency(&perf_freq);
    QueryPerformanceCounter(&now);
    return (double)now.QuadPart / (double)perf_freq.QuadPart;
}

void plat_sleep_ms(int ms)
{
    if (ms > 0)
        Sleep((DWORD)ms);
}

/* ---- pointer grab ---------------------------------------------------------- */

static void clip_to_client(void)
{
    RECT r;
    POINT tl, br;

    GetClientRect(win, &r);
    tl.x = r.left;
    tl.y = r.top;
    br.x = r.right;
    br.y = r.bottom;
    ClientToScreen(win, &tl);
    ClientToScreen(win, &br);
    r.left = tl.x;
    r.top = tl.y;
    r.right = br.x;
    r.bottom = br.y;
    ClipCursor(&r);
    SetCursorPos((tl.x + br.x) / 2, (tl.y + br.y) / 2);
}

static void hold_pointer(int on)
{
    RAWINPUTDEVICE rid;

    if (on == grab_held)
        return;
    rid.usUsagePage = HID_USAGE_PAGE_GENERIC;
    rid.usUsage = HID_USAGE_GENERIC_MOUSE;
    if (on) {
        rid.dwFlags = 0;
        rid.hwndTarget = win;
        RegisterRawInputDevices(&rid, 1, sizeof(rid));
        clip_to_client();
        while (ShowCursor(FALSE) >= 0)
            ;
    } else {
        rid.dwFlags = RIDEV_REMOVE;
        rid.hwndTarget = NULL;
        RegisterRawInputDevices(&rid, 1, sizeof(rid));
        ClipCursor(NULL);
        while (ShowCursor(TRUE) < 0)
            ;
    }
    motion_dx = motion_dy = 0;
    grab_held = on;
}

void plat_grab(int on)
{
    grab_on = on;
    grab_resume = 0;
    if (win)
        hold_pointer(on && GetForegroundWindow() == win);
}

/* ---- full screen (borderless, the size of the monitor) --------------------- */

static void set_fullscreen(int on)
{
    DWORD style = (DWORD)GetWindowLongPtr(win, GWL_STYLE);

    if (on && !fullscreen) {
        MONITORINFO mi;

        mi.cbSize = sizeof(mi);
        placement.length = sizeof(placement);
        if (!GetWindowPlacement(win, &placement) ||
            !GetMonitorInfo(MonitorFromWindow(win, MONITOR_DEFAULTTOPRIMARY), &mi))
            return;
        SetWindowLongPtr(win, GWL_STYLE, (LONG_PTR)(style & ~(DWORD)WS_OVERLAPPEDWINDOW) | WS_POPUP);
        SetWindowPos(win, HWND_TOP, mi.rcMonitor.left, mi.rcMonitor.top,
                     mi.rcMonitor.right - mi.rcMonitor.left, mi.rcMonitor.bottom - mi.rcMonitor.top,
                     SWP_NOOWNERZORDER | SWP_FRAMECHANGED);
    } else if (!on && fullscreen) {
        SetWindowLongPtr(win, GWL_STYLE, (LONG_PTR)(style & ~(DWORD)WS_POPUP) | WS_OVERLAPPEDWINDOW);
        SetWindowPlacement(win, &placement);
        SetWindowPos(win, NULL, 0, 0, 0, 0,
                     SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOOWNERZORDER | SWP_FRAMECHANGED);
    }
    fullscreen = on;
    if (grab_held) {
        hold_pointer(0);
        hold_pointer(1);
    }
}

/* ---- keyboard -------------------------------------------------------------- */

static int map_key(WPARAM vk)
{
    switch (vk) {
    case VK_ESCAPE: return K_ESC;
    case VK_SPACE: return K_SPACE;
    case VK_TAB: return K_TAB;
    case VK_RETURN: return K_RETURN;
    case VK_UP: return K_UP;
    case VK_DOWN: return K_DOWN;
    case VK_LEFT: return K_LEFT;
    case VK_RIGHT: return K_RIGHT;
    case VK_SHIFT: return K_SHIFT;
    case VK_CONTROL: return K_CTRL;
    case VK_F1: return K_F1;
    case VK_F2: return K_F2;
    case VK_F3: return K_F3;
    case VK_F5: return K_F5;
    case VK_F9: return K_F9;
    case VK_PRIOR: return K_PGUP;
    case VK_NEXT: return K_PGDN;
    /* the keys right of 0, by position as on a US keyboard (as X11 sees them) */
    case VK_OEM_MINUS: case VK_SUBTRACT: return '-';
    case VK_OEM_PLUS: case VK_ADD: return '=';
    default:
        if (vk >= 'A' && vk <= 'Z')
            return (int)(vk - 'A') + 'a';
        if (vk >= '0' && vk <= '9')
            return (int)vk;
        if (vk >= VK_NUMPAD0 && vk <= VK_NUMPAD9)
            return (int)(vk - VK_NUMPAD0) + '0';
        return -1;
    }
}

/* ---- the window procedure -------------------------------------------------- */

static void button(int type, int b)
{
    /* the first click after the window got the focus back takes the pointer again */
    if (type == EV_BUTTONDOWN && grab_resume) {
        grab_resume = 0;
        hold_pointer(1);
        return;
    }
    if (type == EV_BUTTONDOWN)
        SetCapture(win);
    else
        ReleaseCapture();
    push_simple(type, 0, b);
}

static LRESULT CALLBACK wndproc(HWND h, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_CLOSE:
        if (!quit_posted)
            push_simple(EV_QUIT, 0, 0);
        quit_posted = 1;
        return 0;
    case WM_SIZE:
        if (wp != SIZE_MINIMIZED && LOWORD(lp) > 0 && HIWORD(lp) > 0 &&
            (LOWORD(lp) != win_w || HIWORD(lp) != win_h)) {
            struct plat_event ev;

            memset(&ev, 0, sizeof(ev));
            win_w = LOWORD(lp);
            win_h = HIWORD(lp);
            ev.type = EV_RESIZE;
            ev.w = win_w;
            ev.h = win_h;
            push(&ev);
            if (grab_held)
                clip_to_client();
        }
        return 0;
    case WM_MOVE:
        if (grab_held)
            clip_to_client();
        return 0;
    case WM_ACTIVATE:
        if (LOWORD(wp) == WA_INACTIVE) {
            int k;

            for (k = 0; k < K_MAX; k++)
                if (down[k]) {
                    down[k] = 0;
                    push_simple(EV_KEYUP, k, 0);
                }
            if (grab_held) {
                hold_pointer(0);
                grab_resume = grab_on;
            }
        } else if (grab_on && !grab_held && LOWORD(wp) == WA_ACTIVE) {
            /* back by Alt+Tab: take the pointer at once; by a click: on the next click
             * in the window, so a click on the title bar can still move the window */
            hold_pointer(1);
            grab_resume = 0;
        }
        return 0;
    case WM_SETCURSOR:
        if (grab_held && LOWORD(lp) == HTCLIENT) {
            SetCursor(NULL);
            return TRUE;
        }
        break;
    case WM_SYSKEYDOWN:
        if (wp == VK_RETURN && (lp & (1L << 29))) {     /* Alt+Enter */
            if (!(lp & (1L << 30)))
                set_fullscreen(!fullscreen);
            return 0;
        }
        if (wp == VK_F4 && (lp & (1L << 29)))
            break;  /* Alt+F4 closes */
        /* F10 and Alt+key: no menu */
        /* fall through */
    case WM_KEYDOWN: {
        int k;

        if (wp == VK_F11) {
            if (!(lp & (1L << 30)))
                set_fullscreen(!fullscreen);
            return 0;
        }
        k = map_key(wp);
        if (k >= 0) {
            down[k] = 1;
            push_simple(EV_KEYDOWN, k, 0);
        }
        return 0;
    }
    case WM_SYSKEYUP:
    case WM_KEYUP: {
        int k = map_key(wp);

        if (k >= 0) {
            down[k] = 0;
            push_simple(EV_KEYUP, k, 0);
        }
        return 0;
    }
    case WM_SYSCHAR:
        return 0;   /* no beep for Alt+key */
    case WM_SYSCOMMAND:
        if ((wp & 0xfff0) == SC_KEYMENU)
            return 0;
        break;
    case WM_LBUTTONDOWN: button(EV_BUTTONDOWN, 1); return 0;
    case WM_LBUTTONUP: button(EV_BUTTONUP, 1); return 0;
    case WM_MBUTTONDOWN: button(EV_BUTTONDOWN, 2); return 0;
    case WM_MBUTTONUP: button(EV_BUTTONUP, 2); return 0;
    case WM_RBUTTONDOWN: button(EV_BUTTONDOWN, 3); return 0;
    case WM_RBUTTONUP: button(EV_BUTTONUP, 3); return 0;
    case WM_MOUSEWHEEL: {
        int b = GET_WHEEL_DELTA_WPARAM(wp) > 0 ? 4 : 5;

        push_simple(EV_BUTTONDOWN, 0, b);
        push_simple(EV_BUTTONUP, 0, b);
        return 0;
    }
    case WM_INPUT: {
        RAWINPUT ri;
        UINT size = sizeof(ri);

        if (grab_held &&
            GetRawInputData((HRAWINPUT)lp, RID_INPUT, &ri, &size, sizeof(RAWINPUTHEADER)) !=
                (UINT)-1 &&
            ri.header.dwType == RIM_TYPEMOUSE) {
            if (ri.data.mouse.usFlags & MOUSE_MOVE_ABSOLUTE) {
                raw_absolute = 1;
            } else {
                motion_dx += ri.data.mouse.lLastX;
                motion_dy += ri.data.mouse.lLastY;
            }
        }
        break;  /* DefWindowProc cleans up */
    }
    case WM_MOUSEMOVE:
        /* absolute pointing devices: motion from the window centre, then back to it,
         * as the X11 layer does */
        if (grab_held && raw_absolute) {
            POINT c;
            int dx = (short)LOWORD(lp) - win_w / 2, dy = (short)HIWORD(lp) - win_h / 2;

            if (dx != 0 || dy != 0) {
                motion_dx += dx;
                motion_dy += dy;
                c.x = win_w / 2;
                c.y = win_h / 2;
                ClientToScreen(win, &c);
                SetCursorPos(c.x, c.y);
            }
        }
        return 0;
    case WM_ERASEBKGND:
        return 1;
    default:
        break;
    }
    return DefWindowProc(h, msg, wp, lp);
}

/* ---- window and GL context ------------------------------------------------- */

int plat_open(const struct plat_config *cfg)
{
    static const char cls_name[] = "WaferDeep";
    PIXELFORMATDESCRIPTOR pfd;
    WNDCLASSA wc;
    HINSTANCE inst = GetModuleHandle(NULL);
    DWORD style = WS_OVERLAPPEDWINDOW;
    RECT r;
    int fmt;

    SetProcessDPIAware();   /* the window is as many pixels as asked for */
    timeBeginPeriod(1);     /* Sleep() to the millisecond for the frame cap */
    memset(&wc, 0, sizeof(wc));
    wc.style = CS_OWNDC | CS_HREDRAW | CS_VREDRAW;
    wc.lpfnWndProc = wndproc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursor(NULL, IDC_ARROW);
    wc.hIcon = LoadIcon(NULL, IDI_APPLICATION);
    wc.lpszClassName = cls_name;
    if (!RegisterClassA(&wc)) {
        fprintf(stderr, "cannot register the window class\n");
        return -1;
    }
    r.left = 0;
    r.top = 0;
    r.right = cfg->width;
    r.bottom = cfg->height;
    AdjustWindowRect(&r, style, FALSE);
    win_w = cfg->width;
    win_h = cfg->height;
    win = CreateWindowA(cls_name, cfg->title, style, CW_USEDEFAULT, CW_USEDEFAULT,
                        r.right - r.left, r.bottom - r.top, NULL, NULL, inst, NULL);
    if (win == NULL) {
        fprintf(stderr, "cannot create the window\n");
        return -1;
    }
    hdc = GetDC(win);
    memset(&pfd, 0, sizeof(pfd));
    pfd.nSize = sizeof(pfd);
    pfd.nVersion = 1;
    pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER;
    pfd.iPixelType = PFD_TYPE_RGBA;
    pfd.cColorBits = 24;
    pfd.cDepthBits = 24;
    pfd.iLayerType = PFD_MAIN_PLANE;
    fmt = ChoosePixelFormat(hdc, &pfd);
    if (fmt == 0 || !SetPixelFormat(hdc, fmt, &pfd)) {
        fprintf(stderr, "no double-buffered RGB pixel format with a depth buffer\n");
        return -1;
    }
    ctx = wglCreateContext(hdc);
    if (ctx == NULL || !wglMakeCurrent(hdc, ctx)) {
        fprintf(stderr, "cannot activate a WGL context\n");
        return -1;
    }
    ShowWindow(win, SW_SHOW);
    if (cfg->fullscreen)
        set_fullscreen(1);
    SetForegroundWindow(win);
    SetFocus(win);
    return 0;
}

void plat_close(void)
{
    if (win == NULL)
        return;
    plat_grab(0);
    wglMakeCurrent(NULL, NULL);
    if (ctx)
        wglDeleteContext(ctx);
    ReleaseDC(win, hdc);
    DestroyWindow(win);
    win = NULL;
    timeEndPeriod(1);
}

void plat_swap(void)
{
    SwapBuffers(hdc);
}

int plat_poll(struct plat_event *ev)
{
    MSG msg;

    while (PeekMessage(&msg, NULL, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_QUIT) {
            push_simple(EV_QUIT, 0, 0);
            break;
        }
        TranslateMessage(&msg);
        DispatchMessage(&msg);
    }
    if (evq_head != evq_tail) {
        *ev = evq[evq_head];
        evq_head = (evq_head + 1) % EVQ;
        return 1;
    }
    if (motion_dx || motion_dy) {
        memset(ev, 0, sizeof(*ev));
        ev->type = EV_MOTION;
        ev->dx = motion_dx;
        ev->dy = motion_dy;
        motion_dx = motion_dy = 0;
        return 1;
    }
    return 0;
}

/* ---- sound: WinMM waveOut, a pool of blocks queued to the device ----------- */

#define AUDIO_BLOCKS 48
#define AUDIO_BLOCK 1024    /* samples; the game writes at most 512 at a time */

static HWAVEOUT wave;
static WAVEHDR wave_hdr[AUDIO_BLOCKS];
static short wave_buf[AUDIO_BLOCKS][AUDIO_BLOCK];

int plat_audio_open(int rate)
{
    WAVEFORMATEX wf;
    int i;

    memset(&wf, 0, sizeof(wf));
    wf.wFormatTag = WAVE_FORMAT_PCM;
    wf.nChannels = 1;
    wf.nSamplesPerSec = (DWORD)rate;
    wf.wBitsPerSample = 16;
    wf.nBlockAlign = 2;
    wf.nAvgBytesPerSec = (DWORD)rate * 2;
    if (waveOutOpen(&wave, WAVE_MAPPER, &wf, 0, 0, CALLBACK_NULL) != MMSYSERR_NOERROR) {
        wave = NULL;
        return 0;
    }
    memset(wave_hdr, 0, sizeof(wave_hdr));
    for (i = 0; i < AUDIO_BLOCKS; i++) {
        wave_hdr[i].lpData = (LPSTR)wave_buf[i];
        wave_hdr[i].dwBufferLength = sizeof(wave_buf[i]);
        waveOutPrepareHeader(wave, &wave_hdr[i], sizeof(WAVEHDR));
        wave_hdr[i].dwFlags |= WHDR_DONE;  /* free */
    }
    return rate;
}

int plat_audio_queued(void)
{
    int i, queued = 0;

    if (wave == NULL)
        return -1;
    for (i = 0; i < AUDIO_BLOCKS; i++)
        if (!(wave_hdr[i].dwFlags & WHDR_DONE))
            queued += (int)(wave_hdr[i].dwBufferLength / sizeof(short));
    return queued;
}

void plat_audio_write(const short *pcm, int n)
{
    while (wave != NULL && n > 0) {
        int i, m = n > AUDIO_BLOCK ? AUDIO_BLOCK : n;

        for (i = 0; i < AUDIO_BLOCKS && !(wave_hdr[i].dwFlags & WHDR_DONE); i++)
            ;
        if (i == AUDIO_BLOCKS)
            return;     /* all queued: drop, never block */
        memcpy(wave_buf[i], pcm, (size_t)m * sizeof(*pcm));
        wave_hdr[i].dwBufferLength = (DWORD)m * sizeof(*pcm);
        wave_hdr[i].dwFlags &= ~(DWORD)WHDR_DONE;
        if (waveOutWrite(wave, &wave_hdr[i], sizeof(WAVEHDR)) != MMSYSERR_NOERROR)
            wave_hdr[i].dwFlags |= WHDR_DONE;
        pcm += m;
        n -= m;
    }
}

void plat_audio_close(void)
{
    int i;

    if (wave == NULL)
        return;
    waveOutReset(wave);
    for (i = 0; i < AUDIO_BLOCKS; i++)
        waveOutUnprepareHeader(wave, &wave_hdr[i], sizeof(WAVEHDR));
    waveOutClose(wave);
    wave = NULL;
}

/* A GUI program has no console: started from one, write there; started from
 * Explorer, the output goes nowhere. Redirected output is left alone. */
static void attach_console(void)
{
    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);

    if (out != NULL && out != INVALID_HANDLE_VALUE && GetFileType(out) != FILE_TYPE_UNKNOWN)
        return;
    if (!AttachConsole(ATTACH_PARENT_PROCESS))
        return;
    freopen("CONOUT$", "w", stdout);
    freopen("CONOUT$", "w", stderr);
}

int main(int argc, char **argv)
{
    attach_console();
    return game_main(argc, argv);
}
