/*
 * mem.c - physical memory and the memory of the system (PLAN.md 4.2.2).
 *
 * _MapPhysToLinear would use up linear addresses that Windows does not
 * give back. The driver therefore reserves WINDOW_PAGES pages of linear
 * addresses once, maps up to that many physical pages there, copies and
 * removes the mapping. A longer range is copied in several parts.
 *
 * The copy goes to or from s_buffer, which is locked memory of the driver.
 * The memory of the calling program is not used while the window is mapped
 * (user.c).
 *
 * s_busy is set from the start of a call to its end: the services below
 * can wait, and then another thread can call the driver. That call returns
 * ERR_BUSY.
 *
 * The documentation of _PageCommitPhys allows only pages that the memory
 * manager does not use. The driver also maps the RAM of the memory manager. Such a mapping is
 * read-only except for mem_phys_write().
 */
#include "vmm.h"
#include "ioctl.h"
#include "mem.h"
#include "pages.h"
#include "user.h"

#define WINDOW_PAGES  4UL
#define WINDOW_SIZE   (WINDOW_PAGES << PAGE_SHIFT)
#define NO_ADDRESS    0xFFFFFFFFUL
#define PAGE_OFFSET   0xFFFUL
#define KERN_TRIES    3

/* Page numbers. vmm_phys_info() does not know all the RAM below EXTENDED:
   on Windows 98 it returned MCP9X_PHYS_NONE for the pages 0 to 6 and 100h
   to 10Eh, which MS-DOS uses. Below EXTENDED the driver therefore
   follows the layout of a PC: RAM below CARDS, the BIOS from BIOS to FFh,
   RAM from 100h on. Between CARDS and BIOS are the memory, the registers
   and the ROMs of cards; the driver cannot tell a ROM from a register
   without reading it. */
#define CARDS     0xA0UL
#define BIOS      0xF0UL
#define EXTENDED  0x110UL

static u32 s_window = NO_ADDRESS;
static u32 s_window_lost = 0;       /* a mapping was not removed */
static u8 *s_buffer = 0;            /* WINDOW_SIZE bytes */
static u32 s_busy = 0;

/* A test build with MCP9X_VXD_GATE stops in phys_read() after the copy of
   each part, so that tools/physmem_run.py can read the same part from the
   emulator at that moment. The interrupts are off from before the copy until
   the tool sets s_release, so nothing else runs in between. While the thread
   waits, EAX holds 4D395847h (GATE_MARK in tools/physmem_run.py), EBX the
   physical address of the part, ECX its length, ESI the address of s_gate
   and EDI the address of s_release. s_gate has the addresses of the memory
   that the call itself uses: the buffer of the driver, the window, and
   where the part goes in the memory of the caller. The driver of the
   product has none of this. */
#ifdef MCP9X_VXD_GATE
static u32 s_release = 0;
static u32 s_gate[3] = { 0, 0, 0 };

static u32 gate_shut(void);
#pragma aux gate_shut = "pushfd" "cli" "pop eax" value [eax] modify exact [eax];
static void gate_wait(u32 addr, u32 n, const u32 *gate, u32 *release, u32 flags);
#pragma aux gate_wait = \
    "mov eax,4D395847h" \
    "again: cmp dword ptr [edi],0" \
    "je again" \
    "mov dword ptr [edi],0" \
    "push edx" \
    "popfd" \
    parm [ebx] [ecx] [esi] [edi] [edx] modify exact [eax];
#endif

/* Copies n bytes, 32 bits at a time and then the last 2 and the last 1. So
   an aligned range of 4, 2 or 1 bytes is one access to a device. */
static void copy(void *to, const void *from, u32 n);
#pragma aux copy = \
    "mov edx,ecx" \
    "shr ecx,2" \
    "rep movsd" \
    "mov ecx,edx" \
    "shr ecx,1" \
    "and ecx,1" \
    "rep movsw" \
    "mov ecx,edx" \
    "and ecx,1" \
    "rep movsb" \
    parm [edi] [esi] [ecx] modify exact [ecx edx esi edi];

void mem_init(void)
{
    s_window = vmm_reserve(PR_SYSTEM, WINDOW_PAGES, PR_FIXED);
    s_buffer = pages_allocate(WINDOW_PAGES);
}

/* No call runs, and vxd_ioctl() refuses new ones (main.c). */
void mem_exit(void)
{
    if (s_window != NO_ADDRESS) {
        vmm_free(s_window, 0);
    }
    if (s_buffer) {
        pages_free(s_buffer);
    }
}

/* The number of bytes of the next part of a range: the part ends at the end
   of a window that begins with the page of addr. */
static u32 part(u32 addr, u32 len)
{
    u32 n = WINDOW_SIZE - (addr & PAGE_OFFSET);

    return n < len ? n : len;
}

/* Returns 0 or an error. The pages of a mapping that was not removed may
   still be mapped, so the window is not used again. */
static u32 unmap(u32 addr, u32 n)
{
    if (vmm_decommit(s_window >> PAGE_SHIFT, mem_pages(addr, n), 0)) {
        return 0;
    }
    s_window_lost = 1;
    return ERR_GEN_FAILURE;
}

/* Maps the pages of a part and returns the linear address of addr, or 0.
   Whether a failed service has mapped some of the pages is not documented,
   and a page must not be mapped twice; unmap() removes them. */
static u32 map(u32 addr, u32 n, u32 flags)
{
    if (!vmm_commit_phys(s_window >> PAGE_SHIFT, mem_pages(addr, n), addr >> PAGE_SHIFT,
                         PC_INCR | flags)) {
        unmap(addr, n);
        return 0;
    }
    return s_window + (addr & PAGE_OFFSET);
}

/* Begins a call that uses the window and the buffer. The daemon takes
   ERR_BUSY as a sign that both exist (driver.c). */
static u32 begin(void)
{
    if (s_window == NO_ADDRESS || !s_buffer) {
        return ERR_NOT_ENOUGH_MEMORY;
    }
    if (s_window_lost) {
        return ERR_GEN_FAILURE;
    }
    return set_flag(&s_busy) ? ERR_BUSY : 0;
}

/* 1 when a read of the physical page changes nothing: RAM, or the ROM of
   the BIOS. */
static int harmless(u32 page)
{
    if (page < EXTENDED) {
        return page < CARDS || page >= BIOS;
    }
    return vmm_phys_info(page, 1, 0) == MCP9X_PHYS_ALL;
}

u32 mem_phys_info(u32 addr, u32 len)
{
    return vmm_phys_info(addr >> PAGE_SHIFT, mem_pages(addr, len), 0);
}

static u32 phys_read(u32 addr, u32 len, u32 flags, u32 buf)
{
    u32 pages = mem_pages(addr, len);
    u32 err = 0;
    u32 i;

    for (i = 0; i < pages && !(flags & MCP9X_MEM_DEVICE); i++) {
        if (!harmless((addr >> PAGE_SHIFT) + i)) {
            return MCP9X_VXD_ERR_DEVICE;
        }
    }
    while (len != 0 && !err) {
        u32 n = part(addr, len);
        u32 at = map(addr, n, 0);
#ifdef MCP9X_VXD_GATE
        u32 gate;
#endif

        if (!at) {
            return ERR_NOT_ENOUGH_MEMORY;
        }
#ifdef MCP9X_VXD_GATE
        s_gate[0] = (u32)s_buffer;
        s_gate[1] = s_window;
        s_gate[2] = buf;
        gate = gate_shut();
#endif
        copy(s_buffer, (const void *)at, n);
#ifdef MCP9X_VXD_GATE
        gate_wait(addr, n, s_gate, &s_release, gate);
#endif
        err = unmap(addr, n);
        if (!err) {
            err = user_put(buf, s_buffer, n);
        }
        addr += n;
        buf += n;
        len -= n;
    }
    return err;
}

u32 mem_phys_read(u32 addr, u32 len, u32 flags, u32 buf)
{
    u32 err = begin();

    if (!err) {
        err = phys_read(addr, len, flags, buf);
        s_busy = 0;
    }
    return err;
}

static u32 phys_write(u32 addr, u32 len, u32 buf)
{
    u32 err = 0;

    while (len != 0 && !err) {
        u32 n = part(addr, len);
        u32 at;

        err = user_get(s_buffer, buf, n);
        if (err) {
            return err;
        }
        at = map(addr, n, PC_WRITEABLE);
        if (!at) {
            return ERR_NOT_ENOUGH_MEMORY;
        }
        copy((void *)at, s_buffer, n);
        err = unmap(addr, n);
        addr += n;
        buf += n;
        len -= n;
    }
    return err;
}

u32 mem_phys_write(u32 addr, u32 len, u32 buf)
{
    u32 err = begin();

    if (!err) {
        err = phys_write(addr, len, buf);
        s_busy = 0;
    }
    return err;
}

/* Locks a page of the system in memory and finds its physical page. Returns
   0 or an error; after an error the page is not locked. */
static u32 pin(u32 page, u32 *frame)
{
    u32 entry = 0;
    u32 err = user_lock(page);

    if (err) {
        return err;
    }
    if (!vmm_page_table(page, 1, &entry, 0) || !(entry & P_PRES)) {
        vmm_unlock(page, 1, 0);
        return ERR_NOACCESS;
    }
    *frame = entry >> PAGE_SHIFT;
    return 0;
}

/* Copies n bytes inside one page of the system to s_buffer. harmless() can
   wait, and the owner of a page can free it during the wait even when the
   page is locked. A new owner could then lock it, and the unlock of the
   driver would remove that lock. The driver therefore does not lock the page
   while harmless() runs. After the wait it must still have
   the same physical page. Windows can also have moved it to the swap file
   and back to another physical page in the meantime; then the driver starts
   again, KERN_TRIES times in all. */
static u32 kern_page(u32 addr, u32 n)
{
    u32 page = addr >> PAGE_SHIFT;
    u32 frame, now;
    u32 err;
    int i;

    for (i = 0; i < KERN_TRIES; i++) {
        err = pin(page, &frame);
        if (err) {
            return err;
        }
        vmm_unlock(page, 1, 0);
        if (!harmless(frame)) {
            return MCP9X_VXD_ERR_DEVICE;
        }
        WAIT_HERE;
        err = pin(page, &now);
        if (err) {
            return err;
        }
        if (now == frame) {
            if (!vwin32_copy((const void *)addr, s_buffer, n, 0)) {
                err = ERR_NOACCESS;
            }
            vmm_unlock(page, 1, 0);
            return err;
        }
        vmm_unlock(page, 1, 0);
    }
    return ERR_NOT_ENOUGH_MEMORY;
}

u32 mem_kern_read(u32 addr, u32 len, u32 buf)
{
    u32 err = begin();

    if (err) {
        return err;
    }
    while (len != 0 && !err) {
        u32 n = PAGE_SIZE - (addr & PAGE_OFFSET);

        if (n > len) {
            n = len;
        }
        err = kern_page(addr, n);
        if (!err) {
            err = user_put(buf, s_buffer, n);
        }
        addr += n;
        buf += n;
        len -= n;
    }
    s_busy = 0;
    return err;
}
