/*
 * ioseq.c - the parts of a list of port reads and writes that need no port
 * instruction (ioseq.h). It is plain C89 and calls no library.
 */
#include "ioctl.h"
#include "ioseq.h"

const IoPair g_io_pairs[IO_PAIRS] = {
    { 0xCF8, 4, 0xCFC },    /* PCI configuration, mechanism #1 */
    { 0x3C4, 1, 0x3C5 },    /* VGA: sequencer */
    { 0x3CE, 1, 0x3CF },    /* VGA: graphics controller */
    { 0x3B4, 1, 0x3B5 },    /* VGA: CRT controller, monochrome address */
    { 0x3D4, 1, 0x3D5 }     /* VGA: CRT controller */
};

u32 ioseq_check(const Mcp9xVxdStep *steps, u32 count)
{
    u32 i;

    for (i = 0; i < count; i++) {
        const Mcp9xVxdStep *s = &steps[i];

        if (s->op != MCP9X_IO_IN && s->op != MCP9X_IO_OUT) {
            return ERR_INVALID_PARAMETER;
        }
        if (s->width != 1 && s->width != 2 && s->width != 4) {
            return ERR_INVALID_PARAMETER;
        }
        if (s->port > 0x10000UL - s->width) {
            return ERR_INVALID_PARAMETER;
        }
    }
    return 0;
}

/* 1 when the step uses one of the n ports from first on. */
static int uses(const Mcp9xVxdStep *s, u32 first, u32 n)
{
    return s->port < first + n && s->port + s->width > first;
}

u32 ioseq_pairs(const Mcp9xVxdStep *steps, u32 count)
{
    u32 pairs = 0;
    u32 i, k;

    for (k = 0; k < IO_PAIRS; k++) {
        const IoPair *pair = &g_io_pairs[k];
        int index = 0;
        int data = 0;

        for (i = 0; i < count; i++) {
            /* The step writes the whole index port. A write of 16 bits to
               a VGA index port also writes the data port, and one that
               starts below the index port can include it. Only a write of
               32 bits at 0CF8h writes the index of the PCI host
               bridge. */
            index |= steps[i].op == MCP9X_IO_OUT && steps[i].port <= pair->index &&
                     steps[i].port + steps[i].width >= pair->index + pair->width;
            data |= uses(&steps[i], pair->data, pair->width);
        }
        if (index && data) {
            pairs |= 1UL << k;
        }
    }
    return pairs;
}
