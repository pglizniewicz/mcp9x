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
    { MCP9X_IOCTL_GET_VERSION, sizeof(Mcp9xVxdIn), sizeof(Mcp9xVxdVersion), 0, IN_HEAD,
      DATA_NONE, 1 },
    { MCP9X_IOCTL_PHYS_INFO, sizeof(Mcp9xVxdMem), sizeof(u32), 0, IN_MEM, DATA_NONE, 0 },
    { MCP9X_IOCTL_PHYS_READ, sizeof(Mcp9xVxdMem), 0, 0, IN_MEM, DATA_OUT, 0 },
    { MCP9X_IOCTL_PHYS_WRITE, sizeof(Mcp9xVxdMem), 0, MCP9X_MEM_MAX, IN_MEM, DATA_IN, 0 },
    { MCP9X_IOCTL_KERN_READ, sizeof(Mcp9xVxdMem), 0, 0, IN_MEM, DATA_OUT, 0 },
    { MCP9X_IOCTL_IO_SEQ, sizeof(Mcp9xVxdIo), 0, MCP9X_IO_STEPS_MAX * sizeof(Mcp9xVxdStep),
      IN_IO, DATA_NONE, 0 },
    { MCP9X_IOCTL_DISK_INFO, sizeof(Mcp9xVxdDisk), sizeof(Mcp9xVxdDiskInfo), 0, IN_DISK,
      DATA_NONE, 0 },
    { MCP9X_IOCTL_DISK_READ, sizeof(Mcp9xVxdDisk), 0, 0, IN_DISK, DATA_OUT, 0 },
    { MCP9X_IOCTL_VOL_FLUSH, sizeof(Mcp9xVxdVolume), 0, 0, IN_VOL, DATA_NONE, 0 },
    { MCP9X_IOCTL_RESET_ARM, sizeof(Mcp9xVxdIn), 0, 0, IN_HEAD, DATA_NONE, 0 },
    { MCP9X_IOCTL_RESET, sizeof(Mcp9xVxdIn), 0, 0, IN_HEAD, DATA_NONE, 0 },
    { MCP9X_IOCTL_DISK_WRITE, sizeof(Mcp9xVxdDisk), 0,
      MCP9X_DISK_SECTORS_MAX * MCP9X_DISK_SECTOR, IN_DISK, DATA_IN, 0 },
    { MCP9X_IOCTL_LOCK_STATE, sizeof(Mcp9xVxdDisk), sizeof(Mcp9xVxdLockState), 0, IN_DISK,
      DATA_NONE, 0 },
    { MCP9X_IOCTL_DRIVE_MAP, sizeof(Mcp9xVxdIn), sizeof(Mcp9xVxdDriveMap), 0, IN_HEAD,
      DATA_NONE, 0 }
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
    if (p->overlapped != 0 || p->in_size < d->in_size ||
        p->in_size - d->in_size > d->in_more) {
        return ERR_INVALID_PARAMETER;
    }
    if (p->out_size < d->out_size) {
        return ERR_INSUFFICIENT_BUFFER;
    }
    if (!ioctl_pages(p->in_buf, p->in_size) ||
        (d->out_size != 0 && !ioctl_pages(p->out_buf, d->out_size)) ||
        (p->returned != 0 && !ioctl_pages(p->returned, sizeof(u32)))) {
        return ERR_NOACCESS;
    }
    *def = d;
    return 0;
}

u32 mem_pages(u32 addr, u32 len)
{
    return ((addr + (len - 1)) >> PAGE_SHIFT) - (addr >> PAGE_SHIFT) + 1;
}

static u32 check_mem(const IoctlDef *def, const Dioc *p, const Mcp9xVxdMem *in, u32 *out_len)
{
    if (in->len == 0 || in->len > MCP9X_MEM_MAX || in->len - 1 > 0xFFFFFFFFUL - in->addr) {
        return ERR_INVALID_PARAMETER;
    }
    if (in->flags & ~(def->code == MCP9X_IOCTL_PHYS_READ ? MCP9X_MEM_DEVICE : 0UL)) {
        return ERR_INVALID_PARAMETER;
    }
    if (def->code == MCP9X_IOCTL_KERN_READ && in->addr < MCP9X_KERN_FIRST) {
        return ERR_INVALID_PARAMETER;
    }
    if (def->data == DATA_IN && p->in_size - def->in_size != in->len) {
        return ERR_INVALID_PARAMETER;
    }
    if (def->data == DATA_OUT) {
        *out_len = in->len;
    }
    return 0;
}

static u32 check_io(const IoctlDef *def, const Dioc *p, const Mcp9xVxdIo *in, u32 *out_len)
{
    if (in->count == 0 || in->count > MCP9X_IO_STEPS_MAX ||
        p->in_size - def->in_size != in->count * sizeof(Mcp9xVxdStep)) {
        return ERR_INVALID_PARAMETER;
    }
    *out_len = in->count * sizeof(u32);
    return 0;
}

static u32 check_disk(const IoctlDef *def, const Dioc *p, const Mcp9xVxdDisk *in,
                      u32 *out_len)
{
    if (in->disk >= MCP9X_DISKS_MAX) {
        return ERR_INVALID_PARAMETER;
    }
    if (def->code == MCP9X_IOCTL_LOCK_STATE) {
        return in->lba < MCP9X_UNITS_MAX && in->count == 0 ? 0 : ERR_INVALID_PARAMETER;
    }
    if (def->data == DATA_NONE) {
        return in->lba == 0 && in->count == 0 ? 0 : ERR_INVALID_PARAMETER;
    }
    if (in->count == 0 || in->count > MCP9X_DISK_SECTORS_MAX) {
        return ERR_INVALID_PARAMETER;
    }
    if (def->data == DATA_IN) {
        return p->in_size - def->in_size == in->count * MCP9X_DISK_SECTOR
                   ? 0 : ERR_INVALID_PARAMETER;
    }
    *out_len = in->count * MCP9X_DISK_SECTOR;
    return 0;
}

u32 ioctl_check_in(const IoctlDef *def, const Dioc *p, const IoctlIn *in, u32 iface,
                   u32 *out_len)
{
    u32 err;

    *out_len = def->out_size;
    if (in->head.size != def->in_size) {
        return ERR_INVALID_PARAMETER;
    }
    if (in->head.iface != iface && !def->any_iface) {
        return ERR_REVISION_MISMATCH;
    }
    switch (def->kind) {
    case IN_MEM:
        err = check_mem(def, p, &in->mem, out_len);
        break;
    case IN_IO:
        err = check_io(def, p, &in->io, out_len);
        break;
    case IN_DISK:
        err = check_disk(def, p, &in->disk, out_len);
        break;
    case IN_VOL:
        err = in->vol.unit < MCP9X_UNITS_MAX ? 0 : ERR_INVALID_PARAMETER;
        break;
    default:
        return 0;
    }
    if (err) {
        return err;
    }
    if (p->out_size < *out_len) {
        return ERR_INSUFFICIENT_BUFFER;
    }
    return *out_len == 0 || ioctl_pages(p->out_buf, *out_len) ? 0 : ERR_NOACCESS;
}
