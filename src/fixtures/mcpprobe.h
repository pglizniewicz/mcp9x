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
 *
 * The two pulse codes run the same code of the driver and differ only in
 * the command byte. Their input buffer holds MCPPROBE_KEY and their
 * output buffer gets a McpProbePulse. A pulse call that returns has
 * failed. It returns ERROR_BUSY when the input buffer of the controller
 * did not become empty, and no command was written then. It returns
 * ERROR_GEN_FAILURE when the command was written and the processor still
 * runs after the wait.
 */
#ifndef MCPPROBE_H
#define MCPPROBE_H

#define MCPPROBE_MAGIC       0x5050434DUL   /* "MCPP" */
#define MCPPROBE_VERSION     1UL
#define MCPPROBE_KEY         0x54534552UL   /* "REST" */

#define MCPPROBE_GET         1UL
#define MCPPROBE_PULSE_NONE  2UL
#define MCPPROBE_PULSE_RESET 3UL

/* Each system control message with a number below this one has a counter
 * of its own. The Windows 95 DDK numbers them up to 32h. */
#define MCPPROBE_MSGS        64

/* What the driver has counted since Windows loaded it. */
typedef struct {
    unsigned long magic;
    unsigned long version;
    unsigned long ddb;          /* linear address of the DDB */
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
