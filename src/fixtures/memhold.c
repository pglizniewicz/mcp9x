/*
 * MEMHOLD - a program with memory whose content is known, for the trial of
 * physical memory (tools/physmem_run.py). It is not part of the product.
 *
 * Usage: MEMHOLD.EXE outfile seconds
 *
 * The program allocates PAGES pages. Page n begins with the 16 characters
 * "MCP9X-MEMHOLD-nn", and each further byte is 7 * offset + n. It reads
 * every page 20 times a second, so that Windows keeps the pages in memory.
 * After the given time it writes the pages, as they are then, to outfile.
 */
#include <windows.h>

#define PAGE   4096UL
#define PAGES  20UL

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
        BYTE *page = area + n * PAGE;

        for (i = 16; i < PAGE; i++) {
            page[i] = (BYTE)(7 * i + n);
        }
        /* The name comes last and in two parts, so that this program file
           does not contain the text that the tool looks for. */
        wsprintfA((char *)page, "MCP9X-%s-%02lu", (LPSTR)"MEMHOLD", n);
        page[16] = (BYTE)(7 * 16 + n);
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
    WriteFile(out, area, PAGES * PAGE, &written, NULL);
    CloseHandle(out);
    return written == PAGES * PAGE ? 0 : 5;
}
