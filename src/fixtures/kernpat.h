/*
 * KERNPAT.VXD - a virtual device for Windows 95 and 98 that holds pages
 * with a known content in the arena of the system. It is not part of the
 * product. tools/kernread_run.py reads these pages with the command for
 * the memory of the system (HW_KERN_READ) and compares every answer with
 * the content; KERNHOLD.EXE (kernhold.c) loads the device and keeps it
 * loaded during the reads.
 *
 * When Windows loads the device, the device reserves KERNPAT_RESERVED
 * pages of linear addresses in the arena of the system (_PageReserve) and
 * puts memory at KERNPAT_PAGES of them (_PageCommit), from the second page
 * of the reservation on. Windows never pages this memory out. The first
 * and the last page of the reservation get no memory. The addresses are
 * reserved for this device, so no other code is expected to put memory
 * there while the device is loaded, and the page before the first pattern
 * page and the page after the last one are then pages without memory. In
 * each run, the reads of tools/kernread_run.py at these two pages check
 * that they have no memory. When the reservation or the memory is
 * refused, the load still succeeds, and KERNPAT_GET reports the step that
 * was reached.
 *
 * The pattern: page n of the KERNPAT_PAGES pages (n from 0) holds 1024
 * values of 32 bits, low byte first. They are the values of the generator
 * xorshift32 (x ^= x << 13, x ^= x >> 17, x ^= x << 5) that starts from
 * (n + 1) * KERNPAT_SEED; the value at the start of the page is the one
 * after the first step. MEMHOLD.EXE (memhold.c) uses the same generator.
 *
 * When Windows unloads the device, the device frees the reservation with
 * _PageFree, which also frees the memory.
 *
 * Calls of DeviceIoControl on a handle of the device:
 *
 *   KERNPAT_GET   output buffer: a KernPatState
 */
#ifndef KERNPAT_H
#define KERNPAT_H

#define KERNPAT_MAGIC     0x5441504BUL  /* "KPAT" */
#define KERNPAT_VERSION   1UL

#define KERNPAT_GET       1UL

#define KERNPAT_RESERVED  10UL          /* pages of addresses */
#define KERNPAT_PAGES     8UL           /* of them, the pages with the pattern */
#define KERNPAT_SEED      0x9E3779B1UL

/* step of a KernPatState: the last step that the load reached. */
#define KERNPAT_NOTHING   0UL   /* _PageReserve returned no address */
#define KERNPAT_ADDRESSES 1UL   /* the addresses are reserved; _PageCommit failed */
#define KERNPAT_FILLED    2UL   /* the memory is there and holds the pattern */

typedef struct {
    unsigned long magic;
    unsigned long version;
    unsigned long step;
    unsigned long reservation;  /* the address of the first reserved page, or
                                   0xFFFFFFFF */
    unsigned long pages;        /* KERNPAT_PAGES */
    unsigned long pattern;      /* the address of the first byte of the pattern:
                                   reservation plus one page; 0 unless step is
                                   KERNPAT_FILLED */
    unsigned long reserved;     /* what _PageReserve returned */
    unsigned long committed;    /* what _PageCommit returned; 0: it failed or was
                                   not called */
} KernPatState;

#endif
