/*
 * main.c - MCP9X.VXD, the Ring 0 driver of MCP9X (PLAN.md 4.2). The
 * daemon loads it when the file is beside MCP9X.EXE, and works without it.
 *
 * The driver has no C runtime: it is compiled with -zl and calls no
 * library function. control.asm has the device descriptor block and the
 * control procedure. wlink makes one object for the code, with the block,
 * and one for the data, both with the attributes PRELOAD and not
 * DISCARDABLE. The Windows 95 DDK gives these attributes to the segments
 * that stay in memory.
 *
 * Any Win32 program can open the driver while it is loaded, and a wrong
 * address in Ring 0 stops Windows. A call therefore uses a buffer of the
 * caller only after pin() has found all its pages usable and locked them.
 */
#include "vmm.h"
#include "ioctl.h"
#include "vxdid.h"

u32 vxd_load = 0;       /* MCP9X_VXD_DYNAMIC or MCP9X_VXD_STATIC, set by vxd_control */

static void unpin(u32 addr, u32 len)
{
    vmm_unlock(addr >> PAGE_SHIFT, ioctl_pages(addr, len), 0);
}

/* Locks the pages of a buffer in memory. Returns 0 when a page is not
   committed or when its page table entry lacks a bit of `need`. */
static int pin(u32 addr, u32 len, u32 need)
{
    u32 page = addr >> PAGE_SHIFT;
    u32 pages = ioctl_pages(addr, len);
    u32 i;

    if (pages == 0 || vmm_check_range(page, pages, 0) < pages || !vmm_lock(page, pages, 0)) {
        return 0;
    }
    for (i = 0; i < pages; i++) {
        u32 entry = 0;

        if (!vmm_page_table(page + i, 1, &entry, 0) || (entry & need) != need) {
            unpin(addr, len);
            return 0;
        }
    }
    return 1;
}

static void get_version(Mcp9xVxdVersion *out)
{
    out->size = sizeof(*out);
    out->iface = MCP9X_VXD_INTERFACE;
    out->version = MCP9X_DAEMON_VERSION;
    out->load = vxd_load;
}

/* The buffers of the call are locked. *done receives the number of bytes
   written. */
static u32 run(const Dioc *p, const IoctlDef *def, u32 *done)
{
    Mcp9xVxdIn in = *(const Mcp9xVxdIn *)p->in_buf;
    u32 err = ioctl_check_in(def, &in, MCP9X_VXD_INTERFACE);

    if (err) {
        return err;
    }
    switch (def->code) {
    case MCP9X_IOCTL_GET_VERSION:
        get_version((Mcp9xVxdVersion *)p->out_buf);
        *done = sizeof(Mcp9xVxdVersion);
        return 0;
    }
    return ERR_NOT_SUPPORTED;
}

/* Called by vxd_control for each device control call of a Win32 program,
   in the memory context of that program. */
u32 __cdecl vxd_ioctl(const Dioc *p)
{
    const IoctlDef *def;
    u32 done = 0;
    u32 err;

    if (p->code == DIOC_OPEN || p->code == DIOC_CLOSE) {
        return 0;
    }
    err = ioctl_check(p, &def);
    if (err) {
        return err;
    }
    if (!pin(p->in_buf, def->in_size, P_PRES | P_USER)) {
        return ERR_NOACCESS;
    }
    err = ERR_NOACCESS;
    if (pin(p->out_buf, def->out_size, P_PRES | P_USER | P_WRITE)) {
        if (p->returned == 0) {
            err = run(p, def, &done);
        } else if (pin(p->returned, sizeof(u32), P_PRES | P_USER | P_WRITE)) {
            err = run(p, def, &done);
            *(u32 *)p->returned = done;
            unpin(p->returned, sizeof(u32));
        }
        unpin(p->out_buf, def->out_size);
    }
    unpin(p->in_buf, def->in_size);
    return err;
}
