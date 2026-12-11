/*
 * HANG16 - 16-bit Windows task that stops yielding.
 *
 * Usage: HANG16.EXE [delay_s [hold_s]]
 *
 * The task shows a window, waits delay_s seconds (default 0) and then
 * runs a loop that calls no yielding function for hold_s seconds
 * (default: without end). A 16-bit task owns Win16Mutex while it runs,
 * so for that time every thread that enters USER or GDI blocks. After
 * hold_s the task returns to its message loop and exits.
 *
 * The window text names the state: "waiting", "holding", "released".
 */
#include <windows.h>

#define TIMER_START 1
#define TIMER_EXIT  2

static DWORD s_delay_ms;
static DWORD s_hold_ms;
static BOOL  s_forever = TRUE;
static const char *s_state = "waiting";

static void set_state(HWND hwnd, const char *state)
{
    s_state = state;
    InvalidateRect(hwnd, NULL, TRUE);
    UpdateWindow(hwnd);
}

/* Reads a decimal number at *pp and moves *pp behind it. */
static BOOL next_number(LPSTR *pp, DWORD *out)
{
    LPSTR p = *pp;
    DWORD v = 0;

    while (*p == ' ' || *p == '\t') {
        p++;
    }
    if (*p < '0' || *p > '9') {
        return FALSE;
    }
    while (*p >= '0' && *p <= '9') {
        v = v * 10 + (DWORD)(*p - '0');
        p++;
    }
    *pp = p;
    *out = v;
    return TRUE;
}

static void hold(void)
{
    DWORD start = GetTickCount();

    /* GetTickCount does not yield. */
    while (s_forever || GetTickCount() - start < s_hold_ms) {
    }
}

LRESULT CALLBACK __export wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_CREATE:
        SetTimer(hwnd, TIMER_START, s_delay_ms ? (UINT)s_delay_ms : 1, NULL);
        return 0;
    case WM_TIMER:
        if (wp == TIMER_START) {
            KillTimer(hwnd, TIMER_START);
            set_state(hwnd, "holding");
            hold();
            set_state(hwnd, "released");
            SetTimer(hwnd, TIMER_EXIT, 3000, NULL);
        } else {
            KillTimer(hwnd, TIMER_EXIT);
            DestroyWindow(hwnd);
        }
        return 0;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(hwnd, &ps);

        TextOut(dc, 8, 8, s_state, lstrlen(s_state));
        EndPaint(hwnd, &ps);
        return 0;
    }
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProc(hwnd, msg, wp, lp);
}

int PASCAL WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    WNDCLASS wc;
    HWND hwnd;
    MSG msg;
    DWORD v;

    if (next_number(&cmd, &v)) {
        s_delay_ms = v * 1000;
        if (next_number(&cmd, &v)) {
            s_hold_ms = v * 1000;
            s_forever = FALSE;
        }
    }

    if (!prev) {
        wc.style = 0;
        wc.lpfnWndProc = wnd_proc;
        wc.cbClsExtra = 0;
        wc.cbWndExtra = 0;
        wc.hInstance = inst;
        wc.hIcon = LoadIcon(NULL, IDI_APPLICATION);
        wc.hCursor = LoadCursor(NULL, IDC_ARROW);
        wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
        wc.lpszMenuName = NULL;
        wc.lpszClassName = "Hang16";
        if (!RegisterClass(&wc)) {
            return 1;
        }
    }
    hwnd = CreateWindow("Hang16", "HANG16", WS_OVERLAPPEDWINDOW,
                        40, 40, 220, 90, NULL, NULL, inst, NULL);
    if (!hwnd) {
        return 1;
    }
    ShowWindow(hwnd, show);
    UpdateWindow(hwnd);
    while (GetMessage(&msg, NULL, 0, 0)) {
        TranslateMessage(&msg);
        DispatchMessage(&msg);
    }
    return (int)msg.wParam;
}
