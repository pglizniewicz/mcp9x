/*
 * hw_vol.c - sectors and locks of logical volumes without the driver
 * (docs/PROTOCOL.md, HW_SECTOR_*, HW_VOL_*), and the lock of a physical
 * disk for the sector writes of the driver (HW_DISK_LOCK, HW_DISK_UNLOCK).
 * Windows 9x only: the calls go to VWIN32 through DeviceIoControl. They
 * run on the io worker.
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
/* Windows 98 SE, as GetVersionEx reports it. */
#define W98SE_MINOR  10
#define W98SE_BUILD  2222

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
/*
 * A drive has one lock, of one session, at level 0 or at level 1. The
 * daemon takes levels 2 and 3 of the locking hierarchy inside one sector
 * write (write_at_level_3) and gives them back before the write returns:
 * the Win32 SDK ("Volume-Locking Guidelines") wants all the code of a
 * level 3 lock inside the processing of one message. Measured on Windows
 * 98 SE (docs/TESTING.md): when a client took level 2 with a request of
 * its own, that request got no answer, and the desktop did not react to
 * a key press afterwards.
 *
 * The record of a lock ends only with an unlock call that Windows
 * accepted. hw_vol_idle() makes a failed unlock call again in two cases:
 * for the lock of a session that has ended, and for a level above 1 that
 * a sector write could not give back. After a failed HW_VOL_UNLOCK the
 * session still holds the lock and can send the command again.
 */
static u8     s_locked[26];         /* 1 + lock level, 0 = not locked */
static u8     s_above[26];          /* number of levels above 1 still held */
static u32    s_lock_owner[26];     /* session that took the lock */
static u8     s_unlock_failed[26];  /* the failed unlock call is logged */

/*
 * The lock of a physical disk is two calls of Lock Physical Volume (Int 21h
 * function 440Dh, minor code 4Bh), both at level 0: the first takes the
 * disk and, with it, every volume on it, and fails while a volume has an
 * open file. The second, with the permission bit 2 (lock for formatting),
 * makes Windows read the volumes anew after the unlock. Measured
 * (docs/TESTING.md): after a level 0 lock without that bit, a program read
 * the old content of a file whose sectors the driver had written.
 *
 * The driver checks the lock by itself (Query_PhysLock): it refuses a
 * write when this process does not own the lock of the disk, unless
 * Windows has no drive on the disk (src/vxd/disk.c).
 *
 * The daemon holds locks of one kind at a time: a volume lock is refused
 * while a session holds a disk, and a disk lock while a session holds a
 * volume. The second lock call of a process for a volume that it has
 * locked already is another request to Windows (the format flag above),
 * and the records of this file would then not say which unlock call ends
 * which lock.
 */
#define LOCK_FOR_FORMAT 4
static u8     s_disk_calls[MCP9X_DISK_LOCKS];   /* lock calls not given back: 0 to 2 */
static u32    s_disk_owner[MCP9X_DISK_LOCKS];   /* session that took the lock */
static u8     s_disk_failed[MCP9X_DISK_LOCKS];  /* the failed unlock call is logged */

#define STEP_DOWN_TRIES 3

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

/*
 * The level 1 lock is offered on the only system on which it was
 * measured, Windows 98 SE (docs/TESTING.md). On Windows 95 retail the
 * lock levels can deadlock (KB Q176905). On the other systems no run was
 * made, and on Windows 98 SE a level 2 request that a client sent as a
 * request of its own was not answered, and the desktop did not react to a
 * key press afterwards.
 */
static int level_1_measured(void)
{
    return g_sys.os_major == 4 && g_sys.os_minor == W98SE_MINOR &&
           (g_sys.os_build & 0xFFFF) == W98SE_BUILD;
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

/* One unlock call per level that a sector write left held. Returns 0, or
   the error of the call that failed. */
static DWORD step_down(u8 drive)
{
    while (s_above[drive]) {
        DWORD err = lock_call(drive, 0, 0, 0);

        if (err) {
            return err;
        }
        s_above[drive]--;
    }
    return 0;
}

/* Releases the lock on a drive. Returns 0, or the error of the unlock
   call that failed; the lock is then still held and still recorded. */
static DWORD release_lock(u8 drive)
{
    DWORD err = step_down(drive);

    if (!err) {
        err = lock_call(drive, 0, 0, 0);
    }
    if (!err) {
        s_locked[drive] = 0;
        s_unlock_failed[drive] = 0;
    }
    return err;
}

/*
 * Writes under a level 1 lock: takes level 2 and level 3, writes, and
 * goes back to level 1, with no other call between the first lock call
 * and the last unlock call. The Win32 SDK says that direct writes to a
 * volume with open files should be made only at level 3 ("Locking
 * Hierarchy"), where other programs cannot read the volume, and asks for
 * the shortest time there, without a call that yields or that makes
 * Windows load code ("Volume-Locking Guidelines"). The read before the
 * locks fails for a sector outside the volume while the volume is still
 * at level 1. After that read, sector_io() has run once before level 3
 * is taken.
 *
 * Returns 0, or the error of the call that failed first: the unlock call
 * for a level that an earlier write left held (nothing is written then),
 * a lock call, or the write. After a write that succeeded it returns the
 * error of the unlock call that left a level above 1 held; hw_vol_idle()
 * makes that call again.
 */
static DWORD write_at_level_3(u8 drive, u32 sector, u16 count, u8 *data)
{
    DWORD err, back;
    u8 *probe;
    int tries;

    err = step_down(drive);         /* levels that an earlier write left held */
    if (err) {
        return err;
    }
    probe = (u8 *)mem_alloc((u32)count * SECTOR);
    if (!probe) {
        return ERROR_NOT_ENOUGH_MEMORY;
    }
    err = sector_io(drive, sector, count, probe, 0);
    mem_free(probe);
    if (err) {
        return err;
    }
    err = lock_call(drive, 1, 2, 0);
    if (err) {
        return err;
    }
    s_above[drive] = 1;
    err = lock_call(drive, 1, 3, 0);
    if (!err) {
        s_above[drive] = 2;
        err = sector_io(drive, sector, count, data, 1);
    }
    for (tries = 0; tries < STEP_DOWN_TRIES; tries++) {
        back = step_down(drive);
        if (!back) {
            break;
        }
    }
    return err ? err : back;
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
    if (s_locked[drive] == 1) {
        err = sector_io(drive, sector, (u16)(len / SECTOR), copy, 1);
    } else {
        err = write_at_level_3(drive, sector, (u16)(len / SECTOR), copy);
    }
    mem_free(copy);
    if (err) {
        job_fail_win32(job, err);
    }
}

/* Int 21h 440Dh, category 08h: 4Bh locks, 6Bh unlocks a physical disk. BL
   is its unit number of interrupt 13h, and the level in BH is 0. */
static DWORD disk_lock_call(u8 disk, int lock, u16 permissions)
{
    Regs regs;

    mem_zero(&regs, sizeof(regs));
    regs.eax = 0x440D;
    regs.ebx = 0x80 + (DWORD)disk;
    regs.ecx = 0x0800 | (lock ? 0x4B : 0x6B);
    regs.edx = permissions;
    return dos_call(VWIN32_DIOC_DOS_IOCTL, &regs);
}

/* Gives back every lock call of a disk. Returns 0, or the error of the
   unlock call that failed; the calls that are left stay recorded. */
static DWORD release_disk(u8 disk)
{
    while (s_disk_calls[disk]) {
        DWORD err = disk_lock_call(disk, 0, 0);

        if (err) {
            return err;
        }
        s_disk_calls[disk]--;
    }
    s_disk_failed[disk] = 0;
    return 0;
}

static int any_volume_locked(void)
{
    int i;

    for (i = 0; i < 26; i++) {
        if (s_locked[i]) {
            return 1;
        }
    }
    return 0;
}

static int any_disk_locked(void)
{
    int i;

    for (i = 0; i < MCP9X_DISK_LOCKS; i++) {
        if (s_disk_calls[i]) {
            return 1;
        }
    }
    return 0;
}

int hw_disk_locked(u8 disk, u32 conn_id)
{
    return disk < MCP9X_DISK_LOCKS && s_disk_calls[disk] == 2 && s_disk_owner[disk] == conn_id;
}

void hw_disk_lock(Job *job)
{
    u8 disk;
    DWORD err;

    if (!(g_sys.caps & MCP9X_CAP_HW_DISK)) {
        job_fail(job, MCP9X_E_UNSUPPORTED);
        return;
    }
    if (job->in_len != 1 || job->in[0] >= MCP9X_DISK_LOCKS) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    disk = job->in[0];
    if (!job_allowed(job, MCP9X_W_SECTOR)) {
        return;
    }
    if (!open_vwin32()) {
        job_fail(job, MCP9X_E_UNSUPPORTED);
        return;
    }
    /* As in hw_vol_lock(): first the locks of a session that has ended,
       and no lock for a job whose session has ended. */
    hw_vol_idle();
    if (job->conn_id != (u32)g_session_id) {
        job_fail(job, MCP9X_E_CANCELLED);
        return;
    }
    if (s_disk_calls[disk] || any_volume_locked()) {
        job_fail(job, MCP9X_E_BUSY);
        return;
    }
    /* Windows 98 answered the lock call of a disk that the machine does
       not have with 0, so the driver is asked for the disk first. */
    if (!hw_disk_usable(job, disk)) {
        return;
    }
    err = disk_lock_call(disk, 1, 0);
    if (err) {
        job_fail_win32(job, err);
        return;
    }
    s_disk_calls[disk] = 1;
    s_disk_owner[disk] = job->conn_id;
    err = disk_lock_call(disk, 1, LOCK_FOR_FORMAT);
    if (err) {
        /* Without the format flag the session gets no lock. When this
           unlock call fails too, hw_vol_idle() makes it again: the record
           then belongs to no session. */
        s_disk_owner[disk] = 0;
        release_disk(disk);
        job_fail_win32(job, err);
        return;
    }
    s_disk_calls[disk] = 2;
}

void hw_disk_unlock(Job *job)
{
    u8 disk;
    DWORD err;

    if (job->in_len != 1 || job->in[0] >= MCP9X_DISK_LOCKS) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    disk = job->in[0];
    if (!s_disk_calls[disk] || s_disk_owner[disk] != job->conn_id) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    err = release_disk(disk);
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
    if (r.failed || drive > 25 || level > 1) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_SECTOR)) {
        return;
    }
    if (!open_vwin32() || (level > 0 && !level_1_measured())) {
        job_fail(job, MCP9X_E_UNSUPPORTED);
        return;
    }
    /* The lock of a session that has ended is released first: the io
       thread may run this job before its next hw_vol_idle(). */
    hw_vol_idle();
    /* The session of this job may have ended as well. No client receives
       its response, and it gets no lock. */
    if (job->conn_id != (u32)g_session_id) {
        job_fail(job, MCP9X_E_CANCELLED);
        return;
    }
    if (s_locked[drive] || any_disk_locked()) {
        job_fail(job, MCP9X_E_BUSY);
        return;
    }
    /* Bits 0 and 1 of the permissions are for a level 1 lock (Win32 SDK). */
    err = lock_call(drive, 1, level, (u16)(level == 1 ? permissions : 0));
    if (err) {
        job_fail_win32(job, err);
        return;
    }
    s_locked[drive] = (u8)(1 + level);
    s_above[drive] = 0;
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
    if (!s_locked[drive] || s_lock_owner[drive] != job->conn_id) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    err = release_lock(drive);
    if (err) {
        job_fail_win32(job, err);
    }
}

void hw_vol_idle(void)
{
    u32 session = (u32)g_session_id;
    int i;

    for (i = 0; i < 26; i++) {
        DWORD err = 0;

        if (!s_locked[i]) {
            continue;
        }
        if (s_above[i]) {
            /* A sector write could not go back to level 1. */
            err = step_down((u8)i);
        }
        if (!err && s_lock_owner[i] != session) {
            err = release_lock((u8)i);
            if (!err) {
                log_text_u("hw: released the lock of drive ", (u32)i);
            }
        }
        if (!err) {
            s_unlock_failed[i] = 0;
        } else if (!s_unlock_failed[i]) {
            /* Logged once; the call is made again on every pass. */
            s_unlock_failed[i] = 1;
            log_text_u("hw: an unlock call failed for drive ", (u32)i);
            log_text_u("hw: the error of that unlock call is ", err);
        }
    }
    for (i = 0; i < MCP9X_DISK_LOCKS; i++) {
        DWORD err;

        /* The owner 0 is the record of a lock call that hw_disk_lock()
           could not give back; no session has that number. */
        if (!s_disk_calls[i] || (s_disk_owner[i] && s_disk_owner[i] == session)) {
            continue;
        }
        err = release_disk((u8)i);
        if (!err) {
            log_text_u("hw: released the lock of disk ", (u32)i);
        } else if (!s_disk_failed[i]) {
            s_disk_failed[i] = 1;
            log_text_u("hw: an unlock call failed for disk ", (u32)i);
            log_text_u("hw: the error of that unlock call is ", err);
        }
    }
}
