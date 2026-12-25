/*
 * disk.c - sectors of whole hard disks through interrupt 13h (PLAN.md
 * 4.2.4).
 *
 * The driver issues the interrupt in the virtual machine of the calling
 * thread, which is the system virtual machine for a Win32 program
 * (int13.asm). The sectors go through s_buffer, which is locked memory of the
 * driver, so the memory of the calling program is not used while the thread
 * has the V86 mutex of Windows.
 *
 * Each call asks for the size of the disk (a write after the check of
 * disk_write()) and refuses a sector that the disk does not have, before
 * it reads or writes one. Measured on Windows 98 SE: the interrupt for a
 * sector far past the end of the disk returned its error after 11.6 s.
 *
 * The function 42h, which takes the number of a sector, is used only for the
 * sectors after the geometry that function 08h reports. The BIOS of one
 * machine of the bench returned other sectors with 42h for its second disk,
 * at the places where they are found by a disk that takes the number for a
 * cylinder and a sector. The driver therefore first compares two sectors of the
 * geometry, read with both functions, and refuses the call when they differ.
 *
 * s_busy is set while a call uses s_buffer; a second call in that time
 * returns ERR_BUSY. The flag is not the one of mem.c, so a read of
 * memory does not fail during a slow disk request.
 */
#include "vmm.h"
#include "ioctl.h"
#include "geom.h"
#include "pages.h"
#include "disk.h"
#include "user.h"

/* The disk address packet of the function 42h, in front of the sectors. */
#define PACKET       16UL
#define BUFFER_SIZE  (PACKET + MCP9X_DISK_SECTORS_MAX * MCP9X_DISK_SECTOR)
typedef char buffer_fits_one_page[BUFFER_SIZE <= PAGE_SIZE ? 1 : -1];

/* The values of the bytes after the first 512 before a read of one sector. */
#define PATTERN(i)  ((u8)((i) * 7 + ((i) >> 8) + 0x5A))

#define FIRST_UNIT  0x80UL
#define CARRY       1UL

/* Functions of interrupt 13h. */
#define FN_READ         0x0200UL    /* + the number of sectors */
#define FN_WRITE        0x0300UL    /* + the number of sectors */
#define FN_GEOMETRY     0x0800UL
#define FN_EXTENSIONS   0x4100UL
#define FN_READ_LBA     0x4200UL
#define FN_WRITE_LBA    0x4300UL    /* AL 0: the BIOS does not verify */
#define FN_SIZE         0x4800UL

/* The status that the BIOS returns in AH for a disk that does not exist:
   01h, invalid function or parameter (both bench systems returned it), or
   07h, no parameters for the drive. */
#define NO_DISK(err)  ((err) == MCP9X_VXD_ERR_BIOS + 1 || (err) == MCP9X_VXD_ERR_BIOS + 7)

/* One interrupt 13h. int13.asm has the same field order. */
typedef struct {
    u32 eax;                /* the registers before and after it */
    u32 ebx;
    u32 ecx;
    u32 edx;
    u32 flags;              /* after it */
    u32 how;                /* INT13_* */
    u32 bytes;              /* of data, 1 to BUFFER_SIZE */
    u8 *data;               /* copied to the memory below 1 MB and back */
} Int13;

/* DS:SI is the address of the data below 1 MB in every call. */
#define INT13_PACKET  1UL   /* data is a packet: its bytes 4 to 7 receive the
                               address of the byte behind it */
#define INT13_BX      2UL   /* ES:BX is the address of the byte PACKET */
#define INT13_DOS     4UL   /* the interrupt is 21h, and DS:DX is the address
                               of the data */

/* Issues the interrupt. Returns 0 when the translation buffer of Windows did
   not have enough free space; the interrupt was not issued then. */
u32 __cdecl int13_call(Int13 *r);

static u8 *s_buffer = 0;        /* BUFFER_SIZE bytes */
static u32 s_busy = 0;

void disk_init(void)
{
    s_buffer = pages_allocate(1);
}

/* No call runs, and vxd_ioctl() refuses new ones (main.c). */
void disk_exit(void)
{
    if (s_buffer) {
        pages_free(s_buffer);
    }
}

/* Returns 0, ERR_NOT_ENOUGH_MEMORY, or the status of the interrupt as an
   error code. The BIOS returns the status 0 in AH with a cleared carry flag,
   except in the function 41h, where AH is a version. */
static u32 int13(Int13 *r, u32 ax, u32 unit, u32 how, u32 bytes)
{
    u32 status;

    r->eax = ax;
    r->edx = (r->edx & 0xFF00UL) | unit;
    r->how = how;
    r->bytes = bytes;
    r->data = s_buffer;
    if (!int13_call(r)) {
        return ERR_NOT_ENOUGH_MEMORY;
    }
    status = (r->eax >> 8) & 0xFF;
    if ((r->flags & CARRY) || (ax != FN_EXTENSIONS && status != 0)) {
        return MCP9X_VXD_ERR_BIOS + status;
    }
    return 0;
}

static void clear(u32 bytes)
{
    u32 i;

    for (i = 0; i < bytes; i++) {
        s_buffer[i] = 0;
    }
}

/* Reads the first sector of a disk without the function 48h, which would
   return the size of a sector. The whole buffer goes to the memory below
   1 MB, so that it can hold a sector of up to 3584 bytes. Returns 0 when
   the read has changed 512 bytes at most. */
static u32 check_sector_size(u32 unit)
{
    Int13 r;
    u32 err;
    u32 i;

    for (i = 0; i < BUFFER_SIZE; i++) {
        s_buffer[i] = PATTERN(i);
    }
    r.ebx = 0;
    r.ecx = 1;
    r.edx = 0;
    err = int13(&r, FN_READ | 1, unit, INT13_BX, BUFFER_SIZE);
    for (i = PACKET + MCP9X_DISK_SECTOR; i < BUFFER_SIZE && !err; i++) {
        if (s_buffer[i] != PATTERN(i)) {
            err = ERR_NOT_SUPPORTED;
        }
    }
    return err;
}

/* Asks for the size and the geometry of a disk. */
static u32 identify(u32 unit, Mcp9xVxdDiskInfo *g)
{
    Int13 r;
    u32 err;

    clear(BUFFER_SIZE);
    r.ebx = 0;
    r.ecx = 0;
    r.edx = 0;
    err = int13(&r, FN_GEOMETRY, unit, 0, PACKET);
    if (err) {
        return NO_DISK(err) ? MCP9X_VXD_ERR_DISK : err;
    }
    geom_from_chs(g, r.ecx, r.edx);
    if (unit - FIRST_UNIT >= g->disks) {
        return MCP9X_VXD_ERR_DISK;
    }
    r.ebx = 0x55AA;
    r.ecx = 0;
    r.edx = 0;
    err = int13(&r, FN_EXTENSIONS, unit, 0, PACKET);
    if (err == ERR_NOT_ENOUGH_MEMORY) {
        return err;
    }
    /* Bit 0 of CX: the functions 42h to 44h, 47h and 48h exist. */
    if (!err && (r.ebx & 0xFFFF) == 0xAA55 && (r.ecx & 1)) {
        clear(BUFFER_SIZE);
        s_buffer[0] = GEOM_BLOCK;
        err = int13(&r, FN_SIZE, unit, 0, 64);
        if (err == ERR_NOT_ENOUGH_MEMORY) {
            return err;
        }
        if (!err) {
            geom_from_block(g, s_buffer);
        }
    }
    if (!g->sectors) {
        return ERR_NOT_SUPPORTED;
    }
    return g->extended ? 0 : check_sector_size(unit);
}

/* Transfers n sectors between the disk and s_buffer + PACKET: a read, or a
   write when `write` is not 0. With by_number it uses the function 42h or
   43h, and otherwise 02h or 03h. */
static u32 transfer(const Mcp9xVxdDiskInfo *g, u32 unit, u32 lba, u32 n, int by_number,
                    int write)
{
    u32 *packet = (u32 *)s_buffer;
    u32 bytes = PACKET + n * MCP9X_DISK_SECTOR;
    Int13 r;
    u32 head;
    u32 err;

    r.ebx = 0;
    r.ecx = 0;
    r.edx = 0;
    if (by_number) {
        packet[0] = PACKET | (n << 16);
        packet[1] = 0;
        packet[2] = lba;
        packet[3] = 0;
        err = int13(&r, write ? FN_WRITE_LBA : FN_READ_LBA, unit, INT13_PACKET, bytes);
        /* The BIOS returns the number of the sectors that it has
           transferred in the packet. The functions 02h and 03h have no
           such number that every BIOS returns. */
        if (!err && packet[0] >> 16 != n) {
            err = write ? ERR_WRITE_FAULT : ERR_READ_FAULT;
        }
        return err;
    }
    r.ecx = geom_cx(g, lba, &head);
    r.edx = head << 8;
    return int13(&r, (write ? FN_WRITE : FN_READ) | n, unit, INT13_BX, bytes);
}

static u32 read_part(const Mcp9xVxdDiskInfo *g, u32 unit, u32 lba, u32 n, int by_number)
{
    return transfer(g, unit, lba, n, by_number, 0);
}

/* Reads one sector with both functions. An error of function 02h is returned
   as it is. When function 42h fails or returns other data, the error is
   ERR_NOT_SUPPORTED, or ERR_NOT_ENOUGH_MEMORY when there was no memory. */
static u32 compare(const Mcp9xVxdDiskInfo *g, u32 unit, u32 lba)
{
    u8 *data = s_buffer + PACKET;
    u8 *kept = data + MCP9X_DISK_SECTOR;
    u32 err = read_part(g, unit, lba, 1, 0);
    u32 i;

    if (err) {
        return err;
    }
    /* A call that reads nothing must not leave the same data in place. */
    for (i = 0; i < MCP9X_DISK_SECTOR; i++) {
        kept[i] = data[i];
        data[i] = (u8)~data[i];
    }
    err = read_part(g, unit, lba, 1, 1);
    for (i = 0; i < MCP9X_DISK_SECTOR && !err; i++) {
        if (data[i] != kept[i]) {
            err = ERR_NOT_SUPPORTED;
        }
    }
    return err == 0 || err == ERR_NOT_ENOUGH_MEMORY ? err : ERR_NOT_SUPPORTED;
}

/* Compares two sectors that both functions can read. It returns 0 when they
   are equal and an error otherwise. This finds a BIOS that misreads every
   number, such as the one named above. It does not find an error that affects
   only higher numbers or only calls with more than one sector, or an error
   with which function 42h returns another sector that has the same content. */
static u32 check_numbers(const Mcp9xVxdDiskInfo *g, u32 unit)
{
    u32 end = geom_by_chs(g);
    u32 err;

    if (end < 2) {
        return ERR_NOT_SUPPORTED;
    }
    err = compare(g, unit, 1);
    return err ? err : compare(g, unit, end - 1);
}

static u32 begin(void)
{
    if (set_flag(&s_busy)) {
        return ERR_BUSY;
    }
    if (!s_buffer) {
        disk_init();
    }
    if (!s_buffer) {
        s_busy = 0;
        return ERR_NOT_ENOUGH_MEMORY;
    }
    return 0;
}

u32 disk_info(u32 disk, u32 buf)
{
    Mcp9xVxdDiskInfo g;
    u32 err = begin();

    if (!err) {
        err = identify(FIRST_UNIT + disk, &g);
        s_busy = 0;
        if (!err) {
            err = user_put(buf, &g, sizeof(g));
        }
    }
    return err;
}

u32 disk_read(u32 disk, u32 lba, u32 count, u32 buf)
{
    Mcp9xVxdDiskInfo g;
    u32 unit = FIRST_UNIT + disk;
    u32 err = begin();

    if (err) {
        return err;
    }
    err = identify(unit, &g);
    if (!err) {
        err = geom_check(&g, lba, count);
    }
    if (!err && lba + count > geom_by_chs(&g)) {
        err = check_numbers(&g, unit);
    }
    while (count != 0 && !err) {
        u32 n = geom_part(&g, lba, count);

        err = read_part(&g, unit, lba, n, lba >= geom_by_chs(&g));
        if (!err) {
            err = user_put(buf, s_buffer + PACKET, n * MCP9X_DISK_SECTOR);
        }
        lba += n;
        buf += n * MCP9X_DISK_SECTOR;
        count -= n;
    }
    s_busy = 0;
    return err;
}

/* Int 21h function 440Dh, minor code 6Fh (Get Drive Map Info), device
   category 08h, for the drives A: to Z:. */
#define FN_GENERIC     0x440DUL
#define DRIVE_MAP      0x086FUL

/* Asks Windows for the drive d (0 is A:). The registers after the interrupt
   are in *r and the structure is in the first MCP9X_DRIVE_INFO bytes of
   s_buffer. Returns 0 when the interrupt was not issued. */
static u32 drive_map(u32 d, Int13 *r)
{
    clear(MCP9X_DRIVE_INFO);
    s_buffer[0] = (u8)MCP9X_DRIVE_INFO;
    r->eax = FN_GENERIC;
    r->ebx = d + 1;
    r->ecx = DRIVE_MAP;
    r->edx = 0;
    r->how = INT13_DOS;
    r->bytes = MCP9X_DRIVE_INFO;
    r->data = s_buffer;
    return int13_call(r);
}

/* 1 when Windows has no drive on the unit: each of the 26 letters is no
   drive, or a drive on another unit. One answer of another kind makes it
   0. */
static u32 no_volume(u32 unit)
{
    Int13 r;
    u32 d;

    for (d = 0; d < MCP9X_DRIVES; d++) {
        if (!drive_map(d, &r) ||
            !geom_off_unit(r.flags & CARRY, r.eax, s_buffer, unit)) {
            return 0;
        }
    }
    return 1;
}

u32 disk_drive_map(u32 buf)
{
    static Mcp9xVxdDriveMap s_map = { { { 0 } } };   /* a value: see the Makefile */
    Int13 r;
    u32 d;
    u32 i;
    u32 err = begin();

    if (err) {
        return err;
    }
    for (d = 0; d < MCP9X_DRIVES; d++) {
        if (!drive_map(d, &r)) {
            s_busy = 0;
            return ERR_NOT_ENOUGH_MEMORY;
        }
        s_map.drive[d].carry = (r.flags & CARRY) ? 1 : 0;
        s_map.drive[d].ax = r.eax & 0xFFFFUL;
        for (i = 0; i < MCP9X_DRIVE_INFO; i++) {
            s_map.drive[d].info[i] = s_buffer[i];
        }
    }
    s_busy = 0;
    return user_put(buf, &s_map, sizeof(s_map));
}

/* IFSMGR.INC of the DDK gives the units 0 to 7 and 80h to 87h for
   Query_PhysLock; the driver asks for the hard disks, 80h to 87h. */
#define LOCK_UNITS 8

u32 disk_locked(u32 disk)
{
    return disk < LOCK_UNITS ? ifsmgr_phys_lock(FIRST_UNIT + disk) : 0;
}

/* Windows does not check the interrupt 13h of a driver against the lock of
   a volume or of a disk. A driver that does not check the lock itself can
   write while a program has files open on the disk, and Windows later
   writes its own copy of a sector over the written one (docs/TESTING.md).
   So the driver writes only when the calling process owns the lock of the
   disk, or when Windows has no drive on the disk: Windows answers the lock
   call for such a disk with 0 and names no owner afterwards. That Windows
   then holds no data of the disk that a write could disagree with is a
   conclusion from the drive letters, not a measurement of its cache. A
   drive whose unit Windows does not know (FFh, as for a CD-ROM drive)
   counts as a drive on another unit (geom_off_unit). The check is made
   once for each call, before the first part. A part that the BIOS has
   written stays written when a later part fails. */
u32 disk_write(u32 disk, u32 lba, u32 count, u32 buf)
{
    Mcp9xVxdDiskInfo g;
    u32 unit = FIRST_UNIT + disk;
    u32 err;

    if (disk >= LOCK_UNITS) {
        return ERR_NOT_LOCKED;
    }
    err = begin();
    if (err) {
        return err;
    }
    if (!ifsmgr_phys_lock(unit) && !no_volume(unit)) {
        s_busy = 0;
        return ERR_NOT_LOCKED;
    }
    err = identify(unit, &g);
    if (!err) {
        err = geom_check(&g, lba, count);
    }
    if (!err && lba + count > geom_by_chs(&g)) {
        err = check_numbers(&g, unit);
    }
    while (count != 0 && !err) {
        u32 n = geom_part(&g, lba, count);

        err = user_get(s_buffer + PACKET, buf, n * MCP9X_DISK_SECTOR);
        if (!err) {
            err = transfer(&g, unit, lba, n, lba >= geom_by_chs(&g), 1);
        }
        lba += n;
        buf += n * MCP9X_DISK_SECTOR;
        count -= n;
    }
    s_busy = 0;
    return err;
}
