/*
 * pages.c - memory of the driver in whole pages (pages.h).
 * _PageFree also takes the memory away that _PageCommit gave them.
 */
#include "vmm.h"
#include "ioctl.h"
#include "pages.h"

#define NO_ADDRESS  0xFFFFFFFFUL

u8 *pages_allocate(u32 pages)
{
    u32 address = vmm_reserve(PR_SYSTEM, pages, PR_FIXED);

    if (address == NO_ADDRESS) {
        return 0;
    }
    if (!vmm_commit(address >> PAGE_SHIFT, pages, PD_FIXEDZERO, 0, PC_FIXED | PC_WRITEABLE)) {
        vmm_free(address, 0);
        return 0;
    }
    return (u8 *)address;
}

void pages_free(u8 *address)
{
    vmm_free((u32)address, 0);
}
