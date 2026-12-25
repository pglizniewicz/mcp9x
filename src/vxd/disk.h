/*
 * disk.h - sectors of whole hard disks through interrupt 13h (PLAN.md
 * 4.2.4).
 */
#ifndef MCP9X_VXD_DISK_H
#define MCP9X_VXD_DISK_H

#include "types.h"
#include "mcp9x_vxd.h"

/* Allocates the buffer at the load of the driver, and frees it at the
   unload. When Windows had no memory at the load, each call tries again. */
void disk_init(void);
void disk_exit(void);

/* The functions return 0 or an error code. ioctl_check_in() has accepted the
   input. buf is the linear address of a buffer of the calling program. Only
   one call runs at a time; another one returns ERR_BUSY. */
u32 disk_info(u32 disk, u32 buf);
u32 disk_read(u32 disk, u32 lba, u32 count, u32 buf);
u32 disk_write(u32 disk, u32 lba, u32 count, u32 buf);

/* Measurement: what Windows answers to Get Drive Map Info for each drive
   letter, asked by the driver. */
u32 disk_drive_map(u32 buf);

/* 1 when the process that calls owns the lock of the physical disk (Int 21h
   function 440Dh, minor code 4Bh), else 0. */
u32 disk_locked(u32 disk);

#endif
