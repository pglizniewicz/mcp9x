/*
 * mem.h - physical memory and the memory of the system (PLAN.md 4.2.2).
 */
#ifndef MCP9X_VXD_MEM_H
#define MCP9X_VXD_MEM_H

#include "types.h"

/* Reserves the window and allocates the buffer at the load of the driver,
   and frees them at the unload. */
void mem_init(void);
void mem_exit(void);

/* ioctl_check_in() has accepted the range of each of these functions.
   mem_phys_info() returns one of MCP9X_PHYS_* and can run beside another
   call. */
u32 mem_phys_info(u32 addr, u32 len);

/* These return 0 or a Win32 error code. buf is the linear address of a
   buffer of the calling program with len bytes. Only one of these calls
   runs at a time; another one returns ERR_BUSY. */
u32 mem_phys_read(u32 addr, u32 len, u32 flags, u32 buf);
u32 mem_phys_write(u32 addr, u32 len, u32 buf);
u32 mem_kern_read(u32 addr, u32 len, u32 buf);

#endif
