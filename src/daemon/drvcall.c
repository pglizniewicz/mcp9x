/*
 * drvcall.c - calls of the driver MCP9X.VXD (include/mcp9x_vxd.h). The net
 * thread and the io worker use this module; driver.c loads the driver.
 */
#include "mcp9x.h"
#include "mcp9x_vxd.h"
#include "vxdid.h"

HANDLE g_driver = INVALID_HANDLE_VALUE;

DWORD driver_call(HANDLE driver, u32 code, void *in, u32 head_size, u32 in_len, void *out,
                  u32 out_len)
{
    Mcp9xVxdIn *head = in;
    DWORD got = 0;

    head->size = head_size;
    head->iface = MCP9X_VXD_INTERFACE;
    if (!DeviceIoControl(driver, code, in, in_len, out, out_len, &got, NULL)) {
        DWORD err = GetLastError();

        return err ? err : ERROR_GEN_FAILURE;
    }
    return got == out_len ? 0 : ERROR_INVALID_DATA;
}
