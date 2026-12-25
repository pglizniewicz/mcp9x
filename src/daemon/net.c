/*
 * net.c - the net thread: connections, framing, the session, dispatch and
 * deadlines (PLAN.md 4.1.1, docs/PROTOCOL.md).
 *
 * This thread never waits for another thread and never calls a function
 * that waits for Win16Mutex. Commands it cannot answer itself go to a
 * worker as a Job; it answers them when the worker is done or when their
 * deadline passes, whichever comes first. Which came first is what
 * jobs_abandon() returns, not what this thread has seen so far: a worker
 * can finish a job after collect_done() of a pass and before the deadline
 * check of the same pass, and such a job is answered with its response.
 *
 * The status of a COM request that this thread answers tells the client
 * whether the call was made (docs/PROTOCOL.md, "Deadlines and the late
 * result"): MCP9X_E_TIMEOUT for a job that runs, and for no other;
 * abandon_status() has the rule.
 */
#include "auth.h"
#include "mcp9x.h"
#include "sha256.h"
#include "transport.h"

#define ST_HELLO 1      /* connected, SYS_HELLO not seen yet */
#define ST_AUTH  2      /* SYS_HELLO answered */
#define ST_OPEN  3      /* SYS_AUTH passed: this is the session */

#define POLL_MS         200
#define CLOSE_GRACE_MS  500         /* from the last frame sent to the reset */
#define MAX_QUEUED      0x800000UL  /* bytes waiting for one slow peer */
#define FRAMES_PER_PASS 32

typedef struct OutBuf {
    struct OutBuf *next;
    u32            len;
    u32            sent;
    u8             data[1];
} OutBuf;

typedef struct {
    int         state;          /* 0 = link not in use */
    u32         id;             /* different for every connection */
    DWORD       accepted;
    u8          raw[MCP9X_HEADER_SIZE];
    u32         raw_got;
    int         have_header;
    Mcp9xHeader hdr;
    u8         *payload;
    u32         payload_got;
    u32         max_payload;    /* frame cap in force for this connection */
    u32         negotiated;     /* cap of SYS_HELLO, in force from SYS_AUTH on */
    u8          client_nonce[MCP9X_NONCE_SIZE];
    u8          server_nonce[MCP9X_NONCE_SIZE];
    OutBuf     *out_head;
    OutBuf     *out_tail;
    u32         out_bytes;
    int         closing;        /* nothing more is read; drop after the last frame */
    int         close_armed;    /* the last frame is sent, close_at is set */
    DWORD       close_at;       /* tick of the drop */
    u32         evmask;
} Conn;

static Conn        s_conn[TP_MAX_LINKS];
static u32         s_next_id;
static Job        *s_pending;
static NetCounters s_counters;
static int         s_stalled;
static int         s_orphans;      /* a session ended: its jobs need abandoning */
static HANDLE      s_stop;
static int         s_exit_requested;
static u32         s_exit_code;

void net_wake(void)
{
    tp_wake();
}

/* ---- sending ------------------------------------------------------ */

static void conn_drop(int link);

static void conn_flush(int link)
{
    Conn *c = &s_conn[link];

    while (c->out_head) {
        OutBuf *b = c->out_head;
        int n = tp_write(link, b->data + b->sent, b->len - b->sent);

        if (n < 0) {
            conn_drop(link);
            return;
        }
        if (n == 0) {
            return;
        }
        b->sent += (u32)n;
        c->out_bytes -= (u32)n;
        if (b->sent == b->len) {
            c->out_head = b->next;
            if (!c->out_head) {
                c->out_tail = NULL;
            }
            mem_free(b);
        }
    }
    /* The last frame has gone to the stack. The link is dropped with a
       reset, which would cancel data still on its way, so the drop waits
       for CLOSE_GRACE_MS (check_deadlines) or for the close of the peer. */
    if (c->closing && !c->close_armed) {
        c->close_armed = 1;
        c->close_at = GetTickCount() + CLOSE_GRACE_MS;
    }
}

/* Queues one frame. Its payload is the pre_len bytes at pre, then the
   len bytes at payload. Without memory for the frame the connection is
   dropped: the session ends, and the objects that its responses returned
   are released. */
static void conn_frame2(int link, u8 kind, u16 cmd, u16 flags, u16 status, u32 req_id,
                        const u8 *pre, u32 pre_len, const u8 *payload, u32 len)
{
    Conn *c = &s_conn[link];
    Mcp9xHeader h;
    OutBuf *b;
    u32 total = pre_len + len;

    if (!c->state) {
        return;
    }
    if (c->out_bytes + MCP9X_HEADER_SIZE + total > MAX_QUEUED) {
        conn_drop(link);            /* the peer does not read */
        return;
    }
    b = (OutBuf *)mem_alloc(sizeof(OutBuf) + MCP9X_HEADER_SIZE + total);
    if (!b) {
        conn_drop(link);
        return;
    }
    if (s_stalled) {
        flags |= MCP9X_FLAG_UI_STALLED;
    }
    frame_fill(&h, kind, cmd, flags, status, req_id, total);
    /* The block was allocated with room for the header and the payload;
       data[1] is only the declared size. */
    /* cppcheck-suppress argumentSize */
    frame_encode(&h, b->data);
    if (pre_len) {
        mem_copy(b->data + MCP9X_HEADER_SIZE, pre, pre_len);
    }
    if (len) {
        mem_copy(b->data + MCP9X_HEADER_SIZE + pre_len, payload, len);
    }
    b->next = NULL;
    b->len = MCP9X_HEADER_SIZE + total;
    b->sent = 0;
    if (c->out_tail) {
        c->out_tail->next = b;
    } else {
        c->out_head = b;
    }
    c->out_tail = b;
    c->out_bytes += b->len;
}

/* Queues one frame with the payload in one piece. */
static void conn_frame(int link, u8 kind, u16 cmd, u16 flags, u16 status, u32 req_id,
                       const u8 *payload, u32 len)
{
    conn_frame2(link, kind, cmd, flags, status, req_id, NULL, 0, payload, len);
}

/* Sends a response, in several frames when it exceeds the frame cap. */
static void respond(int link, u16 cmd, u32 req_id, u16 status, const u8 *payload, u32 len)
{
    Conn *c = &s_conn[link];
    u32 cap = c->max_payload;
    u8 first[4];
    u32 done, n;

    if (!c->state) {
        return;
    }
    if (len > g_cfg.max_response) {
        status = MCP9X_E_TOO_LARGE;
        len = 0;
    }
    if (len <= cap) {
        conn_frame(link, MCP9X_KIND_RESPONSE, cmd, 0, status, req_id, payload, len);
        conn_flush(link);
        return;
    }
    /* First frame: u32 total length, then as much as fits. */
    put_u32(first, len);
    n = cap - 4;
    conn_frame2(link, MCP9X_KIND_RESPONSE, cmd, MCP9X_FLAG_MORE, status, req_id,
                first, 4, payload, n);
    done = n;
    while (done < len && s_conn[link].state) {
        n = len - done;
        if (n > cap) {
            n = cap;
        }
        conn_frame(link, MCP9X_KIND_RESPONSE, cmd,
                   (u16)(done + n < len ? MCP9X_FLAG_MORE : 0), status, req_id,
                   payload + done, n);
        done += n;
    }
    if (s_conn[link].state) {
        conn_flush(link);
    }
}

static void respond_status(int link, u16 cmd, u32 req_id, u16 status)
{
    respond(link, cmd, req_id, status, NULL, 0);
}

/* Drops the link shortly after everything queued for it has been sent. */
static void close_when_sent(int link)
{
    if (s_conn[link].state) {
        s_conn[link].closing = 1;
        conn_flush(link);
    }
}

/* ---- connections and the session ---------------------------------- */

static int session_link(void)
{
    int i;

    for (i = 0; i < TP_MAX_LINKS; i++) {
        if (s_conn[i].state == ST_OPEN) {
            return i;
        }
    }
    return -1;
}

static int link_of(u32 conn_id)
{
    int i;

    for (i = 0; i < TP_MAX_LINKS; i++) {
        if (s_conn[i].state == ST_OPEN && s_conn[i].id == conn_id) {
            return i;
        }
    }
    return -1;
}

/* Sends the response that the worker of the job made. Only for a job
   that has finished. */
static void respond_job(Job *job)
{
    int link = link_of(job->conn_id);

    if (link >= 0) {
        respond(link, job->cmd, job->req_id, job->status, job->out.data, job->out.len);
    }
}

/*
 * Abandons every pending job whose session is gone. conn_drop() only sets
 * s_orphans; the loop calls this between its steps, and route() before it
 * asks whether the worker refuses, so that no function that walks the
 * pending list has it changed by a send that failed.
 */
static void reap_orphans(void)
{
    Job **pp = &s_pending;

    s_orphans = 0;
    while (*pp) {
        Job *job = *pp;

        if (link_of(job->conn_id) < 0) {
            *pp = job->pend_next;
            jobs_abandon(job);
            job_release(job);       /* the reference of the pending list */
        } else {
            pp = &job->pend_next;
        }
    }
}

static void conn_drop(int link)
{
    Conn *c = &s_conn[link];

    if (!c->state) {
        return;
    }
    if (c->state == ST_OPEN) {
        s_orphans = 1;
        /* In this order: the com thread takes the count as "the id of
           the session that ended differs from g_session_id". */
        InterlockedExchange((LONG *)&g_session_id, 0);
        jobs_session_ended();
    }
    tp_drop(link);
    while (c->out_head) {
        OutBuf *b = c->out_head;

        c->out_head = b->next;
        mem_free(b);
    }
    mem_free(c->payload);
    mem_zero(c, sizeof(*c));
}

static void conn_accept(int link)
{
    Conn *c = &s_conn[link];

    mem_zero(c, sizeof(*c));
    c->state = ST_HELLO;
    if (++s_next_id == 0) {
        s_next_id = 1;
    }
    c->id = s_next_id;
    c->accepted = GetTickCount();
    c->max_payload = PREAUTH_PAYLOAD;
}

/* ---- commands answered here ---------------------------------------- */

static void do_hello(int link, const u8 *payload, u32 len)
{
    Conn *c = &s_conn[link];
    Reader r;
    u8 ver_min, ver_max;
    u32 max_payload;
    const u8 *nonce;
    Buf out;

    rd_init(&r, payload, len);
    ver_min = rd_u8(&r);
    ver_max = rd_u8(&r);
    rd_u16(&r);
    max_payload = rd_u32(&r);
    nonce = rd_bytes(&r, MCP9X_NONCE_SIZE);
    if (r.failed || r.left != 0 || ver_min > ver_max || max_payload < MCP9X_MIN_PAYLOAD) {
        respond_status(link, MCP9X_SYS_HELLO, c->hdr.req_id, MCP9X_E_BAD_ARGS);
        close_when_sent(link);
        return;
    }
    if (ver_min > MCP9X_PROTO_VERSION || ver_max < MCP9X_PROTO_VERSION) {
        respond_status(link, MCP9X_SYS_HELLO, c->hdr.req_id, MCP9X_E_UNSUPPORTED);
        close_when_sent(link);
        return;
    }
    if (max_payload > g_cfg.max_payload) {
        max_payload = g_cfg.max_payload;
    }
    mem_copy(c->client_nonce, nonce, MCP9X_NONCE_SIZE);
    nonce_make(c->server_nonce, nonce, MCP9X_NONCE_SIZE);

    buf_init(&out);
    sys_hello_payload(&out, MCP9X_PROTO_VERSION, max_payload, c->server_nonce);
    if (out.failed) {
        buf_free(&out);
        conn_drop(link);
        return;
    }
    c->state = ST_AUTH;
    c->negotiated = max_payload;
    respond(link, MCP9X_SYS_HELLO, c->hdr.req_id, MCP9X_OK, out.data, out.len);
    buf_free(&out);
}

static void do_auth(int link, const u8 *payload, u32 len)
{
    Conn *c = &s_conn[link];
    u8 want[MCP9X_MAC_SIZE];
    u8 proof[MCP9X_MAC_SIZE];
    u32 req_id = c->hdr.req_id;
    int i;

    auth_client_proof(g_cfg.secret, g_cfg.secret_len, c->client_nonce, c->server_nonce, want);
    if (len != MCP9X_MAC_SIZE || !bytes_equal(payload, want, MCP9X_MAC_SIZE)) {
        log_text("auth: wrong proof");
        respond_status(link, MCP9X_SYS_AUTH, req_id, MCP9X_E_AUTH);
        close_when_sent(link);
        return;
    }
    /* This connection becomes the session; an older one ends. */
    for (i = 0; i < TP_MAX_LINKS; i++) {
        if (i != link && s_conn[i].state == ST_OPEN) {
            log_text("session: replaced by a new connection");
            conn_drop(i);
        }
    }
    c->state = ST_OPEN;
    InterlockedExchange((LONG *)&g_session_id, (LONG)c->id);
    c->max_payload = c->negotiated;
    s_counters.sessions++;
    log_text_u("session: open, connection ", c->id);
    auth_server_proof(g_cfg.secret, g_cfg.secret_len, c->client_nonce, c->server_nonce, proof);
    respond(link, MCP9X_SYS_AUTH, req_id, MCP9X_OK, proof, MCP9X_MAC_SIZE);
}

static void count_jobs(void)
{
    Job *job;

    s_counters.pending = 0;
    for (job = s_pending; job; job = job->pend_next) {
        s_counters.pending++;
    }
    s_counters.abandoned = jobs_abandoned_running();
}

/*
 * TRUE for a command that waits while a 16-bit task holds Win16Mutex: all
 * commands of the ui worker and of the exec threads (docs/STALL.md), and
 * of the io worker FS_DRIVES (measured, docs/TESTING.md). The commands of
 * the com worker are treated the same: a call to a local server made
 * during a stall returned when the stall ended (docs/TESTING.md, M5).
 */
static int waits_for_win16mutex(int worker, u16 cmd)
{
    return worker != WORKER_IO || cmd == MCP9X_FS_DRIVES;
}

/*
 * The status with which this thread answers a job that has not finished:
 * at its deadline, or for a SYS_CANCEL (cancel). state is what
 * jobs_abandon() returned for it, JOB_WAITING or JOB_RUNNING.
 *
 * A job of the com worker that runs gets MCP9X_E_TIMEOUT in both cases
 * and during a stall too: the call goes on, and the com thread keeps its
 * response as the late result. One that waits is never run, and gets a
 * status that says so.
 */
static u16 abandon_status(const Job *job, int state, int cancel)
{
    if (job->worker == WORKER_COM && state == JOB_RUNNING) {
        return MCP9X_E_TIMEOUT;
    }
    if (cancel) {
        return MCP9X_E_CANCELLED;
    }
    if (s_stalled && waits_for_win16mutex(job->worker, job->cmd)) {
        return MCP9X_E_UI_STALLED;
    }
    return (u16)(job->worker == WORKER_COM ? MCP9X_E_BUSY : MCP9X_E_TIMEOUT);
}

static void do_cancel(int link, const u8 *payload, u32 len)
{
    Conn *c = &s_conn[link];
    u32 req_id = c->hdr.req_id;
    u32 conn_id = c->id;
    u8 found[4];
    Job **pp = &s_pending;
    u32 target;

    if (len != 4) {
        respond_status(link, MCP9X_SYS_CANCEL, req_id, MCP9X_E_BAD_ARGS);
        return;
    }
    target = get_u32(payload);
    put_u32(found, 0);
    while (*pp) {
        Job *job = *pp;

        if (job->conn_id == conn_id && job->req_id == target) {
            int state = jobs_abandon(job);

            *pp = job->pend_next;
            /* A job that has finished cannot be cancelled any more: its
               response is the answer (docs/PROTOCOL.md, SYS_CANCEL). */
            if (state == JOB_FINISHED) {
                respond_job(job);
            } else {
                respond_status(link, job->cmd, target, abandon_status(job, state, 1));
            }
            job_release(job);       /* the reference of the pending list */
            put_u32(found, 1);
            break;
        }
        pp = &job->pend_next;
    }
    respond(link, MCP9X_SYS_CANCEL, req_id, MCP9X_OK, found, 4);
}

/* Hands a command to its worker, or answers why that is not possible. */
static void route(int link, const Route *rt)
{
    Conn *c = &s_conn[link];
    u32 timeout = c->hdr.timeout_ms ? c->hdr.timeout_ms : MCP9X_DEFAULT_TIMEOUT_MS;
    Job *job;

    if (timeout > MCP9X_MAX_TIMEOUT_MS) {
        timeout = MCP9X_MAX_TIMEOUT_MS;
    }
    /* Without the com thread this run of the daemon has no COM commands
       (com_start()). */
    if (rt->worker == WORKER_COM && !(g_sys.caps & MCP9X_CAP_COM)) {
        respond_status(link, c->hdr.cmd_id, c->hdr.req_id, MCP9X_E_UNSUPPORTED);
        return;
    }
    /* During a stall such a job would wait for Win16Mutex. It is refused
       at once, so that nothing starts late, after its request was
       answered, and so that the io worker stays free. */
    if (s_stalled && waits_for_win16mutex(rt->worker, rt->cmd)) {
        respond_status(link, c->hdr.cmd_id, c->hdr.req_id, MCP9X_E_UI_STALLED);
        return;
    }
    /* A session that ended in this pass of conn_read() has its jobs
       abandoned first: a call of that session which still runs refuses
       the request (jobs_refuses()), also when the request arrived
       together with the login that ended the session. This function is
       not called from a walk of the pending list. */
    if (s_orphans) {
        reap_orphans();
    }
    if (jobs_refuses(rt->worker)) {
        respond_status(link, c->hdr.cmd_id, c->hdr.req_id, MCP9X_E_BUSY);
        return;
    }
    job = job_new(c->id, c->hdr.req_id, c->hdr.cmd_id, rt->worker, rt->fn, c->payload,
                  c->hdr.payload_len, GetTickCount() + timeout);
    if (!job) {
        /* No memory for the job: the request is not run. A COM request
           that was not run is answered with MCP9X_E_BUSY; every other
           status but MCP9X_E_UI_STALLED tells its client that the call
           was made (docs/PROTOCOL.md, "Deadlines and the late result"). */
        respond_status(link, c->hdr.cmd_id, c->hdr.req_id,
                       (u16)(rt->worker == WORKER_COM ? MCP9X_E_BUSY : MCP9X_E_TOO_LARGE));
        return;
    }
    c->payload = NULL;              /* the job owns it now */
    job->pend_next = s_pending;
    s_pending = job;
    jobs_submit(job);
}

static void dispatch(int link)
{
    Conn *c = &s_conn[link];
    u16 cmd = c->hdr.cmd_id;
    u32 req_id = c->hdr.req_id;
    const u8 *payload = c->payload;
    u32 len = c->hdr.payload_len;
    Buf out;
    int i;

    if (c->state == ST_HELLO) {
        if (cmd != MCP9X_SYS_HELLO) {
            conn_drop(link);
            return;
        }
        do_hello(link, payload, len);
        return;
    }
    if (c->state == ST_AUTH) {
        if (cmd == MCP9X_SYS_AUTH) {
            do_auth(link, payload, len);
        } else {
            respond_status(link, cmd, req_id, MCP9X_E_AUTH);
        }
        return;
    }

    switch (cmd) {
    case MCP9X_SYS_HELLO:
    case MCP9X_SYS_AUTH:
        respond_status(link, cmd, req_id, MCP9X_E_BAD_ARGS);
        return;
    case MCP9X_SYS_PING:
        respond(link, cmd, req_id, MCP9X_OK, payload, len);
        return;
    case MCP9X_SYS_HEALTH:
        buf_init(&out);
        count_jobs();
        sys_health_payload(&out, &s_counters);
        respond(link, cmd, req_id, (u16)(out.failed ? MCP9X_E_TOO_LARGE : MCP9X_OK),
                out.data, out.failed ? 0 : out.len);
        buf_free(&out);
        return;
    case MCP9X_SYS_SYSINFO:
        respond(link, cmd, req_id, MCP9X_OK, g_sys.sysinfo.data, g_sys.sysinfo.len);
        return;
    case MCP9X_SYS_CANCEL:
        do_cancel(link, payload, len);
        return;
    case MCP9X_SYS_SUBSCRIBE: {
        u8 mask[4];

        if (len != 4) {
            respond_status(link, cmd, req_id, MCP9X_E_BAD_ARGS);
            return;
        }
        c->evmask = get_u32(payload) & MCP9X_EVMASK_UI_STALL;
        put_u32(mask, c->evmask);
        respond(link, cmd, req_id, MCP9X_OK, mask, 4);
        return;
    }
    default:
        break;
    }

    {
        u16 status = MCP9X_OK;

        buf_init(&out);
        if (hw_port_command(cmd, payload, len, &out, &status) ||
            hw_mem_command(cmd, payload, len, &out, &status) ||
            hw_ioseq_command(cmd, payload, len, &out, &status) ||
            hard_reset_command(cmd, payload, len, &out, &status)) {
            respond(link, cmd, req_id, status, out.data, out.len);
            buf_free(&out);
            return;
        }
        buf_free(&out);
    }

#ifdef MCP9X_DEBUG
    {
        u16 status = MCP9X_OK;
        u32 code = 0;

        buf_init(&out);
        if (dbg_net_command(cmd, payload, len, &out, &status, &code)) {
            respond(link, cmd, req_id, status, out.data, out.len);
            buf_free(&out);
            if (cmd == MCP9X_DBG_EXIT && status == MCP9X_OK) {
                s_exit_requested = 1;
                s_exit_code = code;
            }
            return;
        }
        buf_free(&out);
    }
#endif

    for (i = 0; i < g_route_count; i++) {
        if (g_routes[i].cmd == cmd) {
            route(link, &g_routes[i]);
            return;
        }
    }
    respond_status(link, cmd, req_id, MCP9X_E_UNSUPPORTED);
}

/* ---- sockets that failed ------------------------------------------------
 *
 * Measured on Windows 95 retail (docs/TESTING.md): after the machine was
 * in the suspend state of its power management, select() and getsockname()
 * fail with WSAENETDOWN on every socket that was open before, and a
 * connection to the port is refused. The failure does not end. A socket
 * that is made afterwards works. The net thread therefore gives up all its
 * sockets and opens the transport again.
 */

#define WAIT_FAILURES   3       /* failed waits in a row */
#define LISTEN_CHECK_MS 2000
#define REOPEN_MS       2000

static int   s_net_down;        /* the transport is closed */
static int   s_first_open;      /* the worker has not listened yet (net_run) */
static int   s_wait_failures;
static int   s_reopen_error;
static DWORD s_check_tick;
static DWORD s_reopen_tick;

/* 1 for the error of bind() whose cause can go away without an action of
   the daemon: the machine does not have the Bind address yet, as with a
   DHCP lease that comes after
   RunServices has run (PLAN.md section 10, item 25). The lease came minutes
   after the start of Windows in the measurements, so the worker does not
   give up. */
static int comes_later(int err)
{
    return err == WSAEADDRNOTAVAIL;
}

static void net_watch(DWORD now, const TpEvents *ev)
{
    int err = 0;
    int i;

    if (s_net_down) {
        if (now - s_reopen_tick < REOPEN_MS) {
            return;
        }
        s_reopen_tick = now;
        err = tp_open(0);
        if (err == 0) {
            s_net_down = 0;
            s_reopen_error = 0;
            s_check_tick = now;
            if (s_first_open) {
                s_first_open = 0;
                g_shared->listen_error = 0;
                g_shared->listen_state = SH_LISTEN_OPEN;
                log_text_u("net: listening on port ", g_cfg.port);
            } else {
                log_text_u("net: listening again on port ", g_cfg.port);
            }
            return;
        }
        tp_close();
        if (s_first_open && !comes_later(err)) {
            /* Another error than the one the worker waits for, such as a
               port in use: the worker ends, and the supervisor starts the
               next one, which tries a port in use for BIND_RETRY_MS. */
            g_shared->listen_error = (DWORD)err;
            g_shared->listen_state = SH_LISTEN_FAILED;
            log_text_u("net: cannot listen, Winsock error ", (u32)err);
            s_exit_requested = 1;
            s_exit_code = EXIT_BIND;
            return;
        }
        if (err != s_reopen_error) {
            s_reopen_error = err;
            log_text_u(s_first_open ? "net: cannot listen yet, Winsock error "
                                    : "net: cannot listen again yet, Winsock error ",
                       (u32)err);
        }
        return;
    }
    if (!ev->error) {
        s_wait_failures = 0;
    } else if (++s_wait_failures >= WAIT_FAILURES) {
        err = ev->error;
    }
    if (!err && now - s_check_tick >= LISTEN_CHECK_MS) {
        s_check_tick = now;
        err = tp_check();
    }
#ifdef MCP9X_DEBUG
    if (!err && InterlockedExchange((LONG *)&g_dbg_net_down, 0)) {
        err = WSAENETDOWN;
    }
#endif
    if (!err) {
        return;
    }
    log_text_u("net: the sockets failed, Winsock error ", (u32)err);
    for (i = 0; i < TP_MAX_LINKS; i++) {
        conn_drop(i);
    }
    tp_close();
    s_net_down = 1;
    s_wait_failures = 0;
    s_reopen_tick = now - REOPEN_MS;    /* the first attempt on the next pass */
}

/* ---- receiving ----------------------------------------------------- */

static void conn_read(int link)
{
    Conn *c = &s_conn[link];
    int frames = 0;

    if (c->closing) {
        /* Nothing more is accepted from this peer; its close ends the wait. */
        u8 waste[256];

        if (tp_read(link, waste, sizeof(waste)) < 0) {
            conn_drop(link);
        }
        return;
    }
    while (c->state && !c->closing && frames < FRAMES_PER_PASS) {
        int n;

        if (!c->have_header) {
            n = tp_read(link, c->raw + c->raw_got, MCP9X_HEADER_SIZE - c->raw_got);
            if (n < 0) {
                conn_drop(link);
                return;
            }
            if (n == 0) {
                return;
            }
            c->raw_got += (u32)n;
            if (c->raw_got < MCP9X_HEADER_SIZE) {
                continue;
            }
            frame_decode(c->raw, &c->hdr);
            if (frame_check_request(&c->hdr, c->max_payload) != FRAME_OK) {
                log_text("frame: rejected, connection closed");
                conn_drop(link);
                return;
            }
            c->have_header = 1;
            c->payload_got = 0;
            c->payload = NULL;
            if (c->hdr.payload_len) {
                c->payload = (u8 *)mem_alloc(c->hdr.payload_len);
                if (!c->payload) {
                    conn_drop(link);
                    return;
                }
            }
        }
        if (c->payload_got < c->hdr.payload_len) {
            n = tp_read(link, c->payload + c->payload_got, c->hdr.payload_len - c->payload_got);
            if (n < 0) {
                conn_drop(link);
                return;
            }
            if (n == 0) {
                return;
            }
            c->payload_got += (u32)n;
            if (c->payload_got < c->hdr.payload_len) {
                continue;
            }
        }
        dispatch(link);
        frames++;
        if (c->state) {
            mem_free(c->payload);
            c->payload = NULL;
            c->have_header = 0;
            c->raw_got = 0;
        }
    }
}

/* ---- jobs coming back and deadlines -------------------------------- */

static void unlink_pending(Job *job)
{
    Job **pp = &s_pending;

    while (*pp) {
        if (*pp == job) {
            *pp = job->pend_next;
            return;
        }
        pp = &(*pp)->pend_next;
    }
}

static void collect_done(void)
{
    Job *job;

    while ((job = jobs_take_done()) != NULL) {
        /* An abandoned job left the pending list when it was abandoned,
           and it has its answer, or its session is gone. */
        if (!job->abandoned) {
            unlink_pending(job);
            respond_job(job);
            job_release(job);       /* the reference of the pending list */
        }
        job_release(job);           /* the reference of the done queue */
    }
}

static void check_deadlines(DWORD now)
{
    Job **pp = &s_pending;
    int i;

    while (*pp) {
        Job *job = *pp;

        if ((LONG)(now - job->deadline) >= 0) {
            int state = jobs_abandon(job);

            *pp = job->pend_next;
            /* A worker that returned since collect_done() of this pass
               has made the answer: the request does not time out. */
            if (state == JOB_FINISHED) {
                respond_job(job);
            } else {
                int link = link_of(job->conn_id);

                if (link >= 0) {
                    respond_status(link, job->cmd, job->req_id, abandon_status(job, state, 0));
                }
            }
            job_release(job);       /* the reference of the pending list */
        } else {
            pp = &job->pend_next;
        }
    }
    for (i = 0; i < TP_MAX_LINKS; i++) {
        /* Signed: `now` is the tick count that this pass read before
           its accepts, and conn_accept() reads the count again. For a
           connection accepted in this pass the difference can be below
           zero, which as an unsigned value is above the limit. */
        if ((s_conn[i].state == ST_HELLO || s_conn[i].state == ST_AUTH) &&
            (LONG)(now - s_conn[i].accepted) > (LONG)HANDSHAKE_MS) {
            conn_drop(i);
        }
        if (s_conn[i].state && s_conn[i].close_armed &&
            (LONG)(now - s_conn[i].close_at) >= 0) {
            conn_drop(i);
        }
    }
}

static void check_stall(void)
{
    u32 age = pulse_age();
    int stalled = age > UI_STALL_MS;
    int link;

    if (stalled == s_stalled) {
        return;
    }
    s_stalled = stalled;
    log_text_u(stalled ? "ui: stalled, stamp age " : "ui: running again, stamp age ", age);
    link = session_link();
    if (link >= 0 && (s_conn[link].evmask & MCP9X_EVMASK_UI_STALL)) {
        u8 payload[8];

        put_u32(payload, (u32)stalled);
        put_u32(payload + 4, age);
        conn_frame(link, MCP9X_KIND_EVENT, MCP9X_EVT_UI_STALL, 0, MCP9X_OK, 0, payload, 8);
        conn_flush(link);
    }
}

/* ---- the loop ------------------------------------------------------ */

int net_run(void)
{
    int err;

    s_stop = OpenEventA(SYNCHRONIZE, FALSE, NAME_STOP);
    if (!s_stop) {
        /* No supervisor (a worker started by hand): own stop event. */
        s_stop = CreateEventA(NULL, TRUE, FALSE, NAME_STOP);
    }
    /* The result goes into the shared memory for /install (instwait.h).
       A first try without a wait shows whether the port is in use. That
       is not yet an error: the port of a worker that has just ended is
       in use for a moment too. */
    err = tp_open(0);
    if ((u32)err == INST_WSAEADDRINUSE) {
        tp_close();
        g_shared->listen_error = (DWORD)err;
        g_shared->listen_state = SH_LISTEN_BUSY;
        err = tp_open(BIND_RETRY_MS);
    }
    if (comes_later(err)) {
        /* The worker stays and tries again each REOPEN_MS (net_watch),
           without a line in the log for each attempt. /install gets this
           first result and does not wait for the address. */
        tp_close();
        g_shared->listen_error = (DWORD)err;
        g_shared->listen_state = SH_LISTEN_LATER;
        log_text_u("net: cannot listen yet, Winsock error ", (u32)err);
        s_net_down = 1;
        s_first_open = 1;
        s_reopen_error = err;
        s_reopen_tick = GetTickCount();
    } else if (err != 0) {
        g_shared->listen_error = (DWORD)err;
        g_shared->listen_state = SH_LISTEN_FAILED;
        log_text_u("net: cannot listen, Winsock error ", (u32)err);
        return EXIT_BIND;
    } else {
        g_shared->listen_error = 0;
        g_shared->listen_state = SH_LISTEN_OPEN;
        log_text_u("net: listening on port ", g_cfg.port);
    }

    for (;;) {
        TpEvents ev;
        u32 want_write = 0;
        DWORD now;
        int i;

        for (i = 0; i < TP_MAX_LINKS; i++) {
            if (s_conn[i].state && s_conn[i].out_head) {
                want_write |= 1UL << i;
            }
        }
        if (s_net_down) {
            mem_zero(&ev, sizeof(ev));
            Sleep(POLL_MS);
        } else {
            tp_poll(POLL_MS, want_write, &ev);
        }
        InterlockedIncrement((LONG *)&g_shared->net_counter);
        now = GetTickCount();
        net_watch(now, &ev);

        if (s_stop && WaitForSingleObject(s_stop, 0) == WAIT_OBJECT_0) {
            log_text("net: stop requested");
            break;
        }
        check_stall();
        collect_done();
        for (i = 0; i < TP_MAX_LINKS; i++) {
            if (ev.accepted & (1UL << i)) {
                conn_accept(i);
            }
            if ((ev.writable & (1UL << i)) && s_conn[i].state) {
                conn_flush(i);
            }
            if ((ev.readable & (1UL << i)) && s_conn[i].state) {
                conn_read(i);
            }
            if (s_orphans) {
                reap_orphans();
            }
        }
        check_deadlines(now);
        if (s_orphans) {
            reap_orphans();
        }
        if (s_exit_requested) {
            Sleep(100);             /* let the response leave */
            tp_close();
            return (int)s_exit_code;
        }
    }
    tp_close();
    return EXIT_STOPPED;
}
