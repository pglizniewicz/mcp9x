/*
 * hw_vol.c - sectors and locks of logical volumes without the driver
 * (docs/PROTOCOL.md, HW_SECTOR_*, HW_VOL_*). Windows 9x only: the calls
 * go to VWIN32 through DeviceIoControl. They run on the io worker.
 *
 * Reading and writing use Int 21h function 7305h from Windows 95 OSR2 on
 * (build 1111; it is the one call that works on FAT32) and Int 25h/26h on
 * the earlier builds.
 */
#include "mcp9x.h"

#define VWIN32_DIOC_DOS_IOCTL     1
#define VWIN32_DIOC_DOS_INT25     2
#define VWIN32_DIOC_DOS_INT26     3
#define VWIN32_DIOC_DOS_DRIVEINFO 6

#define CARRY        1
#define SECTOR       512
#define MAX_SECTORS  64
#define OSR2_BUILD   1111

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
    DWORD start;
    WORD  count;
    DWORD buffer;
} DiskIo;
#pragma pack(pop)

static HANDLE s_vwin32 = INVALID_HANDLE_VALUE;
static u8     s_locked[26];         /* 1 + lock level, 0 = not locked */
static u32    s_lock_owner[26];     /* session that took the lock */

static int open_vwin32(void)
{
    if (!(g_sys.caps & MCP9X_CAP_WIN9X)) {
        return 0;
    }
    if (s_vwin32 == INVALID_HANDLE_VALUE) {
        s_vwin32 = CreateFileA("\\\\.\\vwin32", 0, 0, NULL, 0, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    }
    return s_vwin32 != INVALID_HANDLE_VALUE;
}

/* Returns 0, or the error: the DOS error code of the call (AX), or a
   Win32 code when DeviceIoControl itself failed. */
static DWORD dos_call(DWORD code, Regs *regs)
{
    DWORD got = 0;

    regs->flags = CARRY;
    if (!DeviceIoControl(s_vwin32, code, regs, sizeof(*regs), regs, sizeof(*regs), &got, NULL)) {
        DWORD err = GetLastError();

        return err ? err : ERROR_GEN_FAILURE;
    }
    if (regs->flags & CARRY) {
        DWORD err = regs->eax & 0xFFFF;

        return err ? err : ERROR_GEN_FAILURE;
    }
    return 0;
}

static int has_7305(void)
{
    return (g_sys.os_build & 0xFFFF) >= OSR2_BUILD;
}

static DWORD sector_io(u8 drive, u32 sector, u16 count, u8 *data, int write)
{
    DiskIo dio;
    Regs regs;

    dio.start = sector;
    dio.count = count;
    dio.buffer = (DWORD)data;
    mem_zero(&regs, sizeof(regs));
    regs.ebx = (DWORD)&dio;
    regs.ecx = 0xFFFF;
    if (has_7305()) {
        regs.eax = 0x7305;
        regs.edx = (DWORD)drive + 1;
        regs.esi = write ? 1 : 0;
        return dos_call(VWIN32_DIOC_DOS_DRIVEINFO, &regs);
    }
    regs.eax = drive;
    return dos_call(write ? VWIN32_DIOC_DOS_INT26 : VWIN32_DIOC_DOS_INT25, &regs);
}

/* Int 21h 440Dh, category 08h: 4Ah locks, 6Ah unlocks a logical volume. */
static DWORD lock_call(u8 drive, int lock, u8 level, u16 permissions)
{
    Regs regs;

    mem_zero(&regs, sizeof(regs));
    regs.eax = 0x440D;
    regs.ebx = ((DWORD)level << 8) | ((DWORD)drive + 1);
    regs.ecx = 0x0800 | (lock ? 0x4A : 0x6A);
    regs.edx = permissions;
    return dos_call(VWIN32_DIOC_DOS_IOCTL, &regs);
}

void hw_sector_read(Job *job)
{
    Reader r;
    u32 sector;
    u16 count;
    u8 drive, *dst;
    DWORD err;

    rd_init(&r, job->in, job->in_len);
    drive = rd_u8(&r);
    sector = rd_u32(&r);
    count = rd_u16(&r);
    if (r.failed || drive > 25 || count == 0 || count > MAX_SECTORS) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!open_vwin32()) {
        job_fail(job, MCP9X_E_UNSUPPORTED);
        return;
    }
    buf_u32(&job->out, (u32)count * SECTOR);
    dst = buf_extend(&job->out, (u32)count * SECTOR);
    if (!dst) {
        return;
    }
    err = sector_io(drive, sector, count, dst, 0);
    if (err) {
        job_fail_win32(job, err);
    }
}

void hw_sector_write(Job *job)
{
    Reader r;
    const u8 *data;
    u32 sector, len;
    u8 drive, *copy;
    DWORD err;

    rd_init(&r, job->in, job->in_len);
    drive = rd_u8(&r);
    sector = rd_u32(&r);
    data = rd_blob(&r, &len);
    if (r.failed || r.left != 0 || drive > 25 || len == 0 || len % SECTOR != 0 ||
        len > MAX_SECTORS * SECTOR) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_SECTOR)) {
        return;
    }
    if (!open_vwin32()) {
        job_fail(job, MCP9X_E_UNSUPPORTED);
        return;
    }
    if (!s_locked[drive] || s_lock_owner[drive] != job->conn_id) {
        job_fail(job, MCP9X_E_DENIED);
        return;
    }
    /* The call takes a buffer that it may write to. */
    copy = (u8 *)mem_alloc(len);
    if (!copy) {
        job_fail(job, MCP9X_E_TOO_LARGE);
        return;
    }
    mem_copy(copy, data, len);
    err = sector_io(drive, sector, (u16)(len / SECTOR), copy, 1);
    mem_free(copy);
    if (err) {
        job_fail_win32(job, err);
    }
}

void hw_vol_lock(Job *job)
{
    Reader r;
    u16 permissions;
    u8 drive, level;
    DWORD err;

    rd_init(&r, job->in, job->in_len);
    drive = rd_u8(&r);
    level = rd_u8(&r);
    permissions = rd_u16(&r);
    if (r.failed || drive > 25 || level > 3) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_SECTOR)) {
        return;
    }
    if (!open_vwin32() || (level > 0 && !has_7305())) {
        job_fail(job, MCP9X_E_UNSUPPORTED);
        return;
    }
    if (s_locked[drive]) {
        job_fail(job, MCP9X_E_BUSY);
        return;
    }
    err = lock_call(drive, 1, level, permissions);
    if (err) {
        job_fail_win32(job, err);
        return;
    }
    s_locked[drive] = (u8)(1 + level);
    s_lock_owner[drive] = job->conn_id;
}

void hw_vol_unlock(Job *job)
{
    Reader r;
    u8 drive;
    DWORD err;

    rd_init(&r, job->in, job->in_len);
    drive = rd_u8(&r);
    if (r.failed || drive > 25) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!s_locked[drive]) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    err = lock_call(drive, 0, 0, 0);
    if (err) {
        job_fail_win32(job, err);
        return;
    }
    s_locked[drive] = 0;
}

void hw_vol_idle(void)
{
    u32 session = (u32)g_session_id;
    int i;

    for (i = 0; i < 26; i++) {
        if (s_locked[i] && s_lock_owner[i] != session) {
            if (lock_call((u8)i, 0, 0, 0) == 0) {
                log_text_u("hw: released the lock of drive ", (u32)i);
            }
            s_locked[i] = 0;
        }
    }
}
