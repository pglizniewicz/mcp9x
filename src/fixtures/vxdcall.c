/*
 * VXDCALL - device control calls with wrong parameters for MCP9X.VXD
 * (src/vxd). It is not part of the product.
 *
 * Usage: VXDCALL.EXE outfile [seconds]
 *
 * The program opens the loaded driver by its name, "\\.\MCP9X", and makes
 * the calls of s_cases one after the other. It writes one line per call
 * to outfile: "ok" or "WRONG", the name of the case, the error, the byte
 * count and what was expected. The last line is "done", the number of the
 * cases and the number of the wrong ones. The file is flushed after each
 * line and before each call, so when a call stops Windows, the file ends
 * with the name of that call.
 *
 * The buffers are parts of an area with these pages:
 *
 *   0  memory that can be written    2  not committed
 *   1  memory that can only be read  3  memory that can be written
 *
 * KERNEL32 checks the addresses before it calls the driver. It returns
 * the error 87 for memory that the program cannot use, but it passes calls
 * with the address 0 or the address C0001000h of system memory to the driver
 * (measured on Windows 95 retail and Windows 98 SE, docs/TESTING.md,
 * "Wrong calls of the driver"). In s_cases the first letter of the
 * expected error says which of the two returns it: K for KERNEL32, D for
 * the driver.
 *
 * With seconds, the program does not run s_cases. One thread commits and
 * decommits page 2 in a loop, while another calls the driver with its
 * output buffer there. In some of the calls the page is decommitted after
 * KERNEL32 has checked it; then only the driver can detect that. The last
 * line has
 * the number of the calls that succeeded, that KERNEL32 refused, that the
 * driver refused, and that ended in another way.
 */
#include <windows.h>

#include "mcp9x_vxd.h"
#include "vxdid.h"

#define PAGE     4096UL
#define PAGES    4
#define NO_CHECK 0xFFFFFFFFUL   /* byte count that is not checked */

/* Places of a buffer: an offset into the area, or one of these. */
#define AT_NULL   0x80000000UL
#define AT_LOW    0x80000001UL  /* 00001000h, memory of MS-DOS */
#define AT_SYSTEM 0x80000002UL  /* C0001000h, memory of the system */
#define AT_TOP    0x80000003UL  /* FFFFFFFCh: the end is beyond the last address */
#define NO_COUNT  0x80000004UL  /* the count goes to a variable of the program */

#define RW    0x0100UL          /* in page 0 */
#define RW2   0x0200UL
#define RO    (PAGE + 0x100)    /* in page 1 */
#define NONE  (2 * PAGE + 0x100)
#define RW_RO (PAGE - 4)        /* the last 4 bytes of page 0, then page 1 */
#define RO_NONE (2 * PAGE - 4)
#define NONE_RW (3 * PAGE - 4)

#define ILEN  sizeof(Mcp9xVxdIn)
#define OLEN  sizeof(Mcp9xVxdVersion)

typedef struct {
    const char *name;
    DWORD code;
    DWORD in, in_size;
    DWORD out, out_size;
    DWORD count;                /* place of the byte count */
    DWORD size_field;           /* first field of the input, 0 = the right one */
    DWORD iface;                /* second field, 0 = the right one */
    DWORD overlapped;           /* 1 = with an OVERLAPPED structure, through a
                                   handle that was opened for such calls */
    DWORD error;                /* expected: D(error of the driver) or K */
} Case;

#define D(error) (error)
#define K        87             /* ERROR_INVALID_PARAMETER of KERNEL32 */

#define GV MCP9X_IOCTL_GET_VERSION

static const Case s_cases[] = {
    { "a right call",               GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 },
    { "a larger output buffer",     GV, RW, ILEN, RW2, 100, NO_COUNT, 0, 0, 0, 0 },
    { "input in read-only memory",  GV, RO, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 },
    { "input over two pages",       GV, RW_RO, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 },
    { "another interface",          GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0x12345678UL, 0, 0 },
    { "control code 2",              2, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(50) },
    { "control code 7FFFFFFFh", 0x7FFFFFFFUL, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(50) },
    { "input size 0",               GV, RW, 0, RW2, OLEN, NO_COUNT, 0, 0, 0, D(87) },
    { "input 1 byte short",         GV, RW, ILEN - 1, RW2, OLEN, NO_COUNT, 0, 0, 0, D(87) },
    { "input 1 byte long",          GV, RW, ILEN + 1, RW2, OLEN, NO_COUNT, 0, 0, 0, D(87) },
    { "wrong size field",           GV, RW, ILEN, RW2, OLEN, NO_COUNT, 12, 0, 0, D(87) },
    { "output size 0",              GV, RW, ILEN, RW2, 0, NO_COUNT, 0, 0, 0, D(122) },
    { "output 1 byte short",        GV, RW, ILEN, RW2, OLEN - 1, NO_COUNT, 0, 0, 0, D(122) },
    { "input at 0",                 GV, AT_NULL, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "output at 0",                GV, RW, ILEN, AT_NULL, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "input below 4 MB",           GV, AT_LOW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output below 4 MB",          GV, RW, ILEN, AT_LOW, OLEN, NO_COUNT, 0, 0, 0, K },
    { "input in system memory",     GV, AT_SYSTEM, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "output in system memory",    GV, RW, ILEN, AT_SYSTEM, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "input beyond the last address", GV, AT_TOP, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output beyond the last address", GV, RW, ILEN, AT_TOP, OLEN, NO_COUNT, 0, 0, 0, K },
    { "input not committed",        GV, NONE, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output not committed",       GV, RW, ILEN, NONE, OLEN, NO_COUNT, 0, 0, 0, K },
    { "end of the input not committed", GV, RO_NONE, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "start of the output not committed", GV, RW, ILEN, NONE_RW, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output in read-only memory", GV, RW, ILEN, RO, OLEN, NO_COUNT, 0, 0, 0, K },
    { "end of the output read-only", GV, RW, ILEN, RW_RO, OLEN, NO_COUNT, 0, 0, 0, K },
    { "count in read-only memory",  GV, RW, ILEN, RW2, OLEN, RO, 0, 0, 0, K },
    { "count not committed",        GV, RW, ILEN, RW2, OLEN, NONE, 0, 0, 0, K },
    { "count in system memory",     GV, RW, ILEN, RW2, OLEN, AT_SYSTEM, 0, 0, 0, D(998) },
    { "an overlapped call",         GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 1, D(87) },
    { "a right call at the end",    GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 }
};

#define CASES ((int)(sizeof(s_cases) / sizeof(s_cases[0])))

static HANDLE s_out;
static HANDLE s_driver;
static HANDLE s_driver_ov;      /* opened with FILE_FLAG_OVERLAPPED */
static char  *s_area;

static void put(const char *text)
{
    DWORD written;

    WriteFile(s_out, text, (DWORD)lstrlenA(text), &written, NULL);
    FlushFileBuffers(s_out);
}

static void *place(DWORD at)
{
    switch (at) {
    case AT_NULL:   return NULL;
    case AT_LOW:    return (void *)0x00001000UL;
    case AT_SYSTEM: return (void *)0xC0001000UL;
    case AT_TOP:    return (void *)0xFFFFFFFCUL;
    }
    return s_area + at;
}

/* Page 1 is writable while the inputs are written. */
static void write_inputs(DWORD size_field, DWORD iface)
{
    static const DWORD at[] = { RW, RO, RW_RO };
    DWORD old;
    int i;

    VirtualProtect(s_area + PAGE, PAGE, PAGE_READWRITE, &old);
    for (i = 0; i < 3; i++) {
        Mcp9xVxdIn *in = (Mcp9xVxdIn *)(s_area + at[i]);

        in->size = size_field;
        in->iface = iface;
    }
    /* Writes the first field of the input that ends in page 2. */
    *(DWORD *)(s_area + RO_NONE) = size_field;
    VirtualProtect(s_area + PAGE, PAGE, PAGE_READONLY, &old);
}

/* A function with _try saves only the registers that its own code changes
   (docs/TESTING.md, "`_try` and `_except` of Open Watcom"). */
void seh_regs(void);
#pragma aux seh_regs = "nop" modify [ebx ecx edx esi edi];

/* Returns the error of the call, or C0000005h for any exception that a DLL
   of Windows raised in this program. */
static DWORD call(const Case *c, DWORD *count, OVERLAPPED *overlapped)
{
    DWORD err;

    seh_regs();
    _try {
        SetLastError(0);
        err = DeviceIoControl(overlapped ? s_driver_ov : s_driver, c->code, place(c->in),
                              c->in_size, place(c->out), c->out_size, count, overlapped)
                  ? 0
                  : GetLastError();
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        err = 0xC0000005UL;
    }
    return err;
}

/* Returns 1 when the result is the expected one. */
static int run(const Case *c)
{
    const Mcp9xVxdVersion *v = (const Mcp9xVxdVersion *)place(c->out);
    DWORD own = 0xAAAAAAAAUL;
    DWORD *count = c->count == NO_COUNT ? &own : (DWORD *)place(c->count);
    OVERLAPPED overlapped;
    char text[256];
    DWORD err;
    int right;

    write_inputs(c->size_field ? c->size_field : ILEN, c->iface ? c->iface : MCP9X_VXD_INTERFACE);
    ZeroMemory(s_area + RW2, 0x200);
    ZeroMemory(&overlapped, sizeof(overlapped));
    overlapped.hEvent = CreateEventA(NULL, TRUE, FALSE, NULL);
    put(c->name);
    err = call(c, count, c->overlapped ? &overlapped : NULL);
    right = err == c->error;
    if (right && err == 0) {
        right = own == OLEN && v->size == OLEN && v->iface == MCP9X_VXD_INTERFACE &&
                v->version == MCP9X_DAEMON_VERSION;
    }
    wsprintfA(text, ": %s, error %lu (%lu expected), count %08lX\r\n",
              (LPSTR)(right ? "ok" : "WRONG"), err, c->error, own);
    put(text);
    CloseHandle(overlapped.hEvent);
    return right;
}

static volatile LONG s_end;

static DWORD WINAPI commit_and_decommit(LPVOID arg)
{
    (void)arg;
    while (!s_end) {
        /* cppcheck-suppress leakReturnValNotUsed */
        VirtualAlloc(s_area + 2 * PAGE, PAGE, MEM_COMMIT, PAGE_READWRITE);
        Sleep(0);
        VirtualFree(s_area + 2 * PAGE, PAGE, MEM_DECOMMIT);
        Sleep(0);
    }
    return 0;
}

static void race(DWORD seconds)
{
    static const Case c = { "race", GV, RW, ILEN, NONE, OLEN, NO_COUNT, 0, 0, 0, 0 };
    DWORD good = 0, windows = 0, driver = 0, other = 0, last = 0;
    DWORD start = GetTickCount();
    char text[160];
    HANDLE thread;
    DWORD id;

    write_inputs(ILEN, MCP9X_VXD_INTERFACE);
    thread = CreateThread(NULL, 0, commit_and_decommit, NULL, 0, &id);
    if (!thread) {
        put("no thread\r\n");
        return;
    }
    while (GetTickCount() - start < seconds * 1000) {
        DWORD count = 0;
        DWORD err = call(&c, &count, NULL);

        if (err == 0) {
            good++;
        } else if (err == K) {
            windows++;
        } else if (err == 998) {
            driver++;
        } else {
            other++;
            last = err;
        }
    }
    s_end = 1;
    WaitForSingleObject(thread, INFINITE);
    CloseHandle(thread);
    wsprintfA(text, "done, race: %lu succeeded, %lu refused by KERNEL32, %lu by the driver, "
                    "%lu other (last %08lX)\r\n", good, windows, driver, other, last);
    put(text);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char text[80];
    DWORD seconds = 0;
    int wrong = 0;
    char *p;
    int i;

    (void)inst;
    (void)prev;
    (void)show;
    for (p = cmd; *p && *p != ' '; p++) {
        /* the end of the file name */
    }
    if (*p) {
        *p++ = '\0';
        for (; *p >= '0' && *p <= '9'; p++) {
            seconds = seconds * 10 + (DWORD)(*p - '0');
        }
    }
    s_out = CreateFileA(cmd, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    s_area = VirtualAlloc(NULL, PAGES * PAGE, MEM_RESERVE, PAGE_READWRITE);
    /* Commits the pages 0, 1 and 3 of the reserved area. */
    if (!s_area ||
        /* cppcheck-suppress leakReturnValNotUsed */
        !VirtualAlloc(s_area, 2 * PAGE, MEM_COMMIT, PAGE_READWRITE) ||
        /* cppcheck-suppress leakReturnValNotUsed */
        !VirtualAlloc(s_area + 3 * PAGE, PAGE, MEM_COMMIT, PAGE_READWRITE)) {
        put("no memory\r\n");
        return 2;
    }
    s_driver = CreateFileA("\\\\.\\MCP9X", 0, 0, NULL, 0, 0, NULL);
    if (s_driver == INVALID_HANDLE_VALUE) {
        wsprintfA(text, "the driver is not loaded, error %lu\r\n", GetLastError());
        put(text);
        return 2;
    }
    if (seconds) {
        race(seconds);
        return 0;
    }
    s_driver_ov = CreateFileA("\\\\.\\MCP9X", 0, 0, NULL, 0, FILE_FLAG_OVERLAPPED, NULL);
    for (i = 0; i < CASES; i++) {
        if (!run(&s_cases[i])) {
            wrong++;
        }
    }
    CloseHandle(s_driver_ov);
    CloseHandle(s_driver);
    wsprintfA(text, "done, %d cases, %d wrong\r\n", CASES, wrong);
    put(text);
    CloseHandle(s_out);
    return wrong ? 1 : 0;
}
