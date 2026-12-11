/*
 * fs.c - file commands (docs/PROTOCOL.md, FS). They run on the io worker.
 * Every request opens and closes what it uses: the daemon keeps no file
 * state between requests.
 */
#include "mcp9x.h"

#define MAX_IO 0x100000UL       /* bytes of one FS_READ or FS_WRITE */

void fs_list(Job *job)
{
    char dir[MAX_PATH], pattern[MAX_PATH], full[2 * MAX_PATH + 2];
    WIN32_FIND_DATAA fd;
    HANDLE find;
    Reader r;
    u32 max_items, count = 0, n;
    int truncated = 0;
    char *p;

    rd_init(&r, job->in, job->in_len);
    rd_cstr(&r, dir, sizeof(dir));
    rd_cstr(&r, pattern, sizeof(pattern));
    max_items = rd_u32(&r);
    if (r.failed || dir[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (max_items == 0) {
        max_items = 1000;
    }
    p = str_put(full, dir);
    n = (u32)(p - full);
    if (full[n - 1] != '\\' && full[n - 1] != '/') {
        *p++ = '\\';
    }
    str_put(p, pattern[0] ? pattern : "*");

    buf_u8(&job->out, 0);
    buf_u32(&job->out, 0);
    find = FindFirstFileA(full, &fd);
    if (find == INVALID_HANDLE_VALUE) {
        DWORD err = GetLastError();

        if (err != ERROR_FILE_NOT_FOUND && err != ERROR_NO_MORE_FILES) {
            job_fail_win32(job, err);
        }
        return;
    }
    do {
        const char *name = fd.cFileName;

        if (name[0] == '.' && (name[1] == '\0' || (name[1] == '.' && name[2] == '\0'))) {
            continue;
        }
        if (count == max_items) {
            truncated = 1;
            break;
        }
        buf_u32(&job->out, fd.dwFileAttributes);
        buf_u32(&job->out, fd.nFileSizeLow);
        buf_u32(&job->out, fd.nFileSizeHigh);
        buf_u32(&job->out, fd.ftLastWriteTime.dwLowDateTime);
        buf_u32(&job->out, fd.ftLastWriteTime.dwHighDateTime);
        buf_cstr(&job->out, name);
        buf_cstr(&job->out, fd.cAlternateFileName);
        count++;
    } while (FindNextFileA(find, &fd));
    FindClose(find);
    if (!job->out.failed) {
        job->out.data[0] = (u8)truncated;
        buf_patch_u32(&job->out, 1, count);
    }
}

void fs_stat(Job *job)
{
    char path[MAX_PATH];
    WIN32_FIND_DATAA fd;
    HANDLE find;
    Reader r;
    DWORD attrs;
    u32 n;

    rd_init(&r, job->in, job->in_len);
    rd_cstr(&r, path, sizeof(path));
    if (r.failed || path[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    attrs = GetFileAttributesA(path);
    if (attrs == 0xFFFFFFFFUL) {
        job_fail_win32(job, GetLastError());
        return;
    }
    mem_zero(&fd, sizeof(fd));
    n = str_len(path);
    /* FindFirstFile does not take a root directory. */
    if (!(n <= 3 && path[1] == ':')) {
        find = FindFirstFileA(path, &fd);
        if (find != INVALID_HANDLE_VALUE) {
            FindClose(find);
        }
    }
    buf_u32(&job->out, attrs);
    buf_u32(&job->out, fd.nFileSizeLow);
    buf_u32(&job->out, fd.nFileSizeHigh);
    buf_u32(&job->out, fd.ftCreationTime.dwLowDateTime);
    buf_u32(&job->out, fd.ftCreationTime.dwHighDateTime);
    buf_u32(&job->out, fd.ftLastAccessTime.dwLowDateTime);
    buf_u32(&job->out, fd.ftLastAccessTime.dwHighDateTime);
    buf_u32(&job->out, fd.ftLastWriteTime.dwLowDateTime);
    buf_u32(&job->out, fd.ftLastWriteTime.dwHighDateTime);
}

void fs_read(Job *job)
{
    char path[MAX_PATH];
    Reader r;
    HANDLE file;
    LONG off_high;
    DWORD off_low, length, size_low, size_high = 0, got = 0;
    u8 *dst;

    rd_init(&r, job->in, job->in_len);
    rd_cstr(&r, path, sizeof(path));
    off_low = rd_u32(&r);
    off_high = (LONG)rd_u32(&r);
    length = rd_u32(&r);
    if (r.failed || length > MAX_IO) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                       OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        job_fail_win32(job, GetLastError());
        return;
    }
    size_low = GetFileSize(file, &size_high);
    buf_u32(&job->out, size_low);
    buf_u32(&job->out, size_high);
    buf_u32(&job->out, 0);
    dst = buf_extend(&job->out, length);
    if (!dst) {
        CloseHandle(file);
        return;
    }
    if ((SetFilePointer(file, (LONG)off_low, &off_high, FILE_BEGIN) == 0xFFFFFFFFUL &&
         GetLastError() != NO_ERROR) ||
        !ReadFile(file, dst, length, &got, NULL)) {
        DWORD err = GetLastError();

        CloseHandle(file);
        job_fail_win32(job, err);
        return;
    }
    CloseHandle(file);
    job->out.len -= length - got;
    buf_patch_u32(&job->out, 8, got);
}

void fs_write(Job *job)
{
    char path[MAX_PATH];
    Reader r;
    HANDLE file;
    LONG off_high;
    DWORD off_low, put = 0, how = OPEN_EXISTING;
    const u8 *data;
    u32 length;
    u8 flags;

    rd_init(&r, job->in, job->in_len);
    rd_cstr(&r, path, sizeof(path));
    off_low = rd_u32(&r);
    off_high = (LONG)rd_u32(&r);
    flags = rd_u8(&r);
    data = rd_blob(&r, &length);
    if (r.failed || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    if (flags & MCP9X_FS_WRITE_NEW) {
        how = CREATE_NEW;
    } else if (flags & MCP9X_FS_WRITE_CREATE) {
        how = CREATE_ALWAYS;
    }
    file = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, how, FILE_ATTRIBUTE_NORMAL,
                       NULL);
    if (file == INVALID_HANDLE_VALUE) {
        job_fail_win32(job, GetLastError());
        return;
    }
    if ((SetFilePointer(file, (LONG)off_low, &off_high, FILE_BEGIN) == 0xFFFFFFFFUL &&
         GetLastError() != NO_ERROR) ||
        !WriteFile(file, data, length, &put, NULL)) {
        DWORD err = GetLastError();

        CloseHandle(file);
        job_fail_win32(job, err);
        return;
    }
    CloseHandle(file);
    buf_u32(&job->out, put);
}

/* The four commands that take one path and change something. */
static void one_path(Job *job, int what)
{
    char path[MAX_PATH];
    Reader r;
    BOOL ok;

    rd_init(&r, job->in, job->in_len);
    rd_cstr(&r, path, sizeof(path));
    if (r.failed || path[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    if (what == 0) {
        ok = DeleteFileA(path);
    } else if (what == 1) {
        ok = CreateDirectoryA(path, NULL);
    } else {
        ok = RemoveDirectoryA(path);
    }
    if (!ok) {
        job_fail_win32(job, GetLastError());
    }
}

void fs_delete(Job *job)
{
    one_path(job, 0);
}

void fs_mkdir(Job *job)
{
    one_path(job, 1);
}

void fs_rmdir(Job *job)
{
    one_path(job, 2);
}

void fs_move(Job *job)
{
    char from[MAX_PATH], to[MAX_PATH];
    Reader r;

    rd_init(&r, job->in, job->in_len);
    rd_cstr(&r, from, sizeof(from));
    rd_cstr(&r, to, sizeof(to));
    if (r.failed || from[0] == '\0' || to[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    if (!MoveFileA(from, to)) {
        job_fail_win32(job, GetLastError());
    }
}

void fs_drives(Job *job)
{
    DWORD drives = GetLogicalDrives();
    u32 count = 0;
    int i;

    buf_u32(&job->out, 0);
    for (i = 0; i < 26; i++) {
        char root[4];
        char label[64], fsname[32];
        DWORD spc, bps, free_clusters, clusters;
        u32 total_kb = 0, free_kb = 0;
        u8 ready = 0;

        if (!(drives & (1UL << i))) {
            continue;
        }
        root[0] = (char)('A' + i);
        root[1] = ':';
        root[2] = '\\';
        root[3] = '\0';
        label[0] = '\0';
        fsname[0] = '\0';
        /* A floppy drive without a disk takes seconds to say so. */
        if (i >= 2 &&
            GetVolumeInformationA(root, label, sizeof(label), NULL, NULL, NULL, fsname,
                                  sizeof(fsname))) {
            ready = 1;
            if (GetDiskFreeSpaceA(root, &spc, &bps, &free_clusters, &clusters)) {
                /* Cluster sizes are powers of two of at least 512 bytes. */
                u32 cluster_kb2 = spc * bps / 512;     /* in half kilobytes */

                total_kb = clusters / 2 * cluster_kb2 + (clusters & 1) * cluster_kb2 / 2;
                free_kb = free_clusters / 2 * cluster_kb2 + (free_clusters & 1) * cluster_kb2 / 2;
            }
        }
        buf_u8(&job->out, (u8)root[0]);
        buf_u8(&job->out, (u8)GetDriveTypeA(root));
        buf_u8(&job->out, ready);
        buf_u32(&job->out, total_kb);
        buf_u32(&job->out, free_kb);
        buf_cstr(&job->out, label);
        buf_cstr(&job->out, fsname);
        count++;
    }
    buf_patch_u32(&job->out, 0, count);
}
