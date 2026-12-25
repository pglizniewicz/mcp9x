/*
 * ioctl.h - the checks of a device control call that need no service of
 * Windows. The code is plain C and is tested on the host.
 */
#ifndef MCP9X_IOCTL_H
#define MCP9X_IOCTL_H

#include "types.h"
#include "mcp9x_vxd.h"

/* The parameters of a device control call, in the order that the Windows
   95 DDK declares (DIOCParams). Addresses are linear addresses. */
typedef struct {
    u32 internal1;
    u32 vm;
    u32 internal2;
    u32 code;
    u32 in_buf;
    u32 in_size;
    u32 out_buf;
    u32 out_size;
    u32 returned;           /* where the byte count goes, or 0 */
    u32 overlapped;
    u32 device;
    u32 process;
} Dioc;

/* The two codes that Windows sends. */
#define DIOC_OPEN   0UL
#define DIOC_CLOSE  0xFFFFFFFFUL

/* The Win32 error codes that the driver returns (winerror.h). */
#define ERR_NOT_ENOUGH_MEMORY    8UL    /* no window or buffer, or Windows did not map or lock a
                                           page, moved a page three times during a read, did not have
                                           enough free space in the translation buffer, or set no
                                           time-out (reset.c) */
#define ERR_NOT_READY            21UL   /* the driver is being unloaded */
#define ERR_WRITE_FAULT          29UL   /* the BIOS wrote fewer sectors than asked */
#define ERR_READ_FAULT           30UL   /* the BIOS read fewer sectors than asked */
#define ERR_GEN_FAILURE          31UL   /* Windows did not remove a mapping, or the machine still
                                           runs after the pulse of reset.c */
#define ERR_NOT_SUPPORTED        50UL   /* unknown control code, or a disk whose size or
                                           sector size the driver cannot use */
#define ERR_INVALID_PARAMETER    87UL   /* a wrong value in the input structure, or an overlapped
                                           call */
#define ERR_INSUFFICIENT_BUFFER  122UL  /* the output buffer is too small */
#define ERR_NOT_LOCKED           158UL  /* a write to a disk whose lock the calling process
                                           does not own, unless Windows has no drive on the
                                           disk (disk.c); every write to a disk above 7 */
#define ERR_BUSY                 170UL  /* another call uses the memory of mem.c, io.c or disk.c,
                                           another thread is in the reset of reset.c, or as many
                                           threads as main.c has places for are in calls */
#define ERR_NOACCESS             998UL  /* a buffer that the caller cannot use, or
                                           an address without memory */
#define ERR_REVISION_MISMATCH    1306UL /* another MCP9X_VXD_INTERFACE */

#define PAGE_SHIFT  12
#define PAGE_SIZE   0x1000UL

/* Where the data of a Mcp9xVxdMem or a Mcp9xVxdDisk are; DATA_NONE for a call without them. */
#define DATA_NONE  0
#define DATA_IN    1        /* they follow the structure in the input */
#define DATA_OUT   2        /* they are the output */

/* The input structure of a call; IN_HEAD for one that is only a Mcp9xVxdIn. */
#define IN_HEAD  0
#define IN_MEM   1
#define IN_IO    2
#define IN_DISK  3
#define IN_VOL   4

typedef struct {
    u32 code;
    u32 in_size;            /* the size of the input structure */
    u32 out_size;           /* the size of the output structure */
    u32 in_more;            /* the largest number of bytes after the structure */
    int kind;               /* IN_*: the input structure */
    int data;               /* DATA_* */
    int any_iface;          /* accepts a caller with another interface */
} IoctlDef;

/* The input structure of a call. */
typedef union {
    Mcp9xVxdIn head;
    Mcp9xVxdMem mem;
    Mcp9xVxdIo io;
    Mcp9xVxdDisk disk;
    Mcp9xVxdVolume vol;
} IoctlIn;

/* The number of pages that hold the bytes from addr on, or 0 when len is
   0 or a byte is outside the addresses that Win32 programs use for their
   memory. The function cannot tell whether the pages exist; for that the
   driver calls services of Windows (user.c). */
u32 ioctl_pages(u32 addr, u32 len);

/* Checks the parameters of a call without reading a buffer of the caller.
   Returns 0 and the definition of the call, or an error code. */
u32 ioctl_check(const Dioc *p, const IoctlDef **def);

/* Checks the input structure, which the caller of this function has copied
   from the buffer. iface is the interface of the driver. Returns 0 and the
   number of bytes that the call writes to the output buffer, or an error
   code. */
u32 ioctl_check_in(const IoctlDef *def, const Dioc *p, const IoctlIn *in, u32 iface,
                   u32 *out_len);

/* The number of pages that hold len bytes from addr on, for a range that
   ioctl_check_in() has accepted. */
u32 mem_pages(u32 addr, u32 len);

#endif
