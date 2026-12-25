/*
 * FREEHOOK.VXD - the device control calls of the device (see freehook.h
 * and freehook.asm). It is not part of the product.
 *
 * The code goes into the segment of freehook.asm, and this file has no
 * data of its own, so the device has one object that stays in memory.
 */
#include "freehook.h"

#pragma code_seg("_LTEXT", "LCODE")

typedef unsigned long DWORD;

#define DIOC_OPEN   0UL
#define DIOC_CLOSE  0xFFFFFFFFUL

#define ERROR_NOT_SUPPORTED         50UL
#define ERROR_INVALID_PARAMETER     87UL
#define ERROR_INSUFFICIENT_BUFFER   122UL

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

extern volatile DWORD hook_state;
extern volatile DWORD hook_armed;
extern volatile DWORD hook_count;
extern volatile DWORD hook_zero;
extern volatile DWORD hook_total;
extern volatile DWORD hook_log[3 * FREEHOOK_ENTRIES];

DWORD __cdecl hook_get_ddb(const char *name);

static DWORD arm(const DiocParams *p)
{
    const FreeHookArm *in = (const FreeHookArm *)p->in_buf;
    FreeHookArmed *to = (FreeHookArmed *)p->out_buf;
    char name[8];
    DWORD i;

    if (in == 0 || p->in_size < sizeof(FreeHookArm) || in->key != FREEHOOK_KEY) {
        return ERROR_INVALID_PARAMETER;
    }
    if (to == 0 || p->out_size < sizeof(FreeHookArmed)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    for (i = 0; i < sizeof(name); i++) {
        name[i] = in->name[i];
    }
    hook_armed = 0;
    for (i = 0; i < 3 * FREEHOOK_ENTRIES; i++) {
        hook_log[i] = 0;
    }
    hook_count = 0;
    hook_zero = 0;
    to->block = hook_get_ddb(name);
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(FreeHookArmed);
    }
    hook_armed = 1;
    return 0;
}

static DWORD get_calls(const DiocParams *p)
{
    FreeHookRead *to = (FreeHookRead *)p->out_buf;
    DWORD i;

    if (to == 0 || p->out_size < sizeof(FreeHookRead)) {
        return ERROR_INSUFFICIENT_BUFFER;
    }
    hook_armed = 0;
    to->state = hook_state;
    to->total = hook_total;
    to->count = hook_count;
    to->zero = hook_zero;
    for (i = 0; i < FREEHOOK_ENTRIES; i++) {
        to->calls[i].from = hook_log[3 * i];
        to->calls[i].handle = hook_log[3 * i + 1];
        to->calls[i].result = hook_log[3 * i + 2];
    }
    if (p->returned != 0) {
        *(DWORD *)p->returned = sizeof(FreeHookRead);
    }
    return 0;
}

DWORD __cdecl hook_dioc(const DiocParams *p)
{
    DWORD code = p->code;

    if (code == DIOC_OPEN || code == DIOC_CLOSE) {
        return 0;
    }
    if (code == FREEHOOK_ARM) {
        return arm(p);
    }
    if (code == FREEHOOK_READ) {
        return get_calls(p);
    }
    return ERROR_NOT_SUPPORTED;
}
