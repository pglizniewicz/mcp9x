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
 *   MCPPROBE_FLUSH        writes the changed data of volumes to the disks
 *                         with the service _VolFlush of the file system
 *                         manager, on request with a time-out as a guard
 *                         and with the pulse FEh after it. Input buffer: a
 *                         McpProbeFlush; output buffer: a McpProbeFlushed
 *   MCPPROBE_FLUSHED      output buffer: the McpProbeFlushed of the last or
 *                         running MCPPROBE_FLUSH
 *   MCPPROBE_RELEASE      ends the wait of a MCPPROBE_FLUSH that runs with
 *                         MCPPROBE_HANG_WAIT
 *   MCPPROBE_MEM          output buffer: a McpProbeMem, counters of the
 *                         memory manager and the address of a reservation
 *                         that the driver makes and gives back
 *   MCPPROBE_FIND         reads 4 bytes whose address is in the code of
 *                         another loaded driver. Input buffer: a McpProbeFind;
 *                         output buffer: a McpProbeFound
 *
 * The two pulse codes run the same code of the driver and differ only in
 * the command byte. The input buffer of the pulse codes, of MCPPROBE_FAULT,
 * of MCPPROBE_FLUSH and of MCPPROBE_FIND starts with MCPPROBE_KEY; without
 * it the call does nothing and returns ERROR_INVALID_PARAMETER. The output
 * buffer of the pulse codes gets a McpProbePulse.
 *
 * When a pulse call with the key returns, it has failed. It returns
 * ERROR_INSUFFICIENT_BUFFER when the output buffer is too small, and
 * ERROR_BUSY when the input buffer of the controller did not become empty;
 * no command was written in these two cases. It returns ERROR_GEN_FAILURE
 * when the command was written and the processor still runs after the wait.
 * A fault call that returns 0 has read the address without a fault, or a
 * debugger has continued it after the fault.
 *
 * MCPPROBE_FLUSH calls _VolFlush for every unit of the mask and returns 0
 * with the results in the McpProbeFlushed. With MCPPROBE_PULSE_AFTER it
 * writes the pulse FEh after that; when such a call returns, the pulse has
 * not reset the processor, the error is ERROR_GEN_FAILURE, and
 * MCPPROBE_FLUSHED reads the results. ERROR_BUSY: another MCPPROBE_FLUSH
 * runs. The guard starts before the first _VolFlush and ends after the
 * last one. A guard with MCPPROBE_GUARD_PULSE writes the pulse FEh when
 * its time is over; any other guard only stores the time.
 *
 * The two hang flags simulate a _VolFlush that hangs. Before the first
 * _VolFlush the driver waits for a semaphore, until MCPPROBE_RELEASE
 * signals it, or runs a loop with the interrupts enabled, which ends
 * after MCPPROBE_SPIN_MS.
 */
#ifndef MCPPROBE_H
#define MCPPROBE_H

#define MCPPROBE_MAGIC       0x5050434DUL   /* "MCPP" */
#define MCPPROBE_VERSION     3UL
#define MCPPROBE_KEY         0x54534552UL   /* "REST" */

#define MCPPROBE_GET         1UL
#define MCPPROBE_PULSE_NONE  2UL
#define MCPPROBE_PULSE_RESET 3UL
#define MCPPROBE_FAULT       4UL
#define MCPPROBE_FLUSH       5UL
#define MCPPROBE_FLUSHED     6UL
#define MCPPROBE_RELEASE     7UL
#define MCPPROBE_MEM         8UL
#define MCPPROBE_FIND        9UL

/* Flags of a McpProbeFlush. */
#define MCPPROBE_PULSE_AFTER 0x01UL     /* the pulse FEh after the last _VolFlush */
#define MCPPROBE_GUARD_PULSE 0x02UL     /* the guard writes the pulse FEh */
#define MCPPROBE_GUARD_ASYNC 0x04UL     /* Set_Async_Time_Out, not Set_Global_Time_Out */
#define MCPPROBE_HANG_WAIT   0x08UL     /* wait for a semaphore before the first _VolFlush */
#define MCPPROBE_HANG_SPIN   0x10UL     /* loop before the first _VolFlush */

#define MCPPROBE_SPIN_MS     10000UL

/* Pages of the reservation of MCPPROBE_MEM; MCP9X.VXD reserves 9 in all. */
#define MCPPROBE_MEM_PAGES   16UL
#define MCPPROBE_MEM_INFO    16
#define MCPPROBE_UNITS       26
#define MCPPROBE_CODE        20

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

typedef struct {
    unsigned long key;          /* MCPPROBE_KEY */
    unsigned long units;        /* bit N: call _VolFlush for unit N (0 = A:) */
    unsigned long flags;
    unsigned long guard_ms;     /* the time of the guard, 0 for no guard */
} McpProbeFlush;

/* The times are milliseconds of the clock of the virtual machine manager. */
typedef struct {
    unsigned long step;         /* 0 = none yet, 1 = hang flag, 2 = _VolFlush, 3 = done */
    unsigned long unit;         /* the unit of the last _VolFlush that has started */
    unsigned long done;         /* bit N: _VolFlush of unit N has returned */
    unsigned long start;        /* when the call started, just before the guard */
    unsigned long total;        /* from there to the end of the last _VolFlush */
    unsigned long guard;        /* 1 when the time-out was accepted */
    unsigned long fired;        /* from there to the callback of the guard, or 0 */
    unsigned long error[MCPPROBE_UNITS];    /* what _VolFlush returned */
    unsigned long ms[MCPPROBE_UNITS];       /* how long it took */
} McpProbeFlushed;

/* Counts of pages. info is the DemandInfoStruc of the Windows 95 DDK, as
 * the service _GetDemandPageInfo fills it in; among its members are
 *
 *   info[1]    physical pages of the memory manager
 *   info[2]    free ones
 *   info[3]    pages that are not locked; the free ones are among them
 *   info[13]   committed pages
 */
typedef struct {
    unsigned long info[MCPPROBE_MEM_INFO];
    unsigned long at;           /* where MCPPROBE_MEM_PAGES pages of the system
                                   arena were reserved and given back, or
                                   0xFFFFFFFF. An address that rises from call to
                                   call shows that reserved pages are not freed */
} McpProbeMem;

/* MCPPROBE_FIND reads a static variable of a loaded driver whose address no
 * file lists: once the driver is loaded, an instruction of the driver that
 * uses the variable holds its address. The caller names the device, where
 * the 4 bytes of that address are (an offset from the device descriptor
 * block, which is in the same object as the code), and the bytes of code
 * before them. */
typedef struct {
    unsigned long key;          /* MCPPROBE_KEY */
    char name[8];               /* the name of the device, padded with blanks */
    long offset;                /* of the address, from the start of the block */
    unsigned char code[MCPPROBE_CODE];  /* the bytes before the address */
    unsigned char mask[MCPPROBE_CODE];  /* 0 where a byte may differ */
} McpProbeFind;

/* step is the last stage that the call reached; the fields of later steps
 * are 0:
 *   0  the service Get_DDB finds no device of that name
 *   1  Get_DDB returned the block, and the code is not in committed pages
 *   2  the code was read and differs from the bytes of the caller
 *   3  the code is the same; the address is not in a committed page
 *   4  value has the 4 bytes at the address
 */
typedef struct {
    unsigned long step;
    unsigned long block;        /* the address of the device descriptor block */
    unsigned long control;      /* its field with the control procedure */
    unsigned long at;           /* the address that the code has */
    unsigned long value;
    unsigned char code[MCPPROBE_CODE];  /* the bytes before the address */
} McpProbeFound;

#endif
