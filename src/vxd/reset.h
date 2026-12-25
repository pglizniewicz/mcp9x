/*
 * reset.h - the reset of the machine without a shutdown of Windows
 * (reset.c, pulse.asm).
 */
#ifndef MCP9X_RESET_H
#define MCP9X_RESET_H

#include "types.h"

/* MCP9X_IOCTL_RESET_ARM. device and process are the fields of the
   parameters of the call that name the handle of the caller (Dioc of
   ioctl.h). Returns 0 or an error code. */
u32 reset_arm(u32 device, u32 process);

/* MCP9X_IOCTL_RESET. Returns an error code when the machine was not reset. */
u32 reset_run(void);

/* A handle of the driver was closed; device and process are the fields of
   the parameters of that message. */
void reset_closed(u32 device, u32 process);

/* The driver will be unloaded. */
void reset_exit(void);

#endif
