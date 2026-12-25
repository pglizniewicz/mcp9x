/*
 * hw_ioseq.c - a list of port reads and writes that the driver runs in
 * Ring 0 with the interrupts off (docs/PROTOCOL.md, HW_IO_SEQ).
 *
 * The net thread answers this command.
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"

/* One step of the request: u8 op, u8 width, u16 port, u32 value. */
#define STEP_SIZE  8

typedef struct {
    Mcp9xVxdIo head;
    Mcp9xVxdStep steps[MCP9X_IO_STEPS_MAX];
} IoCall;

int hw_ioseq_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status)
{
    IoCall in;
    u32 values[MCP9X_IO_STEPS_MAX];
    u32 count, i, size;
    int writes = 0;
    DWORD err;

    if (cmd != MCP9X_HW_IO_SEQ) {
        return 0;
    }
    if (!(g_sys.caps & MCP9X_CAP_HW_IO_SEQ)) {
        *status = MCP9X_E_UNSUPPORTED;
        return 1;
    }
    *status = MCP9X_E_BAD_ARGS;
    count = len ? payload[0] : 0;
    if (count == 0 || count > MCP9X_IO_STEPS_MAX || len != 1 + count * STEP_SIZE) {
        return 1;
    }
    for (i = 0; i < count; i++) {
        const u8 *from = payload + 1 + i * STEP_SIZE;
        Mcp9xVxdStep *s = &in.steps[i];

        s->op = from[0];
        s->width = from[1];
        s->port = get_u16(from + 2);
        s->value = get_u32(from + 4);
        if ((s->op != MCP9X_IO_IN && s->op != MCP9X_IO_OUT) ||
            (s->width != 1 && s->width != 2 && s->width != 4) ||
            s->port > 0x10000UL - s->width) {
            return 1;
        }
        writes |= s->op == MCP9X_IO_OUT;
    }
    if (writes && !(g_cfg.write_classes & MCP9X_W_PORT)) {
        *status = MCP9X_E_DENIED;
        return 1;
    }
    in.head.count = count;
    size = sizeof(in.head) + count * sizeof(in.steps[0]);
    err = driver_call(g_driver, MCP9X_IOCTL_IO_SEQ, &in, sizeof(in.head), size, values,
                      count * sizeof(u32));
    if (err) {
        buf_u32(out, err);
        *status = MCP9X_E_VXD;
        return 1;
    }
    *status = MCP9X_OK;
    for (i = 0; i < count; i++) {
        buf_u32(out, values[i]);
    }
    return 1;
}
