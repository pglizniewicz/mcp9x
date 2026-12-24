/*
 * ioctl.c - the checks of a device control call that need no service of
 * Windows. It is plain C89, calls no library and reads no buffer of the
 * caller.
 */
#include "ioctl.h"

/* The private arena and the shared arena of Windows 9x. Below them is the
   memory of the MS-DOS virtual machines, and above them is the memory of
   the system. */
#define USER_FIRST  0x00400000UL
#define USER_LAST   0xBFFFFFFFUL

static const IoctlDef s_defs[] = {
    { MCP9X_IOCTL_GET_VERSION, sizeof(Mcp9xVxdIn), sizeof(Mcp9xVxdVersion), 1 }
};

u32 ioctl_pages(u32 addr, u32 len)
{
    u32 last;

    if (len == 0 || addr < USER_FIRST || addr > USER_LAST || len - 1 > USER_LAST - addr) {
        return 0;
    }
    last = addr + (len - 1);
    return (last >> PAGE_SHIFT) - (addr >> PAGE_SHIFT) + 1;
}

u32 ioctl_check(const Dioc *p, const IoctlDef **def)
{
    const IoctlDef *d = 0;
    u32 i;

    for (i = 0; i < sizeof(s_defs) / sizeof(s_defs[0]); i++) {
        if (s_defs[i].code == p->code) {
            d = &s_defs[i];
        }
    }
    if (!d) {
        return ERR_NOT_SUPPORTED;
    }
    if (p->overlapped != 0 || p->in_size != d->in_size) {
        return ERR_INVALID_PARAMETER;
    }
    if (p->out_size < d->out_size) {
        return ERR_INSUFFICIENT_BUFFER;
    }
    if (!ioctl_pages(p->in_buf, d->in_size) || !ioctl_pages(p->out_buf, d->out_size) ||
        (p->returned != 0 && !ioctl_pages(p->returned, sizeof(u32)))) {
        return ERR_NOACCESS;
    }
    *def = d;
    return 0;
}

u32 ioctl_check_in(const IoctlDef *def, const Mcp9xVxdIn *in, u32 iface)
{
    if (in->size != def->in_size) {
        return ERR_INVALID_PARAMETER;
    }
    if (in->iface != iface && !def->any_iface) {
        return ERR_REVISION_MISMATCH;
    }
    return 0;
}
