/*
 * KERNPAT.VXD - what the device does when Windows loads and unloads it,
 * and its device control calls (see kernpat.h and kernpat.asm). It is not
 * part of the product.
 *
 * The driver has no C runtime: it is compiled with -zl and calls no
 * library function. The code goes into the segment of kernpat.asm, and
 * this file has no data of its own, so the device has one object that
 * stays in memory.
 */
#include "kernpat.h"

#pragma code_seg("_LTEXT", "LCODE")

typedef unsigned long DWORD;

#define DIOC_OPEN   0UL
#define DIOC_CLOSE  0xFFFFFFFFUL

#define ERROR_NOT_SUPPORTED         50UL
#define ERROR_INSUFFICIENT_BUFFER   122UL

#define PAGE        4096UL
#define PAGE_SHIFT  12
#define NO_ADDRESS  0xFFFFFFFFUL

typedef struct {
    DWORD internal1;
    DWORD vm;
    DWORD internal2;
    DWORD code;
    DWORD in_buf;
    DWORD in_size;
    DWORD out_buf;
    DWORD out_size;
    DWORD returned;     /* address of the byte count, or 0 */
    DWORD overlapped;
    DWORD device;
    DWORD process;
} DiocParams;

extern DWORD pat_step;
extern DWORD pat_at;
extern DWORD pat_reserved;
extern DWORD pat_committed;

DWORD __cdecl pat_reserve(DWORD pages);
DWORD __cdecl pat_commit(DWORD page, DWORD pages);
DWORD __cdecl pat_free(DWORD address);

/* Windows loads the device. The first and the last page of the reservation
   stay without memory. */
void __cdecl pat_load(void)
{
    DWORD at = pat_reserve(KERNPAT_RESERVED);
    DWORD n, i;

    pat_reserved = at;
    if (at == NO_ADDRESS) {
        return;
    }
    pat_at = at;
    pat_step = KERNPAT_ADDRESSES;
    pat_committed = pat_commit((at >> PAGE_SHIFT) + 1, KERNPAT_PAGES);
    if (pat_committed == 0) {
        return;
    }
    for (n = 0; n < KERNPAT_PAGES; n++) {
        DWORD *page = (DWORD *)(at + (n + 1) * PAGE);
        DWORD value = (n + 1) * KERNPAT_SEED;

        for (i = 0; i < PAGE / 4; i++) {
            value ^= value << 13;
            value ^= value >> 17;
            value ^= value << 5;
            page[i] = value;
        }
    }
    pat_step = KERNPAT_FILLED;
}

/* Windows unloads the device. */
void __cdecl pat_unload(void)
{
    DWORD at = pat_at;

    if (at != NO_ADDRESS) {
        pat_step = KERNPAT_NOTHING;
        pat_at = NO_ADDRESS;
        pat_free(at);
    }
}

static DWORD get(const DiocParams *p)
{
    KernPatState *to = (KernPatState *)p->out_buf;

    if (to == 0 || p->out_size < sizeof(KernPatState)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    to->magic = KERNPAT_MAGIC;
    to->version = KERNPAT_VERSION;
    to->step = pat_step;
    to->reservation = pat_at;
    to->pages = KERNPAT_PAGES;
    to->pattern = pat_step == KERNPAT_FILLED ? pat_at + PAGE : 0;
    to->reserved = pat_reserved;
    to->committed = pat_committed;
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(KernPatState);
    }
    return 0;
}

DWORD __cdecl pat_dioc(const DiocParams *p)
{
    DWORD code = p->code;

    if (code == DIOC_OPEN || code == DIOC_CLOSE) {
        return 0;
    }
    if (code == KERNPAT_GET) {
        return get(p);
    }
    return ERROR_NOT_SUPPORTED;
}
