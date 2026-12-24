/*
 * vmm.h - the declarations that the driver needs from the virtual machine
 * manager of Windows (VMM). They were written for this project from the
 * documentation and the headers of the Windows 95 DDK; the build needs no
 * DDK.
 *
 * A service is called with the instruction INT 20h, followed by the
 * number of the service and the number of the device that offers it (1 for
 * the VMM), 16 bits each. Windows replaces these six bytes with a call
 * when they are executed for the first time. The services below take their
 * arguments on the stack, the caller removes them, and they change EAX,
 * ECX, EDX and the flags.
 */
#ifndef MCP9X_VMM_H
#define MCP9X_VMM_H

#include "types.h"

/* Bits of a page table entry. */
#define P_PRES   0x01UL
#define P_WRITE  0x02UL
#define P_USER   0x04UL         /* a Ring 3 program may use the page */

/* _PageCheckLinRange: the number of committed pages from `page` on. */
u32 vmm_check_range(u32 page, u32 pages, u32 flags);
#pragma aux vmm_check_range = \
    0xCD 0x20 0x67 0x00 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _LinPageLock: loads committed pages into memory and keeps them there.
   Returns 0 when that failed. */
u32 vmm_lock(u32 page, u32 pages, u32 flags);
#pragma aux vmm_lock = \
    0xCD 0x20 0x63 0x00 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _LinPageUnLock: the reverse, once for each vmm_lock(). */
u32 vmm_unlock(u32 page, u32 pages, u32 flags);
#pragma aux vmm_unlock = \
    0xCD 0x20 0x64 0x00 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _CopyPageTable: copies page table entries. Returns 0 when that failed. */
u32 vmm_page_table(u32 page, u32 pages, u32 *entries, u32 flags);
#pragma aux vmm_page_table = \
    0xCD 0x20 0x61 0x00 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

#endif
