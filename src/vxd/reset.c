/*
 * reset.c - the reset of the machine without a shutdown of Windows
 * (PLAN.md 4.2.3): the calls MCP9X_IOCTL_RESET_ARM and MCP9X_IOCTL_RESET
 * of include/mcp9x_vxd.h. pulse.asm has the pulse and the time-out.
 *
 * The flush of a volume (_VolFlush) waits until the data is on the disk.
 * The time-out limits that wait: its callback sends the pulse while the
 * call is still in the flush. No flush is made without the time-out.
 *
 * The callback is code of the driver, so no time-out may be pending when
 * the driver is unloaded.
 *
 * The code and the data of the driver are locked, and reset_arm(),
 * reset_closed() and reset_exit() call only the two services of the
 * time-out, which are asynchronous services. Windows runs no other thread
 * in the middle of such a routine ("Pageable VxDs" in the Windows 95 DDK
 * names the exceptions: memory that can be paged out, and services that
 * change priorities or allocate memory). reset_run() is different: the
 * flush waits, and other threads call the driver in that time.
 */
#include "vmm.h"
#include "ioctl.h"
#include "reset.h"

/* pulse.asm */
u32 __cdecl reset_guard_set(u32 ms);
void __cdecl reset_guard_cancel(void);
u32 __cdecl reset_pulse(void);

/* 1 while a thread is in reset_run(). */
static u32 s_busy = 0;

/* The handle through which reset_arm() was called, while its time-out may
   be pending. */
static u32 s_owned = 0;
static u32 s_device = 0;
static u32 s_process = 0;

/* Test builds, for the tests of the time-out (docs/TESTING.md).
   MCP9X_VXD_HANG: the flush of the volume with the unit number
   MCP9X_VXD_HANG_UNIT (0 is A:; C: when that macro is not defined) is
   replaced by a wait that does not end. With the value 1 the thread waits
   for a semaphore that nothing signals, and the other threads run. With
   the value 2 it stays in a loop with the interrupts enabled.
   MCP9X_VXD_NOTIMER_ARM: reset_arm() gets no time-out.
   MCP9X_VXD_NOTIMER_UNIT: reset_run() gets none from this unit on. */
#ifdef MCP9X_VXD_HANG
#ifndef MCP9X_VXD_HANG_UNIT
#define MCP9X_VXD_HANG_UNIT  MCP9X_RESET_FIRST
#endif

static u32 flush(u32 unit)
{
    if (unit != MCP9X_VXD_HANG_UNIT) {
        return ifsmgr_vol_flush(unit, 0);
    }
#if MCP9X_VXD_HANG == 1
    vmm_sem_wait(vmm_sem_create(0), BLOCK_SVC_INTS);
#endif
    for (;;) {
        /* no service is called here */
    }
}
#else
#define flush(unit)  ifsmgr_vol_flush(unit, 0)
#endif

/* Sets the time-out of reset_arm(), after reset_guard_cancel(). */
static u32 set_for_arm(void)
{
#ifdef MCP9X_VXD_NOTIMER_ARM
    return 0;
#else
    return reset_guard_set(MCP9X_RESET_ARM_MS);
#endif
}

/* Sets the time-out for the flush of a unit, after reset_guard_cancel(). */
static u32 set_for_unit(u32 unit)
{
#ifdef MCP9X_VXD_NOTIMER_UNIT
    if (unit >= MCP9X_VXD_NOTIMER_UNIT) {
        return 0;
    }
#else
    (void)unit;
#endif
    return reset_guard_set(MCP9X_RESET_UNIT_MS);
}

u32 reset_arm(u32 device, u32 process)
{
    u32 armed;

    /* While a thread is in reset_run(), the time-out limits its flush, and
       this call must not replace it. */
    if (s_busy) {
        return ERR_BUSY;
    }
    reset_guard_cancel();
    armed = set_for_arm();
    s_owned = armed != 0;
    s_device = device;
    s_process = process;
    return armed ? 0 : ERR_NOT_ENOUGH_MEMORY;
}

u32 reset_run(void)
{
    u32 unit;
    u32 how;

    if (set_flag(&s_busy)) {
        return ERR_BUSY;
    }
    /* From here on the time-out is the limit of a flush and belongs to no
       handle: reset_closed() then cancels nothing, whatever is closed. */
    s_owned = 0;
    for (unit = MCP9X_RESET_FIRST; unit < MCP9X_UNITS_MAX; unit++) {
        reset_guard_cancel();
        /* When Windows sets no time-out, the remaining volumes are not
           flushed: a flush that did not return would have no limit, and the
           machine would not be reset. */
        if (!set_for_unit(unit)) {
            break;
        }
        /* A volume whose flush returns an error does not end the loop: a
           unit without a drive returns one, and so does a volume under a
           lock. */
        flush(unit);
    }
    reset_guard_cancel();
    how = reset_pulse();
    s_busy = 0;
    return how == 1 ? MCP9X_VXD_ERR_KBC : ERR_GEN_FAILURE;
}

/* The time-out of reset_arm() is for the program that asked for it. When
   that program has closed its handle, or has ended, it will not call
   reset_run(), and the machine must not be reset without the flush. The
   close of another handle changes nothing. The time-out of a running
   reset_run() belongs to no handle (s_owned is 0), and the driver is not
   unloaded during a call (vxd_exit() of main.c). */
void reset_closed(u32 device, u32 process)
{
    if (s_owned && s_device == device && s_process == process) {
        reset_guard_cancel();
        s_owned = 0;
    }
}

void reset_exit(void)
{
    reset_guard_cancel();
    s_owned = 0;
}
