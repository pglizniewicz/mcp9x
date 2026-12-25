/*
 * FREEHOOK.VXD - a virtual device for Windows 95 and 98 that records the
 * calls of the service _PageFree of the virtual machine manager while it
 * is loaded. It is not part of the product. FREERUN.EXE (freerun.c) uses
 * it to show whether a driver's unload makes a _PageFree that fails: the
 * driver itself drops the result of the service.
 *
 * When Windows loads the device, it installs a hook procedure for the
 * service with Hook_Device_Service; when Windows unloads it, it removes
 * the hook with Unhook_Device_Service. If the hook cannot be installed, the
 * load fails. If it cannot be removed, the device refuses the unload and
 * stays in memory with the hook, which then only passes the calls on.
 *
 * The hook procedure copies the two parameters, calls the handler that was
 * there before, and returns its result. Between a FREEHOOK_ARM and the
 * next FREEHOOK_READ it also counts the call and stores the return address
 * of the caller, the first parameter (the handle of the pages) and the
 * result, for the first FREEHOOK_ENTRIES calls.
 *
 * Calls of DeviceIoControl on a handle of the device:
 *
 *   FREEHOOK_ARM    input buffer: a FreeHookArm. Clears the counters and
 *                   the stored calls and starts to record. Output buffer:
 *                   a FreeHookArmed with the device descriptor block of the
 *                   device with that name (the service Get_DDB), or 0
 *   FREEHOOK_READ   stops to record. Output buffer: a FreeHookRead
 *
 * Without FREEHOOK_KEY at the start of its input buffer FREEHOOK_ARM does
 * nothing and returns ERROR_INVALID_PARAMETER.
 */
#ifndef FREEHOOK_H
#define FREEHOOK_H

#define FREEHOOK_KEY      0x45455246UL   /* "FREE" */

#define FREEHOOK_ARM      1UL
#define FREEHOOK_READ     2UL

#define FREEHOOK_ENTRIES  32

/* state of a FreeHookRead */
#define FREEHOOK_BY_WINDOWS  1UL    /* Windows stored the handler before the hook */
#define FREEHOOK_BY_DRIVER   2UL    /* Windows did not, so the hook has no header
                                       that Windows knows and cannot be removed */

typedef struct {
    unsigned long key;          /* FREEHOOK_KEY */
    char name[8];               /* the name of a device, padded with blanks */
} FreeHookArm;

typedef struct {
    unsigned long block;        /* its device descriptor block, or 0 */
} FreeHookArmed;

typedef struct {
    unsigned long from;         /* the return address of the call */
    unsigned long handle;       /* the first parameter */
    unsigned long result;       /* what the service returned; 0: it failed */
} FreeHookCall;

typedef struct {
    unsigned long state;        /* FREEHOOK_BY_WINDOWS or FREEHOOK_BY_DRIVER */
    unsigned long total;        /* calls since the device was loaded */
    unsigned long count;        /* calls since FREEHOOK_ARM */
    unsigned long zero;         /* of these, the calls that returned 0 */
    FreeHookCall calls[FREEHOOK_ENTRIES];   /* the first `count` of them */
} FreeHookRead;

#endif
