/*
 * io.c - runs a list of port reads and writes (PLAN.md 4.2.3).
 *
 * The interrupts are off from the first port access to the last one, so
 * no interrupt handler and no other thread uses a port in between. The list
 * and the values are in the data of the driver, which is locked, so no page
 * fault lets another thread run.
 */
#include "vmm.h"
#include "ioctl.h"
#include "ioseq.h"
#include "user.h"

static Mcp9xVxdStep s_steps[MCP9X_IO_STEPS_MAX] = { { 0, 0, 0, 0 } };
static u32 s_values[MCP9X_IO_STEPS_MAX] = { 0 };
static u32 s_busy = 0;          /* a call uses the two arrays */

static u32 in8(u32 port);
static u32 in16(u32 port);
static u32 in32(u32 port);
static void out8(u32 port, u32 value);
static void out16(u32 port, u32 value);
static void out32(u32 port, u32 value);
#pragma aux in8 = "xor eax,eax" "in al,dx" parm [edx] value [eax] modify exact [eax];
#pragma aux in16 = "xor eax,eax" "in ax,dx" parm [edx] value [eax] modify exact [eax];
#pragma aux in32 = "in eax,dx" parm [edx] value [eax] modify exact [eax];
#pragma aux out8 = "out dx,al" parm [edx] [eax] modify exact [];
#pragma aux out16 = "out dx,ax" parm [edx] [eax] modify exact [];
#pragma aux out32 = "out dx,eax" parm [edx] [eax] modify exact [];

/* Turns the interrupts off and returns the flags from before. */
static u32 interrupts_off(void);
#pragma aux interrupts_off = "pushfd" "cli" "pop eax" value [eax] modify exact [eax];
static void flags_restore(u32 flags);
#pragma aux flags_restore = "push eax" "popfd" parm [eax] modify exact [];

static u32 port_in(u32 port, u32 width)
{
    return width == 4 ? in32(port) : width == 2 ? in16(port) : in8(port);
}

static void port_out(u32 port, u32 width, u32 value)
{
    if (width == 4) {
        out32(port, value);
    } else if (width == 2) {
        out16(port, value);
    } else {
        out8(port, value);
    }
}

static void io_seq(const Mcp9xVxdStep *steps, u32 count, u32 *values)
{
    u32 pairs = ioseq_pairs(steps, count);
    u32 saved[IO_PAIRS];
    u32 flags = interrupts_off();
    u32 i;

    for (i = 0; i < IO_PAIRS; i++) {
        saved[i] = pairs & (1UL << i) ? port_in(g_io_pairs[i].index, g_io_pairs[i].width) : 0;
    }
    for (i = 0; i < count; i++) {
        if (steps[i].op == MCP9X_IO_OUT) {
            port_out(steps[i].port, steps[i].width, steps[i].value);
            values[i] = 0;
        } else {
            values[i] = port_in(steps[i].port, steps[i].width);
        }
    }
    for (i = 0; i < IO_PAIRS; i++) {
        if (pairs & (1UL << i)) {
            port_out(g_io_pairs[i].index, g_io_pairs[i].width, saved[i]);
        }
    }
    flags_restore(flags);
}

u32 io_call(u32 steps, u32 count, u32 values)
{
    u32 err;

    if (set_flag(&s_busy)) {
        return ERR_BUSY;
    }
    err = user_get(s_steps, steps, count * sizeof(s_steps[0]));
    if (!err) {
        err = ioseq_check(s_steps, count);
    }
    if (!err) {
        io_seq(s_steps, count, s_values);
        err = user_put(values, s_values, count * sizeof(s_values[0]));
    }
    s_busy = 0;
    return err;
}
