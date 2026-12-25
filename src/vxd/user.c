/*
 * user.c - the memory of the Win32 program that calls the driver.
 *
 * A wrong address in Ring 0 stops Windows, and another thread of the
 * program can free a buffer while the call runs. The driver therefore
 * works on memory of its own and uses the memory of the program only in
 * user_get() and user_put(). They handle one page after the other: lock it,
 * check its page table entry, copy, unlock it. vmm_lock() can wait for the
 * disk, and other threads run then. Windows frees locked pages too when a
 * program asks for it, so a lock is no protection during such a wait.
 *
 * The code of vwin32_copy() can be in the swap file. The copy of 0 bytes
 * before the check brings it into memory, so that the copy after the check
 * does not wait for it. vwin32_copy() is also the second protection: it
 * returns 0 when Windows cannot resolve a page fault of the copy.
 */
#include "vmm.h"
#include "ioctl.h"
#include "user.h"

#define READ   (P_PRES | P_USER)
#define WRITE  (P_PRES | P_USER | P_WRITE)

u32 user_lock(u32 page)
{
    u32 none = 0;

    if (vmm_check_range(page, 1, 0) < 1) {
        return ERR_NOACCESS;
    }
    WAIT_HERE;
    if (!vmm_lock(page, 1, 0)) {
        /* Another thread may have freed the page in the meantime. */
        return vmm_check_range(page, 1, 0) < 1 ? ERR_NOACCESS : ERR_NOT_ENOUGH_MEMORY;
    }
    vwin32_copy(&none, &none, 0, 0);
    return 0;
}

/* Copies n bytes inside one page, from `from` or, when that is 0, to `to`.
   With both 0 only checks the page. */
static u32 one_page(u32 addr, u32 n, u32 need, const void *from, void *to)
{
    u32 page = addr >> PAGE_SHIFT;
    u32 entry = 0;
    u32 err = user_lock(page);
    int good;

    if (err) {
        return err;
    }
    good = vmm_page_table(page, 1, &entry, 0) && (entry & need) == need;
    if (good && from) {
        good = vwin32_copy(from, (void *)addr, n, 0) != 0;
    } else if (good && to) {
        good = vwin32_copy((const void *)addr, to, n, 0) != 0;
    }
    vmm_unlock(page, 1, 0);
    return good ? 0 : ERR_NOACCESS;
}

static u32 all_pages(u32 addr, u32 len, u32 need, const u8 *from, u8 *to)
{
    if (ioctl_pages(addr, len) == 0) {
        return ERR_NOACCESS;
    }
    while (len != 0) {
        u32 n = PAGE_SIZE - (addr & (PAGE_SIZE - 1));
        u32 err;

        if (n > len) {
            n = len;
        }
        err = one_page(addr, n, need, from, to);
        if (err) {
            return err;
        }
        addr += n;
        len -= n;
        from += from ? n : 0;
        to += to ? n : 0;
    }
    return 0;
}

u32 user_writable(u32 addr, u32 len)
{
    return all_pages(addr, len, WRITE, 0, 0);
}

u32 user_readable(u32 addr, u32 len)
{
    return all_pages(addr, len, READ, 0, 0);
}

u32 user_get(void *to, u32 addr, u32 len)
{
    return all_pages(addr, len, READ, 0, to);
}

u32 user_put(u32 addr, const void *from, u32 len)
{
    return all_pages(addr, len, WRITE, from, 0);
}
