/*
 * VXDCALL - device control calls with wrong parameters for MCP9X.VXD
 * (src/vxd). It is not part of the product.
 *
 * Usage: VXDCALL.EXE outfile [seconds | cseconds | iseconds | rseconds | dseconds |
 *                            uloads | k1 | acase]
 *
 * The program opens the loaded driver by its name, "\\.\MCP9X", and makes
 * the calls of s_cases, s_mem, s_io and s_disk one after the other. It writes one
 * line per call to outfile: "ok" or "WRONG", the name of the case, the error,
 * the byte count and what was expected. The last line is "done", the number of the
 * cases and the number of the wrong ones. The file is flushed after each
 * line and before each call, so when a call stops Windows, the file ends
 * with the name of that call.
 *
 * The buffers are parts of an area with these pages:
 *
 *   0  memory that can be written    2  not committed
 *   1  memory that can only be read  3  memory that can be written
 *
 * KERNEL32 checks the addresses before it calls the driver. It returns
 * the error 87 for memory that the program cannot use, but it passes calls
 * with the address 0 or the address C0001000h of system memory to the driver
 * (measured on Windows 95 retail and Windows 98 SE, docs/TESTING.md,
 * "Wrong calls of the driver"). In s_cases the first letter of the
 * expected error says which of the two returns it: K for KERNEL32, D for
 * the driver.
 *
 * With seconds, the program does not run these calls. One thread commits and
 * decommits page 2 in a loop, while another calls the driver with its
 * output buffer there, in turn for the version and for a read of the BIOS.
 * In some of the calls the page is decommitted after
 * KERNEL32 has checked it; then only the driver can detect that. The last
 * line has the number of the calls that succeeded, that KERNEL32 refused,
 * that the driver refused, and that ended in another way.
 *
 * With cseconds, one thread selects and reads registers of the CMOS memory
 * through the ports 70h and 71h in a loop, while another lets the driver
 * read the register 2Fh in lists of 64 steps. After a thread had run between
 * two steps of a list, another register would be selected. The last line has
 * the number of the lists, of the values that differ from the first one, and
 * of the loops of the other thread.
 *
 * With iseconds, the driver reads the port 20h in lists of 64 steps. In its
 * usual state the first interrupt controller returns there the requests that
 * wait to be served, and bit 0 is the one of the timer. Each list counts in
 * which the bit appeared, and each in which it was cleared again: the processor
 * has then served the timer between two steps. The last line has the number
 * of the lists and these two counts. The program writes to no port.
 *
 * With rseconds, the program reads 64 KB of memory through the driver in a
 * loop. The test ends it with TerminateProcess during that time.
 * With dseconds it reads the first sectors of the first hard disk instead.
 * The last line has the number of the reads, of the errors, of the calls
 * refused with ERROR_BUSY, and of the reads of the disk whose data differs
 * from the first one.
 *
 * With uloads, the driver must not be loaded. The program loads MCP9X.VXD
 * from its own directory that many times. Each time one thread reads memory
 * through the driver, and the other closes the only handle. The last line
 * has the number of the loads, of the reads, of the loads after which the
 * driver was still in memory when the reads had ended, and of the loads after
 * which DeleteFileA with its name did not unload it.
 *
 * With k1, the driver must not be loaded either. The program opens the file,
 * opens the driver by its name and closes the first handle. The last line
 * has the error of a call with the second handle, and whether the driver is
 * still there after the close of that one. The program does not unload it.
 *
 * With acase, the program uses a handle of its own. In the cases a1 to a5
 * it sets the time-out of the reset (MCP9X_IOCTL_RESET_ARM) and does not
 * ask for the reset: the driver has to cancel the time-out when that
 * handle is closed, and only then, and the test watches whether the
 * machine is reset. The cases a6 to a8 are the comparisons. Each case
 * writes a line for each step:
 *
 *   a1  sets the time-out, opens and closes a second handle, and waits
 *       without an end: the time-out resets the machine
 *   a2  sets it, closes the handle and writes "done" 60 s later
 *   a3  sets it and waits without an end; the test ends the program
 *   a4  sets it and ends without a close of the handle
 *   a5  the driver must not be loaded: loads it from the directory of the
 *       program, sets the time-out, closes the handle, so that Windows
 *       unloads the driver, and writes "done" 60 s later
 *   a6  opens the driver, asks for its version and closes the handle; it
 *       sets no time-out
 *   a7  sets the time-out; a second thread asks for the reset through the
 *       same handle, and 5 s later the first thread closes the handle
 *   a8  asks for the reset through a handle of its own, without the
 *       time-out, and writes the error of the call
 */
#include <windows.h>

#include "mcp9x_vxd.h"
#include "vxdid.h"

#define LOADED   "\\\\.\\MCP9X"    /* the driver that is in memory */
#define PAGE     4096UL
#define PAGES    4
#define NO_CHECK 0xFFFFFFFFUL   /* byte count that is not checked */

/* Places of a buffer: an offset into the area, or one of these. */
#define AT_NULL   0x80000000UL
#define AT_LOW    0x80000001UL  /* 00001000h, memory of MS-DOS */
#define AT_SYSTEM 0x80000002UL  /* C0001000h, memory of the system */
#define AT_TOP    0x80000003UL  /* FFFFFFFCh: the end is beyond the last address */
#define NO_COUNT  0x80000004UL  /* the count goes to a variable of the program */

#define RW    0x0100UL          /* in page 0 */
#define RW2   0x0200UL
#define RO    (PAGE + 0x100)    /* in page 1 */
#define NONE  (2 * PAGE + 0x100)
#define RW_RO (PAGE - 4)        /* the last 4 bytes of page 0, then page 1 */
#define RO_NONE (2 * PAGE - 4)
#define NONE_RW (3 * PAGE - 4)
#define LIST  (3 * PAGE + 0x100) /* in page 3; 65 steps fit there */

#define ILEN  sizeof(Mcp9xVxdIn)
#define OLEN  sizeof(Mcp9xVxdVersion)

typedef struct {
    const char *name;
    DWORD code;
    DWORD in, in_size;
    DWORD out, out_size;
    DWORD count;                /* place of the byte count */
    DWORD size_field;           /* first field of the input, 0 = the right one */
    DWORD iface;                /* second field, 0 = the right one */
    DWORD overlapped;           /* 1 = with an OVERLAPPED structure, through a
                                   handle that was opened for such calls */
    DWORD error;                /* expected: D(error of the driver) or K */
} Case;

#define D(error) (error)
#define K        87             /* ERROR_INVALID_PARAMETER of KERNEL32 */

#define GV MCP9X_IOCTL_GET_VERSION

static const Case s_cases[] = {
    { "a right call",               GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 },
    { "a larger output buffer",     GV, RW, ILEN, RW2, 100, NO_COUNT, 0, 0, 0, 0 },
    { "input in read-only memory",  GV, RO, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 },
    { "input over two pages",       GV, RW_RO, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 },
    { "another interface",          GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0x12345678UL, 0, 0 },
    { "control code 100h",       0x100, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(50) },
    { "control code 7FFFFFFFh", 0x7FFFFFFFUL, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(50) },
    { "input size 0",               GV, RW, 0, RW2, OLEN, NO_COUNT, 0, 0, 0, D(87) },
    { "input 1 byte short",         GV, RW, ILEN - 1, RW2, OLEN, NO_COUNT, 0, 0, 0, D(87) },
    { "input 1 byte long",          GV, RW, ILEN + 1, RW2, OLEN, NO_COUNT, 0, 0, 0, D(87) },
    { "wrong size field",           GV, RW, ILEN, RW2, OLEN, NO_COUNT, 12, 0, 0, D(87) },
    { "output size 0",              GV, RW, ILEN, RW2, 0, NO_COUNT, 0, 0, 0, D(122) },
    { "output 1 byte short",        GV, RW, ILEN, RW2, OLEN - 1, NO_COUNT, 0, 0, 0, D(122) },
    { "input at 0",                 GV, AT_NULL, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "output at 0",                GV, RW, ILEN, AT_NULL, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "input below 4 MB",           GV, AT_LOW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output below 4 MB",          GV, RW, ILEN, AT_LOW, OLEN, NO_COUNT, 0, 0, 0, K },
    { "input in system memory",     GV, AT_SYSTEM, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "output in system memory",    GV, RW, ILEN, AT_SYSTEM, OLEN, NO_COUNT, 0, 0, 0, D(998) },
    { "input beyond the last address", GV, AT_TOP, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output beyond the last address", GV, RW, ILEN, AT_TOP, OLEN, NO_COUNT, 0, 0, 0, K },
    { "input not committed",        GV, NONE, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output not committed",       GV, RW, ILEN, NONE, OLEN, NO_COUNT, 0, 0, 0, K },
    { "end of the input not committed", GV, RO_NONE, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, K },
    { "start of the output not committed", GV, RW, ILEN, NONE_RW, OLEN, NO_COUNT, 0, 0, 0, K },
    { "output in read-only memory", GV, RW, ILEN, RO, OLEN, NO_COUNT, 0, 0, 0, K },
    { "end of the output read-only", GV, RW, ILEN, RW_RO, OLEN, NO_COUNT, 0, 0, 0, K },
    { "count in read-only memory",  GV, RW, ILEN, RW2, OLEN, RO, 0, 0, 0, K },
    { "count not committed",        GV, RW, ILEN, RW2, OLEN, NONE, 0, 0, 0, K },
    { "count in system memory",     GV, RW, ILEN, RW2, OLEN, AT_SYSTEM, 0, 0, 0, D(998) },
    { "an overlapped call",         GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 1, D(87) },
    { "a right call at the end",    GV, RW, ILEN, RW2, OLEN, NO_COUNT, 0, 0, 0, 0 }
};

#define CASES ((int)(sizeof(s_cases) / sizeof(s_cases[0])))

/* Calls of the memory codes. The input, a Mcp9xVxdMem, is at RW. No case
   may change memory: a right driver refuses every write. Most cases of a
   write name the address 4F0h, in the area that the BIOS reserves for
   programs. */
typedef struct {
    const char *name;
    DWORD code;
    DWORD addr, len, flags;
    DWORD data;                 /* bytes after the structure in the input */
    DWORD out, out_size;
    DWORD iface;                /* 0 = the right one */
    DWORD error;                /* as in Case; 0 = the count is out_size */
} MemCase;

#define INFO  MCP9X_IOCTL_PHYS_INFO
#define READ  MCP9X_IOCTL_PHYS_READ
#define WRITE MCP9X_IOCTL_PHYS_WRITE
#define KERN  MCP9X_IOCTL_KERN_READ
#define BIOS  0x000F0000UL
#define FREE  0x000004F0UL
#define VMM   0xC0001000UL

static const MemCase s_mem[] = {
    { "info",                       INFO, 0x200000UL, 1, 0, 0, RW2, 4, 0, 0 },
    { "info, 3 bytes of output",    INFO, 0x200000UL, 1, 0, 0, RW2, 3, 0, D(122) },
    { "read of the BIOS",           READ, BIOS, 16, 0, 0, RW2, 16, 0, 0 },
    { "read, another interface",    READ, BIOS, 16, 0, 0, RW2, 16, 0x12345678UL, D(1306) },
    { "read of 0 bytes",            READ, BIOS, 0, 0, 0, RW2, 16, 0, D(87) },
    { "read of 10001h bytes",       READ, BIOS, MCP9X_MEM_MAX + 1, 0, 0, RW2, 16, 0, D(87) },
    { "read of FFFFFFFFh bytes",    READ, 1, 0xFFFFFFFFUL, 0, 0, RW2, 16, 0, D(87) },
    { "read past the last address", READ, 0xFFFFFFFFUL, 2, 1, 0, RW2, 16, 0, D(87) },
    { "read with the flag 2",       READ, BIOS, 16, 2, 0, RW2, 16, 0, D(87) },
    { "read with bytes after the input", READ, BIOS, 16, 0, 1, RW2, 16, 0, D(87) },
    { "read, output 1 byte short",  READ, BIOS, 16, 0, 0, RW2, 15, 0, D(122) },
    { "read, output at 0",          READ, BIOS, 16, 0, 0, AT_NULL, 16, 0, D(998) },
    { "read, output in system memory", READ, BIOS, 16, 0, 0, AT_SYSTEM, 16, 0, D(998) },
    { "read, output in read-only memory", READ, BIOS, 16, 0, 0, RO, 16, 0, K },
    { "read, output not committed", READ, BIOS, 16, 0, 0, NONE, 16, 0, K },
    { "read of device memory",      READ, 0xA0000UL, 1, 0, 0, RW2, 1, 0, D(487) },
    { "write, 1 byte of data missing", WRITE, FREE, 16, 0, 15, RW2, 0, 0, D(87) },
    { "write, 1 byte too much",     WRITE, FREE, 16, 0, 17, RW2, 0, 0, D(87) },
    { "write without data",         WRITE, FREE, 16, 0, 0, RW2, 0, 0, D(87) },
    { "write of 0 bytes",           WRITE, FREE, 0, 0, 0, RW2, 0, 0, D(87) },
    { "write with the flag 1",      WRITE, FREE, 16, 1, 16, RW2, 0, 0, D(87) },
    { "write past the last address", WRITE, 0xFFFFFFFFUL, 2, 0, 2, RW2, 0, 0, D(87) },
    { "read of the VMM",            KERN, VMM, 16, 0, 0, RW2, 16, 0, 0 },
    { "read below the system",      KERN, 0xBFFFFFFFUL, 1, 0, 0, RW2, 1, 0, D(87) },
    { "read of the system with the flag 1", KERN, VMM, 16, 1, 0, RW2, 16, 0, D(87) },
    { "read of a page without memory", KERN, 0xFFFFF000UL, 1, 0, 0, RW2, 1, 0, D(998) },
    { "read of the BIOS at the end", READ, BIOS, 16, 0, 0, RW2, 16, 0, 0 }
};

#define MEM_CASES ((int)(sizeof(s_mem) / sizeof(s_mem[0])))

/* Calls with a list of port steps, at LIST. Every step uses port 80h, the
   port for the codes of the BIOS self-test, in a list without a wrong
   field. The wrong field is in the last step. */
typedef struct {
    const char *name;
    DWORD count;                /* the field of the structure */
    DWORD steps;                /* that follow in the input */
    DWORD op, port, width;      /* of the last step */
    DWORD out, out_size;
    DWORD iface;                /* 0 = the right one */
    DWORD error;                /* as in Case; 0 = the count is out_size */
} IoCase;

#define POST 0x80UL

static const IoCase s_io[] = {
    { "ports, one read",            1, 1, MCP9X_IO_IN, POST, 1, RW2, 4, 0, 0 },
    { "ports, 64 steps",            64, 64, MCP9X_IO_OUT, POST, 1, RW2, 256, 0, 0 },
    { "ports, another interface",   1, 1, MCP9X_IO_IN, POST, 1, RW2, 4, 0x12345678UL, D(1306) },
    { "ports, 0 steps",             0, 0, MCP9X_IO_IN, POST, 1, RW2, 4, 0, D(87) },
    { "ports, 65 steps",            65, 65, MCP9X_IO_IN, POST, 1, RW2, 260, 0, D(87) },
    { "ports, 1 step missing",      3, 2, MCP9X_IO_IN, POST, 1, RW2, 12, 0, D(87) },
    { "ports, 1 step too much",     1, 2, MCP9X_IO_IN, POST, 1, RW2, 4, 0, D(87) },
    { "ports, 10000001h steps",     0x10000001UL, 1, MCP9X_IO_IN, POST, 1, RW2, 4, 0, D(87) },
    { "ports, operation 2",         2, 2, 2, POST, 1, RW2, 8, 0, D(87) },
    { "ports, width 3",             2, 2, MCP9X_IO_IN, POST, 3, RW2, 8, 0, D(87) },
    { "ports, port 10000h",         2, 2, MCP9X_IO_IN, 0x10000UL, 1, RW2, 8, 0, D(87) },
    { "ports, 2 bytes at FFFFh",    2, 2, MCP9X_IO_IN, 0xFFFFUL, 2, RW2, 8, 0, D(87) },
    { "ports, output 1 byte short", 2, 2, MCP9X_IO_IN, POST, 1, RW2, 7, 0, D(122) },
    { "ports, output at 0",         1, 1, MCP9X_IO_IN, POST, 1, AT_NULL, 4, 0, D(998) },
    { "ports, output in system memory", 1, 1, MCP9X_IO_IN, POST, 1, AT_SYSTEM, 4, 0, D(998) },
    { "ports, output in read-only memory", 1, 1, MCP9X_IO_IN, POST, 1, RO, 4, 0, K }
};

#define IO_CASES ((int)(sizeof(s_io) / sizeof(s_io[0])))

static HANDLE s_out;
static HANDLE s_driver;
static HANDLE s_driver_ov;      /* opened with FILE_FLAG_OVERLAPPED */
static char  *s_area;

static void put(const char *text)
{
    DWORD written;

    WriteFile(s_out, text, (DWORD)lstrlenA(text), &written, NULL);
    FlushFileBuffers(s_out);
}

static void *place(DWORD at)
{
    switch (at) {
    case AT_NULL:   return NULL;
    case AT_LOW:    return (void *)0x00001000UL;
    case AT_SYSTEM: return (void *)0xC0001000UL;
    case AT_TOP:    return (void *)0xFFFFFFFCUL;
    }
    return s_area + at;
}

/* Page 1 is writable while the inputs are written. */
static void write_inputs(DWORD size_field, DWORD iface)
{
    static const DWORD at[] = { RW, RO, RW_RO };
    DWORD old;
    int i;

    VirtualProtect(s_area + PAGE, PAGE, PAGE_READWRITE, &old);
    for (i = 0; i < 3; i++) {
        Mcp9xVxdIn *in = (Mcp9xVxdIn *)(s_area + at[i]);

        in->size = size_field;
        in->iface = iface;
    }
    /* Writes the first field of the input that ends in page 2. */
    *(DWORD *)(s_area + RO_NONE) = size_field;
    VirtualProtect(s_area + PAGE, PAGE, PAGE_READONLY, &old);
}

/* A function with _try saves only the registers that its own code changes
   (docs/TESTING.md, "`_try` and `_except` of Open Watcom"). */
void seh_regs(void);
#pragma aux seh_regs = "nop" modify [ebx ecx edx esi edi];

/* Returns the error of the call, or C0000005h for any exception that a DLL
   of Windows raised in this program. */
static DWORD call(const Case *c, DWORD *count, OVERLAPPED *overlapped)
{
    DWORD err;

    seh_regs();
    _try {
        SetLastError(0);
        err = DeviceIoControl(overlapped ? s_driver_ov : s_driver, c->code, place(c->in),
                              c->in_size, place(c->out), c->out_size, count, overlapped)
                  ? 0
                  : GetLastError();
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        err = 0xC0000005UL;
    }
    return err;
}

/* Returns 1 when the result is the expected one. */
static int run(const Case *c)
{
    const Mcp9xVxdVersion *v = (const Mcp9xVxdVersion *)place(c->out);
    DWORD own = 0xAAAAAAAAUL;
    DWORD *count = c->count == NO_COUNT ? &own : (DWORD *)place(c->count);
    OVERLAPPED overlapped;
    char text[256];
    DWORD err;
    int right;

    write_inputs(c->size_field ? c->size_field : ILEN, c->iface ? c->iface : MCP9X_VXD_INTERFACE);
    ZeroMemory(s_area + RW2, 0x200);
    ZeroMemory(&overlapped, sizeof(overlapped));
    overlapped.hEvent = CreateEventA(NULL, TRUE, FALSE, NULL);
    put(c->name);
    err = call(c, count, c->overlapped ? &overlapped : NULL);
    right = err == c->error;
    if (right && err == 0) {
        right = own == OLEN && v->size == OLEN && v->iface == MCP9X_VXD_INTERFACE &&
                v->version == MCP9X_DAEMON_VERSION;
    }
    wsprintfA(text, ": %s, error %lu (%lu expected), count %08lX\r\n",
              (LPSTR)(right ? "ok" : "WRONG"), err, c->error, own);
    put(text);
    CloseHandle(overlapped.hEvent);
    return right;
}

/* The same for a call of s_mem. */
static int run_mem(const MemCase *m)
{
    Mcp9xVxdMem *in = (Mcp9xVxdMem *)(s_area + RW);
    DWORD own = 0xAAAAAAAAUL;
    char text[256];
    DWORD err;
    Case c;
    int right;

    ZeroMemory(s_area + RW, 0x300);
    in->head.size = sizeof(*in);
    in->head.iface = m->iface ? m->iface : MCP9X_VXD_INTERFACE;
    in->addr = m->addr;
    in->len = m->len;
    in->flags = m->flags;
    ZeroMemory(&c, sizeof(c));
    c.code = m->code;
    c.in = RW;
    c.in_size = sizeof(*in) + m->data;
    c.out = m->out;
    c.out_size = m->out_size;
    put(m->name);
    err = call(&c, &own, NULL);
    right = err == m->error && (err != 0 || own == m->out_size);
    wsprintfA(text, ": %s, error %lu (%lu expected), count %08lX\r\n",
              (LPSTR)(right ? "ok" : "WRONG"), err, m->error, own);
    put(text);
    return right;
}

/* Calls for hard disks and volumes. No call writes a sector; the flush of C:
   makes Windows write its cached data. */
typedef struct {
    const char *name;
    DWORD code;
    DWORD disk, lba, count;
    DWORD data;                 /* bytes after the structure in the input */
    DWORD out, out_size;
    DWORD iface;                /* 0 = the right one */
    DWORD error;                /* as in Case; 0 = the count is out_size */
} DiskCase;

#define DINFO MCP9X_IOCTL_DISK_INFO
#define DREAD MCP9X_IOCTL_DISK_READ
#define FLUSH MCP9X_IOCTL_VOL_FLUSH     /* `disk` is the unit, 0 for A: */
#define TOP   0xFFFFFFFFUL

static const DiskCase s_disk[] = {
    { "disk, info",                 DINFO, 0, 0, 0, 0, RW2, 24, 0, 0 },
    { "disk, info of disk 127",     DINFO, 127, 0, 0, 0, RW2, 24, 0, D(20) },
    { "disk, info of disk 128",     DINFO, 128, 0, 0, 0, RW2, 24, 0, D(87) },
    { "disk, info with a sector",   DINFO, 0, 1, 0, 0, RW2, 24, 0, D(87) },
    { "disk, info with a count",    DINFO, 0, 0, 1, 0, RW2, 24, 0, D(87) },
    { "disk, info, 23 bytes of output", DINFO, 0, 0, 0, 0, RW2, 23, 0, D(122) },
    { "disk, read of 1 sector",     DREAD, 0, 0, 1, 0, RW2, 512, 0, 0 },
    { "disk, read of 7 sectors",    DREAD, 0, 60, 7, 0, RW2, 3584, 0, 0 },
    { "disk, another interface",    DREAD, 0, 0, 1, 0, RW2, 512, 0x12345678UL, D(1306) },
    { "disk, read of 8 sectors",    DREAD, 0, 0, 8, 0, RW2, 4096, 0, D(87) },
    { "disk, read of 0 sectors",    DREAD, 0, 0, 0, 0, RW2, 512, 0, D(87) },
    { "disk, read of FFFFFFFFh sectors", DREAD, 0, 0, TOP, 0, RW2, 512, 0, D(87) },
    { "disk, read of the sector FFFFFFFFh", DREAD, 0, TOP, 1, 0, RW2, 512, 0, D(27) },
    { "disk, read past the sector FFFFFFFFh", DREAD, 0, TOP - 3, 7, 0, RW2, 3584, 0, D(27) },
    { "disk, read of disk 127",     DREAD, 127, 0, 1, 0, RW2, 512, 0, D(20) },
    { "disk, read of disk FFFFFFFFh", DREAD, TOP, 0, 1, 0, RW2, 512, 0, D(87) },
    { "disk, read with a byte after the input", DREAD, 0, 0, 1, 1, RW2, 512, 0, D(87) },
    { "disk, output 1 byte short",  DREAD, 0, 0, 1, 0, RW2, 511, 0, D(122) },
    { "disk, output at 0",          DREAD, 0, 0, 1, 0, AT_NULL, 512, 0, D(998) },
    { "disk, output in system memory", DREAD, 0, 0, 1, 0, AT_SYSTEM, 512, 0, D(998) },
    { "disk, output in read-only memory", DREAD, 0, 0, 1, 0, RO, 512, 0, K },
    { "disk, output not committed", DREAD, 0, 0, 1, 0, NONE, 512, 0, K },
    { "volume, flush of C:",        FLUSH, 2, 0, 0, 0, AT_NULL, 0, 0, 0 },
    { "volume, flush of a drive that does not exist", FLUSH, 25, 0, 0, 0, AT_NULL, 0, 0, D(15) },
    { "volume, flush of unit 26",   FLUSH, 26, 0, 0, 0, AT_NULL, 0, 0, D(87) },
    { "volume, flush with a byte after the input", FLUSH, 2, 0, 0, 1, AT_NULL, 0, 0, D(87) },
    { "volume, another interface",  FLUSH, 2, 0, 0, 0, AT_NULL, 0, 0x12345678UL, D(1306) },
    { "disk, a right read at the end", DREAD, 0, 0, 1, 0, RW2, 512, 0, 0 }
};

#define DISK_CASES ((int)(sizeof(s_disk) / sizeof(s_disk[0])))

static int run_disk(const DiskCase *d)
{
    Mcp9xVxdDisk *in = (Mcp9xVxdDisk *)(s_area + RW);
    DWORD size = d->code == FLUSH ? sizeof(Mcp9xVxdVolume) : sizeof(*in);
    DWORD own = 0xAAAAAAAAUL;
    char text[256];
    DWORD err;
    Case c;
    int right;

    ZeroMemory(s_area + RW, 0x300);
    in->head.size = size;
    in->head.iface = d->iface ? d->iface : MCP9X_VXD_INTERFACE;
    in->disk = d->disk;
    in->lba = d->lba;
    in->count = d->count;
    ZeroMemory(&c, sizeof(c));
    c.code = d->code;
    c.in = RW;
    c.in_size = size + d->data;
    c.out = d->out;
    c.out_size = d->out_size;
    put(d->name);
    err = call(&c, &own, NULL);
    right = err == d->error && (err != 0 || own == d->out_size);
    wsprintfA(text, ": %s, error %lu (%lu expected), count %08lX\r\n",
              (LPSTR)(right ? "ok" : "WRONG"), err, d->error, own);
    put(text);
    return right;
}


/* Writes a list at LIST: the structure and `steps` steps that read port 80h. */
static Mcp9xVxdStep *write_list(DWORD count, DWORD steps, DWORD iface)
{
    Mcp9xVxdIo *in = (Mcp9xVxdIo *)(s_area + LIST);
    Mcp9xVxdStep *step = (Mcp9xVxdStep *)(in + 1);
    DWORD i;

    in->head.size = sizeof(*in);
    in->head.iface = iface;
    in->count = count;
    for (i = 0; i < steps; i++) {
        step[i].op = MCP9X_IO_IN;
        step[i].port = POST;
        step[i].width = 1;
        step[i].value = 0;
    }
    return step;
}

/* The same for a call of s_io. */
static int run_io(const IoCase *m)
{
    Mcp9xVxdStep *step = write_list(m->count, m->steps, m->iface ? m->iface : MCP9X_VXD_INTERFACE);
    DWORD own = 0xAAAAAAAAUL;
    char text[256];
    DWORD err;
    Case c;
    int right;

    if (m->steps) {
        step += m->steps - 1;
        step->op = m->op;
        step->port = m->port;
        step->width = m->width;
    }
    ZeroMemory(&c, sizeof(c));
    c.code = MCP9X_IOCTL_IO_SEQ;
    c.in = LIST;
    c.in_size = sizeof(Mcp9xVxdIo) + m->steps * sizeof(*step);
    c.out = m->out;
    c.out_size = m->out_size;
    put(m->name);
    err = call(&c, &own, NULL);
    right = err == m->error && (err != 0 || own == m->out_size);
    wsprintfA(text, ": %s, error %lu (%lu expected), count %08lX\r\n",
              (LPSTR)(right ? "ok" : "WRONG"), err, m->error, own);
    put(text);
    return right;
}

static volatile LONG s_end;

static DWORD WINAPI commit_and_decommit(LPVOID arg)
{
    (void)arg;
    while (!s_end) {
        /* cppcheck-suppress leakReturnValNotUsed */
        VirtualAlloc(s_area + 2 * PAGE, PAGE, MEM_COMMIT, PAGE_READWRITE);
        Sleep(0);
        VirtualFree(s_area + 2 * PAGE, PAGE, MEM_DECOMMIT);
        Sleep(0);
    }
    return 0;
}

/* Writes the input of a read of physical memory at LIST. */
static void write_read(DWORD addr, DWORD len)
{
    Mcp9xVxdMem *in = (Mcp9xVxdMem *)(s_area + LIST);

    in->head.size = sizeof(*in);
    in->head.iface = MCP9X_VXD_INTERFACE;
    in->addr = addr;
    in->len = len;
    in->flags = 0;
}

static BOOL same(const char *a, const char *b, DWORD len)
{
    while (len && *a == *b) {
        a++;
        b++;
        len--;
    }
    return !len;
}

/* mode is 'r' for memory or 'd' for the first sectors of the first disk.
   Writes a line after the first read, so that a test knows that the loop
   runs. ERROR_BUSY is counted apart: another program had the driver then. */
static void read_loop(DWORD seconds, char mode)
{
    Mcp9xVxdDisk disk;
    char *to = VirtualAlloc(NULL, 2 * MCP9X_MEM_MAX, MEM_COMMIT, PAGE_READWRITE);
    char *first;
    DWORD start = GetTickCount();
    DWORD calls = 0, refused = 0, errors = 0, wrong = 0, got;
    char text[120];

    if (!to) {
        put("no memory\r\n");
        return;
    }
    first = to + MCP9X_MEM_MAX;
    write_read(0x00200000UL, MCP9X_MEM_MAX);
    disk.head.size = sizeof(disk);
    disk.head.iface = MCP9X_VXD_INTERFACE;
    disk.disk = 0;
    disk.lba = 0;
    disk.count = MCP9X_DISK_SECTORS_MAX;
    while (GetTickCount() - start < seconds * 1000) {
        BOOL done;

        if (mode == 'd') {
            done = DeviceIoControl(s_driver, MCP9X_IOCTL_DISK_READ, &disk, sizeof(disk), to,
                                   MCP9X_DISK_SECTORS_MAX * MCP9X_DISK_SECTOR, &got, NULL);
        } else {
            done = DeviceIoControl(s_driver, READ, s_area + LIST, sizeof(Mcp9xVxdMem), to,
                                   MCP9X_MEM_MAX, &got, NULL);
        }
        if (!done) {
            if (GetLastError() == ERROR_BUSY) {
                refused++;
            } else {
                errors++;
            }
            continue;
        }
        if (!calls) {
            put("reading\r\n");
        }
        if (mode == 'd') {
            if (!calls) {
                CopyMemory(first, to, got);
            }
            wrong += !same(first, to, got);
        }
        calls++;
    }
    wsprintfA(text, "done, reads: %lu, refused: %lu, errors: %lu, wrong: %lu\r\n", calls, refused,
              errors, wrong);
    put(text);
}

static volatile LONG s_reads;

static DWORD WINAPI read_until_closed(LPVOID to)
{
    DWORD got;

    while (DeviceIoControl(s_driver, READ, s_area + LIST, sizeof(Mcp9xVxdMem), to,
                           MCP9X_MEM_MAX, &got, NULL)) {
        s_reads++;
    }
    return 0;
}

static int is_loaded(void);
static HANDLE load(void);

static DWORD WINAPI ask_for_reset(void *arg)
{
    Mcp9xVxdIn in;
    DWORD got, err = 0;
    char text[80];

    in.size = sizeof(in);
    in.iface = MCP9X_VXD_INTERFACE;
    if (!DeviceIoControl((HANDLE)arg, MCP9X_IOCTL_RESET, &in, sizeof(in), NULL, 0, &got, NULL)) {
        err = GetLastError();
    }
    wsprintfA(text, "reset: returned, error %lu\r\n", err);
    put(text);
    return 0;
}

/* The cases of the time-out of the reset (acase). */
static void arm_case(DWORD number)
{
    Mcp9xVxdVersion v;
    Mcp9xVxdIn in;
    HANDLE driver, second;
    DWORD got, err = 0;
    char text[160];

    driver = number == 5 ? load() : CreateFileA(LOADED, 0, 0, NULL, 0, 0, NULL);
    if (driver == INVALID_HANDLE_VALUE) {
        wsprintfA(text, "not opened, error %lu\r\n", GetLastError());
        put(text);
        return;
    }
    in.size = sizeof(in);
    in.iface = MCP9X_VXD_INTERFACE;
    if (number == 6) {
        if (!DeviceIoControl(driver, GV, &in, sizeof(in), &v, sizeof(v), &got, NULL)) {
            err = GetLastError();
        }
        CloseHandle(driver);
        wsprintfA(text, "done, version: error %lu\r\n", err);
        put(text);
        return;
    }
    if (number == 8) {
        ask_for_reset(driver);
        CloseHandle(driver);
        return;
    }
    if (!DeviceIoControl(driver, MCP9X_IOCTL_RESET_ARM, &in, sizeof(in), NULL, 0, &got, NULL)) {
        err = GetLastError();
    }
    wsprintfA(text, "time-out set, error %lu\r\n", err);
    put(text);
    if (number == 1) {
        second = CreateFileA(LOADED, 0, 0, NULL, 0, 0, NULL);
        err = second == INVALID_HANDLE_VALUE ? GetLastError() : 0;
        if (!err) {
            CloseHandle(second);
        }
        wsprintfA(text, "second handle opened and closed, error %lu\r\n", err);
        put(text);
    }
    if (number == 1 || number == 3) {
        Sleep(INFINITE);
    }
    if (number == 7) {
        DWORD id;
        BOOL closed;

        /* The thread runs until the reset, and the program does not end
           before it: the handle of the thread is not kept. */
        /* cppcheck-suppress leakReturnValNotUsed */
        if (!CreateThread(NULL, 0, ask_for_reset, driver, 0, &id)) {
            put("no second thread\r\n");
            return;
        }
        Sleep(5000);
        put("closes the handle during the reset\r\n");
        closed = CloseHandle(driver);
        wsprintfA(text, "handle closed: %d, error %lu\r\n", closed, closed ? 0 : GetLastError());
        put(text);
        Sleep(INFINITE);
    }
    if (number == 4) {
        put("ends without a close\r\n");
        ExitProcess(0);
    }
    /* The case that closes the handle during the reset does not get here:
       its Sleep(INFINITE) does not return. */
    /* cppcheck-suppress doubleFree */
    CloseHandle(driver);
    wsprintfA(text, "handle closed, driver in memory: %d\r\n", is_loaded());
    put(text);
    Sleep(60000);
    put("done, 60 s after the close\r\n");
}

static int is_loaded(void)
{
    HANDLE h = CreateFileA(LOADED, 0, 0, NULL, 0, 0, NULL);

    if (h == INVALID_HANDLE_VALUE) {
        return 0;
    }
    CloseHandle(h);
    return 1;
}

static HANDLE load(void)
{
    char path[MAX_PATH + 24] = "\\\\.\\";
    char *p;

    GetModuleFileNameA(NULL, path + 4, MAX_PATH);
    for (p = path + lstrlenA(path); p[-1] != '\\'; p--) {
        /* the start of the file name */
    }
    lstrcpyA(p, "MCP9X.VXD");
    return CreateFileA(path, 0, 0, NULL, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, NULL);
}

static void two_handles(void)
{
    Mcp9xVxdVersion v;
    Mcp9xVxdIn in;
    HANDLE second;
    DWORD got, err = 0;
    char text[160];

    s_driver = load();
    second = CreateFileA(LOADED, 0, 0, NULL, 0, 0, NULL);
    if (s_driver == INVALID_HANDLE_VALUE || second == INVALID_HANDLE_VALUE) {
        wsprintfA(text, "done, not opened, error %lu\r\n", GetLastError());
        put(text);
        return;
    }
    CloseHandle(s_driver);
    in.size = sizeof(in);
    in.iface = MCP9X_VXD_INTERFACE;
    if (!DeviceIoControl(second, GV, &in, sizeof(in), &v, sizeof(v), &got, NULL)) {
        err = GetLastError();
    }
    CloseHandle(second);
    wsprintfA(text, "done, second handle: error %lu, driver in memory: %d\r\n", err, is_loaded());
    put(text);
}

static void unload_loop(DWORD loads)
{
    char *to = VirtualAlloc(NULL, MCP9X_MEM_MAX, MEM_COMMIT, PAGE_READWRITE);
    DWORD kept = 0, stuck = 0, n, id;
    char text[160];
    HANDLE thread;

    write_read(0x00200000UL, MCP9X_MEM_MAX);
    for (n = 0; n < loads && to; n++) {
        s_driver = load();
        if (s_driver == INVALID_HANDLE_VALUE) {
            break;
        }
        thread = CreateThread(NULL, 0, read_until_closed, to, 0, &id);
        if (!thread) {
            break;
        }
        Sleep(20 + n % 30);
        CloseHandle(s_driver);
        WaitForSingleObject(thread, INFINITE);
        CloseHandle(thread);
        kept += is_loaded();
        DeleteFileA(LOADED);
        stuck += is_loaded();
    }
    wsprintfA(text, "done, unloads: %lu of %lu loads, %ld reads, %lu kept, %lu stuck, error %lu\r\n",
              n, loads, s_reads, kept, stuck, n < loads ? GetLastError() : 0);
    put(text);
}

static void race(DWORD seconds)
{
    static const Case cases[] = {
        { "race", GV, RW, ILEN, NONE, OLEN, NO_COUNT, 0, 0, 0, 0 },
        { "race", READ, LIST, sizeof(Mcp9xVxdMem), NONE, 16, NO_COUNT, 0, 0, 0, 0 }
    };
    DWORD good = 0, windows = 0, driver = 0, other = 0, last = 0, calls = 0;
    DWORD start = GetTickCount();
    char text[160];
    HANDLE thread;
    DWORD id;

    write_inputs(ILEN, MCP9X_VXD_INTERFACE);
    write_read(BIOS, 16);
    thread = CreateThread(NULL, 0, commit_and_decommit, NULL, 0, &id);
    if (!thread) {
        put("no thread\r\n");
        return;
    }
    while (GetTickCount() - start < seconds * 1000) {
        DWORD count = 0;
        DWORD err = call(&cases[calls++ & 1], &count, NULL);

        if (err == 0) {
            good++;
        } else if (err == K) {
            windows++;
        } else if (err == 998) {
            driver++;
        } else {
            other++;
            last = err;
        }
    }
    s_end = 1;
    WaitForSingleObject(thread, INFINITE);
    CloseHandle(thread);
    wsprintfA(text, "done, race: %lu succeeded, %lu refused by KERNEL32, %lu by the driver, "
                    "%lu other (last %08lX)\r\n", good, windows, driver, other, last);
    put(text);
}

#define REQUESTS    0x20UL      /* a read of the first interrupt controller */
#define TIMER       1UL         /* its interrupt 0 */
#define CMOS_INDEX  0x70UL
#define CMOS_DATA   0x71UL
#define CMOS_SUM    0x2F        /* the low byte of the checksum of the BIOS */
#define CMOS_OTHER  0x0D        /* a status register; bit 7 is set */

/* Selects a register of the CMOS memory and reads it. */
DWORD cmos_read(DWORD index);
#pragma aux cmos_read = "out 70h,al" "in al,71h" "and eax,0FFh" parm [eax] value [eax] modify exact [eax];

static volatile LONG s_loops;

static DWORD WINAPI select_other(LPVOID arg)
{
    (void)arg;
    while (!s_end) {
        cmos_read(CMOS_OTHER);
        s_loops++;
    }
    return 0;
}

/* The call for the list that write_list() has written with the largest
   number of steps. */
static void longest_list(Case *c)
{
    ZeroMemory(c, sizeof(*c));
    c->code = MCP9X_IOCTL_IO_SEQ;
    c->in = LIST;
    c->in_size = sizeof(Mcp9xVxdIo) + MCP9X_IO_STEPS_MAX * sizeof(Mcp9xVxdStep);
    c->out = RW2;
    c->out_size = MCP9X_IO_STEPS_MAX * sizeof(DWORD);
}

/* Looks for a timer interrupt that was served during a list. */
static void timer_race(DWORD seconds)
{
    const DWORD *values = (const DWORD *)(s_area + RW2);
    DWORD lists = 0, errors = 0, came = 0, served = 0;
    DWORD start = GetTickCount();
    Mcp9xVxdStep *step;
    char text[160];
    Case c;
    int i;

    step = write_list(MCP9X_IO_STEPS_MAX, MCP9X_IO_STEPS_MAX, MCP9X_VXD_INTERFACE);
    for (i = 0; i < MCP9X_IO_STEPS_MAX; i++) {
        step[i].port = REQUESTS;
    }
    longest_list(&c);
    while (GetTickCount() - start < seconds * 1000) {
        DWORD count = 0;
        int up = 0;
        int down = 0;

        if (call(&c, &count, NULL)) {
            errors++;
            continue;
        }
        lists++;
        for (i = 1; i < MCP9X_IO_STEPS_MAX; i++) {
            up |= !(values[i - 1] & TIMER) && (values[i] & TIMER);
            down |= (values[i - 1] & TIMER) && !(values[i] & TIMER);
        }
        came += up;
        served += down;
    }
    wsprintfA(text, "done, timer: %lu lists, %lu errors, %lu requests, %lu served\r\n", lists,
              errors, came, served);
    put(text);
}

static void cmos_race(DWORD seconds)
{
    const DWORD *values = (const DWORD *)(s_area + RW2);
    DWORD lists = 0, wrong = 0, errors = 0;
    DWORD right = cmos_read(CMOS_SUM);
    DWORD start = GetTickCount();
    Mcp9xVxdStep *step;
    char text[160];
    HANDLE thread;
    DWORD id;
    Case c;
    int i;

    step = write_list(MCP9X_IO_STEPS_MAX, MCP9X_IO_STEPS_MAX, MCP9X_VXD_INTERFACE);
    for (i = 0; i < MCP9X_IO_STEPS_MAX; i += 2) {
        step[i].op = MCP9X_IO_OUT;
        step[i].port = CMOS_INDEX;
        step[i].value = CMOS_SUM;
        step[i + 1].port = CMOS_DATA;
    }
    longest_list(&c);
    thread = CreateThread(NULL, 0, select_other, NULL, 0, &id);
    if (!thread) {
        put("no thread\r\n");
        return;
    }
    while (GetTickCount() - start < seconds * 1000) {
        DWORD count = 0;

        if (call(&c, &count, NULL)) {
            errors++;
            continue;
        }
        lists++;
        for (i = 1; i < MCP9X_IO_STEPS_MAX; i += 2) {
            wrong += values[i] != right;
        }
    }
    s_end = 1;
    WaitForSingleObject(thread, INFINITE);
    CloseHandle(thread);
    wsprintfA(text, "done, ports: %lu lists, %lu errors, %lu wrong values, register %02lX, "
                    "%ld loops\r\n", lists, errors, wrong, right, s_loops);
    put(text);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char text[80];
    DWORD seconds = 0;
    char mode = 0;
    int wrong = 0;
    char *p;
    int i;

    (void)inst;
    (void)prev;
    (void)show;
    for (p = cmd; *p && *p != ' '; p++) {
        /* the end of the file name */
    }
    if (*p) {
        *p++ = '\0';
        if (*p == 'a' || *p == 'c' || *p == 'd' || *p == 'i' || *p == 'k' || *p == 'r' ||
            *p == 'u') {
            mode = *p++;
        }
        for (; *p >= '0' && *p <= '9'; p++) {
            seconds = seconds * 10 + (DWORD)(*p - '0');
        }
    }
    s_out = CreateFileA(cmd, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    s_area = VirtualAlloc(NULL, PAGES * PAGE, MEM_RESERVE, PAGE_READWRITE);
    /* Commits the pages 0, 1 and 3 of the reserved area. */
    if (!s_area ||
        /* cppcheck-suppress leakReturnValNotUsed */
        !VirtualAlloc(s_area, 2 * PAGE, MEM_COMMIT, PAGE_READWRITE) ||
        /* cppcheck-suppress leakReturnValNotUsed */
        !VirtualAlloc(s_area + 3 * PAGE, PAGE, MEM_COMMIT, PAGE_READWRITE)) {
        put("no memory\r\n");
        return 2;
    }
    if (mode == 'u') {
        unload_loop(seconds);
        return 0;
    }
    if (mode == 'k') {
        two_handles();
        return 0;
    }
    if (mode == 'a') {
        arm_case(seconds);
        return 0;
    }
    s_driver = CreateFileA(LOADED, 0, 0, NULL, 0, 0, NULL);
    if (s_driver == INVALID_HANDLE_VALUE) {
        wsprintfA(text, "the driver is not loaded, error %lu\r\n", GetLastError());
        put(text);
        return 2;
    }
    if (seconds) {
        if (mode == 'c') {
            cmos_race(seconds);
        } else if (mode == 'i') {
            timer_race(seconds);
        } else if (mode == 'r' || mode == 'd') {
            read_loop(seconds, mode);
        } else {
            race(seconds);
        }
        return 0;
    }
    s_driver_ov = CreateFileA(LOADED, 0, 0, NULL, 0, FILE_FLAG_OVERLAPPED, NULL);
    for (i = 0; i < CASES; i++) {
        if (!run(&s_cases[i])) {
            wrong++;
        }
    }
    for (i = 0; i < MEM_CASES; i++) {
        if (!run_mem(&s_mem[i])) {
            wrong++;
        }
    }
    for (i = 0; i < IO_CASES; i++) {
        if (!run_io(&s_io[i])) {
            wrong++;
        }
    }
    for (i = 0; i < DISK_CASES; i++) {
        if (!run_disk(&s_disk[i])) {
            wrong++;
        }
    }
    CloseHandle(s_driver_ov);
    CloseHandle(s_driver);
    wsprintfA(text, "done, %d cases, %d wrong\r\n", CASES + MEM_CASES + IO_CASES + DISK_CASES,
              wrong);
    put(text);
    CloseHandle(s_out);
    return wrong ? 1 : 0;
}
