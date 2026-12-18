/*
 * globals.c - data that every part of the daemon reads. The values are
 * written at startup, before the net thread serves (g_sys.caps gets
 * MCP9X_CAP_COM when the com thread has started); only
 * g_shared->net_counter, the nonce seed in g_sys and g_session_id change
 * afterwards (net thread).
 */
#include "mcp9x.h"

Config  g_cfg;
char    g_exe_path[MAX_PATH];
char    g_exe_dir[MAX_PATH];
SysInfo g_sys;
volatile LONG g_session_id;

/* Used when the worker runs without a supervisor. */
static Shared s_local_shared;
Shared       *g_shared = &s_local_shared;
