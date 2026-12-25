/*
 * MEMHOLD - a program with memory whose content is known, for the trial of
 * physical memory (tools/physmem_run.py). It is not part of the product.
 *
 * Usage: MEMHOLD.EXE outfile seconds
 *
 * The program allocates PAGES pages. Page n begins with the 16 bytes of the
 * text "MCP9X-HOLD-nnnn" and its end. From byte 16 on it holds the 32-bit
 * values of the generator xorshift32 that starts from (n + 1) * 9E3779B1h,
 * so no two pages have the same 32-bit value at the same offset. The program
 * reads every page 20 times a second, so that Windows keeps the pages in
 * memory; VirtualLock does nothing on Windows 9x. After the given time it
 * writes the first SAVED pages, as they are then, to outfile.
 */
#include <windows.h>

#define PAGE   4096UL
#define PAGES  1024UL
#define SAVED  20UL

static DWORD number(const char *s)
{
    DWORD v = 0;

    while (*s >= '0' && *s <= '9') {
        v = v * 10 + (DWORD)(*s++ - '0');
    }
    return v;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    static volatile BYTE s_sink;
    char name[MAX_PATH];
    BYTE *area;
    HANDLE out;
    DWORD i, n, end, written;

    (void)inst;
    (void)prev;
    (void)show;
    for (n = 0; cmd[n] != '\0' && cmd[n] != ' ' && n < sizeof(name) - 1; n++) {
        name[n] = cmd[n];
    }
    name[n] = '\0';
    if (cmd[n] != ' ') {
        return 2;
    }
    end = GetTickCount() + 1000 * number(cmd + n + 1);
    area = VirtualAlloc(NULL, PAGES * PAGE, MEM_COMMIT, PAGE_READWRITE);
    if (!area) {
        return 3;
    }
    for (n = 0; n < PAGES; n++) {
        DWORD *page = (DWORD *)(area + n * PAGE);
        DWORD value = (n + 1) * 0x9E3779B1UL;

        for (i = 4; i < PAGE / 4; i++) {
            value ^= value << 13;
            value ^= value >> 17;
            value ^= value << 5;
            page[i] = value;
        }
        /* The text has 15 characters and is written in two parts, so that
           this program file does not contain the text that the tool looks
           for. */
        wsprintfA((char *)page, "MCP9X-%s-%04lu", (LPSTR)"HOLD", n);
    }
    while ((LONG)(end - GetTickCount()) > 0) {
        for (n = 0; n < PAGES; n++) {
            s_sink = area[n * PAGE];
        }
        Sleep(50);
    }
    out = CreateFileA(name, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (out == INVALID_HANDLE_VALUE) {
        return 4;
    }
    WriteFile(out, area, SAVED * PAGE, &written, NULL);
    CloseHandle(out);
    return written == SAVED * PAGE ? 0 : 5;
}
