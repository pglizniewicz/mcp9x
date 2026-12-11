/*
 * MODALCLI - client of MODALSRV that shows that a call of ShowModal
 * returns to its caller only after the message box of the server is
 * closed.
 *
 * Usage: MODALCLI.EXE [outfile]
 *
 * The program has no window and no console. It writes one line per step
 * to outfile (default: MODALCLI.TXT in the directory of the EXE) and
 * flushes the file after each line; other programs can read the file
 * while this one runs. The steps:
 *   CoInitialize, CLSIDFromProgID("MCP9X.ModalSrv"), CoCreateInstance of
 *   the local server (OLE starts MODALSRV.EXE, which must be registered
 *   with MODALSRV.EXE /regserver);
 *   Counter twice: as a property, then as a method;
 *   Echo of a string and of a number;
 *   Sleep(500), with the time that the call took;
 *   ShowModal("close me"): the line "ShowModal: calling" before the call,
 *   and after it "ShowModal: returned B after N ms", where B is the id of
 *   the pressed button (1 = OK, 2 = Cancel) and N the time of the call;
 *   Counter once more, then Release of the object.
 *
 * Times are differences of GetTickCount. A step that fails writes
 * "<step>: failed 0x<HRESULT>"; a step whose result has the wrong type or
 * value writes a line that says so. When CLSIDFromProgID or
 * CoCreateInstance fails, the steps on the object are left out. The last
 * line is "End: every step succeeded" or "End: a step failed".
 *
 * Exit code: 0 when every step succeeded, 1 when a step failed, 2 when
 * the output file cannot be created.
 */
/* The Open Watcom <oaidl.h> gives the unions of VARIANT the names n1, n2
   and n3 when it is compiled as C, but the V_VT, V_I4 and V_BSTR macros of
   <oleauto.h> use these names only when NONAMELESSUNION is defined. */
#define NONAMELESSUNION
#include <windows.h>
#include <stdarg.h>
#include <ole2.h>
#include <oleauto.h>
#include <initguid.h>
#include "modalsrv.h"

static HANDLE s_out = INVALID_HANDLE_VALUE;
static int    s_failed;

/*
 * Writes one line to the output file and flushes the file, so that a
 * reader sees the line while a later step still runs. wvsprintfA writes
 * at most 1024 characters.
 */
static void line(const char *fmt, ...)
{
    char buf[1024 + 3];
    va_list ap;
    DWORD written;
    int n;

    va_start(ap, fmt);
    n = wvsprintfA(buf, fmt, ap);
    va_end(ap);
    buf[n++] = '\r';
    buf[n++] = '\n';
    WriteFile(s_out, buf, (DWORD)n, &written, NULL);
    FlushFileBuffers(s_out);
}

/* Writes the line of a failed step and sets s_failed, which becomes the
   exit code. */
static void failed(const char *step, HRESULT hr)
{
    line("%s: failed 0x%08lX", step, (unsigned long)hr);
    s_failed = 1;
}

/*
 * Copies the name of the output file to path: the command line without
 * the spaces and the quotation marks around it or, when the command line
 * is empty, MODALCLI.TXT in the directory of the EXE.
 */
static BOOL output_path(const char *cmd, char *path, DWORD size)
{
    DWORD n = 0;
    char stop = '\0';

    while (*cmd == ' ' || *cmd == '\t') {
        cmd++;
    }
    if (*cmd == '"') {
        stop = '"';
        cmd++;
    }
    while (*cmd && *cmd != stop && n < size - 1) {
        path[n++] = *cmd++;
    }
    while (n > 0 && (path[n - 1] == ' ' || path[n - 1] == '\t')) {
        n--;
    }
    path[n] = '\0';
    if (n > 0) {
        return TRUE;
    }

    n = GetModuleFileNameA(NULL, path, size);
    if (n == 0 || n >= size) {
        return FALSE;
    }
    while (n > 0 && path[n - 1] != '\\') {
        n--;
    }
    if (n + sizeof("MODALCLI.TXT") > size) {
        return FALSE;
    }
    lstrcpyA(path + n, "MODALCLI.TXT");
    return TRUE;
}

/*
 * Calls the member name of the object with no argument (arg == NULL) or
 * with one argument. The caller clears *result.
 */
static HRESULT call(IDispatch *disp, OLECHAR *name, WORD flags, VARIANT *arg,
                    VARIANT *result)
{
    DISPPARAMS params;
    DISPID id;
    UINT arg_err = 0;
    HRESULT hr;

    VariantInit(result);
    hr = disp->lpVtbl->GetIDsOfNames(disp, &IID_NULL, &name, 1,
                                     LOCALE_USER_DEFAULT, &id);
    if (FAILED(hr)) {
        return hr;
    }
    params.rgvarg = arg;
    params.rgdispidNamedArgs = NULL;
    params.cArgs = arg ? 1 : 0;
    params.cNamedArgs = 0;
    return disp->lpVtbl->Invoke(disp, id, &IID_NULL, LOCALE_USER_DEFAULT,
                                flags, &params, result, NULL, &arg_err);
}

/* Calls Counter and writes the returned number. */
static void step_counter(IDispatch *disp, WORD flags)
{
    VARIANT result;
    HRESULT hr;

    hr = call(disp, L"Counter", flags, NULL, &result);
    if (FAILED(hr)) {
        failed("Counter", hr);
    } else if (V_VT(&result) != VT_I4) {
        line("Counter: returned type %u, not VT_I4", (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        line("Counter: %ld", (long)V_I4(&result));
    }
    VariantClear(&result);
}

/* Calls Echo with a string and compares the returned string with it. */
static void step_echo_string(IDispatch *disp)
{
    static OLECHAR sent[] = L"echo text";
    char text[64];
    VARIANT arg;
    VARIANT result;
    HRESULT hr;

    VariantInit(&arg);
    V_VT(&arg) = VT_BSTR;
    V_BSTR(&arg) = SysAllocString(sent);
    if (!V_BSTR(&arg)) {
        failed("Echo string", E_OUTOFMEMORY);
        return;
    }
    hr = call(disp, L"Echo", DISPATCH_METHOD, &arg, &result);
    if (FAILED(hr)) {
        failed("Echo string", hr);
    } else if (V_VT(&result) != VT_BSTR ||
               SysStringLen(V_BSTR(&result)) != SysStringLen(V_BSTR(&arg)) ||
               memcmp(V_BSTR(&result), sent, sizeof(sent)) != 0 ||
               !WideCharToMultiByte(CP_ACP, 0, V_BSTR(&result), -1, text,
                                    sizeof(text), NULL, NULL)) {
        line("Echo string: returned type %u, not the string that was sent",
             (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        line("Echo string: \"%s\"", text);
    }
    VariantClear(&result);
    VariantClear(&arg);
}

/* Calls Echo with a VT_I4 and compares the returned number with it. */
static void step_echo_number(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    HRESULT hr;

    VariantInit(&arg);
    V_VT(&arg) = VT_I4;
    V_I4(&arg) = 12345;
    hr = call(disp, L"Echo", DISPATCH_METHOD, &arg, &result);
    if (FAILED(hr)) {
        failed("Echo number", hr);
    } else if (V_VT(&result) != VT_I4 || V_I4(&result) != 12345) {
        line("Echo number: returned type %u, not the number that was sent",
             (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        line("Echo number: %ld", (long)V_I4(&result));
    }
    VariantClear(&result);
}

/* Calls Sleep(500) and writes the time that the call took. */
static void step_sleep(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    HRESULT hr;
    DWORD start;
    DWORD ms;

    VariantInit(&arg);
    V_VT(&arg) = VT_I4;
    V_I4(&arg) = 500;
    start = GetTickCount();
    hr = call(disp, L"Sleep", DISPATCH_METHOD, &arg, &result);
    ms = GetTickCount() - start;
    if (FAILED(hr)) {
        failed("Sleep(500)", hr);
    } else {
        line("Sleep(500): returned after %lu ms", (unsigned long)ms);
    }
    VariantClear(&result);
}

/*
 * Calls ShowModal. The line "ShowModal: calling" is in the file while the
 * message box of the server is open; the next line follows when the call
 * has returned.
 */
static void step_show_modal(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    HRESULT hr;
    DWORD start;
    DWORD ms;

    VariantInit(&arg);
    V_VT(&arg) = VT_BSTR;
    V_BSTR(&arg) = SysAllocString(L"close me");
    if (!V_BSTR(&arg)) {
        failed("ShowModal", E_OUTOFMEMORY);
        return;
    }
    line("ShowModal: calling");
    start = GetTickCount();
    hr = call(disp, L"ShowModal", DISPATCH_METHOD, &arg, &result);
    ms = GetTickCount() - start;
    if (FAILED(hr)) {
        failed("ShowModal", hr);
    } else if (V_VT(&result) != VT_I4) {
        line("ShowModal: returned type %u, not VT_I4 (after %lu ms)",
             (UINT)V_VT(&result), (unsigned long)ms);
        s_failed = 1;
    } else {
        line("ShowModal: returned %ld after %lu ms", (long)V_I4(&result),
             (unsigned long)ms);
    }
    VariantClear(&result);
    VariantClear(&arg);
}

/* Writes the CLSID as a line and compares it with the CLSID of modalsrv.h. */
static BOOL check_clsid(const CLSID *clsid)
{
    OLECHAR wide[40];
    char text[40];

    text[0] = '\0';
    if (StringFromGUID2(clsid, wide, 40)) {
        WideCharToMultiByte(CP_ACP, 0, wide, -1, text, sizeof(text),
                            NULL, NULL);
    }
    if (!IsEqualCLSID(clsid, &CLSID_ModalSrv)) {
        line("CLSIDFromProgID: %s is not the CLSID of this MODALSRV version",
             text);
        s_failed = 1;
        return FALSE;
    }
    line("CLSIDFromProgID: %s", text);
    return TRUE;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char path[MAX_PATH];
    IDispatch *disp = NULL;
    CLSID clsid;
    HRESULT hr;

    (void)inst;
    (void)prev;
    (void)show;
    if (!output_path(cmd, path, sizeof(path))) {
        return 2;
    }
    /* FILE_SHARE_READ: a reader can open the file while the message box
       is open. */
    s_out = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL,
                        CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }

    hr = CoInitialize(NULL);
    if (FAILED(hr)) {
        failed("CoInitialize", hr);
        CloseHandle(s_out);
        return 1;
    }
    line("CoInitialize: done");

    hr = CLSIDFromProgID(MODALSRV_PROGID_W, &clsid);
    if (FAILED(hr)) {
        failed("CLSIDFromProgID", hr);
    } else if (check_clsid(&clsid)) {
        hr = CoCreateInstance(&clsid, NULL, CLSCTX_LOCAL_SERVER,
                              &IID_IDispatch, (void **)&disp);
        if (FAILED(hr)) {
            failed("CoCreateInstance", hr);
            disp = NULL;
        } else {
            line("CoCreateInstance: done");
        }
    }

    if (disp) {
        step_counter(disp, DISPATCH_PROPERTYGET);
        step_counter(disp, DISPATCH_METHOD);
        step_echo_string(disp);
        step_echo_number(disp);
        step_sleep(disp);
        step_show_modal(disp);
        step_counter(disp, DISPATCH_METHOD);
        disp->lpVtbl->Release(disp);
        line("Release: done");
    }

    CoUninitialize();
    line(s_failed ? "End: a step failed" : "End: every step succeeded");
    CloseHandle(s_out);
    return s_failed;
}
