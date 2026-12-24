/*
 * vxdsum.h - the checksum at the end of MCP9X.VXD (PLAN.md 4.2.1). The code
 * is plain C and is tested on the host.
 *
 * tools/vxdfix.py appends 40 bytes to every driver that the build links:
 *
 *   4 bytes   "M9XS"
 *   u32       length of the file before these 40 bytes
 *   32 bytes  SHA-256 of the file before these 40 bytes
 *
 * Windows loads the pages of a driver by the offsets in its header and
 * ignores what follows them (docs/TESTING.md, "The checksum of the driver
 * file").
 */
#ifndef MCP9X_VXDSUM_H
#define MCP9X_VXDSUM_H

#include "types.h"
#include "sha256.h"

#define VXDSUM_SIZE  40

#define VXDSUM_OK       0
#define VXDSUM_NONE     1       /* no "M9XS": a damaged or cut file, or no checksum was written */
#define VXDSUM_LENGTH   2       /* the length is not that of the file */
#define VXDSUM_DAMAGED  3       /* the SHA-256 differs */

/* end holds the last 40 bytes of the file, body is the length of the file
   before them, and hash is the SHA-256 of that part. */
int vxdsum_check(const u8 end[VXDSUM_SIZE], u32 body, const u8 hash[SHA256_SIZE]);

#endif
