/*
 * routes.c - which worker runs which command.
 *
 * The net thread looks a command up here and hands the job to the worker;
 * it never calls a handler itself. This file is not one of the NET_OBJS:
 * it refers to handlers that call USER32 and other libraries.
 */
#include "mcp9x.h"

const Route g_routes[] = {
    { MCP9X_SYS_RESET, WORKER_UI, sys_reset },

    { MCP9X_UI_WINDOW_TREE, WORKER_UI, ui_window_tree },
    { MCP9X_UI_GET_TEXT, WORKER_UI, ui_get_text },
    { MCP9X_UI_SET_TEXT, WORKER_UI, ui_set_text },
    { MCP9X_UI_MESSAGES, WORKER_UI, ui_messages },
    { MCP9X_UI_GET_MENU, WORKER_UI, ui_get_menu },
    { MCP9X_UI_INVOKE_MENU, WORKER_UI, ui_invoke_menu },
    { MCP9X_UI_WINDOW_ACTION, WORKER_UI, ui_window_action },
    { MCP9X_UI_CAPTURE, WORKER_UI, ui_capture },
    { MCP9X_UI_INPUT, WORKER_UI, ui_input },
    { MCP9X_UI_TYPE_TEXT, WORKER_UI, ui_type_text },

    { MCP9X_REG_ENUM, WORKER_IO, reg_enum },
    { MCP9X_REG_GET, WORKER_IO, reg_get },
    { MCP9X_REG_SET, WORKER_IO, reg_set },
    { MCP9X_REG_CREATE_KEY, WORKER_IO, reg_create_key },
    { MCP9X_REG_DELETE_VALUE, WORKER_IO, reg_delete_value },
    { MCP9X_REG_DELETE_KEY, WORKER_IO, reg_delete_key },

    { MCP9X_PROC_LIST, WORKER_IO, proc_list },
    { MCP9X_PROC_KILL, WORKER_EXEC, proc_kill },
    { MCP9X_PROC_EXEC, WORKER_EXEC, proc_exec },
    { MCP9X_PROC_READ_MEM, WORKER_IO, proc_read_mem },
    { MCP9X_PROC_WRITE_MEM, WORKER_IO, proc_write_mem },

    { MCP9X_FS_LIST, WORKER_IO, fs_list },
    { MCP9X_FS_STAT, WORKER_IO, fs_stat },
    { MCP9X_FS_READ, WORKER_IO, fs_read },
    { MCP9X_FS_WRITE, WORKER_IO, fs_write },
    { MCP9X_FS_DELETE, WORKER_IO, fs_delete },
    { MCP9X_FS_MKDIR, WORKER_IO, fs_mkdir },
    { MCP9X_FS_RMDIR, WORKER_IO, fs_rmdir },
    { MCP9X_FS_MOVE, WORKER_IO, fs_move },
    { MCP9X_FS_DRIVES, WORKER_IO, fs_drives },

    { MCP9X_COM_CREATE, WORKER_COM, com_create },
    { MCP9X_COM_GET_ACTIVE, WORKER_COM, com_get_active },
    { MCP9X_COM_RELEASE, WORKER_COM, com_release },
    { MCP9X_COM_INVOKE, WORKER_COM, com_invoke },
    { MCP9X_COM_MEMBERS, WORKER_COM, com_members },
    { MCP9X_COM_RESULT, WORKER_COM, com_result },

    { MCP9X_HW_SECTOR_READ, WORKER_IO, hw_sector_read },
    { MCP9X_HW_SECTOR_WRITE, WORKER_IO, hw_sector_write },
    { MCP9X_HW_VOL_LOCK, WORKER_IO, hw_vol_lock },
    { MCP9X_HW_VOL_UNLOCK, WORKER_IO, hw_vol_unlock },
    { MCP9X_HW_DISK_INFO, WORKER_IO, hw_disk_info },
    { MCP9X_HW_DISK_READ, WORKER_IO, hw_disk_read },
    { MCP9X_HW_DISK_WRITE, WORKER_IO, hw_disk_write },
    { MCP9X_HW_DISK_LOCK, WORKER_IO, hw_disk_lock },
    { MCP9X_HW_DISK_UNLOCK, WORKER_IO, hw_disk_unlock },
#ifdef MCP9X_DEBUG
    { MCP9X_DBG_UI_ECHO, WORKER_UI, dbg_ui_echo },
    { MCP9X_DBG_IO_ECHO, WORKER_IO, dbg_io_echo },
#endif
    { 0, 0, NULL }
};

const int g_route_count = (int)(sizeof(g_routes) / sizeof(g_routes[0])) - 1;
