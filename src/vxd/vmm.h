/*
 * vmm.h - the declarations that the driver needs from the virtual machine
 * manager of Windows (VMM). They were written for this project from the
 * documentation and the headers of the Windows 95 DDK; the build needs no
 * DDK. The device VWIN32, which passes the calls of Win32 programs to
 * drivers, provides one of the services, and the file system manager
 * provides another.
 *
 * A service is called with the instruction INT 20h, followed by the
 * number of the service and the number of the device that offers it (1 for
 * the VMM), 16 bits each. Windows replaces these six bytes with a call
 * when they are executed for the first time. Unless the declaration says
 * otherwise, a service below takes its arguments on the stack, the caller
 * removes them, and the service changes EAX, ECX, EDX and the flags.
 */
#ifndef MCP9X_VMM_H
#define MCP9X_VMM_H

#include "types.h"

/* No service: returns the previous value of *flag and sets it to 1. */
u32 set_flag(u32 *flag);
#pragma aux set_flag = "mov eax,1" "xchg eax,[edx]" parm [edx] value [eax] modify exact [eax];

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

/* _PageReserve: reserves linear addresses without memory. Returns the
   address, or 0xFFFFFFFF when that failed. */
#define PR_SYSTEM  0x80080000UL         /* `page`: anywhere in the system arena */
#define PR_FIXED   0x00000008UL
u32 vmm_reserve(u32 page, u32 pages, u32 flags);
#pragma aux vmm_reserve = \
    0xCD 0x20 0x1D 0x01 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _PageCommitPhys: maps physical pages to reserved linear pages. Returns
   0 when that failed. */
#define PC_INCR       0x40000000UL      /* consecutive physical pages */
#define PC_WRITEABLE  0x00020000UL
u32 vmm_commit_phys(u32 page, u32 pages, u32 physical_page, u32 flags);
#pragma aux vmm_commit_phys = \
    0xCD 0x20 0x28 0x01 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _PageCommit: puts memory at reserved linear pages. Returns 0 when that
   failed. */
#define PD_FIXEDZERO  0x00000003UL      /* `pager`: cleared, never paged out */
#define PC_FIXED      0x00000008UL
u32 vmm_commit(u32 page, u32 pages, u32 pager, u32 pager_data, u32 flags);
#pragma aux vmm_commit = \
    0xCD 0x20 0x1E 0x01 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _PageDecommit: removes the mapping. Returns 0 when that failed. */
u32 vmm_decommit(u32 page, u32 pages, u32 flags);
#pragma aux vmm_decommit = \
    0xCD 0x20 0x1F 0x01 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _PageFree: gives back the addresses of vmm_reserve() and the memory that
   vmm_commit() has put there. */
u32 vmm_free(u32 address, u32 flags);
#pragma aux vmm_free = \
    0xCD 0x20 0x55 0x00 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _GetPhysPageInfo: returns 0, 1 or 2 when the memory manager uses none,
   some or all of these physical pages as RAM. It can wait. */
u32 vmm_phys_info(u32 physical_page, u32 pages, u32 flags);
#pragma aux vmm_phys_info = \
    0xCD 0x20 0x5D 0x01 0x01 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _EnterMustComplete, _LeaveMustComplete: Windows does not suspend or end
   the thread in between. */
void vmm_enter_complete(void);
#pragma aux vmm_enter_complete = \
    0xCD 0x20 0x35 0x01 0x01 0x00 \
    modify exact [eax ecx edx];

void vmm_leave_complete(void);
#pragma aux vmm_leave_complete = \
    0xCD 0x20 0x36 0x01 0x01 0x00 \
    modify exact [eax ecx edx];

/* _VWIN32_CopyMem of the device VWIN32 (2Ah): copies n bytes. Returns 0
   when Windows cannot resolve a page fault of the copy. Where copied is not
   0, it receives the number of the copied bytes. */
u32 vwin32_copy(const void *from, void *to, u32 n, u32 *copied);
#pragma aux vwin32_copy = \
    0xCD 0x20 0x05 0x00 0x2A 0x00 \
    parm caller [] value [eax] modify exact [eax ecx edx];

/* _VolFlush of the file system manager (device IFSMGR, 40h): writes the
   changed data of a volume to the disk; with the flags 0 it discards nothing.
   Returns 0 or an error of Win32. It waits until the data is written. */
u32 ifsmgr_vol_flush(u32 unit, u32 flags);
#pragma aux ifsmgr_vol_flush = \
    0xCD 0x20 0x4C 0x00 0x40 0x00 \
    parm caller [] value [eax] modify exact [eax ebx ecx edx esi edi];

/* Query_PhysLock of the file system manager: returns 1 when the process
   that runs owns the lock of the physical disk with this unit number of
   interrupt 13h (IFSMGR.INC of the DDK: 0 to 7 or 80h to 87h), and 0 when
   it does not. The service returns
   the answer in the carry flag. IFSMGR.INC of the DDK says that the
   service preserves EBX and EDI only, so EBP is saved here. */
u32 ifsmgr_phys_lock(u32 unit);
#pragma aux ifsmgr_phys_lock = \
    0x55 \
    0xCD 0x20 0x4B 0x00 0x40 0x00 \
    0x5D \
    0x1B 0xC0 \
    0x40 \
    parm [eax] value [eax] modify exact [eax ebx ecx edx esi edi];

/* IFSMgr_GetLockState: the lock of a volume (unit 0 is A:). Returns 0 or an
   error. *type is the level of the lock, or FFFFFFFFh when the volume has
   none. */
u32 ifsmgr_lock_state(u32 unit, u32 *type, u32 *flags, u32 *owner);
#pragma aux ifsmgr_lock_state = \
    0xCD 0x20 0x6F 0x00 0x40 0x00 \
    parm caller [] value [eax] modify exact [eax ebx ecx edx esi edi];

/* Get_Cur_Thread_Handle: the control block of the thread that runs. */
u32 vmm_thread(void);
#pragma aux vmm_thread = \
    0xCD 0x20 0x08 0x01 0x01 0x00 \
    value [edi] modify exact [edi];

/* WAIT_HERE is placed where a check is followed by a service that can wait. It
   does nothing in the driver of the product. In a test build with
   MCP9X_VXD_SLOW the thread sleeps there, so that other threads run between
   the check and the service in every call. */
#ifdef MCP9X_VXD_SLOW
/* Time_Slice_Sleep */
void vmm_sleep(u32 ms);
#pragma aux vmm_sleep = \
    0xCD 0x20 0x61 0x01 0x01 0x00 \
    parm [eax] modify exact [eax];
#define WAIT_HERE  vmm_sleep(3)
#else
#define WAIT_HERE  ((void)0)
#endif

/* Test builds with MCP9X_VXD_HANG (reset.c). */
#ifdef MCP9X_VXD_HANG
#define BLOCK_SVC_INTS  1UL     /* events run while the thread waits */

/* Create_Semaphore: returns the handle, or 0 when that failed. The service
   reports a failure with the carry flag. */
u32 vmm_sem_create(u32 tokens);
#pragma aux vmm_sem_create = \
    0xCD 0x20 0x25 0x00 0x01 0x00 \
    "jnc short made" \
    "xor eax,eax" \
    "made:" \
    parm [ecx] value [eax] modify exact [eax];

/* Wait_Semaphore */
void vmm_sem_wait(u32 semaphore, u32 flags);
#pragma aux vmm_sem_wait = \
    0xCD 0x20 0x27 0x00 0x01 0x00 \
    parm [eax] [ecx] modify exact [eax ecx edx];
#endif

#endif
