/*
 * hw_port.c - port I/O from Ring 3 (docs/PROTOCOL.md, HW_PORT_*).
 *
 * Windows 9x lets a Win32 program execute IN and OUT. The commands are
 * answered by the net thread: the instructions wait for nothing. On the
 * NT family the instructions fault, so the commands are refused there.
 */
#include "mcp9x.h"

u32 port_in8(u32 port);
u32 port_in16(u32 port);
u32 port_in32(u32 port);
void port_out8(u32 port, u32 value);
void port_out16(u32 port, u32 value);
void port_out32(u32 port, u32 value);

#pragma aux port_in8 = "xor eax,eax" "in al,dx" parm [edx] value [eax] modify exact [eax];
#pragma aux port_in16 = "xor eax,eax" "in ax,dx" parm [edx] value [eax] modify exact [eax];
#pragma aux port_in32 = "in eax,dx" parm [edx] value [eax] modify exact [eax];
#pragma aux port_out8 = "out dx,al" parm [edx] [eax] modify exact [];
#pragma aux port_out16 = "out dx,ax" parm [edx] [eax] modify exact [];
#pragma aux port_out32 = "out dx,eax" parm [edx] [eax] modify exact [];

int hw_port_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status)
{
    u32 port, value = 0;
    u8 width;

    if (cmd != MCP9X_HW_PORT_READ && cmd != MCP9X_HW_PORT_WRITE) {
        return 0;
    }
    if (!(g_sys.caps & MCP9X_CAP_WIN9X)) {
        *status = MCP9X_E_UNSUPPORTED;
        return 1;
    }
    if (len != (u32)(cmd == MCP9X_HW_PORT_READ ? 3 : 7)) {
        *status = MCP9X_E_BAD_ARGS;
        return 1;
    }
    port = get_u16(payload);
    width = payload[2];
    if (width != 1 && width != 2 && width != 4) {
        *status = MCP9X_E_BAD_ARGS;
        return 1;
    }
    if (cmd == MCP9X_HW_PORT_READ) {
        value = width == 1 ? port_in8(port) : width == 2 ? port_in16(port) : port_in32(port);
        buf_u32(out, value);
        return 1;
    }
    if (!(g_cfg.write_classes & MCP9X_W_PORT)) {
        *status = MCP9X_E_DENIED;
        return 1;
    }
    value = get_u32(payload + 3);
    if (width == 1) {
        port_out8(port, value);
    } else if (width == 2) {
        port_out16(port, value);
    } else {
        port_out32(port, value);
    }
    return 1;
}
