/*
 * MODALCLI - client of the Automation test servers. It checks the members
 * of the test object (testobj.c) on the local server MODALSRV.EXE and on
 * the in-process server TESTSRV.DLL, and shows that a call of ShowModal
 * returns to its caller only after the message box of the server is
 * closed.
 *
 * Usage: MODALCLI.EXE [outfile] [/nomodal] [/nodeferred] [/typedlocal]
 *        MODALCLI.EXE [outfile] /active
 *
 * The program has no window and no console. It writes one line per step
 * to outfile (default: MODALCLI.TXT in the directory of the EXE) and
 * flushes the file after each line; other programs can read the file
 * while this one runs. The path of outfile may be in quotation marks. The
 * switches are written as /name or -name; the other word is the name of
 * the output file.
 *
 * The steps on the local server (the servers must be registered with
 * MODALSRV.EXE /regserver):
 *   CoInitialize, CLSIDFromProgID("MCP9X.ModalSrv"), CoCreateInstance of
 *   the local server (OLE starts MODALSRV.EXE);
 *   Counter twice: as a property, then as a method;
 *   Echo of a string and of a number;
 *   Sleep(500), with the time that the call took;
 *   ShowModal("close me"): the line "ShowModal: calling" before the call,
 *   and after it "ShowModal: returned B after N ms", where B is the id of
 *   the pressed button (1 = OK, 2 = Cancel) and N the time of the call.
 *   /nomodal leaves this step out, for runs that nobody watches;
 *   Counter once more;
 *   Value (put, get, a wrong put, putref of a Child object), LastPut, Tag,
 *   Raise (both variants of the EXCEPINFO, and a call without EXCEPINFO).
 *   /nodeferred leaves out the variant with the deferred fill-in on the
 *   local server, for runs under Wine: Wine 11.23 hands the client the
 *   address that the fill-in function has in the server process, where
 *   Windows 95 and 98 SE call the function in the server and return the
 *   filled EXCEPINFO;
 *   Child, Opt (three argument shapes), MakeArray (one and two
 *   dimensions), MakeObjects, the arrays (below), Linger(400) on a Child
 *   object and the time
 *   that the Release of that object took (in-process it must be 300 ms
 *   or more; for the local server the time is only written), Hidden
 *   (restricted function, returns 7), Release (a member with the id of
 *   IUnknown::Release, returns 8),
 *   Exotic (results of types that the other members do not return: kinds
 *   1 to 7 on the local server, 1 to 9 in-process, and kind 10, which
 *   must fail with E_INVALIDARG), ProcessId (differs from the process of this
 *   program), ThreadId, the type information (GetTypeInfoCount,
 *   GetTypeInfo and the line "TypeInfo: F functions, V variables" with
 *   the names and the flags of the functions);
 *   Reject(300), then Counter at once (its HRESULT is only written; it is
 *   no failure whatever it is), then a local sleep of 500 ms, then Counter
 *   again, which must work;
 *   Quit, then Release of the object.
 *
 * The arrays. Each line begins with "Array" and the name of the case.
 * The text of an array is that of describe.h.
 *   Arrays that this program makes with SafeArrayCreate, of VARIANT, with
 *   elements and without: whether SafeArrayCreate gave an array, the
 *   HRESULT of SafeArrayAccessData and whether the pointer to the data is
 *   null, the text of the array here, the text that Describe of the
 *   server returns for it, and the text of what Echo returns. A case with
 *   elements, and a case with none in one dimension or in the first or
 *   the second of two, must give the same text three times; of the two
 *   cases that have 2147483647 for the other count the lines are only
 *   written.
 *   Arrays that the server makes: MakeArray(0, 0), MakeTyped(vt, 3, 10)
 *   for the element types of the table of types of docs/PROTOCOL.md,
 *   MakeMixed(1, 2, 3), MakeNested(5), and MakeGrid(1), (2) and (3). Each
 *   must have the text
 *   that this program expects, and Describe must return the same text for
 *   the array when it is sent back. MakeTyped for the element types 16,
 *   18, 19, 22 and 23 is only written.
 *   /typedlocal: on the local server the lines of MakeTyped for the
 *   element types 9, 10 and 13 are only written, for runs under Wine.
 *   Between two processes Wine 11.23 hands over an array of VT_ERROR with
 *   every element 0, and Describe of an array of objects that is sent
 *   back fails with 0x800703E6; Windows 95 and 98 SE hand over all
 *   three.
 *
 * Then the same steps on the in-process object (ProgID "MCP9X.TestSrv",
 * CLSCTX_INPROC_SERVER), without ShowModal and Reject. Their lines begin
 * with "InProc ". There ProcessId must be that of this program.
 *
 * With /active the program does nothing else than: GetActiveObject of the
 * CLSID of ModalSrv (the server was started with MODALSRV.EXE /active),
 * Counter, Quit, Release.
 *
 * Crash is never called.
 *
 * Times are differences of GetTickCount. A step that fails writes
 * "<step>: failed 0x<HRESULT>"; a step whose result has the wrong type or
 * value writes a line that says so. When CLSIDFromProgID or
 * CoCreateInstance fails, the steps on that object are left out. The last
 * line is "End: every step succeeded" or "End: a step failed".
 *
 * Exit code: 0 when every step succeeded, 1 when a step failed, 2 when
 * the output file cannot be created.
 */
/* The Open Watcom <oaidl.h> gives the unions of VARIANT the names n1, n2
   and n3 when it is compiled as C, but the V_VT, V_I4 and V_BSTR macros of
   <oleauto.h> use these names only when NONAMELESSUNION is defined. */
/* The structures of OLE (FUNCDESC, TYPEATTR, ...) have enumerations
   (FUNCKIND, TYPEKIND, ...) that are 4 bytes wide. Open Watcom gives an
   enumeration the smallest type that holds its values, which changes the
   layout of the structures. */
#pragma enum int
#define NONAMELESSUNION
#include <windows.h>
#include <stdarg.h>
#include <ole2.h>
#include <oleauto.h>
#include <initguid.h>
#include "modalsrv.h"
#include "describe.h"

static HANDLE     s_out = INVALID_HANDLE_VALUE;
static int        s_failed;
static BOOL       s_nodeferred;       /* the switch /nodeferred */
static BOOL       s_typedlocal;       /* the switch /typedlocal */
static const char *s_prefix = "";   /* at the start of every line */

/*
 * Writes one line to the output file and flushes the file, so that a
 * reader sees the line while a later step still runs. wvsprintfA writes
 * at most 1024 characters.
 */
static void line(const char *fmt, ...)
{
    char buf[32 + 1024 + 3];
    va_list ap;
    DWORD written;
    int n;

    lstrcpyA(buf, s_prefix);
    n = lstrlenA(buf);
    va_start(ap, fmt);
    n += wvsprintfA(buf + n, fmt, ap);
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

/* Writes a line about a wrong result and sets s_failed. */
static void wrong(const char *step, const char *what)
{
    line("%s: %s", step, what);
    s_failed = 1;
}

/*
 * Takes the words of the command line: the switches /nomodal,
 * /nodeferred, /typedlocal and /active (also with -) and the name of the
 * output file. A word in quotation marks may have spaces. When there is
 * no name, the file is MODALCLI.TXT in the directory of the EXE.
 */
static BOOL parse_command(const char *cmd, char *path, DWORD size,
                          BOOL *nomodal, BOOL *active)
{
    char word[MAX_PATH];
    DWORD n;
    char stop;

    path[0] = '\0';
    *nomodal = FALSE;
    *active = FALSE;
    for (;;) {
        while (*cmd == ' ' || *cmd == '\t') {
            cmd++;
        }
        if (!*cmd) {
            break;
        }
        stop = ' ';
        if (*cmd == '"') {
            stop = '"';
            cmd++;
        }
        n = 0;
        while (*cmd && *cmd != stop && (stop != ' ' || *cmd != '\t')) {
            if (n < sizeof(word) - 1) {
                word[n++] = *cmd;
            }
            cmd++;
        }
        if (*cmd) {
            cmd++;
        }
        word[n] = '\0';
        if (stop == ' ' && (word[0] == '/' || word[0] == '-') &&
            lstrcmpiA(word + 1, "nomodal") == 0) {
            *nomodal = TRUE;
        } else if (stop == ' ' && (word[0] == '/' || word[0] == '-') &&
                   lstrcmpiA(word + 1, "nodeferred") == 0) {
            s_nodeferred = TRUE;
        } else if (stop == ' ' && (word[0] == '/' || word[0] == '-') &&
                   lstrcmpiA(word + 1, "typedlocal") == 0) {
            s_typedlocal = TRUE;
        } else if (stop == ' ' && (word[0] == '/' || word[0] == '-') &&
                   lstrcmpiA(word + 1, "active") == 0) {
            *active = TRUE;
        } else if (!path[0]) {
            if (n >= size) {
                return FALSE;
            }
            lstrcpyA(path, word);
        }
    }
    if (path[0]) {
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
 * Calls the member name of the object. args are the n arguments in the
 * order of the call (DISPPARAMS gets them in reverse order). A write of a
 * property (DISPATCH_PROPERTYPUT or DISPATCH_PROPERTYPUTREF) has the named
 * argument DISPID_PROPERTYPUT, unless unnamed is TRUE. The caller clears
 * *result. excep may be NULL.
 */
static HRESULT invoke(IDispatch *disp, OLECHAR *name, WORD flags,
                      VARIANT *args, UINT n, BOOL unnamed, VARIANT *result,
                      EXCEPINFO *excep)
{
    VARIANT rev[4];
    DISPPARAMS params;
    DISPID id;
    DISPID put = DISPID_PROPERTYPUT;
    UINT arg_err = 0;
    UINT i;
    HRESULT hr;

    VariantInit(result);
    hr = disp->lpVtbl->GetIDsOfNames(disp, &IID_NULL, &name, 1,
                                     LOCALE_USER_DEFAULT, &id);
    if (FAILED(hr)) {
        return hr;
    }
    for (i = 0; i < n; i++) {
        rev[i] = args[n - 1 - i];
    }
    params.rgvarg = n ? rev : NULL;
    params.cArgs = n;
    params.rgdispidNamedArgs = NULL;
    params.cNamedArgs = 0;
    if ((flags & (DISPATCH_PROPERTYPUT | DISPATCH_PROPERTYPUTREF)) &&
        !unnamed) {
        params.rgdispidNamedArgs = &put;
        params.cNamedArgs = 1;
    }
    return disp->lpVtbl->Invoke(disp, id, &IID_NULL, LOCALE_USER_DEFAULT,
                                flags, &params, result, excep, &arg_err);
}

/*
 * Calls the member name of the object with no argument (arg == NULL) or
 * with one argument. The caller clears *result.
 */
static HRESULT call(IDispatch *disp, OLECHAR *name, WORD flags, VARIANT *arg,
                    VARIANT *result)
{
    return invoke(disp, name, flags, arg, arg ? 1 : 0, FALSE, result, NULL);
}

static void set_i4(VARIANT *v, long n)
{
    VariantInit(v);
    V_VT(v) = VT_I4;
    V_I4(v) = n;
}

static void set_missing(VARIANT *v)
{
    VariantInit(v);
    V_VT(v) = VT_ERROR;
    V_ERROR(v) = DISP_E_PARAMNOTFOUND;
}

/*
 * Calls a member whose result must be a VT_I4. On success returns TRUE and
 * the number in *out; otherwise writes the line of the failure.
 */
static BOOL get_long(IDispatch *disp, OLECHAR *name, WORD flags,
                     VARIANT *args, UINT n, const char *step, long *out)
{
    VARIANT result;
    HRESULT hr;
    BOOL ok = FALSE;

    hr = invoke(disp, name, flags, args, n, FALSE, &result, NULL);
    if (FAILED(hr)) {
        failed(step, hr);
    } else if (V_VT(&result) != VT_I4) {
        line("%s: returned type %u, not VT_I4", step, (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        *out = V_I4(&result);
        ok = TRUE;
    }
    VariantClear(&result);
    return ok;
}

/* Writes the line of a step that returned the wrong number. */
static void expect_long(const char *step, long got, long want)
{
    if (got != want) {
        line("%s: returned %ld, expected %ld", step, got, want);
        s_failed = 1;
    }
}

/* Returns TRUE when the BSTR has exactly the characters of the string. */
static BOOL bstr_is(BSTR b, const char *s)
{
    char text[256];

    if (!b || !WideCharToMultiByte(CP_ACP, 0, b, -1, text, sizeof(text),
                                   NULL, NULL)) {
        return FALSE;
    }
    return lstrcmpA(text, s) == 0;
}

/* Returns the text of a BSTR as an ANSI string in a buffer of the caller. */
static const char *bstr_text(BSTR b, char *text, int size)
{
    text[0] = '\0';
    if (b) {
        WideCharToMultiByte(CP_ACP, 0, b, -1, text, size, NULL, NULL);
    }
    return text;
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

    set_i4(&arg, 12345);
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

    set_i4(&arg, 500);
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

/*
 * Calls Child and gives the object in *out (one reference, which the
 * caller releases). Returns FALSE after it has written the failure.
 */
static BOOL get_child(IDispatch *disp, const char *step, IDispatch **out)
{
    VARIANT result;
    HRESULT hr;

    *out = NULL;
    hr = call(disp, L"Child", DISPATCH_METHOD, NULL, &result);
    if (FAILED(hr)) {
        failed(step, hr);
    } else if (V_VT(&result) != VT_DISPATCH || !V_DISPATCH(&result)) {
        line("%s: returned type %u, not VT_DISPATCH", step,
             (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        *out = V_DISPATCH(&result);
        (*out)->lpVtbl->AddRef(*out);
    }
    VariantClear(&result);
    return *out != NULL;
}

/* Calls Counter of an object that a step got and writes the check. */
static void check_counter_is(IDispatch *obj, const char *step, long want)
{
    long n;

    if (get_long(obj, L"Counter", DISPATCH_METHOD, NULL, 0, step, &n)) {
        expect_long(step, n, want);
    }
}

/*
 * Value: LastPut is 0 at first; a put of a number; a put without the
 * named argument and a putref of a number, which both must fail; a putref
 * of a Child object, after which Value returns an object that is the
 * Child (its Counter is 1) and LastPut is 2.
 */
static void step_value(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    IDispatch *child;
    long n;
    HRESULT hr;

    if (get_long(disp, L"LastPut", DISPATCH_PROPERTYGET, NULL, 0, "LastPut",
                 &n)) {
        line("LastPut: %ld", n);
        expect_long("LastPut", n, 0);
    }

    set_i4(&arg, 42);
    hr = invoke(disp, L"Value", DISPATCH_PROPERTYPUT, &arg, 1, FALSE,
                &result, NULL);
    VariantClear(&result);
    if (FAILED(hr)) {
        failed("Value put", hr);
    } else if (get_long(disp, L"Value", DISPATCH_PROPERTYGET, NULL, 0,
                        "Value get", &n)) {
        line("Value put/get: %ld", n);
        expect_long("Value get", n, 42);
    }
    if (get_long(disp, L"LastPut", DISPATCH_PROPERTYGET, NULL, 0, "LastPut",
                 &n)) {
        line("LastPut after put: %ld", n);
        expect_long("LastPut after put", n, 1);
    }

    hr = invoke(disp, L"Value", DISPATCH_PROPERTYPUT, &arg, 1, TRUE, &result,
                NULL);
    VariantClear(&result);
    line("Value put without the named argument: 0x%08lX", (unsigned long)hr);
    if (hr != DISP_E_PARAMNOTFOUND) {
        wrong("Value put without the named argument",
              "expected 0x80020004 (DISP_E_PARAMNOTFOUND)");
    }
    hr = invoke(disp, L"Value", DISPATCH_PROPERTYPUTREF, &arg, 1, FALSE,
                &result, NULL);
    VariantClear(&result);
    line("Value putref of a number: 0x%08lX", (unsigned long)hr);
    if (hr != DISP_E_TYPEMISMATCH) {
        wrong("Value putref of a number",
              "expected 0x80020005 (DISP_E_TYPEMISMATCH)");
    }

    if (!get_child(disp, "Value putref", &child)) {
        return;
    }
    VariantInit(&arg);
    V_VT(&arg) = VT_DISPATCH;
    V_DISPATCH(&arg) = child;
    hr = invoke(disp, L"Value", DISPATCH_PROPERTYPUTREF, &arg, 1, FALSE,
                &result, NULL);
    VariantClear(&result);
    if (FAILED(hr)) {
        failed("Value putref", hr);
    } else {
        hr = call(disp, L"Value", DISPATCH_PROPERTYGET, NULL, &result);
        if (FAILED(hr)) {
            failed("Value get after putref", hr);
        } else if (V_VT(&result) != VT_DISPATCH || !V_DISPATCH(&result)) {
            line("Value get after putref: returned type %u, not VT_DISPATCH",
                 (UINT)V_VT(&result));
            s_failed = 1;
        } else {
            check_counter_is(V_DISPATCH(&result), "Value putref: Counter of the object", 1);
            line("Value putref: the object that was stored");
        }
        VariantClear(&result);
    }
    if (get_long(disp, L"LastPut", DISPATCH_PROPERTYGET, NULL, 0, "LastPut",
                 &n)) {
        line("LastPut after putref: %ld", n);
        expect_long("LastPut after putref", n, 2);
    }
    child->lpVtbl->Release(child);
}

/* Tag: a put of a string and a get of it. */
static void step_tag(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    HRESULT hr;

    VariantInit(&arg);
    V_VT(&arg) = VT_BSTR;
    V_BSTR(&arg) = SysAllocString(L"tag text");
    if (!V_BSTR(&arg)) {
        failed("Tag put", E_OUTOFMEMORY);
        return;
    }
    hr = invoke(disp, L"Tag", DISPATCH_PROPERTYPUT, &arg, 1, FALSE, &result,
                NULL);
    VariantClear(&result);
    VariantClear(&arg);
    if (FAILED(hr)) {
        failed("Tag put", hr);
        return;
    }
    hr = call(disp, L"Tag", DISPATCH_PROPERTYGET, NULL, &result);
    if (FAILED(hr)) {
        failed("Tag get", hr);
    } else if (V_VT(&result) != VT_BSTR || !bstr_is(V_BSTR(&result),
                                                    "tag text")) {
        line("Tag get: returned type %u, not the string that was put",
             (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        line("Tag put/get: \"tag text\"");
    }
    VariantClear(&result);
}

/*
 * Raise(code, text, [deferred]). Checks every field of the EXCEPINFO. The
 * function pfnDeferredFillIn is called here when it is set. A call to a
 * local server (local is TRUE) must not give the function: OLE calls it in
 * the server, so the caller gets the finished EXCEPINFO.
 */
static void step_raise(IDispatch *disp, BOOL deferred, BOOL local)
{
    const char *step = deferred ? "Raise deferred" : "Raise";
    VARIANT args[3];
    VARIANT result;
    EXCEPINFO ex;
    char source[64];
    char desc[64];
    char help[64];
    BOOL called = FALSE;
    HRESULT hr;

    set_i4(&args[0], deferred ? 77 : 1234);
    VariantInit(&args[1]);
    V_VT(&args[1]) = VT_BSTR;
    V_BSTR(&args[1]) = SysAllocString(deferred ? L"later" : L"boom");
    if (!V_BSTR(&args[1])) {
        failed(step, E_OUTOFMEMORY);
        return;
    }
    VariantInit(&args[2]);
    V_VT(&args[2]) = VT_BOOL;
    V_BOOL(&args[2]) = VARIANT_TRUE;

    ZeroMemory(&ex, sizeof(ex));
    hr = invoke(disp, L"Raise", DISPATCH_METHOD, args, deferred ? 3 : 2,
                FALSE, &result, &ex);
    VariantClear(&result);
    VariantClear(&args[1]);
    if (hr != DISP_E_EXCEPTION) {
        failed(step, hr);
        return;
    }
    if (ex.pfnDeferredFillIn && local) {
        /* OLE calls the function in the server and gives the caller a
           finished EXCEPINFO. A function pointer that arrives from another
           process is an address in that process, which must not be
           called. */
        wrong(step, "pfnDeferredFillIn is set on a call across processes");
        ex.pfnDeferredFillIn = NULL;
    } else if (ex.pfnDeferredFillIn) {
        if (!deferred) {
            wrong(step, "pfnDeferredFillIn is set");
        } else if (ex.bstrSource || ex.bstrDescription || ex.bstrHelpFile) {
            wrong(step, "strings given before pfnDeferredFillIn was called");
        }
        hr = ex.pfnDeferredFillIn(&ex);
        called = TRUE;
        if (FAILED(hr)) {
            failed("Raise pfnDeferredFillIn", hr);
        }
    }
    line("%s: scode 0x%08lX wCode %u source \"%s\" description \"%s\" "
         "help \"%s\" %lu, fill-in function %s", step,
         (unsigned long)ex.scode, (UINT)ex.wCode,
         bstr_text(ex.bstrSource, source, sizeof(source)),
         bstr_text(ex.bstrDescription, desc, sizeof(desc)),
         bstr_text(ex.bstrHelpFile, help, sizeof(help)),
         (unsigned long)ex.dwHelpContext,
         called ? "called by the client" : "not set");
    if (ex.wCode != 0 || ex.scode != (deferred ? 77 : 1234) ||
        !bstr_is(ex.bstrSource, "MCP9X.TestObj") ||
        !bstr_is(ex.bstrDescription, deferred ? "later" : "boom") ||
        !bstr_is(ex.bstrHelpFile, "mcp9x.hlp") || ex.dwHelpContext != 42) {
        wrong(step, "a field of the EXCEPINFO has the wrong value");
    }
    SysFreeString(ex.bstrSource);
    SysFreeString(ex.bstrDescription);
    SysFreeString(ex.bstrHelpFile);
}

/* Raise with a null pointer for the EXCEPINFO must still give the error. */
static void step_raise_no_excep(IDispatch *disp)
{
    VARIANT args[2];
    VARIANT result;
    HRESULT hr;

    set_i4(&args[0], 5);
    VariantInit(&args[1]);
    V_VT(&args[1]) = VT_BSTR;
    V_BSTR(&args[1]) = SysAllocString(L"none");
    if (!V_BSTR(&args[1])) {
        failed("Raise without EXCEPINFO", E_OUTOFMEMORY);
        return;
    }
    hr = invoke(disp, L"Raise", DISPATCH_METHOD, args, 2, FALSE, &result,
                NULL);
    VariantClear(&result);
    VariantClear(&args[1]);
    line("Raise without EXCEPINFO: 0x%08lX", (unsigned long)hr);
    if (hr != DISP_E_EXCEPTION) {
        wrong("Raise without EXCEPINFO",
              "expected 0x80020009 (DISP_E_EXCEPTION)");
    }
}

/* Child: a new object whose Counter starts at 1. */
static void step_child(IDispatch *disp)
{
    IDispatch *child;

    if (get_child(disp, "Child", &child)) {
        check_counter_is(child, "Child: Counter 1", 1);
        check_counter_is(child, "Child: Counter 2", 2);
        line("Child: Counter 1, 2");
        child->lpVtbl->Release(child);
    }
}

/* Opt in its argument shapes: (a), (a, omitted b), (omitted a, b). */
static void step_opt(IDispatch *disp)
{
    VARIANT args[2];
    char step[32];
    long n;
    int k;

    for (k = 0; k < 3; k++) {
        if (k == 2) {
            set_missing(&args[0]);
        } else {
            set_i4(&args[0], 5);
        }
        if (k == 1) {
            set_missing(&args[1]);
        } else {
            set_i4(&args[1], 7);
        }
        wsprintfA(step, "Opt shape %d", k + 1);
        if (get_long(disp, L"Opt", DISPATCH_METHOD, args, k == 0 ? 1 : 2,
                     step, &n)) {
            line("Opt(%s): mask %ld",
                 k == 0 ? "5" : (k == 1 ? "5, omitted" : "omitted, 7"), n);
            expect_long(step, n, k == 2 ? 1 : 2);
        }
    }
}

/*
 * Checks the bounds of dimension dim of an array. Returns FALSE after it
 * has written the line of the failure.
 */
static BOOL check_bounds(SAFEARRAY *psa, UINT dim, long lo, long hi,
                         const char *step)
{
    long l;
    long u;

    if (FAILED(SafeArrayGetLBound(psa, dim, &l)) ||
        FAILED(SafeArrayGetUBound(psa, dim, &u))) {
        wrong(step, "cannot read the bounds");
        return FALSE;
    }
    if (l != lo || u != hi) {
        line("%s: bounds of dimension %u are %ld..%ld, expected %ld..%ld",
             step, dim, l, u, lo, hi);
        s_failed = 1;
        return FALSE;
    }
    return TRUE;
}

/* Reads the element of a VARIANT array as a VT_I4 number. */
static BOOL element_long(SAFEARRAY *psa, long *idx, long *out,
                         const char *step)
{
    VARIANT v;
    HRESULT hr;
    BOOL ok = FALSE;

    VariantInit(&v);
    hr = SafeArrayGetElement(psa, idx, &v);
    if (FAILED(hr)) {
        failed(step, hr);
    } else if (V_VT(&v) != VT_I4) {
        line("%s: element type %u, not VT_I4", step, (UINT)V_VT(&v));
        s_failed = 1;
    } else {
        *out = V_I4(&v);
        ok = TRUE;
    }
    VariantClear(&v);
    return ok;
}

/* Calls MakeArray(rows, cols); on success *out is the array. */
static HRESULT make_array(IDispatch *disp, long rows, long cols,
                          VARIANT *result)
{
    VARIANT args[2];

    set_i4(&args[0], rows);
    set_i4(&args[1], cols);
    return invoke(disp, L"MakeArray", DISPATCH_METHOD, args, 2, FALSE,
                  result, NULL);
}

/* MakeArray with one and two dimensions, and with sizes it must reject. */
static void step_make_array(IDispatch *disp)
{
    VARIANT result;
    SAFEARRAY *psa;
    long idx[2];
    long n[3];
    HRESULT hr;

    hr = make_array(disp, 3, 0, &result);
    if (FAILED(hr)) {
        failed("MakeArray(3, 0)", hr);
    } else if (V_VT(&result) != (VT_ARRAY | VT_VARIANT) ||
               !V_ARRAY(&result) || SafeArrayGetDim(V_ARRAY(&result)) != 1) {
        line("MakeArray(3, 0): returned type %u, not a one-dimensional "
             "VT_ARRAY | VT_VARIANT", (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        psa = V_ARRAY(&result);
        if (check_bounds(psa, 1, 0, 2, "MakeArray(3, 0)")) {
            idx[0] = 0;
            element_long(psa, idx, &n[0], "MakeArray(3, 0)");
            idx[0] = 1;
            element_long(psa, idx, &n[1], "MakeArray(3, 0)");
            idx[0] = 2;
            if (element_long(psa, idx, &n[2], "MakeArray(3, 0)")) {
                line("MakeArray(3, 0): 1 dimension, bounds 0..2, "
                     "elements %ld %ld %ld", n[0], n[1], n[2]);
                if (n[0] != 0 || n[1] != 1 || n[2] != 2) {
                    wrong("MakeArray(3, 0)", "an element has the wrong value");
                }
            }
        }
    }
    VariantClear(&result);

    hr = make_array(disp, 2, 3, &result);
    if (FAILED(hr)) {
        failed("MakeArray(2, 3)", hr);
    } else if (V_VT(&result) != (VT_ARRAY | VT_VARIANT) ||
               !V_ARRAY(&result) || SafeArrayGetDim(V_ARRAY(&result)) != 2) {
        line("MakeArray(2, 3): returned type %u, not a two-dimensional "
             "VT_ARRAY | VT_VARIANT", (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        psa = V_ARRAY(&result);
        if (check_bounds(psa, 1, 1, 2, "MakeArray(2, 3)") &&
            check_bounds(psa, 2, 1, 3, "MakeArray(2, 3)")) {
            idx[0] = 1;
            idx[1] = 1;
            element_long(psa, idx, &n[0], "MakeArray(2, 3)");
            idx[0] = 2;
            idx[1] = 1;
            element_long(psa, idx, &n[1], "MakeArray(2, 3)");
            idx[0] = 2;
            idx[1] = 3;
            if (element_long(psa, idx, &n[2], "MakeArray(2, 3)")) {
                line("MakeArray(2, 3): 2 dimensions, bounds 1..2 and 1..3, "
                     "elements (1,1)=%ld (2,1)=%ld (2,3)=%ld",
                     n[0], n[1], n[2]);
                if (n[0] != 101 || n[1] != 201 || n[2] != 203) {
                    wrong("MakeArray(2, 3)", "an element has the wrong value");
                }
            }
        }
    }
    VariantClear(&result);

    hr = make_array(disp, -1, 0, &result);
    VariantClear(&result);
    line("MakeArray(-1, 0): 0x%08lX", (unsigned long)hr);
    if (hr != E_INVALIDARG) {
        wrong("MakeArray(-1, 0)", "expected 0x80070057 (E_INVALIDARG)");
    }
    hr = make_array(disp, 101, 100, &result);
    VariantClear(&result);
    line("MakeArray(101, 100): 0x%08lX", (unsigned long)hr);
    if (hr != E_INVALIDARG) {
        wrong("MakeArray(101, 100)", "expected 0x80070057 (E_INVALIDARG)");
    }
}

/* MakeObjects(3): three objects, each answers Counter with 1. */
static void step_make_objects(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    VARIANT v;
    SAFEARRAY *psa;
    long i;
    long n;
    int good = 0;
    HRESULT hr;

    set_i4(&arg, 3);
    hr = invoke(disp, L"MakeObjects", DISPATCH_METHOD, &arg, 1, FALSE,
                &result, NULL);
    if (FAILED(hr)) {
        failed("MakeObjects(3)", hr);
    } else if (V_VT(&result) != (VT_ARRAY | VT_VARIANT) ||
               !V_ARRAY(&result) || SafeArrayGetDim(V_ARRAY(&result)) != 1) {
        line("MakeObjects(3): returned type %u, not a one-dimensional "
             "VT_ARRAY | VT_VARIANT", (UINT)V_VT(&result));
        s_failed = 1;
    } else {
        psa = V_ARRAY(&result);
        if (check_bounds(psa, 1, 0, 2, "MakeObjects(3)")) {
            for (i = 0; i < 3; i++) {
                VariantInit(&v);
                hr = SafeArrayGetElement(psa, &i, &v);
                if (FAILED(hr)) {
                    failed("MakeObjects(3) element", hr);
                } else if (V_VT(&v) != VT_DISPATCH || !V_DISPATCH(&v)) {
                    line("MakeObjects(3): element %ld has type %u, not "
                         "VT_DISPATCH", i, (UINT)V_VT(&v));
                    s_failed = 1;
                } else if (get_long(V_DISPATCH(&v), L"Counter",
                                    DISPATCH_METHOD, NULL, 0,
                                    "MakeObjects(3) Counter", &n)) {
                    expect_long("MakeObjects(3) Counter", n, 1);
                    good += (n == 1);
                }
                VariantClear(&v);
            }
            line("MakeObjects(3): %d objects, Counter 1 on each", good);
        }
    }
    VariantClear(&result);
}

#define ARRAY_TEXT  800     /* line() writes at most 1024 characters */

/* The text of a value (describe.h) as ANSI, cut to ARRAY_TEXT characters. */
static void value_text(const VARIANT *v, char *out)
{
    static DescText s_text;     /* too large for the stack */
    UINT i;
    UINT n;

    s_text.len = 0;
    s_text.cut = FALSE;
    s_text.text[0] = 0;
    desc_value(&s_text, v, 0);
    n = s_text.len < ARRAY_TEXT ? s_text.len : ARRAY_TEXT;
    for (i = 0; i < n; i++) {
        out[i] = s_text.text[i] < 128 ? (char)s_text.text[i] : '?';
    }
    out[n] = '\0';
}

/*
 * Calls Describe of the server with the value and writes the line
 * "<step>: the server has <text>". Returns FALSE when the call failed or
 * the text is not the one given.
 */
static BOOL server_has(IDispatch *disp, const char *step, VARIANT *value,
                       const char *text)
{
    static char s_remote[ARRAY_TEXT + 1];
    VARIANT result;
    HRESULT hr;
    BOOL same = FALSE;

    hr = call(disp, L"Describe", DISPATCH_METHOD, value, &result);
    if (FAILED(hr)) {
        line("%s: Describe failed 0x%08lX", step, (unsigned long)hr);
    } else if (V_VT(&result) != VT_BSTR) {
        line("%s: Describe returned the type %u", step, (UINT)V_VT(&result));
    } else {
        bstr_text(V_BSTR(&result), s_remote, sizeof(s_remote));
        line("%s: the server has %s", step, s_remote);
        same = lstrcmpA(s_remote, text) == 0;
    }
    VariantClear(&result);
    return same;
}

/* An array that this program makes: the bounds of its one or two
   dimensions, and the text that it must have, or NULL for a case whose
   lines are only written. */
typedef struct ArrayCase {
    const char *name;
    UINT        dims;
    long        lower0;
    ULONG       count0;
    long        lower1;
    ULONG       count1;
    const char *expect;
} ArrayCase;

static const ArrayCase s_array_cases[] = {
    { "3 from -3", 1, -3, 3, 0, 0,
      "A1[-3:3](I4:-300,I4:-200,I4:-100)" },
    { "2 x 3 from 5 and -1", 2, 5, 2, -1, 3,
      "A2[5:2][-1:3](I4:499,I4:500,I4:501,I4:599,I4:600,I4:601)" },
    { "3 x 1 from 0 and 0", 2, 0, 3, 0, 1,
      "A2[0:3][0:1](I4:0,I4:100,I4:200)" },
    { "none", 1, 0, 0, 0, 0, "A1[0:0]()" },
    { "none from 7", 1, 7, 0, 0, 0, "A1[7:0]()" },
    { "0 x 3", 2, 0, 0, 0, 3, "A2[0:0][0:3]()" },
    { "3 x 0", 2, 0, 3, 0, 0, "A2[0:3][0:0]()" },
    { "0 x 0 from 4 and 5", 2, 4, 0, 5, 0, "A2[4:0][5:0]()" },
    { "0 x 65536", 2, 0, 0, 0, 65536UL, NULL },
    { "65536 x 0", 2, 0, 65536UL, 0, 0, NULL },
    { "0 x 16777216", 2, 0, 0, 0, 16777216UL, NULL },
    { "16777216 x 0", 2, 0, 16777216UL, 0, 0, NULL },
    { "0 x 134217727", 2, 0, 0, 0, 134217727UL, NULL },
    { "134217727 x 0", 2, 0, 134217727UL, 0, 0, NULL },
    { "0 x 134217728", 2, 0, 0, 0, 134217728UL, NULL },
    { "134217728 x 0", 2, 0, 134217728UL, 0, 0, NULL },
    { "0 x 268435455", 2, 0, 0, 0, 268435455UL, NULL },
    { "268435455 x 0", 2, 0, 268435455UL, 0, 0, NULL },
    { "0 x 268435456", 2, 0, 0, 0, 268435456UL, NULL },
    { "268435456 x 0", 2, 0, 268435456UL, 0, 0, NULL },
    { "0 x 2147483647", 2, 0, 0, 0, 2147483647UL, NULL },
    { "2147483647 x 0", 2, 0, 2147483647UL, 0, 0, NULL },
    { "0 x 4294967295", 2, 0, 0, 0, 4294967295UL, NULL },
    { "2147483647 from 1, none", 1, 2147483647L, 0, 0, 0, NULL }
};

/* One array of s_array_cases: see the comment at the top of the file. */
static void array_case(IDispatch *disp, const ArrayCase *c)
{
    static char s_local[ARRAY_TEXT + 1];
    static char s_back[ARRAY_TEXT + 1];
    char step[80];
    SAFEARRAYBOUND bound[2];
    SAFEARRAY *psa;
    VARIANT arg;
    VARIANT v;
    VARIANT result;
    void *data = NULL;
    long idx[2];
    ULONG i;
    ULONG j;
    ULONG columns = c->dims == 2 ? c->count1 : 1;
    HRESULT hr = S_OK;
    BOOL same = TRUE;

    wsprintfA(step, "Array %s", c->name);
    bound[0].lLbound = c->lower0;
    bound[0].cElements = c->count0;
    bound[1].lLbound = c->lower1;
    bound[1].cElements = c->count1;
    psa = SafeArrayCreate(VT_VARIANT, c->dims, bound);
    if (!psa) {
        line("%s: SafeArrayCreate gave no array", step);
        if (c->expect) {
            s_failed = 1;
        }
        return;
    }
    VariantInit(&v);
    V_VT(&v) = VT_I4;
    /* An array without elements has the count 0 in a dimension, and no
       pass of the inner loop. */
    for (i = 0; i < c->count0 && columns != 0 && SUCCEEDED(hr); i++) {
        for (j = 0; j < columns && SUCCEEDED(hr); j++) {
            idx[0] = c->lower0 + (long)i;
            idx[1] = c->dims == 2 ? c->lower1 + (long)j : 0;
            V_I4(&v) = idx[0] * 100 + idx[1];
            hr = SafeArrayPutElement(psa, idx, &v);
        }
    }
    if (FAILED(hr)) {
        failed(step, hr);
        SafeArrayDestroy(psa);
        return;
    }
    hr = SafeArrayAccessData(psa, &data);
    line("%s: SafeArrayAccessData 0x%08lX, the pointer to the data is %s",
         step, (unsigned long)hr, data ? "not null" : "null");
    if (SUCCEEDED(hr)) {
        SafeArrayUnaccessData(psa);
    }
    VariantInit(&arg);
    V_VT(&arg) = VT_ARRAY | VT_VARIANT;
    V_ARRAY(&arg) = psa;
    value_text(&arg, s_local);
    line("%s: the client has %s", step, s_local);
    if (!server_has(disp, step, &arg, s_local)) {
        same = FALSE;
    }
    hr = call(disp, L"Echo", DISPATCH_METHOD, &arg, &result);
    if (FAILED(hr)) {
        line("%s: Echo failed 0x%08lX", step, (unsigned long)hr);
        same = FALSE;
    } else {
        value_text(&result, s_back);
        line("%s: Echo returns %s", step, s_back);
        if (lstrcmpA(s_back, s_local) != 0) {
            same = FALSE;
        }
    }
    VariantClear(&result);
    hr = VariantClear(&arg);
    if (FAILED(hr)) {
        line("%s: VariantClear of the array failed 0x%08lX", step,
             (unsigned long)hr);
        same = FALSE;
    }
    if (c->expect && (!same || lstrcmpA(s_local, c->expect) != 0)) {
        wrong(step, "the three texts are not the one expected");
    }
}

/*
 * An array that the server makes: calls the member with the n arguments
 * and writes the text of the result, then the text that Describe returns
 * for the result. expect is the text that both must be, or NULL for a
 * case whose lines are only written.
 */
static void made_case(IDispatch *disp, const char *step, OLECHAR *member,
                      VARIANT *args, UINT n, const char *expect)
{
    static char s_local[ARRAY_TEXT + 1];
    VARIANT result;
    HRESULT hr;

    hr = invoke(disp, member, DISPATCH_METHOD, args, n, FALSE, &result, NULL);
    if (FAILED(hr)) {
        line("%s: failed 0x%08lX", step, (unsigned long)hr);
        if (expect) {
            s_failed = 1;
        }
        return;
    }
    value_text(&result, s_local);
    line("%s: %s", step, s_local);
    if (expect && lstrcmpA(s_local, expect) != 0) {
        wrong(step, "the array is not the one expected");
    }
    if (!server_has(disp, step, &result, s_local) && expect) {
        wrong(step, "the server does not get the array back as it was");
    }
    VariantClear(&result);
}

/* MakeTyped(vt, 3, 10) for the element types and the texts expected. */
typedef struct TypedCase {
    long        vt;
    const char *expect;
} TypedCase;

static const TypedCase s_typed_cases[] = {
    { VT_I2, "A1/2[10:3](I2:0,I2:1,I2:2)" },
    { VT_I4, "A1/3[10:3](I4:0,I4:1,I4:2)" },
    { VT_R4, "A1/4[10:3](R4:3F000000,R4:3F000001,R4:3F000002)" },
    { VT_R8, "A1/5[10:3](R8:3FE0000000000000,R8:3FE0000000000001,"
             "R8:3FE0000000000002)" },
    { VT_CY, "A1/6[10:3](CY:0000000000001388,CY:0000000000003A98,"
             "CY:00000000000061A8)" },
    { VT_DATE, "A1/7[10:3](D:3FD0000000000000,D:3FD0000000000001,"
               "D:3FD0000000000002)" },
    { VT_BSTR, "A1/8[10:3](S:s0,S:s1,S:s2)" },
    { VT_DISPATCH, "A1/9[10:3](O,O,O)" },
    { VT_ERROR, "A1/10[10:3](X:80040000,X:80040001,X:80040002)" },
    { VT_BOOL, "A1/11[10:3](B:0,B:1,B:0)" },
    { VT_VARIANT, "A1[10:3](I4:0,I4:1,I4:2)" },
    { VT_UNKNOWN, "A1/13[10:3](K,K,K)" },
    { VT_UI1, "A1/17[10:3](U1:0,U1:1,U1:2)" },
    { VT_I1, NULL },
    { VT_UI2, NULL },
    { VT_UI4, NULL },
    { VT_INT, NULL },
    { VT_UINT, NULL }
};

/* The arrays: see the comment at the top of the file. */
static void step_arrays(IDispatch *disp, BOOL local)
{
    VARIANT args[3];
    char step[80];
    const char *expect;
    UINT i;

    for (i = 0; i < sizeof(s_array_cases) / sizeof(s_array_cases[0]); i++) {
        array_case(disp, &s_array_cases[i]);
    }

    set_i4(&args[0], 0);
    set_i4(&args[1], 0);
    made_case(disp, "Array MakeArray(0, 0)", L"MakeArray", args, 2,
              "A1[0:0]()");
    for (i = 0; i < sizeof(s_typed_cases) / sizeof(s_typed_cases[0]); i++) {
        wsprintfA(step, "Array MakeTyped(%ld, 3, 10)", s_typed_cases[i].vt);
        set_i4(&args[0], s_typed_cases[i].vt);
        set_i4(&args[1], 3);
        set_i4(&args[2], 10);
        expect = s_typed_cases[i].expect;
        if (local && s_typedlocal &&
            (s_typed_cases[i].vt == VT_DISPATCH || s_typed_cases[i].vt == VT_ERROR ||
             s_typed_cases[i].vt == VT_UNKNOWN)) {
            expect = NULL;
        }
        made_case(disp, step, L"MakeTyped", args, 3, expect);
    }
    set_i4(&args[0], VT_BSTR);
    set_i4(&args[1], 0);
    made_case(disp, "Array MakeTyped(8, 0)", L"MakeTyped", args, 2,
              "A1/8[0:0]()");
    set_i4(&args[0], 1);
    set_i4(&args[1], 2);
    set_i4(&args[2], 3);
    made_case(disp, "Array MakeMixed(1, 2, 3)", L"MakeMixed", args, 3,
              "A1[0:4](O,S:xxx,S:xxx,O)");
    set_i4(&args[0], 5);
    made_case(disp, "Array MakeNested(5)", L"MakeNested", args, 1,
              "A1[0:1](A1[0:1](A1[0:1](A1[0:1](A1[0:1](I4:7)))))");
    set_i4(&args[0], 1);
    made_case(disp, "Array MakeGrid(1)", L"MakeGrid", args, 1,
              "A1[10:2](I4:100000,I4:110000)");
    set_i4(&args[0], 2);
    made_case(disp, "Array MakeGrid(2)", L"MakeGrid", args, 1,
              "A2[10:2][20:3](I4:102000,I4:102100,I4:102200,"
              "I4:112000,I4:112100,I4:112200)");
    set_i4(&args[0], 3);
    made_case(disp, "Array MakeGrid(3)", L"MakeGrid", args, 1,
              "A3[10:2][20:3][30:4](...)");
}

/*
 * Linger(400) on a Child object: the Release of that object returns after
 * the object has slept. For the local server the time is only written:
 * whether the Release of a proxy waits for the server is a property of
 * the OLE of the system.
 */
static void step_linger(IDispatch *disp, BOOL local)
{
    IDispatch *child;
    VARIANT arg, result;
    HRESULT hr;
    DWORD start, took;

    if (!get_child(disp, "Linger", &child)) {
        return;
    }
    set_i4(&arg, 400);
    hr = call(child, L"Linger", DISPATCH_METHOD, &arg, &result);
    VariantClear(&result);
    start = GetTickCount();
    child->lpVtbl->Release(child);
    took = GetTickCount() - start;
    if (FAILED(hr)) {
        line("Linger(400): 0x%08lX", (unsigned long)hr);
        s_failed = 1;
    } else if (local || took >= 300) {
        line("Linger(400): the Release took %lu ms", (unsigned long)took);
    } else {
        line("Linger(400): the Release took %lu ms, expected 300 or more",
             (unsigned long)took);
        s_failed = 1;
    }
}

/*
 * Hidden(): a restricted function that returns the VT_I4 7. Release(): a
 * member of the object with the id 0x60000002 that returns the VT_I4 8;
 * this program calls Invoke itself, so it gets the 8.
 */
static void step_hidden(IDispatch *disp)
{
    long n;

    if (get_long(disp, L"Hidden", DISPATCH_METHOD, NULL, 0, "Hidden", &n)) {
        if (n == 7) {
            line("Hidden: 7");
        } else {
            line("Hidden: returned %ld, expected 7", n);
            s_failed = 1;
        }
    }
    if (get_long(disp, L"Release", DISPATCH_METHOD, NULL, 0, "Release", &n)) {
        if (n == 8) {
            line("Release(): 8");
        } else {
            line("Release(): returned %ld, expected 8", n);
            s_failed = 1;
        }
    }
}

/* Calls Exotic(kind). The caller clears *result. */
static HRESULT call_exotic(IDispatch *disp, long kind, VARIANT *result)
{
    VARIANT arg;

    set_i4(&arg, kind);
    return call(disp, L"Exotic", DISPATCH_METHOD, &arg, result);
}

/*
 * Writes the number of an Exotic result of the kinds 1 to 3 as text,
 * signed or unsigned according to its type. A result of a type other
 * than the integer types of the switch is converted to a string.
 */
static void exotic_number(const VARIANT *v, char *text, int size)
{
    VARIANT str;

    switch (V_VT(v)) {
    case VT_UI1:
        wsprintfA(text, "%lu", (unsigned long)V_UI1(v));
        return;
    case VT_UI2:
        wsprintfA(text, "%lu", (unsigned long)V_UI2(v));
        return;
    case VT_UI4:
        wsprintfA(text, "%lu", (unsigned long)V_UI4(v));
        return;
    case VT_I1:
        wsprintfA(text, "%ld", (long)(signed char)V_I1(v));
        return;
    case VT_I2:
        wsprintfA(text, "%ld", (long)V_I2(v));
        return;
    case VT_I4:
        wsprintfA(text, "%ld", (long)V_I4(v));
        return;
    default:
        break;
    }
    VariantInit(&str);
    if (SUCCEEDED(VariantChangeType(&str, (VARIANT *)v, 0, VT_BSTR))) {
        bstr_text(V_BSTR(&str), text, size);
    } else {
        lstrcpyA(text, "?");
    }
    VariantClear(&str);
}

/*
 * Checks the result of Exotic(kind) of the kinds 4 to 7 (the same on both
 * servers) and writes the line: a new test object (4), a new object that
 * has IUnknown only (5), a NULL VT_UNKNOWN (6) and a NULL VT_DISPATCH (7).
 * A difference is a failure.
 */
static void check_exotic_pointer(long kind, const VARIANT *result)
{
    char step[16];
    VARTYPE want = (kind == 7) ? VT_DISPATCH : VT_UNKNOWN;
    IUnknown *unk;
    IUnknown *got = NULL;
    HRESULT hr;

    wsprintfA(step, "Exotic %ld", kind);
    if (V_VT(result) != want) {
        line("%s: vt %u, expected %u", step, (UINT)V_VT(result), (UINT)want);
        s_failed = 1;
        return;
    }
    unk = V_UNKNOWN(result);
    if (kind >= 6) {
        if (unk) {
            wrong(step, "the pointer is not NULL");
        } else {
            line("%s: vt %u, NULL", step, (UINT)V_VT(result));
        }
        return;
    }
    if (!unk) {
        wrong(step, "the pointer is NULL");
        return;
    }
    hr = unk->lpVtbl->QueryInterface(unk, &IID_IDispatch, (void **)&got);
    if (kind == 4 && (FAILED(hr) || !got)) {
        line("%s: vt 13, QueryInterface(IDispatch) failed 0x%08lX", step,
             (unsigned long)hr);
        s_failed = 1;
    } else if (kind == 5 && hr != E_NOINTERFACE) {
        line("%s: vt 13, QueryInterface(IDispatch) returned 0x%08lX, "
             "expected E_NOINTERFACE", step, (unsigned long)hr);
        s_failed = 1;
    } else {
        line("%s: vt 13, %s", step, kind == 4 ? "IDispatch" : "no IDispatch");
    }
    if (got) {
        got->lpVtbl->Release(got);
    }
}

/*
 * Exotic(kind): results of types that the other members do not return.
 * In-process the kinds 1 to 9 are compared exactly. On the local server
 * OLE marshals the result, and what it does with the types of the kinds 1
 * to 3 differs between the systems, so these are only written; the kinds
 * 4 to 7 must be as in-process. Kind 10 must fail with E_INVALIDARG on
 * both servers.
 */
static void step_exotic(IDispatch *disp, BOOL local)
{
    static const VARTYPE vts[4] = { VT_EMPTY, VT_UI2, VT_UI4, VT_I1 };
    VARIANT result;
    HRESULT hr;
    long kind;
    long last = local ? 7 : 9;
    char step[16];
    char text[64];

    for (kind = 1; kind <= last; kind++) {
        wsprintfA(step, "Exotic %ld", kind);
        hr = call_exotic(disp, kind, &result);
        if (FAILED(hr)) {
            if (local && kind <= 3) {
                line("%s: HRESULT 0x%08lX", step, (unsigned long)hr);
            } else {
                failed(step, hr);
            }
            VariantClear(&result);
            continue;
        }
        if (kind <= 3) {
            exotic_number(&result, text, sizeof(text));
            line("%s: vt %u, %s", step, (UINT)V_VT(&result), text);
            if (!local &&
                (V_VT(&result) != vts[kind] ||
                 lstrcmpA(text, kind == 1 ? "65535" :
                                kind == 2 ? "4000000000" : "-5") != 0)) {
                line("%s: expected vt %u", step, (UINT)vts[kind]);
                s_failed = 1;
            }
        } else if (kind <= 7) {
            check_exotic_pointer(kind, &result);
        } else if (kind == 8) {
            if (V_VT(&result) != (VT_BYREF | VT_I4) || !V_I4REF(&result)) {
                line("%s: vt %u, expected 16387 with a pointer", step,
                     (UINT)V_VT(&result));
                s_failed = 1;
            } else if (*V_I4REF(&result) != 1234) {
                line("%s: vt 16387, %ld, expected 1234", step,
                     *V_I4REF(&result));
                s_failed = 1;
            } else {
                line("%s: vt 16387, 1234", step);
            }
        } else {
            if (V_VT(&result) != 29) {
                line("%s: vt %u, expected 29", step, (UINT)V_VT(&result));
                s_failed = 1;
            } else {
                line("%s: vt 29", step);
            }
        }
        if (kind >= 8) {
            /* The type 29 is not a type that VariantClear accepts and the
               pointer of kind 8 points to a static variable: the result
               is dropped by hand. */
            V_VT(&result) = VT_EMPTY;
        } else {
            VariantClear(&result);
        }
    }

    hr = call_exotic(disp, 10, &result);
    if (hr == E_INVALIDARG) {
        line("Exotic 10: E_INVALIDARG");
    } else if (FAILED(hr)) {
        line("Exotic 10: failed 0x%08lX, expected 0x80070057",
             (unsigned long)hr);
        s_failed = 1;
    } else {
        wrong("Exotic 10", "the call succeeded, expected E_INVALIDARG");
    }
    VariantClear(&result);
}

/* ProcessId and ThreadId of the code that runs the calls. */
static void step_ids(IDispatch *disp, BOOL local)
{
    long pid;
    long tid;

    if (get_long(disp, L"ProcessId", DISPATCH_PROPERTYGET, NULL, 0,
                 "ProcessId", &pid)) {
        line("ProcessId: %lu (this program: %lu)", (unsigned long)pid,
             (unsigned long)GetCurrentProcessId());
        if (local && pid == (long)GetCurrentProcessId()) {
            wrong("ProcessId", "the server runs in this process");
        } else if (!local && pid != (long)GetCurrentProcessId()) {
            wrong("ProcessId", "the server does not run in this process");
        }
    }
    if (get_long(disp, L"ThreadId", DISPATCH_PROPERTYGET, NULL, 0,
                 "ThreadId", &tid)) {
        line("ThreadId: %lu (this thread: %lu)", (unsigned long)tid,
             (unsigned long)GetCurrentThreadId());
        if (!local && tid != (long)GetCurrentThreadId()) {
            wrong("ThreadId", "the call does not run in this thread");
        }
    }
}

/* Appends text and a space to list; a name that does not fit is dropped. */
static void append_name(char *list, int size, const char *text)
{
    int n = lstrlenA(list);

    if (n + lstrlenA(text) + 2 <= size) {
        lstrcpyA(list + n, text);
        lstrcatA(list, " ");
    }
}

/* The functions and the variables that the type library describes. */
#define EXPECT_FUNCS    26
#define EXPECT_VARS     2
#define EXPECT_FUNC_NAMES \
    "Echo ShowModal Sleep Counter Value Value Value Raise Child Opt " \
    "MakeArray MakeObjects Reject Crash Quit ProcessId ThreadId Exotic " \
    "Linger Describe MakeTyped MakeNested MakeGrid MakeMixed Hidden " \
    "Release "
/* The FUNCFLAG_ value of each function, in the same order. */
#define EXPECT_FUNC_FLAGS \
    "0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 "
#define EXPECT_VAR_NAMES "Tag LastPut "

/*
 * The type information: GetTypeInfoCount must be 1, GetTypeInfo(0) gives
 * the dispinterface; the line "TypeInfo: F functions, V variables" and
 * the lines with the names and with the flags of the functions follow.
 */
static void step_typeinfo(IDispatch *disp)
{
    ITypeInfo *info = NULL;
    TYPEATTR *attr;
    FUNCDESC *fd;
    VARDESC *vd;
    BSTR name;
    char text[64];
    char list[600];
    char flags[100];
    UINT count = 99;
    UINT got;
    UINT i;
    UINT nfuncs = 0;
    UINT nvars = 0;
    HRESULT hr;

    hr = disp->lpVtbl->GetTypeInfoCount(disp, &count);
    if (FAILED(hr)) {
        failed("GetTypeInfoCount", hr);
        return;
    }
    line("GetTypeInfoCount: %u", count);
    if (count != 1) {
        wrong("GetTypeInfoCount", "expected 1");
        return;
    }
    hr = disp->lpVtbl->GetTypeInfo(disp, 0, LOCALE_USER_DEFAULT, &info);
    if (FAILED(hr) || !info) {
        failed("GetTypeInfo", hr);
        return;
    }
    hr = info->lpVtbl->GetTypeAttr(info, &attr);
    if (FAILED(hr)) {
        failed("GetTypeAttr", hr);
        info->lpVtbl->Release(info);
        return;
    }
    line("TypeInfo: %u functions, %u variables", (UINT)attr->cFuncs,
         (UINT)attr->cVars);
    if (!IsEqualGUID(&attr->guid, &DIID_ITestObj) ||
        attr->typekind != TKIND_DISPATCH) {
        wrong("TypeInfo", "not the dispinterface of the test object");
    }

    list[0] = '\0';
    flags[0] = '\0';
    for (i = 0; i < attr->cFuncs; i++) {
        hr = info->lpVtbl->GetFuncDesc(info, i, &fd);
        if (FAILED(hr)) {
            line("TypeInfo: GetFuncDesc(%u) failed 0x%08lX", i,
                 (unsigned long)hr);
            break;
        }
        nfuncs++;
        got = 0;
        name = NULL;
        if (SUCCEEDED(info->lpVtbl->GetNames(info, fd->memid, &name, 1,
                                             &got)) && got) {
            append_name(list, sizeof(list), bstr_text(name, text,
                                                      sizeof(text)));
        }
        SysFreeString(name);
        wsprintfA(text, "%u", (UINT)fd->wFuncFlags);
        append_name(flags, sizeof(flags), text);
        info->lpVtbl->ReleaseFuncDesc(info, fd);
    }
    line("TypeInfo functions: %s", list);
    if (lstrcmpA(list, EXPECT_FUNC_NAMES) != 0) {
        wrong("TypeInfo functions",
              "not the names of the members in their spelling");
    }
    line("TypeInfo function flags: %s", flags);
    if (lstrcmpA(flags, EXPECT_FUNC_FLAGS) != 0) {
        wrong("TypeInfo function flags",
              "not 1 (FUNCFLAG_FRESTRICTED) for Hidden and 0 for the others");
    }
    list[0] = '\0';
    for (i = 0; i < attr->cVars; i++) {
        hr = info->lpVtbl->GetVarDesc(info, i, &vd);
        if (FAILED(hr)) {
            line("TypeInfo: GetVarDesc(%u) failed 0x%08lX", i,
                 (unsigned long)hr);
            break;
        }
        nvars++;
        got = 0;
        name = NULL;
        if (SUCCEEDED(info->lpVtbl->GetNames(info, vd->memid, &name, 1,
                                             &got)) && got) {
            append_name(list, sizeof(list), bstr_text(name, text,
                                                      sizeof(text)));
        }
        SysFreeString(name);
        info->lpVtbl->ReleaseVarDesc(info, vd);
    }
    line("TypeInfo variables: %s", list);
    if (lstrcmpA(list, EXPECT_VAR_NAMES) != 0) {
        wrong("TypeInfo variables",
              "not the names of the members in their spelling");
    }
    /* The description of a function or a variable that cannot be read is
       written above; the library must describe at least all members. */
    if (nfuncs < EXPECT_FUNCS || nvars < EXPECT_VARS) {
        line("TypeInfo: %u functions and %u variables could be read, "
             "expected %u and %u", nfuncs, nvars, EXPECT_FUNCS, EXPECT_VARS);
        s_failed = 1;
    }
    info->lpVtbl->ReleaseTypeAttr(info, attr);
    info->lpVtbl->Release(info);
}

/*
 * Reject(300) makes the server answer incoming calls with "retry later"
 * for 300 ms. The HRESULT of Counter at once is written and is no failure
 * whatever it is. After a local sleep of 500 ms Counter must work.
 */
static void step_reject(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    HRESULT hr;

    set_i4(&arg, 300);
    hr = call(disp, L"Reject", DISPATCH_METHOD, &arg, &result);
    VariantClear(&result);
    if (FAILED(hr)) {
        failed("Reject(300)", hr);
        return;
    }
    hr = call(disp, L"Counter", DISPATCH_METHOD, NULL, &result);
    line("Reject: Counter at once returned 0x%08lX", (unsigned long)hr);
    VariantClear(&result);
    Sleep(500);
    step_counter(disp, DISPATCH_METHOD);
}

/* Quit: the server of a local object ends with its last object. */
static void step_quit(IDispatch *disp)
{
    VARIANT result;
    HRESULT hr;

    hr = call(disp, L"Quit", DISPATCH_METHOD, NULL, &result);
    VariantClear(&result);
    if (FAILED(hr)) {
        failed("Quit", hr);
    } else {
        line("Quit: done");
    }
}

/*
 * Every step on one object. local is TRUE for the object of the local
 * server, which has ShowModal (unless nomodal) and Reject.
 */
static void run_steps(IDispatch *disp, BOOL local, BOOL nomodal)
{
    step_counter(disp, DISPATCH_PROPERTYGET);
    step_counter(disp, DISPATCH_METHOD);
    step_echo_string(disp);
    step_echo_number(disp);
    step_sleep(disp);
    if (local && !nomodal) {
        step_show_modal(disp);
    } else if (local) {
        line("ShowModal: skipped (/nomodal)");
    }
    step_counter(disp, DISPATCH_METHOD);

    step_value(disp);
    step_tag(disp);
    step_raise(disp, FALSE, local);
    if (local && s_nodeferred) {
        line("Raise deferred: skipped (/nodeferred)");
    } else {
        step_raise(disp, TRUE, local);
    }
    step_raise_no_excep(disp);
    step_child(disp);
    step_opt(disp);
    step_make_array(disp);
    step_make_objects(disp);
    step_arrays(disp, local);
    step_exotic(disp, local);
    step_linger(disp, local);
    step_hidden(disp);
    step_ids(disp, local);
    step_typeinfo(disp);
    if (local) {
        step_reject(disp);
    }
    step_quit(disp);
}

/*
 * Writes the CLSID as a line and compares it with the CLSID of
 * modalsrv.h.
 */
static BOOL check_clsid(const CLSID *clsid, const CLSID *expected,
                        const char *server)
{
    OLECHAR wide[40];
    char text[40];

    text[0] = '\0';
    if (StringFromGUID2(clsid, wide, 40)) {
        WideCharToMultiByte(CP_ACP, 0, wide, -1, text, sizeof(text),
                            NULL, NULL);
    }
    if (!IsEqualCLSID(clsid, expected)) {
        line("CLSIDFromProgID: %s is not the CLSID of this %s version",
             text, server);
        s_failed = 1;
        return FALSE;
    }
    line("CLSIDFromProgID: %s", text);
    return TRUE;
}

/*
 * Creates the object of a class: CLSIDFromProgID, a check of the CLSID,
 * CoCreateInstance. Returns NULL after it has written the failure.
 */
static IDispatch *create_object(const OLECHAR *progid, const CLSID *expected,
                                const char *server, DWORD context)
{
    IDispatch *disp = NULL;
    CLSID clsid;
    HRESULT hr;

    hr = CLSIDFromProgID(progid, &clsid);
    if (FAILED(hr)) {
        failed("CLSIDFromProgID", hr);
    } else if (check_clsid(&clsid, expected, server)) {
        hr = CoCreateInstance(&clsid, NULL, context, &IID_IDispatch,
                              (void **)&disp);
        if (FAILED(hr)) {
            failed("CoCreateInstance", hr);
            disp = NULL;
        } else {
            line("CoCreateInstance: done");
        }
    }
    return disp;
}

/*
 * The /active run: the object that MODALSRV.EXE /active registered is
 * taken from the running object table; Counter, then Quit.
 */
static void run_active(void)
{
    IUnknown *unk = NULL;
    IDispatch *disp = NULL;
    HRESULT hr;

    hr = GetActiveObject(&CLSID_ModalSrv, NULL, &unk);
    if (FAILED(hr)) {
        failed("GetActiveObject", hr);
        return;
    }
    line("GetActiveObject: done");
    hr = unk->lpVtbl->QueryInterface(unk, &IID_IDispatch, (void **)&disp);
    unk->lpVtbl->Release(unk);
    if (FAILED(hr)) {
        failed("QueryInterface IDispatch", hr);
        return;
    }
    step_counter(disp, DISPATCH_METHOD);
    step_quit(disp);
    disp->lpVtbl->Release(disp);
    line("Release: done");
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    char path[MAX_PATH];
    IDispatch *disp;
    BOOL nomodal;
    BOOL active;
    HRESULT hr;

    (void)inst;
    (void)prev;
    (void)show;
    if (!parse_command(cmd, path, sizeof(path), &nomodal, &active)) {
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

    if (active) {
        run_active();
    } else {
        disp = create_object(MODALSRV_PROGID_W, &CLSID_ModalSrv, "MODALSRV",
                             CLSCTX_LOCAL_SERVER);
        if (disp) {
            run_steps(disp, TRUE, nomodal);
            disp->lpVtbl->Release(disp);
            line("Release: done");
        }

        s_prefix = "InProc ";
        disp = create_object(TESTSRV_PROGID_W, &CLSID_TestSrv, "TESTSRV",
                             CLSCTX_INPROC_SERVER);
        if (disp) {
            run_steps(disp, FALSE, nomodal);
            disp->lpVtbl->Release(disp);
            line("Release: done");
        }
        s_prefix = "";
    }

    CoUninitialize();
    line(s_failed ? "End: a step failed" : "End: every step succeeded");
    CloseHandle(s_out);
    return s_failed;
}
