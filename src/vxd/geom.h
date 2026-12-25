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
   driver reads them with function 02h and writes them with 03h, and uses
   the functions 42h and 43h only for the sectors after them. */
u32 geom_by_chs(const Mcp9xVxdDiskInfo *g);

/* How many of the `count` sectors from `lba` on one call of interrupt 13h
   transfers: a call of function 02h or 03h does not go past the end of a
   track. */
u32 geom_part(const Mcp9xVxdDiskInfo *g, u32 lba, u32 count);

/* Returns CX for the functions 02h and 03h and stores the head. */
u32 geom_cx(const Mcp9xVxdDiskInfo *g, u32 lba, u32 *head);

/* The error with which Get Drive Map Info (Interrupt 21h Function 440Dh,
   minor code 6Fh) answers for a letter that is no drive. */
#define GEOM_NO_DRIVE  0x000FUL

/* What one answer to Get Drive Map Info says about a unit of interrupt 13h:
   1 when the letter is no drive (the carry flag with the error
   GEOM_NO_DRIVE in AX), or when Windows has the drive on another unit
   (`info` is the structure after the call: its byte 1 is its length, its
   byte 3 the unit, FFh for a drive without one). 0 for every other answer:
   the caller then takes the drive as one that may be on the unit. */
int geom_off_unit(u32 carry, u32 ax, const u8 *info, u32 unit);

#endif
