/*
 * mcp9x_vxd.h - the interface between MCP9X.EXE and the driver MCP9X.VXD
 * (PLAN.md 4.2.1). Both are built from this file.
 *
 * The daemon opens the driver with CreateFileA and calls it with
 * DeviceIoControl. The input buffer of every call starts with a Mcp9xVxdIn.
 *
 * MCP9X_VXD_INTERFACE identifies the content of this file: the Makefile
 * computes it from the bytes of the file and writes it to obj/vxdid.h. A
 * daemon and a driver that were built from different versions of this file
 * therefore have different values. Only MCP9X_IOCTL_GET_VERSION accepts a
 * caller with another value; its code and its two structures must stay as
 * they are, so that any daemon can request the version of any driver.
 */
#ifndef MCP9X_VXD_H
#define MCP9X_VXD_H

#include "mcp9x_proto.h"

/* Control codes. Windows itself sends 0 when a program opens the driver
   and 0xFFFFFFFF when the program closes the handle. */
#define MCP9X_IOCTL_GET_VERSION  1UL    /* out: a Mcp9xVxdVersion */
#define MCP9X_IOCTL_PHYS_INFO    2UL    /* in: a Mcp9xVxdMem, out: one of the
                                           MCP9X_PHYS_* values, 32 bits */
#define MCP9X_IOCTL_PHYS_READ    3UL    /* in: a Mcp9xVxdMem, out: len bytes */
#define MCP9X_IOCTL_PHYS_WRITE   4UL    /* in: a Mcp9xVxdMem, then len bytes */
#define MCP9X_IOCTL_KERN_READ    5UL    /* in: a Mcp9xVxdMem, out: len bytes */
#define MCP9X_IOCTL_IO_SEQ       6UL    /* in: a Mcp9xVxdIo, then count times a
                                           Mcp9xVxdStep, out: count values,
                                           32 bits each */
#define MCP9X_IOCTL_DISK_INFO    7UL    /* in: a Mcp9xVxdDisk with lba and count
                                           0, out: a Mcp9xVxdDiskInfo */
#define MCP9X_IOCTL_DISK_READ    8UL    /* in: a Mcp9xVxdDisk, out: count sectors */
#define MCP9X_IOCTL_VOL_FLUSH    9UL    /* in: a Mcp9xVxdVolume */
#define MCP9X_IOCTL_RESET_ARM    10UL   /* in: a Mcp9xVxdIn */
#define MCP9X_IOCTL_RESET        11UL   /* in: a Mcp9xVxdIn; returns only when
                                           the machine was not reset */
#define MCP9X_IOCTL_DISK_WRITE   12UL   /* in: a Mcp9xVxdDisk, then count
                                           sectors */
#define MCP9X_IOCTL_LOCK_STATE   13UL   /* in: a Mcp9xVxdDisk with the unit of
                                           a volume in lba and count 0, out:
                                           a Mcp9xVxdLockState */
#define MCP9X_IOCTL_DRIVE_MAP    14UL   /* in: a Mcp9xVxdIn, out: a
                                           Mcp9xVxdDriveMap */

typedef struct {
    MCP9X_U32 size;         /* size of the input structure of the call */
    MCP9X_U32 iface;        /* MCP9X_VXD_INTERFACE of the caller */
} Mcp9xVxdIn;

/* How Windows loaded the driver. */
#define MCP9X_VXD_DYNAMIC  1UL          /* for a program that opened its file */
#define MCP9X_VXD_STATIC   2UL          /* at the start of Windows */

typedef struct {
    MCP9X_U32 size;         /* size of this structure */
    MCP9X_U32 iface;        /* MCP9X_VXD_INTERFACE of the driver */
    MCP9X_U32 version;      /* MCP9X_DAEMON_VERSION of the build of the driver */
    MCP9X_U32 load;         /* MCP9X_VXD_DYNAMIC or MCP9X_VXD_STATIC */
} Mcp9xVxdVersion;

/* A range of memory: physical addresses for PHYS_*, linear addresses of
   the system (from MCP9X_KERN_FIRST on) for KERN_READ. */
#define MCP9X_MEM_MAX     0x10000UL     /* the largest len */
#define MCP9X_KERN_FIRST  0xC0000000UL
#define MCP9X_MEM_DEVICE  1UL           /* PHYS_READ: read device memory too */

typedef struct {
    Mcp9xVxdIn head;
    MCP9X_U32 addr;
    MCP9X_U32 len;          /* 1 to MCP9X_MEM_MAX */
    MCP9X_U32 flags;        /* 0 or MCP9X_MEM_DEVICE */
} Mcp9xVxdMem;

/* PHYS_INFO: the pages of the range that the memory manager of Windows
   uses as RAM. */
#define MCP9X_PHYS_NONE  0UL
#define MCP9X_PHYS_SOME  1UL
#define MCP9X_PHYS_ALL   2UL

/* The error of a read without MCP9X_MEM_DEVICE whose range has a page that
   is neither RAM nor the ROM of the BIOS. Reading a register of a device can change the
   state of the device. (ERROR_INVALID_ADDRESS of Win32) */
#define MCP9X_VXD_ERR_DEVICE  487UL

/* Port reads and writes, which the driver makes one after the other with
   the interrupts off. */
typedef struct {
    Mcp9xVxdIn head;
    MCP9X_U32 count;        /* 1 to MCP9X_IO_STEPS_MAX */
} Mcp9xVxdIo;

typedef struct {
    MCP9X_U32 op;           /* MCP9X_IO_IN or MCP9X_IO_OUT */
    MCP9X_U32 port;         /* the last byte is at most at FFFFh */
    MCP9X_U32 width;        /* 1, 2 or 4 bytes */
    MCP9X_U32 value;        /* of an MCP9X_IO_OUT; its output value is 0 */
} Mcp9xVxdStep;

/* Sectors of a whole hard disk, through interrupt 13h. One call transfers at
   most as many sectors as fit into the translation buffer of Windows, which
   has 4096 bytes on the bench systems. */
#define MCP9X_DISK_SECTOR       512UL
#define MCP9X_DISK_SECTORS_MAX  7UL
#define MCP9X_DISKS_MAX         128UL

typedef struct {
    Mcp9xVxdIn head;
    MCP9X_U32 disk;         /* 0 for the first hard disk, the BIOS drive 80h */
    MCP9X_U32 lba;          /* the first sector, from the start of the disk */
    MCP9X_U32 count;        /* 1 to MCP9X_DISK_SECTORS_MAX */
} Mcp9xVxdDisk;

typedef struct {
    MCP9X_U32 disks;        /* the number of hard disks that the BIOS reports */
    MCP9X_U32 sectors;      /* the number of sectors that DISK_READ can address */
    MCP9X_U32 extended;     /* 1: `sectors` comes from function 48h */
    MCP9X_U32 cylinders;    /* the geometry of function 08h; per_track is 0 */
    MCP9X_U32 heads;        /* when it returned none */
    MCP9X_U32 per_track;
} Mcp9xVxdDiskInfo;

/* DRIVE_MAP: what Windows answers to Get Drive Map Info (Interrupt 21h
   Function 440Dh, minor code 6Fh) for the drives A: to Z:, when the driver
   issues the interrupt. */
#define MCP9X_DRIVES      26UL
#define MCP9X_DRIVE_INFO  16UL

typedef struct {
    MCP9X_U32 carry;        /* the carry flag after the interrupt */
    MCP9X_U32 ax;           /* AX after it: with the carry flag an error code */
    unsigned char info[MCP9X_DRIVE_INFO];   /* the DRIVE_MAP_INFO structure:
                               its byte 2 are flags, its byte 3 is the unit
                               of interrupt 13h, FFh when Windows has none */
} Mcp9xVxdDriveEntry;

typedef struct {
    Mcp9xVxdDriveEntry drive[MCP9X_DRIVES];     /* [0] is A: */
} Mcp9xVxdDriveMap;

/* LOCK_STATE: what the file system manager of Windows says about the locks
   of a disk and of a volume. */
typedef struct {
    MCP9X_U32 disk_owner;   /* 1: the calling process owns the lock of the disk */
    MCP9X_U32 error;        /* of the question about the volume; 0: the next
                               three members are valid */
    MCP9X_U32 level;        /* of the lock of the volume; FFFFFFFFh: none */
    MCP9X_U32 flags;        /* the permissions of that lock */
    MCP9X_U32 owner;        /* a number that Windows has for its owner */
} Mcp9xVxdLockState;

/* VOL_FLUSH: Windows writes the changed data that it holds for a volume to
   the disk. An error is one of Win32, such as ERROR_INVALID_DRIVE for a unit
   without a drive. */
#define MCP9X_UNITS_MAX  26UL

typedef struct {
    Mcp9xVxdIn head;
    MCP9X_U32 unit;         /* 0 for A: */
} Mcp9xVxdVolume;

/* The reset of the machine without a shutdown of Windows (PLAN.md 4.2.3).
   RESET writes the changed data of the volumes C: to Z: to the disks, one
   volume after the other, and then makes the keyboard controller pulse the
   reset line of the processor. The driver has a time-out that sends the
   same pulse: RESET sets it to MCP9X_RESET_UNIT_MS before each volume, so
   a volume whose data is not written in that time is reset in the middle of
   the write. When Windows sets no time-out, RESET does not flush the
   volumes that are left and sends the pulse at once.
   RESET_ARM sets the time-out to MCP9X_RESET_ARM_MS for what the caller
   does before RESET, and returns ERROR_NOT_ENOUGH_MEMORY of Win32 when
   Windows set none. The driver cancels this time-out when the handle of
   that call is closed.
   RESET returns only when the machine still runs after the pulse
   (ERROR_GEN_FAILURE of Win32), or when the keyboard controller did not
   take the command (MCP9X_VXD_ERR_KBC, ERROR_TIMEOUT of Win32). Both calls
   return ERROR_BUSY while another thread is in RESET. */
#define MCP9X_RESET_ARM_MS   30000UL
#define MCP9X_RESET_UNIT_MS  60000UL
#define MCP9X_RESET_FIRST    2UL        /* the unit of C: */
#define MCP9X_VXD_ERR_KBC    1460UL

/* Errors of the DISK calls: the disk does not exist (ERROR_BAD_UNIT of
   Win32), a sector is past the end of the disk (ERROR_SECTOR_NOT_FOUND),
   and MCP9X_VXD_ERR_BIOS plus the status that interrupt 13h returned in AH. */
#define MCP9X_VXD_ERR_DISK    20UL
#define MCP9X_VXD_ERR_SECTOR  27UL
#define MCP9X_VXD_ERR_BIOS    MCP9X_DISK_BIOS_ERROR

#endif
