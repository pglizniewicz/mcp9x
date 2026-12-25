/*
 * hw_disk.c - sectors of whole hard disks, through the driver
 * (docs/PROTOCOL.md, HW_DISK_*).
 *
 * The io worker runs these commands: the driver waits for the disk, and a
 * call for a disk that does not respond can last many seconds. Windows does
 * not always run the other threads of the daemon during that time
 * (docs/PROTOCOL.md).
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"

#define MAX_SECTORS  64

/* The input of one write call of the driver. Only the io worker uses it. */
static struct {
    Mcp9xVxdDisk head;
    u8           data[MCP9X_DISK_SECTORS_MAX * MCP9X_DISK_SECTOR];
} s_part;

static void fail_vxd(Job *job, DWORD err)
{
    job->status = MCP9X_E_VXD;
    job->out.len = 0;
    buf_u32(&job->out, err);
}

/* Returns 0 and fails the job when the daemon has no driver for disks. */
static int has_driver(Job *job)
{
    if (g_sys.caps & MCP9X_CAP_HW_DISK) {
        return 1;
    }
    job_fail(job, MCP9X_E_UNSUPPORTED);
    return 0;
}

/* Asks the driver for the data of the disk, among them its size. Returns
   0 or the error of the driver. */
static DWORD disk_info(u8 disk, Mcp9xVxdDiskInfo *info)
{
    Mcp9xVxdDisk in;

    in.disk = disk;
    in.lba = 0;
    in.count = 0;
    return driver_call(g_driver, MCP9X_IOCTL_DISK_INFO, &in, sizeof(in), sizeof(in), info,
                       sizeof(*info));
}

void hw_disk_info(Job *job)
{
    Mcp9xVxdDiskInfo info;
    DWORD err;

    if (!has_driver(job)) {
        return;
    }
    if (job->in_len != 1 || job->in[0] >= MCP9X_DISKS_MAX) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    err = disk_info(job->in[0], &info);
    if (err) {
        fail_vxd(job, err);
        return;
    }
    buf_u8(&job->out, (u8)info.disks);
    buf_u8(&job->out, (u8)(info.extended ? MCP9X_DISK_EXTENDED : 0));
    buf_u32(&job->out, info.sectors);
    buf_u16(&job->out, (u16)info.cylinders);
    buf_u16(&job->out, (u16)info.heads);
    buf_u8(&job->out, (u8)info.per_track);
}

/* Asks the driver for the disk. Returns 0 and fails the job with the error
   of the driver when the machine has no hard disk with this number or the
   driver cannot use the disk. */
int hw_disk_usable(Job *job, u8 disk)
{
    Mcp9xVxdDiskInfo info;
    DWORD err = disk_info(disk, &info);

    if (err) {
        fail_vxd(job, err);
        return 0;
    }
    return 1;
}

/* Lets Windows write the changed data that it holds for the volumes to the
   disk. Only for the drives that Windows calls fixed: the call for a drive
   without a medium could wait for it. The loop continues after an error of one
   volume, and it stops when the deadline of the request has passed. Returns 0
   or the first error. */
static DWORD flush(Job *job)
{
    char root[4] = "C:\\";
    Mcp9xVxdVolume in;
    DWORD first = 0;
    DWORD err;
    int i;

    for (i = 2; i < (int)MCP9X_UNITS_MAX && !jobs_answered(job); i++) {
        root[0] = (char)('A' + i);
        if (GetDriveTypeA(root) != DRIVE_FIXED) {
            continue;
        }
        in.unit = (u32)i;
        err = driver_call(g_driver, MCP9X_IOCTL_VOL_FLUSH, &in, sizeof(in), sizeof(in), NULL, 0);
        if (!first) {
            first = err;
        }
    }
    return first;
}

void hw_disk_read(Job *job)
{
    Mcp9xVxdDisk in;
    Reader r;
    u32 sector, count, done, n;
    u8 disk, flags, *dst;
    DWORD err;

    if (!has_driver(job)) {
        return;
    }
    rd_init(&r, job->in, job->in_len);
    disk = rd_u8(&r);
    sector = rd_u32(&r);
    count = rd_u16(&r);
    flags = rd_u8(&r);
    if (r.failed || r.left != 0 || disk >= MCP9X_DISKS_MAX || count == 0 ||
        count > MAX_SECTORS || count - 1 > 0xFFFFFFFFUL - sector ||
        (flags & ~MCP9X_DISK_FLUSH)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (flags & MCP9X_DISK_FLUSH) {
        err = flush(job);
        if (err) {
            job_fail_win32(job, err);
            return;
        }
    }
    buf_u32(&job->out, count * MCP9X_DISK_SECTOR);
    dst = buf_extend(&job->out, count * MCP9X_DISK_SECTOR);
    if (!dst) {
        return;
    }
    /* Nobody receives the sectors after the deadline of the request. */
    for (done = 0; done < count && !jobs_answered(job); done += n) {
        n = count - done;
        if (n > MCP9X_DISK_SECTORS_MAX) {
            n = MCP9X_DISK_SECTORS_MAX;
        }
        in.disk = disk;
        in.lba = sector + done;
        in.count = n;
        err = driver_call(g_driver, MCP9X_IOCTL_DISK_READ, &in, sizeof(in), sizeof(in),
                          dst + done * MCP9X_DISK_SECTOR, n * MCP9X_DISK_SECTOR);
        if (err) {
            fail_vxd(job, err);
            return;
        }
    }
}

/*
 * The session must hold the lock of the disk (HW_DISK_LOCK): that lock
 * covers every volume on the disk, and Windows reads the volumes anew when
 * the lock ends. The driver checks the lock again by itself.
 *
 * The daemon passes the sectors in parts of at most 7. A part that the
 * driver has written stays written when a later part fails: the response
 * to a failed request has the number of sectors of the parts before it.
 * The driver checks the range of one part only. So the daemon asks it for
 * the size of the disk first and writes no part of a request that goes
 * past that size: the answer is the error that the driver has for such a
 * part, with 0 sectors written.
 */
void hw_disk_write(Job *job)
{
    Reader r;
    Mcp9xVxdDiskInfo info;
    const u8 *data;
    u32 sector, len, count, done, n;
    u8 disk;
    DWORD err;

    if (!has_driver(job)) {
        return;
    }
    rd_init(&r, job->in, job->in_len);
    disk = rd_u8(&r);
    sector = rd_u32(&r);
    data = rd_blob(&r, &len);
    count = len / MCP9X_DISK_SECTOR;
    if (r.failed || r.left != 0 || disk >= MCP9X_DISKS_MAX || len == 0 ||
        len % MCP9X_DISK_SECTOR != 0 || count > MAX_SECTORS ||
        count - 1 > 0xFFFFFFFFUL - sector) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_SECTOR)) {
        return;
    }
    if (!hw_disk_locked(disk, job->conn_id)) {
        job_fail(job, MCP9X_E_DENIED);
        return;
    }
    err = disk_info(disk, &info);
    if (!err && (count > info.sectors || sector > info.sectors - count)) {
        err = MCP9X_VXD_ERR_SECTOR;
    }
    if (err) {
        fail_vxd(job, err);
        buf_u32(&job->out, 0);
        return;
    }
    /* A request whose deadline has passed stops before its next part: the
       client has its answer already and does not learn what was written. */
    for (done = 0; done < count && !jobs_answered(job); done += n) {
        n = count - done;
        if (n > MCP9X_DISK_SECTORS_MAX) {
            n = MCP9X_DISK_SECTORS_MAX;
        }
        s_part.head.disk = disk;
        s_part.head.lba = sector + done;
        s_part.head.count = n;
        mem_copy(s_part.data, data + done * MCP9X_DISK_SECTOR, n * MCP9X_DISK_SECTOR);
        err = driver_call(g_driver, MCP9X_IOCTL_DISK_WRITE, &s_part, sizeof(s_part.head),
                          sizeof(s_part.head) + n * MCP9X_DISK_SECTOR, NULL, 0);
        if (err) {
            fail_vxd(job, err);
            buf_u32(&job->out, done);
            return;
        }
    }
}
