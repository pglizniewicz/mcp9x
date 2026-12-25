/*
 * VXDLOAD - loads and unloads VxD files, one after the other. It is not
 * part of the product.
 *
 * Usage: VXDLOAD.EXE outfile name...
 *
 * A name is a file name without its extension; the file is name.VXD in
 * the directory of VXDLOAD.EXE. For each name the program writes one line
 * with the results of these steps, each of them the error or 0:
 *
 *   before  open "\\.\name": 2 when no such driver is loaded
 *   load    open "\\.\directory\name.VXD" with FILE_FLAG_DELETE_ON_CLOSE
 *   name    open "\\.\name" while the first handle is open
 *   after   open "\\.\name" when both handles are closed: 2 when the
 *           driver was unloaded, 0 when it is still loaded
 *
 * With a count after the name (name*1000) the program does this that many
 * times and writes one line for all of them: how often the four results
 * were 2, 0, 0 and 2, and the results of the first time they were not.
 *
 * The name ? opens MCPPROBE.VXD in the same directory and writes one line
 * with what its call MCPPROBE_MEM returns (mcpprobe.h).
 *
 * The name ?DEVICE:OFFSET:CODE:MASK does that and, while MCPPROBE.VXD is
 * still loaded, writes a second line with what its call MCPPROBE_FIND
 * returns for the device DEVICE. OFFSET is a decimal number, which can
 * have a minus sign; CODE and MASK are MCPPROBE_CODE bytes each, as two
 * hexadecimal digits a byte.
 */
#include <windows.h>
#include "mcpprobe.h"

static HANDLE s_out;

static void put(const char *text)
{
    DWORD written;

    WriteFile(s_out, text, (DWORD)lstrlenA(text), &written, NULL);
    FlushFileBuffers(s_out);
}

static HANDLE open_vxd(const char *path, DWORD how, DWORD flags, DWORD *err)
{
    HANDLE h = CreateFileA(path, 0, 0, NULL, how, flags, NULL);

    *err = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    return h;
}

static DWORD try_name(const char *device)
{
    DWORD err;
    HANDLE h = open_vxd(device, 0, 0, &err);

    if (h != INVALID_HANDLE_VALUE) {
        CloseHandle(h);
    }
    return err;
}

typedef struct {
    DWORD before, load, name, after;
} Results;

static HANDLE load_vxd(const char *dir, const char *name, DWORD *err)
{
    char path[MAX_PATH + 24];

    wsprintfA(path, "\\\\.\\%s%s.VXD", (LPSTR)dir, (LPSTR)name);
    return open_vxd(path, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, err);
}

static void once(const char *dir, const char *name, Results *r)
{
    char device[MAX_PATH + 8];
    HANDLE h;

    wsprintfA(device, "\\\\.\\%s", (LPSTR)name);
    r->before = try_name(device);
    h = load_vxd(dir, name, &r->load);
    r->name = try_name(device);
    if (h != INVALID_HANDLE_VALUE) {
        CloseHandle(h);
    }
    r->after = try_name(device);
}

static void put_results(const char *label, const Results *r)
{
    char text[200];

    wsprintfA(text, "%s before %lu, load %lu, name %lu, after %lu\r\n", (LPSTR)label, r->before,
              r->load, r->name, r->after);
    put(text);
}

/* count is 0 for a name without a count. */
static void run(const char *dir, const char *name, DWORD count)
{
    Results r, wrong;
    char text[200];
    DWORD start = GetTickCount();
    DWORD good = 0;
    DWORD i;

    put(name);
    if (count == 0) {
        once(dir, name, &r);
        put_results(":", &r);
        return;
    }
    for (i = 0; i < count; i++) {
        once(dir, name, &r);
        if (r.before == 2 && r.load == 0 && r.name == 0 && r.after == 2) {
            good++;
        } else if (good == i) {
            wrong = r;
        }
    }
    wsprintfA(text, ": %lu of %lu loads as expected, %lu ms\r\n", good, count,
              GetTickCount() - start);
    put(text);
    if (good != count) {
        put_results("  the first other one:", &wrong);
    }
}

static DWORD digit(char c)
{
    if (c >= '0' && c <= '9') {
        return (DWORD)(c - '0');
    }
    if (c >= 'A' && c <= 'F') {
        return (DWORD)(c - 'A' + 10);
    }
    if (c >= 'a' && c <= 'f') {
        return (DWORD)(c - 'a' + 10);
    }
    return 16;
}

/* Reads `count` bytes of two digits each; returns the place after them,
 * and after the colon when one follows, or NULL. */
static const char *take_bytes(const char *s, unsigned char *to, DWORD count)
{
    DWORD i;

    for (i = 0; i < count; i++) {
        if (digit(s[0]) > 15 || digit(s[1]) > 15) {
            return NULL;
        }
        to[i] = (unsigned char)(digit(s[0]) * 16 + digit(s[1]));
        s += 2;
    }
    return *s == ':' ? s + 1 : s;
}

/* The argument `what` is DEVICE:OFFSET:CODE:MASK. Returns 0 when it is
 * not. */
static int take_find(const char *what, McpProbeFind *ask)
{
    DWORD i, n = 0;
    int minus;

    ZeroMemory(ask, sizeof(*ask));
    ask->key = MCPPROBE_KEY;
    for (i = 0; i < sizeof(ask->name); i++) {
        ask->name[i] = *what && *what != ':' ? *what++ : ' ';
    }
    if (*what++ != ':') {
        return 0;
    }
    minus = *what == '-';
    what += minus;
    for (; digit(*what) < 10; what++) {
        n = n * 10 + digit(*what);
    }
    ask->offset = minus ? -(long)n : (long)n;
    if (*what++ != ':') {
        return 0;
    }
    what = take_bytes(what, ask->code, MCPPROBE_CODE);
    if (what) {
        what = take_bytes(what, ask->mask, MCPPROBE_CODE);
    }
    return what && *what == '\0';
}

static void put_found(HANDLE h, const char *what)
{
    McpProbeFind ask;
    McpProbeFound found;
    char text[200];
    char code[2 * MCPPROBE_CODE + 1];
    DWORD got, i;

    if (!take_find(what, &ask)) {
        put("@: the name is not DEVICE:OFFSET:CODE:MASK\r\n");
        return;
    }
    ZeroMemory(&found, sizeof(found));
    if (!DeviceIoControl(h, MCPPROBE_FIND, &ask, sizeof(ask), &found, sizeof(found), &got, NULL)) {
        wsprintfA(text, "@: error %lu\r\n", GetLastError());
        put(text);
        return;
    }
    for (i = 0; i < MCPPROBE_CODE; i++) {
        wsprintfA(code + 2 * i, "%02X", (unsigned)found.code[i]);
    }
    wsprintfA(text, "@: step %lu, block %08lX, control %08lX, code %s, address %08lX, value %08lX\r\n",
              found.step, found.block, found.control, (LPSTR)code, found.at, found.value);
    put(text);
}

/* The argument `what` is empty, or the device of a second line. */
static void put_memory(const char *dir, const char *what)
{
    McpProbeMem mem;
    char text[200];
    DWORD err, got;
    HANDLE h;

    ZeroMemory(&mem, sizeof(mem));
    h = load_vxd(dir, "MCPPROBE", &err);

    if (h != INVALID_HANDLE_VALUE && !DeviceIoControl(h, MCPPROBE_MEM, NULL, 0, &mem, sizeof(mem), &got, NULL)) {
        err = GetLastError();
    }
    if (err) {
        wsprintfA(text, "?: error %lu\r\n", err);
    } else {
        wsprintfA(text,
                  "?: physical %lu, free %lu, locked %lu, committed %lu, reservation at %08lX\r\n",
                  mem.info[1], mem.info[2], mem.info[1] - mem.info[3], mem.info[13], mem.at);
    }
    put(text);
    if (h != INVALID_HANDLE_VALUE) {
        if (*what) {
            put_found(h, what);
        }
        CloseHandle(h);
    }
}

/* Cuts *N off the name and returns N, or 0 when there is none. */
static DWORD split_count(char *name)
{
    DWORD n = 0;

    while (*name && *name != '*') {
        name++;
    }
    if (*name) {
        *name++ = '\0';
        while (*name >= '0' && *name <= '9') {
            n = n * 10 + (DWORD)(*name++ - '0');
        }
    }
    return n;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char dir[MAX_PATH];
    char *next;
    int n;

    (void)inst;
    (void)prev;
    (void)show;
    n = (int)GetModuleFileNameA(NULL, dir, sizeof(dir));
    while (n > 0 && dir[n - 1] != '\\') {
        n--;
    }
    dir[n] = '\0';
    for (next = cmd; *next && *next != ' '; next++) {
        /* the end of the first word */
    }
    if (*next) {
        *next++ = '\0';
    }
    s_out = CreateFileA(cmd, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    while (*next) {
        char *name = next;

        for (; *next && *next != ' '; next++) {
            /* the end of the name */
        }
        if (*next) {
            *next++ = '\0';
        }
        if (*name == '?') {
            put_memory(dir, name + 1);
        } else if (*name) {
            run(dir, name, split_count(name));
        }
    }
    put("done\r\n");
    CloseHandle(s_out);
    return 0;
}
