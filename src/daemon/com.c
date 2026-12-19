/*
 * com.c - the com worker (docs/PROTOCOL.md, COM; PLAN.md 4.1.3): the only
 * thread of the daemon that calls OLE, and the objects that the session
 * holds.
 *
 * The thread is a single-threaded apartment (CoInitialize(NULL); Windows
 * 95 retail has no CoInitializeEx, docs/TESTING.md M10). It runs one job
 * at a time and dispatches window messages while it waits for a job,
 * which OLE needs for calls that come in from other processes.
 *
 * Only the com thread uses the table of handles, so the table needs no
 * lock; com_init() fills in the generations before the thread exists.
 *
 * A request gets its answer from the net thread: the response that this
 * thread made, or MCP9X_E_TIMEOUT when the deadline of the request passed
 * while its call ran. jobs_finish() tells which. In the second case the
 * response is kept as the late result of the session (docs/PROTOCOL.md,
 * "Deadlines and the late result"), and COM_RESULT returns it.
 *
 * The thread has a message filter (IMessageFilter), which OLE asks what
 * to do when a server rejects a call: filter_retry() has the rule.
 *
 * The calls that make, query, call and release an object
 * (CoCreateInstance, GetActiveObject, QueryInterface, GetIDsOfNames,
 * Invoke, the deferred fill-in function of an EXCEPINFO, Release, the
 * VariantClear of a result, GetTypeInfoCount, GetTypeInfo and the calls
 * of the ITypeInfo that it gives) go through com_guarded(): an in-process
 * server runs in this process, and an exception in it must not end the
 * worker (docs/TESTING.md, M8). CLSIDFromProgID, CLSIDFromString and
 * the VariantChangeTypeEx of a result (comvar.c) go through it too,
 * although they call no server. CoFreeUnusedLibraries, PeekMessageA,
 * DispatchMessageA, CoRegisterMessageFilter and CoUninitialize are
 * called without it; an exception in code that a server runs there ends
 * the worker, and the supervisor starts the next one (unload_unused() has
 * the reason for CoFreeUnusedLibraries).
 *
 * com_guarded() surrounds the call on the com thread. On Windows 98 SE the
 * object of a server with the ThreadingModel "Free" ran on another
 * thread of the process (M12); what an exception in such an object does
 * was not measured.
 */
#include "com.h"

#include <process.h>
#include <excpt.h>

/* The type-description structures of OLE have their layout only when an
   enumeration is an int (Makefile, -ei; docs/TESTING.md). */
typedef char com_enum_is_int[sizeof(TYPEKIND) == 4 ? 1 : -1];

/* A handle is the index of its entry in the low bits and the generation
   of the entry above them. */
#define INDEX_BITS   10
#define INDEX_MASK   ((1UL << INDEX_BITS) - 1)
#define GEN_MASK     ((1UL << (32 - INDEX_BITS)) - 1)
typedef char com_index_fits[MCP9X_COM_MAX_HANDLES == (1L << INDEX_BITS) ? 1 : -1];

/* The stack of the com thread. The objects of in-process servers run on
   it, except those that OLE puts on a thread of its own (M12). The
   servers are written for the stack of an ordinary Win32 program, 1 MB,
   while the other threads of the daemon have the 64 KB of the link
   file. */
#define COM_STACK    0x100000UL
/* The longest wait for CoInitialize at startup. It was measured to take
   0.2 to 0.7 s (docs/TESTING.md, M2); the supervisor allows a worker 60 s
   to start (super.c, STARTUP_MS). */
#define COM_START_MS 20000UL
/* The longest wait for the releases when the worker stops. The supervisor
   ends a worker that has not stopped after 10 s (super.c). */
#define COM_STOP_MS  3000UL

/* The interface ids are defined here and not taken from uuid.lib: with
   one id from the library the linker puts its tables of ids into the
   code section of the program, and the instruction check of
   tools/check_imports.py reports bytes of them as instructions that an
   80486 does not have (docs/TESTING.md). */
static const GUID s_iid_unknown =
    { 0x00000000, 0x0000, 0x0000, { 0xC0, 0, 0, 0, 0, 0, 0, 0x46 } };
const GUID g_iid_dispatch =
    { 0x00020400, 0x0000, 0x0000, { 0xC0, 0, 0, 0, 0, 0, 0, 0x46 } };
/* IID_NULL, the `riid` of GetIDsOfNames and Invoke. */
static const GUID s_iid_null =
    { 0x00000000, 0x0000, 0x0000, { 0, 0, 0, 0, 0, 0, 0, 0 } };
static const GUID s_iid_filter =
    { 0x00000016, 0x0000, 0x0000, { 0xC0, 0, 0, 0, 0, 0, 0, 0x46 } };

#define NO_ARG       0xFFFFFFFFUL
#define MAX_CLASS    127            /* characters of a ProgID or CLSID string */

/* The OLE of Windows 98 SE unloaded a server with the ThreadingModel
   "Both" or "Free" only in a call made 11 minutes after the release of
   its last object, and in no call of the 10 minutes before
   (docs/TESTING.md, M12). */
#define UNLOAD_AGAIN_MS 660000UL

/* After how many milliseconds OLE repeats a call that the server rejected
   with SERVERCALL_RETRYLATER. An answer of 100 or more to
   RetryRejectedCall is that time; with 100 the next call came 109 to
   137 ms after the rejected one (docs/TESTING.md, M4). */
#define RETRY_MS 100UL

/* Only an entry in the state E_LIVE is found by a command. */
#define E_FREE 0
#define E_LIVE 1    /* a handle of its session */
#define E_NEW  2    /* made by the job that runs */
#define E_LATE 3    /* made by the job of the late result, which no
                       COM_RESULT has returned yet */

typedef struct {
    IDispatch *obj;
    u32        conn_id;     /* the session that holds the object */
    u32        gen;         /* 1 to GEN_MASK */
    u8         state;
} Entry;

static Entry s_tab[MCP9X_COM_MAX_HANDLES];
static u32   s_entries;         /* entries of s_tab in a state other than E_FREE */
static u32   s_next;            /* where the search for a free entry starts */
static LONG  s_seen_ended;      /* jobs_sessions_ended() that com_idle() handled */
static int   s_released;        /* an object was released since OLE was last
                                   asked to unload servers (unload_unused()) */
static int   s_again;           /* the second call of unload_unused() is due
                                   UNLOAD_AGAIN_MS after s_unload_tick */
static DWORD s_unload_tick;     /* tick count of the call after a release */
static Job  *s_job;             /* the job whose handler runs, or NULL */
static Job  *s_late;            /* the late result: the job whose response it
                                   is, with a reference of this thread; NULL
                                   when the session has none */
static int   s_returned;        /* the handler of the job that runs has put
                                   the late result into its response */

#define START_WAITING 0
#define START_READY   1
#define START_ABSENT  2
static volatile LONG s_start;       /* START_* */
static volatile LONG s_stop;        /* com_stop() was called */
static HANDLE        s_started;     /* manual-reset: CoInitialize has returned */
static HANDLE        s_stopped;     /* manual-reset: the thread is done */
static HRESULT       s_init_hr;

/* ---- calls into foreign code ---------------------------------------- */

/*
 * A function with _try keeps its own variables in memory, but Open Watcom
 * does not restore the registers that the function saves for its caller
 * when the _except block has run (found with COMPROBE, docs/TESTING.md).
 * seh_regs() is one NOP that the compiler takes to change these
 * registers, so that the function saves and restores them itself.
 * com_guarded() is the only function of the daemon with _try.
 */
extern void seh_regs(void);
#pragma aux seh_regs = "nop" modify [ebx ecx edx esi edi];

DWORD com_guarded(ComCall call, void *ctx, HRESULT *hr)
{
    DWORD fault = 0;

    seh_regs();
    _try {
        *hr = call(ctx);
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        fault = GetExceptionCode();
        if (fault == 0) {
            fault = (DWORD)E_UNEXPECTED;
        }
    }
    return fault;
}

static HRESULT call_release(void *ctx)
{
    IUnknown *unk = (IUnknown *)ctx;

    unk->lpVtbl->Release(unk);
    return S_OK;
}

/* Returns 0, or the code of the exception that Release raised. */
static DWORD release(void *unk)
{
    HRESULT hr;

    s_released = 1;
    return com_guarded(call_release, unk, &hr);
}

/*
 * Asks OLE to unload the in-process servers that have no object left
 * (CoFreeUnusedLibraries), when an object was released since the last
 * call and the table of handles is empty. Without the call every server
 * DLL that a session ever used would stay in the worker process, and
 * its file would stay in use, until the worker ends.
 *
 * The call runs code of the servers: DllCanUnloadNow, and the DllMain of
 * a DLL that OLE unloads. It is not guarded, and an exception of that
 * code ends the worker (on_fault() in worker.c). Measured with COMPROBE
 * (docs/TESTING.md, M13): an exception of DllMain did not reach an
 * _except block around the call, and after an exception of
 * DllCanUnloadNow that such a block took, Windows 98 SE left the server
 * loaded in the later calls. For that reason the call is made only with
 * an empty table: the worker that ends holds no object of the session.
 * An entry in any state counts, including one that no response has
 * named to the client. While a session holds an object, no server is
 * unloaded, and the files of the servers that the session used stay in
 * use.
 *
 * The call after a release is followed by one more, UNLOAD_AGAIN_MS
 * later, when the table is empty then: OLE can leave a server loaded in
 * the first call (M12). A release in between starts the time again.
 */
static void unload_unused(void)
{
    if (s_entries != 0) {
        return;
    }
    if (s_released) {
        s_released = 0;
        s_again = 1;
        s_unload_tick = GetTickCount();
        CoFreeUnusedLibraries();
    } else if (s_again && GetTickCount() - s_unload_tick >= UNLOAD_AGAIN_MS) {
        s_again = 0;
        CoFreeUnusedLibraries();
    }
}

/* How long the thread may wait for a job: until the second call of
   unload_unused() is due, or without a limit. */
static DWORD unload_wait(void)
{
    DWORD spent;

    if (!s_again || s_entries != 0) {
        return INFINITE;
    }
    spent = GetTickCount() - s_unload_tick;
    return spent >= UNLOAD_AGAIN_MS ? 0 : UNLOAD_AGAIN_MS - spent;
}

/* ---- the message filter --------------------------------------------- */

static int same_iid(REFIID a, const GUID *b)
{
    const u8 *x = (const u8 *)a;
    const u8 *y = (const u8 *)b;
    u32 i;

    for (i = 0; i < sizeof(GUID); i++) {
        if (x[i] != y[i]) {
            return 0;
        }
    }
    return 1;
}

static HRESULT STDMETHODCALLTYPE filter_query(IMessageFilter *self, REFIID riid, void **out)
{
    if (same_iid(riid, &s_iid_unknown) || same_iid(riid, &s_iid_filter)) {
        *out = self;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

/* The filter is a static object: the counts are not used. */
static ULONG STDMETHODCALLTYPE filter_addref(IMessageFilter *self)
{
    (void)self;
    return 2;
}

static ULONG STDMETHODCALLTYPE filter_release(IMessageFilter *self)
{
    (void)self;
    return 1;
}

/* A call that comes in, to the stub of an in-process object that a
   request passed to another server: taken, as OLE does without a
   filter. */
static DWORD STDMETHODCALLTYPE filter_incoming(IMessageFilter *self, DWORD call_type,
                                               HTASK caller, DWORD tick,
                                               LPINTERFACEINFO info)
{
    (void)self;
    (void)call_type;
    (void)caller;
    (void)tick;
    (void)info;
    return SERVERCALL_ISHANDLED;
}

/*
 * The server has rejected a call of this thread. For
 * SERVERCALL_RETRYLATER inside the handler of a job, OLE is to make the
 * call again RETRY_MS later, as long as that is before the deadline of
 * the job and nobody has answered the request (a SYS_CANCEL, the end of
 * its session): a client that no longer waits for the call gets the
 * worker back, and a call that ends here did not reach the object. After
 * that, for SERVERCALL_REJECTED, and for a call that this thread makes
 * outside a handler, the answer is -1: the call ends with
 * RPC_E_CALL_REJECTED, as it does without a filter (M4).
 *
 * Outside a handler the thread calls only Release (com_idle(),
 * late_drop(), the objects of a response that failed). On Windows 95
 * retail and Windows 98 SE a server that rejected calls took a Release
 * all the same, and ended with its last object (docs/TESTING.md, "The
 * deadlines of COM requests and the late result").
 */
static DWORD STDMETHODCALLTYPE filter_retry(IMessageFilter *self, HTASK callee, DWORD tick,
                                            DWORD reject_type)
{
    (void)self;
    (void)callee;
    (void)tick;
    if (reject_type != SERVERCALL_RETRYLATER || !s_job) {
        return (DWORD)-1;
    }
    if ((LONG)(s_job->deadline - (GetTickCount() + RETRY_MS)) <= 0 || jobs_answered(s_job)) {
        return (DWORD)-1;
    }
    return RETRY_MS;
}

/*
 * A window message has arrived for this thread while it waits for a call
 * to return. OLE called this function only while a message was in the
 * queue of the thread (M3), so the filter cannot end a call that waits
 * with an empty queue, and the daemon ends no call. The answer is the one
 * that OLE acts on without a filter.
 */
static DWORD STDMETHODCALLTYPE filter_pending(IMessageFilter *self, HTASK callee, DWORD tick,
                                              DWORD pending_type)
{
    (void)self;
    (void)callee;
    (void)tick;
    (void)pending_type;
    return PENDINGMSG_WAITDEFPROCESS;
}

static IMessageFilterVtbl s_filter_vtbl = {
    filter_query,
    filter_addref,
    filter_release,
    filter_incoming,
    filter_retry,
    filter_pending
};

static IMessageFilter s_filter = { &s_filter_vtbl };

/* ---- the E_HRESULT payload ------------------------------------------ */

/* The response of a call that failed in OLE or in the object, without
   EXCEPINFO. fault is the exception code that com_guarded() returned. */
static void fail_hresult(Job *job, u8 step, HRESULT hr, DWORD fault)
{
    job->status = MCP9X_E_HRESULT;
    job->out.len = 0;
    buf_u32(&job->out, fault ? (u32)RPC_E_SERVERFAULT : (u32)hr);
    buf_u8(&job->out, step);
    buf_u32(&job->out, fault);
    buf_u32(&job->out, NO_ARG);
    buf_u8(&job->out, 0);
}

/* The response of an Invoke that returned a failure. arg is the argument
   that it named, in the order of the request, or NO_ARG. The fields of
   the EXCEPINFO follow when info is not NULL; its strings are freed. */
static void fail_invoke(Job *job, HRESULT hr, DWORD fault, u32 arg, EXCEPINFO *info)
{
    job->status = MCP9X_E_HRESULT;
    job->out.len = 0;
    buf_u32(&job->out, (u32)hr);
    buf_u8(&job->out, MCP9X_COM_STEP_INVOKE);
    buf_u32(&job->out, fault);
    buf_u32(&job->out, arg);
    buf_u8(&job->out, info ? 1 : 0);
    if (info) {
        cv_excepinfo(&job->out, info);
    }
}

/* ---- handles -------------------------------------------------------- */

static u32 handle_of(const Entry *e)
{
    return (e->gen << INDEX_BITS) | (u32)(e - s_tab);
}

/* The entry of a handle that the session of the job holds, or NULL. */
static Entry *entry_find(const Job *job, u32 handle)
{
    Entry *e = &s_tab[handle & INDEX_MASK];

    if (e->state != E_LIVE || e->conn_id != job->conn_id || handle_of(e) != handle) {
        return NULL;
    }
    return e;
}

IDispatch *com_handle_object(const Job *job, u32 handle)
{
    Entry *e = entry_find(job, handle);

    return e ? e->obj : NULL;
}

/* Ends the entry; the caller releases the object. The next object in
   this entry gets another handle. */
static IDispatch *entry_take(Entry *e)
{
    IDispatch *obj = e->obj;

    e->obj = NULL;
    e->state = E_FREE;
    s_entries--;
    e->gen = e->gen == GEN_MASK ? 1 : e->gen + 1;
    return obj;
}

/*
 * Makes the handle of an object for the response of the job, and takes
 * over the reference of the caller. Returns 0 when the table is full or
 * the session of the job has ended; the object is released then.
 *
 * The session test keeps the table free of objects that nobody can
 * release: conn_drop() clears g_session_id before it counts the end
 * of the session, so an entry made here is seen by the com_idle() that
 * handles that count.
 */
static u32 entry_new(const Job *job, IDispatch *obj)
{
    u32 i;

    if ((u32)g_session_id == job->conn_id) {
        for (i = 0; i < MCP9X_COM_MAX_HANDLES; i++) {
            Entry *e = &s_tab[(s_next + i) & INDEX_MASK];

            if (e->state == E_FREE) {
                s_next = (u32)(e - s_tab) + 1;
                e->obj = obj;
                e->conn_id = job->conn_id;
                e->state = E_NEW;
                s_entries++;
                return handle_of(e);
            }
        }
    }
    release(obj);
    return 0;
}

u32 com_handle_new(const Job *job, IDispatch *obj)
{
    return entry_new(job, obj);
}

/* Gives every entry in the state `from` the state `to`. */
static void entries_mark(u8 from, u8 to)
{
    u32 i;

    for (i = 0; i < MCP9X_COM_MAX_HANDLES; i++) {
        if (s_tab[i].state == from) {
            s_tab[i].state = to;
        }
    }
}

/* Ends every entry in that state and releases its object: no response
   names these handles to the client, or will. */
static void entries_drop(u8 state)
{
    u32 i;

    for (i = 0; i < MCP9X_COM_MAX_HANDLES; i++) {
        if (s_tab[i].state == state) {
            release(entry_take(&s_tab[i]));
        }
    }
}

/* ---- the late result ------------------------------------------------- */

/*
 * The late result is the job of a request that the net thread answered
 * with MCP9X_E_TIMEOUT while the handler ran: its status and its response
 * payload, which nobody changes after jobs_finish(). The session has one.
 * The handles that the response names are entries in the state E_LATE
 * until a COM_RESULT has returned the result; so an object of a result is
 * a handle that the client knows, or it belongs to the late result, and
 * a result that is dropped unread takes its objects with it.
 *
 * The thread tells jobs.c whether an unread result exists
 * (HEALTH_COM_RESULT) before it ends the occupation of the worker
 * (jobs_com_settled()).
 */

/* Drops the late result and releases the objects that it names and that
   no COM_RESULT has handed to the client. */
static void late_drop(void)
{
    if (!s_late) {
        return;
    }
    entries_drop(E_LATE);
    job_release(s_late);
    s_late = NULL;
    jobs_com_result(0);
}

/* Keeps the response of the job as the late result, in place of the one
   before, and takes over the reference of the caller. The new handles of
   the job are those of the result. */
static void late_keep(Job *job)
{
    late_drop();
    entries_mark(E_NEW, E_LATE);
    s_late = job;
    jobs_com_result(1);
}

/* A COM_RESULT has returned the late result to the client: the handles
   in it are handles of the session from here on. The result stays. */
static void late_returned(void)
{
    entries_mark(E_LATE, E_LIVE);
    jobs_com_result(0);
}

/*
 * Releases the objects of sessions that have ended. The net thread
 * counts every end of a session, and SYS_HEALTH reports the worker as
 * occupied until this function has reported the count as handled
 * (jobs_worker_busy()). A request that arrives meanwhile is queued, and
 * the thread calls this function before it starts a job (com_thread()).
 * A Release can wait for its server as long as a call (docs/TESTING.md,
 * M7); the request waits with it.
 */
static void com_idle(void)
{
    for (;;) {
        LONG ended = jobs_sessions_ended();
        u32 session = (u32)g_session_id;
        u32 i;

        if (ended == s_seen_ended) {
            return;
        }
        /* late_keep() keeps a result only while g_session_id is the
           session of its job, and conn_drop() clears the id before it
           counts the end: a result of a session that has ended is seen
           here. */
        if (s_late && s_late->conn_id != session) {
            late_drop();
        }
        for (i = 0; i < MCP9X_COM_MAX_HANDLES; i++) {
            Entry *e = &s_tab[i];

            if (e->state != E_FREE && e->conn_id != session) {
                release(entry_take(e));
            }
        }
        s_seen_ended = ended;
        jobs_sessions_released(ended);
    }
}

/* ---- the thread ----------------------------------------------------- */

static void run(Job *job)
{
    /* A job that the net thread answered before it started is not run. */
    int ran = jobs_start(job);

    s_returned = 0;
    if (ran) {
        /* MCP9X_COM_RESULT_OVERHEAD: docs/PROTOCOL.md, "Deadlines and the
           late result". The response of COM_RESULT is the one that the
           other responses leave the room for. */
        u32 overhead = job->cmd == MCP9X_COM_RESULT ? 0 : MCP9X_COM_RESULT_OVERHEAD;

        s_job = job;
        job->fn(job);
        s_job = NULL;
        if (job->out.failed || job->out.len + overhead > g_cfg.max_response) {
            job_fail(job, MCP9X_E_TOO_LARGE);
        }
        if (job->status != MCP9X_OK) {
            /* The response does not carry the objects that the job
               made. */
            entries_drop(E_NEW);
        }
        /* Before the job is answered: a client that has the response to
           the release of its last object finds the file of a server that
           OLE unloaded free, and a request whose unload ends the worker
           gets no response. */
        unload_unused();
    }
    /* The reference with which this thread reads the job after
       jobs_finish(), and keeps it as the late result. */
    job_hold(job);
    if (!jobs_finish(job)) {
        /* The response of the job answers its request. What the response
           hands to the client is the client's from here on; the next
           request of the session is run after this function. */
        entries_mark(E_NEW, E_LIVE);
        if (s_returned && job->status == MCP9X_OK) {
            late_returned();
        }
        job_release(job);
        return;
    }
    /* The net thread has answered the request, or its session has ended.
       A job that ran while its session exists was answered with
       MCP9X_E_TIMEOUT (abandon_status() in net.c), which promises its
       response as the late result. COM_RESULT leaves none: its response
       is the late result that exists, and the client asks again. */
    if (ran && job->cmd != MCP9X_COM_RESULT && (u32)g_session_id == job->conn_id) {
        late_keep(job);
    } else {
        entries_drop(E_NEW);
        job_release(job);
    }
    if (ran) {
        /* Only a job that ran was counted as one that occupies the
           worker (jobs_abandon()). */
        jobs_com_settled();
    }
}

unsigned __stdcall com_thread(void *arg)
{
    HANDLE event = jobs_event(WORKER_COM);
    HRESULT filter_hr;
    MSG msg;
    u32 i;

    (void)arg;
    s_init_hr = CoInitialize(NULL);
    if (FAILED(s_init_hr)) {
        SetEvent(s_started);
        return 0;
    }
    if (InterlockedExchange((LONG *)&s_start, START_READY) == START_ABSENT) {
        /* com_start() has stopped waiting and the daemon serves without
           COM. */
        InterlockedExchange((LONG *)&s_start, START_ABSENT);
        CoUninitialize();
        return 0;
    }
    filter_hr = CoRegisterMessageFilter(&s_filter, NULL);
    if (FAILED(filter_hr)) {
        /* Without the filter a call that a server rejects ends with
           RPC_E_CALL_REJECTED at once (M4). */
        log_text_x("com: no message filter, CoRegisterMessageFilter failed with 0x",
                   (u32)filter_hr);
    }
    SetEvent(s_started);

    for (;;) {
        Job *job;

        while ((job = jobs_wait(WORKER_COM, 0)) != NULL) {
            /* The net thread queues a request also while the objects of
               an ended session exist (jobs_refuses()), and every end of
               a session from before the job was queued is counted by
               now. Those objects are released before the job starts
               (jobs_start() in run()): the job finds no entry of an
               earlier session, and while a Release waits for its server
               the job is one that waits, which the net thread answers at
               its deadline as not run. */
            com_idle();
            unload_unused();
            run(job);
        }
        /* jobs_wait() has taken the signal of the event, and the end of
           a session sets the same event as a job does. The count of the
           ended sessions is therefore read here, after jobs_wait() and
           before the wait: an end that is counted later sets the event
           again, and the wait returns for it. */
        com_idle();
        unload_unused();
        if (s_stop) {
            break;
        }
        MsgWaitForMultipleObjects(1, &event, FALSE, unload_wait(), QS_ALLINPUT);
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            DispatchMessageA(&msg);
        }
    }
    for (i = 0; i < MCP9X_COM_MAX_HANDLES; i++) {
        if (s_tab[i].state != E_FREE) {
            release(entry_take(&s_tab[i]));
        }
    }
    late_drop();
    if (SUCCEEDED(filter_hr)) {
        CoRegisterMessageFilter(NULL, NULL);
    }
    CoUninitialize();
    SetEvent(s_stopped);
    return 0;
}

/*
 * The generations start at values that differ from one worker process to
 * the next, so that a handle of an earlier worker is unlikely to be the
 * handle of an object of this one (docs/PROTOCOL.md, "Handles"). The
 * values come from the nonce generator, which has no lock and is called
 * by the net loop: this function runs before net_run() and the threads.
 */
void com_init(void)
{
    u8 seed[MCP9X_NONCE_SIZE];
    u32 x;
    u32 i;

    nonce_make(seed, (const u8 *)"com", 3);
    x = get_u32(seed) | 1;
    for (i = 0; i < MCP9X_COM_MAX_HANDLES; i++) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        s_tab[i].gen = (x & GEN_MASK) ? (x & GEN_MASK) : 1;
    }
}

void com_start(void)
{
    unsigned tid;
    HANDLE thread;

    s_started = CreateEventA(NULL, TRUE, FALSE, NULL);
    s_stopped = CreateEventA(NULL, TRUE, FALSE, NULL);
    if (!s_started || !s_stopped) {
        s_start = START_ABSENT;
        log_text("com: cannot create the events; no COM in this run");
        return;
    }
    thread = (HANDLE)_beginthreadex(NULL, COM_STACK, com_thread, NULL, 0, &tid);
    if (!thread) {
        s_start = START_ABSENT;
        log_text("com: cannot create the thread; no COM in this run");
        return;
    }
    CloseHandle(thread);
    WaitForSingleObject(s_started, COM_START_MS);
    if (InterlockedExchange((LONG *)&s_start, START_ABSENT) == START_READY) {
        InterlockedExchange((LONG *)&s_start, START_READY);
        g_sys.caps |= MCP9X_CAP_COM;
        return;
    }
    if (WaitForSingleObject(s_started, 0) == WAIT_OBJECT_0) {
        log_text_x("com: no COM in this run, CoInitialize failed with 0x", (u32)s_init_hr);
    } else {
        log_text("com: no COM in this run, CoInitialize has not returned in time");
    }
}

void com_stop(void)
{
    if (s_start != START_READY) {
        return;
    }
    InterlockedExchange((LONG *)&s_stop, 1);
    SetEvent(jobs_event(WORKER_COM));
    if (WaitForSingleObject(s_stopped, COM_STOP_MS) != WAIT_OBJECT_0) {
        log_text("com: the thread has not released its objects in time");
    }
}

/* ---- commands ------------------------------------------------------- */

typedef struct {
    WCHAR      name[MAX_CLASS + 1];
    CLSID      clsid;
    DWORD      context;
    IUnknown  *unk;
    IDispatch *disp;
} Creation;

static HRESULT call_clsid(void *ctx)
{
    Creation *c = (Creation *)ctx;

    if (c->name[0] == L'{') {
        return CLSIDFromString(c->name, &c->clsid);
    }
    return CLSIDFromProgID(c->name, &c->clsid);
}

static HRESULT call_create(void *ctx)
{
    Creation *c = (Creation *)ctx;

    return CoCreateInstance(&c->clsid, NULL, c->context, &s_iid_unknown, (void **)&c->unk);
}

static HRESULT call_active(void *ctx)
{
    Creation *c = (Creation *)ctx;

    return GetActiveObject(&c->clsid, NULL, &c->unk);
}

static HRESULT call_query(void *ctx)
{
    Creation *c = (Creation *)ctx;

    return c->unk->lpVtbl->QueryInterface(c->unk, &g_iid_dispatch, (void **)&c->disp);
}

/* Reads the `str class` of a request. Returns 0 when it is not valid. */
static int read_class(Reader *r, WCHAR *name)
{
    u16 len;
    const u8 *p = rd_str(r, &len);
    u32 i;

    if (!p || len == 0 || (len & 1) || len / 2 > MAX_CLASS) {
        return 0;
    }
    for (i = 0; i < (u32)len / 2; i++) {
        name[i] = (WCHAR)get_u16(p + 2 * i);
        if (name[i] == 0) {
            return 0;
        }
    }
    name[i] = 0;
    return 1;
}

/* The steps that COM_CREATE and COM_GET_ACTIVE share: the class, the
   object from `make`, its IDispatch, the handle. */
static void obtain(Job *job, Creation *c, ComCall make)
{
    HRESULT hr = E_UNEXPECTED;
    DWORD fault;
    u32 handle;

    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    /* The session has ended since the request came: nobody would get
       the handle. The response is not sent. */
    if ((u32)g_session_id != job->conn_id) {
        job_fail(job, MCP9X_E_CANCELLED);
        return;
    }
    fault = com_guarded(call_clsid, c, &hr);
    if (fault || FAILED(hr)) {
        fail_hresult(job, MCP9X_COM_STEP_CLASS, hr, fault);
        return;
    }
    c->unk = NULL;
    fault = com_guarded(make, c, &hr);
    if (fault || FAILED(hr) || !c->unk) {
        fail_hresult(job, MCP9X_COM_STEP_CREATE, FAILED(hr) ? hr : E_UNEXPECTED, fault);
        return;
    }
    c->disp = NULL;
    fault = com_guarded(call_query, c, &hr);
    release(c->unk);
    if (fault || FAILED(hr) || !c->disp) {
        fail_hresult(job, MCP9X_COM_STEP_QUERY, FAILED(hr) ? hr : E_NOINTERFACE, fault);
        return;
    }
    handle = entry_new(job, c->disp);
    if (!handle) {
        job_fail(job, MCP9X_E_TOO_LARGE);
        return;
    }
    buf_u32(&job->out, handle);
}

void com_create(Job *job)
{
    Creation c;
    Reader r;
    u32 context;

    rd_init(&r, job->in, job->in_len);
    if (!read_class(&r, c.name)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    context = rd_u32(&r);
    if (r.failed || r.left != 0 ||
        (context & ~(u32)(MCP9X_COM_CTX_INPROC | MCP9X_COM_CTX_LOCAL)) != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* The two bits have the values of CLSCTX_INPROC_SERVER and
       CLSCTX_LOCAL_SERVER. */
    c.context = context ? context : (DWORD)(CLSCTX_INPROC_SERVER | CLSCTX_LOCAL_SERVER);
    obtain(job, &c, call_create);
}

void com_get_active(Job *job)
{
    Creation c;
    Reader r;

    rd_init(&r, job->in, job->in_len);
    if (!read_class(&r, c.name) || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    c.context = 0;
    obtain(job, &c, call_active);
}

void com_release(Job *job)
{
    Reader r;
    Entry *e;
    DWORD fault;
    u32 handle;

    rd_init(&r, job->in, job->in_len);
    handle = rd_u32(&r);
    if (r.failed || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    e = entry_find(job, handle);
    if (!e) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* The entry ends before the call: the handle is used up when the
       command starts, whatever Release does. */
    fault = release(entry_take(e));
    if (fault) {
        fail_hresult(job, MCP9X_COM_STEP_RELEASE, E_UNEXPECTED, fault);
    }
}

/* ---- COM_INVOKE ----------------------------------------------------- */

typedef struct {
    IDispatch  *disp;
    OLECHAR    *name;
    LCID        lcid;
    DISPID      id;
    WORD        flags;
    DISPPARAMS  params;
    VARIANT    *result;     /* NULL for a call that only puts a property */
    EXCEPINFO   info;
    UINT        arg_err;
} Invocation;

static HRESULT call_ids(void *ctx)
{
    Invocation *c = (Invocation *)ctx;

    return c->disp->lpVtbl->GetIDsOfNames(c->disp, &s_iid_null, &c->name, 1, c->lcid, &c->id);
}

static HRESULT call_invoke(void *ctx)
{
    Invocation *c = (Invocation *)ctx;

    return c->disp->lpVtbl->Invoke(c->disp, c->id, &s_iid_null, c->lcid, c->flags,
                                   &c->params, c->result, &c->info, &c->arg_err);
}

static HRESULT call_fill(void *ctx)
{
    Invocation *c = (Invocation *)ctx;

    return c->info.pfnDeferredFillIn(&c->info);
}

/* The name of the member as a terminated string from the heap, or NULL
   without memory. The caller has checked the bytes. */
static OLECHAR *copy_name(const u8 *p, u32 len)
{
    OLECHAR *name = (OLECHAR *)mem_alloc(len + sizeof(OLECHAR));

    if (name) {
        mem_copy(name, p, len);
        name[len / sizeof(OLECHAR)] = 0;
    }
    return name;
}

/*
 * Whether the id is one that a type library gives a function of IUnknown
 * (QueryInterface, AddRef, Release: 0x60000000 to 0x60000002) or of
 * IDispatch (GetTypeInfoCount, GetTypeInfo, GetIDsOfNames, Invoke:
 * 0x60010000 to 0x60010003). COM_INVOKE calls no member with such an id,
 * and COM_MEMBERS lists none: the reference of a handle changes through
 * COM_RELEASE only. The Invoke of WScript.Shell of Windows 98 SE takes
 * these ids; AddRef and Release through it returned 2 and 1 for an
 * object that only the handle of the daemon referred to
 * (docs/TESTING.md, "COM_MEMBERS"). The members that an interface adds
 * to IDispatch have the ids from 0x60020000 on (Shell.Application of
 * Windows 98 SE), and they are called.
 */
static int base_member(DISPID id)
{
    u32 n = (u32)id;

    return (n >= 0x60000000UL && n <= 0x60000002UL) ||
           (n >= 0x60010000UL && n <= 0x60010003UL);
}

/* Calls the member and writes the response. The arguments are already
   converted. */
static void invoke(Job *job, Invocation *c, u32 nargs)
{
    HRESULT hr = E_UNEXPECTED;
    VARIANT result;
    CvFailure why;
    DWORD fault;
    u16 status;

    if (c->name) {
        fault = com_guarded(call_ids, c, &hr);
        if (fault || FAILED(hr)) {
            fail_hresult(job, MCP9X_COM_STEP_NAME, hr, fault);
            return;
        }
    }
    if (base_member(c->id)) {
        /* With a name the object has been asked for the id; the member
           is not called. */
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    mem_zero(&result, sizeof(result));
    V_VT(&result) = VT_EMPTY;
    mem_zero(&c->info, sizeof(c->info));
    c->arg_err = (UINT)NO_ARG;
    c->result = (c->flags & (DISPATCH_METHOD | DISPATCH_PROPERTYGET)) ? &result : NULL;
    fault = com_guarded(call_invoke, c, &hr);
    if (fault) {
        /* The result and the EXCEPINFO are in the state in which the
           exception left them, and are not read. */
        fail_hresult(job, MCP9X_COM_STEP_INVOKE, hr, fault);
        return;
    }
    if (FAILED(hr)) {
        u32 arg = NO_ARG;
        EXCEPINFO *info = NULL;

        if ((hr == DISP_E_TYPEMISMATCH || hr == DISP_E_PARAMNOTFOUND) && c->arg_err < nargs) {
            /* rgvarg has the arguments in reverse order. */
            arg = nargs - 1 - c->arg_err;
        }
        if (hr == DISP_E_EXCEPTION) {
            info = &c->info;
            if (c->info.pfnDeferredFillIn) {
                HRESULT filled;

                fault = com_guarded(call_fill, c, &filled);
                if (fault) {
                    info = NULL;
                }
            }
        }
        fail_invoke(job, hr, fault, arg, info);
        if (!info && !fault) {
            /* An object may have filled in the strings of the EXCEPINFO
               although the failure is not DISP_E_EXCEPTION. */
            SysFreeString(c->info.bstrSource);
            SysFreeString(c->info.bstrDescription);
            SysFreeString(c->info.bstrHelpFile);
        }
        cv_clear(&result);
        return;
    }
    buf_u32(&job->out, (u32)c->id);
    status = cv_result(job, &result, &why);
    cv_clear(&result);
    if (status == MCP9X_E_HRESULT) {
        fail_hresult(job, why.step, why.hr, why.fault);
    } else if (status != MCP9X_OK) {
        job_fail(job, status);
    }
}

void com_invoke(Job *job)
{
    static DISPID s_put = DISPID_PROPERTYPUT;
    VARIANT args[MCP9X_COM_MAX_ARGS];
    Invocation c;
    Reader r;
    const u8 *name;
    u32 handle, lcid, used, i, made;
    u16 flags, name_len, nargs;
    u16 status = MCP9X_OK;
    int puts;

    rd_init(&r, job->in, job->in_len);
    handle = rd_u32(&r);
    flags = rd_u16(&r);
    lcid = rd_u32(&r);
    c.id = (DISPID)rd_u32(&r);
    name = rd_str(&r, &name_len);
    nargs = rd_u16(&r);
    puts = (flags & (MCP9X_COM_PUT | MCP9X_COM_PUTREF)) != 0;
    if (r.failed || flags == 0 ||
        (flags & ~(MCP9X_COM_METHOD | MCP9X_COM_GET | MCP9X_COM_PUT | MCP9X_COM_PUTREF)) != 0 ||
        (name_len & 1) || nargs > MCP9X_COM_MAX_ARGS || (puts && nargs == 0) ||
        !cw_check(r.p, r.left, nargs, CW_REQUEST, &used) || used != r.left) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    for (i = 0; i < name_len; i += 2) {
        if (get_u16(name + i) == 0) {
            job_fail(job, MCP9X_E_BAD_ARGS);
            return;
        }
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    /* The session has ended since the request came: nobody would get
       the result. The member is not called, and the response is not
       sent. */
    if ((u32)g_session_id != job->conn_id) {
        job_fail(job, MCP9X_E_CANCELLED);
        return;
    }
    c.disp = com_handle_object(job, handle);
    if (!c.disp) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* The first argument of the call is the last element of rgvarg. */
    for (made = 0; made < nargs && status == MCP9X_OK; made++) {
        status = cv_arg(job, &r, &args[nargs - 1 - made]);
    }
    c.name = NULL;
    if (status == MCP9X_OK && name_len != 0) {
        c.name = copy_name(name, name_len);
        if (!c.name) {
            status = MCP9X_E_WIN32;
        }
    }
    if (status == MCP9X_OK) {
        c.lcid = lcid ? (LCID)lcid : LOCALE_USER_DEFAULT;
        c.flags = flags;
        c.params.rgvarg = args;
        c.params.cArgs = nargs;
        c.params.rgdispidNamedArgs = puts ? &s_put : NULL;
        c.params.cNamedArgs = puts ? 1 : 0;
        invoke(job, &c, nargs);
    } else if (status == MCP9X_E_WIN32) {
        job_fail_win32(job, ERROR_NOT_ENOUGH_MEMORY);
    } else {
        job_fail(job, status);
    }
    if (c.name) {
        mem_free(c.name);
    }
    for (i = 0; i < made; i++) {
        cv_arg_free(&args[nargs - 1 - i]);
    }
}

/* ---- COM_MEMBERS ---------------------------------------------------- */

#define MEMBERS_DEFAULT 1000    /* max_items 0 */

/*
 * One walk through the type information of an object. GetTypeInfoCount
 * and GetTypeInfo are calls to the object; the ITypeInfo that they give
 * is code of OLE for a type library, or code of the server. Every call
 * of either goes through com_guarded(). After an exception the walk
 * neither reads nor frees what the call was to fill in.
 */
typedef struct {
    IDispatch *disp;
    ITypeInfo *info;
    ITypeInfo *other;       /* the dispatch view of a dual interface */
    UINT       infos;       /* what GetTypeInfoCount reported */
    TYPEATTR  *attr;
    TYPEKIND   kind;        /* these four are copied from the TYPEATTR */
    WORD       flags;
    WORD       nfuncs;
    WORD       nvars;
    BSTR       type_name;
    UINT       index;       /* of the function, or of the variable */
    FUNCDESC  *func;
    VARDESC   *var;
    MEMBERID   id;
    BSTR      *names;
    UINT       room;        /* elements of names */
    UINT       asked;       /* names that GetNames may return */
    UINT       got;         /* names that it returned */
} Walk;

static HRESULT call_info_count(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->disp->lpVtbl->GetTypeInfoCount(w->disp, &w->infos);
}

static HRESULT call_info(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->disp->lpVtbl->GetTypeInfo(w->disp, 0, LOCALE_USER_DEFAULT, &w->info);
}

static HRESULT call_attr(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->info->lpVtbl->GetTypeAttr(w->info, &w->attr);
}

static HRESULT call_attr_free(void *ctx)
{
    Walk *w = (Walk *)ctx;

    w->info->lpVtbl->ReleaseTypeAttr(w->info, w->attr);
    return S_OK;
}

/* The dispatch view of the dual interface that w->info describes: the
   type that OLE Automation documents at the index -1 of the implemented
   types of such an interface. */
static HRESULT call_dual(void *ctx)
{
    Walk *w = (Walk *)ctx;
    HREFTYPE ref = 0;
    HRESULT hr;

    hr = w->info->lpVtbl->GetRefTypeOfImplType(w->info, (UINT)-1, &ref);
    if (FAILED(hr)) {
        return hr;
    }
    return w->info->lpVtbl->GetRefTypeInfo(w->info, ref, &w->other);
}

static HRESULT call_type_name(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->info->lpVtbl->GetDocumentation(w->info, MEMBERID_NIL, &w->type_name, NULL,
                                             NULL, NULL);
}

static HRESULT call_func(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->info->lpVtbl->GetFuncDesc(w->info, w->index, &w->func);
}

static HRESULT call_func_free(void *ctx)
{
    Walk *w = (Walk *)ctx;

    w->info->lpVtbl->ReleaseFuncDesc(w->info, w->func);
    return S_OK;
}

static HRESULT call_var(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->info->lpVtbl->GetVarDesc(w->info, w->index, &w->var);
}

static HRESULT call_var_free(void *ctx)
{
    Walk *w = (Walk *)ctx;

    w->info->lpVtbl->ReleaseVarDesc(w->info, w->var);
    return S_OK;
}

static HRESULT call_names(void *ctx)
{
    Walk *w = (Walk *)ctx;

    return w->info->lpVtbl->GetNames(w->info, w->id, w->names, w->asked, &w->got);
}

/* Appends a text of the type information as a `str` and frees it. */
static void put_name(Buf *out, BSTR text)
{
    u32 len = text ? (u32)SysStringLen(text) * 2 : 0;

    buf_str(out, (const char *)text, len > 0xFFFEUL ? 0xFFFEUL : len);
    SysFreeString(text);
}

/* TRUE when a call of the walk failed; the response of the job is the
   failure then. */
static int walk_failed(Job *job, DWORD fault, HRESULT hr)
{
    if (!fault && SUCCEEDED(hr)) {
        return 0;
    }
    fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, hr, fault);
    return 1;
}

/*
 * Appends one member: its fields, then the names that GetNames has for
 * its id, the name of the member and at most `nparams` names of
 * parameters. Returns FALSE when the response of the job is a failure.
 */
static int put_member(Job *job, Walk *w, MEMBERID id, u16 kinds, VARTYPE vt, u16 nparams,
                      SHORT nopt)
{
    UINT need = (UINT)nparams + 1;
    HRESULT hr;
    DWORD fault;
    UINT i;

    if (need > w->room) {
        mem_free(w->names);
        w->room = 0;
        w->names = (BSTR *)mem_alloc(need * sizeof(BSTR));
        if (!w->names) {
            job_fail_win32(job, ERROR_NOT_ENOUGH_MEMORY);
            return 0;
        }
        w->room = need;
    }
    mem_zero(w->names, need * sizeof(BSTR));
    w->id = id;
    w->asked = need;
    w->got = 0;
    fault = com_guarded(call_names, w, &hr);
    if (walk_failed(job, fault, hr)) {
        return 0;
    }
    if (w->got > need) {
        w->got = need;
    }
    buf_u32(&job->out, (u32)id);
    buf_u16(&job->out, kinds);
    buf_u16(&job->out, (u16)vt);
    buf_u16(&job->out, nparams);
    buf_u16(&job->out, (u16)nopt);
    buf_u16(&job->out, (u16)w->got);
    for (i = 0; i < w->got; i++) {
        put_name(&job->out, w->names[i]);
    }
    return 1;
}

/* Reads the TYPEATTR of w->info into w->kind, flags, nfuncs and nvars.
   Returns FALSE when the response of the job is a failure. */
static int walk_attr(Job *job, Walk *w)
{
    HRESULT hr = E_UNEXPECTED;
    DWORD fault;

    w->attr = NULL;
    fault = com_guarded(call_attr, w, &hr);
    if (walk_failed(job, fault, hr)) {
        return 0;
    }
    if (!w->attr) {
        fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, E_UNEXPECTED, 0);
        return 0;
    }
    w->kind = w->attr->typekind;
    w->flags = w->attr->wTypeFlags;
    w->nfuncs = w->attr->cFuncs;
    w->nvars = w->attr->cVars;
    fault = com_guarded(call_attr_free, w, &hr);
    return !walk_failed(job, fault, hr);
}

/*
 * The members of the type information: the functions, then the
 * variables, without those that have the restricted flag and without
 * those that COM_INVOKE does not call (base_member()), `limit` at most.
 * One more member than that sets `truncated` in the response.
 *
 * GetTypeInfo of an object with a dual interface can give the
 * description of the interface (TKIND_INTERFACE), in which every
 * function returns an HRESULT and has its result as one more parameter.
 * WScript.Shell and Shell.Application of Windows 98 SE do. The walk
 * takes the dispatch view of such a type, which describes the members as
 * Invoke takes them. That view also has entries for the functions of
 * IUnknown and IDispatch; the type library of WScript.Shell gives them no
 * restricted flag.
 *
 * A function or variable below the count of the TYPEATTR for which
 * GetFuncDesc or GetVarDesc answers TYPE_E_ELEMENTNOTFOUND is left out,
 * and the walk goes on. Wine 11.23 counts 7 functions more for the type
 * of the test servers than the type has, and answers so for the last 7
 * (docs/TESTING.md, "The fixtures"); Windows 95 retail and Windows 98 SE
 * count the functions that the type has. Every other failure of a call
 * ends the walk with that failure.
 */
static void members(Job *job, Walk *w, u32 limit)
{
    HRESULT hr = E_UNEXPECTED;
    DWORD fault;
    u32 count = 0;
    u32 count_at;
    int truncated = 0;
    int ok = 1;
    UINT i;

    fault = com_guarded(call_info_count, w, &hr);
    if (fault) {
        fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, hr, fault);
        return;
    }
    if (SUCCEEDED(hr) && w->infos == 0) {
        fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, E_NOTIMPL, 0);
        return;
    }
    /* A GetTypeInfoCount that failed leaves the answer to GetTypeInfo. */
    fault = com_guarded(call_info, w, &hr);
    if (walk_failed(job, fault, hr)) {
        w->info = NULL;
        return;
    }
    if (!w->info) {
        fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, E_NOTIMPL, 0);
        return;
    }
    if (!walk_attr(job, w)) {
        return;
    }
    if (w->kind == TKIND_INTERFACE && (w->flags & TYPEFLAG_FDUAL)) {
        fault = com_guarded(call_dual, w, &hr);
        if (walk_failed(job, fault, hr)) {
            w->other = NULL;
            return;
        }
        if (!w->other) {
            fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, E_UNEXPECTED, 0);
            return;
        }
        release(w->info);
        w->info = w->other;
        w->other = NULL;
        if (!walk_attr(job, w)) {
            return;
        }
    }
    fault = com_guarded(call_type_name, w, &hr);
    if (walk_failed(job, fault, hr)) {
        return;
    }
    buf_u8(&job->out, 0);
    buf_u16(&job->out, (u16)w->kind);
    put_name(&job->out, w->type_name);
    count_at = job->out.len;
    buf_u32(&job->out, 0);

    for (i = 0; ok && !truncated && i < w->nfuncs; i++) {
        w->index = i;
        w->func = NULL;
        fault = com_guarded(call_func, w, &hr);
        if (!fault && hr == TYPE_E_ELEMENTNOTFOUND) {
            /* Counted and not described: see the comment above. */
            continue;
        }
        if (walk_failed(job, fault, hr)) {
            return;
        }
        if (!w->func) {
            fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, E_UNEXPECTED, 0);
            return;
        }
        if (!(w->func->wFuncFlags & FUNCFLAG_FRESTRICTED) && !base_member(w->func->memid)) {
            if (count == limit) {
                truncated = 1;
            } else {
                SHORT nparams = w->func->cParams;

                ok = put_member(job, w, w->func->memid, (u16)w->func->invkind,
                                w->func->elemdescFunc.tdesc.vt,
                                (u16)(nparams > 0 ? nparams : 0), w->func->cParamsOpt);
                count++;
            }
        }
        fault = com_guarded(call_func_free, w, &hr);
        if (ok && walk_failed(job, fault, hr)) {
            return;
        }
    }
    for (i = 0; ok && !truncated && i < w->nvars; i++) {
        w->index = i;
        w->var = NULL;
        fault = com_guarded(call_var, w, &hr);
        if (!fault && hr == TYPE_E_ELEMENTNOTFOUND) {
            continue;
        }
        if (walk_failed(job, fault, hr)) {
            return;
        }
        if (!w->var) {
            fail_hresult(job, MCP9X_COM_STEP_TYPEINFO, E_UNEXPECTED, 0);
            return;
        }
        if (!(w->var->wVarFlags & VARFLAG_FRESTRICTED) && !base_member(w->var->memid)) {
            if (count == limit) {
                truncated = 1;
            } else {
                u16 kinds = MCP9X_COM_GET;

                if (!(w->var->wVarFlags & VARFLAG_FREADONLY)) {
                    kinds |= MCP9X_COM_PUT;
                }
                ok = put_member(job, w, w->var->memid, kinds, w->var->elemdescVar.tdesc.vt,
                                0, 0);
                count++;
            }
        }
        fault = com_guarded(call_var_free, w, &hr);
        if (ok && walk_failed(job, fault, hr)) {
            return;
        }
    }
    if (!ok) {
        return;
    }
    buf_patch_u32(&job->out, count_at, count);
    if (truncated && !job->out.failed) {
        job->out.data[0] = 1;
    }
}

void com_members(Job *job)
{
    Reader r;
    Walk w;
    u32 handle, limit;

    rd_init(&r, job->in, job->in_len);
    handle = rd_u32(&r);
    limit = rd_u32(&r);
    if (r.failed || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* The session has ended since the request came: nobody would get
       the answer. The object is not called. */
    if ((u32)g_session_id != job->conn_id) {
        job_fail(job, MCP9X_E_CANCELLED);
        return;
    }
    mem_zero(&w, sizeof(w));
    w.disp = com_handle_object(job, handle);
    if (!w.disp) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    members(job, &w, limit ? limit : MEMBERS_DEFAULT);
    mem_free(w.names);
    if (w.info) {
        release(w.info);
    }
}

/* ---- COM_RESULT ----------------------------------------------------- */

void com_result(Job *job)
{
    Reader r;
    u32 req_id;

    rd_init(&r, job->in, job->in_len);
    req_id = rd_u32(&r);
    if (r.failed || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    /* com_idle() drops the result of a session that has ended; a request
       of the next session that runs before it must not see that
       result. */
    if (!s_late || s_late->conn_id != job->conn_id) {
        buf_u8(&job->out, MCP9X_COM_RES_NONE);
        return;
    }
    if (req_id != 0 && req_id != s_late->req_id) {
        buf_u8(&job->out, MCP9X_COM_RES_OTHER);
        buf_u32(&job->out, s_late->req_id);
        buf_u16(&job->out, s_late->cmd);
        return;
    }
    buf_u8(&job->out, MCP9X_COM_RES_THIS);
    buf_u32(&job->out, s_late->req_id);
    buf_u16(&job->out, s_late->cmd);
    buf_u16(&job->out, s_late->status);
    buf_bytes(&job->out, s_late->out.data, s_late->out.len);
    /* The handles of the result become handles of the session when this
       response is the answer to its request (run()). */
    s_returned = 1;
}
