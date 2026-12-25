/*
 * PROCMEM - prints how much memory the processes with given file names
 * have, for the readings of tools/memleak_run.py. It is not part of the
 * product.
 *
 * Usage: PROCMEM.EXE outfile name...
 *
 * The program writes one line for each process whose file name ends with
 * one of the names. The line has the pages of its private arena (00400000h
 * to 7FFFFFFFh) that are committed and that are only reserved, the number
 * of committed areas, and the bytes of the used and of the free blocks of
 * its heaps (Toolhelp).
 * The last line is "done".
 */
#include <windows.h>
#include <tlhelp32.h>

static HANDLE s_out;

static void put(const char *text)
{
    DWORD written;

    WriteFile(s_out, text, (DWORD)lstrlenA(text), &written, NULL);
}

static int ends_with(const char *text, const char *end)
{
    int a = lstrlenA(text);
    int b = lstrlenA(end);

    return a >= b && lstrcmpiA(text + a - b, end) == 0;
}

static void heaps(DWORD pid, DWORD *used, DWORD *unused, DWORD *blocks, DWORD *count)
{
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPHEAPLIST, pid);
    HEAPLIST32 list;

    *used = *unused = *blocks = *count = 0;
    if (snap == INVALID_HANDLE_VALUE) {
        return;
    }
    list.dwSize = sizeof(list);
    if (Heap32ListFirst(snap, &list)) {
        do {
            HEAPENTRY32 e;

            (*count)++;
            e.dwSize = sizeof(e);
            if (Heap32First(&e, pid, list.th32HeapID)) {
                do {
                    if (e.dwFlags & LF32_FREE) {
                        *unused += e.dwBlockSize;
                    } else {
                        *used += e.dwBlockSize;
                        (*blocks)++;
                    }
                    e.dwSize = sizeof(e);
                } while (Heap32Next(&e));
            }
            list.dwSize = sizeof(list);
        } while (Heap32ListNext(snap, &list));
    }
    CloseHandle(snap);
}

static void one(const PROCESSENTRY32 *pe)
{
    HANDLE process = OpenProcess(PROCESS_QUERY_INFORMATION, FALSE, pe->th32ProcessID);
    MEMORY_BASIC_INFORMATION info;
    DWORD committed = 0, reserved = 0, areas = 0;
    DWORD used, unused, blocks, count;
    DWORD at = 0x00400000UL;
    char text[300];

    if (!process) {
        wsprintfA(text, "%s pid %08lX: not opened, error %lu\r\n", pe->szExeFile,
                  pe->th32ProcessID, GetLastError());
        put(text);
        return;
    }
    while (at < 0x80000000UL &&
           VirtualQueryEx(process, (LPCVOID)at, &info, sizeof(info)) == sizeof(info)) {
        if (info.RegionSize == 0) {
            break;
        }
        if (info.State == MEM_COMMIT) {
            committed += info.RegionSize / 4096;
            areas++;
        } else if (info.State == MEM_RESERVE) {
            reserved += info.RegionSize / 4096;
        }
        at = (DWORD)info.BaseAddress + info.RegionSize;
    }
    CloseHandle(process);
    heaps(pe->th32ProcessID, &used, &unused, &blocks, &count);
    wsprintfA(text, "%s pid %08lX: committed %lu pages in %lu areas, reserved %lu pages; "
                    "%lu heaps, used %lu bytes in %lu blocks, free %lu bytes\r\n",
              pe->szExeFile, pe->th32ProcessID, committed, areas, reserved, count, used, blocks,
              unused);
    put(text);
}

/* 1 when the file name of the process ends with one of the names, which
   are separated by spaces. */
static int wanted(const char *file, const char *names)
{
    char name[MAX_PATH];

    while (*names) {
        int n = 0;

        while (*names == ' ') {
            names++;
        }
        while (*names && *names != ' ') {
            if (n < MAX_PATH - 1) {
                name[n++] = *names;
            }
            names++;
        }
        name[n] = '\0';
        if (n > 0 && ends_with(file, name)) {
            return 1;
        }
    }
    return 0;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    PROCESSENTRY32 pe;
    HANDLE snap;
    char *names;

    (void)inst;
    (void)prev;
    (void)show;
    for (names = cmd; *names && *names != ' '; names++) {
        /* the end of the file name */
    }
    if (!*names) {
        return 2;
    }
    *names++ = '\0';
    s_out = CreateFileA(cmd, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    pe.dwSize = sizeof(pe);
    if (snap != INVALID_HANDLE_VALUE && Process32First(snap, &pe)) {
        do {
            if (wanted(pe.szExeFile, names)) {
                one(&pe);
            }
            pe.dwSize = sizeof(pe);
        } while (Process32Next(snap, &pe));
    }
    if (snap != INVALID_HANDLE_VALUE) {
        CloseHandle(snap);
    }
    put("done\r\n");
    CloseHandle(s_out);
    return 0;
}
