/*
 * driver.c - finds and loads the driver MCP9X.VXD (PLAN.md 4.2.1). Main
 * thread of the worker, before the other threads exist.
 *
 * The daemon works without the driver. When there is none, or when it
 * cannot be used, the hello has no capability of the driver and on Windows
 * 9x the log has the reason.
 *
 * The handle stays open until the process ends. Windows then closes it,
 * also after TerminateProcess. When the last handle of a driver that was
 * loaded for a program is closed, Windows unloads the driver
 * (docs/TESTING.md, "Phase 4, step 1", row 4a of the results).
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"
#include "vxdid.h"

static HANDLE s_driver = INVALID_HANDLE_VALUE;

static DWORD last_error(void)
{
    DWORD err = GetLastError();

    return err ? err : ERROR_GEN_FAILURE;
}

static DWORD get_version(HANDLE driver, Mcp9xVxdVersion *v)
{
    Mcp9xVxdIn in;
    DWORD got = 0;

    in.size = sizeof(in);
    in.iface = MCP9X_VXD_INTERFACE;
    mem_zero(v, sizeof(*v));
    if (!DeviceIoControl(driver, MCP9X_IOCTL_GET_VERSION, &in, sizeof(in), v, sizeof(*v),
                         &got, NULL)) {
        return last_error();
    }
    if (got != sizeof(*v) || v->size != sizeof(*v)) {
        return ERROR_INVALID_DATA;
    }
    return 0;
}

/* Loads the driver by opening MCP9X.VXD in the directory of MCP9X.EXE.
   Retail Windows 95 and Windows 98 SE do not find it by a path with a long
   name (docs/TESTING.md, "Phase 4, step 3: the path of the driver"), so
   the path is the short one. */
static HANDLE load(void)
{
    char path[4 + MAX_PATH + 16];
    HANDLE driver;
    DWORD n;

    str_put(str_put(str_put(path, "\\\\.\\"), g_exe_dir), "MCP9X.VXD");
    n = GetShortPathNameA(path + 4, path + 4, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        DWORD err = last_error();

        /* A file that is missing: error 2 on Windows 98 SE, 3 on Windows
           95 retail. */
        if (n == 0 && (err == ERROR_FILE_NOT_FOUND || err == ERROR_PATH_NOT_FOUND)) {
            log_text("driver: none, the directory of the daemon has no MCP9X.VXD");
        } else {
            log_text_u("driver: none, no short path of MCP9X.VXD, error ", err);
        }
        return INVALID_HANDLE_VALUE;
    }
    driver = CreateFileA(path, 0, 0, NULL, CREATE_NEW, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    if (driver == INVALID_HANDLE_VALUE) {
        log_text_u("driver: none, Windows did not load MCP9X.VXD, error ", last_error());
    }
    return driver;
}

void driver_open(void)
{
    Mcp9xVxdVersion v;
    HANDLE driver;
    DWORD err;

    if (!(g_sys.caps & MCP9X_CAP_WIN9X)) {
        return;
    }
    /* A driver can be in memory already, because Windows loaded it at its
       start or because the handle of another process is still open. */
    driver = CreateFileA("\\\\.\\MCP9X", 0, 0, NULL, 0, 0, NULL);
    if (driver == INVALID_HANDLE_VALUE) {
        driver = load();
    }
    if (driver == INVALID_HANDLE_VALUE) {
        return;
    }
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
    if (g_sys.caps & (MCP9X_CAP_VXD_DYNAMIC | MCP9X_CAP_VXD_STATIC)) {
        s_driver = driver;
    } else {
        CloseHandle(driver);
    }
}
