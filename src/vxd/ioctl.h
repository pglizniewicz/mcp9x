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
#define ERR_NOT_SUPPORTED        50UL   /* unknown control code */
#define ERR_INVALID_PARAMETER    87UL   /* a length, a size field or an overlapped call */
#define ERR_INSUFFICIENT_BUFFER  122UL  /* the output buffer is too small */
#define ERR_NOACCESS             998UL  /* a buffer that the caller cannot use */
#define ERR_REVISION_MISMATCH    1306UL /* another MCP9X_VXD_INTERFACE */

#define PAGE_SHIFT  12

typedef struct {
    u32 code;
    u32 in_size;            /* the exact size of the input */
    u32 out_size;           /* the smallest output buffer */
    int any_iface;          /* accepts a caller with another interface */
} IoctlDef;

/* The number of pages that hold the bytes from addr on, or 0 when len is
   0 or a byte is outside the addresses that Win32 programs use for their
   memory. The function cannot tell whether the pages exist; for that the
   driver calls services of Windows (pin() in main.c). */
u32 ioctl_pages(u32 addr, u32 len);

/* Checks the parameters of a call without reading a buffer of the caller.
   Returns 0 and the definition of the call, or an error code. */
u32 ioctl_check(const Dioc *p, const IoctlDef **def);

/* Checks the first fields of the input, which the caller of this function
   has copied from the buffer. iface is the interface of the driver.
   Returns 0 or an error code. */
u32 ioctl_check_in(const IoctlDef *def, const Mcp9xVxdIn *in, u32 iface);

#endif
