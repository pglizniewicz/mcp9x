/*
 * FREEHOOK.VXD - a virtual device for Windows 95 and 98 that can record
 * the calls of the service _PageFree of the virtual machine manager. It is
 * not part of the product. FREERUN.EXE (freerun.c) uses it to show whether
 * a call of _PageFree fails when a driver is unloaded: the driver itself
 * ignores the result of the service.
 *
 * When Windows loads the device, the device installs a hook procedure for
 * the service with Hook_Device_Service; when Windows unloads the device,
 * the device removes the hook with Unhook_Device_Service. If the hook
 * cannot be installed, the load fails. If the hook cannot be removed, the
 * control procedure returns an error for the unload, and the device stays
 * in memory with the hook, which then stores no call until the next
 * FREEHOOK_ARM.
 *
 * The hook procedure copies the two parameters, calls the handler that was
 * there before, and returns its result. Between a FREEHOOK_ARM and the
 * next FREEHOOK_READ it also counts the call and stores the return address
 * of the caller, the first parameter (the handle of the pages) and the
 * result, for the first FREEHOOK_ENTRIES calls.
 *
 * Calls of DeviceIoControl on a handle of the device:
 *
 *   FREEHOOK_ARM    input buffer: a FreeHookArm. Clears count, zero and
 *                   the stored calls (not total) and starts to record.
 *                   Output buffer: a FreeHookArmed with the device
 *                   descriptor block of the device with that name (the
 *                   service Get_DDB), or 0
 *   FREEHOOK_READ   output buffer: a FreeHookRead. Stops recording, unless
 *                   the output buffer is too small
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

/*
 * state of a FreeHookRead. FREEHOOK_BY_WINDOWS: Windows stored the handler
 * that was there before the hook. FREEHOOK_BY_DEVICE: Windows did not
 * store it, so the device stored it; Windows has then not used the header
 * of the hook procedure, and by the Windows 95 DDK the removal of such a
 * hook fails. No run has had this state.
 */
#define FREEHOOK_BY_WINDOWS  1UL
#define FREEHOOK_BY_DEVICE   2UL

typedef struct {
    unsigned long key;          /* FREEHOOK_KEY */
    char name[8];               /* the name of a device, padded with blanks */
} FreeHookArm;

typedef struct {
    unsigned long block;        /* the block of the device named, or 0 */
} FreeHookArmed;

typedef struct {
    unsigned long from;         /* the return address of the call */
    unsigned long handle;       /* the first parameter */
    unsigned long result;       /* what the service returned; 0: it failed */
} FreeHookCall;

typedef struct {
    unsigned long state;        /* FREEHOOK_BY_WINDOWS or FREEHOOK_BY_DEVICE */
    unsigned long total;        /* calls since the device was loaded */
    unsigned long count;        /* calls since FREEHOOK_ARM */
    unsigned long zero;         /* of these, the calls that returned 0 */
    FreeHookCall calls[FREEHOOK_ENTRIES];   /* the first of them */
} FreeHookRead;

#endif
