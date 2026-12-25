/*
 * hw_mem.c - physical memory and the memory of the system, through the
 * driver (docs/PROTOCOL.md, HW_PHYS_*, HW_KERN_READ).
 *
 * The net thread answers these commands. The driver copies at most
 * MCP9X_MEM_MAX bytes in one call.
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"

/* Appends a blob with len bytes that the driver reads. */
static void read_range(u32 code, u32 addr, u32 len, u32 flags, Buf *out, u16 *status)
{
    Mcp9xVxdMem in;
    u8 *data;
    DWORD err;

    in.addr = addr;
    in.len = len;
    in.flags = flags;
    buf_u32(out, len);
    data = buf_extend(out, len);
    if (!data) {
        out->len = 0;
        *status = MCP9X_E_BUSY;
        return;
    }
    err = driver_call(g_driver, code, &in, sizeof(in), sizeof(in), data, len);
    if (err) {
        out->len = 0;
        buf_u32(out, err);
        *status = MCP9X_E_VXD;
    }
}

static void write_range(u32 addr, const u8 *data, u32 len, Buf *out, u16 *status)
{
    Mcp9xVxdMem head;
    Buf in;
    DWORD err;

    mem_zero(&head, sizeof(head));
    head.addr = addr;
    head.len = len;
    buf_init(&in);
    buf_bytes(&in, &head, sizeof(head));
    buf_bytes(&in, data, len);
    if (in.failed) {
        *status = MCP9X_E_BUSY;
    } else {
        err = driver_call(g_driver, MCP9X_IOCTL_PHYS_WRITE, in.data, sizeof(head), in.len, NULL,
                          0);
        if (err) {
            buf_u32(out, err);
            *status = MCP9X_E_VXD;
        }
    }
    buf_free(&in);
}

/* 1 when len is 1 to MCP9X_MEM_MAX and no byte is after FFFFFFFFh. */
static int good_range(u32 addr, u32 len)
{
    return len != 0 && len <= MCP9X_MEM_MAX && len - 1 <= 0xFFFFFFFFUL - addr;
}

int hw_mem_command(u16 cmd, const u8 *payload, u32 len, Buf *out, u16 *status)
{
    u32 addr, n, flags;

    if (cmd != MCP9X_HW_PHYS_READ && cmd != MCP9X_HW_PHYS_WRITE && cmd != MCP9X_HW_KERN_READ) {
        return 0;
    }
    if (!(g_sys.caps & MCP9X_CAP_HW_PHYSMEM)) {
        *status = MCP9X_E_UNSUPPORTED;
        return 1;
    }
    *status = MCP9X_E_BAD_ARGS;
    if (len < 8 || !good_range(get_u32(payload), get_u32(payload + 4))) {
        return 1;
    }
    addr = get_u32(payload);
    n = get_u32(payload + 4);
    payload += 8;
    len -= 8;
    if (cmd == MCP9X_HW_PHYS_WRITE) {
        if (len != n) {
            return 1;
        }
        if (!(g_cfg.write_classes & MCP9X_W_PHYSMEM)) {
            *status = MCP9X_E_DENIED;
            return 1;
        }
        *status = MCP9X_OK;
        write_range(addr, payload, n, out, status);
    } else if (cmd == MCP9X_HW_PHYS_READ) {
        if (len != 1 || (payload[0] & ~MCP9X_PHYS_DEVICE) != 0) {
            return 1;
        }
        flags = payload[0] & MCP9X_PHYS_DEVICE ? MCP9X_MEM_DEVICE : 0;
        *status = MCP9X_OK;
        read_range(MCP9X_IOCTL_PHYS_READ, addr, n, flags, out, status);
    } else {
        if (len != 0 || addr < MCP9X_KERN_FIRST) {
            return 1;
        }
        *status = MCP9X_OK;
        read_range(MCP9X_IOCTL_KERN_READ, addr, n, 0, out, status);
    }
    return 1;
}
