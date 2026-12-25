/*
 * dbg_net.c - net-thread commands of debug builds (-DMCP9X_DEBUG), used by
 * the tests of the supervisor. A release build has none of them.
 */
#include "mcp9x.h"

#ifdef MCP9X_DEBUG

#define DBG_HOLD_MAX_MS 1000

int dbg_net_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status,
                    u32 *exit_code)
{
    switch (cmd) {
    case MCP9X_DBG_CRASH: {
        volatile int *nowhere = NULL;

        /* The fault is the purpose of the command. */
        /* cppcheck-suppress nullPointer */
        *nowhere = 1;
        return 1;
    }
    case MCP9X_DBG_HANG_NET:
        for (;;) {
            Sleep(1000);
        }
    case MCP9X_DBG_EXIT:
        if (len != 4) {
            *status = MCP9X_E_BAD_ARGS;
        } else {
            *exit_code = get_u32(payload);
        }
        return 1;
    case MCP9X_DBG_PULSE_HOLD:
        if (len != 4) {
            *status = MCP9X_E_BAD_ARGS;
        } else {
            InterlockedExchange((LONG *)&g_dbg_pulse_hold, (LONG)get_u32(payload));
        }
        return 1;
    case MCP9X_DBG_NET_DOWN:
        InterlockedExchange((LONG *)&g_dbg_net_down, 1);
        return 1;
    case MCP9X_DBG_RESET_HOLD:
        if (len != 4) {
            *status = MCP9X_E_BAD_ARGS;
        } else {
            InterlockedExchange((LONG *)&g_dbg_reset_hold, (LONG)get_u32(payload));
        }
        return 1;
    case MCP9X_DBG_NET_HOLD: {
        u32 ms;

        /* The limit keeps the hold below the smallest HangSeconds, 2 s
           (config.c): the supervisor ends a worker whose net thread has
           not begun a pass for that long. */
        if (len != 4 || (ms = get_u32(payload)) > DBG_HOLD_MAX_MS) {
            *status = MCP9X_E_BAD_ARGS;
            return 1;
        }
        Sleep(ms);
        /* The counter of the passes of the net loop: two commands with
           the same number ran in one pass, between one collect_done()
           and the check_deadlines() after it. */
        buf_u32(out, (u32)g_shared->net_counter);
        return 1;
    }
    case MCP9X_DBG_JOB_NOMEM:
        InterlockedExchange((LONG *)&g_dbg_job_nomem, 1);
        return 1;
    case MCP9X_DBG_BIG: {
        u32 n, i = 0;

        if (len != 4) {
            *status = MCP9X_E_BAD_ARGS;
            return 1;
        }
        /* One byte more than the ceiling is allowed: the test of
           MCP9X_E_TOO_LARGE asks for it. */
        n = get_u32(payload);
        if (n > g_cfg.max_response + 1) {
            *status = MCP9X_E_BAD_ARGS;
            return 1;
        }
        while (i < n) {
            u32 part = n - i > 1000 ? 1000 : n - i;
            u8 *p = buf_extend(out, part);
            u32 k;

            if (!p) {
                break;
            }
            for (k = 0; k < part; k++) {
                p[k] = (u8)((i + k) % 251);
            }
            i += part;
        }
        if (out->failed) {
            out->len = 0;
            *status = MCP9X_E_TOO_LARGE;
        }
        return 1;
    }
    default:
        return 0;
    }
}

#endif /* MCP9X_DEBUG */
