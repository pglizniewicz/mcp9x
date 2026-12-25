/*
 * MCPPROBE.VXD - probe driver for the measurements of Phase 4
 * (docs/TESTING.md). Not part of the product.
 *
 * A virtual device for dynamic loading: a Win32 program opens the file
 * with CreateFileA("\\\\.\\<path>\\MCPPROBE.VXD") and
 * FILE_FLAG_DELETE_ON_CLOSE. Whether Windows then loads the device, and
 * when it unloads it, is part of the measurement. NETPROBE.EXE
 * (netprobe.c) is that program.
 * The device serves to measure
 *
 *   - whether Windows loads and unloads it, and what it is sent: it
 *     counts the system control messages and the device control calls
 *     (MCPPROBE_GET);
 *   - whether command FEh of the keyboard controller, written from
 *     Ring 0, resets the processor (MCPPROBE_PULSE_RESET), with command
 *     FFh, which pulses no line, as the control (MCPPROBE_PULSE_NONE);
 *   - what the kernel debugger shows at a page fault in Ring 0
 *     (MCPPROBE_FAULT);
 *   - whether the service _VolFlush returns while Win16Mutex is held, what
 *     is on the disks after it, and whether the callback of a time-out
 *     runs while a call does not return (MCPPROBE_FLUSH);
 *   - whether another driver fails to free memory or linear addresses
 *     (MCPPROBE_MEM);
 *   - the value of a variable of another loaded driver, found through the
 *     code of that driver that names it (MCPPROBE_FIND).
 *
 * Outside a MCPPROBE_FLUSH call it has no time-out and no semaphore, so it
 * has nothing to release when Windows unloads it. The program must not
 * close the handle or end while a MCPPROBE_FLUSH call runs: whether
 * Windows then unloads the driver was not measured.
 *
 * Windows passes a device control call as message 23h with the address
 * of a parameter block; the layout below is the one that the Windows 95
 * DDK declares (DIOCParams). The codes 0 and -1 are the ones that
 * Windows itself sends, when a program opens the device and when the
 * handle is closed.
 *
 * The driver has no C runtime: it is compiled with -zl and calls no
 * library function. The code goes to
 * the segment _LTEXT of class LCODE, beside the descriptor block, the
 * control procedure and the data of mcpprobe.asm, and this file has no
 * data of its own.
 */
#include "mcpprobe.h"

#pragma code_seg("_LTEXT", "LCODE")

typedef unsigned long DWORD;

#define DIOC_OPEN   0UL
#define DIOC_CLOSE  0xFFFFFFFFUL

/* Win32 error codes (winerror.h) */
#define ERROR_GEN_FAILURE           31UL
#define ERROR_NOT_SUPPORTED         50UL
#define ERROR_INVALID_PARAMETER     87UL
#define ERROR_INSUFFICIENT_BUFFER   122UL
#define ERROR_BUSY                  170UL

#define SPIN_LIMIT  0x40000000UL    /* passes of the loop, in case the clock does not advance */

#define KBC_PULSE_NONE   0xFFUL
#define KBC_PULSE_RESET  0xFEUL

typedef struct {
    DWORD internal1;
    DWORD vm;
    DWORD internal2;
    DWORD code;
    DWORD in_buf;
    DWORD in_size;
    DWORD out_buf;
    DWORD out_size;
    DWORD returned;     /* address of the byte count, or 0 */
    DWORD overlapped;
    DWORD device;
    DWORD process;
} DiocParams;

extern DWORD probe_ddb[];
extern DWORD probe_opens;
extern DWORD probe_closes;
extern DWORD probe_calls;
extern DWORD probe_other;
extern DWORD probe_msgs[MCPPROBE_MSGS];
extern DWORD probe_kbc[2];
extern volatile DWORD probe_guard;
extern volatile DWORD probe_fired;
extern volatile DWORD probe_guard_pulse;
extern volatile DWORD probe_sem;
extern volatile McpProbeFlushed probe_flushed;

DWORD __cdecl probe_pulse(DWORD command);
void __cdecl probe_fault(DWORD address);
extern char probe_fault_at[];
DWORD __cdecl probe_time(void);
volatile DWORD *__cdecl probe_clock(void);
DWORD __cdecl probe_vol_flush(DWORD unit);
DWORD __cdecl probe_guard_set(DWORD ms, DWORD async);
void __cdecl probe_guard_cancel(void);
DWORD __cdecl probe_sem_create(void);
void __cdecl probe_sem_wait(DWORD handle);
void __cdecl probe_sem_signal(DWORD handle);
void __cdecl probe_sem_destroy(DWORD handle);
void __cdecl probe_page_info(DWORD *info);
DWORD __cdecl probe_reserve(DWORD pages);
DWORD __cdecl probe_page_free(DWORD address);
DWORD __cdecl probe_get_ddb(const char *name);
DWORD __cdecl probe_check_range(DWORD page, DWORD pages);

static DWORD get_state(const DiocParams *p)
{
    McpProbeState *s = (McpProbeState *)p->out_buf;
    DWORD i;

    if (s == 0 || p->out_size < sizeof(McpProbeState)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    s->magic = MCPPROBE_MAGIC;
    s->version = MCPPROBE_VERSION;
    s->ddb = (DWORD)probe_ddb;
    s->fault = (DWORD)probe_fault_at;
    s->opens = probe_opens;
    s->closes = probe_closes;
    s->calls = probe_calls;
    s->other = probe_other;
    for (i = 0; i < MCPPROBE_MSGS; i++) {
        s->msgs[i] = probe_msgs[i];
    }
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(McpProbeState);
    }
    return 0;
}

/* The output buffer is also written before the pulse, so that a page of
 * it that is not in memory is loaded while the interrupts are on. */
static DWORD pulse(const DiocParams *p, DWORD command)
{
    const DWORD *key = (const DWORD *)p->in_buf;
    McpProbePulse *seen = (McpProbePulse *)p->out_buf;
    DWORD how;

    if (key == 0 || p->in_size < sizeof(DWORD) || *key != MCPPROBE_KEY) {
        return ERROR_INVALID_PARAMETER;
    }
    if (seen == 0 || p->out_size < sizeof(McpProbePulse)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    seen->status = 0;
    seen->reads = 0;
    how = probe_pulse(command);
    seen->status = probe_kbc[0];
    seen->reads = probe_kbc[1];
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(McpProbePulse);
    }
    return how == 1 ? ERROR_BUSY : ERROR_GEN_FAILURE;
}

static DWORD fault(const DiocParams *p)
{
    const DWORD *key = (const DWORD *)p->in_buf;

    if (key == 0 || p->in_size < sizeof(DWORD) || *key != MCPPROBE_KEY) {
        return ERROR_INVALID_PARAMETER;
    }
    probe_fault(MCPPROBE_FAULT_AT);
    return 0;
}

/* Copies the result of the last or running flush to the caller. */
static DWORD get_flushed(const DiocParams *p)
{
    DWORD *to = (DWORD *)p->out_buf;
    DWORD i;

    if (to == 0 || p->out_size < sizeof(McpProbeFlushed)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    if (probe_fired != 0) {
        probe_flushed.fired = probe_fired - probe_flushed.start;
    }
    for (i = 0; i < sizeof(McpProbeFlushed) / sizeof(DWORD); i++) {
        to[i] = ((volatile DWORD *)&probe_flushed)[i];
    }
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(McpProbeFlushed);
    }
    return 0;
}

static void hang_wait(void)
{
    DWORD sem = probe_sem_create();

    if (sem == 0) {
        return;
    }
    probe_sem = sem;
    probe_sem_wait(sem);
    probe_sem = 0;
    probe_sem_destroy(sem);
}

static void hang_spin(void)
{
    volatile DWORD *clock = probe_clock();
    DWORD start = *clock;
    DWORD i;

    for (i = 0; i < SPIN_LIMIT && *clock - start < MCPPROBE_SPIN_MS; i++) {
        /* no service is called here */
    }
}

static DWORD flush(const DiocParams *p)
{
    const McpProbeFlush *in = (const McpProbeFlush *)p->in_buf;
    DWORD units, flags, guard_ms, unit, i;

    if (in == 0 || p->in_size < sizeof(McpProbeFlush) || in->key != MCPPROBE_KEY) {
        return ERROR_INVALID_PARAMETER;
    }
    if (p->out_buf == 0 || p->out_size < sizeof(McpProbeFlushed)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    if (probe_flushed.step != 0 && probe_flushed.step != 3) {
        return ERROR_BUSY;
    }
    units = in->units;
    flags = in->flags;
    guard_ms = in->guard_ms;
    for (i = 0; i < sizeof(McpProbeFlushed) / sizeof(DWORD); i++) {
        ((volatile DWORD *)&probe_flushed)[i] = 0;
    }
    probe_flushed.step = 1;
    probe_fired = 0;
    probe_flushed.start = probe_time();
    if (guard_ms != 0) {
        probe_guard_pulse = flags & MCPPROBE_GUARD_PULSE;
        probe_flushed.guard = probe_guard_set(guard_ms, flags & MCPPROBE_GUARD_ASYNC) != 0;
    }
    if (flags & MCPPROBE_HANG_WAIT) {
        hang_wait();
    }
    if (flags & MCPPROBE_HANG_SPIN) {
        hang_spin();
    }
    probe_flushed.step = 2;
    for (unit = 0; unit < MCPPROBE_UNITS; unit++) {
        if (units & (1UL << unit)) {
            DWORD from = probe_time();

            probe_flushed.unit = unit;
            probe_flushed.error[unit] = probe_vol_flush(unit);
            probe_flushed.ms[unit] = probe_time() - from;
            probe_flushed.done |= 1UL << unit;
        }
    }
    probe_flushed.total = probe_time() - probe_flushed.start;
    probe_guard_cancel();
    probe_flushed.step = 3;
    if (flags & MCPPROBE_PULSE_AFTER) {
        probe_pulse(KBC_PULSE_RESET);
        return ERROR_GEN_FAILURE;
    }
    return get_flushed(p);
}

static DWORD release(void)
{
    DWORD sem = probe_sem;

    if (sem == 0) {
        return ERROR_NOT_SUPPORTED;
    }
    probe_sem_signal(sem);
    return 0;
}

/* The service writes to a buffer on the stack of the driver, which is in
 * memory; only the copy can touch a page of the caller that is not. */
static DWORD get_mem(const DiocParams *p)
{
    McpProbeMem *to = (McpProbeMem *)p->out_buf;
    DWORD info[MCPPROBE_MEM_INFO];
    DWORD i;

    if (to == 0 || p->out_size < sizeof(McpProbeMem)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    for (i = 0; i < MCPPROBE_MEM_INFO; i++) {
        info[i] = 0;
    }
    probe_page_info(info);
    for (i = 0; i < MCPPROBE_MEM_INFO; i++) {
        to->info[i] = info[i];
    }
    to->at = probe_reserve(MCPPROBE_MEM_PAGES);
    if (to->at != 0xFFFFFFFFUL && !probe_page_free(to->at)) {
        return ERROR_GEN_FAILURE;
    }
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(McpProbeMem);
    }
    return 0;
}

/* Not 0 when the n bytes at addr are in committed pages. */
static DWORD committed(DWORD addr, DWORD n)
{
    DWORD first = addr >> 12;
    DWORD last = (addr + n - 1) >> 12;

    if (addr + n - 1 < addr) {
        return 0;
    }
    return probe_check_range(first, last - first + 1) == last - first + 1;
}

/* The block comes from Windows and is memory of a loaded driver. The code
 * and the address in it are read only from committed pages, and the
 * address only when the code before it is the code that the caller
 * expects, so a file of another build does not make the driver read at a
 * number that is no address. */
static DWORD find(const DiocParams *p)
{
    const McpProbeFind *in = (const McpProbeFind *)p->in_buf;
    McpProbeFound *to = (McpProbeFound *)p->out_buf;
    McpProbeFind ask;
    McpProbeFound found;
    const unsigned char *code;
    DWORD i, same;

    if (in == 0 || p->in_size < sizeof(McpProbeFind) || in->key != MCPPROBE_KEY) {
        return ERROR_INVALID_PARAMETER;
    }
    if (to == 0 || p->out_size < sizeof(McpProbeFound)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    for (i = 0; i < sizeof(ask); i++) {
        ((unsigned char *)&ask)[i] = ((const unsigned char *)in)[i];
    }
    for (i = 0; i < sizeof(found); i++) {
        ((volatile unsigned char *)&found)[i] = 0;
    }
    found.block = probe_get_ddb(ask.name);
    if (found.block != 0) {
        found.step = 1;
        found.control = ((const DWORD *)found.block)[6];
        code = (const unsigned char *)(found.block + (DWORD)ask.offset - MCPPROBE_CODE);
        if (committed((DWORD)code, MCPPROBE_CODE + 4)) {
            found.step = 2;
            same = 1;
            for (i = 0; i < MCPPROBE_CODE; i++) {
                found.code[i] = code[i];
                if (ask.mask[i] && code[i] != ask.code[i]) {
                    same = 0;
                }
            }
            if (same) {
                found.step = 3;
                found.at = *(const DWORD *)(code + MCPPROBE_CODE);
                if (committed(found.at, 4)) {
                    found.step = 4;
                    found.value = *(const DWORD *)found.at;
                }
            }
        }
    }
    for (i = 0; i < sizeof(found); i++) {
        ((unsigned char *)to)[i] = ((const unsigned char *)&found)[i];
    }
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(McpProbeFound);
    }
    return 0;
}

DWORD __cdecl probe_dioc(const DiocParams *p)
{
    DWORD code = p->code;

    if (code == DIOC_OPEN) {
        probe_opens++;
        return 0;
    }
    if (code == DIOC_CLOSE) {
        probe_closes++;
        return 0;
    }
    probe_calls++;
    if (code == MCPPROBE_GET) {
        return get_state(p);
    }
    if (code == MCPPROBE_PULSE_NONE) {
        return pulse(p, KBC_PULSE_NONE);
    }
    if (code == MCPPROBE_PULSE_RESET) {
        return pulse(p, KBC_PULSE_RESET);
    }
    if (code == MCPPROBE_FAULT) {
        return fault(p);
    }
    if (code == MCPPROBE_FLUSH) {
        return flush(p);
    }
    if (code == MCPPROBE_FLUSHED) {
        return get_flushed(p);
    }
    if (code == MCPPROBE_RELEASE) {
        return release();
    }
    if (code == MCPPROBE_MEM) {
        return get_mem(p);
    }
    if (code == MCPPROBE_FIND) {
        return find(p);
    }
    return ERROR_NOT_SUPPORTED;
}
