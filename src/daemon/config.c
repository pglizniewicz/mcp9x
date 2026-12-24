/*
 * config.c - reads MCP9X.INI next to the executable, once, at startup.
 *
 *   [mcp9x]
 *   Secret=...          shared secret of SYS_AUTH; required
 *   Port=9800
 *   Bind=0.0.0.0        address to listen on
 *   Bridge=0.0.0.0      the only peer address accepted; 0.0.0.0 = any
 *   MaxPayload=65536    largest frame payload
 *   Log=0               1 = write MCP9X.LOG
 *   HangSeconds=15      supervisor: restart a worker whose net thread
 *                       has not moved for this long
 *   MaxRestarts=20      supervisor: restarts one after another before
 *                       it gives up; a worker that has served for 60 s
 *                       starts the count again
 *   Driver=0            1 = load the driver MCP9X.VXD (driver.c)
 *
 *   [write]             write classes (PLAN.md 6); the first four are off by
 *   Port=0  PhysMem=0   default
 *   Sector=0  ProcMem=0
 *   General=1           registry, file, process and COM changes and
 *                       SYS_RESET; the bridge applies it to its window and
 *                       input tools as well
 */
#include "ini.h"
#include "mcp9x.h"

#define CFG_NO_FILE     1
#define CFG_NO_SECRET   2
#define CFG_BAD_ADDRESS 3
#define CFG_BAD_VALUE   4

const char *config_error_text(int code)
{
    switch (code) {
    case CFG_NO_FILE:
        return "MCP9X.INI was not found next to MCP9X.EXE.";
    case CFG_NO_SECRET:
        return "MCP9X.INI has no Secret value in section [mcp9x].";
    case CFG_BAD_ADDRESS:
        return "Bind or Bridge in MCP9X.INI is not an IPv4 address.";
    case CFG_BAD_VALUE:
        return "Port or MaxPayload in MCP9X.INI is out of range.";
    default:
        return "";
    }
}

static void find_exe_dir(void)
{
    u32 i, slash = 0;

    GetModuleFileNameA(NULL, g_exe_path, sizeof(g_exe_path));
    for (i = 0; g_exe_path[i]; i++) {
        if (IsDBCSLeadByte((BYTE)g_exe_path[i]) && g_exe_path[i + 1]) {
            i++;
        } else if (g_exe_path[i] == '\\') {
            slash = i + 1;
        }
    }
    mem_copy(g_exe_dir, g_exe_path, slash);
    g_exe_dir[slash] = '\0';
}

int config_load(void)
{
    char path[MAX_PATH + 16];
    char value[160];
    char *text;
    HANDLE file;
    DWORD size, got = 0;
    int n, result = 0;
    u32 v;

    find_exe_dir();
    mem_zero(&g_cfg, sizeof(g_cfg));

    str_put(str_put(path, g_exe_dir), "MCP9X.INI");
    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                       FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        return CFG_NO_FILE;
    }
    size = GetFileSize(file, NULL);
    if (size == 0xFFFFFFFFUL || size > 65536UL) {
        CloseHandle(file);
        return CFG_NO_FILE;
    }
    text = (char *)mem_alloc(size + 1);
    if (!text || !ReadFile(file, text, size, &got, NULL)) {
        CloseHandle(file);
        mem_free(text);
        return CFG_NO_FILE;
    }
    CloseHandle(file);

    n = ini_get(text, got, "mcp9x", "Secret", value, sizeof(value));
    if (n <= 0 || (u32)n > sizeof(g_cfg.secret)) {
        result = CFG_NO_SECRET;
    } else {
        mem_copy(g_cfg.secret, value, (u32)n);
        g_cfg.secret_len = (u32)n;
    }

    v = ini_get_u32(text, got, "mcp9x", "Port", MCP9X_TCP_PORT);
    if (v == 0 || v > 65535UL) {
        result = result ? result : CFG_BAD_VALUE;
    }
    g_cfg.port = (u16)v;

    v = ini_get_u32(text, got, "mcp9x", "MaxPayload", MCP9X_MAX_PAYLOAD);
    if (v < MCP9X_MIN_PAYLOAD || v > 0x100000UL) {
        result = result ? result : CFG_BAD_VALUE;
    }
    g_cfg.max_payload = v;
    g_cfg.max_response = MCP9X_MAX_RESPONSE;

    if (ini_get(text, got, "mcp9x", "Bind", value, sizeof(value)) > 0 &&
        !parse_ipv4(value, g_cfg.bind_addr)) {
        result = result ? result : CFG_BAD_ADDRESS;
    }
    if (ini_get(text, got, "mcp9x", "Bridge", value, sizeof(value)) > 0 &&
        !parse_ipv4(value, g_cfg.bridge_addr)) {
        result = result ? result : CFG_BAD_ADDRESS;
    }

    g_cfg.log = ini_get_u32(text, got, "mcp9x", "Log", 0);
    g_cfg.hang_seconds = ini_get_u32(text, got, "mcp9x", "HangSeconds", 15);
    if (g_cfg.hang_seconds < 2) {
        g_cfg.hang_seconds = 2;
    }
    g_cfg.max_restarts = ini_get_u32(text, got, "mcp9x", "MaxRestarts", 20);
    g_cfg.driver = ini_get_u32(text, got, "mcp9x", "Driver", 0);

    if (ini_get_u32(text, got, "write", "Port", 0)) {
        g_cfg.write_classes |= MCP9X_W_PORT;
    }
    if (ini_get_u32(text, got, "write", "PhysMem", 0)) {
        g_cfg.write_classes |= MCP9X_W_PHYSMEM;
    }
    if (ini_get_u32(text, got, "write", "Sector", 0)) {
        g_cfg.write_classes |= MCP9X_W_SECTOR;
    }
    if (ini_get_u32(text, got, "write", "ProcMem", 0)) {
        g_cfg.write_classes |= MCP9X_W_PROCMEM;
    }
    if (ini_get_u32(text, got, "write", "General", 1)) {
        g_cfg.write_classes |= MCP9X_W_GENERAL;
    }

    mem_free(text);
    return result;
}
