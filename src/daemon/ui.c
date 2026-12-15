/*
 * ui.c - window commands (docs/PROTOCOL.md, UI). They run on the ui
 * worker, the only thread of the daemon that sends window messages.
 *
 * Every message to a window goes through SendMessageTimeoutA with
 * SMTO_ABORTIFHUNG, so a window that does not answer costs one time limit
 * and not the worker. A held Win16Mutex is a different case: the call
 * does not return then, and the net thread answers for the worker
 * (net.c).
 */
#include "mcp9x.h"

#define MENUITEMINFO_SIZE_V4 44     /* cbSize of Windows 95 and NT 4.0 */
#define EM_GETLINE_MSG       0x00C4
#define MAX_HUNG             16
#define MAX_TREE_DEPTH       32
#define MAX_MENU_DEPTH       8

static UINT msg_timeout(u32 ms)
{
    if (ms == 0) {
        return 300;
    }
    return ms > 30000 ? 30000 : (UINT)ms;
}

/* Returns 1 when the window answered within the limit. */
static int send_timed(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp, UINT timeout, DWORD *result)
{
    DWORD res = 0;

    if (!SendMessageTimeoutA(hwnd, msg, wp, lp, SMTO_ABORTIFHUNG, timeout, &res)) {
        return 0;
    }
    if (result) {
        *result = res;
    }
    return 1;
}

static int lower(int ch)
{
    return (ch >= 'A' && ch <= 'Z') ? ch - 'A' + 'a' : ch;
}

/* Comparison without case for the ASCII letters. */
static int same_text(const char *a, const char *b)
{
    while (*a && *b) {
        if (lower((unsigned char)*a) != lower((unsigned char)*b)) {
            return 0;
        }
        a++;
        b++;
    }
    return *a == *b;
}

static int contains_text(const char *text, const char *part)
{
    for (; *text; text++) {
        const char *a = text, *b = part;

        while (*a && *b && lower((unsigned char)*a) == lower((unsigned char)*b)) {
            a++;
            b++;
        }
        if (*b == '\0') {
            return 1;
        }
    }
    return *part == '\0';
}

/* ---- UI_WINDOW_TREE ------------------------------------------------ */

typedef struct {
    Job  *job;
    u32   max_nodes;
    u32   count;
    u16   max_depth;
    u16   flags;
    u16   max_text;
    UINT  timeout;
    char  class_filter[96];
    char  text_filter[128];
    DWORD hung[MAX_HUNG];       /* threads that did not answer */
    int   nhung;
    int   truncated;
    char *text;                 /* max_text + 1 bytes */
} Tree;

static int thread_hung(const Tree *t, DWORD tid)
{
    int i;

    for (i = 0; i < t->nhung; i++) {
        if (t->hung[i] == tid) {
            return 1;
        }
    }
    return 0;
}

/* Appends the node of hwnd. Returns 0 when a filter left it out. */
static int tree_node(Tree *t, HWND hwnd, HWND parent, u16 depth)
{
    Buf *out = &t->job->out;
    char cls[128];
    RECT rc;
    DWORD pid = 0, tid;
    u16 flags = 0;
    u32 got = 0, style;
    int want_text;

    tid = GetWindowThreadProcessId(hwnd, &pid);
    cls[0] = '\0';
    GetClassNameA(hwnd, cls, sizeof(cls));
    if (depth == 0 && t->class_filter[0] && !same_text(cls, t->class_filter)) {
        return 0;
    }

    want_text = !(t->flags & MCP9X_UI_TREE_NO_TEXT) || (depth == 0 && t->text_filter[0]);
    t->text[0] = '\0';
    if (want_text) {
        if (thread_hung(t, tid)) {
            flags |= MCP9X_UI_NODE_HUNG;
        } else {
            DWORD n = 0;

            if (!send_timed(hwnd, WM_GETTEXT, (WPARAM)t->max_text + 1, (LPARAM)t->text,
                            t->timeout, &n)) {
                flags |= MCP9X_UI_NODE_HUNG;
                if (t->nhung < MAX_HUNG) {
                    t->hung[t->nhung++] = tid;
                }
                n = 0;
            }
            if (n >= t->max_text) {
                n = t->max_text;
                flags |= MCP9X_UI_NODE_TEXT_CUT;
            }
            t->text[n] = '\0';
            got = n;
        }
    }
    if (depth == 0 && t->text_filter[0] && !contains_text(t->text, t->text_filter)) {
        return 0;
    }
    if (t->flags & MCP9X_UI_TREE_NO_TEXT) {
        got = 0;
    }

    if (IsWindowVisible(hwnd)) {
        flags |= MCP9X_UI_NODE_VISIBLE;
    }
    if (IsWindowEnabled(hwnd)) {
        flags |= MCP9X_UI_NODE_ENABLED;
    }
    if (IsIconic(hwnd)) {
        flags |= MCP9X_UI_NODE_MINIMIZED;
    }
    if (IsZoomed(hwnd)) {
        flags |= MCP9X_UI_NODE_MAXIMIZED;
    }
    if (depth >= t->max_depth && GetWindow(hwnd, GW_CHILD)) {
        flags |= MCP9X_UI_NODE_MORE;
    }
    mem_zero(&rc, sizeof(rc));
    GetWindowRect(hwnd, &rc);

    style = (u32)GetWindowLongA(hwnd, GWL_STYLE);
    buf_u32(out, (u32)hwnd);
    buf_u32(out, (u32)parent);
    buf_u16(out, depth);
    buf_u16(out, flags);
    buf_u32(out, style);
    buf_u32(out, (u32)GetWindowLongA(hwnd, GWL_EXSTYLE));
    /* For a window that is not a child the value is its menu. */
    buf_u32(out, (style & WS_CHILD) ? (u32)GetDlgCtrlID(hwnd) : 0);
    buf_u32(out, pid);
    buf_u32(out, tid);
    buf_u32(out, (u32)rc.left);
    buf_u32(out, (u32)rc.top);
    buf_u32(out, (u32)rc.right);
    buf_u32(out, (u32)rc.bottom);
    buf_cstr(out, cls);
    buf_str(out, t->text, got);
    t->count++;
    return 1;
}

/* Lists first and its siblings, each followed by its children. */
static void tree_walk(Tree *t, HWND first, HWND parent, u16 depth)
{
    HWND hwnd = first;
    u32 guard = 0;

    while (hwnd && !t->truncated && guard++ < 8192) {
        HWND next = GetWindow(hwnd, GW_HWNDNEXT);

        if (!(t->flags & MCP9X_UI_TREE_VISIBLE_ONLY) || IsWindowVisible(hwnd)) {
            if (t->count >= t->max_nodes) {
                t->truncated = 1;
                break;
            }
            if (tree_node(t, hwnd, parent, depth) && depth < t->max_depth) {
                tree_walk(t, GetWindow(hwnd, GW_CHILD), hwnd, (u16)(depth + 1));
            }
        }
        hwnd = next;
    }
}

void ui_window_tree(Job *job)
{
    Tree t;
    Reader r;
    HWND root;

    mem_zero(&t, sizeof(t));
    t.job = job;
    rd_init(&r, job->in, job->in_len);
    root = (HWND)rd_u32(&r);
    t.max_depth = rd_u16(&r);
    t.flags = rd_u16(&r);
    t.max_nodes = rd_u32(&r);
    t.max_text = rd_u16(&r);
    t.timeout = msg_timeout(rd_u16(&r));
    rd_cstr(&r, t.class_filter, sizeof(t.class_filter));
    rd_cstr(&r, t.text_filter, sizeof(t.text_filter));
    if (r.failed || (root && !IsWindow(root))) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (t.max_depth > MAX_TREE_DEPTH) {
        t.max_depth = MAX_TREE_DEPTH;
    }
    if (t.max_nodes == 0) {
        t.max_nodes = 500;
    }
    if (t.max_text == 0) {
        t.max_text = 128;
    }
    t.text = (char *)mem_alloc((u32)t.max_text + 1);
    if (!t.text) {
        job_fail(job, MCP9X_E_TOO_LARGE);
        return;
    }
    buf_u32(&job->out, 0);
    buf_u8(&job->out, 0);
    tree_walk(&t, GetWindow(root ? root : GetDesktopWindow(), GW_CHILD), NULL, 0);
    mem_free(t.text);
    if (!job->out.failed) {
        buf_patch_u32(&job->out, 0, t.count);
        job->out.data[4] = (u8)t.truncated;
    }
}

/* ---- text ------------------------------------------------------------ */

void ui_get_text(Job *job)
{
    Reader r;
    HWND hwnd;
    UINT timeout;
    u32 max_bytes, at;
    DWORD full = 0, got = 0;
    u8 *dst;

    rd_init(&r, job->in, job->in_len);
    hwnd = (HWND)rd_u32(&r);
    timeout = msg_timeout(rd_u32(&r));
    max_bytes = rd_u32(&r);
    if (r.failed || !IsWindow(hwnd)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (max_bytes == 0) {
        max_bytes = 65536;
    }
    if (max_bytes > 0x100000UL) {
        max_bytes = 0x100000UL;
    }
    if (!send_timed(hwnd, WM_GETTEXTLENGTH, 0, 0, timeout, &full)) {
        job_fail(job, MCP9X_E_TIMEOUT);
        return;
    }
    if (full < max_bytes) {
        max_bytes = full;
    }
    buf_u32(&job->out, full);
    at = job->out.len;
    buf_u32(&job->out, 0);
    dst = buf_extend(&job->out, max_bytes + 1);
    if (!dst) {
        return;
    }
    dst[0] = 0;
    if (!send_timed(hwnd, WM_GETTEXT, (WPARAM)max_bytes + 1, (LPARAM)dst, timeout, &got)) {
        job_fail(job, MCP9X_E_TIMEOUT);
        return;
    }
    if (got > max_bytes) {
        got = max_bytes;
    }
    job->out.len -= max_bytes + 1 - got;
    buf_patch_u32(&job->out, at, got);
}

void ui_set_text(Job *job)
{
    Reader r;
    HWND hwnd;
    UINT timeout;
    const u8 *text;
    u32 len;
    DWORD result = 0;
    char *copy;

    rd_init(&r, job->in, job->in_len);
    hwnd = (HWND)rd_u32(&r);
    timeout = msg_timeout(rd_u32(&r));
    text = rd_blob(&r, &len);
    if (r.failed || r.left != 0 || !IsWindow(hwnd)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    copy = (char *)mem_alloc(len + 1);
    if (!copy) {
        job_fail(job, MCP9X_E_TOO_LARGE);
        return;
    }
    mem_copy(copy, text, len);
    copy[len] = '\0';
    if (!send_timed(hwnd, WM_SETTEXT, 0, (LPARAM)copy, timeout, &result)) {
        job_fail(job, MCP9X_E_TIMEOUT);
    } else {
        buf_u32(&job->out, result);
    }
    mem_free(copy);
}

/* ---- UI_MESSAGES ----------------------------------------------------- */

#define MAX_LENT 16

static u8  s_local[MCP9X_UI_MSG_ARENA_SIZE];
static u8 *s_shared;
static int s_shared_failed;

/*
 * Views that a window may still write to: a message with the address of
 * the view timed out, and the window can process it later. Such a view is
 * not used for another message until the window is gone or has answered a
 * message that was sent after the one that timed out.
 */
static struct {
    u8  *view;
    HWND hwnd;
} s_lent[MAX_LENT];
static int s_lent_count;

static u8 *map_arena(void)
{
    HANDLE map;
    u8 *view;

    map = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0,
                             MCP9X_UI_MSG_ARENA_SIZE, NULL);
    if (!map) {
        return NULL;
    }
    view = (u8 *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, MCP9X_UI_MSG_ARENA_SIZE);
    /* The view keeps the mapping; the handle is not needed again. */
    CloseHandle(map);
    return view;
}

/*
 * The buffer for messages that Windows does not copy between processes:
 * a view of a file mapping on the paging file. On Windows 9x such a view
 * is in the shared arena and has the same address in every process. On
 * the NT family it is private memory, and the function returns NULL with
 * *status MCP9X_E_UNSUPPORTED. MCP9X_E_BUSY: every view is lent to a
 * window that does not answer.
 */
static u8 *shared_arena(u16 *status)
{
    int i;

    *status = MCP9X_E_UNSUPPORTED;
    if (s_shared) {
        return s_shared;
    }
    if (s_shared_failed) {
        return NULL;
    }
    for (i = 0; i < s_lent_count; i++) {
        if (!IsWindow(s_lent[i].hwnd) || send_timed(s_lent[i].hwnd, WM_NULL, 0, 0, 50, NULL)) {
            s_shared = s_lent[i].view;
            s_lent[i] = s_lent[--s_lent_count];
            return s_shared;
        }
    }
    if (s_lent_count == MAX_LENT) {
        *status = MCP9X_E_BUSY;
        return NULL;
    }
    s_shared = map_arena();
    if (s_shared && (u32)s_shared < 0x80000000UL) {
        /* Not Windows 9x. The one view stays mapped and unused. */
        s_shared = NULL;
    }
    if (!s_shared) {
        s_shared_failed = 1;
    }
    return s_shared;
}

/* The message to hwnd with the address of the current view timed out. */
static void lend_arena(HWND hwnd)
{
    if (s_shared && s_lent_count < MAX_LENT) {
        s_lent[s_lent_count].view = s_shared;
        s_lent[s_lent_count].hwnd = hwnd;
        s_lent_count++;
        s_shared = NULL;
        log_text_u("ui: a shared buffer is lent to a window that did not answer, total ",
                   (u32)s_lent_count);
    }
}

void ui_messages(Job *job)
{
    Buf *out = &job->out;
    Reader r;
    UINT timeout;
    u16 count, done = 0, stop = MCP9X_OK;
    u16 i;

    rd_init(&r, job->in, job->in_len);
    timeout = msg_timeout(rd_u32(&r));
    count = rd_u16(&r);
    if (r.failed || count == 0 || count > 256) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    buf_u16(out, 0);
    buf_u16(out, 0);
    for (i = 0; i < count; i++) {
        HWND hwnd = (HWND)rd_u32(&r);
        UINT msg = rd_u32(&r);
        WPARAM wp = rd_u32(&r);
        u8 mode = rd_u8(&r);
        LPARAM lp = 0;
        u8 *buf = NULL;
        u32 size = 0, out_off = 0, out_len = 0, data_len = 0;
        u32 fix_at[8], fix_to[8];
        const u8 *data = NULL;
        u16 nfix = 0, k;
        DWORD result = 0;
        int bad = 0;

        if (mode == MCP9X_UI_MSG_SEND || mode == MCP9X_UI_MSG_POST) {
            lp = (LPARAM)rd_u32(&r);
        } else if (mode == MCP9X_UI_MSG_SEND_BUF || mode == MCP9X_UI_MSG_SEND_SHARED) {
            size = rd_u32(&r);
            nfix = rd_u16(&r);
            if (nfix > 8) {
                r.failed = 1;
            }
            for (k = 0; k < nfix && !r.failed; k++) {
                fix_at[k] = rd_u32(&r);
                fix_to[k] = rd_u32(&r);
            }
            data = rd_blob(&r, &data_len);
            out_off = rd_u32(&r);
            out_len = rd_u32(&r);
        } else {
            r.failed = 1;
        }
        if (r.failed) {
            /* The rest of the request cannot be read. */
            job_fail(job, MCP9X_E_BAD_ARGS);
            return;
        }
        if (size > MCP9X_UI_MSG_ARENA_SIZE || data_len > size || out_off > size ||
            out_len > size - out_off) {
            bad = 1;
        }
        for (k = 0; k < nfix && !bad; k++) {
            if (size < 4 || fix_at[k] > size - 4 || fix_to[k] > size) {
                bad = 1;
            }
        }
        /* A buffer of the daemon is private memory. Windows copies it to
           the other process only for the system messages; a control that
           got its address in another message would read and write its
           own memory at that address. */
        if (mode == MCP9X_UI_MSG_SEND_BUF && msg >= WM_USER) {
            bad = 1;
        }
        if (bad || !IsWindow(hwnd)) {
            stop = MCP9X_E_BAD_ARGS;
            break;
        }
        /* Measured on Windows 95 and 98 SE: EM_GETLINE sent to an edit
           control of another process ends the sending process (exit code
           -1), with SendMessage and with SendMessageTimeout alike
           (docs/TESTING.md). The text of the control is available through
           WM_GETTEXT. */
        if (msg == EM_GETLINE_MSG && (g_sys.caps & MCP9X_CAP_WIN9X)) {
            stop = MCP9X_E_UNSUPPORTED;
            break;
        }
        if (mode == MCP9X_UI_MSG_SEND_BUF || mode == MCP9X_UI_MSG_SEND_SHARED) {
            if (mode == MCP9X_UI_MSG_SEND_SHARED) {
                buf = shared_arena(&stop);
                if (!buf) {
                    break;
                }
                stop = MCP9X_OK;
            } else {
                buf = s_local;
            }
            mem_zero(buf, size);
            mem_copy(buf, data, data_len);
            for (k = 0; k < nfix; k++) {
                put_u32(buf + fix_at[k], (u32)buf + fix_to[k]);
            }
            lp = (LPARAM)buf;
        }
        if (mode == MCP9X_UI_MSG_POST) {
            result = PostMessageA(hwnd, msg, wp, lp) ? 1 : 0;
        } else if (!send_timed(hwnd, msg, wp, lp, timeout, &result)) {
            if (mode == MCP9X_UI_MSG_SEND_SHARED) {
                lend_arena(hwnd);
            }
            stop = MCP9X_E_TIMEOUT;
            break;
        }
        buf_u32(out, result);
        buf_u32(out, out_len);
        if (out_len) {
            buf_bytes(out, buf + out_off, out_len);
        }
        done++;
    }
    if (!out->failed) {
        put_u16(out->data, done);
        put_u16(out->data + 2, stop);
    }
}

/* ---- menus ----------------------------------------------------------- */

typedef struct {
    Job  *job;
    HWND  hwnd;
    int   init;
    int   sys;
    u16   max_depth;
    UINT  timeout;
    u32   count;
} MenuWalk;

static int menu_item(HMENU menu, UINT pos, MENUITEMINFOA *mi, char *text, u32 text_size)
{
    mem_zero(mi, sizeof(*mi));
    mi->cbSize = MENUITEMINFO_SIZE_V4;
    mi->fMask = MIIM_TYPE | MIIM_STATE | MIIM_ID | MIIM_SUBMENU;
    mi->dwTypeData = text;
    mi->cch = text_size;
    text[0] = '\0';
    if (!GetMenuItemInfoA(menu, pos, TRUE, mi)) {
        return 0;
    }
    /* For an item without a string dwTypeData is not text. An item with
       a bitmap can have a string as well (the system menu of Windows 98);
       GetMenuString returns it. */
    if (mi->fType & (MFT_SEPARATOR | MFT_BITMAP | MFT_OWNERDRAW)) {
        text[0] = '\0';
        if (!(mi->fType & MFT_SEPARATOR)) {
            GetMenuStringA(menu, pos, text, (int)text_size, MF_BYPOSITION);
        }
    }
    return 1;
}

static u32 menu_state(const MENUITEMINFOA *mi)
{
    u32 state = 0;

    if (mi->fState & MFS_GRAYED) {
        state |= MCP9X_UI_MENU_GRAYED | MCP9X_UI_MENU_DISABLED;
    }
    if (mi->fState & MFS_CHECKED) {
        state |= MCP9X_UI_MENU_CHECKED;
    }
    if (mi->fState & MFS_DEFAULT) {
        state |= MCP9X_UI_MENU_DEFAULT;
    }
    if (mi->fType & MFT_SEPARATOR) {
        state |= MCP9X_UI_MENU_SEPARATOR;
    }
    if (mi->fType & (MFT_OWNERDRAW | MFT_BITMAP)) {
        state |= MCP9X_UI_MENU_OWNERDRAW;
    }
    if (mi->hSubMenu) {
        state |= MCP9X_UI_MENU_POPUP;
    }
    return state;
}

static void menu_walk(MenuWalk *w, HMENU menu, u16 depth)
{
    char text[256];
    MENUITEMINFOA mi;
    int n = GetMenuItemCount(menu);
    int pos;

    for (pos = 0; pos < n && pos < 1024; pos++) {
        if (!menu_item(menu, (UINT)pos, &mi, text, sizeof(text))) {
            continue;
        }
        buf_u16(&w->job->out, depth);
        buf_u16(&w->job->out, (u16)pos);
        buf_u32(&w->job->out, mi.hSubMenu ? (u32)mi.hSubMenu : mi.wID);
        buf_u32(&w->job->out, menu_state(&mi));
        buf_cstr(&w->job->out, text);
        w->count++;
        if (mi.hSubMenu && depth < w->max_depth) {
            if (w->init) {
                send_timed(w->hwnd, WM_INITMENUPOPUP, (WPARAM)mi.hSubMenu,
                           MAKELPARAM(pos, w->sys), w->timeout, NULL);
            }
            menu_walk(w, mi.hSubMenu, (u16)(depth + 1));
        }
    }
}

static HMENU window_menu(HWND hwnd, int sys)
{
    return sys ? GetSystemMenu(hwnd, FALSE) : GetMenu(hwnd);
}

/*
 * What the window gets when the user opens its menu, before the first
 * WM_INITMENUPOPUP. Measured with the Registry Editor of Windows 98 SE:
 * without this message its WM_INITMENUPOPUP handler leaves the Edit menu
 * as it was (docs/TESTING.md).
 */
static void menu_begin(HWND hwnd, HMENU menu, UINT timeout)
{
    send_timed(hwnd, WM_INITMENU, (WPARAM)menu, 0, timeout, NULL);
}

void ui_get_menu(Job *job)
{
    MenuWalk w;
    Reader r;
    HMENU menu;

    mem_zero(&w, sizeof(w));
    w.job = job;
    rd_init(&r, job->in, job->in_len);
    w.hwnd = (HWND)rd_u32(&r);
    w.sys = rd_u8(&r) != 0;
    w.init = rd_u8(&r) != 0;
    w.max_depth = rd_u16(&r);
    w.timeout = msg_timeout(rd_u32(&r));
    if (r.failed || !IsWindow(w.hwnd)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (w.max_depth > MAX_MENU_DEPTH) {
        w.max_depth = MAX_MENU_DEPTH;
    }
    menu = window_menu(w.hwnd, w.sys);
    if (!menu || !IsMenu(menu)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    buf_u32(&job->out, (u32)menu);
    buf_u32(&job->out, 0);
    if (w.init) {
        menu_begin(w.hwnd, menu, w.timeout);
    }
    menu_walk(&w, menu, 0);
    buf_patch_u32(&job->out, 4, w.count);
}

/*
 * Looks for the command item with that id. Before the items of a submenu
 * are read, the window gets WM_INITMENUPOPUP for it, as it would when the
 * user opens the submenu: programs set the state of their items there.
 */
static int menu_find(HWND hwnd, HMENU menu, u32 id, int sys, UINT timeout, int depth, u32 *state)
{
    char text[8];
    MENUITEMINFOA mi;
    int n = GetMenuItemCount(menu);
    int pos;

    for (pos = 0; pos < n && pos < 1024; pos++) {
        if (!menu_item(menu, (UINT)pos, &mi, text, sizeof(text))) {
            continue;
        }
        if (mi.hSubMenu) {
            if (depth < MAX_MENU_DEPTH) {
                send_timed(hwnd, WM_INITMENUPOPUP, (WPARAM)mi.hSubMenu, MAKELPARAM(pos, sys),
                           timeout, NULL);
                if (menu_find(hwnd, mi.hSubMenu, id, sys, timeout, depth + 1, state)) {
                    return 1;
                }
            }
        } else if (!(mi.fType & MFT_SEPARATOR) && mi.wID == id) {
            *state = menu_state(&mi);
            return 1;
        }
    }
    return 0;
}

void ui_invoke_menu(Job *job)
{
    Reader r;
    HWND hwnd;
    HMENU menu;
    u32 id, state = 0, posted = 0;
    u8 sys, force;

    rd_init(&r, job->in, job->in_len);
    hwnd = (HWND)rd_u32(&r);
    id = rd_u32(&r);
    sys = rd_u8(&r);
    force = rd_u8(&r);
    if (r.failed || !IsWindow(hwnd)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    menu = window_menu(hwnd, sys);
    if (!menu || !IsMenu(menu)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    menu_begin(hwnd, menu, 300);
    if (!menu_find(hwnd, menu, id, sys, 300, 0, &state)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (force || !(state & (MCP9X_UI_MENU_GRAYED | MCP9X_UI_MENU_DISABLED))) {
        posted = PostMessageA(hwnd, sys ? WM_SYSCOMMAND : WM_COMMAND, (WPARAM)id, 0) ? 1 : 0;
    }
    buf_u32(&job->out, posted);
    buf_u32(&job->out, state);
}

/* ---- window actions --------------------------------------------------- */

void ui_window_action(Job *job)
{
    Reader r;
    HWND hwnd;
    u8 action;
    BOOL ok = TRUE;

    rd_init(&r, job->in, job->in_len);
    hwnd = (HWND)rd_u32(&r);
    action = rd_u8(&r);
    if (r.failed || !IsWindow(hwnd)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* Posted, not sent: a window that does not answer must not hold the
       worker. */
    switch (action) {
    case MCP9X_UI_ACT_FOREGROUND:
        if (IsIconic(hwnd)) {
            PostMessageA(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0);
        }
        ok = SetForegroundWindow(hwnd);
        break;
    case MCP9X_UI_ACT_RESTORE:
        ok = PostMessageA(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0);
        break;
    case MCP9X_UI_ACT_MINIMIZE:
        ok = PostMessageA(hwnd, WM_SYSCOMMAND, SC_MINIMIZE, 0);
        break;
    case MCP9X_UI_ACT_MAXIMIZE:
        ok = PostMessageA(hwnd, WM_SYSCOMMAND, SC_MAXIMIZE, 0);
        break;
    case MCP9X_UI_ACT_CLOSE:
        ok = PostMessageA(hwnd, WM_CLOSE, 0, 0);
        break;
    case MCP9X_UI_ACT_FOCUS: {
        DWORD tid = GetWindowThreadProcessId(hwnd, NULL);
        DWORD self = GetCurrentThreadId();

        /* SetFocus sends messages to windows of the other thread and
           waits for them: a thread that does not answer is left alone. */
        if (!send_timed(hwnd, WM_NULL, 0, 0, 300, NULL)) {
            job_fail(job, MCP9X_E_TIMEOUT);
            return;
        }
        ok = FALSE;
        if (tid && AttachThreadInput(self, tid, TRUE)) {
            SetFocus(hwnd);
            ok = GetFocus() == hwnd;
            AttachThreadInput(self, tid, FALSE);
        }
        if (!ok) {
            job_fail(job, MCP9X_E_BAD_ARGS);
            return;
        }
        break;
    }
    default:
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!ok) {
        job_fail_win32(job, GetLastError());
    }
}

#define RESET_DELAY_MS 500

static volatile LONG s_reset_running;
static volatile LONG s_reset_how;   /* the flags of the next ExitWindowsEx */
static HANDLE        s_reset_event; /* auto-reset: sys_reset asks for a call */

int reset_init(void)
{
    s_reset_event = CreateEventA(NULL, FALSE, FALSE, NULL);
    return s_reset_event ? 0 : -1;
}

/*
 * ExitWindowsEx on a thread of its own. Without EWX_FORCE the call does
 * not return while a program asks the user whether to save a document,
 * and the ui worker has to stay free to answer that dialog. The delay
 * lets the response to SYS_RESET leave first. The thread starts with the
 * other threads and waits for the event: CreateThread does not return
 * while Win16Mutex is held (docs/STALL.md).
 */
unsigned __stdcall reset_thread(void *arg)
{
    (void)arg;
    for (;;) {
        if (WaitForSingleObject(s_reset_event, INFINITE) != WAIT_OBJECT_0) {
            Sleep(1000);
            continue;
        }
        Sleep(RESET_DELAY_MS);
        if (!ExitWindowsEx((UINT)s_reset_how, 0)) {
            log_text_u("ui: ExitWindowsEx failed, error ", GetLastError());
        }
        InterlockedExchange((LONG *)&s_reset_running, 0);
    }
}

void sys_reset(Job *job)
{
    Reader r;
    u32 mode;
    u8 force;
    UINT how;

    rd_init(&r, job->in, job->in_len);
    mode = rd_u32(&r);
    force = rd_u8(&r);
    if (r.failed || mode > 2) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    how = mode == 0 ? EWX_REBOOT : mode == 1 ? EWX_SHUTDOWN : EWX_LOGOFF;
    if (force) {
        how |= EWX_FORCE;
    }
    if (InterlockedExchange((LONG *)&s_reset_running, 1)) {
        job_fail(job, MCP9X_E_BUSY);
        return;
    }
    InterlockedExchange((LONG *)&s_reset_how, (LONG)how);
    if (!SetEvent(s_reset_event)) {
        DWORD err = GetLastError();

        InterlockedExchange((LONG *)&s_reset_running, 0);
        job_fail_win32(job, err);
    }
}
