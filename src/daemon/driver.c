/*
 * driver.c - finds and loads the driver MCP9X.VXD (PLAN.md 4.2.1). Main
 * thread of the worker, before the other threads exist.
 *
 * The daemon works without the driver. It uses one only with Driver=1 in
 * MCP9X.INI. When it has that setting on Windows 9x and no driver that it
 * can use, SYS_HEALTH has one of three flags: HEALTH_DRIVER_SKIPPED,
 * HEALTH_DRIVER_DAMAGED or HEALTH_DRIVER_FAILED. With Log=1 the log has
 * the exact reason.
 *
 * A driver with an error can stop Windows while it is loaded. The daemon
 * starts with Windows, so every start would then stop at the same place.
 * Therefore the file MCP9XVXD.TRY (the marker) is written to the disk
 * before the load, and emptied and deleted when Windows still runs after
 * it: when the driver has returned its version, or when the load has failed
 * or the daemon has refused the driver and closed it. After such a failure
 * the next worker tries again. A worker that finds the marker with contents
 * when it starts loads no driver and does not delete the marker
 * (HEALTH_DRIVER_SKIPPED). Such a marker stays until /install, /uninstall,
 * tools/deploy.py (when it copies a driver) or the user deletes it.
 *
 * A damaged file of the driver is not loaded: the build writes a checksum
 * at the end of the file (vxdsum.h), and the worker compares it with the
 * file before it writes the marker (HEALTH_DRIVER_DAMAGED).
 *
 * The handle stays open until the process ends. Windows then closes it,
 * also after TerminateProcess. When the last handle of a driver that was
 * loaded for a program is closed, Windows unloads the driver
 * (docs/TESTING.md, "Phase 4, step 1", row 4a of the results).
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"
#include "vxdid.h"
#include "vxdsum.h"

#define DRIVER_FILE  "MCP9X.VXD"
#define MARKER_FILE  "MCP9XVXD.TRY"     /* 8.3, readable from MS-DOS */
#define LOADED_NAME  "\\\\.\\MCP9X"      /* a driver that is in memory */

static DWORD last_error(void)
{
    DWORD err = GetLastError();

    return err ? err : ERROR_GEN_FAILURE;
}

static DWORD get_version(HANDLE driver, Mcp9xVxdVersion *v)
{
    Mcp9xVxdIn in;
    DWORD err;

    mem_zero(v, sizeof(*v));
    err = driver_call(driver, MCP9X_IOCTL_GET_VERSION, &in, sizeof(in), sizeof(in), v,
                      sizeof(*v));
    return err || v->size == sizeof(*v) ? err : ERROR_INVALID_DATA;
}

/* Sets the capabilities of the hello for what the driver can do. A driver
   with the interface of this daemon can always run a list of port reads and
   writes and reset the machine, but it may have got no memory for its window
   and its buffer. The first page of the ROM of the BIOS exists on every
   machine, and the driver reads it without the flag for device memory.
   ERROR_BUSY means that another program is in a memory call of the driver,
   so the driver has both, or that as many threads as the driver has places
   for are in calls. The daemon does not tell the two apart and reports the
   capability. */
static void find_caps(HANDLE driver)
{
    Mcp9xVxdMem in;
    DWORD err;
    u8 byte;

    g_sys.caps |= MCP9X_CAP_HW_IO_SEQ | MCP9X_CAP_HW_DISK | MCP9X_CAP_HARD_RESET;
    in.addr = 0xF0000UL;
    in.len = 1;
    in.flags = 0;
    err = driver_call(driver, MCP9X_IOCTL_PHYS_READ, &in, sizeof(in), sizeof(in), &byte, 1);
    if (err && err != ERROR_BUSY) {
        log_text_u("driver: no access to physical memory, error ", err);
    } else {
        g_sys.caps |= MCP9X_CAP_HW_PHYSMEM;
    }
}

static void marker_path(char *path)
{
    str_put(str_put(path, g_exe_dir), MARKER_FILE);
}

/* 1 when the marker has contents, because an earlier load did not end, or
   when it cannot be read. An empty marker is from a load that did not
   begin or that ended (marker_delete()). */
static int marker_left(const char *path)
{
    HANDLE file;
    DWORD size;

    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                       OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        DWORD err = GetLastError();

        return err != ERROR_FILE_NOT_FOUND && err != ERROR_PATH_NOT_FOUND;
    }
    size = GetFileSize(file, NULL);
    CloseHandle(file);
    return size != 0;
}

/* Windows writes a deletion to the disk some time later. When the power
   fails before that, the marker is still there at the next start. The file
   is therefore emptied first, and FlushFileBuffers writes its new length to
   the disk. Returns 0 or an error code. */
static DWORD marker_delete(const char *path)
{
    HANDLE file;
    DWORD err = 0;

    file = CreateFileA(path, GENERIC_WRITE, 0, NULL, TRUNCATE_EXISTING, FILE_ATTRIBUTE_NORMAL,
                       NULL);
    if (file == INVALID_HANDLE_VALUE) {
        return last_error();
    }
    if (!FlushFileBuffers(file)) {
        err = last_error();
    }
    CloseHandle(file);
    if (!DeleteFileA(path) && !err) {
        err = last_error();
    }
    return err;
}

void driver_marker_delete(void)
{
    char path[MAX_PATH + 16];

    marker_path(path);
    marker_delete(path);
}

/* Creates the marker. FlushFileBuffers writes the data and the directory
   entry of the file to the disk before it returns, so the marker exists
   after a reset too. Returns 0, or an error code when it could not create
   the marker. */
static DWORD marker_create(void)
{
    static const char text[] = "MCP9X.VXD is being loaded.\r\n";
    char path[MAX_PATH + 16];
    HANDLE file;
    DWORD put = 0, err = 0;

    marker_path(path);
    file = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        return last_error();
    }
    if (!WriteFile(file, text, sizeof(text) - 1, &put, NULL) || !FlushFileBuffers(file)) {
        err = last_error();
    } else if (put != sizeof(text) - 1) {
        err = ERROR_HANDLE_DISK_FULL;
    }
    if (!CloseHandle(file) && !err) {
        err = last_error();
    }
    if (err) {
        DeleteFileA(path);
    }
    return err;
}

/* Compares the file of the driver with the checksum at its end. Returns 0
   and logs the reason when the driver must not be loaded. */
static int intact(const char *path)
{
    u8 part[4096], hash[SHA256_SIZE];
    Sha256 sum;
    HANDLE file;
    DWORD size, body, left, ask, got, err = 0;
    int found = VXDSUM_NONE;

    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                       FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        log_text_u("driver: not loaded, MCP9X.VXD could not be opened, error ", last_error());
        return 0;
    }
    size = GetFileSize(file, NULL);
    if (size >= VXDSUM_SIZE) {
        body = size - VXDSUM_SIZE;
        sha256_init(&sum);
        for (left = size; left != 0 && !err; left -= got) {
            /* The last read returns only the checksum. */
            ask = left > VXDSUM_SIZE ? left - VXDSUM_SIZE : VXDSUM_SIZE;
            if (ask > sizeof(part)) {
                ask = sizeof(part);
            }
            got = 0;
            if (!ReadFile(file, part, ask, &got, NULL)) {
                err = last_error();
            } else if (got != ask) {
                err = ERROR_HANDLE_EOF;
            } else if (left > VXDSUM_SIZE) {
                sha256_update(&sum, part, got);
            }
        }
        sha256_final(&sum, hash);
        if (!err) {
            found = vxdsum_check(part, body, hash);
        }
    }
    CloseHandle(file);
    if (err) {
        log_text_u("driver: not loaded, MCP9X.VXD could not be read, error ", err);
        return 0;
    }
    if (found == VXDSUM_OK) {
        return 1;
    }
    g_sys.driver_health = MCP9X_HEALTH_DRIVER_DAMAGED;
    if (found == VXDSUM_NONE) {
        log_text("driver: not loaded, MCP9X.VXD has no checksum at its end: it is damaged or cut off, or its build wrote none");
    } else if (found == VXDSUM_LENGTH) {
        log_text("driver: not loaded, MCP9X.VXD does not have the length that its checksum names");
    } else {
        log_text("driver: not loaded, MCP9X.VXD is damaged: its SHA-256 is not the one at its end");
    }
    return 0;
}

/* Loads the driver by opening MCP9X.VXD in the directory of MCP9X.EXE.
   Retail Windows 95 and Windows 98 SE do not find it by a path with a long
   name (docs/TESTING.md, "Phase 4, step 3: the path of the driver"), so
   the path is the short one. Without the marker the driver is not loaded.
   *marked is 1 when the marker was written. */
static HANDLE load(int *marked)
{
    char path[4 + MAX_PATH + 16];
    HANDLE driver;
    DWORD n, err;

    str_put(str_put(str_put(path, "\\\\.\\"), g_exe_dir), DRIVER_FILE);
    n = GetShortPathNameA(path + 4, path + 4, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        err = last_error();
        /* A file that is missing: error 2 on Windows 98 SE, 3 on Windows
           95 retail. */
        if (n == 0 && (err == ERROR_FILE_NOT_FOUND || err == ERROR_PATH_NOT_FOUND)) {
            log_text("driver: none, the directory of the daemon has no MCP9X.VXD");
        } else {
            log_text_u("driver: none, no short path of MCP9X.VXD, error ", err);
        }
        return INVALID_HANDLE_VALUE;
    }
    if (!intact(path + 4)) {
        return INVALID_HANDLE_VALUE;
    }
    err = marker_create();
    if (err) {
        log_text_u("driver: not loaded, MCP9XVXD.TRY could not be written, error ", err);
        return INVALID_HANDLE_VALUE;
    }
    *marked = 1;
    driver = CreateFileA(path, 0, 0, NULL, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    if (driver == INVALID_HANDLE_VALUE) {
        log_text_u("driver: none, Windows did not load MCP9X.VXD, error ", last_error());
    }
    return driver;
}

/* Asks the driver for its version and sets the capability. Returns 0 when
   the daemon cannot use the driver. */
static int usable(HANDLE driver)
{
    Mcp9xVxdVersion v;
    DWORD err;

    err = get_version(driver, &v);
    if (err) {
        log_text_u("driver: not used, the request for its version failed, error ", err);
    } else if (v.iface != MCP9X_VXD_INTERFACE) {
        log_text_x("driver: not used, it is of another build, with the interface 0x", v.iface);
        log_text_x("driver: the interface of this daemon is 0x", MCP9X_VXD_INTERFACE);
    } else if (v.load == MCP9X_VXD_DYNAMIC) {
        g_sys.caps |= MCP9X_CAP_VXD_DYNAMIC;
        log_text_x("driver: loaded by the daemon, interface 0x", v.iface);
    } else if (v.load == MCP9X_VXD_STATIC) {
        g_sys.caps |= MCP9X_CAP_VXD_STATIC;
        log_text_x("driver: loaded at the start of Windows, interface 0x", v.iface);
    } else {
        log_text_u("driver: not used, unknown kind of load ", v.load);
    }
    return (g_sys.caps & (MCP9X_CAP_VXD_DYNAMIC | MCP9X_CAP_VXD_STATIC)) != 0;
}

/* Opens a driver that is in memory already. */
static HANDLE open_loaded(void)
{
    return CreateFileA(LOADED_NAME, 0, 0, NULL, 0, 0, NULL);
}

void driver_open(void)
{
    char path[MAX_PATH + 16];
    HANDLE driver;
    DWORD err;
    int marked = 0;

    if (!(g_sys.caps & MCP9X_CAP_WIN9X)) {
        return;
    }
    if (!g_cfg.driver) {
        log_text("driver: none, MCP9X.INI does not have Driver=1");
        return;
    }
    /* From here on only a driver that the daemon can use clears the flag,
       so SYS_HEALTH reports every other outcome, also without a log. */
    g_sys.driver_health = MCP9X_HEALTH_DRIVER_FAILED;
    marker_path(path);
    if (marker_left(path)) {
        g_sys.driver_health = MCP9X_HEALTH_DRIVER_SKIPPED;
        log_text("driver: not loaded, MCP9XVXD.TRY exists: an earlier load of MCP9X.VXD did not end");
        log_text("driver: to load it at the next start, delete MCP9XVXD.TRY");
        return;
    }
    /* A driver can be in memory already, because Windows loaded it at its
       start, because the handle of another process is still open, or because
       it refused to be unloaded while a handle was open or during a call.
       A driver that has refused stays in memory, because nothing unloads it
       when its last handle is closed.
       DeleteFileA with the name of a driver asks Windows for the unload. Its
       return value does not tell whether that has worked, so the driver is
       opened again. When it is gone, load() loads it from the file. */
    driver = open_loaded();
    if (driver != INVALID_HANDLE_VALUE) {
        CloseHandle(driver);
        DeleteFileA(LOADED_NAME);
        driver = open_loaded();
    }
    if (driver == INVALID_HANDLE_VALUE) {
        driver = load(&marked);
    }
    if (driver != INVALID_HANDLE_VALUE) {
        if (usable(driver)) {
            g_driver = driver;
            g_sys.driver_health = 0;
            find_caps(driver);
        } else {
            /* When load() has loaded the driver, this close unloads it, and
               the driver can stop Windows during the unload too. The marker
               therefore still exists here. */
            CloseHandle(driver);
        }
    }
    if (marked) {
        err = marker_delete(path);
        if (err) {
            log_text_u("driver: MCP9XVXD.TRY could not be deleted, error ", err);
        }
    }
}
