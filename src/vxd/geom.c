/*
 * geom.c - the size and the geometry of a hard disk (geom.h).
 */
#include "geom.h"

u32 geom_by_chs(const Mcp9xVxdDiskInfo *g)
{
    return g->cylinders * g->heads * g->per_track;
}

static u32 le32(const u8 *p)
{
    return p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

void geom_from_chs(Mcp9xVxdDiskInfo *g, u32 ecx, u32 edx)
{
    g->disks = edx & 0xFF;
    g->extended = 0;
    g->cylinders = (((ecx >> 8) & 0xFF) | ((ecx & 0xC0) << 2)) + 1;
    g->heads = ((edx >> 8) & 0xFF) + 1;
    g->per_track = ecx & 0x3F;
    g->sectors = geom_by_chs(g);
}

int geom_from_block(Mcp9xVxdDiskInfo *g, const u8 *block)
{
    u32 low = le32(block + 16);
    u32 high = le32(block + 20);

    if ((block[0] | ((u32)block[1] << 8)) < GEOM_BLOCK || (low | high) == 0) {
        return 0;
    }
    if ((block[24] | ((u32)block[25] << 8)) != MCP9X_DISK_SECTOR) {
        g->sectors = 0;
        return 0;
    }
    g->extended = 1;
    g->sectors = high != 0 || low > GEOM_LBA_END ? GEOM_LBA_END : low;
    return 1;
}

u32 geom_check(const Mcp9xVxdDiskInfo *g, u32 lba, u32 count)
{
    return count <= g->sectors && lba <= g->sectors - count ? 0 : MCP9X_VXD_ERR_SECTOR;
}

u32 geom_part(const Mcp9xVxdDiskInfo *g, u32 lba, u32 count)
{
    u32 left;

    if (lba >= geom_by_chs(g)) {
        return count;
    }
    left = g->per_track - lba % g->per_track;
    return count < left ? count : left;
}

u32 geom_cx(const Mcp9xVxdDiskInfo *g, u32 lba, u32 *head)
{
    u32 track = lba / g->per_track;
    u32 cylinder = track / g->heads;

    *head = track % g->heads;
    return ((cylinder & 0xFF) << 8) | ((cylinder >> 2) & 0xC0) | (lba % g->per_track + 1);
}

int geom_off_unit(u32 carry, u32 ax, const u8 *info, u32 unit)
{
    if (carry) {
        return (ax & 0xFFFFUL) == GEOM_NO_DRIVE;
    }
    return info[1] >= 4 && info[3] != unit;
}
