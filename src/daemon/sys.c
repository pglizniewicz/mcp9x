/*
 * sys.c - payloads of the SYS commands that the net thread answers.
 */
#include "mcp9x.h"

void sys_hello_payload(Buf *out, u8 version, u32 max_payload, const u8 *server_nonce)
{
    buf_u8(out, version);
    buf_u8(out, (u8)g_sys.platform);
    buf_u8(out, (u8)g_sys.os_major);
    buf_u8(out, (u8)g_sys.os_minor);
    buf_u16(out, (u16)g_sys.os_build);
    buf_u16(out, (u16)g_sys.ansi_cp);
    buf_u16(out, (u16)g_sys.oem_cp);
    buf_u16(out, MCP9X_DAEMON_VERSION);
    buf_u32(out, max_payload);
    buf_u32(out, g_cfg.max_response);
    buf_u32(out, g_sys.caps);
    buf_u32(out, g_cfg.write_classes);
    buf_u32(out, 0);
    buf_bytes(out, server_nonce, MCP9X_NONCE_SIZE);
}

void sys_health_payload(Buf *out, const NetCounters *nc)
{
    DWORD now = GetTickCount();
    u32 age = pulse_age();
    u32 flags = 0;

    if (age > UI_STALL_MS) {
        flags |= MCP9X_HEALTH_UI_STALLED;
    }
    if (jobs_worker_busy(WORKER_UI)) {
        flags |= MCP9X_HEALTH_UI_BUSY;
    }
    if (jobs_worker_busy(WORKER_IO)) {
        flags |= MCP9X_HEALTH_IO_BUSY;
    }
    if (jobs_worker_busy(WORKER_EXEC)) {
        flags |= MCP9X_HEALTH_EXEC_FULL;
    }
    if (jobs_worker_busy(WORKER_COM)) {
        flags |= MCP9X_HEALTH_COM_BUSY;
    }
    buf_u32(out, now - g_sys.start_tick);
    buf_u32(out, age > UI_STALL_MS ? age : 0);
    buf_u32(out, nc->pending);
    buf_u32(out, nc->abandoned);
    buf_u32(out, g_shared->restarts);
    buf_u32(out, flags);
    buf_u32(out, nc->sessions);
    buf_u32(out, now);
    buf_u32(out, g_shared->last_exit);
}
