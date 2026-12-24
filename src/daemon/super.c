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
#include "resid.h"

/* A worker may take this long from its start to the first pass of its net
   thread: it tries for BIND_RETRY_MS to bind a port that is in use. */
#define STARTUP_MS 60000UL

/* A worker whose net thread has run for this long was able to run: it
   does not continue a series of workers that ended. */
#define HEALTHY_MS 60000UL

/* How long /install waits for the result of the worker of the daemon
   that it started. It is longer than BIND_RETRY_MS, so that the result of
   a worker that found its port in use is there before the limit. */
#define LISTEN_WAIT_MS 35000UL

/* A port in use is named in the status window when the worker has tried
   for this long: the port of a worker that has just ended is in use for
   a moment too. */
#define BUSY_TEXT_MS 3000UL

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

        /* Each worker writes its own result: the fields are cleared
           before one is started. */
        shared->listen_state = SH_LISTEN_NONE;
        shared->listen_error = 0;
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

/* TRUE while the supervisor process of a daemon exists. The supervisor
   gives the mutex up before its process ends, and its handle of the stop
   event is closed only when the process ends; it ends after its worker.
   A supervisor that starts in between gets that event from CreateEventA,
   signaled: it starts a worker, finds the event signaled and ends when
   that worker has ended. So a daemon counts as stopped when both names
   are gone.

   The name of the mapping is no part of the test: on Windows 98 SE it
   stays for as long as any process has a view of the mapping, also when
   both processes of the daemon have ended (docs/TESTING.md, "The memory
   of a stopped daemon"). */
static int daemon_exists(void)
{
    HANDLE h = OpenMutexA(SYNCHRONIZE, FALSE, NAME_RUNNING);

    if (!h) {
        h = OpenEventA(SYNCHRONIZE, FALSE, NAME_STOP);
    }
    if (h) {
        CloseHandle(h);
        return 1;
    }
    return 0;
}

/* ---- the status window of /install and /uninstall ----------------- */

static INT_PTR CALLBACK status_proc(HWND window, UINT message, WPARAM wparam, LPARAM lparam)
{
    (void)window;
    (void)message;
    (void)wparam;
    (void)lparam;
    return FALSE;
}

/* Handles the messages of the status window. Every step of a wait of
   /install and /uninstall calls it, so that the window is painted and
   takes its messages while the command waits. */
static void status_pump(HWND status)
{
    MSG msg;

    if (!status) {
        return;
    }
    while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
        DispatchMessageA(&msg);
    }
}

static void status_text(HWND status, const char *text)
{
    if (status) {
        SetDlgItemTextA(status, IDC_STATUS_TEXT, text);
        status_pump(status);
    }
}

/* The window that says what the command is doing: a dialog without a
   button (mcp9x.rc), a topmost window as the boxes are. NULL with /quiet;
   the status_ functions do nothing then. */
static HWND status_open(int quiet, const char *text)
{
    HWND status;

    if (quiet) {
        return NULL;
    }
    status = CreateDialogParamA(GetModuleHandleA(NULL), MAKEINTRESOURCEA(IDD_STATUS), NULL,
                                status_proc, 0);
    status_text(status, text);
    return status;
}

static void status_close(HWND status)
{
    if (status) {
        DestroyWindow(status);
    }
}

/* One step of a wait. */
static void wait_step(HWND status)
{
    status_pump(status);
    Sleep(100);
}

/* ---- /stop, /install, /uninstall ------------------------------------ */

static int stop_daemon(HWND status)
{
    HANDLE stop = OpenEventA(EVENT_MODIFY_STATE, FALSE, NAME_STOP);
    int i;

    if (!stop) {
        return 0;               /* nothing is running */
    }
    SetEvent(stop);
    CloseHandle(stop);
    for (i = 0; i < 150; i++) {
        if (!daemon_exists()) {
            return 0;
        }
        wait_step(status);
    }
    return 1;
}

int cmd_stop(void)
{
    return stop_daemon(NULL);
}

/* The memory block of a daemon exists for as long as a process has a view
   of it, also when both processes of the daemon have ended
   (docs/TESTING.md, "The memory of a stopped daemon"). The result in such
   a block is that of the daemon that was stopped. /install clears it
   before it starts the daemon, so that its wait reads only what the
   worker of that daemon writes. */
static void clear_left_result(void)
{
    HANDLE map = OpenFileMappingA(FILE_MAP_WRITE, FALSE, NAME_SHARED);
    Shared *view;

    if (!map) {
        return;
    }
    view = (Shared *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(Shared));
    CloseHandle(map);
    if (view) {
        view->listen_state = SH_LISTEN_NONE;
        view->listen_error = 0;
        UnmapViewOfFile(view);
    }
}

/* Waits for the result that the worker of the started daemon writes into
   the shared memory (net_run) and returns the INST_ value for it, never
   INST_WAIT; *error gets the Winsock error of the worker. super is the
   process of the supervisor: when it ends without a result, the wait
   ends. The supervisor creates the memory after its start, so the first
   tries can find none.

   While the worker tries a port that is in use, the status window says
   so and counts the seconds that the worker has left. */
static int wait_result(HANDLE super, HWND status, DWORD *error)
{
    DWORD start = GetTickCount();
    DWORD busy_tick = 0;
    u32 shown = 0;
    int busy = 0;
    int verdict = INST_WAIT;
    const Shared *view = NULL;

    *error = 0;
    for (;;) {
        DWORD now = GetTickCount();
        DWORD state = SH_LISTEN_NONE;
        int ended = WaitForSingleObject(super, 0) == WAIT_OBJECT_0;

        if (!view) {
            HANDLE map = OpenFileMappingA(FILE_MAP_READ, FALSE, NAME_SHARED);

            if (map) {
                view = (const Shared *)MapViewOfFile(map, FILE_MAP_READ, 0, 0, sizeof(Shared));
                CloseHandle(map);
            }
        }
        if (view && view->magic == SHARED_MAGIC) {
            /* The worker writes the error before the state, so the state
               is read first. */
            state = view->listen_state;
            *error = view->listen_error;
        }
        verdict = inst_verdict(state, *error, ended, now - start, LISTEN_WAIT_MS);
        if (verdict != INST_WAIT) {
            break;
        }
        if (state == SH_LISTEN_BUSY) {
            if (!busy) {
                busy = 1;
                busy_tick = now;
            }
            if (now - busy_tick >= BUSY_TEXT_MS) {
                u32 left = inst_seconds_left(now - busy_tick, BIND_RETRY_MS);

                if (left != shown) {
                    char text[128];
                    char *p = str_put(text, "Port ");

                    p = str_put_u(p, g_cfg.port);
                    p = str_put(p, " is in use by another program. MCP9X keeps trying to "
                                   "open it. Seconds left: ");
                    p = str_put_u(p, left);
                    *p = '\0';
                    shown = left;
                    status_text(status, text);
                }
            }
        }
        wait_step(status);
    }
    if (view) {
        UnmapViewOfFile((LPVOID)view);
    }
    return verdict;
}

/*
 * A box is a topmost window: the Welcome window of Windows 95 is one,
 * and a box without that style was drawn under it (docs/TESTING.md, "The
 * windows of /install").
 */
static void tell(int quiet, const char *text, UINT icon)
{
    if (!quiet) {
        MessageBoxA(NULL, text, "MCP9X", MB_OK | MB_TOPMOST | icon);
    }
}

/* The last paragraph of every box of an /install that has written the
   RunServices value, unless the daemon that it started listens: the
   value stays, so Windows starts the program at its next start, and
   /uninstall removes the value. */
static const char s_value_stays[] =
    "\n\n/install has set MCP9X to start with Windows, so it will be started the next "
    "time Windows starts. To undo that, run MCP9X.EXE /uninstall.";

/* The text of the box for a daemon that was started and does not listen,
   in three paragraphs: the cause, what to do next, and that the value
   stays. error is the Winsock error of the worker for INST_WINSOCK.
   stopped is 0 when the daemon still existed 15 s after /install had
   asked it to stop: the box then does not say "not running". */
static void failure_text(int verdict, DWORD error, int stopped, char *out)
{
    const char *step;
    char *p = str_put(out, stopped ? "MCP9X is installed, but it is not running: "
                                   : "MCP9X is installed, but it does not work: ");

    if (verdict == INST_BAD_ADDRESS) {
        int i;

        for (i = 0; i < 4; i++) {
            p = str_put_u(p, g_cfg.bind_addr[i]);
            *p++ = i < 3 ? '.' : ',';
        }
        p = str_put(p, " the Bind address of MCP9X.INI, is not an address of this machine "
                       "(Winsock error ");
        p = str_put_u(p, INST_WSAEADDRNOTAVAIL);
        p = str_put(p, ").");
        step = "In MCP9X.INI, set Bind to an address of this machine, or put a \";\" in front "
               "of the Bind line. Then run /install again.";
    } else if (verdict == INST_PORT_IN_USE) {
        p = str_put(p, "another program uses port ");
        p = str_put_u(p, g_cfg.port);
        p = str_put(p, " (Winsock error ");
        p = str_put_u(p, INST_WSAEADDRINUSE);
        p = str_put(p, ").");
        step = "Close that program, or change the Port line under [mcp9x] in MCP9X.INI and "
               "the port in the configuration of the bridge. Then run /install again.";
    } else if (verdict == INST_WINSOCK) {
        p = str_put(p, "it cannot listen on port ");
        p = str_put_u(p, g_cfg.port);
        p = str_put(p, " (Winsock error ");
        p = str_put_u(p, error);
        p = str_put(p, ").");
        step = "Correct what the Winsock error reports, then run /install again.";
    } else {
        p = str_put(p, "it did not report that it was ready.");
        step = "Set Log=1 in MCP9X.INI, run /install again and read MCP9X.LOG in the "
               "directory of MCP9X.EXE.";
    }
    if (!stopped) {
        p = str_put(p, " The MCP9X that /install started has not stopped yet.");
    }
    p = str_put(p, "\n\n");
    p = str_put(p, step);
    p = str_put(p, s_value_stays);
    *p = '\0';
}

/* Returns the exit status of /install (PLAN.md 3.2). */
int cmd_install(int quiet)
{
    char value[MAX_PATH + 4];
    char text[640];
    HKEY key;
    LONG rc;
    HANDLE proc;
    HWND status;
    DWORD error = 0;
    int verdict;
    int stopped = 1;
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
    driver_marker_delete();     /* the next worker loads the driver again */
    /* A daemon that runs is this program from an earlier start or a copy
       in another directory. It is stopped, so that the program that runs
       after /install is the program that the RunServices value names. */
    status = status_open(quiet, daemon_exists()
                                    ? "Stopping the MCP9X daemon that is running..."
                                    : "Starting MCP9X...");
    if (stop_daemon(status) != 0) {
        status_close(status);
        p = str_put(text, "MCP9X is installed, but it was not started: an MCP9X that was "
                          "already running did not stop.\n\nRestart Windows to start the "
                          "MCP9X that /install has set up.");
        p = str_put(p, s_value_stays);
        *p = '\0';
        tell(quiet, text, MB_ICONEXCLAMATION);
        return 2;
    }
    clear_left_result();
    p = str_put(text, "Starting MCP9X and waiting until it listens on port ");
    p = str_put_u(p, g_cfg.port);
    p = str_put(p, "...");
    *p = '\0';
    status_text(status, text);
    proc = start_process("");
    if (!proc) {
        status_close(status);
        p = str_put(text, "MCP9X is installed, but it could not be started.\n\nRestart "
                          "Windows, or run /install again.");
        p = str_put(p, s_value_stays);
        *p = '\0';
        tell(quiet, text, MB_ICONSTOP);
        return INST_NO_RESULT;
    }
    verdict = wait_result(proc, status, &error);
    CloseHandle(proc);
    if (verdict != INST_OK) {
        /* The supervisor would start a worker again and again in the
           background: after a failure /install stops the daemon that it
           started. A daemon that still exists 15 s later ends when it
           can (the stop event stays set); the box says that it has not
           stopped yet. */
        status_text(status, "Stopping MCP9X...");
        stopped = stop_daemon(status) == 0;
    }
    status_close(status);
    if (verdict != INST_OK) {
        failure_text(verdict, error, stopped, text);
        tell(quiet, text, MB_ICONEXCLAMATION);
        return verdict;
    }
    tell(quiet, "MCP9X is installed and running.", MB_ICONINFORMATION);
    return 0;
}

int cmd_uninstall(int quiet)
{
    HKEY key;
    HWND status;
    int stopped;

    config_load();              /* sets g_exe_dir; the settings are not used */
    if (RegOpenKeyExA(HKEY_LOCAL_MACHINE, s_run_key, 0, KEY_WRITE, &key) == ERROR_SUCCESS) {
        RegDeleteValueA(key, s_run_value);
        RegCloseKey(key);
    }
    status = daemon_exists() ? status_open(quiet, "Stopping MCP9X...") : NULL;
    stopped = stop_daemon(status) == 0;
    driver_marker_delete();
    status_close(status);
    tell(quiet, stopped ? "MCP9X is stopped and will not start with Windows."
                        : "MCP9X will not start with Windows, but it is still running. "
                          "Restart Windows to stop it.",
         stopped ? MB_ICONINFORMATION : MB_ICONEXCLAMATION);
    return stopped ? 0 : 1;
}
