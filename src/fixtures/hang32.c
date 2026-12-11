/*
 * HANG32 - Win32 window whose window procedure stops returning.
 *
 * Usage: HANG32.EXE [delay_s [hold_s]]
 *
 * The window has a button (ID 101) and an edit control (ID 102). After
 * delay_s seconds (default: never by timer), or when the button is
 * pressed, the window procedure sleeps for hold_s seconds (default:
 * without end) and does not return in that time. Only this window is
 * affected: the thread sleeps outside USER, so Win16Mutex stays free.
 *
 * The static control (ID 103) names the state: "waiting", "holding",
 * "released".
 */
#include <windows.h>

#define ID_BUTTON   101
#define ID_EDIT     102
#define ID_STATE    103
#define TIMER_START 1

static DWORD s_delay_ms;
static DWORD s_hold_ms;
static BOOL  s_timer;
static BOOL  s_forever = TRUE;

/* Reads a decimal number at *pp and moves *pp behind it. */
static BOOL next_number(const char **pp, DWORD *out)
{
    const char *p = *pp;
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

static void hold(HWND hwnd)
{
    DWORD start = GetTickCount();

    SetDlgItemTextA(hwnd, ID_STATE, "holding");
    UpdateWindow(GetDlgItem(hwnd, ID_STATE));
    while (s_forever || GetTickCount() - start < s_hold_ms) {
        Sleep(100);
    }
    SetDlgItemTextA(hwnd, ID_STATE, "released");
}

static LRESULT CALLBACK wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    HINSTANCE inst;

    switch (msg) {
    case WM_CREATE:
        inst = ((CREATESTRUCTA *)lp)->hInstance;
        CreateWindowA("BUTTON", "Hang", WS_CHILD | WS_VISIBLE | BS_PUSHBUTTON,
                      8, 8, 80, 24, hwnd, (HMENU)ID_BUTTON, inst, NULL);
        CreateWindowExA(WS_EX_CLIENTEDGE, "EDIT", "edit text",
                        WS_CHILD | WS_VISIBLE | ES_AUTOHSCROLL,
                        96, 8, 150, 24, hwnd, (HMENU)ID_EDIT, inst, NULL);
        CreateWindowA("STATIC", "waiting", WS_CHILD | WS_VISIBLE,
                      8, 40, 238, 20, hwnd, (HMENU)ID_STATE, inst, NULL);
        if (s_timer) {
            SetTimer(hwnd, TIMER_START, s_delay_ms ? s_delay_ms : 1, NULL);
        }
        return 0;
    case WM_TIMER:
        KillTimer(hwnd, TIMER_START);
        hold(hwnd);
        return 0;
    case WM_COMMAND:
        if (LOWORD(wp) == ID_BUTTON && HIWORD(wp) == BN_CLICKED) {
            hold(hwnd);
        }
        return 0;
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcA(hwnd, msg, wp, lp);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    WNDCLASSA wc;
    HWND hwnd;
    MSG msg;
    DWORD v;
    const char *p = cmd;

    (void)prev;
    if (next_number(&p, &v)) {
        s_timer = TRUE;
        s_delay_ms = v * 1000;
        if (next_number(&p, &v)) {
            s_hold_ms = v * 1000;
            s_forever = FALSE;
        }
    }

    wc.style = 0;
    wc.lpfnWndProc = wnd_proc;
    wc.cbClsExtra = 0;
    wc.cbWndExtra = 0;
    wc.hInstance = inst;
    wc.hIcon = LoadIconA(NULL, IDI_APPLICATION);
    wc.hCursor = LoadCursorA(NULL, IDC_ARROW);
    wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.lpszMenuName = NULL;
    wc.lpszClassName = "Hang32";
    if (!RegisterClassA(&wc)) {
        return 1;
    }
    hwnd = CreateWindowA("Hang32", "HANG32", WS_OVERLAPPEDWINDOW,
                         300, 40, 270, 110, NULL, NULL, inst, NULL);
    if (!hwnd) {
        return 1;
    }
    ShowWindow(hwnd, show);
    UpdateWindow(hwnd);
    while (GetMessageA(&msg, NULL, 0, 0)) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    return (int)msg.wParam;
}
