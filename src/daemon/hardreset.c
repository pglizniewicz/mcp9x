/*
 * hardreset.c - the mode MCP9X_RESET_HARD of SYS_RESET: the driver resets
 * the machine without a shutdown of Windows (PLAN.md 4.2.3).
 *
 * The mode has to work while a 16-bit program holds Win16Mutex, and after
 * a reset of the other modes that has not returned. The net thread
 * therefore accepts the request itself, and the thread of this file calls
 * the driver: the flush of the volumes can take minutes, and the net
 * thread must not wait for it. The thread starts with the other threads,
 * because CreateThread does not return while Win16Mutex is held, and it
 * has an event and a busy flag of its own. This file is a module of the
 * net thread: it may call only the functions of tools/net-allowed.txt.
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"

#define DELAY_MS  500       /* the net thread sends the response first */

static volatile LONG s_busy;    /* a request was accepted and has not ended */
static HANDLE        s_event;   /* auto-reset: a request was accepted */

#ifdef MCP9X_DEBUG
volatile LONG g_dbg_reset_hold;
#endif

int hard_reset_init(void)
{
    s_event = CreateEventA(NULL, FALSE, FALSE, NULL);
    return s_event ? 0 : -1;
}

int hard_reset_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status)
{
    if (cmd != MCP9X_SYS_RESET || len < 4 || get_u32(payload) != MCP9X_RESET_HARD) {
        return 0;
    }
    if (len != 5) {
        *status = MCP9X_E_BAD_ARGS;
    } else if (!(g_cfg.write_classes & MCP9X_W_GENERAL)) {
        *status = MCP9X_E_DENIED;
    } else if (!(g_sys.caps & MCP9X_CAP_HARD_RESET)) {
        *status = MCP9X_E_UNSUPPORTED;
    } else if (InterlockedExchange((LONG *)&s_busy, 1)) {
        *status = MCP9X_E_BUSY;
    } else if (!SetEvent(s_event)) {
        DWORD err = GetLastError();

        InterlockedExchange((LONG *)&s_busy, 0);
        buf_u32(out, err);
        *status = MCP9X_E_WIN32;
    }
    return 1;
}

/*
 * The thread makes two calls of the driver. The first sets the time-out of
 * the driver, which resets the machine when the thread does not reach the
 * second call: the log is written and closed in between, and the calls of
 * Windows that write and close the file could wait. Without that time-out
 * the thread leaves the log as it is. The second call writes the data of
 * the volumes to the disks and resets the machine. It returns only when
 * the machine was not reset.
 */
unsigned __stdcall hard_reset_thread(void *arg)
{
    Mcp9xVxdIn in;
    DWORD err;

    (void)arg;
    for (;;) {
        if (WaitForSingleObject(s_event, INFINITE) != WAIT_OBJECT_0) {
            Sleep(1000);
            continue;
        }
        Sleep(DELAY_MS);
        err = driver_call(g_driver, MCP9X_IOCTL_RESET_ARM, &in, sizeof(in), sizeof(in), NULL, 0);
        if (err) {
            /* This thread does not write the line to the file: the line
               stays in the ring of the log until the io worker writes it. */
            log_text_u("reset: the driver set no time-out, error ", err);
        } else {
            log_text("reset: the driver resets the machine");
            log_close();
#ifdef MCP9X_DEBUG
            /* The sleep takes the place of a log call that waits. */
            Sleep((DWORD)InterlockedExchange((LONG *)&g_dbg_reset_hold, 0));
#endif
        }
        err = driver_call(g_driver, MCP9X_IOCTL_RESET, &in, sizeof(in), sizeof(in), NULL, 0);
        log_reopen();
        log_text_u("reset: the machine was not reset, error ", err);
        InterlockedExchange((LONG *)&s_busy, 0);
    }
}
