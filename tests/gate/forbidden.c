/*
 * forbidden.c - a program that both gates must reject ("make
 * gate-selftest"). It imports a function that is not on the import
 * allow-list (kernel32!GetFileAttributesExA is absent from Windows 95) and
 * calls USER32, which the net thread must never do. The self-test also
 * runs tools/pestamp.py --check on the linked program, which holds the
 * time of its link.
 */
#include <windows.h>

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    WIN32_FILE_ATTRIBUTE_DATA data;

    (void)inst;
    (void)prev;
    (void)show;
    GetFileAttributesExA(cmd, GetFileExInfoStandard, &data);
    return FindWindowA("Shell_TrayWnd", NULL) != NULL;
}
