/*
 * mcp9x.h - internal declarations of MCP9X.EXE.
 *
 * Thread model (PLAN.md 4.1.1): the net thread runs net_run() and may
 * call only KERNEL32 and WSOCK32 functions that return while Win16Mutex
 * is held (docs/STALL.md). The objects it is made of are listed as
 * NET_OBJS in the Makefile, and tools/check_netthread.py checks what
 * they reference. Every thread is created before net_run() starts.
 */
#ifndef MCP9X_H
#define MCP9X_H

#include <windows.h>
#include <winsock.h>

#include "buf.h"
#include "frame.h"
#include "types.h"

/* Exit codes of the worker process. */
#define EXIT_STOPPED 0      /* asked to stop */
#define EXIT_CONFIG  78     /* MCP9X.INI missing or unusable: no restart */
#define EXIT_BIND    79     /* the port could not be bound */
#define EXIT_HUNG    80     /* ended by the supervisor: net thread stuck */
#define EXIT_FAULT   81     /* unhandled exception */
#define EXIT_INIT    82     /* a thread or a kernel object could not be made */

/* Names of the kernel objects that the processes share. */
#define NAME_RUNNING "MCP9X.Running"    /* mutex held by the supervisor */
#define NAME_STOP    "MCP9X.Stop"       /* manual-reset event: stop */
#define NAME_SHARED  "MCP9X.Shared"     /* file mapping, struct Shared */

#define UI_STALL_MS      1000   /* pulse stamp older than this: ui stalled */
#define PULSE_MS         250    /* period of the pulse thread */
#define HANDSHAKE_MS     10000  /* accept to SYS_AUTH */
#define PREAUTH_PAYLOAD  64     /* frame cap before SYS_AUTH succeeds */
#define EXEC_THREADS     4

/* ---- config.c ---------------------------------------------------- */

typedef struct {
    u16  port;
    u8   bind_addr[4];          /* 0.0.0.0 = every interface */
    u8   bridge_addr[4];        /* 0.0.0.0 = any peer */
    u8   secret[128];
    u32  secret_len;
    u32  max_payload;
    u32  max_response;
    u32  write_classes;         /* MCP9X_W_* */
    u32  log;
    u32  hang_seconds;          /* supervisor: net counter stale for this long */
    u32  max_restarts;          /* supervisor: restarts one after another */
    u32  driver;                /* use the driver MCP9X.VXD */
} Config;

extern Config g_cfg;
extern char   g_exe_path[MAX_PATH];
extern char   g_exe_dir[MAX_PATH];     /* with the trailing backslash */

/* Reads MCP9X.INI next to the executable. Returns 0, or the number of a
   message for the operator (config_error_text). Not for the net thread. */
int config_load(void);
const char *config_error_text(int code);

/* ---- shared with the supervisor ---------------------------------- */

#include "instwait.h"

#define SHARED_MAGIC 0x53583943UL

/* How long a worker tries, at its start, to bind a port that is in use
   (net_run). */
#define BIND_RETRY_MS 30000UL

typedef struct {
    DWORD         magic;
    volatile LONG net_counter;  /* stamped by the net thread on every pass */
    DWORD         worker_pid;
    DWORD         restarts;     /* workers started after the first one */
    DWORD         last_exit;    /* exit code of the previous worker */
    /* The result of the worker's start for /install (instwait.h). The net
       thread writes the error before the state. The supervisor clears
       both before it starts a worker, and /install clears them in a block
       that is left from a daemon that it stopped. */
    DWORD         listen_state; /* SH_LISTEN_* */
    DWORD         listen_error; /* Winsock error of the last try */
} Shared;

extern Shared *g_shared;

/* ---- sysinfo.c ---------------------------------------------------- */

typedef struct {
    u32   platform;
    u32   os_major;
    u32   os_minor;
    u32   os_build;
    u32   ansi_cp;
    u32   oem_cp;
    u32   caps;
    DWORD start_tick;
    u32   driver_health;        /* the MCP9X_HEALTH_DRIVER_* flag that driver_open() set, or 0 */
    Buf   sysinfo;              /* the SYS_SYSINFO response payload */
    u8    seed[32];             /* state of the nonce generator */
} SysInfo;

extern SysInfo g_sys;

/* Id of the open session, 0 when there is none. Written by the net
   thread; the io thread reads it to release what a session left held. */
extern volatile LONG g_session_id;

/* Fills g_sys. Called once before the threads start. */
void sysinfo_gather(void);
/* Makes a nonce; mix is extra input (the client nonce). Net thread only. */
void nonce_make(u8 out[MCP9X_NONCE_SIZE], const u8 *mix, u32 mix_len);

/* driver.c: with Driver=1 in MCP9X.INI, loads MCP9X.VXD when it is beside
   the program, and sets MCP9X_CAP_VXD_DYNAMIC or MCP9X_CAP_VXD_STATIC in
   g_sys.caps when the daemon can use it. With Driver=1 on Windows 9x and
   no such driver it sets g_sys.driver_health. Called once, after
   sysinfo_gather() and before the threads start. */
void driver_open(void);
/* The open driver, or INVALID_HANDLE_VALUE. driver_open() sets it before
   the other threads exist. */
extern HANDLE g_driver;
/* A call of the driver with a control code of mcp9x_vxd.h. `in` has in_len
   bytes and begins with an input structure of head_size bytes, whose first
   two fields the function fills. Returns 0 when the driver has written
   out_len bytes, else the Win32 error code. */
DWORD driver_call(HANDLE driver, u32 code, void *in, u32 head_size, u32 in_len, void *out,
                  u32 out_len);
/* Deletes the marker of a load that did not end, so that the next worker
   loads the driver again. Needs g_exe_dir. */
void driver_marker_delete(void);

/* ---- log.c -------------------------------------------------------- */

void log_init(void);                        /* startup */
void log_text(const char *text);            /* any thread */
void log_text_u(const char *text, u32 v);   /* text, then v in decimal */
void log_text_x(const char *text, u32 v);   /* text, then v as 8 hex digits */
void log_flush(void);                       /* io thread; a thread that ends
                                               the process */
void log_close(void);                       /* writes the ring and closes the file */
void log_reopen(void);                      /* after log_close() */

/* ---- jobs.c ------------------------------------------------------- */

#define WORKER_UI    0
#define WORKER_IO    1
#define WORKER_EXEC  2
#define WORKER_COM   3
#define WORKER_COUNT 4

typedef struct Job Job;
typedef void (*JobHandler)(Job *job);

struct Job {
    volatile LONG refs;
    u32           conn_id;      /* session that asked */
    u32           req_id;
    u16           cmd;
    int           worker;
    JobHandler    fn;
    DWORD         deadline;     /* tick */
    u8           *in;           /* request payload, owned by the job */
    u32           in_len;
    Buf           out;          /* response payload */
    u16           status;
    /* The three flags change under one lock of jobs.c, so that the worker
       and the net thread agree on who answers the request. */
    volatile LONG started;      /* a worker has begun the handler */
    volatile LONG abandoned;    /* the net thread has answered already */
    volatile LONG finished;     /* the worker has returned */
    Job          *next;         /* worker queue, then done queue */
    Job          *pend_next;    /* pending list of the net thread */
};

/* Creates the queues. Returns 0 on success. */
int  jobs_init(void);
Job *job_new(u32 conn_id, u32 req_id, u16 cmd, int worker, JobHandler fn,
             u8 *in, u32 in_len, DWORD deadline);
void job_release(Job *job);
/* Com thread, before jobs_finish(): one more reference, which lets the
   thread read the job after jobs_finish() and keep it. */
void job_hold(Job *job);
/* Net thread: hands the job to its worker. */
void jobs_submit(Job *job);
/* Net thread: next finished job, or NULL. */
Job *jobs_take_done(void);
/* TRUE while an abandoned job of that worker has not returned. For
   WORKER_EXEC: TRUE while every exec thread is occupied. For WORKER_COM:
   TRUE from the moment a job that runs is abandoned until
   jobs_com_settled(), and from the end of a session until the com thread
   has released the objects of that session; a job that is abandoned
   while it waits does not count. */
int  jobs_worker_busy(int worker);
/* Net thread: TRUE while a request for that worker is refused at once.
   As jobs_worker_busy(), but for WORKER_COM without the time from the
   end of a session until the release of its objects: a request that
   arrives then is queued. */
int  jobs_refuses(int worker);
/* Com thread, after jobs_finish() has returned 1 for a job that
   jobs_start() let run: the response of the job is kept as the late
   result or dropped, and the objects that this took are released. The
   com worker is occupied until then. */
void jobs_com_settled(void);
/* Com thread: whether the session has a late result that no COM_RESULT
   has returned yet. Set before jobs_com_settled(). */
void jobs_com_result(int unread);
/* What jobs_com_result() got last: HEALTH_COM_RESULT. */
int  jobs_com_has_result(void);
/* Worker, inside the handler of the job: TRUE when the net thread has
   answered the request meanwhile (its deadline, a SYS_CANCEL, the end of
   its session). */
int  jobs_answered(Job *job);
/* Net thread: a session has ended. Counts it and wakes the com thread. */
void jobs_session_ended(void);
/* Com thread: the number of sessions that have ended, and the report that
   the objects of the first n of them are released. */
LONG jobs_sessions_ended(void);
void jobs_sessions_released(LONG n);
/* The pulse thread calls this after each USER call that returned. */
void pulse_stamp(void);
/* Number of milliseconds since the last stamp of the pulse thread. */
u32  pulse_age(void);
/* What jobs_abandon() found. */
#define JOB_WAITING  0      /* no worker has begun it, and none will run it */
#define JOB_RUNNING  1      /* a worker is in its handler */
#define JOB_FINISHED 2      /* the worker has returned: the job has its response */
/* Net thread: collect_done() will not answer this job; the caller answers
   it, or its session is gone. Returns JOB_*. After JOB_FINISHED the caller
   may read the status and the payload of the job. */
int  jobs_abandon(Job *job);
/* Abandoned jobs that a worker has not finished yet. */
u32  jobs_abandoned_running(void);

/* Worker side. */
/* The event that is set when the queue of the worker gets a job. */
HANDLE jobs_event(int worker);
Job *jobs_wait(int worker, DWORD timeout_ms);
/* Before the handler. Returns 0 for a job that the net thread has
   abandoned: its handler is not run, and jobs_finish() follows at once. */
int  jobs_start(Job *job);
/* After the handler: the job goes to the net thread, and the worker must
   not touch it any more, unless it holds a reference of its own
   (job_hold()); it must not change the job then. Returns 1 when the job
   was abandoned by then (the net thread does not send its response), and
   0 when the response of the job answers the request, if its session
   still exists. */
int  jobs_finish(Job *job);

/* Helpers for handlers. */
void job_fail(Job *job, u16 status);
void job_fail_win32(Job *job, DWORD error);
/* Returns 1 when the write class is enabled; else fails the job with
   MCP9X_E_DENIED and returns 0. */
int  job_allowed(Job *job, u32 write_class);

/* ---- transport.h is included by net.c only ------------------------ */

/* Wakes the net thread from any thread. */
void net_wake(void);
/* Runs the net thread until the stop event is set. Returns the exit code. */
int  net_run(void);

/* ---- routes.c ----------------------------------------------------- */

typedef struct {
    u16        cmd;
    int        worker;
    JobHandler fn;
} Route;

extern const Route g_routes[];
extern const int   g_route_count;

/* ---- sys.c: commands answered on the net thread ------------------- */

typedef struct {
    u32 pending;
    u32 abandoned;
    u32 sessions;
} NetCounters;

void sys_hello_payload(Buf *out, u8 version, u32 max_payload, const u8 *server_nonce);
void sys_health_payload(Buf *out, const NetCounters *nc);

/* ---- dbg.c -------------------------------------------------------- */

/* ---- handlers of the tool commands (run on a worker) ---------------- */

void fs_list(Job *job);
void fs_stat(Job *job);
void fs_read(Job *job);
void fs_write(Job *job);
void fs_delete(Job *job);
void fs_mkdir(Job *job);
void fs_rmdir(Job *job);
void fs_move(Job *job);
void fs_drives(Job *job);

void reg_enum(Job *job);
void reg_get(Job *job);
void reg_set(Job *job);
void reg_create_key(Job *job);
void reg_delete_value(Job *job);
void reg_delete_key(Job *job);

void proc_list(Job *job);
void proc_kill(Job *job);
void proc_exec(Job *job);
void proc_read_mem(Job *job);
void proc_write_mem(Job *job);

void ui_window_tree(Job *job);
void ui_get_text(Job *job);
void ui_set_text(Job *job);
void ui_messages(Job *job);
void ui_get_menu(Job *job);
void ui_invoke_menu(Job *job);
void ui_window_action(Job *job);
void ui_capture(Job *job);
void ui_input(Job *job);
void ui_type_text(Job *job);
void sys_reset(Job *job);
/* Creates the event of the reset thread. Returns 0 on success. */
int  reset_init(void);

void com_create(Job *job);
void com_get_active(Job *job);
void com_release(Job *job);
void com_invoke(Job *job);
void com_members(Job *job);
void com_result(Job *job);
/* Main thread, before the threads exist: draws the first handle values. */
void com_init(void);
/* Main thread: creates the com thread and waits, for a limited time,
   until it has called CoInitialize. Sets MCP9X_CAP_COM in g_sys.caps when
   that succeeded. Without it the daemon serves without the COM commands. */
void com_start(void);
/* Main thread, when the net thread has ended: lets the com thread release
   its objects and waits for that for a limited time. */
void com_stop(void);

void hw_sector_read(Job *job);
void hw_sector_write(Job *job);
void hw_disk_info(Job *job);
void hw_disk_read(Job *job);
void hw_disk_write(Job *job);
void hw_vol_lock(Job *job);
void hw_vol_unlock(Job *job);
void hw_disk_lock(Job *job);
void hw_disk_unlock(Job *job);
/* 1 when this session holds the lock of the disk that HW_DISK_LOCK takes. */
int  hw_disk_locked(u8 disk, u32 conn_id);
int  hw_disk_usable(Job *job, u8 disk);
/* io thread, between jobs: releases the volume locks and the disk locks of
   a session that has ended. */
void hw_vol_idle(void);
/* Net thread: answers HW_PORT_READ and HW_PORT_WRITE. Returns 0 when cmd
   is another command. */
int  hw_port_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status);
/* The same for HW_PHYS_READ, HW_PHYS_WRITE and HW_KERN_READ. */
int  hw_mem_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status);
/* The same for HW_IO_SEQ. */
int  hw_ioseq_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status);
/* The same for SYS_RESET with the mode MCP9X_RESET_HARD (hardreset.c). */
int  hard_reset_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status);
/* Creates the event of the hard-reset thread. Returns 0 on success. */
int  hard_reset_init(void);

#ifdef MCP9X_DEBUG
/* Milliseconds that the pulse thread sleeps before its next USER call;
   set by DBG_PULSE_HOLD, taken (and zeroed) by the pulse thread. */
extern volatile LONG g_dbg_pulse_hold;
/* Set by DBG_NET_DOWN, taken by the net thread: it treats its sockets as
   failed. */
extern volatile LONG g_dbg_net_down;
/* Set by DBG_JOB_NOMEM, taken by the next job_new(), which returns NULL. */
extern volatile LONG g_dbg_job_nomem;
/* Milliseconds that the hard-reset thread sleeps between its two calls of
   the driver; set by DBG_RESET_HOLD, taken (and zeroed) by that thread. */
extern volatile LONG g_dbg_reset_hold;
/* Net thread. Returns 1 when cmd was a debug command it handled. */
int  dbg_net_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status,
                     u32 *exit_code);
void dbg_ui_echo(Job *job);
void dbg_io_echo(Job *job);
#endif

/* ---- threads ------------------------------------------------------ */

/* Creates every worker thread. Returns 0 on success. */
int threads_start(void);
unsigned __stdcall pulse_thread(void *arg);
unsigned __stdcall ui_thread(void *arg);
unsigned __stdcall io_thread(void *arg);
unsigned __stdcall exec_thread(void *arg);
unsigned __stdcall com_thread(void *arg);
/* ui.c: calls ExitWindowsEx when sys_reset() asks for it. */
unsigned __stdcall reset_thread(void *arg);
/* hardreset.c: calls the driver when hard_reset_command() asks for it. */
unsigned __stdcall hard_reset_thread(void *arg);

/* ---- processes ---------------------------------------------------- */

int worker_main(void);
int super_main(void);
int cmd_install(int quiet);
int cmd_uninstall(int quiet);
int cmd_stop(void);
void register_service(void);

/* String helpers without the C runtime and without USER32. */
u32   str_len(const char *s);
char *str_put(char *dst, const char *src);      /* returns the end */
char *str_put_u(char *dst, u32 v);              /* decimal, returns the end */
void  mem_copy(void *dst, const void *src, u32 n);
void  mem_zero(void *dst, u32 n);

#endif
