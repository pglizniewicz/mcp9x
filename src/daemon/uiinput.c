/*
 * uiinput.c - screen capture and synthetic input (docs/PROTOCOL.md,
 * UI_CAPTURE, UI_INPUT, UI_TYPE_TEXT). They run on the ui worker.
 */
#include "mcp9x.h"

#define MAX_EVENTS    256
#define MAX_DELAY_MS  2000
#define MAX_TYPE_TEXT 4096

/* ---- UI_CAPTURE ------------------------------------------------------ */

static int same_pixel(const u8 *a, const u8 *b)
{
    return a[0] == b[0] && a[1] == b[1] && a[2] == b[2];
}

/*
 * Appends one row of w pixels (3 bytes each) in the run-length coding of
 * the protocol. The coded row is never longer than 4 bytes per pixel.
 */
static void encode_row(Buf *out, const u8 *row, u32 w)
{
    u8 *start = buf_extend(out, w * 4 + 4);
    u8 *dst = start;
    u32 i = 0;

    if (!start) {
        return;
    }
    while (i < w) {
        const u8 *p = row + i * 3;
        u32 run = 1;

        while (i + run < w && run < 129 && same_pixel(p, p + run * 3)) {
            run++;
        }
        if (run >= 2) {
            *dst++ = (u8)(run + 126);
            *dst++ = p[0];
            *dst++ = p[1];
            *dst++ = p[2];
            i += run;
        } else {
            u8 *control = dst++;
            u32 n = 0;

            while (i < w && n < 128) {
                p = row + i * 3;
                if (i + 1 < w && same_pixel(p, p + 3)) {
                    break;
                }
                *dst++ = p[0];
                *dst++ = p[1];
                *dst++ = p[2];
                i++;
                n++;
            }
            *control = (u8)(n - 1);
        }
    }
    out->len -= (u32)((start + w * 4 + 4) - dst);
}

void ui_capture(Job *job)
{
    BITMAPINFO bi;
    Reader r;
    HWND hwnd;
    HDC src, mem = NULL;
    HBITMAP bmp = NULL;
    HGDIOBJ old = NULL;
    RECT rc;
    void *bits = NULL;
    u32 w, h, stride, y;
    u8 client;
    int ok = 0;

    rd_init(&r, job->in, job->in_len);
    hwnd = (HWND)rd_u32(&r);
    client = rd_u8(&r);
    if (r.failed || (hwnd && !IsWindow(hwnd))) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!hwnd) {
        src = GetDC(NULL);
        rc.left = rc.top = 0;
        rc.right = GetSystemMetrics(SM_CXSCREEN);
        rc.bottom = GetSystemMetrics(SM_CYSCREEN);
    } else if (client) {
        src = GetDC(hwnd);
        GetClientRect(hwnd, &rc);
    } else {
        src = GetWindowDC(hwnd);
        GetWindowRect(hwnd, &rc);
        rc.right -= rc.left;
        rc.bottom -= rc.top;
    }
    if (!src) {
        job_fail_win32(job, GetLastError());
        return;
    }
    if (rc.right <= 0 || rc.bottom <= 0 || rc.right > 4096 || rc.bottom > 4096) {
        ReleaseDC(hwnd, src);
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    w = (u32)rc.right;
    h = (u32)rc.bottom;
    stride = (w * 3 + 3) & ~3UL;

    mem_zero(&bi, sizeof(bi));
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = (LONG)w;
    bi.bmiHeader.biHeight = (LONG)h;        /* rows from the bottom */
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 24;
    bi.bmiHeader.biCompression = BI_RGB;
    mem = CreateCompatibleDC(src);
    if (mem) {
        bmp = CreateDIBSection(mem, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    }
    if (bmp && bits) {
        old = SelectObject(mem, bmp);
        ok = BitBlt(mem, 0, 0, (int)w, (int)h, src, 0, 0, SRCCOPY);
        GdiFlush();
    }
    if (ok) {
        buf_u32(&job->out, w);
        buf_u32(&job->out, h);
        buf_u8(&job->out, 1);
        for (y = 0; y < h && !job->out.failed; y++) {
            encode_row(&job->out, (const u8 *)bits + (h - 1 - y) * stride, w);
        }
    } else {
        job_fail_win32(job, GetLastError());
    }
    if (old) {
        SelectObject(mem, old);
    }
    if (bmp) {
        DeleteObject(bmp);
    }
    if (mem) {
        DeleteDC(mem);
    }
    ReleaseDC(hwnd, src);
}

/* ---- UI_INPUT -------------------------------------------------------- */

static void key_event(UINT vk, UINT scan, int up, int extended)
{
    DWORD flags = 0;

    if (up) {
        flags |= KEYEVENTF_KEYUP;
    }
    if (extended) {
        flags |= KEYEVENTF_EXTENDEDKEY;
    }
    if (scan == 0) {
        scan = MapVirtualKeyA(vk, 0);
    }
    keybd_event((BYTE)vk, (BYTE)scan, flags, 0);
}

void ui_input(Job *job)
{
    static const DWORD down[3] = { MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_RIGHTDOWN,
                                   MOUSEEVENTF_MIDDLEDOWN };
    static const DWORD up[3] = { MOUSEEVENTF_LEFTUP, MOUSEEVENTF_RIGHTUP, MOUSEEVENTF_MIDDLEUP };
    Reader r;
    u16 count, i;
    int cx = GetSystemMetrics(SM_CXSCREEN);
    int cy = GetSystemMetrics(SM_CYSCREEN);

    rd_init(&r, job->in, job->in_len);
    count = rd_u16(&r);
    if (r.failed || count > MAX_EVENTS || r.left != (u32)count * 12) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* The whole list is checked before the first event is played. A move
       to a point outside the screen is refused here: skipped in the middle
       of a list, it would let the click after it go to another place. */
    for (i = 0; i < count; i++) {
        const u8 *e = job->in + 2 + (u32)i * 12;
        u8 kind = e[0];
        u16 code = get_u16(e + 2);

        if (kind > MCP9X_UI_IN_DELAY || (kind == MCP9X_UI_IN_KEY && (code == 0 || code > 255)) ||
            (kind == MCP9X_UI_IN_MOUSE_MOVE &&
             (cx <= 1 || cy <= 1 || get_u32(e + 4) >= (u32)cx || get_u32(e + 8) >= (u32)cy)) ||
            (kind == MCP9X_UI_IN_MOUSE_BUTTON && code > 2) ||
            (kind == MCP9X_UI_IN_DELAY && get_u32(e + 4) > MAX_DELAY_MS)) {
            job_fail(job, MCP9X_E_BAD_ARGS);
            return;
        }
    }
    for (i = 0; i < count; i++) {
        u8 kind = rd_u8(&r);
        u8 flags = rd_u8(&r);
        u16 code = rd_u16(&r);
        u32 a = rd_u32(&r);
        u32 b = rd_u32(&r);

        switch (kind) {
        case MCP9X_UI_IN_KEY:
            key_event(code, a, flags & MCP9X_UI_IN_KEY_UP, flags & MCP9X_UI_IN_KEY_EXTENDED);
            break;
        case MCP9X_UI_IN_MOUSE_MOVE:
            /* Absolute coordinates are 0 to 65535 over the screen; the
               check above has made sure that the point is on it. */
            mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE,
                        (a * 65535UL + (u32)(cx - 1) / 2) / (u32)(cx - 1),
                        (b * 65535UL + (u32)(cy - 1) / 2) / (u32)(cy - 1), 0, 0);
            break;
        case MCP9X_UI_IN_MOUSE_BUTTON:
            mouse_event((flags & 1) ? up[code] : down[code], 0, 0, 0, 0);
            break;
        default:
            Sleep(a);
            break;
        }
    }
}

/* ---- UI_TYPE_TEXT ---------------------------------------------------- */

/* The window with the keyboard focus in the foreground thread. */
static HWND focus_window(void)
{
    HWND fg = GetForegroundWindow();
    HWND focus = NULL;
    DWORD tid, self = GetCurrentThreadId();

    if (!fg) {
        return NULL;
    }
    tid = GetWindowThreadProcessId(fg, NULL);
    if (tid && tid != self && AttachThreadInput(self, tid, TRUE)) {
        focus = GetFocus();
        AttachThreadInput(self, tid, FALSE);
    }
    return focus ? focus : fg;
}

/* TRUE when the active layout has a key for the character. */
static int has_key(u8 ch)
{
    SHORT key = VkKeyScanA((char)ch);

    return key != -1 && !(HIBYTE(key) & ~7);
}

/*
 * A window reads a posted WM_CHAR before key events that are still in the
 * input queue. Measured on Windows 98 SE (docs/TESTING.md): the key "a",
 * played before four posted characters, arrived after them. One text
 * therefore goes one way only: as key events when the layout has a key
 * for every character, otherwise as posted characters.
 */
void ui_type_text(Job *job)
{
    Reader r;
    const u8 *text;
    u32 len, delay, i, typed = 0, posted = 0;
    int keys = 1;

    rd_init(&r, job->in, job->in_len);
    delay = rd_u32(&r);
    text = rd_blob(&r, &len);
    if (r.failed || r.left != 0 || len > MAX_TYPE_TEXT || delay > 500) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    for (i = 0; i < len && keys; i++) {
        keys = has_key((u8)(text[i] == '\n' ? '\r' : text[i]));
    }
    for (i = 0; i < len; i++) {
        u8 ch = text[i];

        if (ch == '\r' && i + 1 < len && text[i + 1] == '\n') {
            continue;
        }
        if (ch == '\n') {
            ch = '\r';
        }
        if (!keys) {
            HWND focus = focus_window();

            if (focus && PostMessageA(focus, WM_CHAR, ch, 1)) {
                posted++;
            }
        } else {
            SHORT key = VkKeyScanA((char)ch);
            UINT vk = LOBYTE(key);
            UINT mods = HIBYTE(key);

            if (mods & 1) {
                key_event(VK_SHIFT, 0, 0, 0);
            }
            if (mods & 2) {
                key_event(VK_CONTROL, 0, 0, 0);
            }
            if (mods & 4) {
                key_event(VK_MENU, 0, 0, 0);
            }
            key_event(vk, 0, 0, 0);
            key_event(vk, 0, 1, 0);
            if (mods & 4) {
                key_event(VK_MENU, 0, 1, 0);
            }
            if (mods & 2) {
                key_event(VK_CONTROL, 0, 1, 0);
            }
            if (mods & 1) {
                key_event(VK_SHIFT, 0, 1, 0);
            }
            typed++;
        }
        if (delay) {
            Sleep(delay);
        }
    }
    buf_u32(&job->out, typed);
    buf_u32(&job->out, posted);
}
