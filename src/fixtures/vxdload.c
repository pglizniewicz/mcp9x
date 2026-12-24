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
 */
#include <windows.h>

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

static void run(const char *dir, const char *name)
{
    char device[MAX_PATH + 8];
    char path[MAX_PATH + 24];
    char text[MAX_PATH + 100];
    DWORD before, load, by_name;
    HANDLE h;

    wsprintfA(device, "\\\\.\\%s", (LPSTR)name);
    wsprintfA(path, "\\\\.\\%s%s.VXD", (LPSTR)dir, (LPSTR)name);
    put(name);
    before = try_name(device);
    h = open_vxd(path, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, &load);
    by_name = try_name(device);
    if (h != INVALID_HANDLE_VALUE) {
        CloseHandle(h);
    }
    wsprintfA(text, ": before %lu, load %lu, name %lu, after %lu\r\n", before, load, by_name,
              try_name(device));
    put(text);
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
        if (*name) {
            run(dir, name);
        }
    }
    put("done\r\n");
    CloseHandle(s_out);
    return 0;
}
