/* wintest: the Windows-side guest program of the x86 display matrix (display_matrix.py), run on the
 * ReactOS live CD from a floppy. Like kmstest.c for Linux it draws the 16 CGA colour bars across the
 * whole screen (a topmost popup window, no cursor) in the mode the system starts in and in each mode
 * of MODES that the display driver lists, switching with ChangeDisplaySettings, and says so on COM1;
 * after each "ready" line it waits for a line from the harness (the screendump and the VNC frame).
 *
 *   DISPLAYTEST win device=<adapter string, spaces as _> modes=<WxHxBPP,...>
 *   DISPLAYTEST phase=win<N> want=<cur|WxHxBPP> w=<W> h=<H> bpp=<BPP> set=<cur|absent|result> ready
 *
 * w, h and bpp are the mode in use when the bars are up; result is ChangeDisplaySettings's
 * (0 DISP_CHANGE_SUCCESSFUL, negative DISP_CHANGE_* on failure); absent: the driver doesn't list it.
 *   DISPLAYTEST done
 *
 * Built with mingw-w64 (i686) by build-guests.sh; only kernel32, user32 and gdi32.
 */
#include <windows.h>
#include <string.h>

static const COLORREF CGA[16] = {
    RGB(0x00, 0x00, 0x00), RGB(0x00, 0x00, 0xAA), RGB(0x00, 0xAA, 0x00), RGB(0x00, 0xAA, 0xAA),
    RGB(0xAA, 0x00, 0x00), RGB(0xAA, 0x00, 0xAA), RGB(0xAA, 0x55, 0x00), RGB(0xAA, 0xAA, 0xAA),
    RGB(0x55, 0x55, 0x55), RGB(0x55, 0x55, 0xFF), RGB(0x55, 0xFF, 0x55), RGB(0x55, 0xFF, 0xFF),
    RGB(0xFF, 0x55, 0x55), RGB(0xFF, 0x55, 0xFF), RGB(0xFF, 0xFF, 0x55), RGB(0xFF, 0xFF, 0xFF),
};

/* The modes tried after the one the system starts in: 640x480, 800x600 at 16 bits, 1024x768 and
 * 1280x1024; bpp 0 is the deepest the driver lists at that size (the Cirrus has no 32 bits) */
static const struct { int w, h, bpp; } MODES[] = {
    {640, 480, 0}, {800, 600, 16}, {1024, 768, 0}, {1280, 1024, 0},
};
#define NMODES (sizeof(MODES) / sizeof(MODES[0]))
#define WM_SETMODE (WM_APP + 1)

static HANDLE com = INVALID_HANDLE_VALUE;
static HWND win;

static void say(const char *s)
{
    DWORD n;
    if (com != INVALID_HANDLE_VALUE)
        WriteFile(com, s, lstrlenA(s), &n, NULL);
}

/* One line from the harness (anything up to a newline) */
static void wait_line(void)
{
    char c;
    DWORD n;
    if (com == INVALID_HANDLE_VALUE) {
        Sleep(3000);
        return;
    }
    for (;;) {
        if (!ReadFile(com, &c, 1, &n, NULL))
            return;
        if (n == 1 && c == '\n')
            return;
    }
}

static void current(int *w, int *h, int *bpp)
{
    DEVMODEA dm;
    ZeroMemory(&dm, sizeof dm);
    dm.dmSize = sizeof dm;
    EnumDisplaySettingsA(NULL, ENUM_CURRENT_SETTINGS, &dm);
    *w = dm.dmPelsWidth;
    *h = dm.dmPelsHeight;
    *bpp = dm.dmBitsPerPel;
}

/* The bits per pixel the driver lists w x h with: bpp itself, or with 0 the deepest; 0 if not listed */
static int listed(int w, int h, int bpp)
{
    DEVMODEA dm;
    DWORD i;
    int best = 0;
    ZeroMemory(&dm, sizeof dm);
    dm.dmSize = sizeof dm;
    for (i = 0; EnumDisplaySettingsA(NULL, i, &dm); i++)
        if ((int)dm.dmPelsWidth == w && (int)dm.dmPelsHeight == h
            && (bpp ? (int)dm.dmBitsPerPel == bpp : (int)dm.dmBitsPerPel > best))
            best = dm.dmBitsPerPel;
    return best;
}

static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_PAINT: {
        PAINTSTRUCT ps;
        RECT rc, bar;
        int i, bw;
        HDC dc = BeginPaint(hwnd, &ps);
        GetClientRect(hwnd, &rc);
        bw = rc.right / 16;
        for (i = 0; i < 16; i++) {
            HBRUSH b = CreateSolidBrush(CGA[i]);
            SetRect(&bar, i * bw, 0, i == 15 ? rc.right : (i + 1) * bw, rc.bottom);
            FillRect(dc, &bar, b);
            DeleteObject(b);
        }
        EndPaint(hwnd, &ps);
        return 0;
    }
    case WM_SETCURSOR:
        SetCursor(NULL);
        return TRUE;
    case WM_ERASEBKGND:
        return 1;
    case WM_SETMODE: {
        /* wp: index into MODES, lp: bits per pixel; returns the ChangeDisplaySettings result */
        DEVMODEA dm;
        LONG r;
        int w, h, bpp;
        ZeroMemory(&dm, sizeof dm);
        dm.dmSize = sizeof dm;
        dm.dmPelsWidth = MODES[wp].w;
        dm.dmPelsHeight = MODES[wp].h;
        dm.dmBitsPerPel = (DWORD)lp;
        dm.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_BITSPERPEL;
        r = ChangeDisplaySettingsA(&dm, CDS_FULLSCREEN);
        current(&w, &h, &bpp);
        SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, w, h, SWP_SHOWWINDOW);
        InvalidateRect(hwnd, NULL, TRUE);
        UpdateWindow(hwnd);
        return r;
    }
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcA(hwnd, msg, wp, lp);
}

static void phase(int n, int k, int kbpp, const char *set)
{
    char s[160], want[32];
    int w, h, bpp;
    GdiFlush();
    Sleep(1000); /* the redraw reaching the frame buffer, the display update reaching QEMU's surface */
    current(&w, &h, &bpp);
    if (k < 0)
        lstrcpyA(want, "cur");
    else
        wsprintfA(want, "%dx%dx%d", MODES[k].w, MODES[k].h, kbpp);
    wsprintfA(s, "DISPLAYTEST phase=win%d want=%s w=%d h=%d bpp=%d set=%s ready\r\n", n, want, w, h, bpp, set);
    say(s);
    wait_line();
}

static DWORD WINAPI script(LPVOID arg)
{
    char s[1024], dev[128];
    DISPLAY_DEVICEA dd;
    DEVMODEA dm;
    DWORD i;
    int k, n = 0, len;
    (void)arg;

    ZeroMemory(&dd, sizeof dd);
    dd.cb = sizeof dd;
    lstrcpyA(dev, "?");
    if (EnumDisplayDevicesA(NULL, 0, &dd, 0))
        lstrcpynA(dev, dd.DeviceString, sizeof dev);
    for (k = 0; dev[k]; k++)
        if (dev[k] == ' ')
            dev[k] = '_';
    len = wsprintfA(s, "DISPLAYTEST win device=%s modes=", dev);
    ZeroMemory(&dm, sizeof dm);
    dm.dmSize = sizeof dm;
    for (i = 0; EnumDisplaySettingsA(NULL, i, &dm) && len < (int)sizeof s - 40; i++) {
        char m[32];
        wsprintfA(m, "%s%dx%dx%d", i ? "," : "", (int)dm.dmPelsWidth, (int)dm.dmPelsHeight, (int)dm.dmBitsPerPel);
        if (!i || !strstr(s, m + 1))
            len += wsprintfA(s + len, "%s", m);
    }
    lstrcatA(s, "\r\n");
    say(s);

    phase(n++, -1, 0, "cur");
    for (k = 0; k < (int)NMODES; k++) {
        int bpp = listed(MODES[k].w, MODES[k].h, MODES[k].bpp);
        if (!bpp) {
            wsprintfA(s, "DISPLAYTEST phase=win%d want=%dx%dx%d set=absent ready\r\n", n++, MODES[k].w,
                      MODES[k].h, MODES[k].bpp);
            say(s);
            wait_line();
            continue;
        }
        wsprintfA(s, "%ld", (long)SendMessageA(win, WM_SETMODE, k, bpp));
        phase(n++, k, bpp, s);
    }
    ChangeDisplaySettingsA(NULL, 0);
    say("DISPLAYTEST done\r\n");
    PostMessageA(win, WM_CLOSE, 0, 0);
    return 0;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    WNDCLASSA wc;
    MSG msg;
    int w, h, bpp;
    COMMTIMEOUTS to = {0};
    (void)prev, (void)cmd, (void)show;

    com = CreateFileA("\\\\.\\COM1", GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL);
    if (com != INVALID_HANDLE_VALUE) {
        DCB dcb;
        ZeroMemory(&dcb, sizeof dcb);
        dcb.DCBlength = sizeof dcb;
        if (GetCommState(com, &dcb)) {
            dcb.BaudRate = CBR_115200;
            dcb.ByteSize = 8;
            dcb.Parity = NOPARITY;
            dcb.StopBits = ONESTOPBIT;
            dcb.fOutxCtsFlow = dcb.fOutxDsrFlow = FALSE;
            dcb.fDtrControl = DTR_CONTROL_ENABLE;
            dcb.fRtsControl = RTS_CONTROL_ENABLE;
            SetCommState(com, &dcb);
        }
        SetCommTimeouts(com, &to); /* all zero: ReadFile waits for its byte */
    }

    ZeroMemory(&wc, sizeof wc);
    wc.lpfnWndProc = proc;
    wc.hInstance = inst;
    wc.lpszClassName = "wshdisptest";
    RegisterClassA(&wc);
    current(&w, &h, &bpp);
    win = CreateWindowExA(WS_EX_TOPMOST, wc.lpszClassName, "wintest", WS_POPUP | WS_VISIBLE, 0, 0, w, h,
                          NULL, NULL, inst, NULL);
    ShowCursor(FALSE);
    SetForegroundWindow(win);
    UpdateWindow(win);
    CloseHandle(CreateThread(NULL, 0, script, NULL, 0, NULL));
    while (GetMessageA(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    return 0;
}
