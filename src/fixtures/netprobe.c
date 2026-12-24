/*
 * NETPROBE - probe for the thread model of MCP9X.EXE (PLAN.md 4.1.1 and
 * section 10, items 1, 9 and 11). Not part of the product.
 *
 * Usage: NETPROBE.EXE [port] [/poll] [/service]
 *        (/child, /sleep, /exitwait and /vxdhold are the children it
 *        starts itself)
 *
 *   port      TCP port to listen on (default 9801)
 *   /poll     select() with a zero timeout plus Sleep(50) instead of
 *             select() with a 200 ms timeout
 *   /service  call RegisterServiceProcess, as a RunServices program does
 *
 * The main thread runs one select() loop over non-blocking Winsock 1.1
 * sockets and calls KERNEL32 and WSOCK32 only. A client sends one-letter
 * commands, each on a line of its own, and gets one line back:
 *
 *   p   "p TICK PASSES GAP ALLGAP": tick count, loop passes, the longest
 *       time between two loop passes since the last p, and since the start
 *   v   Windows version and the loop mode
 *   s   state of every probe: NAME=STATE,MS,ERROR,DETAIL
 *       STATE 0 = not run, 1 = running (MS so far), 2 = done
 *   i   what the last I or J probe that succeeded read from
 *       MCPPROBE.VXD: "i none", or "i KEY" with the key of that probe and
 *       then, on the same line, ddb=HEX fault=HEX opens=N closes=N calls=N
 *       other=N msgs=HEX:N,...; msgs has the system control messages that
 *       the driver has counted, by their number
 *   j   the McpProbeFlushed that the last B, R or z probe has read:
 *       "j none", or "j step=N unit=N done=HEX start=N total=N guard=N
 *       fired=N", followed by UNIT:ERROR,MS for every unit of "done"
 *   =   "= UNITS FLAGS GUARD DELAY COMMIT BULK": the parameters of B and
 *       R. The first two are hexadecimal and, with GUARD, go to the driver
 *       (McpProbeFlush). R waits DELAY ms after its writes and then does
 *       what COMMIT selects: 0 does nothing, 1 runs the q probe, 2 the 7
 *       probe, 3 the 8 probe, 4 the 9 probe, 5 the m probe. With a BULK
 *       that is not 0, R writes the bulk files before the test files
 *   b   "b MS BYTES BULK TEST": how long the last R with a BULK that is
 *       not 0 took for the bulk files, the bytes that it wrote to them on
 *       both drives, and the tick counts (hexadecimal) in the sectors of
 *       the last bulk files and of the last write of S or R to the test
 *       files. The answer is valid when R has ended
 *   x   end the program
 *
 * and the probes ("ok X", or "busy X" while the last run of X has not
 * returned):
 *
 *   r   registry read          w   registry write
 *   g   GetFileAttributesA of the Windows directory
 *   e   FindFirstFileA .. FindClose over the Windows directory
 *   o   CreateFileA and CloseHandle of WIN.INI
 *   f   ReadFile of 2 KB through a handle that was open before
 *   F   create an 8 KB file in the temporary directory, flush, delete
 *   A   WriteFile of 1 KB and FlushFileBuffers through a handle that was
 *       open before (NETPROBE.LOG in the temporary directory)
 *   t   Toolhelp32 process list
 *   c   CreateProcess of a Win32 child, wait for its exit
 *   d   CreateProcess of COMMAND.COM /C REM, wait for its exit
 *   u   a USER call (FindWindowA of the taskbar)
 *   U   SendMessageTimeoutA(WM_NULL, SMTO_ABORTIFHUNG, 1000 ms) to the
 *       window that u found
 *   T   CreateThread, wait for the thread to end
 *   L   LoadLibraryA and FreeLibrary of VERSION.DLL
 *   a   HeapAlloc of 64 KB and VirtualAlloc of 1 MB
 *   M   CreateFileMappingA on the paging file and MapViewOfFile; DETAIL
 *       is the address of the view
 *   W   one datagram to the UDP socket that the select() loop watches;
 *       MS is the time until the loop has read it
 *   K   start a child that sleeps     k   TerminateProcess of that child
 *   P   OpenProcess, ReadProcessMemory and GetExitCodeProcess on the
 *       child of K
 *   Q   tell a second child, which waits for a named event, to return
 *       from WinMain; wait for its handle (process exit without a kill)
 *   X   tell a waiting thread to return; wait for its handle
 *   E   CreateEventA of a named event, SetEvent, CloseHandle
 *   G   GetModuleHandleA and GetProcAddress
 *   1   GetWindowsDirectoryA      2   GetSystemDirectoryA
 *   3   GetPrivateProfileStringA from WIN.INI
 *   4   GetTempPathA              5   GetModuleFileNameA
 *   6   GetVersionExA and GetLocalTime
 *
 * and the probes of Phase 4, steps 1 to 3, for MCPPROBE.VXD (mcpprobe.h),
 * which is in the same directory as NETPROBE.EXE:
 *
 *   V   CreateFileA of "\\.\<directory>\MCPPROBE.VXD" with
 *       FILE_FLAG_DELETE_ON_CLOSE: Windows loads the driver. The handle,
 *       called A below, stays open.
 *   l   as V, with the path that GetShortPathNameA returns for the file;
 *       DETAIL is the length of that path
 *   I   DeviceIoControl MCPPROBE_GET through A      C   CloseHandle of A
 *   N   CreateFileA of "\\.\MCPPROBE", without the flag: the name of a
 *       driver that is loaded. The handle, B, stays open.
 *   J   DeviceIoControl MCPPROBE_GET through B      n   CloseHandle of B
 *   H   start a child that opens the driver as V does and then sleeps;
 *       wait until it has the handle (ERROR is the error of its
 *       CreateFileA when it has none)
 *   h   TerminateProcess of that child
 *   Y   MCPPROBE_PULSE_NONE through A: returns with error 31
 *       (ERROR_GEN_FAILURE); DETAIL is the status byte of the keyboard
 *       controller plus 256 times the number of status reads
 *   Z   MCPPROBE_PULSE_RESET through A: resets the processor
 *   D   MCPPROBE_FAULT through A: a page fault in Ring 0. The field
 *       "fault" of the i line is the address of that instruction.
 *
 * and the probes of Phase 4, step 3, for the flush of the volumes:
 *
 *   O   CreateFileA of C:\MCPFLUSH.DAT and D:\MCPFLUSH.DAT, which creates
 *       a file that does not exist; the handles stay open. DETAIL has bit 0
 *       for C and bit 1 for D, and bit 4 for C and bit 5 for D when the
 *       file existed before
 *   S   WriteFile of FLUSH_SECTORS sectors of 512 bytes, one per call, at
 *       the end of both test files, which must be open; DETAIL is the
 *       number of bytes
 *   q   FlushFileBuffers of the test files     m   CloseHandle of them
 *   7   CreateFileA of each test file for reading, FlushFileBuffers of this
 *       second handle, CloseHandle
 *   8   for C and D: the volume locks of level 1, 2 and 3, one after the
 *       other, and then an unlock for each level that was taken. DETAIL
 *       has the number of levels taken for C in bits 0 to 3 and for D in
 *       bits 4 to 7, each written when the last lock call of that drive
 *       has returned, and in bits 8 to 15 the call that runs or was the
 *       last one: 16 * the drive (0, 1) + the level (1 to 3), + 8 for an
 *       unlock
 *   9   the locks of the 8 probe for C and then for D, without an unlock;
 *       the locks stay until the program ends
 *   B   MCPPROBE_FLUSH through A with the parameters of the = command;
 *       DETAIL is the "done" of the driver
 *   R   the bulk files when BULK is not 0, S, the wait, the probe that
 *       COMMIT names, and B in one thread
 *   z   MCPPROBE_FLUSHED through A             y   MCPPROBE_RELEASE
 *
 * A sector of the test data starts with "MCPFLUSH", the letter of the
 * drive, the tick count of the S or R probe (8 hexadecimal digits) and the
 * number of the sector in the file (4 digits). Each byte after them, at
 * position I of the sector, is (number + I) & FFh.
 *
 * The bulk files on C: and on D: are MCPBULK.DAT of BULK megabytes and
 * BULK_SMALL files of BULK_BLOCK bytes each, F00.DAT to F3F.DAT, in the
 * directory MCPBULK. R creates them and closes them. Their sectors have
 * the letter A on C: and B on D:, a tick count of their own, which R takes
 * before the first of them, and numbers that go on from one file to the
 * next. The 4 digits of the number are enough for a BULK of 31.
 *
 * Every probe has a thread of its own that exists from the start and
 * waits for an event: the select() loop only sets the event. (The first
 * version called CreateThread from the loop for every probe; on Windows
 * 98 SE that call did not return while HANG16 held Win16Mutex.)
 *
 * With HANG16.EXE holding Win16Mutex, the p lines show whether the loop
 * still runs, and the s line shows which probes return and which block.
 *
 * When select() fails three times in a row, as it does with Winsock
 * error 10050 after Windows 95 has suspended the machine, the loop
 * closes its sockets and listens again; the probes and their handles
 * stay.
 */
#include <windows.h>
#include <winsock.h>
#include <tlhelp32.h>

#include "mcpprobe.h"

#define DEFAULT_PORT 9801
#define MAX_CLIENTS  4
#define LINE_MAX     64
#define WAIT_CHILD   120000UL
#define FLUSH_SECTORS 79
#define BULK_BLOCK      16384
#define BULK_SMALL      64
#define TEST_FILES   2

typedef DWORD (*ProbeFn)(DWORD *detail);

typedef struct {
    char          key;
    const char   *name;
    ProbeFn       fn;
    HANDLE        go;       /* auto-reset event: run the probe once */
    volatile LONG state;
    DWORD         start;
    DWORD         ms;
    DWORD         err;
    DWORD         detail;
} Probe;

typedef struct {
    SOCKET s;
    int    len;
    char   line[LINE_MAX];
} Client;

static Client s_clients[MAX_CLIENTS];
static BOOL   s_poll;
static BOOL   s_quit;
static DWORD  s_passes;
static DWORD  s_gap;
static DWORD  s_gap_all;
static HANDLE s_sleeper;
static DWORD  s_sleeper_pid;
static HANDLE s_exit_child;         /* the child that Q asks to exit */
static HANDLE s_exit_child_go;
static HANDLE s_exit_thread;        /* the thread that X asks to return */
static HANDLE s_exit_thread_go;
static char   s_self[MAX_PATH];
static HWND   s_tray;
static char   s_windir[MAX_PATH];
static char   s_tmpdir[MAX_PATH];
static HANDLE s_read_handle = INVALID_HANDLE_VALUE;     /* WIN.INI */
static HANDLE s_log_handle = INVALID_HANDLE_VALUE;      /* NETPROBE.LOG */
static SOCKET s_wake_rx = INVALID_SOCKET;   /* read by the select() loop */
static SOCKET s_wake_tx = INVALID_SOCKET;   /* written by the W probe */
static HANDLE s_wake_seen;
static HANDLE s_vxd = INVALID_HANDLE_VALUE;     /* handle A: opened by path */
static HANDLE s_vxd2 = INVALID_HANDLE_VALUE;    /* handle B: opened by name */
static HANDLE s_vxd_child;                      /* the child that H starts */
static McpProbeState s_vxd_state;               /* what I or J read last */
static volatile char s_vxd_state_key;           /* 'I', 'J', or 0 for none */
static McpProbeFlushed s_flushed;               /* what B, R or z read last */
static volatile BOOL s_flushed_read;
static McpProbeFlush s_flush;                   /* set by the = command */
static DWORD s_flush_delay;
static DWORD s_flush_commit;
static DWORD s_flush_bulk;
static volatile DWORD s_bulk_ms;
static volatile DWORD s_bulk_bytes;
static volatile DWORD s_bulk_tick;
static volatile DWORD s_test_tick;
static HANDLE s_test_file[TEST_FILES] = { INVALID_HANDLE_VALUE, INVALID_HANDLE_VALUE };

/* ------------------------------------------------------------------ */
/* Text output without USER32 (wsprintfA is a USER32 function).        */

static char *put_s(char *p, const char *s)
{
    while (*s) {
        *p++ = *s++;
    }
    return p;
}

static char *put_u(char *p, DWORD v)
{
    char tmp[12];
    int n = 0;

    do {
        tmp[n++] = (char)('0' + v % 10);
        v /= 10;
    } while (v);
    while (n) {
        *p++ = tmp[--n];
    }
    return p;
}

static char *put_x(char *p, DWORD v)
{
    static const char digits[] = "0123456789ABCDEF";
    int shift = 28;

    while (shift > 0 && ((v >> shift) & 0xF) == 0) {
        shift -= 4;
    }
    for (; shift >= 0; shift -= 4) {
        *p++ = digits[(v >> shift) & 0xF];
    }
    return p;
}

/* ------------------------------------------------------------------ */
/* Probes.                                                              */

static DWORD probe_reg_read(DWORD *detail)
{
    HKEY key;
    LONG rc;
    DWORD type, cb, n = 0;
    char buf[MAX_PATH];

    rc = RegOpenKeyExA(HKEY_LOCAL_MACHINE,
                       "Software\\Microsoft\\Windows\\CurrentVersion",
                       0, KEY_READ, &key);
    if (rc != ERROR_SUCCESS) {
        return (DWORD)rc;
    }
    cb = sizeof(buf);
    rc = RegQueryValueExA(key, "ProgramFilesDir", NULL, &type, (BYTE *)buf, &cb);
    for (;;) {
        cb = sizeof(buf);
        if (RegEnumKeyExA(key, n, buf, &cb, NULL, NULL, NULL, NULL) != ERROR_SUCCESS) {
            break;
        }
        n++;
    }
    RegCloseKey(key);
    *detail = n;
    return (DWORD)rc;
}

static DWORD probe_reg_write(DWORD *detail)
{
    HKEY key;
    LONG rc;
    DWORD disp, tick = GetTickCount();

    rc = RegCreateKeyExA(HKEY_LOCAL_MACHINE, "Software\\MCP9X\\Probe", 0, NULL,
                         REG_OPTION_NON_VOLATILE, KEY_WRITE, NULL, &key, &disp);
    if (rc != ERROR_SUCCESS) {
        return (DWORD)rc;
    }
    rc = RegSetValueExA(key, "Tick", 0, REG_DWORD, (const BYTE *)&tick, sizeof(tick));
    RegCloseKey(key);
    *detail = tick;
    return (DWORD)rc;
}

/* Copies dir and name into path (MAX_PATH + 16 bytes). */
static void join_path(char *path, const char *dir, const char *name)
{
    int len;

    lstrcpyA(path, dir);
    len = lstrlenA(path);
    if (len > 0 && path[len - 1] != '\\') {
        path[len++] = '\\';
    }
    lstrcpyA(path + len, name);
}

/* Called before the loop starts. */
static void open_probe_files(void)
{
    char path[MAX_PATH + 16];
    UINT len;

    len = GetWindowsDirectoryA(s_windir, MAX_PATH);
    if (len == 0 || len >= MAX_PATH) {
        lstrcpyA(s_windir, "C:\\WINDOWS");
    }
    len = GetTempPathA(MAX_PATH, s_tmpdir);
    if (len == 0 || len >= MAX_PATH) {
        lstrcpyA(s_tmpdir, s_windir);
    }
    join_path(path, s_windir, "WIN.INI");
    s_read_handle = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    join_path(path, s_tmpdir, "NETPROBE.LOG");
    s_log_handle = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL,
                               CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
}

static DWORD probe_file_attr(DWORD *detail)
{
    DWORD attr = GetFileAttributesA(s_windir);

    *detail = attr;
    return attr == 0xFFFFFFFFUL ? GetLastError() : 0;
}

/* *detail is the number of directory entries. */
static DWORD probe_file_find(DWORD *detail)
{
    char path[MAX_PATH + 16];
    WIN32_FIND_DATAA fd;
    HANDLE h;
    DWORD n = 0;

    join_path(path, s_windir, "*.*");
    h = FindFirstFileA(path, &fd);
    if (h == INVALID_HANDLE_VALUE) {
        return GetLastError();
    }
    do {
        n++;
    } while (FindNextFileA(h, &fd));
    FindClose(h);
    *detail = n;
    return 0;
}

static DWORD probe_file_open(DWORD *detail)
{
    char path[MAX_PATH + 16];
    HANDLE h;

    join_path(path, s_windir, "WIN.INI");
    h = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                    OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) {
        return GetLastError();
    }
    *detail = GetFileSize(h, NULL);
    CloseHandle(h);
    return 0;
}

/* *detail is the number of bytes read. */
static DWORD probe_file_read(DWORD *detail)
{
    char buf[2048];
    DWORD got = 0;

    if (s_read_handle == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    SetFilePointer(s_read_handle, 0, NULL, FILE_BEGIN);
    if (!ReadFile(s_read_handle, buf, sizeof(buf), &got, NULL)) {
        return GetLastError();
    }
    *detail = got;
    return 0;
}

/* *detail is the number of bytes written. */
static DWORD probe_file_write(DWORD *detail)
{
    char path[MAX_PATH + 16];
    char buf[1024];
    HANDLE h;
    DWORD put, total = 0, err = 0;
    int i;

    join_path(path, s_tmpdir, "PROBE.TMP");
    for (i = 0; i < (int)sizeof(buf); i++) {
        buf[i] = (char)i;
    }
    h = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                    FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) {
        return GetLastError();
    }
    for (i = 0; i < 8; i++) {
        if (!WriteFile(h, buf, sizeof(buf), &put, NULL)) {
            err = GetLastError();
            break;
        }
        total += put;
    }
    if (!err && !FlushFileBuffers(h)) {
        err = GetLastError();
    }
    CloseHandle(h);
    if (!DeleteFileA(path) && !err) {
        err = GetLastError();
    }
    *detail = total;
    return err;
}

/* *detail is the number of bytes written. */
static DWORD probe_file_append(DWORD *detail)
{
    char buf[1024];
    DWORD put = 0;
    int i;

    if (s_log_handle == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    for (i = 0; i < (int)sizeof(buf); i++) {
        buf[i] = (char)('A' + i % 26);
    }
    if (!WriteFile(s_log_handle, buf, sizeof(buf), &put, NULL)) {
        return GetLastError();
    }
    *detail = put;
    if (!FlushFileBuffers(s_log_handle)) {
        return GetLastError();
    }
    return 0;
}

typedef HANDLE (WINAPI *SnapshotFn)(DWORD, DWORD);
typedef BOOL (WINAPI *ProcessWalkFn)(HANDLE, PROCESSENTRY32 *);

static DWORD probe_toolhelp(DWORD *detail)
{
    HMODULE k32 = GetModuleHandleA("KERNEL32.DLL");
    SnapshotFn snapshot;
    ProcessWalkFn first, next;
    PROCESSENTRY32 pe;
    HANDLE h;
    DWORD n = 0;

    snapshot = (SnapshotFn)GetProcAddress(k32, "CreateToolhelp32Snapshot");
    first = (ProcessWalkFn)GetProcAddress(k32, "Process32First");
    next = (ProcessWalkFn)GetProcAddress(k32, "Process32Next");
    if (!snapshot || !first || !next) {
        return ERROR_PROC_NOT_FOUND;
    }
    h = snapshot(TH32CS_SNAPPROCESS, 0);
    if (h == INVALID_HANDLE_VALUE) {
        return GetLastError();
    }
    pe.dwSize = sizeof(pe);
    if (first(h, &pe)) {
        do {
            n++;
            pe.dwSize = sizeof(pe);
        } while (next(h, &pe));
    }
    CloseHandle(h);
    *detail = n;
    return 0;
}

/*
 * Starts cmd and waits for its exit. *detail is the time CreateProcess
 * itself took, in milliseconds.
 */
static DWORD run_child(char *cmd, WORD show, DWORD *detail)
{
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    DWORD start = GetTickCount();
    DWORD err = 0;

    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = show;
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        *detail = GetTickCount() - start;
        return GetLastError();
    }
    *detail = GetTickCount() - start;
    if (WaitForSingleObject(pi.hProcess, WAIT_CHILD) != WAIT_OBJECT_0) {
        err = WAIT_TIMEOUT;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return err;
}

static DWORD probe_create_win32(DWORD *detail)
{
    char cmd[MAX_PATH + 16];
    char *p = cmd;

    *p++ = '"';
    p = put_s(p, s_self);
    p = put_s(p, "\" /child");
    *p = '\0';
    return run_child(cmd, SW_HIDE, detail);
}

static DWORD probe_create_dos(DWORD *detail)
{
    char cmd[MAX_PATH + 16];
    DWORD len;

    len = GetEnvironmentVariableA("COMSPEC", cmd, MAX_PATH);
    if (len == 0 || len >= MAX_PATH) {
        lstrcpyA(cmd, "COMMAND.COM");
        len = (DWORD)lstrlenA(cmd);
    }
    lstrcpyA(cmd + len, " /C REM");
    return run_child(cmd, SW_HIDE, detail);
}

static DWORD probe_user(DWORD *detail)
{
    HWND hwnd = FindWindowA("Shell_TrayWnd", NULL);

    *detail = (DWORD)hwnd;
    if (!hwnd) {
        return GetLastError();
    }
    s_tray = hwnd;
    return 0;
}

/* *detail is 1 when the window answered within the timeout. */
static DWORD probe_send_timeout(DWORD *detail)
{
    DWORD result = 0;

    if (!s_tray) {
        return ERROR_INVALID_WINDOW_HANDLE;     /* run u first */
    }
    SetLastError(0);
    if (!SendMessageTimeoutA(s_tray, WM_NULL, 0, 0, SMTO_ABORTIFHUNG, 1000, &result)) {
        return GetLastError() ? GetLastError() : WAIT_TIMEOUT;
    }
    *detail = 1;
    return 0;
}

static DWORD WINAPI empty_thread(LPVOID arg)
{
    (void)arg;
    return 0;
}

/* *detail is the time CreateThread itself took, in milliseconds. */
static DWORD probe_create_thread(DWORD *detail)
{
    DWORD start = GetTickCount();
    DWORD err = 0;
    DWORD tid;
    HANDLE h;

    h = CreateThread(NULL, 0, empty_thread, NULL, 0, &tid);
    *detail = GetTickCount() - start;
    if (!h) {
        return GetLastError();
    }
    if (WaitForSingleObject(h, WAIT_CHILD) != WAIT_OBJECT_0) {
        err = WAIT_TIMEOUT;
    }
    CloseHandle(h);
    return err;
}

static DWORD probe_load_library(DWORD *detail)
{
    HMODULE mod = LoadLibraryA("VERSION.DLL");

    *detail = (DWORD)mod;
    if (!mod) {
        return GetLastError();
    }
    FreeLibrary(mod);
    return 0;
}

static DWORD probe_alloc(DWORD *detail)
{
    char *heap;
    char *pages;

    heap = (char *)HeapAlloc(GetProcessHeap(), 0, 65536UL);
    if (!heap) {
        return ERROR_NOT_ENOUGH_MEMORY;
    }
    heap[0] = 1;
    heap[65535U] = 1;
    HeapFree(GetProcessHeap(), 0, heap);

    pages = (char *)VirtualAlloc(NULL, 0x100000UL, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    if (!pages) {
        return GetLastError();
    }
    pages[0] = 1;
    pages[0xFFFFFUL] = 1;
    *detail = (DWORD)pages;
    VirtualFree(pages, 0, MEM_RELEASE);
    return 0;
}

static DWORD probe_mapping(DWORD *detail)
{
    HANDLE map;
    char *view;
    DWORD err = 0;

    map = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, 4096,
                             "NETPROBE.Map");
    if (!map) {
        return GetLastError();
    }
    view = (char *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, 0);
    if (view) {
        view[0] = 1;
        *detail = (DWORD)view;
        UnmapViewOfFile(view);
    } else {
        err = GetLastError();
    }
    CloseHandle(map);
    return err;
}

/* The select() loop sets s_wake_seen when it has read the datagram. */
static DWORD probe_wake(DWORD *detail)
{
    if (s_wake_tx == INVALID_SOCKET) {
        return WSAENOTSOCK;
    }
    ResetEvent(s_wake_seen);
    if (send(s_wake_tx, "w", 1, 0) != 1) {
        return (DWORD)WSAGetLastError();
    }
    *detail = 1;
    if (WaitForSingleObject(s_wake_seen, 10000) != WAIT_OBJECT_0) {
        return WAIT_TIMEOUT;
    }
    return 0;
}

static DWORD probe_spawn_sleeper(DWORD *detail)
{
    char cmd[MAX_PATH + 16];
    char *p = cmd;
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;

    if (s_sleeper) {
        return ERROR_ALREADY_EXISTS;
    }
    *p++ = '"';
    p = put_s(p, s_self);
    p = put_s(p, "\" /sleep");
    *p = '\0';
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        return GetLastError();
    }
    CloseHandle(pi.hThread);
    s_sleeper = pi.hProcess;
    s_sleeper_pid = pi.dwProcessId;
    *detail = pi.dwProcessId;
    return 0;
}

/* *detail is the time TerminateProcess itself took, in milliseconds. */
static DWORD probe_kill_sleeper(DWORD *detail)
{
    DWORD start = GetTickCount();
    DWORD err = 0;

    if (!s_sleeper) {
        return ERROR_INVALID_HANDLE;
    }
    if (!TerminateProcess(s_sleeper, 1)) {
        *detail = GetTickCount() - start;
        return GetLastError();
    }
    *detail = GetTickCount() - start;
    if (WaitForSingleObject(s_sleeper, WAIT_CHILD) != WAIT_OBJECT_0) {
        err = WAIT_TIMEOUT;
    }
    CloseHandle(s_sleeper);
    s_sleeper = NULL;
    s_sleeper_pid = 0;
    return err;
}

/* *detail is the number of bytes read from the image of the child. */
static DWORD probe_open_process(DWORD *detail)
{
    HANDLE proc;
    char buf[64];
    DWORD got = 0, code = 0, err = 0;

    if (!s_sleeper_pid) {
        return ERROR_INVALID_HANDLE;            /* run K first */
    }
    proc = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, s_sleeper_pid);
    if (!proc) {
        return GetLastError();
    }
    if (!ReadProcessMemory(proc, (LPCVOID)0x00400000UL, buf, sizeof(buf), &got)) {
        err = GetLastError();
    } else if (!GetExitCodeProcess(proc, &code)) {
        err = GetLastError();
    }
    *detail = got;
    CloseHandle(proc);
    return err;
}

static const char s_exit_event[] = "NETPROBE.ExitChild";

/* Called before the loop starts. */
static void start_exit_child(void)
{
    char cmd[MAX_PATH + 16];
    char *p = cmd;
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;

    s_exit_child_go = CreateEventA(NULL, TRUE, FALSE, s_exit_event);
    if (!s_exit_child_go) {
        return;
    }
    *p++ = '"';
    p = put_s(p, s_self);
    p = put_s(p, "\" /exitwait");
    *p = '\0';
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    if (CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        CloseHandle(pi.hThread);
        s_exit_child = pi.hProcess;
    }
}

/* The /exitwait child: returns from WinMain when the event is set. */
static int exit_child_main(void)
{
    HANDLE go = OpenEventA(SYNCHRONIZE, FALSE, s_exit_event);

    if (!go) {
        return 1;
    }
    WaitForSingleObject(go, INFINITE);
    /* The process ends with this return; Windows closes the handle. */
    /* cppcheck-suppress resourceLeak */
    return 0;
}

/* *detail is the exit code of the child. Runs once. */
static DWORD probe_process_exit(DWORD *detail)
{
    DWORD code = 0, err = 0;

    if (!s_exit_child) {
        return ERROR_INVALID_HANDLE;
    }
    SetEvent(s_exit_child_go);
    if (WaitForSingleObject(s_exit_child, WAIT_CHILD) != WAIT_OBJECT_0) {
        err = WAIT_TIMEOUT;
    } else {
        GetExitCodeProcess(s_exit_child, &code);
    }
    *detail = code;
    CloseHandle(s_exit_child);
    s_exit_child = NULL;
    return err;
}

static DWORD WINAPI exit_thread(LPVOID arg)
{
    (void)arg;
    WaitForSingleObject(s_exit_thread_go, INFINITE);
    return 0;
}

/* Called before the loop starts. */
static void start_exit_thread(void)
{
    DWORD tid;

    s_exit_thread_go = CreateEventA(NULL, TRUE, FALSE, NULL);
    if (s_exit_thread_go) {
        s_exit_thread = CreateThread(NULL, 0, exit_thread, NULL, 0, &tid);
    }
}

/* Runs once. */
static DWORD probe_thread_exit(DWORD *detail)
{
    DWORD err = 0;

    if (!s_exit_thread) {
        return ERROR_INVALID_HANDLE;
    }
    SetEvent(s_exit_thread_go);
    if (WaitForSingleObject(s_exit_thread, WAIT_CHILD) != WAIT_OBJECT_0) {
        err = WAIT_TIMEOUT;
    }
    *detail = 1;
    CloseHandle(s_exit_thread);
    s_exit_thread = NULL;
    return err;
}

static DWORD probe_named_event(DWORD *detail)
{
    HANDLE ev = CreateEventA(NULL, TRUE, FALSE, "NETPROBE.Event");

    if (!ev) {
        return GetLastError();
    }
    SetEvent(ev);
    *detail = (DWORD)WaitForSingleObject(ev, 0);
    CloseHandle(ev);
    return 0;
}

static DWORD probe_get_proc(DWORD *detail)
{
    HMODULE mod = GetModuleHandleA("KERNEL32.DLL");
    FARPROC fn;

    if (!mod) {
        return GetLastError();
    }
    fn = GetProcAddress(mod, "RegisterServiceProcess");
    *detail = (DWORD)fn;
    return fn ? 0 : GetLastError();
}

static DWORD probe_windows_dir(DWORD *detail)
{
    char buf[MAX_PATH];

    *detail = GetWindowsDirectoryA(buf, sizeof(buf));
    return *detail ? 0 : GetLastError();
}

static DWORD probe_system_dir(DWORD *detail)
{
    char buf[MAX_PATH];

    *detail = GetSystemDirectoryA(buf, sizeof(buf));
    return *detail ? 0 : GetLastError();
}

static DWORD probe_profile(DWORD *detail)
{
    char buf[128];

    *detail = GetPrivateProfileStringA("windows", "device", "?", buf, sizeof(buf), "WIN.INI");
    return 0;
}

static DWORD probe_temp_path(DWORD *detail)
{
    char buf[MAX_PATH];

    *detail = GetTempPathA(sizeof(buf), buf);
    return *detail ? 0 : GetLastError();
}

static DWORD probe_module_name(DWORD *detail)
{
    char buf[MAX_PATH];

    *detail = GetModuleFileNameA(NULL, buf, sizeof(buf));
    return *detail ? 0 : GetLastError();
}

static DWORD probe_version_time(DWORD *detail)
{
    OSVERSIONINFOA vi;
    SYSTEMTIME st;

    vi.dwOSVersionInfoSize = sizeof(vi);
    if (!GetVersionExA(&vi)) {
        return GetLastError();
    }
    GetLocalTime(&st);
    *detail = (DWORD)st.wHour * 100 + st.wMinute;
    return 0;
}

/* The probes for MCPPROBE.VXD. */

static const char s_vxd_file[] = "MCPPROBE.VXD";
static const char s_vxd_name[] = "\\\\.\\MCPPROBE";
static const char s_vxd_held[] = "NETPROBE.VxdHeld";

/* Builds "\\.\" followed by the path of the driver file, which is in the
 * directory of this program. */
static void vxd_path(char *path)
{
    char *p = put_s(path, "\\\\.\\");
    char *name;

    lstrcpyA(p, s_self);
    for (name = p + lstrlenA(p); name > p && name[-1] != '\\'; name--) {
        /* back to the file name */
    }
    lstrcpyA(name, s_vxd_file);
}

static HANDLE vxd_open_file(const char *path)
{
    return CreateFileA(path, 0, 0, NULL, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, NULL);
}

static HANDLE vxd_open_by_path(void)
{
    char path[MAX_PATH + 8];

    vxd_path(path);
    return vxd_open_file(path);
}

/* The last error of an open that failed, or 1 when that error is 0. */
static DWORD vxd_open_error(void)
{
    DWORD err = GetLastError();

    return err ? err : 1;
}

/* *detail is 1 when the driver is open. */
static DWORD probe_vxd_load(DWORD *detail)
{
    if (s_vxd != INVALID_HANDLE_VALUE) {
        return ERROR_ALREADY_EXISTS;
    }
    s_vxd = vxd_open_by_path();
    if (s_vxd == INVALID_HANDLE_VALUE) {
        return vxd_open_error();
    }
    *detail = 1;
    return 0;
}

static DWORD probe_vxd_load_short(DWORD *detail)
{
    char path[MAX_PATH + 8];
    DWORD n;

    if (s_vxd != INVALID_HANDLE_VALUE) {
        return ERROR_ALREADY_EXISTS;
    }
    vxd_path(path);
    n = GetShortPathNameA(path + 4, path + 4, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        return vxd_open_error();
    }
    *detail = n;
    s_vxd = vxd_open_file(path);
    return s_vxd == INVALID_HANDLE_VALUE ? vxd_open_error() : 0;
}

static DWORD probe_vxd_name(DWORD *detail)
{
    if (s_vxd2 != INVALID_HANDLE_VALUE) {
        return ERROR_ALREADY_EXISTS;
    }
    s_vxd2 = CreateFileA(s_vxd_name, 0, 0, NULL, 0, 0, NULL);
    if (s_vxd2 == INVALID_HANDLE_VALUE) {
        return vxd_open_error();
    }
    *detail = 1;
    return 0;
}

static DWORD vxd_close(HANDLE *h)
{
    DWORD err = 0;

    if (*h == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    if (!CloseHandle(*h)) {
        err = GetLastError();
    }
    *h = INVALID_HANDLE_VALUE;
    return err;
}

static DWORD probe_vxd_close(DWORD *detail)
{
    (void)detail;
    return vxd_close(&s_vxd);
}

static DWORD probe_vxd_close2(DWORD *detail)
{
    (void)detail;
    return vxd_close(&s_vxd2);
}

/* *detail is the number of bytes that the driver returned. */
static DWORD vxd_get(HANDLE h, char key, DWORD *detail)
{
    McpProbeState st;
    DWORD got = 0;

    if (h == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    ZeroMemory(&st, sizeof(st));
    if (!DeviceIoControl(h, MCPPROBE_GET, NULL, 0, &st, sizeof(st), &got, NULL)) {
        return GetLastError();
    }
    *detail = got;
    if (got != sizeof(st) || st.magic != MCPPROBE_MAGIC || st.version != MCPPROBE_VERSION) {
        return ERROR_INVALID_DATA;
    }
    s_vxd_state_key = 0;
    s_vxd_state = st;
    s_vxd_state_key = key;
    return 0;
}

static DWORD probe_vxd_get(DWORD *detail)
{
    return vxd_get(s_vxd, 'I', detail);
}

static DWORD probe_vxd_get2(DWORD *detail)
{
    return vxd_get(s_vxd2, 'J', detail);
}

/* *detail is the status byte of the keyboard controller plus 256 times
 * the number of status reads before the command. */
static DWORD vxd_pulse(DWORD code, DWORD *detail)
{
    DWORD key = MCPPROBE_KEY;
    McpProbePulse seen;
    DWORD got = 0, err = 0;

    if (s_vxd == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    ZeroMemory(&seen, sizeof(seen));
    if (!DeviceIoControl(s_vxd, code, &key, sizeof(key), &seen, sizeof(seen), &got, NULL)) {
        err = GetLastError();
    }
    *detail = (seen.status & 0xFF) | (seen.reads << 8);
    return err;
}

static DWORD probe_vxd_pulse_none(DWORD *detail)
{
    return vxd_pulse(MCPPROBE_PULSE_NONE, detail);
}

static DWORD probe_vxd_pulse_reset(DWORD *detail)
{
    return vxd_pulse(MCPPROBE_PULSE_RESET, detail);
}

static DWORD probe_vxd_fault(DWORD *detail)
{
    DWORD key = MCPPROBE_KEY;
    DWORD got = 0;

    *detail = 0;
    if (s_vxd == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    if (!DeviceIoControl(s_vxd, MCPPROBE_FAULT, &key, sizeof(key), NULL, 0, &got, NULL)) {
        return GetLastError();
    }
    return 0;
}

/* The probes for the flush of the volumes. */

static DWORD probe_test_open(DWORD *detail)
{
    char path[] = "C:\\MCPFLUSH.DAT";
    DWORD err = 0;
    int i;

    *detail = 0;
    for (i = 0; i < TEST_FILES; i++) {
        if (s_test_file[i] == INVALID_HANDLE_VALUE) {
            path[0] = (char)('C' + i);
            s_test_file[i] = CreateFileA(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ, NULL,
                                         OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
            if (GetLastError() == ERROR_ALREADY_EXISTS) {
                *detail |= 16UL << i;
            }
        }
        if (s_test_file[i] == INVALID_HANDLE_VALUE) {
            err = GetLastError();
        } else {
            *detail |= 1UL << i;
        }
    }
    return err;
}

/* The number as hexadecimal digits with leading zeros. */
static char *put_digits(char *p, DWORD v, int digits)
{
    while (digits-- > 0) {
        *p++ = "0123456789ABCDEF"[(v >> (4 * digits)) & 0xF];
    }
    return p;
}

static void fill_sector(BYTE *sector, char letter, DWORD tick, DWORD number)
{
    char *p = put_s((char *)sector, "MCPFLUSH");
    DWORD at;

    *p++ = letter;
    p = put_digits(p, tick, 8);
    p = put_digits(p, number, 4);
    for (at = (DWORD)(p - (char *)sector); at < 512; at++) {
        sector[at] = (BYTE)(number + at);
    }
}

/* Creates a file of the given number of blocks and closes it. */
static DWORD write_bulk_file(const char *path, char letter, DWORD tick, DWORD *number, DWORD blocks)
{
    static BYTE block[BULK_BLOCK];
    DWORD err = 0;
    HANDLE h = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);

    if (h == INVALID_HANDLE_VALUE) {
        return GetLastError();
    }
    while (blocks-- > 0 && !err) {
        DWORD at, done = 0;

        for (at = 0; at < sizeof(block); at += 512) {
            fill_sector(block + at, letter, tick, (*number)++);
        }
        if (!WriteFile(h, block, sizeof(block), &done, NULL)) {
            err = GetLastError();
        } else if (done != sizeof(block)) {
            err = ERROR_DISK_FULL;
        }
        s_bulk_bytes += done;
    }
    if (!CloseHandle(h) && !err) {
        err = GetLastError();
    }
    return err;
}

static DWORD write_bulk(DWORD megabytes)
{
    DWORD tick = GetTickCount();
    DWORD err = 0;
    int i, n;

    s_bulk_tick = tick;
    s_bulk_bytes = 0;
    for (i = 0; i < TEST_FILES && !err; i++) {
        char path[] = "C:\\MCPBULK\\F00.DAT";
        char large[] = "C:\\MCPBULK.DAT";
        char dir[] = "C:\\MCPBULK";
        DWORD number = 0;

        path[0] = large[0] = dir[0] = (char)('C' + i);
        err = write_bulk_file(large, (char)('A' + i), tick, &number, megabytes * (0x100000UL / BULK_BLOCK));
        CreateDirectoryA(dir, NULL);
        for (n = 0; n < BULK_SMALL && !err; n++) {
            put_digits(path + 12, (DWORD)n, 2);
            err = write_bulk_file(path, (char)('A' + i), tick, &number, 1);
        }
    }
    s_bulk_ms = GetTickCount() - tick;
    return err;
}

static DWORD probe_test_write(DWORD *detail)
{
    static BYTE sector[512];    /* the client must not run S and R at the same time */
    DWORD tick = GetTickCount();
    int i, n;

    s_test_tick = tick;
    *detail = 0;
    for (i = 0; i < TEST_FILES; i++) {
        DWORD number;

        if (s_test_file[i] == INVALID_HANDLE_VALUE) {
            return ERROR_INVALID_HANDLE;
        }
        number = SetFilePointer(s_test_file[i], 0, NULL, FILE_END) / sizeof(sector);
        for (n = 0; n < FLUSH_SECTORS; n++, number++) {
            DWORD done = 0;

            fill_sector(sector, (char)('C' + i), tick, number);
            if (!WriteFile(s_test_file[i], sector, sizeof(sector), &done, NULL)) {
                return GetLastError();
            }
            *detail += done;
        }
    }
    return 0;
}

static DWORD probe_test_commit(DWORD *detail)
{
    DWORD err = 0;
    int i;

    (void)detail;
    for (i = 0; i < TEST_FILES; i++) {
        if (!FlushFileBuffers(s_test_file[i])) {
            err = GetLastError();
        }
    }
    return err;
}

static DWORD probe_test_commit2(DWORD *detail)
{
    char path[] = "C:\\MCPFLUSH.DAT";
    DWORD err = 0;
    int i;

    *detail = 0;
    for (i = 0; i < TEST_FILES; i++) {
        HANDLE h;

        path[0] = (char)('C' + i);
        h = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h == INVALID_HANDLE_VALUE) {
            err = GetLastError();
            continue;
        }
        if (FlushFileBuffers(h)) {
            *detail |= 1UL << i;
        } else {
            err = GetLastError();
        }
        CloseHandle(h);
    }
    return err;
}

/* The registers that VWIN32.VXD takes (DIOC_REGISTERS of the Win32 SDK). */
typedef struct {
    DWORD ebx, edx, ecx, eax, edi, esi, flags;
} DosRegs;

#define VWIN32_DIOC_DOS_IOCTL 1

/* Int 21h 440Dh, category 08h: function 4Ah locks and 6Ah unlocks the
 * volume. Permission 1: at level 1, other programs may write. */
static DWORD volume_lock(HANDLE vwin32, DWORD drive, DWORD level, BOOL lock)
{
    DosRegs r;
    DWORD got = 0;

    ZeroMemory(&r, sizeof(r));
    r.eax = 0x440D;
    r.ebx = (level << 8) | drive;
    r.ecx = lock ? 0x084A : 0x086A;
    r.edx = lock && level == 1 ? 1 : 0;
    if (!DeviceIoControl(vwin32, VWIN32_DIOC_DOS_IOCTL, &r, sizeof(r), &r, sizeof(r), &got, NULL)) {
        return GetLastError();
    }
    return r.flags & 1 ? (r.eax & 0xFFFF) : 0;
}

static DWORD lock_volumes(DWORD *detail, BOOL unlock)
{
    HANDLE vwin32 = CreateFileA("\\\\.\\VWIN32", 0, 0, NULL, 0, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    DWORD err = 0, one;
    int i;

    *detail = 0;
    if (vwin32 == INVALID_HANDLE_VALUE) {
        return GetLastError();
    }
    for (i = 0; i < TEST_FILES; i++) {
        DWORD drive = (DWORD)i + 3, level;

        for (level = 1; level <= 3; level++) {
            *detail = (*detail & 0xFF) | ((16 * (DWORD)i + level) << 8);
            one = volume_lock(vwin32, drive, level, TRUE);
            if (one) {
                err = one;
                break;
            }
        }
        level--;
        *detail |= level << (4 * i);
        for (; unlock && level > 0; level--) {
            *detail = (*detail & 0xFF) | ((16 * (DWORD)i + 8 + level) << 8);
            one = volume_lock(vwin32, drive, 0, FALSE);
            if (one) {
                err = one;
            }
        }
    }
    if (unlock) {
        CloseHandle(vwin32);
    }
    return err;
}

static DWORD probe_test_lock(DWORD *detail)
{
    return lock_volumes(detail, TRUE);
}

static DWORD probe_test_hold(DWORD *detail)
{
    return lock_volumes(detail, FALSE);
}

static DWORD probe_test_close(DWORD *detail)
{
    DWORD err = 0;
    int i;

    (void)detail;
    for (i = 0; i < TEST_FILES; i++) {
        DWORD one = vxd_close(&s_test_file[i]);

        if (one) {
            err = one;
        }
    }
    return err;
}

static DWORD vxd_flush(DWORD code, const McpProbeFlush *in, DWORD *detail)
{
    McpProbeFlushed got;
    DWORD size = 0;

    if (s_vxd == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    ZeroMemory(&got, sizeof(got));
    if (!DeviceIoControl(s_vxd, code, (void *)in, in ? sizeof(*in) : 0, &got, sizeof(got), &size, NULL)) {
        return GetLastError();
    }
    s_flushed_read = FALSE;
    s_flushed = got;
    s_flushed_read = TRUE;
    *detail = got.done;
    return 0;
}

static DWORD probe_vxd_flush(DWORD *detail)
{
    McpProbeFlush in = s_flush;

    return vxd_flush(MCPPROBE_FLUSH, &in, detail);
}

static DWORD probe_vxd_flushed(DWORD *detail)
{
    return vxd_flush(MCPPROBE_FLUSHED, NULL, detail);
}

static DWORD probe_vxd_release(DWORD *detail)
{
    DWORD size = 0;

    (void)detail;
    if (s_vxd == INVALID_HANDLE_VALUE) {
        return ERROR_INVALID_HANDLE;
    }
    return DeviceIoControl(s_vxd, MCPPROBE_RELEASE, NULL, 0, NULL, 0, &size, NULL) ? 0 : GetLastError();
}

/* The parameters are read before the first write, so that a = command
 * that arrives later does not change them. */
static DWORD probe_write_flush(DWORD *detail)
{
    McpProbeFlush in = s_flush;
    DWORD delay = s_flush_delay, commit = s_flush_commit, bulk = s_flush_bulk;
    DWORD err = bulk ? write_bulk(bulk) : 0;

    if (!err) {
        err = probe_test_write(detail);
    }
    if (err) {
        return err;
    }
    if (delay) {
        Sleep(delay);
    }
    if (commit == 1) {
        err = probe_test_commit(detail);
    } else if (commit == 2) {
        err = probe_test_commit2(detail);
    } else if (commit == 3) {
        err = probe_test_lock(detail);
    } else if (commit == 4) {
        err = probe_test_hold(detail);
    } else if (commit == 5) {
        err = probe_test_close(detail);
    }
    if (err) {
        return err;
    }
    return vxd_flush(MCPPROBE_FLUSH, &in, detail);
}

/* The /vxdhold child: opens the driver as the V probe does, tells the
 * parent, and sleeps until the parent ends it. Without a handle it ends
 * with the error of CreateFileA, or with 1 when that error is 0. */
static int vxd_child_main(void)
{
    HANDLE held = OpenEventA(EVENT_MODIFY_STATE, FALSE, s_vxd_held);
    HANDLE h;

    GetModuleFileNameA(NULL, s_self, sizeof(s_self));
    h = vxd_open_by_path();
    if (h == INVALID_HANDLE_VALUE) {
        DWORD err = vxd_open_error();

        if (held) {
            CloseHandle(held);
        }
        return (int)err;
    }
    if (held) {
        SetEvent(held);
        CloseHandle(held);
    }
    Sleep(INFINITE);
    return 0;
}

/* *detail is the process id of the child. */
static DWORD probe_vxd_child(DWORD *detail)
{
    char cmd[MAX_PATH + 16];
    char *p = cmd;
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    HANDLE wait[2];
    DWORD code = 0, err = 0;

    if (s_vxd_child) {
        return ERROR_ALREADY_EXISTS;
    }
    wait[0] = CreateEventA(NULL, TRUE, FALSE, s_vxd_held);
    if (!wait[0]) {
        return GetLastError();
    }
    ResetEvent(wait[0]);
    *p++ = '"';
    p = put_s(p, s_self);
    p = put_s(p, "\" /vxdhold");
    *p = '\0';
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        err = GetLastError();
        CloseHandle(wait[0]);
        return err;
    }
    CloseHandle(pi.hThread);
    *detail = pi.dwProcessId;
    wait[1] = pi.hProcess;
    switch (WaitForMultipleObjects(2, wait, FALSE, WAIT_CHILD)) {
    case WAIT_OBJECT_0:
        s_vxd_child = pi.hProcess;
        break;
    case WAIT_OBJECT_0 + 1:
        GetExitCodeProcess(pi.hProcess, &code);
        err = code ? code : ERROR_GEN_FAILURE;
        CloseHandle(pi.hProcess);
        break;
    default:
        err = WAIT_TIMEOUT;
        TerminateProcess(pi.hProcess, 1);
        CloseHandle(pi.hProcess);
        break;
    }
    CloseHandle(wait[0]);
    return err;
}

/* *detail is the time TerminateProcess itself took, in milliseconds. */
static DWORD probe_vxd_kill(DWORD *detail)
{
    DWORD start = GetTickCount();
    DWORD err = 0;

    if (!s_vxd_child) {
        return ERROR_INVALID_HANDLE;
    }
    if (!TerminateProcess(s_vxd_child, 1)) {
        *detail = GetTickCount() - start;
        return GetLastError();
    }
    *detail = GetTickCount() - start;
    if (WaitForSingleObject(s_vxd_child, WAIT_CHILD) != WAIT_OBJECT_0) {
        err = WAIT_TIMEOUT;
    }
    CloseHandle(s_vxd_child);
    s_vxd_child = NULL;
    return err;
}

static Probe s_probes[] = {
    { 'r', "reg",     probe_reg_read,      NULL, 0, 0, 0, 0, 0 },
    { 'w', "regw",    probe_reg_write,     NULL, 0, 0, 0, 0, 0 },
    { 'g', "attr",    probe_file_attr,     NULL, 0, 0, 0, 0, 0 },
    { 'e', "find",    probe_file_find,     NULL, 0, 0, 0, 0, 0 },
    { 'o', "open",    probe_file_open,     NULL, 0, 0, 0, 0, 0 },
    { 'f', "read",    probe_file_read,     NULL, 0, 0, 0, 0, 0 },
    { 'F', "filew",   probe_file_write,    NULL, 0, 0, 0, 0, 0 },
    { 'A', "append",  probe_file_append,   NULL, 0, 0, 0, 0, 0 },
    { 't', "th32",    probe_toolhelp,      NULL, 0, 0, 0, 0, 0 },
    { 'c', "exec32",  probe_create_win32,  NULL, 0, 0, 0, 0, 0 },
    { 'd', "execdos", probe_create_dos,    NULL, 0, 0, 0, 0, 0 },
    { 'u', "user",    probe_user,          NULL, 0, 0, 0, 0, 0 },
    { 'U', "smto",    probe_send_timeout,  NULL, 0, 0, 0, 0, 0 },
    { 'T', "thread",  probe_create_thread, NULL, 0, 0, 0, 0, 0 },
    { 'L', "loadlib", probe_load_library,  NULL, 0, 0, 0, 0, 0 },
    { 'a', "alloc",   probe_alloc,         NULL, 0, 0, 0, 0, 0 },
    { 'M', "mapping", probe_mapping,       NULL, 0, 0, 0, 0, 0 },
    { 'W', "wake",    probe_wake,          NULL, 0, 0, 0, 0, 0 },
    { 'K', "spawn",   probe_spawn_sleeper, NULL, 0, 0, 0, 0, 0 },
    { 'k', "kill",    probe_kill_sleeper,  NULL, 0, 0, 0, 0, 0 },
    { 'P', "openproc", probe_open_process, NULL, 0, 0, 0, 0, 0 },
    { 'Q', "procexit", probe_process_exit, NULL, 0, 0, 0, 0, 0 },
    { 'X', "threxit", probe_thread_exit,   NULL, 0, 0, 0, 0, 0 },
    { 'E', "event",   probe_named_event,   NULL, 0, 0, 0, 0, 0 },
    { 'G', "getproc", probe_get_proc,      NULL, 0, 0, 0, 0, 0 },
    { '1', "windir",  probe_windows_dir,   NULL, 0, 0, 0, 0, 0 },
    { '2', "sysdir",  probe_system_dir,    NULL, 0, 0, 0, 0, 0 },
    { '3', "profile", probe_profile,       NULL, 0, 0, 0, 0, 0 },
    { '4', "tmppath", probe_temp_path,     NULL, 0, 0, 0, 0, 0 },
    { '5', "modname", probe_module_name,   NULL, 0, 0, 0, 0, 0 },
    { '6', "vertime", probe_version_time,  NULL, 0, 0, 0, 0, 0 },
    { 'V', "vxdload", probe_vxd_load,      NULL, 0, 0, 0, 0, 0 },
    { 'l', "vxdshort", probe_vxd_load_short, NULL, 0, 0, 0, 0, 0 },
    { 'I', "vxdget",  probe_vxd_get,       NULL, 0, 0, 0, 0, 0 },
    { 'C', "vxdclose", probe_vxd_close,    NULL, 0, 0, 0, 0, 0 },
    { 'N', "vxdname", probe_vxd_name,      NULL, 0, 0, 0, 0, 0 },
    { 'J', "vxdget2", probe_vxd_get2,      NULL, 0, 0, 0, 0, 0 },
    { 'n', "vxdclose2", probe_vxd_close2,  NULL, 0, 0, 0, 0, 0 },
    { 'H', "vxdchild", probe_vxd_child,    NULL, 0, 0, 0, 0, 0 },
    { 'h', "vxdkill", probe_vxd_kill,      NULL, 0, 0, 0, 0, 0 },
    { 'Y', "vxdnone", probe_vxd_pulse_none, NULL, 0, 0, 0, 0, 0 },
    { 'Z', "vxdreset", probe_vxd_pulse_reset, NULL, 0, 0, 0, 0, 0 },
    { 'D', "vxdfault", probe_vxd_fault,    NULL, 0, 0, 0, 0, 0 },
    { 'O', "topen",   probe_test_open,     NULL, 0, 0, 0, 0, 0 },
    { 'S', "twrite",  probe_test_write,    NULL, 0, 0, 0, 0, 0 },
    { 'q', "tcommit", probe_test_commit,   NULL, 0, 0, 0, 0, 0 },
    { 'm', "tclose",  probe_test_close,    NULL, 0, 0, 0, 0, 0 },
    { '7', "tcommit2", probe_test_commit2, NULL, 0, 0, 0, 0, 0 },
    { '8', "tlock",   probe_test_lock,     NULL, 0, 0, 0, 0, 0 },
    { '9', "thold",   probe_test_hold,     NULL, 0, 0, 0, 0, 0 },
    { 'B', "vxdflush", probe_vxd_flush,    NULL, 0, 0, 0, 0, 0 },
    { 'R', "writeflush", probe_write_flush, NULL, 0, 0, 0, 0, 0 },
    { 'z', "vxdflushed", probe_vxd_flushed, NULL, 0, 0, 0, 0, 0 },
    { 'y', "vxdrelease", probe_vxd_release, NULL, 0, 0, 0, 0, 0 }
};
#define PROBE_COUNT ((int)(sizeof(s_probes) / sizeof(s_probes[0])))

static DWORD WINAPI probe_thread(LPVOID arg)
{
    Probe *p = (Probe *)arg;

    for (;;) {
        WaitForSingleObject(p->go, INFINITE);
        p->err = p->fn(&p->detail);
        p->ms = GetTickCount() - p->start;
        p->state = 2;
    }
}

/* Called before the loop starts: one waiting thread per probe. */
static BOOL create_probe_threads(void)
{
    int i;

    for (i = 0; i < PROBE_COUNT; i++) {
        HANDLE thread;
        DWORD tid;

        s_probes[i].go = CreateEventA(NULL, FALSE, FALSE, NULL);
        if (!s_probes[i].go) {
            return FALSE;
        }
        thread = CreateThread(NULL, 0, probe_thread, &s_probes[i], 0, &tid);
        if (!thread) {
            return FALSE;
        }
        CloseHandle(thread);
    }
    return TRUE;
}

/* Returns FALSE when the probe is still running. Called by the loop. */
static BOOL start_probe(Probe *p)
{
    if (p->state == 1) {
        return FALSE;
    }
    p->detail = 0;
    p->err = 0;
    p->start = GetTickCount();
    p->state = 1;
    SetEvent(p->go);
    return TRUE;
}

/* ------------------------------------------------------------------ */
/* Commands.                                                            */

static void reply(Client *c, char *line, char *end)
{
    *end++ = '\r';
    *end++ = '\n';
    send(c->s, line, (int)(end - line), 0);
}

/* The next number of a command line; *line is moved past it. */
static DWORD next_number(const char **line, DWORD base)
{
    const char *p = *line;
    DWORD v = 0;

    while (*p == ' ') {
        p++;
    }
    for (; *p && *p != ' '; p++) {
        char ch = *p;

        v = v * base + (DWORD)(ch >= 'A' ? (ch & ~0x20) - 'A' + 10 : ch - '0');
    }
    *line = p;
    return v;
}

static void command(Client *c, const char *line)
{
    char key = line[0];
    char out[4096];
    char *p = out;
    OSVERSIONINFOA vi;
    DWORD now = GetTickCount();
    int i;

    switch (key) {
    case 'p':
        p = put_s(p, "p ");
        p = put_u(p, now);
        *p++ = ' ';
        p = put_u(p, s_passes);
        *p++ = ' ';
        p = put_u(p, s_gap);
        *p++ = ' ';
        p = put_u(p, s_gap_all);
        s_gap = 0;
        break;
    case 'v':
        vi.dwOSVersionInfoSize = sizeof(vi);
        GetVersionExA(&vi);
        p = put_s(p, "v ");
        p = put_u(p, vi.dwMajorVersion);
        *p++ = '.';
        p = put_u(p, vi.dwMinorVersion);
        *p++ = '.';
        p = put_u(p, LOWORD(vi.dwBuildNumber));
        p = put_s(p, " platform=");
        p = put_u(p, vi.dwPlatformId);
        p = put_s(p, s_poll ? " mode=poll" : " mode=select");
        break;
    case 's':
        *p++ = 's';
        for (i = 0; i < PROBE_COUNT; i++) {
            Probe *pr = &s_probes[i];
            LONG state = pr->state;

            *p++ = ' ';
            p = put_s(p, pr->name);
            *p++ = '=';
            p = put_u(p, (DWORD)state);
            *p++ = ',';
            p = put_u(p, state == 1 ? now - pr->start : pr->ms);
            *p++ = ',';
            p = put_u(p, pr->err);
            *p++ = ',';
            p = put_u(p, pr->detail);
        }
        break;
    case 'i':
        if (!s_vxd_state_key) {
            p = put_s(p, "i none");
            break;
        }
        p = put_s(p, "i ");
        *p++ = s_vxd_state_key;
        p = put_s(p, " ddb=");
        p = put_x(p, s_vxd_state.ddb);
        p = put_s(p, " fault=");
        p = put_x(p, s_vxd_state.fault);
        p = put_s(p, " opens=");
        p = put_u(p, s_vxd_state.opens);
        p = put_s(p, " closes=");
        p = put_u(p, s_vxd_state.closes);
        p = put_s(p, " calls=");
        p = put_u(p, s_vxd_state.calls);
        p = put_s(p, " other=");
        p = put_u(p, s_vxd_state.other);
        p = put_s(p, " msgs=");
        for (i = 0; i < MCPPROBE_MSGS; i++) {
            if (s_vxd_state.msgs[i]) {
                p = put_x(p, (DWORD)i);
                *p++ = ':';
                p = put_u(p, s_vxd_state.msgs[i]);
                *p++ = ',';
            }
        }
        if (p[-1] == ',') {
            p--;
        }
        break;
    case 'j':
        if (!s_flushed_read) {
            p = put_s(p, "j none");
            break;
        }
        p = put_s(p, "j step=");
        p = put_u(p, s_flushed.step);
        p = put_s(p, " unit=");
        p = put_u(p, s_flushed.unit);
        p = put_s(p, " done=");
        p = put_x(p, s_flushed.done);
        p = put_s(p, " start=");
        p = put_u(p, s_flushed.start);
        p = put_s(p, " total=");
        p = put_u(p, s_flushed.total);
        p = put_s(p, " guard=");
        p = put_u(p, s_flushed.guard);
        p = put_s(p, " fired=");
        p = put_u(p, s_flushed.fired);
        for (i = 0; i < MCPPROBE_UNITS; i++) {
            if (s_flushed.done & (1UL << i)) {
                *p++ = ' ';
                p = put_u(p, (DWORD)i);
                *p++ = ':';
                p = put_u(p, s_flushed.error[i]);
                *p++ = ',';
                p = put_u(p, s_flushed.ms[i]);
            }
        }
        break;
    case '=':
        line++;
        s_flush.key = MCPPROBE_KEY;
        s_flush.units = next_number(&line, 16);
        s_flush.flags = next_number(&line, 16);
        s_flush.guard_ms = next_number(&line, 10);
        s_flush_delay = next_number(&line, 10);
        s_flush_commit = next_number(&line, 10);
        s_flush_bulk = next_number(&line, 10);
        p = put_s(p, "= ");
        p = put_x(p, s_flush.units);
        *p++ = ' ';
        p = put_x(p, s_flush.flags);
        *p++ = ' ';
        p = put_u(p, s_flush.guard_ms);
        *p++ = ' ';
        p = put_u(p, s_flush_delay);
        *p++ = ' ';
        p = put_u(p, s_flush_commit);
        *p++ = ' ';
        p = put_u(p, s_flush_bulk);
        break;
    case 'b':
        p = put_s(p, "b ");
        p = put_u(p, s_bulk_ms);
        *p++ = ' ';
        p = put_u(p, s_bulk_bytes);
        *p++ = ' ';
        p = put_digits(p, s_bulk_tick, 8);
        *p++ = ' ';
        p = put_digits(p, s_test_tick, 8);
        break;
    case 'x':
        p = put_s(p, "bye");
        s_quit = TRUE;
        break;
    default:
        for (i = 0; i < PROBE_COUNT; i++) {
            if (s_probes[i].key == key) {
                p = put_s(p, start_probe(&s_probes[i]) ? "ok " : "busy ");
                *p++ = key;
                break;
            }
        }
        if (i == PROBE_COUNT) {
            p = put_s(p, "? ");
            *p++ = key;
        }
        break;
    }
    reply(c, out, p);
}

static void drop(Client *c)
{
    closesocket(c->s);
    c->s = INVALID_SOCKET;
    c->len = 0;
}

static void receive(Client *c)
{
    char buf[128];
    int n, i;

    n = recv(c->s, buf, sizeof(buf), 0);
    if (n == 0) {
        drop(c);
        return;
    }
    if (n < 0) {
        if (WSAGetLastError() != WSAEWOULDBLOCK) {
            drop(c);
        }
        return;
    }
    for (i = 0; i < n; i++) {
        if (buf[i] == '\n' || buf[i] == '\r') {
            if (c->len > 0) {
                c->line[c->len] = '\0';
                command(c, c->line);
            }
            c->len = 0;
        } else if (c->len < LINE_MAX - 1) {
            c->line[c->len++] = buf[i];
        }
    }
}

static void accept_client(SOCKET ls)
{
    struct sockaddr_in addr;
    int len = sizeof(addr);
    u_long on = 1;
    SOCKET s;
    int i;

    s = accept(ls, (struct sockaddr *)&addr, &len);
    if (s == INVALID_SOCKET) {
        return;
    }
    ioctlsocket(s, FIONBIO, &on);
    for (i = 0; i < MAX_CLIENTS; i++) {
        if (s_clients[i].s == INVALID_SOCKET) {
            s_clients[i].s = s;
            s_clients[i].len = 0;
            return;
        }
    }
    closesocket(s);
}

static SOCKET listen_on(unsigned short port)
{
    struct sockaddr_in addr;
    u_long on = 1;
    SOCKET s;
    int tries;

    s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == INVALID_SOCKET) {
        return INVALID_SOCKET;
    }
    ZeroMemory(&addr, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(port);
    /* No SO_REUSEADDR: wait until the port is free. */
    for (tries = 0; bind(s, (struct sockaddr *)&addr, sizeof(addr)) != 0; tries++) {
        if (tries == 30) {
            closesocket(s);
            return INVALID_SOCKET;
        }
        Sleep(1000);
    }
    if (listen(s, 4) != 0 || ioctlsocket(s, FIONBIO, &on) != 0) {
        closesocket(s);
        return INVALID_SOCKET;
    }
    return s;
}

static void close_wake_sockets(void)
{
    if (s_wake_rx != INVALID_SOCKET) {
        closesocket(s_wake_rx);
    }
    if (s_wake_tx != INVALID_SOCKET) {
        closesocket(s_wake_tx);
    }
    s_wake_rx = INVALID_SOCKET;
    s_wake_tx = INVALID_SOCKET;
}

/* A UDP socket pair on 127.0.0.1: the W probe writes, the loop reads. */
static void open_wake_sockets(void)
{
    struct sockaddr_in addr;
    int len = sizeof(addr);
    u_long on = 1;

    if (!s_wake_seen) {
        s_wake_seen = CreateEventA(NULL, TRUE, FALSE, NULL);
    }
    s_wake_rx = socket(AF_INET, SOCK_DGRAM, 0);
    s_wake_tx = socket(AF_INET, SOCK_DGRAM, 0);
    if (s_wake_rx == INVALID_SOCKET || s_wake_tx == INVALID_SOCKET) {
        goto fail;
    }
    ZeroMemory(&addr, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = 0;
    if (bind(s_wake_rx, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
        getsockname(s_wake_rx, (struct sockaddr *)&addr, &len) != 0 ||
        connect(s_wake_tx, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
        ioctlsocket(s_wake_rx, FIONBIO, &on) != 0) {
        goto fail;
    }
    return;

fail:
    close_wake_sockets();
}

/* Closes every socket and listens again. The first try starts after 2 s,
 * each later one 2 s after the end of the one before; listen_on() waits
 * up to 30 s for the port. */
static SOCKET listen_again(SOCKET ls, unsigned short port)
{
    int i;

    for (i = 0; i < MAX_CLIENTS; i++) {
        if (s_clients[i].s != INVALID_SOCKET) {
            drop(&s_clients[i]);
        }
    }
    closesocket(ls);
    close_wake_sockets();
    for (;;) {
        Sleep(2000);
        ls = listen_on(port);
        if (ls != INVALID_SOCKET) {
            open_wake_sockets();
            return ls;
        }
    }
}

static void serve(SOCKET ls, unsigned short port)
{
    DWORD last = GetTickCount();
    int failed = 0;

    while (!s_quit) {
        fd_set rd;
        struct timeval tv;
        DWORD now, gap;
        int i, n;

        FD_ZERO(&rd);
        FD_SET(ls, &rd);
        if (s_wake_rx != INVALID_SOCKET) {
            FD_SET(s_wake_rx, &rd);
        }
        for (i = 0; i < MAX_CLIENTS; i++) {
            if (s_clients[i].s != INVALID_SOCKET) {
                FD_SET(s_clients[i].s, &rd);
            }
        }
        tv.tv_sec = 0;
        tv.tv_usec = s_poll ? 0 : 200000;
        n = select(0, &rd, NULL, NULL, &tv);
        if (n == SOCKET_ERROR) {
            if (++failed == 3) {
                ls = listen_again(ls, port);
                failed = 0;
            } else {
                Sleep(200);
            }
        } else {
            failed = 0;
        }

        now = GetTickCount();
        gap = now - last;
        last = now;
        s_passes++;
        if (gap > s_gap) {
            s_gap = gap;
        }
        if (gap > s_gap_all) {
            s_gap_all = gap;
        }

        if (n > 0) {
            if (s_wake_rx != INVALID_SOCKET && FD_ISSET(s_wake_rx, &rd)) {
                char byte[4];

                while (recv(s_wake_rx, byte, sizeof(byte), 0) > 0) {
                    /* drain */
                }
                SetEvent(s_wake_seen);
            }
            if (FD_ISSET(ls, &rd)) {
                accept_client(ls);
            }
            for (i = 0; i < MAX_CLIENTS; i++) {
                if (s_clients[i].s != INVALID_SOCKET && FD_ISSET(s_clients[i].s, &rd)) {
                    receive(&s_clients[i]);
                }
            }
        } else if (s_poll) {
            Sleep(50);
        }
    }
    closesocket(ls);
}

/* ------------------------------------------------------------------ */

typedef DWORD (WINAPI *RegisterServiceFn)(DWORD, DWORD);

static void register_service(void)
{
    RegisterServiceFn fn;

    fn = (RegisterServiceFn)GetProcAddress(GetModuleHandleA("KERNEL32.DLL"),
                                           "RegisterServiceProcess");
    if (fn) {
        fn(0, 1);
    }
}

/* TRUE when the command line has the switch (lower case, with slash). */
static BOOL has_switch(const char *cmd, const char *name)
{
    int len = lstrlenA(name);

    for (; *cmd; cmd++) {
        int i;

        for (i = 0; i < len; i++) {
            char ch = cmd[i];

            if (ch >= 'A' && ch <= 'Z') {
                ch = (char)(ch - 'A' + 'a');
            }
            if (ch != name[i]) {
                break;
            }
        }
        if (i == len && (cmd[len] == '\0' || cmd[len] == ' ')) {
            return TRUE;
        }
    }
    return FALSE;
}

static unsigned short port_of(const char *cmd)
{
    DWORD v = 0;

    for (; *cmd; cmd++) {
        if (*cmd >= '0' && *cmd <= '9') {
            while (*cmd >= '0' && *cmd <= '9') {
                v = v * 10 + (DWORD)(*cmd - '0');
                cmd++;
            }
            break;
        }
    }
    return (v > 0 && v < 65536UL) ? (unsigned short)v : DEFAULT_PORT;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    WSADATA wsa;
    SOCKET ls;
    unsigned short port;
    int i;

    (void)inst;
    (void)prev;
    (void)show;

    if (has_switch(cmd, "/child")) {
        return 0;
    }
    if (has_switch(cmd, "/sleep")) {
        Sleep(INFINITE);
        return 0;
    }
    if (has_switch(cmd, "/exitwait")) {
        return exit_child_main();
    }
    if (has_switch(cmd, "/vxdhold")) {
        return vxd_child_main();
    }
    s_poll = has_switch(cmd, "/poll");
    if (has_switch(cmd, "/service")) {
        register_service();
    }
    GetModuleFileNameA(NULL, s_self, sizeof(s_self));

    if (WSAStartup(MAKEWORD(1, 1), &wsa) != 0) {
        return 2;
    }
    for (i = 0; i < MAX_CLIENTS; i++) {
        s_clients[i].s = INVALID_SOCKET;
    }
    port = port_of(cmd);
    ls = listen_on(port);
    if (ls == INVALID_SOCKET) {
        WSACleanup();
        return 3;
    }
    open_wake_sockets();
    open_probe_files();
    start_exit_child();
    start_exit_thread();
    if (!create_probe_threads()) {
        closesocket(ls);
        WSACleanup();
        return 4;
    }
    serve(ls, port);

    for (i = 0; i < MAX_CLIENTS; i++) {
        if (s_clients[i].s != INVALID_SOCKET) {
            closesocket(s_clients[i].s);
        }
    }
    WSACleanup();
    if (s_vxd_child) {
        TerminateProcess(s_vxd_child, 1);
        CloseHandle(s_vxd_child);
    }
    if (s_sleeper) {
        TerminateProcess(s_sleeper, 1);
        CloseHandle(s_sleeper);
    }
    if (s_exit_child) {
        SetEvent(s_exit_child_go);
        CloseHandle(s_exit_child);
    }
    return 0;
}
