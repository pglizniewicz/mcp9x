/*
 * PORTHOLD - holds a TCP port, a view of the shared memory of the daemon
 * or the stop event of the daemon for a number of seconds, reports which
 * names of a daemon exist and reads the text of a window of MCP9X.EXE, for
 * the checks of MCP9X.EXE /install (tools/install_check.py,
 * tools/wine-install.sh). It is not part of the product.
 *
 * Usage: PORTHOLD.EXE PORT SECONDS [/view] [/event]
 *        PORTHOLD.EXE 0 SECONDS /names
 *        PORTHOLD.EXE 0 0 /box
 *
 *   PORT     TCP port to listen on, on every address; 0 = no port
 *   SECONDS  the program ends after this time; with /event, after this
 *            time from the moment at which it has opened the event
 *   /view    open the file mapping MCP9X.Shared and keep a handle and a
 *            view of it
 *   /event   wait up to SECONDS for the event MCP9X.Stop to exist, open
 *            it, and keep the handle for SECONDS from then on: the name
 *            of the event then exists after the daemon has ended
 *
 *   /names   wait SECONDS, then say whether a daemon exists, by the two
 *            names that MCP9X.EXE tests for it. The exit status is 4 for
 *            none, 5 for the mutex MCP9X.Running (a supervisor), 6 for
 *            the event MCP9X.Stop (a supervisor or a worker), 7 for both.
 *            No status is 0, because a PORTHOLD.EXE without this switch
 *            ends with 0.
 *   /box     write the text of the window of MCP9X.EXE (the box, or the
 *            status window) to the file BOX.TXT beside PORTHOLD.EXE: the
 *            longest text of a static control of the dialog with the
 *            title MCP9X. The exit status is 4 when it is written, 5
 *            without such a window, 6 when the file could not be written.
 *
 * The program accepts no connection: a client that connects stays in the
 * backlog of the port. It has no window.
 *
 * Exit status without /names and /box: 0 at its end; 2 when Winsock
 * could not be started or the port could not be opened; 3 when the mapping
 * of /view could not be opened or the event of /event did not exist in time.
 */
#include <windows.h>
#include <winsock.h>

/* The handle and the view of MCP9X.Shared, the handle of the stop event
   and the socket of the port; all are kept until the process ends. On
   Windows 98 SE a view was enough to keep the mapping and its name after
   the daemon had ended (docs/TESTING.md, "The memory of a stopped
   daemon"); under Wine the name is removed when the last handle is
   closed, so the handle is kept too. */
static HANDLE s_map;
static const void *s_view;
static HANDLE s_event;
static SOCKET s_port = INVALID_SOCKET;

/* The text that /box found: the longest text of a static control. */
static char s_text[1024];
static int s_text_len;

static const char *number(const char *p, unsigned long *out)
{
    unsigned long v = 0;

    while (*p == ' ') {
        p++;
    }
    while (*p >= '0' && *p <= '9') {
        v = v * 10 + (unsigned long)(*p - '0');
        p++;
    }
    *out = v;
    return p;
}

static int has_switch(const char *p, const char *word)
{
    for (; *p; p++) {
        if (*p == '/') {
            const char *a = p + 1;
            const char *b = word;

            while (*b && *a == *b) {
                a++;
                b++;
            }
            if (!*b) {
                return 1;
            }
        }
    }
    return 0;
}

/* The names by which MCP9X.EXE finds a daemon (daemon_exists() in
   src/daemon/super.c), opened with the access that it asks for. */
static int names(void)
{
    HANDLE mutex = OpenMutexA(SYNCHRONIZE, FALSE, "MCP9X.Running");
    HANDLE event = OpenEventA(SYNCHRONIZE, FALSE, "MCP9X.Stop");
    int found = 4 + (mutex ? 1 : 0) + (event ? 2 : 0);

    if (mutex) {
        CloseHandle(mutex);
    }
    if (event) {
        CloseHandle(event);
    }
    return found;
}

static BOOL CALLBACK longest_static(HWND child, LPARAM unused)
{
    char cls[16];
    char text[sizeof(s_text)];
    int len;

    (void)unused;
    if (GetClassNameA(child, cls, sizeof(cls)) && lstrcmpiA(cls, "Static") == 0) {
        len = GetWindowTextA(child, text, sizeof(text));
        if (len > s_text_len) {
            lstrcpyA(s_text, text);
            s_text_len = len;
        }
    }
    return TRUE;
}

static int box(void)
{
    char path[MAX_PATH];
    HWND dialog = FindWindowA("#32770", "MCP9X");
    HANDLE file;
    DWORD done = 0;
    int i, ok;

    if (!dialog) {
        return 5;
    }
    EnumChildWindows(dialog, longest_static, 0);
    i = (int)GetModuleFileNameA(NULL, path, sizeof(path) - 8);
    while (i > 0 && path[i - 1] != '\\') {
        i--;
    }
    lstrcpyA(path + i, "BOX.TXT");
    file = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        return 6;
    }
    ok = WriteFile(file, s_text, (DWORD)s_text_len, &done, NULL) && done == (DWORD)s_text_len;
    CloseHandle(file);
    return ok ? 4 : 6;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    unsigned long port, seconds;
    const char *rest;

    (void)inst;
    (void)prev;
    (void)show;

    rest = number(cmd, &port);
    rest = number(rest, &seconds);
    if (has_switch(rest, "names")) {
        Sleep(seconds * 1000UL);
        return names();
    }
    if (has_switch(rest, "box")) {
        return box();
    }
    if (has_switch(rest, "view")) {
        s_map = OpenFileMappingA(FILE_MAP_READ, FALSE, "MCP9X.Shared");
        s_view = s_map ? MapViewOfFile(s_map, FILE_MAP_READ, 0, 0, 0) : NULL;
        if (!s_view) {
            return 3;
        }
    }
    if (has_switch(rest, "event")) {
        unsigned long waited = 0;

        for (;;) {
            s_event = OpenEventA(SYNCHRONIZE, FALSE, "MCP9X.Stop");
            if (s_event || waited >= seconds * 1000UL) {
                break;
            }
            Sleep(50);
            waited += 50;
        }
        if (!s_event) {
            return 3;
        }
    }
    if (port != 0) {
        WSADATA wsa;
        struct sockaddr_in addr;

        if (WSAStartup(MAKEWORD(1, 1), &wsa) != 0) {
            return 2;
        }
        s_port = socket(AF_INET, SOCK_STREAM, 0);
        ZeroMemory(&addr, sizeof(addr));
        addr.sin_family = AF_INET;
        addr.sin_addr.s_addr = htonl(INADDR_ANY);
        addr.sin_port = htons((u_short)port);
        if (s_port == INVALID_SOCKET ||
            bind(s_port, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
            listen(s_port, 5) != 0) {
            return 2;
        }
    }
    Sleep(seconds * 1000UL);
    return 0;
}
