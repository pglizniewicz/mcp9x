/*
 * FREERUN - loads and unloads a VxD file many times and writes what the
 * service _PageFree returned to the calls that the unload made. It is not
 * part of the product.
 *
 * Usage: FREERUN.EXE outfile name count expected sites [window]
 *
 * name is a file name without its extension; the file is name.VXD in the
 * directory of FREERUN.EXE, and name is also the name of its device.
 * expected is the number of calls of _PageFree that one unload of the
 * driver makes. sites is a list of decimal numbers with commas between
 * them, or "-" for an empty list: the return addresses of the calls of
 * _PageFree in the code of the driver, each as its distance from the
 * device descriptor block of the driver (negative for code before it).
 * The program reads the first 16 numbers of the list.
 * window is OFFSET:CODE:MASK, as VXDLOAD.EXE takes it after the name of a
 * device: where the code of the driver holds the address of the variable
 * with its window reservation (mcpprobe.h, MCPPROBE_FIND).
 *
 * The program loads FREEHOOK.VXD (freehook.h) from the same directory,
 * which can record the calls of _PageFree, and keeps it loaded until the
 * end.
 * A cycle is: open "\\.\name" (2 expected: no such driver is loaded), load
 * the file, open "\\.\name" (0 expected), FREEHOOK_ARM, close the handle
 * of the load, which unloads the driver, FREEHOOK_READ, and open
 * "\\.\name" again (2 expected). The four calls of CreateFileA and their
 * expected results are those of VXDLOAD.EXE. The calls of _PageFree
 * between FREEHOOK_ARM and FREEHOOK_READ are "the calls of the unload".
 *
 * When the argument window is given, the program also loads MCPPROBE.VXD
 * from the same directory and keeps it loaded until the end. In each cycle,
 * before FREEHOOK_ARM, it reads the variable of the loaded driver with
 * MCPPROBE_FIND. The address
 * of the window "was read" when the call returned step 4 for the block
 * that FREEHOOK_ARM found and the value is a page of the system arena. A
 * call of the driver is "for the window" when the address was read and is
 * the handle of the call.
 *
 * A call of the unload is "of the driver" when FREEHOOK.VXD stored it and
 * its return address is the device descriptor block that FREEHOOK_ARM
 * found plus one of the sites. All others are counted as calls of other
 * code; a call of the driver that FREEHOOK.VXD did not store, or of a
 * cycle whose block was not found, is among them. Their results do not
 * change the class of the cycle.
 *
 * A cycle is
 *   failed  when a stored call of the driver returned 0, or, when the
 *           argument window is given, when the address of the window was
 *           read and the number of stored calls of the driver for the
 *           window is not 1;
 *   clean   when it is not failed, the four results are 2, 0, 0 and 2,
 *           FREEHOOK_ARM and FREEHOOK_READ succeeded, FREEHOOK_ARM found
 *           the block, FREEHOOK.VXD stored every call of the unload (it
 *           stores FREEHOOK_ENTRIES), `expected` of them are of the
 *           driver, and, when the argument window is given, the address
 *           of the window was read;
 *   other   in every other case.
 *
 * The output has one line with the counts, the calls of the first cycle,
 * of the first failed one and of the first other one, and a line that
 * reports whether FREEHOOK.VXD was unloaded at the end. When the argument
 * window is given, the output has two more lines after the counts, one
 * with the counts for the window and one, "places", with the counts of
 * each site. After the line of each cycle that the program prints, the
 * output has a line with what MCPPROBE_FIND returned in that cycle and,
 * when the address of the window was read, the calls of the driver for the
 * window. The counts for the window cover only the cycles in which the
 * address was read.
 */
#include <windows.h>
#include "freehook.h"
#include "mcpprobe.h"

#define SITES 16

typedef struct {
    DWORD before, load, name, after;
    DWORD block;            /* 0: FREEHOOK_ARM found no device */
    DWORD armed, got;       /* errors of the two DeviceIoControl calls, or 0 */
    DWORD own, own_zero;    /* calls of the driver among the stored ones */
    DWORD find;             /* the error of MCPPROBE_FIND, or 0 */
    DWORD win, win_zero;    /* calls of the driver for the window */
    McpProbeFound found;
    FreeHookRead calls;
} Cycle;

#define SYSTEM_ARENA 0xC0000000UL

static HANDLE s_out;
static long s_sites[SITES];
static DWORD s_site_count;
static DWORD s_site_calls[SITES], s_site_zero[SITES], s_site_win[SITES];
static int s_window;        /* 1: the command line has `window` */
static HANDLE s_probe;      /* MCPPROBE.VXD, when s_window is 1 */
static McpProbeFind s_find;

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

static HANDLE load_vxd(const char *dir, const char *name, DWORD *err)
{
    char path[MAX_PATH + 24];

    wsprintfA(path, "\\\\.\\%s%s.VXD", (LPSTR)dir, (LPSTR)name);
    return open_vxd(path, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, err);
}

/* The index of the site of a call, or SITES when the call is not of the
   driver. */
static DWORD site_of(DWORD block, DWORD from)
{
    DWORD i;

    for (i = 0; block != 0 && i < s_site_count; i++) {
        if (from == block + (DWORD)s_sites[i]) {
            return i;
        }
    }
    return SITES;
}

/* 1 when the address of the window was read in this cycle. */
static int seen(const Cycle *c)
{
    return s_window && c->find == 0 && c->found.step == 4 && c->block != 0 &&
           c->found.block == c->block && c->found.value >= SYSTEM_ARENA &&
           (c->found.value & 0xFFFUL) == 0;
}

/* The number of calls that FREEHOOK.VXD stored. */
static DWORD stored(const FreeHookRead *r)
{
    return r->count < FREEHOOK_ENTRIES ? r->count : FREEHOOK_ENTRIES;
}

static void once(HANDLE hook, const char *dir, const char *name, Cycle *c)
{
    char device[MAX_PATH + 8];
    FreeHookArm arm;
    FreeHookArmed armed;
    const char *s = name;
    DWORD got, i;
    HANDLE h;

    ZeroMemory(c, sizeof(*c));
    ZeroMemory(&arm, sizeof(arm));
    ZeroMemory(&armed, sizeof(armed));
    arm.key = FREEHOOK_KEY;
    for (i = 0; i < sizeof(arm.name); i++) {
        arm.name[i] = *s ? *s++ : ' ';
    }
    wsprintfA(device, "\\\\.\\%s", (LPSTR)name);
    c->before = try_name(device);
    h = load_vxd(dir, name, &c->load);
    c->name = try_name(device);
    if (s_window && !DeviceIoControl(s_probe, MCPPROBE_FIND, &s_find, sizeof(s_find), &c->found,
                                     sizeof(c->found), &got, NULL)) {
        c->find = GetLastError();
    }
    if (!DeviceIoControl(hook, FREEHOOK_ARM, &arm, sizeof(arm), &armed, sizeof(armed), &got,
                         NULL)) {
        c->armed = GetLastError();
    }
    c->block = armed.block;
    if (h != INVALID_HANDLE_VALUE) {
        CloseHandle(h);
    }
    if (!DeviceIoControl(hook, FREEHOOK_READ, NULL, 0, &c->calls, sizeof(c->calls), &got, NULL)) {
        c->got = GetLastError();
    }
    c->after = try_name(device);
    for (i = 0; i < stored(&c->calls); i++) {
        const FreeHookCall *call = &c->calls.calls[i];

        if (site_of(c->block, call->from) < SITES) {
            c->own++;
            if (call->result == 0) {
                c->own_zero++;
            }
            if (seen(c) && call->handle == c->found.value) {
                c->win++;
                if (call->result == 0) {
                    c->win_zero++;
                }
            }
        }
    }
}

/* Adds the stored calls of the driver of a cycle to the counts of the
   sites. */
static void count_sites(const Cycle *c)
{
    DWORD i;

    for (i = 0; i < stored(&c->calls); i++) {
        const FreeHookCall *call = &c->calls.calls[i];
        DWORD site = site_of(c->block, call->from);

        if (site < SITES) {
            s_site_calls[site]++;
            if (call->result == 0) {
                s_site_zero[site]++;
            }
            if (seen(c) && call->handle == c->found.value) {
                s_site_win[site]++;
            }
        }
    }
}

static void put_cycle(const char *label, DWORD number, const Cycle *c)
{
    char text[300];
    DWORD i;

    wsprintfA(text, "%s %lu: errors of CreateFileA: before %lu, load %lu, name %lu, after %lu; "
              "errors of FREEHOOK.VXD: arm %lu, read %lu; ",
              (LPSTR)label, number, c->before, c->load, c->name, c->after, c->armed, c->got);
    put(text);
    wsprintfA(text, "block %08lX; %lu calls of the unload, %lu returned 0, %lu of the driver:",
              c->block, c->calls.count, c->calls.zero, c->own);
    put(text);
    for (i = 0; i < stored(&c->calls); i++) {
        const FreeHookCall *call = &c->calls.calls[i];

        if (site_of(c->block, call->from) < SITES) {
            wsprintfA(text, " driver%ld(%08lX)=%lX", (long)(call->from - c->block), call->handle,
                      call->result);
        } else {
            wsprintfA(text, " %08lX(%08lX)=%lX", call->from, call->handle, call->result);
        }
        put(text);
    }
    put("\r\n");
    if (s_window) {
        char code[2 * MCPPROBE_CODE + 1];

        for (i = 0; i < MCPPROBE_CODE; i++) {
            wsprintfA(code + 2 * i, "%02X", (unsigned)c->found.code[i]);
        }
        wsprintfA(text, "window of %s %lu: error %lu of MCPPROBE_FIND; @: step %lu, block %08lX, ",
                  (LPSTR)label, number, c->find, c->found.step, c->found.block);
        put(text);
        wsprintfA(text, "control %08lX, code %s, address %08lX, value %08lX; ", c->found.control,
                  (LPSTR)code, c->found.at, c->found.value);
        put(text);
        if (seen(c)) {
            wsprintfA(text, "calls of the driver for the window: %lu, returned 0: %lu\r\n", c->win,
                      c->win_zero);
            put(text);
        } else {
            put("the address of the window was not read, so no call was counted for the "
                "window\r\n");
        }
    }
}

static void run(HANDLE hook, const char *dir, const char *name, DWORD count, DWORD expected)
{
    Cycle c, first, failed, other;
    char text[300];
    DWORD start = GetTickCount();
    DWORD clean = 0, fail = 0, rest = 0, fail_at = 0, rest_at = 0;
    DWORD own = 0, own_zero = 0, foreign = 0, foreign_zero = 0, state = 0;
    DWORD known = 0, one = 0, win = 0, win_zero = 0;
    DWORD i;

    ZeroMemory(&first, sizeof(first));
    ZeroMemory(&failed, sizeof(failed));
    ZeroMemory(&other, sizeof(other));
    for (i = 1; i <= count; i++) {
        once(hook, dir, name, &c);
        if (i == 1) {
            first = c;
            state = c.calls.state;
        }
        own += c.own;
        own_zero += c.own_zero;
        foreign += c.calls.count - c.own;
        foreign_zero += c.calls.zero - c.own_zero;
        count_sites(&c);
        known += (DWORD)seen(&c);
        one += (DWORD)(seen(&c) && c.win == 1);
        win += c.win;
        win_zero += c.win_zero;
        if (c.own_zero != 0 || (seen(&c) && c.win != 1)) {
            if (fail++ == 0) {
                failed = c;
                fail_at = i;
            }
        } else if (c.before == 2 && c.load == 0 && c.name == 0 && c.after == 2 && c.armed == 0 &&
                   c.got == 0 && c.block != 0 && c.calls.count <= FREEHOOK_ENTRIES &&
                   c.own == expected && (!s_window || seen(&c))) {
            clean++;
        } else if (rest++ == 0) {
            other = c;
            rest_at = i;
        }
    }
    wsprintfA(text, "%s: %lu cycles, %lu clean, %lu failed, %lu other; "
              "%lu calls of the driver expected in each unload, hook state %lu; ",
              (LPSTR)name, count, clean, fail, rest, expected, state);
    put(text);
    wsprintfA(text, "%lu calls of _PageFree of the driver, %lu returned 0; "
              "%lu calls of other code in the unloads, %lu returned 0; %lu ms\r\n",
              own, own_zero, foreign, foreign_zero, GetTickCount() - start);
    put(text);
    if (s_window) {
        wsprintfA(text, "window: cycles with the address of the window read: %lu, of these with "
                  "exactly one call of the driver for the window: %lu; ", known, one);
        put(text);
        wsprintfA(text, "calls of the driver for the window in these cycles: %lu, "
                  "returned 0: %lu\r\n", win, win_zero);
        put(text);
        put(s_site_count == 0 ? "places: none" : "places:");
        for (i = 0; i < s_site_count; i++) {
            wsprintfA(text, " %ld: calls: %lu, returned 0: %lu, for the window: %lu;", s_sites[i],
                      s_site_calls[i], s_site_zero[i], s_site_win[i]);
            put(text);
        }
        put("\r\n");
    }
    if (count != 0) {
        put_cycle("cycle", 1, &first);
    }
    if (fail != 0) {
        put_cycle("first failed cycle", fail_at, &failed);
    }
    if (rest != 0) {
        put_cycle("first other cycle", rest_at, &other);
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

/* Reads `count` bytes, each written as two hexadecimal digits. Returns the
   place after them, or after the colon when one follows. Returns NULL when
   a character is not a hexadecimal digit. */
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

/* Fills s_find from OFFSET:CODE:MASK for the device `name`. Returns 0 when
   `what` is not of that form. */
static int take_find(const char *name, const char *what)
{
    DWORD i, n = 0;
    int minus;

    ZeroMemory(&s_find, sizeof(s_find));
    s_find.key = MCPPROBE_KEY;
    for (i = 0; i < sizeof(s_find.name); i++) {
        s_find.name[i] = *name ? *name++ : ' ';
    }
    minus = *what == '-';
    what += minus;
    if (digit(*what) > 9) {
        return 0;
    }
    for (; digit(*what) < 10; what++) {
        n = n * 10 + digit(*what);
    }
    s_find.offset = minus ? -(long)n : (long)n;
    if (*what++ != ':') {
        return 0;
    }
    what = take_bytes(what, s_find.code, MCPPROBE_CODE);
    if (what) {
        what = take_bytes(what, s_find.mask, MCPPROBE_CODE);
    }
    return what && *what == '\0';
}

/* Reads a decimal number, with a minus sign or without. */
static long number(char **at)
{
    char *s = *at;
    long n = 0;
    int minus = *s == '-';

    s += minus;
    while (*s >= '0' && *s <= '9') {
        n = n * 10 + (*s++ - '0');
    }
    *at = s;
    return minus ? -n : n;
}

/* The next word of the command line, cut off with a 0. */
static char *word(char **at)
{
    char *s = *at;
    char *start;

    while (*s == ' ') {
        s++;
    }
    start = s;
    while (*s && *s != ' ') {
        s++;
    }
    if (*s) {
        *s++ = '\0';
    }
    *at = s;
    return start;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char dir[MAX_PATH];
    char *file, *name, *text, *window;
    DWORD count, expected, err;
    HANDLE hook;
    int n, parsed;

    (void)inst;
    (void)prev;
    (void)show;
    n = (int)GetModuleFileNameA(NULL, dir, sizeof(dir));
    while (n > 0 && dir[n - 1] != '\\') {
        n--;
    }
    dir[n] = '\0';
    file = word(&cmd);
    name = word(&cmd);
    text = word(&cmd);
    count = (DWORD)number(&text);
    text = word(&cmd);
    expected = (DWORD)number(&text);
    text = word(&cmd);
    s_out = CreateFileA(file, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    while (s_site_count < SITES &&
           ((*text >= '0' && *text <= '9') || (*text == '-' && text[1] >= '0' && text[1] <= '9'))) {
        s_sites[s_site_count++] = number(&text);
        if (*text == ',') {
            text++;
        }
    }
    window = word(&cmd);
    s_window = *window != '\0';
    s_probe = INVALID_HANDLE_VALUE;
    err = 0;
    parsed = !s_window || take_find(name, window);
    if (*name != '\0' && s_window && parsed) {
        s_probe = load_vxd(dir, "MCPPROBE", &err);
    }
    if (*name == '\0') {
        put("usage: FREERUN.EXE outfile name count expected sites [window]\r\n");
    } else if (!parsed) {
        put("window: the argument is not OFFSET:CODE:MASK\r\n");
    } else if (s_window && s_probe == INVALID_HANDLE_VALUE) {
        char line[80];

        wsprintfA(line, "window: MCPPROBE.VXD was not loaded, error %lu\r\n", err);
        put(line);
    } else if (try_name("\\\\.\\FREEHOOK") != 2) {
        put("hook: the device FREEHOOK is already loaded\r\n");
    } else {
        hook = load_vxd(dir, "FREEHOOK", &err);
        if (hook == INVALID_HANDLE_VALUE) {
            char line[80];

            wsprintfA(line, "hook: FREEHOOK.VXD was not loaded, error %lu\r\n", err);
            put(line);
        } else {
            put("hook: loaded\r\n");
            run(hook, dir, name, count, expected);
            CloseHandle(hook);
            if (try_name("\\\\.\\FREEHOOK") == 2) {
                put("hook: unloaded\r\n");
            } else {
                put("hook: FREEHOOK.VXD is STILL LOADED after its handle was closed\r\n");
            }
        }
    }
    if (s_probe != INVALID_HANDLE_VALUE) {
        CloseHandle(s_probe);
    }
    put("done\r\n");
    CloseHandle(s_out);
    return 0;
}
