/*
 * geom.h - the size and the geometry of a hard disk as interrupt 13h reports
 * them (PLAN.md 4.2.4). Plain C, tested on the host.
 */
#ifndef MCP9X_GEOM_H
#define MCP9X_GEOM_H

#include "types.h"
#include "mcp9x_vxd.h"

/* The driver addresses no sector from here on: the stock IDE driver of
   Windows 9x has 28 bits for the number of a sector (PLAN.md 4.2.4). */
#define GEOM_LBA_END  0x10000000UL

/* The size of the block that function 48h fills, up to its last field that
   the driver uses. */
#define GEOM_BLOCK  0x1AUL

/* Sets all fields of `g` from the registers that function 08h returned.
   `sectors` is 0 when the registers do not hold a valid geometry. */
void geom_from_chs(Mcp9xVxdDiskInfo *g, u32 ecx, u32 edx);

/* Sets `extended` and `sectors` from the block of function 48h. Changes
   nothing and returns 0 when the block has no size; returns 0 and sets
   `sectors` to 0 when the sectors do not have 512 bytes. */
int geom_from_block(Mcp9xVxdDiskInfo *g, const u8 *block);

/* 0, or an error when a sector of the range is not on the disk. */
u32 geom_check(const Mcp9xVxdDiskInfo *g, u32 lba, u32 count);

/* The number of the sectors that the geometry of function 08h covers. The
   driver reads them with function 02h, and only those after them with
   function 42h. */
u32 geom_by_chs(const Mcp9xVxdDiskInfo *g);

/* How many of the `count` sectors from `lba` on one call of interrupt 13h
   transfers: a call of function 02h does not go past the end of a track. */
u32 geom_part(const Mcp9xVxdDiskInfo *g, u32 lba, u32 count);

/* Returns CX for function 02h and stores the head. */
u32 geom_cx(const Mcp9xVxdDiskInfo *g, u32 lba, u32 *head);

#endif
