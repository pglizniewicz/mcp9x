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
 * address in Ring 0 stops Windows. The driver therefore works on copies of
 * the parameters and the input, and uses the memory of the program only
 * through user.c.
 */
#include "vmm.h"
#include "disk.h"
#include "ioctl.h"
#include "ioseq.h"
#include "mem.h"
#include "reset.h"
#include "user.h"
#include "vxdid.h"

u32 vxd_load = 0;       /* MCP9X_VXD_DYNAMIC or MCP9X_VXD_STATIC, set by vxd_control */

/* The threads that are in a call; 0 is a free place. The driver refuses an
   unload while there is one: the call can wait in a service, and it would
   return to memory that Windows has freed. A place stays taken until the
   call has returned from its last service. */
#define CALLERS  16

static u32 s_callers[CALLERS] = { 0 };
static u32 s_closing = 0;       /* the driver is being unloaded */

/* Open handles. Windows counts only the handles of an open by the path of
   the file, not those of an open by the name of the driver, and unloads the
   driver when the last one that it counts is closed. The other handles
   would then have no driver, so the driver refuses the unload while a
   handle is open. Windows does not report a duplicate of a handle,
   but it reports the close of the duplicate, so the count can be too low; it
   does not go below 0. A handle without a driver gets errors and does no
   harm. A call that is running is protected by s_callers. */
static u32 s_open = 0;

static u32 get_version(u32 buf)
{
    Mcp9xVxdVersion v;

    v.size = sizeof(v);
    v.iface = MCP9X_VXD_INTERFACE;
    v.version = MCP9X_DAEMON_VERSION;
    v.load = vxd_load;
    return user_put(buf, &v, sizeof(v));
}

static u32 phys_info(const Mcp9xVxdMem *in, u32 buf)
{
    u32 info = mem_phys_info(in->addr, in->len);

    return user_put(buf, &info, sizeof(info));
}

static u32 lock_state(u32 disk, u32 unit, u32 buf)
{
    Mcp9xVxdLockState s;

    s.level = s.flags = s.owner = 0;
    s.disk_owner = disk_locked(disk);
    s.error = ifsmgr_lock_state(unit, &s.level, &s.flags, &s.owner);
    return user_put(buf, &s, sizeof(s));
}

/* The caller has checked the parameters and the input structure. */
static u32 run(const Dioc *p, const IoctlDef *def, const IoctlIn *in)
{
    u32 more = p->in_buf + def->in_size;

    switch (def->code) {
    case MCP9X_IOCTL_GET_VERSION:
        return get_version(p->out_buf);
    case MCP9X_IOCTL_PHYS_INFO:
        return phys_info(&in->mem, p->out_buf);
    case MCP9X_IOCTL_PHYS_READ:
        return mem_phys_read(in->mem.addr, in->mem.len, in->mem.flags, p->out_buf);
    case MCP9X_IOCTL_PHYS_WRITE:
        return mem_phys_write(in->mem.addr, in->mem.len, more);
    case MCP9X_IOCTL_KERN_READ:
        return mem_kern_read(in->mem.addr, in->mem.len, p->out_buf);
    case MCP9X_IOCTL_IO_SEQ:
        return io_call(more, in->io.count, p->out_buf);
    case MCP9X_IOCTL_DISK_INFO:
        return disk_info(in->disk.disk, p->out_buf);
    case MCP9X_IOCTL_DISK_READ:
        return disk_read(in->disk.disk, in->disk.lba, in->disk.count, p->out_buf);
    case MCP9X_IOCTL_VOL_FLUSH:
        return ifsmgr_vol_flush(in->vol.unit, 0);
    case MCP9X_IOCTL_RESET_ARM:
        return reset_arm(p->device, p->process);
    case MCP9X_IOCTL_RESET:
        return reset_run();
    case MCP9X_IOCTL_DISK_WRITE:
        return disk_write(in->disk.disk, in->disk.lba, in->disk.count, more);
    case MCP9X_IOCTL_LOCK_STATE:
        return lock_state(in->disk.disk, in->disk.lba, p->out_buf);
    case MCP9X_IOCTL_DRIVE_MAP:
        return disk_drive_map(p->out_buf);
    }
    return ERR_NOT_SUPPORTED;
}

static u32 call(const Dioc *p)
{
    const IoctlDef *def;
    IoctlIn in;
    u32 out_len;
    u32 put;
    u32 err;

    err = ioctl_check(p, &def);
    if (err) {
        return err;
    }
    err = user_get(&in, p->in_buf, def->in_size);
    if (err) {
        return err;
    }
    err = ioctl_check_in(def, p, &in, MCP9X_VXD_INTERFACE, &out_len);
    if (err) {
        return err;
    }
    /* A buffer that cannot be used is found before the call does anything. */
    err = user_readable(p->in_buf, p->in_size);
    if (!err && out_len != 0) {
        err = user_writable(p->out_buf, out_len);
    }
    if (!err && p->returned != 0) {
        err = user_writable(p->returned, sizeof(u32));
    }
    if (err) {
        return err;
    }
    err = run(p, def, &in);
    if (err) {
        out_len = 0;
    }
    if (p->returned != 0) {
        put = user_put(p->returned, &out_len, sizeof(out_len));
        if (!err) {
            err = put;
        }
    }
    return err;
}

static u32 *find_caller(u32 thread)
{
    int i;

    for (i = 0; i < CALLERS; i++) {
        if (s_callers[i] == thread) {
            return &s_callers[i];
        }
    }
    return 0;
}

/* Called by vxd_control for each device control call of a Win32 program,
   in the memory context of that program. */
u32 __cdecl vxd_ioctl(const Dioc *from)
{
    Dioc p = *from;
    u32 *place;
    u32 err;

    if (p.code == DIOC_CLOSE) {
        s_open -= s_open != 0;
        reset_closed(p.device, p.process);
        return 0;
    }
    if (s_closing) {
        return ERR_NOT_READY;
    }
    if (p.code == DIOC_OPEN) {
        s_open++;
        return 0;
    }
    place = find_caller(0);
    if (!place) {
        return ERR_BUSY;
    }
    *place = vmm_thread();
    /* Windows suspends or ends the thread at the earliest in
       vmm_leave_complete(). If a thread ended in the middle of the call, the
       driver would stay busy. */
    vmm_enter_complete();
    err = call(&p);
    vmm_leave_complete();
    *place = 0;
    return err;
}

/* Called by vxd_control when Windows has stopped a thread permanently. */
void __cdecl vxd_thread_ended(u32 thread)
{
    u32 *place = find_caller(thread);

    if (place) {
        *place = 0;
    }
}

/* Called by vxd_control once after the load. */
void __cdecl vxd_init(void)
{
    mem_init();
    disk_init();
}

/* Called by vxd_control before an unload. Returns 0 to refuse it. The
   services of mem_exit() can wait, so new calls are refused first, and so is
   a second unload that another thread asks for during the first. */
u32 __cdecl vxd_exit(void)
{
    int i;

    if (s_closing || s_open) {
        return 0;
    }
    for (i = 0; i < CALLERS; i++) {
        if (s_callers[i]) {
            return 0;
        }
    }
    s_closing = 1;
    reset_exit();
    mem_exit();
    disk_exit();
    return 1;
}
