/*
 * sysinfo.c - values that are read once, before the threads start.
 *
 * GetWindowsDirectoryA and GetSystemDirectoryA wait for Win16Mutex
 * (docs/STALL.md), and SYS_HELLO and SYS_SYSINFO are answered on the net
 * thread, so their data is collected here.
 */
#include "mcp9x.h"
#include "sha256.h"

void sysinfo_gather(void)
{
    OSVERSIONINFOA vi;
    SYSTEM_INFO si;
    MEMORYSTATUS ms;
    LARGE_INTEGER pc;
    FILETIME ft;
    Sha256 sha;
    char text[MAX_PATH];
    DWORD n;

    g_sys.start_tick = GetTickCount();

    mem_zero(&vi, sizeof(vi));
    vi.dwOSVersionInfoSize = sizeof(vi);
    GetVersionExA(&vi);
    g_sys.platform = vi.dwPlatformId;
    g_sys.os_major = vi.dwMajorVersion;
    g_sys.os_minor = vi.dwMinorVersion;
    g_sys.os_build = LOWORD(vi.dwBuildNumber);
    g_sys.ansi_cp = GetACP();
    g_sys.oem_cp = GetOEMCP();

    g_sys.caps = 0;
#ifdef MCP9X_DEBUG
    g_sys.caps |= MCP9X_CAP_DEBUG;
#endif
    g_sys.caps |= MCP9X_CAP_UI | MCP9X_CAP_REG | MCP9X_CAP_PROC | MCP9X_CAP_FS;
    if (vi.dwPlatformId == VER_PLATFORM_WIN32_WINDOWS) {
        g_sys.caps |= MCP9X_CAP_WIN9X | MCP9X_CAP_HW_PORT | MCP9X_CAP_HW_VOLUME;
    }

    GetSystemInfo(&si);
    ms.dwLength = sizeof(ms);
    GlobalMemoryStatus(&ms);

    buf_init(&g_sys.sysinfo);
    buf_u32(&g_sys.sysinfo, g_sys.platform);
    buf_u32(&g_sys.sysinfo, g_sys.os_major);
    buf_u32(&g_sys.sysinfo, g_sys.os_minor);
    buf_u32(&g_sys.sysinfo, g_sys.os_build);
    buf_u32(&g_sys.sysinfo, g_sys.ansi_cp);
    buf_u32(&g_sys.sysinfo, g_sys.oem_cp);
    buf_u32(&g_sys.sysinfo, si.dwProcessorType);
    buf_u32(&g_sys.sysinfo, si.dwNumberOfProcessors);
    buf_u32(&g_sys.sysinfo, (u32)(ms.dwTotalPhys / 1024));
    buf_u32(&g_sys.sysinfo, si.dwPageSize);
    buf_cstr(&g_sys.sysinfo, vi.szCSDVersion);
    n = sizeof(text);
    if (!GetComputerNameA(text, &n)) {
        text[0] = '\0';
    }
    buf_cstr(&g_sys.sysinfo, text);
    if (!GetWindowsDirectoryA(text, sizeof(text))) {
        text[0] = '\0';
    }
    buf_cstr(&g_sys.sysinfo, text);
    if (!GetSystemDirectoryA(text, sizeof(text))) {
        text[0] = '\0';
    }
    buf_cstr(&g_sys.sysinfo, text);
    buf_cstr(&g_sys.sysinfo, g_exe_path);

    /* Seed of the nonce generator: values an outsider cannot know in
       full, hashed together with the secret. */
    pc.QuadPart = 0;
    QueryPerformanceCounter(&pc);
    GetSystemTimeAsFileTime(&ft);
    n = GetCurrentProcessId();
    sha256_init(&sha);
    sha256_update(&sha, g_cfg.secret, g_cfg.secret_len);
    sha256_update(&sha, &pc, sizeof(pc));
    sha256_update(&sha, &ft, sizeof(ft));
    sha256_update(&sha, &n, sizeof(n));
    sha256_update(&sha, &ms, sizeof(ms));
    sha256_update(&sha, &g_sys.start_tick, sizeof(g_sys.start_tick));
    sha256_final(&sha, g_sys.seed);
}
