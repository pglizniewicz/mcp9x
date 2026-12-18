/*
 * jobs.c - requests on their way through a worker thread.
 *
 * The net thread makes a Job, hands it to the queue of a worker and keeps
 * it on its pending list. The worker runs the handler and puts the job on
 * the done queue; the net thread then sends the response. A job whose
 * deadline passed, or which SYS_CANCEL names, is answered by the net
 * thread at once and marked abandoned; the worker still finishes it.
 *
 * Every request gets one answer: the response that its worker made, or
 * the status that the net thread chose. Three flags of the job decide
 * which, and they change only under s_done_lock (jobs_start(),
 * jobs_finish(), jobs_abandon()):
 *
 *   started    a worker has begun the handler. A job that is abandoned
 *              before that never runs.
 *   finished   the worker has returned and the job is on the done queue.
 *              From then on the response of the job is the answer, also
 *              when its deadline passes or a SYS_CANCEL comes before the
 *              net thread has taken the job from the queue.
 *   abandoned  the net thread has taken the answer over: collect_done()
 *              of net.c sends nothing for the job.
 *
 * So the worker learns from jobs_finish() whether its response is the
 * answer, and the net thread learns from jobs_abandon() whether the
 * handler ran, runs, or will never run.
 *
 * A job has two references. One belongs to the pending list of the net
 * thread. The other belongs to the worker queue, then to the worker, then
 * to the done queue. The net thread releases both, so a job is not freed
 * while a queue still points to it. The com thread takes a third one
 * (job_hold()) before it finishes a job: the response of a COM request
 * that was answered at its deadline is kept as the late result of the
 * session (com.c), and the job is the place where it is kept. After
 * jobs_finish() no thread writes the status or the response of a job.
 *
 * The com worker counts its abandoned jobs in another way than the other
 * workers (docs/PROTOCOL.md, "Deadlines and the late result"). A job that
 * is abandoned while it waits is not counted: it occupies nobody, the com
 * thread drops it when its turn comes, and the requests behind it wait
 * for their own deadlines. A job that is abandoned while it runs is
 * counted (jobs_worker_busy()) also after jobs_finish(), until the com
 * thread reports that it has kept or dropped the response
 * (jobs_com_settled()). So HEALTH_COM_BUSY ends only when
 * HEALTH_COM_RESULT is in its final state for that job, and no COM
 * request is taken while the com thread still releases objects for it.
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
static volatile LONG    s_com_result;   /* a late result that no COM_RESULT has returned */

#ifdef MCP9X_DEBUG
volatile LONG g_dbg_pulse_hold;
volatile LONG g_dbg_net_down;
volatile LONG g_dbg_job_nomem;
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
    Job *job;

#ifdef MCP9X_DEBUG
    if (InterlockedExchange((LONG *)&g_dbg_job_nomem, 0)) {
        return NULL;
    }
#endif
    job = (Job *)mem_alloc(sizeof(Job));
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

void job_hold(Job *job)
{
    InterlockedIncrement((LONG *)&job->refs);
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

int jobs_start(Job *job)
{
    int run;

    EnterCriticalSection(&s_done_lock);
    run = !job->abandoned;
    if (run) {
        job->started = 1;
    }
    LeaveCriticalSection(&s_done_lock);
    return run;
}

int jobs_finish(Job *job)
{
    Queue *q = &s_queue[job->worker];
    int abandoned;

    EnterCriticalSection(&s_done_lock);
    /* The answer is read here and returned by value: once the job is on
       the done queue, the net thread can free it. */
    abandoned = job->abandoned != 0;
    job->finished = 1;
    InterlockedDecrement((LONG *)&q->running);
    /* The com thread ends the count of its abandoned job itself
       (jobs_com_settled()), and only a job that ran was counted. */
    if (abandoned && job->worker != WORKER_COM) {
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
    return abandoned;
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

/*
 * Net thread, once for a job, when the job has left the pending list.
 * A job that has not finished counts as an abandoned job of its worker
 * until the worker passes it to jobs_finish(), also a job that never
 * starts: the worker is occupied for that time (jobs_worker_busy()). Of
 * the com worker only a job that runs counts, and it counts until
 * jobs_com_settled().
 */
int jobs_abandon(Job *job)
{
    int state;

    EnterCriticalSection(&s_done_lock);
    if (job->finished) {
        state = JOB_FINISHED;
    } else {
        state = job->started ? JOB_RUNNING : JOB_WAITING;
        if (!job->abandoned && (job->worker != WORKER_COM || state == JOB_RUNNING)) {
            InterlockedIncrement((LONG *)&s_queue[job->worker].running_abandoned);
        }
    }
    job->abandoned = 1;
    LeaveCriticalSection(&s_done_lock);
    return state;
}

int jobs_answered(Job *job)
{
    int abandoned;

    EnterCriticalSection(&s_done_lock);
    abandoned = job->abandoned;
    LeaveCriticalSection(&s_done_lock);
    return abandoned;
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
 * Of the two things that occupy the com worker only a call refuses a
 * request: a job that was abandoned while it ran can run without limit,
 * and its client has the means to end the call. The release of the
 * objects of an ended session ends by itself, in the measurements within
 * 0.2 s for 256 objects of a local server (docs/TESTING.md, "The first
 * COM request of a session"). A request that arrives during it is
 * queued, and the com thread makes the release before it starts the
 * request (com_thread()).
 */
int jobs_refuses(int worker)
{
    if (worker == WORKER_COM) {
        return s_queue[worker].running_abandoned > 0;
    }
    return jobs_worker_busy(worker);
}

/*
 * The com worker counts as occupied (jobs_worker_busy()) from here until
 * the com thread has released what the session held; the event wakes the
 * thread for that. Without a com thread nobody would report the release:
 * nothing is counted then.
 */
void jobs_session_ended(void)
{
    if (!(g_sys.caps & MCP9X_CAP_COM)) {
        return;
    }
    InterlockedIncrement((LONG *)&s_ended);
    SetEvent(s_queue[WORKER_COM].event);
}

void jobs_com_settled(void)
{
    InterlockedDecrement((LONG *)&s_queue[WORKER_COM].running_abandoned);
}

void jobs_com_result(int unread)
{
    InterlockedExchange((LONG *)&s_com_result, unread ? 1 : 0);
}

int jobs_com_has_result(void)
{
    return s_com_result != 0;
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
