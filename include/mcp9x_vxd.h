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

#endif
