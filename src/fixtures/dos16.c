/*
 * DOS16 - 16-bit Windows task that calls MS-DOS in a loop.
 *
 * Usage: DOS16.EXE outfile seconds
 *
 * These calls return data to a buffer of the task. MS-DOS can only write below
 * 1 MB, so Windows copies the data through the translation buffer, which the
 * driver MCP9X.VXD also uses for the sectors of a disk (src/vxd/int13.asm):
 *
 *   country  Int 21h function 6501h, the country information
 *   device   Int 21h function 440Dh, code 0860h, the parameters of drive C:
 *
 * Int 13h function 02h is not among them: Windows 98 SE returned an error for
 * it, even when this task was the only one that called it.
 *
 * The task compares every answer with the first one of the same call. At the
 * end it writes one line to outfile: the number of the loops, then for each
 * call the number of the errors and of the answers that were different, and a
 * checksum of the first answers, for a comparison of two runs. It yields after
 * each loop.
 */
#include <windows.h>
#include <dos.h>
#include <string.h>

#define KINDS  2
#define ROOM   512

static char s_first[KINDS][ROOM];
static char s_now[ROOM];

/* Makes one call; returns 0, or 1 when the carry flag is set. */
static int ask(int kind)
{
    union REGS r;
    struct SREGS s;

    memset(s_now, 0, sizeof(s_now));
    memset(&r, 0, sizeof(r));
    segread(&s);
    s.es = s.ds;
    if (kind == 0) {
        r.x.ax = 0x6501;
        r.x.bx = 0xFFFF;
        r.x.dx = 0xFFFF;
        r.x.cx = 41;
        r.x.di = (unsigned)s_now;
    } else {
        r.x.ax = 0x440D;
        r.x.bx = 3;
        r.x.cx = 0x0860;
        r.x.dx = (unsigned)s_now;
    }
    int86x(0x21, &r, &r, &s);
    return r.x.cflag != 0;
}

int PASCAL WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    static char name[128];
    static char text[200];
    DWORD errors[KINDS] = { 0, 0 };
    DWORD wrong[KINDS] = { 0, 0 };
    BOOL known[KINDS] = { FALSE, FALSE };
    DWORD loops = 0;
    DWORD sum = 0;
    DWORD seconds = 0;
    DWORD start = GetTickCount();
    HFILE out;
    MSG msg;
    int i;

    (void)inst;
    (void)prev;
    (void)show;
    for (i = 0; *cmd && *cmd != ' ' && i < (int)sizeof(name) - 1; i++) {
        name[i] = *cmd++;
    }
    while (*cmd == ' ') {
        cmd++;
    }
    while (*cmd >= '0' && *cmd <= '9') {
        seconds = seconds * 10 + (DWORD)(*cmd++ - '0');
    }
    while (GetTickCount() - start < seconds * 1000) {
        for (i = 0; i < KINDS; i++) {
            if (ask(i)) {
                errors[i]++;
            } else if (!known[i]) {
                memcpy(s_first[i], s_now, ROOM);
                known[i] = TRUE;
            } else if (memcmp(s_first[i], s_now, ROOM) != 0) {
                wrong[i]++;
            }
        }
        loops++;
        while (PeekMessage(&msg, NULL, 0, 0, PM_REMOVE)) {
            DispatchMessage(&msg);
        }
    }
    for (i = 0; i < KINDS * ROOM; i++) {
        sum = sum * 31 + (BYTE)s_first[i / ROOM][i % ROOM];
    }
    out = _lcreat(name, 0);
    if (out == HFILE_ERROR) {
        return 1;
    }
    wsprintf(text,
             "done, dos: %lu loops, country %lu errors %lu wrong, device %lu errors %lu wrong, "
             "first answers %08lX\r\n",
             loops, errors[0], wrong[0], errors[1], wrong[1], sum);
    _lwrite(out, text, lstrlen(text));
    _lclose(out);
    return 0;
}
