/*
 * super.c - the supervisor process (MCP9X.EXE without a switch, started
 * from RunServices) and the commands /install, /uninstall and /stop.
 *
 * The supervisor starts the worker and starts a new one when the worker
 * ends or when its net thread has not moved for HangSeconds. It starts
 * the new one only after the handle of the old one is signaled. While a
 * 16-bit task holds Win16Mutex, CreateProcess and TerminateProcess wait
 * (docs/STALL.md): a worker that ends during a stall is replaced when the
 * stall is over.
 *
 * MaxRestarts bounds the workers that end one after another, so that a
 * worker that cannot run is not started again and again. A worker whose
 * net thread has run for HEALTHY_MS starts the count again: its end is
 * the first of a new series. A worker that a request ends from time to
 * time (an in-process COM server with a fault, for example) therefore
 * does not use the restarts up. The restarts field of struct Shared
 * counts every restart and is not this count (docs/PROTOCOL.md,
 * SYS_HEALTH).
 */
#include "mcp9x.h"

/* A worker may take this long from its start to the first pass of its net
   thread: it waits up to 30 s for the port (tp_open). */
#define STARTUP_MS 60000UL

/* A worker whose net thread has run for this long was able to run: it
   does not continue a series of workers that ended. */
#define HEALTHY_MS 60000UL

static const char s_run_key[] = "Software\\Microsoft\\Windows\\CurrentVersion\\RunServices";
static const char s_run_value[] = "MCP9X";

static HANDLE start_process(const char *arg)
{
    char cmd[MAX_PATH + 32];
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    char *p = cmd;

    *p++ = '"';
    p = str_put(p, g_exe_path);
    *p++ = '"';
    if (arg[0]) {
        *p++ = ' ';
        p = str_put(p, arg);
    }
    *p = '\0';
    mem_zero(&si, sizeof(si));
    si.cb = sizeof(si);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        return NULL;
    }
    CloseHandle(pi.hThread);
    return pi.hProcess;
}

int super_main(void)
{
    HANDLE running, stop, map, worker;
    Shared *shared;
    DWORD started = 0;
    DWORD series = 0;           /* workers that ended one after another */

    running = CreateMutexA(NULL, TRUE, NAME_RUNNING);
    if (!running || GetLastError() == ERROR_ALREADY_EXISTS) {
        return 0;               /* a supervisor is running already */
    }
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    register_service();
    if (config_load() != 0) {
        /* The process ends with this return; Windows closes the mutex. */
        /* cppcheck-suppress resourceLeak */
        return EXIT_CONFIG;
    }
    stop = CreateEventA(NULL, TRUE, FALSE, NAME_STOP);
    map = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, sizeof(Shared),
                             NAME_SHARED);
    shared = map ? (Shared *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(Shared)) : NULL;
    if (!stop || !shared) {
        /* cppcheck-suppress resourceLeak */
        return EXIT_INIT;
    }
    mem_zero(shared, sizeof(Shared));
    shared->magic = SHARED_MAGIC;

    for (;;) {
        HANDLE both[2];
        LONG seen;
        DWORD seen_tick, code = 0;
        DWORD serve_tick = 0;   /* when the net thread first ran */
        int stopping = 0;
        int serving = 0;        /* the net thread of this worker has run */
        int healthy = 0;        /* ... and still ran HEALTHY_MS later */

        worker = start_process("/worker");
        if (!worker) {
            if (WaitForSingleObject(stop, 5000) == WAIT_OBJECT_0) {
                break;
            }
            continue;
        }
        if (started++) {
            shared->restarts++;
        }
        seen = shared->net_counter;
        seen_tick = GetTickCount();
        both[0] = stop;
        both[1] = worker;

        for (;;) {
            DWORD r = WaitForMultipleObjects(2, both, FALSE, 1000);

            if (r == WAIT_OBJECT_0) {
                /* The worker watches the same event and ends by itself. */
                if (WaitForSingleObject(worker, 10000) != WAIT_OBJECT_0) {
                    TerminateProcess(worker, EXIT_STOPPED);
                    WaitForSingleObject(worker, INFINITE);
                }
                stopping = 1;
                break;
            }
            if (r == WAIT_OBJECT_0 + 1) {
                break;
            }
            if (shared->net_counter != seen) {
                seen = shared->net_counter;
                seen_tick = GetTickCount();
                if (!serving) {
                    serving = 1;
                    serve_tick = seen_tick;
                } else if (seen_tick - serve_tick >= HEALTHY_MS) {
                    healthy = 1;
                }
            } else if (GetTickCount() - seen_tick >
                       (serving ? g_cfg.hang_seconds * 1000UL : STARTUP_MS)) {
                /* The net thread is stuck, or the worker did not get as far
                   as serving. TerminateProcess returns only when Win16Mutex
                   is free. */
                TerminateProcess(worker, EXIT_HUNG);
                WaitForSingleObject(worker, INFINITE);
                break;
            }
        }
        GetExitCodeProcess(worker, &code);
        CloseHandle(worker);
        shared->last_exit = code;
        if (stopping || code == EXIT_CONFIG || code == EXIT_STOPPED) {
            break;
        }
        series = healthy ? 1 : series + 1;
        if (series > g_cfg.max_restarts) {
            break;
        }
        /* A short pause, so that a worker that fails at once does not spin. */
        if (WaitForSingleObject(stop, 1000) == WAIT_OBJECT_0) {
            break;
        }
    }
    ReleaseMutex(running);
    CloseHandle(running);
    return 0;
}

static int supervisor_running(void)
{
    HANDLE m = OpenMutexA(SYNCHRONIZE, FALSE, NAME_RUNNING);

    if (m) {
        CloseHandle(m);
        return 1;
    }
    return 0;
}

int cmd_stop(void)
{
    HANDLE stop = OpenEventA(EVENT_MODIFY_STATE, FALSE, NAME_STOP);
    int i;

    if (!stop) {
        return 0;               /* nothing is running */
    }
    SetEvent(stop);
    CloseHandle(stop);
    for (i = 0; i < 150; i++) {
        if (!supervisor_running()) {
            return 0;
        }
        Sleep(100);
    }
    return 1;
}

static void tell(int quiet, const char *text, UINT icon)
{
    if (!quiet) {
        MessageBoxA(NULL, text, "MCP9X", MB_OK | icon);
    }
}

int cmd_install(int quiet)
{
    char value[MAX_PATH + 4];
    HKEY key;
    LONG rc;
    HANDLE proc;
    int err = config_load();
    char *p = value;

    if (err != 0) {
        tell(quiet, config_error_text(err), MB_ICONSTOP);
        return 1;
    }
    *p++ = '"';
    p = str_put(p, g_exe_path);
    *p++ = '"';
    *p = '\0';
    rc = RegCreateKeyExA(HKEY_LOCAL_MACHINE, s_run_key, 0, NULL, REG_OPTION_NON_VOLATILE,
                         KEY_WRITE, NULL, &key, NULL);
    if (rc == ERROR_SUCCESS) {
        rc = RegSetValueExA(key, s_run_value, 0, REG_SZ, (const BYTE *)value,
                            (DWORD)(p - value) + 1);
        RegCloseKey(key);
    }
    if (rc != ERROR_SUCCESS) {
        tell(quiet, "The RunServices value could not be written.", MB_ICONSTOP);
        return 1;
    }
    if (!supervisor_running()) {
        proc = start_process("");
        if (!proc) {
            tell(quiet, "MCP9X is installed, but it could not be started.", MB_ICONSTOP);
            return 1;
        }
        CloseHandle(proc);
    }
    tell(quiet, "MCP9X is installed and running.", MB_ICONINFORMATION);
    return 0;
}

int cmd_uninstall(int quiet)
{
    HKEY key;
    int stopped;

    if (RegOpenKeyExA(HKEY_LOCAL_MACHINE, s_run_key, 0, KEY_WRITE, &key) == ERROR_SUCCESS) {
        RegDeleteValueA(key, s_run_value);
        RegCloseKey(key);
    }
    stopped = cmd_stop() == 0;
    tell(quiet, stopped ? "MCP9X is stopped and no longer starts with Windows."
                        : "MCP9X no longer starts with Windows, but it is still running.",
         stopped ? MB_ICONINFORMATION : MB_ICONEXCLAMATION);
    return stopped ? 0 : 1;
}
