/*
 * FREERUN - loads and unloads a VxD file many times and writes what the
 * service _PageFree returned to the calls that the unload made. It is not
 * part of the product.
 *
 * Usage: FREERUN.EXE outfile name count expected sites
 *
 * name is a file name without its extension; the file is name.VXD in the
 * directory of FREERUN.EXE, and name is also the name of its device.
 * expected is the number of calls of _PageFree that one unload of the
 * driver makes. sites is a list of decimal numbers with commas between
 * them, or "-" for an empty list: the return addresses of the calls of
 * _PageFree in the code of the driver, each as its distance from the
 * device descriptor block of the driver (negative for code before it).
 * The program reads the first 16 numbers of the list.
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
 * A call of the unload is "of the driver" when FREEHOOK.VXD stored it and
 * its return address is the device descriptor block that FREEHOOK_ARM
 * found plus one of the sites. All others are counted as calls of other
 * code; a call of the driver that FREEHOOK.VXD did not store, or of a
 * cycle whose block was not found, is among them. Their results do not
 * change the class of the cycle.
 *
 * A cycle is
 *   failed  when a stored call of the driver returned 0;
 *   clean   when it is not failed, the four results are 2, 0, 0 and 2,
 *           FREEHOOK_ARM and FREEHOOK_READ succeeded, FREEHOOK_ARM found
 *           the block, FREEHOOK.VXD stored every call of the unload (it
 *           stores FREEHOOK_ENTRIES), and `expected` of them are of the
 *           driver;
 *   other   in every other case.
 *
 * The output has one line with the counts, the calls of the first cycle,
 * of the first failed one and of the first other one, and a line that
 * reports whether FREEHOOK.VXD was unloaded at the end.
 */
#include <windows.h>
#include "freehook.h"

#define SITES 16

typedef struct {
    DWORD before, load, name, after;
    DWORD block;            /* 0: FREEHOOK_ARM found no device */
    DWORD armed, got;       /* errors of the two DeviceIoControl calls, or 0 */
    DWORD own, own_zero;    /* calls of the driver among the stored ones */
    FreeHookRead calls;
} Cycle;

static HANDLE s_out;
static long s_sites[SITES];
static DWORD s_site_count;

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

static int is_site(DWORD block, DWORD from)
{
    DWORD i;

    for (i = 0; i < s_site_count; i++) {
        if (from == block + (DWORD)s_sites[i]) {
            return 1;
        }
    }
    return 0;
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
        if (c->block != 0 && is_site(c->block, c->calls.calls[i].from)) {
            c->own++;
            if (c->calls.calls[i].result == 0) {
                c->own_zero++;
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

        if (c->block != 0 && is_site(c->block, call->from)) {
            wsprintfA(text, " driver%ld(%08lX)=%lX", (long)(call->from - c->block), call->handle,
                      call->result);
        } else {
            wsprintfA(text, " %08lX(%08lX)=%lX", call->from, call->handle, call->result);
        }
        put(text);
    }
    put("\r\n");
}

static void run(HANDLE hook, const char *dir, const char *name, DWORD count, DWORD expected)
{
    Cycle c, first, failed, other;
    char text[300];
    DWORD start = GetTickCount();
    DWORD clean = 0, fail = 0, rest = 0, fail_at = 0, rest_at = 0;
    DWORD own = 0, own_zero = 0, foreign = 0, foreign_zero = 0, state = 0;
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
        if (c.own_zero != 0) {
            if (fail++ == 0) {
                failed = c;
                fail_at = i;
            }
        } else if (c.before == 2 && c.load == 0 && c.name == 0 && c.after == 2 && c.armed == 0 &&
                   c.got == 0 && c.block != 0 && c.calls.count <= FREEHOOK_ENTRIES &&
                   c.own == expected) {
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
    char *file, *name, *text;
    DWORD count, expected, err;
    HANDLE hook;
    int n;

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
    if (*name == '\0') {
        put("usage: FREERUN.EXE outfile name count expected sites\r\n");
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
    put("done\r\n");
    CloseHandle(s_out);
    return 0;
}
