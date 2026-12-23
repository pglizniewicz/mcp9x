/*
 * main.c - entry point of MCP9X.EXE.
 *
 *   MCP9X.EXE             the supervisor (this is what RunServices starts)
 *   MCP9X.EXE /worker     the worker process; started by the supervisor
 *   MCP9X.EXE /install    write the RunServices value, stop a daemon
 *                         that runs, start this one and wait until it
 *                         listens
 *   MCP9X.EXE /uninstall  remove the value and stop
 *   MCP9X.EXE /stop       stop the running daemon
 *   /quiet                with /install or /uninstall: no status window and no
 *                         message box
 */
#include "mcp9x.h"

/* TRUE when the command line has the switch (given in lower case). */
static int has_switch(const char *cmd, const char *name)
{
    u32 len = str_len(name);

    for (; *cmd; cmd++) {
        u32 i;

        for (i = 0; i < len; i++) {
            char ch = cmd[i];

            if (ch >= 'A' && ch <= 'Z') {
                ch = (char)(ch - 'A' + 'a');
            }
            if (ch != name[i]) {
                break;
            }
        }
        if (i == len && (cmd[len] == '\0' || cmd[len] == ' ')) {
            return 1;
        }
    }
    return 0;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    int quiet = has_switch(cmd, "/quiet");

    (void)inst;
    (void)prev;
    (void)show;

    if (has_switch(cmd, "/worker")) {
        return worker_main();
    }
    if (has_switch(cmd, "/install")) {
        return cmd_install(quiet);
    }
    if (has_switch(cmd, "/uninstall")) {
        return cmd_uninstall(quiet);
    }
    if (has_switch(cmd, "/stop")) {
        return cmd_stop();
    }
    return super_main();
}
