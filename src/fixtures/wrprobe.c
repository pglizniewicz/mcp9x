/*
 * WRPROBE - makes volume lock calls and sector writes of the driver, one
 * after the other, for the measurements of the sector writes (PLAN.md
 * 4.2.4, docs/TESTING.md).
 *
 * Usage: WRPROBE.EXE outfile step [step ...]
 *
 * The program opens the driver MCP9X.VXD, which must be loaded, and makes
 * the steps in their order. It writes one line for each step to outfile:
 * the step, and what the call returned. Numbers in the steps are
 * hexadecimal. A step that fails does not end the program.
 *
 *   map              Get Drive Map Info (Interrupt 21h Function 440Dh,
 *                    minor code 6Fh) for C: to Z:, a line for each drive.
 *                    Drives for which the call returned the same error are
 *                    in one line.
 *   kmap             the same call for A: to Z:, made by this program and
 *                    made by the driver, a line for each drive for which
 *                    one of the two returned no error 15, and the number
 *                    of drives for which the two answers differ
 *   dev:D            Get Device Parameters (minor code 60h) of drive D,
 *                    with the device category 08h and then with 48h: the
 *                    sector size, the hidden sectors and the two numbers
 *                    of sectors of the volume
 *   lock:D:L:P       Lock Logical Volume (4Ah) of drive D at level L with
 *                    the permissions P
 *   unlock:D         Unlock Logical Volume (6Ah)
 *   plock:U:L:P      Lock Physical Volume (4Bh) of the unit U of interrupt
 *                    13h (80 is the first hard disk)
 *   punlock:U        Unlock Physical Volume (6Bh)
 *   state:D          the minor code 70h for drive D; the line has AX and
 *                    CX after the call
 *   ls:K:D           the driver asks the file system manager of Windows
 *                    whether this program owns the lock of the hard disk
 *                    K, and for the lock of drive D
 *   w:K:S:T          the driver writes the sector S of the hard disk K (0
 *                    is the first): the text "WRPROBE", the byte T, the
 *                    number S as 8 digits, and then the bytes (i xor T)
 *   r:K:S            the driver reads the sector S of the hard disk K; the
 *                    line has its first 24 bytes
 *   wp:K:S:O:HEX     the driver reads the sector S of the hard disk K, the
 *                    program replaces the bytes from the offset O with the
 *                    bytes HEX (two digits each), and the driver writes
 *                    the sector
 *   fr:PATH:O        opens the file PATH, reads 24 bytes at the offset O
 *                    and closes it; PATH has no colon after the drive
 *                    letter, as in D\TEST.DAT
 *   fw:PATH:O:T      opens the file PATH and writes 16 bytes T at the
 *                    offset O
 *   fn:PATH:T        makes the new file PATH and writes 16 bytes T to it
 *   hold:PATH        opens the file for reading and keeps it open until
 *                    the program ends
 *   flush:N          the driver writes the cached data of the unit N to
 *                    the disk (2 is C:)
 *   sleep:MS         waits
 *
 * Every lock that the program has taken and not released is released by
 * Windows when the program ends.
 */
#include <windows.h>
#include <string.h>

#include "mcp9x_vxd.h"
#include "vxdid.h"

#define LOADED   "\\\\.\\MCP9X"
#define VWIN32_DIOC_DOS_IOCTL  1
#define CARRY    1
#define SECTOR   512

typedef struct {
    DWORD ebx;
    DWORD edx;
    DWORD ecx;
    DWORD eax;
    DWORD edi;
    DWORD esi;
    DWORD flags;
} Regs;

#pragma pack(push, 1)
typedef struct {
    BYTE  allocation;
    BYTE  length;
    BYTE  flags;
    BYTE  unit;
    DWORD associated;
    DWORD start_low;
    DWORD start_high;
} DriveMap;

typedef struct {
    Mcp9xVxdDisk in;
    BYTE         data[SECTOR];
} WriteCall;
#pragma pack(pop)

static HANDLE s_out;
static HANDLE s_vwin32;
static HANDLE s_driver;

static void put(const char *text)
{
    DWORD written;

    WriteFile(s_out, text, (DWORD)lstrlenA(text), &written, NULL);
    FlushFileBuffers(s_out);
}

/* Returns 0, the DOS error code of the call, or 10000 plus the Win32 error
   when DeviceIoControl itself failed. */
static DWORD dos_ioctl(Regs *regs)
{
    DWORD got = 0;

    regs->flags = CARRY;
    if (!DeviceIoControl(s_vwin32, VWIN32_DIOC_DOS_IOCTL, regs, sizeof(*regs), regs,
                         sizeof(*regs), &got, NULL)) {
        return 10000 + GetLastError();
    }
    if (regs->flags & CARRY) {
        DWORD err = regs->eax & 0xFFFF;

        return err ? err : 9999;
    }
    return 0;
}

static DWORD generic(DWORD bx, DWORD minor, DWORD dx, Regs *regs)
{
    ZeroMemory(regs, sizeof(*regs));
    regs->eax = 0x440D;
    regs->ebx = bx;
    regs->ecx = 0x0800 | minor;
    regs->edx = dx;
    return dos_ioctl(regs);
}

/* Get Drive Map Info for every drive letter, asked from here and asked by
   the driver. The two answers for a drive are the same when both have the
   same error, or both have none and the same 16 bytes. */
static void kmap(void)
{
    static Mcp9xVxdDriveMap ring0;
    char text[300];
    char none[80];
    Mcp9xVxdIn in;
    DriveMap info;
    Regs regs;
    DWORD got = 0;
    DWORD d, err, error0, differ = 0;
    int n, same, quiet = 0;

    in.size = sizeof(in);
    in.iface = MCP9X_VXD_INTERFACE;
    ZeroMemory(&ring0, sizeof(ring0));
    err = DeviceIoControl(s_driver, MCP9X_IOCTL_DRIVE_MAP, &in, sizeof(in), &ring0,
                          sizeof(ring0), &got, NULL) ? 0 : GetLastError();
    wsprintfA(text, "kmap: call error %lu, %lu bytes\r\n", err, got);
    put(text);
    if (err) {
        return;
    }
    none[0] = '\0';
    for (d = 1; d <= MCP9X_DRIVES; d++) {
        const Mcp9xVxdDriveEntry *e = &ring0.drive[d - 1];
        const DriveMap *k = (const DriveMap *)e->info;

        ZeroMemory(&info, sizeof(info));
        info.allocation = sizeof(info);
        err = generic(d, 0x6F, (DWORD)&info, &regs);
        error0 = e->carry ? e->ax : 0;
        same = err == error0 && e->carry <= 1 &&
               (err != 0 || !memcmp(&info, e->info, sizeof(info)));
        differ += !same;
        if (same && err == 15) {
            none[quiet++] = ' ';
            none[quiet++] = (char)('A' + d - 1);
            none[quiet] = '\0';
            continue;
        }
        n = wsprintfA(text, "kmap %c: program error %lu", (int)('A' + d - 1), err);
        if (!err) {
            n += wsprintfA(text + n, " length %u flags %02X unit %02X associated %08lX start "
                                     "%08lX%08lX", info.length, info.flags, info.unit,
                           info.associated, info.start_high, info.start_low);
        }
        n += wsprintfA(text + n, "; driver carry %lu ax %04lX", (DWORD)e->carry,
                       (DWORD)e->ax);
        if (!e->carry) {
            n += wsprintfA(text + n, " length %u flags %02X unit %02X associated %08lX start "
                                     "%08lX%08lX", k->length, k->flags, k->unit,
                           k->associated, k->start_high, k->start_low);
        }
        wsprintfA(text + n, "; %s\r\n", same ? "the same" : "DIFFERENT");
        put(text);
    }
    wsprintfA(text, "kmap error 15 from both:%s\r\n", none);
    put(text);
    wsprintfA(text, "kmap: %lu of %lu drives differ\r\n", differ, (DWORD)MCP9X_DRIVES);
    put(text);
}

/* The next number of the step, after a colon. */
static DWORD number(const char **p)
{
    DWORD value = 0;

    if (**p == ':') {
        (*p)++;
    }
    for (;; (*p)++) {
        char c = **p;

        if (c >= '0' && c <= '9') {
            value = value * 16 + (DWORD)(c - '0');
        } else if (c >= 'A' && c <= 'F') {
            value = value * 16 + (DWORD)(c - 'A' + 10);
        } else if (c >= 'a' && c <= 'f') {
            value = value * 16 + (DWORD)(c - 'a' + 10);
        } else {
            return value;
        }
    }
}

/* The number of the drive whose letter follows a colon: 1 for A:. */
static DWORD drive(const char **p)
{
    DWORD d;

    if (**p == ':') {
        (*p)++;
    }
    d = (DWORD)((**p | 0x20) - 'a' + 1);
    (*p)++;
    return d;
}

static void hex(char *to, const BYTE *from, int count)
{
    int i;

    for (i = 0; i < count; i++) {
        wsprintfA(to + 2 * i, "%02X", from[i]);
    }
}

static void map(void)
{
    char text[160];
    DWORD errors[27];
    DriveMap info;
    Regs regs;
    DWORD d;
    DWORD e;

    for (d = 3; d <= 26; d++) {
        ZeroMemory(&info, sizeof(info));
        info.allocation = sizeof(info);
        errors[d] = generic(d, 0x6F, (DWORD)&info, &regs);
        if (errors[d]) {
            continue;
        }
        wsprintfA(text, "map %c: length %u flags %02X unit %02X associated %08lX start "
                        "%08lX%08lX\r\n", (int)('A' + d - 1), info.length, info.flags,
                  info.unit, info.associated, info.start_high, info.start_low);
        put(text);
    }
    for (d = 3; d <= 26; d++) {
        int n;

        if (!errors[d]) {
            continue;
        }
        n = wsprintfA(text, "map error %lu:", errors[d]);
        for (e = d; e <= 26; e++) {
            if (errors[e] == errors[d]) {
                n += wsprintfA(text + n, " %c", (int)('A' + e - 1));
                if (e != d) {
                    errors[e] = 0;
                }
            }
        }
        lstrcatA(text, "\r\n");
        put(text);
    }
}

/* The numbers of a volume that its device parameters hold. `category` is
   08h, or 48h for the form with the BPB of FAT32. */
static void device(DWORD d, DWORD category)
{
    BYTE params[256];
    char text[200];
    Regs regs;
    DWORD err;

    ZeroMemory(params, sizeof(params));
    params[0] = 1;      /* the BPB of the medium in the drive */
    ZeroMemory(&regs, sizeof(regs));
    regs.eax = 0x440D;
    regs.ebx = d;
    regs.ecx = (category << 8) | 0x60;
    regs.edx = (DWORD)params;
    err = dos_ioctl(&regs);
    wsprintfA(text, "dev %c: category %02lX: error %lu, type %u, sector %u bytes, hidden %lu, "
                    "sectors %u and %lu, per track %u, heads %u\r\n", (int)('A' + d - 1),
              category, err, params[1], *(WORD *)(params + 7), *(DWORD *)(params + 24),
              *(WORD *)(params + 15), *(DWORD *)(params + 28), *(WORD *)(params + 20),
              *(WORD *)(params + 22));
    put(text);
}

static DWORD disk_call(DWORD code, DWORD disk, DWORD lba, BYTE *data, DWORD tag)
{
    WriteCall call;
    DWORD got = 0;
    DWORD i;
    BOOL ok;

    call.in.head.size = sizeof(call.in);
    call.in.head.iface = MCP9X_VXD_INTERFACE;
    call.in.disk = disk;
    call.in.lba = lba;
    call.in.count = 1;
    if (code == MCP9X_IOCTL_DISK_READ) {
        ok = DeviceIoControl(s_driver, code, &call.in, sizeof(call.in), data, SECTOR, &got,
                             NULL);
    } else {
        char digits[12];

        wsprintfA(digits, "%08lX", lba);
        memcpy(call.data, "WRPROBE", 7);
        call.data[7] = (BYTE)tag;
        memcpy(call.data + 8, digits, 8);
        for (i = 16; i < SECTOR; i++) {
            call.data[i] = (BYTE)(i ^ tag);
        }
        ok = DeviceIoControl(s_driver, code, &call, sizeof(call), NULL, 0, &got, NULL);
    }
    return ok ? 0 : GetLastError();
}

/* Writes the sector `data` through the driver. */
static DWORD disk_put(DWORD disk, DWORD lba, const BYTE *data)
{
    WriteCall call;
    DWORD got = 0;

    call.in.head.size = sizeof(call.in);
    call.in.head.iface = MCP9X_VXD_INTERFACE;
    call.in.disk = disk;
    call.in.lba = lba;
    call.in.count = 1;
    memcpy(call.data, data, SECTOR);
    return DeviceIoControl(s_driver, MCP9X_IOCTL_DISK_WRITE, &call, sizeof(call), NULL, 0, &got,
                           NULL) ? 0 : GetLastError();
}

static int digit(char c)
{
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    c |= 0x20;
    return c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
}

/* write: 0 reads, 1 writes to a file that exists, 2 makes the file. */
static void file_step(const char *p, int write)
{
    char path[MAX_PATH];
    char text[200];
    BYTE data[24];
    DWORD done = 0;
    DWORD err = 0;
    DWORD offset;
    DWORD tag;
    HANDLE file;
    static const char *const kind[] = { "fr", "fw", "fn" };
    int n = 0;

    if (*p == ':') {
        p++;
    }
    path[n++] = *p++;
    path[n++] = ':';
    while (*p && *p != ':' && *p != ' ' && n < MAX_PATH - 1) {
        path[n++] = *p++;
    }
    path[n] = '\0';
    offset = write == 2 ? 0 : number(&p);
    tag = number(&p);
    file = CreateFileA(path, write ? GENERIC_WRITE : GENERIC_READ,
                       FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                       write == 2 ? CREATE_NEW : OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        wsprintfA(text, "%s %s: not opened, error %lu\r\n", kind[write], path,
                  GetLastError());
        put(text);
        return;
    }
    ZeroMemory(data, sizeof(data));
    if (SetFilePointer(file, (LONG)offset, NULL, FILE_BEGIN) == 0xFFFFFFFFUL) {
        err = GetLastError();
    } else if (write) {
        FillMemory(data, 16, (BYTE)tag);
        if (!WriteFile(file, data, 16, &done, NULL)) {
            err = GetLastError();
        }
    } else if (!ReadFile(file, data, sizeof(data), &done, NULL)) {
        err = GetLastError();
    }
    CloseHandle(file);
    n = wsprintfA(text, "%s %s at %lX: error %lu, %lu bytes ", kind[write], path, offset, err,
                  done);
    hex(text + n, data, write ? 16 : 24);
    lstrcatA(text, "\r\n");
    put(text);
}

static void step(const char *p)
{
    BYTE data[SECTOR];
    char text[200];
    Regs regs;
    DWORD a, b, c, err;
    int n;

    if (!lstrcmpA(p, "map")) {
        map();
        return;
    }
    if (!lstrcmpA(p, "kmap")) {
        kmap();
        return;
    }
    if (p[0] == 'f' && (p[1] == 'r' || p[1] == 'w' || p[1] == 'n') && p[2] == ':') {
        file_step(p + 2, p[1] == 'r' ? 0 : p[1] == 'w' ? 1 : 2);
        return;
    }
    if (!memcmp(p, "hold:", 5)) {
        char path[MAX_PATH];
        HANDLE file;

        p += 5;
        n = 0;
        path[n++] = *p++;
        path[n++] = ':';
        while (*p && *p != ':' && *p != ' ' && n < MAX_PATH - 1) {
            path[n++] = *p++;
        }
        path[n] = '\0';
        file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        wsprintfA(text, "hold %s: error %lu\r\n", path,
                  file == INVALID_HANDLE_VALUE ? GetLastError() : 0);
        put(text);
        return;
    }
    if (!memcmp(p, "dev:", 4)) {
        p += 3;
        a = drive(&p);
        device(a, 0x08);
        device(a, 0x48);
        return;
    }
    if (!memcmp(p, "lock:", 5)) {
        p += 4;
        a = drive(&p);
        b = number(&p);
        c = number(&p);
        err = generic((b << 8) | a, 0x4A, c, &regs);
        wsprintfA(text, "lock %c: level %lu permissions %lu: error %lu\r\n",
                  (int)('A' + a - 1), b, c, err);
    } else if (!memcmp(p, "unlock:", 7)) {
        p += 6;
        a = drive(&p);
        err = generic(a, 0x6A, 0, &regs);
        wsprintfA(text, "unlock %c: error %lu\r\n", (int)('A' + a - 1), err);
    } else if (!memcmp(p, "plock:", 6)) {
        p += 5;
        a = number(&p);
        b = number(&p);
        c = number(&p);
        err = generic((b << 8) | a, 0x4B, c, &regs);
        wsprintfA(text, "plock %02lX level %lu permissions %lu: error %lu\r\n", a, b, c, err);
    } else if (!memcmp(p, "punlock:", 8)) {
        p += 7;
        a = number(&p);
        err = generic(a, 0x6B, 0, &regs);
        wsprintfA(text, "punlock %02lX: error %lu\r\n", a, err);
    } else if (!memcmp(p, "state:", 6)) {
        p += 5;
        a = drive(&p);
        err = generic(a, 0x70, 0, &regs);
        wsprintfA(text, "state %c: error %lu, AX %04lX CX %04lX\r\n", (int)('A' + a - 1), err,
                  regs.eax & 0xFFFF, regs.ecx & 0xFFFF);
    } else if (!memcmp(p, "ls:", 3)) {
        Mcp9xVxdLockState state;
        Mcp9xVxdDisk in;
        DWORD got = 0;

        p += 2;
        a = number(&p);
        b = drive(&p);
        in.head.size = sizeof(in);
        in.head.iface = MCP9X_VXD_INTERFACE;
        in.disk = a;
        in.lba = b - 1;
        in.count = 0;
        ZeroMemory(&state, sizeof(state));
        err = DeviceIoControl(s_driver, MCP9X_IOCTL_LOCK_STATE, &in, sizeof(in), &state,
                              sizeof(state), &got, NULL) ? 0 : GetLastError();
        wsprintfA(text, "ls disk %lu owner %lu; %c: error %lu level %08lX flags %08lX owner "
                        "%08lX; call error %lu\r\n", a, (DWORD)state.disk_owner,
                  (int)('A' + b - 1), (DWORD)state.error, (DWORD)state.level,
                  (DWORD)state.flags, (DWORD)state.owner, err);
    } else if (p[0] == 'w' && p[1] == 'p' && p[2] == ':') {
        p += 2;
        a = number(&p);
        b = number(&p);
        c = number(&p);
        if (*p == ':') {
            p++;
        }
        n = 0;
        err = disk_call(MCP9X_IOCTL_DISK_READ, a, b, data, 0);
        if (!err) {
            while (c + (DWORD)n < SECTOR && digit(p[0]) >= 0 && digit(p[1]) >= 0) {
                data[c + (DWORD)n] = (BYTE)(digit(p[0]) * 16 + digit(p[1]));
                n++;
                p += 2;
            }
            err = disk_put(a, b, data);
        }
        wsprintfA(text, "wp disk %lu sector %lX offset %lX, %d bytes: error %lu\r\n", a, b, c, n,
                  err);
    } else if (p[0] == 'w' && p[1] == ':') {
        p += 1;
        a = number(&p);
        b = number(&p);
        c = number(&p);
        err = disk_call(MCP9X_IOCTL_DISK_WRITE, a, b, NULL, c);
        wsprintfA(text, "w disk %lu sector %lX tag %02lX: error %lu\r\n", a, b, c, err);
    } else if (p[0] == 'r' && p[1] == ':') {
        p += 1;
        a = number(&p);
        b = number(&p);
        ZeroMemory(data, sizeof(data));
        err = disk_call(MCP9X_IOCTL_DISK_READ, a, b, data, 0);
        n = wsprintfA(text, "r disk %lu sector %lX: error %lu ", a, b, err);
        hex(text + n, data, 24);
        lstrcatA(text, "\r\n");
    } else if (!memcmp(p, "flush:", 6)) {
        Mcp9xVxdVolume in;
        DWORD got = 0;

        p += 5;
        a = number(&p);
        in.head.size = sizeof(in);
        in.head.iface = MCP9X_VXD_INTERFACE;
        in.unit = a;
        err = DeviceIoControl(s_driver, MCP9X_IOCTL_VOL_FLUSH, &in, sizeof(in), NULL, 0, &got,
                              NULL) ? 0 : GetLastError();
        wsprintfA(text, "flush unit %lu: error %lu\r\n", a, err);
    } else if (!memcmp(p, "sleep:", 6)) {
        p += 5;
        a = number(&p);
        Sleep(a);
        wsprintfA(text, "sleep %lX\r\n", a);
    } else {
        wsprintfA(text, "unknown step\r\n");
    }
    put(text);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char text[80];
    char *p;

    (void)inst;
    (void)prev;
    (void)show;
    for (p = cmd; *p && *p != ' '; p++) {
        /* the end of the file name */
    }
    if (*p) {
        *p++ = '\0';
    }
    s_out = CreateFileA(cmd, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    s_vwin32 = CreateFileA("\\\\.\\vwin32", 0, 0, NULL, 0, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    s_driver = CreateFileA(LOADED, 0, 0, NULL, 0, 0, NULL);
    wsprintfA(text, "opened: vwin32 %d, driver %d\r\n", s_vwin32 != INVALID_HANDLE_VALUE,
              s_driver != INVALID_HANDLE_VALUE);
    put(text);
    while (*p) {
        char *end;

        while (*p == ' ') {
            p++;
        }
        for (end = p; *end && *end != ' '; end++) {
            /* the end of the step */
        }
        if (end != p) {
            char kept = *end;

            *end = '\0';
            step(p);
            *end = kept;
        }
        p = end;
    }
    put("done\r\n");
    CloseHandle(s_driver);
    CloseHandle(s_vwin32);
    CloseHandle(s_out);
    return 0;
}
