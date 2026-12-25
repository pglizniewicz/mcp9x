/*
 * ioseq.h - lists of port reads and writes (PLAN.md 4.2.3): the checks and
 * the choice of the index registers (ioseq.c, plain C, tested on the host),
 * and the execution (io.c).
 */
#ifndef MCP9X_IOSEQ_H
#define MCP9X_IOSEQ_H

#include "types.h"
#include "mcp9x_vxd.h"

/* A pair of ports of which the first selects a register and the second one
   gives access to it, and whose first port can be read. */
typedef struct {
    u32 index;
    u32 width;              /* of the index port */
    u32 data;               /* the first data port; there are `width` of them */
} IoPair;

#define IO_PAIRS  5

extern const IoPair g_io_pairs[IO_PAIRS];

/* 0, or ERR_INVALID_PARAMETER when a step has another operation, width or
   port than a port instruction can have. */
u32 ioseq_check(const Mcp9xVxdStep *steps, u32 count);

/* Bit N is set when the list writes the index port of g_io_pairs[N] and
   uses its data port. The driver restores the index port of these pairs.
   When a list only writes an index port, the port keeps the written
   value. */
u32 ioseq_pairs(const Mcp9xVxdStep *steps, u32 count);

/* Runs a list of the calling program: steps and values are the linear
   addresses of count Mcp9xVxdStep and of count 32-bit values. Returns 0 or
   a Win32 error code; with ERR_INVALID_PARAMETER and ERR_BUSY no port was
   used. */
u32 io_call(u32 steps, u32 count, u32 values);

#endif
