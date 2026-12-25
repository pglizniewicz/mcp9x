/*
 * user.h - the memory of the Win32 program that calls the driver.
 */
#ifndef MCP9X_VXD_USER_H
#define MCP9X_VXD_USER_H

#include "types.h"

/* A range is len bytes from the linear address addr on. The functions return
   0, ERR_NOACCESS when the program cannot use a page of the range, or
   ERR_NOT_ENOUGH_MEMORY when Windows did not lock a page. */

/* Locks one committed page and brings the code of vwin32_copy() into memory
   (user.c). vmm_unlock() is the reverse. After an error it is not locked. */
u32 user_lock(u32 page);

/* Checks a range that the driver writes to later. */
u32 user_writable(u32 addr, u32 len);
u32 user_readable(u32 addr, u32 len);

/* Copies between the program and memory of the driver. */
u32 user_get(void *to, u32 addr, u32 len);
u32 user_put(u32 addr, const void *from, u32 len);

#endif
