/*
 * KERNHOLD - loads KERNPAT.VXD (kernpat.h), writes where its pattern pages
 * are, and keeps the device loaded until the file outfile.END exists or
 * the given number of seconds has passed, so that tools/kernread_run.py
 * can read the pages with the command for the memory of the system. It is
 * not part of the product.
 *
 * Usage: KERNHOLD.EXE outfile seconds
 *
 * The program first deletes the file outfile.END, which an earlier run can
 * have left. It loads KERNPAT.VXD from its own directory, as VXDLOAD.EXE
 * loads a driver (the handle of the load keeps the device loaded), calls
 * KERNPAT_GET, and writes one line to outfile:
 *
 *   KERNPAT: step S, reservation R, pages P, pattern at A; errors: load E,
 *   get E; _PageReserve returned V, _PageCommit returned V
 *
 * S, R, P, A and the two values V are the fields step, reservation, pages,
 * pattern, reserved and committed of the KernPatState, the addresses and
 * the two values as 8 hexadecimal digits. The errors are those of
 * CreateFileA and of DeviceIoControl, or 0. When the load fails, when the
 * call fails, or when the call returns something other than a KernPatState
 * of this version, the fields are 0, and "get" has the error 13
 * (ERROR_INVALID_DATA) in the last case.
 *
 * The program closes outfile after that line, so that another program can
 * read it, and it ends there when the load failed. Otherwise it waits
 * until a file outfile.END exists, for which it looks 10 times a second,
 * or until the given number of seconds has passed since its start. It
 * closes the handle of the load, tries to open the device by its name
 * (the error 2 is expected: no such device is loaded), and appends a
 * second line to outfile:
 *
 *   KERNPAT: the wait ended: W; the handle of the load was closed; the open
 *   of the device by its name then returned the error E (0 means that the
 *   open succeeded)
 *
 * W is "the .END file existed" when the wait ended because outfile.END
 * existed, and "the given number of seconds had passed" otherwise: the
 * handle of the load can then have been closed before the reading tool had
 * finished.
 *
 * Exit status: 0; 2 when outfile is missing or too long, when no blank
 * follows it, or when the first line cannot be written (the handle of the
 * load is closed then, too). The seconds are the decimal digits directly
 * after the one blank that follows outfile; without a digit there they
 * are 0.
 */
#include <windows.h>
#include "kernpat.h"

static DWORD number(const char *s)
{
    DWORD v = 0;

    while (*s >= '0' && *s <= '9') {
        v = v * 10 + (DWORD)(*s++ - '0');
    }
    return v;
}

/* Writes text at the end of the file and closes the file. Another program
   can have the file open for a moment, so the open is tried for 2 s.
   Returns 0 when the file could not be opened or written. */
static int put(const char *name, DWORD how, const char *text)
{
    HANDLE out = INVALID_HANDLE_VALUE;
    DWORD written = 0;
    DWORD tries;
    BOOL good;

    for (tries = 0; tries < 20 && out == INVALID_HANDLE_VALUE; tries++) {
        if (tries != 0) {
            Sleep(100);
        }
        out = CreateFileA(name, GENERIC_WRITE, FILE_SHARE_READ, NULL, how,
                          FILE_ATTRIBUTE_NORMAL, NULL);
    }
    if (out == INVALID_HANDLE_VALUE) {
        return 0;
    }
    SetFilePointer(out, 0, NULL, FILE_END);
    good = WriteFile(out, text, (DWORD)lstrlenA(text), &written, NULL);
    FlushFileBuffers(out);
    CloseHandle(out);
    return good && written == (DWORD)lstrlenA(text);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char name[MAX_PATH];
    char stop[MAX_PATH + 8];
    char path[MAX_PATH + 24];
    char text[300];
    const char *ended = "the given number of seconds had passed";
    KernPatState state;
    HANDLE device, other;
    DWORD n, end, load, get, after, got;

    (void)inst;
    (void)prev;
    (void)show;
    end = GetTickCount();
    for (n = 0; cmd[n] != '\0' && cmd[n] != ' ' && n < sizeof(name) - 1; n++) {
        name[n] = cmd[n];
    }
    name[n] = '\0';
    if (n == 0 || cmd[n] != ' ') {
        return 2;
    }
    end += 1000 * number(cmd + n + 1);
    wsprintfA(stop, "%s.END", (LPSTR)name);
    DeleteFileA(stop);

    n = GetModuleFileNameA(NULL, text, MAX_PATH);
    while (n > 0 && text[n - 1] != '\\') {
        n--;
    }
    text[n] = '\0';
    wsprintfA(path, "\\\\.\\%sKERNPAT.VXD", (LPSTR)text);
    ZeroMemory(&state, sizeof(state));
    load = 0;
    get = 0;
    device = CreateFileA(path, 0, 0, NULL, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    if (device == INVALID_HANDLE_VALUE) {
        load = GetLastError();
    } else {
        got = 0;
        if (!DeviceIoControl(device, KERNPAT_GET, NULL, 0, &state, sizeof(state), &got, NULL)) {
            get = GetLastError();
            ZeroMemory(&state, sizeof(state));
        } else if (got != sizeof(state) || state.magic != KERNPAT_MAGIC
                   || state.version != KERNPAT_VERSION) {
            get = ERROR_INVALID_DATA;
            ZeroMemory(&state, sizeof(state));
        }
    }
    wsprintfA(text,
              "KERNPAT: step %lu, reservation %08lX, pages %lu, pattern at %08lX; errors: load "
              "%lu, get %lu; _PageReserve returned %08lX, _PageCommit returned %08lX\r\n",
              state.step, state.reservation, state.pages, state.pattern, load, get,
              state.reserved, state.committed);
    if (!put(name, CREATE_ALWAYS, text)) {
        if (device != INVALID_HANDLE_VALUE) {
            CloseHandle(device);
        }
        return 2;
    }
    if (device == INVALID_HANDLE_VALUE) {
        return 0;
    }
    while ((LONG)(end - GetTickCount()) > 0) {
        if (GetFileAttributesA(stop) != 0xFFFFFFFFUL) {
            ended = "the .END file existed";
            break;
        }
        Sleep(100);
    }
    CloseHandle(device);
    after = 0;
    other = CreateFileA("\\\\.\\KERNPAT", 0, 0, NULL, 0, 0, NULL);
    if (other == INVALID_HANDLE_VALUE) {
        after = GetLastError();
    } else {
        CloseHandle(other);
    }
    wsprintfA(text,
              "KERNPAT: the wait ended: %s; the handle of the load was closed; the open of the "
              "device by its name then returned the error %lu (0 means that the open succeeded)"
              "\r\n",
              (LPSTR)ended, after);
    put(name, OPEN_EXISTING, text);
    return 0;
}
