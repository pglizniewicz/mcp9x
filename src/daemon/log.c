/*
 * log.c - diagnostic log of the daemon (MCP9X.LOG next to the executable,
 * when Log=1 in MCP9X.INI).
 *
 * Any thread appends a line to a ring in memory; the io thread writes the
 * ring to the file, which stays open. WriteFile and FlushFileBuffers
 * through an open handle were measured to return while Win16Mutex is held
 * (docs/STALL.md). A thread that ends the process writes the ring itself
 * first.
 *
 * Before the driver resets the machine, the thread of hardreset.c closes
 * the file, when the driver has set its time-out for that (hardreset.c):
 * after such a reset a closed file is complete on the disk, and
 * an open one can have its old size (PLAN.md 4.2.3). Lines that arrive
 * while the file is closed stay in the ring.
 */
#include "mcp9x.h"

#define RING_SIZE 16384

static CRITICAL_SECTION s_lock;
static CRITICAL_SECTION s_flush_lock;   /* one log_flush() at a time */
static char             s_ring[RING_SIZE];
static u32              s_used;
static HANDLE           s_file = INVALID_HANDLE_VALUE;
static int              s_ready;
static int              s_on;           /* log_init() has opened the file */

static void open_file(void)
{
    char path[MAX_PATH + 16];

    str_put(str_put(path, g_exe_dir), "MCP9X.LOG");
    s_file = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, OPEN_ALWAYS,
                         FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_file != INVALID_HANDLE_VALUE) {
        SetFilePointer(s_file, 0, NULL, FILE_END);
    }
}

void log_init(void)
{
    InitializeCriticalSection(&s_lock);
    InitializeCriticalSection(&s_flush_lock);
    s_ready = 1;
    if (!g_cfg.log) {
        return;
    }
    open_file();
    s_on = s_file != INVALID_HANDLE_VALUE;
}

void log_text(const char *text)
{
    char stamp[16];
    u32 n = str_len(text);
    u32 sn;

    if (!s_ready || !s_on) {
        return;
    }
    sn = (u32)(str_put(str_put_u(stamp, GetTickCount()), " ") - stamp);
    EnterCriticalSection(&s_lock);
    if (s_used + sn + n + 2 <= RING_SIZE) {
        mem_copy(s_ring + s_used, stamp, sn);
        mem_copy(s_ring + s_used + sn, text, n);
        s_used += sn + n;
        s_ring[s_used++] = '\r';
        s_ring[s_used++] = '\n';
    }
    LeaveCriticalSection(&s_lock);
}

void log_text_u(const char *text, u32 v)
{
    char line[160];
    u32 n = str_len(text);

    if (n > sizeof(line) - 12) {
        n = sizeof(line) - 12;
    }
    mem_copy(line, text, n);
    str_put_u(line + n, v);
    log_text(line);
}

void log_text_x(const char *text, u32 v)
{
    static const char digits[] = "0123456789ABCDEF";
    char line[160];
    u32 n = str_len(text);
    int shift;

    if (n > sizeof(line) - 12) {
        n = sizeof(line) - 12;
    }
    mem_copy(line, text, n);
    for (shift = 28; shift >= 0; shift -= 4) {
        line[n++] = digits[(v >> shift) & 15];
    }
    line[n] = '\0';
    log_text(line);
}

/* Writes the ring to the file. The caller holds s_flush_lock. Returns 1
   when it wrote something. */
static int write_ring(void)
{
    static char copy[RING_SIZE];
    DWORD put;
    u32 n;

    EnterCriticalSection(&s_lock);
    n = s_used;
    mem_copy(copy, s_ring, n);
    s_used = 0;
    LeaveCriticalSection(&s_lock);
    /* While a file is open, Windows writes its clusters to the disk by
       itself, but it does not write the changed size of the file. After a
       reset without a shutdown the size in the directory entry would then
       be too small for the clusters (PLAN.md section 10, item 19).
       FlushFileBuffers writes the size too. */
    if (n && WriteFile(s_file, copy, n, &put, NULL) && put) {
        FlushFileBuffers(s_file);
        return 1;
    }
    return 0;
}

void log_flush(void)
{
    if (!s_on) {
        return;
    }
    EnterCriticalSection(&s_flush_lock);
    if (s_file != INVALID_HANDLE_VALUE) {
        write_ring();
    }
    LeaveCriticalSection(&s_flush_lock);
}

void log_close(void)
{
    if (!s_on) {
        return;
    }
    EnterCriticalSection(&s_flush_lock);
    if (s_file != INVALID_HANDLE_VALUE) {
        if (!write_ring()) {
            FlushFileBuffers(s_file);
        }
        CloseHandle(s_file);
        s_file = INVALID_HANDLE_VALUE;
    }
    LeaveCriticalSection(&s_flush_lock);
}

void log_reopen(void)
{
    if (!s_on) {
        return;
    }
    EnterCriticalSection(&s_flush_lock);
    if (s_file == INVALID_HANDLE_VALUE) {
        open_file();
    }
    LeaveCriticalSection(&s_flush_lock);
}
