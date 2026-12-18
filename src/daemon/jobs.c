/*
 * jobs.c - requests on their way through a worker thread.
 *
 * The net thread makes a Job, hands it to the queue of a worker and keeps
 * it on its pending list. The worker runs the handler and puts the job on
 * the done queue; the net thread then sends the response. A job whose
 * deadline passed is answered by the net thread at once and marked
 * abandoned; the worker still finishes it.
 *
 * A job has two references. One belongs to the pending list of the net
 * thread. The other belongs to the worker queue, then to the worker, then
 * to the done queue. The net thread releases both, so a job is freed on
 * the net thread and never while a queue still points to it.
 *
 * The queues use a critical section and an event each. Nothing here
 * calls USER32 or creates a thread: the net thread is one of the callers.
 */
#include "mcp9x.h"

typedef struct {
    CRITICAL_SECTION lock;
    HANDLE           event;         /* auto-reset: the queue has a job */
    Job             *head;
    Job             *tail;
    volatile LONG    running;       /* jobs inside a handler */
    volatile LONG    running_abandoned;
} Queue;

static Queue            s_queue[WORKER_COUNT];
static CRITICAL_SECTION s_done_lock;
static Job             *s_done_head;
static Job             *s_done_tail;
static volatile LONG    s_pulse_stamp;
static volatile LONG    s_ended;        /* sessions that have ended */
static volatile LONG    s_released;     /* of them, released by the com thread */

#ifdef MCP9X_DEBUG
volatile LONG g_dbg_pulse_hold;
volatile LONG g_dbg_net_down;
#endif

void pulse_stamp(void)
{
    InterlockedExchange((LONG *)&s_pulse_stamp, (LONG)GetTickCount());
}

HANDLE jobs_event(int worker)
{
    return s_queue[worker].event;
}

u32 pulse_age(void)
{
    /* The stamp is read before the tick count. Read after it, a stamp
       that the pulse thread wrote between the two reads could be the
       later of the two values, and the age would be below zero: a very
       large unsigned number, which the net thread would take for a
       stall. */
    DWORD stamp = (DWORD)s_pulse_stamp;

    return (u32)(GetTickCount() - stamp);
}

int jobs_init(void)
{
    int i;

    InitializeCriticalSection(&s_done_lock);
    for (i = 0; i < WORKER_COUNT; i++) {
        InitializeCriticalSection(&s_queue[i].lock);
        s_queue[i].event = CreateEventA(NULL, FALSE, FALSE, NULL);
        if (!s_queue[i].event) {
            return -1;
        }
    }
    pulse_stamp();
    return 0;
}

Job *job_new(u32 conn_id, u32 req_id, u16 cmd, int worker, JobHandler fn,
             u8 *in, u32 in_len, DWORD deadline)
{
    Job *job = (Job *)mem_alloc(sizeof(Job));

    if (!job) {
        return NULL;
    }
    mem_zero(job, sizeof(Job));
    job->refs = 2;              /* the pending list and the worker queue */
    job->conn_id = conn_id;
    job->req_id = req_id;
    job->cmd = cmd;
    job->worker = worker;
    job->fn = fn;
    job->in = in;
    job->in_len = in_len;
    job->deadline = deadline;
    job->status = MCP9X_OK;
    buf_init(&job->out);
    return job;
}

void job_release(Job *job)
{
    if (InterlockedDecrement((LONG *)&job->refs) == 0) {
        mem_free(job->in);
        buf_free(&job->out);
        mem_free(job);
    }
}

void jobs_submit(Job *job)
{
    Queue *q = &s_queue[job->worker];

    job->next = NULL;
    EnterCriticalSection(&q->lock);
    if (q->tail) {
        q->tail->next = job;
    } else {
        q->head = job;
    }
    q->tail = job;
    LeaveCriticalSection(&q->lock);
    SetEvent(q->event);
}

Job *jobs_wait(int worker, DWORD timeout_ms)
{
    Queue *q = &s_queue[worker];
    Job *job;

    for (;;) {
        EnterCriticalSection(&q->lock);
        job = q->head;
        if (job) {
            q->head = job->next;
            if (!q->head) {
                q->tail = NULL;
            }
            if (q->head) {
                SetEvent(q->event);     /* another thread of a pool may take it */
            }
            InterlockedIncrement((LONG *)&q->running);
        }
        LeaveCriticalSection(&q->lock);
        if (job) {
            job->next = NULL;
            return job;
        }
        if (WaitForSingleObject(q->event, timeout_ms) != WAIT_OBJECT_0) {
            return NULL;
        }
    }
}

void jobs_finish(Job *job)
{
    Queue *q = &s_queue[job->worker];

    EnterCriticalSection(&s_done_lock);
    /* Under the lock, so that the net thread, which sets "abandoned" under
       the same lock, and this thread agree on who counts the job. */
    job->finished = 1;
    InterlockedDecrement((LONG *)&q->running);
    if (job->abandoned) {
        InterlockedDecrement((LONG *)&q->running_abandoned);
    }
    job->next = NULL;
    if (s_done_tail) {
        s_done_tail->next = job;
    } else {
        s_done_head = job;
    }
    s_done_tail = job;
    LeaveCriticalSection(&s_done_lock);
    net_wake();
}

Job *jobs_take_done(void)
{
    Job *job;

    EnterCriticalSection(&s_done_lock);
    job = s_done_head;
    if (job) {
        s_done_head = job->next;
        if (!s_done_head) {
            s_done_tail = NULL;
        }
    }
    LeaveCriticalSection(&s_done_lock);
    return job;
}

/* Net thread: the job gets no response from its worker any more. Returns
   1 when the worker has not finished it yet. */
int jobs_abandon(Job *job)
{
    int still_running = 0;

    EnterCriticalSection(&s_done_lock);
    if (!job->abandoned) {
        job->abandoned = 1;
        if (!job->finished) {
            InterlockedIncrement((LONG *)&s_queue[job->worker].running_abandoned);
            still_running = 1;
        }
    }
    LeaveCriticalSection(&s_done_lock);
    return still_running;
}

int jobs_worker_busy(int worker)
{
    if (worker == WORKER_EXEC) {
        return s_queue[worker].running >= EXEC_THREADS;
    }
    if (worker == WORKER_COM && s_ended != s_released) {
        return 1;
    }
    return s_queue[worker].running_abandoned > 0;
}

/*
 * The com worker counts as occupied from here until the com thread has
 * looked at its objects, so that no request of the next session runs
 * between the end of a session and the release of what it held. Without
 * a com thread nobody would report the release: nothing is counted then.
 */
void jobs_session_ended(void)
{
    if (!(g_sys.caps & MCP9X_CAP_COM)) {
        return;
    }
    InterlockedIncrement((LONG *)&s_ended);
    SetEvent(s_queue[WORKER_COM].event);
}

LONG jobs_sessions_ended(void)
{
    return s_ended;
}

void jobs_sessions_released(LONG n)
{
    InterlockedExchange((LONG *)&s_released, n);
}

u32 jobs_abandoned_running(void)
{
    u32 n = 0;
    int i;

    for (i = 0; i < WORKER_COUNT; i++) {
        n += (u32)s_queue[i].running_abandoned;
    }
    return n;
}

void job_fail(Job *job, u16 status)
{
    job->status = status;
    job->out.len = 0;
}

void job_fail_win32(Job *job, DWORD error)
{
    job->status = MCP9X_E_WIN32;
    job->out.len = 0;
    buf_u32(&job->out, error);
}

int job_allowed(Job *job, u32 write_class)
{
    if (g_cfg.write_classes & write_class) {
        return 1;
    }
    job_fail(job, MCP9X_E_DENIED);
    return 0;
}
