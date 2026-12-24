/*
 * MCPPROBE.VXD - what a Win32 program and the probe driver exchange
 * (mcpprobe.c, mcpprobe.asm, netprobe.c). Not part of the product.
 *
 * A Win32 program opens the driver with CreateFileA and calls it with
 * DeviceIoControl. The control codes:
 *
 *   MCPPROBE_GET          output buffer: a McpProbeState
 *   MCPPROBE_PULSE_NONE   command FFh to the keyboard controller, which
 *                         pulses no line of its output port
 *   MCPPROBE_PULSE_RESET  command FEh, which pulses the reset line of the
 *                         processor
 *   MCPPROBE_FAULT        a read of the linear address MCPPROBE_FAULT_AT in
 *                         Ring 0. No memory is expected there, so the read
 *                         should cause a page fault that Windows cannot
 *                         resolve
 *
 * The two pulse codes run the same code of the driver and differ only in
 * the command byte. The input buffer of all three codes that act on the
 * machine holds MCPPROBE_KEY; without it the call does nothing and returns
 * ERROR_INVALID_PARAMETER. The output buffer of the pulse codes gets a
 * McpProbePulse.
 *
 * When a pulse call with the key returns, it has failed. It returns
 * ERROR_INSUFFICIENT_BUFFER when the output buffer is too small, and
 * ERROR_BUSY when the input buffer of the controller did not become empty;
 * no command was written in these two cases. It returns ERROR_GEN_FAILURE
 * when the command was written and the processor still runs after the wait.
 * A fault call that returns 0 has read the address without a fault, or a
 * debugger has continued it after the fault.
 */
#ifndef MCPPROBE_H
#define MCPPROBE_H

#define MCPPROBE_MAGIC       0x5050434DUL   /* "MCPP" */
#define MCPPROBE_VERSION     2UL
#define MCPPROBE_KEY         0x54534552UL   /* "REST" */

#define MCPPROBE_GET         1UL
#define MCPPROBE_PULSE_NONE  2UL
#define MCPPROBE_PULSE_RESET 3UL
#define MCPPROBE_FAULT       4UL

#define MCPPROBE_FAULT_AT    0xFFFFF000UL

/* Each system control message with a number below this one has a counter
 * of its own. The Windows 95 DDK numbers them up to 32h. */
#define MCPPROBE_MSGS        64

/* What the driver has counted since Windows loaded it. */
typedef struct {
    unsigned long magic;
    unsigned long version;
    unsigned long ddb;          /* linear address of the DDB */
    unsigned long fault;        /* linear address of the instruction that MCPPROBE_FAULT runs */
    unsigned long opens;        /* device control calls with the code 0 */
    unsigned long closes;       /* device control calls with the code -1 */
    unsigned long calls;        /* device control calls with another code */
    unsigned long other;        /* messages numbered MCPPROBE_MSGS or more */
    unsigned long msgs[MCPPROBE_MSGS];  /* messages, by their number */
} McpProbeState;

/* What a pulse call read from the keyboard controller. */
typedef struct {
    unsigned long status;       /* the last status byte read before the command */
    unsigned long reads;        /* status reads before the command or before giving up */
} McpProbePulse;

#endif
