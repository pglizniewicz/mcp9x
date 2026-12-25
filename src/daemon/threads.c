/*
 * threads.c - the worker threads. All of them start in threads_start(),
 * before the net thread serves: CreateThread does not return while
 * Win16Mutex is held (docs/STALL.md).
 */
#include <process.h>

#include "mcp9x.h"

static void run(Job *job)
{
    /* A job that the net thread answered before it started is not run. */
    if (jobs_start(job)) {
        job->fn(job);
        if (job->out.failed) {
            job_fail(job, MCP9X_E_TOO_LARGE);
        }
    }
    /* The done queue takes over the reference of this thread. */
    jobs_finish(job);
}

static int start_thread(unsigned (__stdcall *fn)(void *))
{
    unsigned tid;
    HANDLE h = (HANDLE)_beginthreadex(NULL, 0, fn, NULL, 0, &tid);

    if (!h) {
        return -1;
    }
    CloseHandle(h);
    return 0;
}

int threads_start(void)
{
    int i;

    if (reset_init() != 0 || hard_reset_init() != 0) {
        return -1;
    }
    /* The com thread is the first one (PLAN.md 4.1.3); the daemon runs
       without it when OLE does not start. */
    com_start();
    if (start_thread(pulse_thread) != 0 || start_thread(ui_thread) != 0 ||
        start_thread(io_thread) != 0 || start_thread(reset_thread) != 0 ||
        start_thread(hard_reset_thread) != 0) {
        return -1;
    }
    for (i = 0; i < EXEC_THREADS; i++) {
        if (start_thread(exec_thread) != 0) {
            return -1;
        }
    }
    return 0;
}

/*
 * pulse: tells the net thread whether USER answers. Every PULSE_MS it
 * calls FindWindowA, which was measured to wait while a 16-bit task holds
 * Win16Mutex (docs/STALL.md, probe "user"), and stamps a tick when the
 * call has returned. The net thread takes a stamp older than UI_STALL_MS
 * as a ui stall. The thread runs no jobs, so a ui job that takes long (a
 * message to a window that does not answer, a modal dialog) does not look
 * like a stall.
 */
unsigned __stdcall pulse_thread(void *arg)
{
    (void)arg;
    for (;;) {
#ifdef MCP9X_DEBUG
        LONG hold = InterlockedExchange((LONG *)&g_dbg_pulse_hold, 0);

        if (hold) {
            Sleep((DWORD)hold);
        }
#endif
        FindWindowA("MCP9X.NoSuchWindowClass", NULL);
        pulse_stamp();
        Sleep(PULSE_MS);
    }
}

/* ui: the only thread that runs jobs with USER32 and GDI32 calls. */
unsigned __stdcall ui_thread(void *arg)
{
    HANDLE event = jobs_event(WORKER_UI);
    MSG msg;

    (void)arg;
    /* Makes the message queue of this thread. */
    PeekMessageA(&msg, NULL, 0, 0, PM_NOREMOVE);
    for (;;) {
        Job *job;

        while ((job = jobs_wait(WORKER_UI, 0)) != NULL) {
            run(job);
        }
        MsgWaitForMultipleObjects(1, &event, FALSE, INFINITE, QS_ALLINPUT);
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }
    }
}

/* io: registry, files, process lists; also writes the log. */
unsigned __stdcall io_thread(void *arg)
{
    (void)arg;
    for (;;) {
        Job *job = jobs_wait(WORKER_IO, 1000);

        if (job) {
            run(job);
        }
        hw_vol_idle();
        log_flush();
    }
}

/* exec: a pool of threads for CreateProcess, which waits for Win16Mutex. */
unsigned __stdcall exec_thread(void *arg)
{
    (void)arg;
    for (;;) {
        Job *job = jobs_wait(WORKER_EXEC, INFINITE);

        if (job) {
            run(job);
        }
    }
}
