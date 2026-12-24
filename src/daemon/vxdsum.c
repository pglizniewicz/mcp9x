/*
 * vxdsum.c - the checksum at the end of MCP9X.VXD (vxdsum.h). Plain C89,
 * no Win32 call.
 */
#include "vxdsum.h"

int vxdsum_check(const u8 end[VXDSUM_SIZE], u32 body, const u8 hash[SHA256_SIZE])
{
    u32 length = (u32)end[4] | (u32)end[5] << 8 | (u32)end[6] << 16 | (u32)end[7] << 24;

    if (end[0] != 'M' || end[1] != '9' || end[2] != 'X' || end[3] != 'S') {
        return VXDSUM_NONE;
    }
    if (length != body) {
        return VXDSUM_LENGTH;
    }
    return bytes_equal(end + 8, hash, SHA256_SIZE) ? VXDSUM_OK : VXDSUM_DAMAGED;
}
