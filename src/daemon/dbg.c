/*
 * dbg.c - worker commands of debug builds (-DMCP9X_DEBUG), used by the
 * tests of the job queues. A release build has none of them.
 */
#include "mcp9x.h"

#ifdef MCP9X_DEBUG

static void echo(Job *job, int user_call)
{
    Reader r;
    u32 delay;

    rd_init(&r, job->in, job->in_len);
    delay = rd_u32(&r);
    if (r.failed) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (user_call) {
        FindWindowA("Shell_TrayWnd", NULL);
    }
    if (delay) {
        Sleep(delay);
    }
    buf_bytes(&job->out, r.p, r.left);
}

void dbg_ui_echo(Job *job)
{
    echo(job, 1);
}

void dbg_io_echo(Job *job)
{
    echo(job, 0);
}

#endif /* MCP9X_DEBUG */
