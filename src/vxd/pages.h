/*
 * pages.h - memory of the driver in whole pages, which stay in memory.
 */
#ifndef MCP9X_PAGES_H
#define MCP9X_PAGES_H

#include "types.h"

/* Returns the address of cleared memory, or 0. */
u8 *pages_allocate(u32 pages);
void pages_free(u8 *address);

#endif
