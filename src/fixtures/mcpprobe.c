/*
 * MCPPROBE.VXD - probe driver for the measurements of Phase 4, steps
 * 1 and 2 (docs/TESTING.md). Not part of the product.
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
 *     (MCPPROBE_FAULT).
 *
 * It calls no service of the virtual machine manager and installs
 * nothing, so it has nothing to release when Windows unloads it.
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

DWORD __cdecl probe_pulse(DWORD command);
void __cdecl probe_fault(DWORD address);
extern char probe_fault_at[];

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
    return ERROR_NOT_SUPPORTED;
}
