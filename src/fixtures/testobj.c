/*
 * The Automation test object that MODALSRV.EXE (a local server) and
 * TESTSRV.DLL (an in-process server) both serve. This file is compiled
 * twice: obj/fix/testobj.obj goes into the EXE, obj/fix/testobj_dll.obj
 * (compiled with -bd and TESTOBJ_DLL) goes into the DLL. The two hosts
 * provide the class factory, the registration and the life cycle of the
 * server; see modalsrv.c and testsrv.c.
 *
 * The object implements IDispatch. The names of the members are compared
 * without case. Arguments are written here in the order of the call; in
 * DISPPARAMS they are in reverse order.
 *   Echo(value)      returns the argument unchanged.
 *   ShowModal(text)  shows a message box with the text, the caption
 *                    MODALSRV and the buttons OK and Cancel. Returns the
 *                    id of the pressed button (1 = OK, 2 = Cancel) as
 *                    VT_I4 after the box is closed.
 *   Sleep(ms)        sleeps for ms milliseconds and returns no value.
 *   Counter          method without arguments, also readable as a
 *                    property: returns as VT_I4 the number of Counter
 *                    calls on this object, this call included (1, 2, ...).
 *   Value            property of type VARIANT, empty at first. Reading
 *                    returns a copy. DISPATCH_PROPERTYPUT stores a copy of
 *                    the argument (VariantCopyInd). DISPATCH_PROPERTYPUTREF
 *                    accepts only VT_DISPATCH and VT_UNKNOWN and returns
 *                    DISP_E_TYPEMISMATCH for other types. A write must
 *                    have exactly one named argument, DISPID_PROPERTYPUT,
 *                    otherwise it returns DISP_E_PARAMNOTFOUND. With both
 *                    flags set the write is a PROPERTYPUT.
 *   LastPut          read-only VT_I4: 0 = Value was never written, 1 = the
 *                    last write was a PROPERTYPUT, 2 = a PROPERTYPUTREF.
 *   Tag              a second property of type VARIANT with plain read and
 *                    write; no PROPERTYPUTREF.
 *   Raise(code, text, [deferred])  returns DISP_E_EXCEPTION with the
 *                    EXCEPINFO: wCode 0, scode code, source "MCP9X.TestObj",
 *                    description text, help file "mcp9x.hlp", help context
 *                    42. When deferred is true the three strings are NULL
 *                    and pfnDeferredFillIn fills them and the scode.
 *   Child([ms])      returns a new object as VT_DISPATCH; with ms it
 *                    sleeps for ms milliseconds first.
 *   Opt(a, [b])      returns a VT_I4 bit mask: bit 0 is set when a is the
 *                    VT_ERROR / DISP_E_PARAMNOTFOUND of an omitted
 *                    argument, bit 1 when b is absent or omitted.
 *   MakeArray(rows, cols)  cols = 0: a one-dimensional SAFEARRAY of
 *                    VARIANT, lower bound 0, element i = VT_I4 i. cols > 0:
 *                    rows x cols, lower bounds 1, element (r, c) = VT_I4
 *                    r * 100 + c. The result is VT_ARRAY | VT_VARIANT. A
 *                    negative size or more than 10000 elements gives
 *                    E_INVALIDARG.
 *   MakeObjects(n)   a SAFEARRAY of VARIANT, lower bound 0, n (0 to 100)
 *                    elements, each a new object as VT_DISPATCH.
 *   Reject(ms, [mode])  EXE only (the DLL returns E_NOTIMPL): for ms
 *                    milliseconds the message filter of the server answers
 *                    top-level calls with SERVERCALL_RETRYLATER (mode 0 or
 *                    absent) or SERVERCALL_REJECTED (mode 1).
 *   Crash()          writes through a null pointer.
 *   Quit()           EXE: revokes the active-object registration, so that
 *                    the server ends with the last object. DLL: nothing.
 *   ProcessId, ThreadId  read-only VT_I4: GetCurrentProcessId() and
 *                    GetCurrentThreadId() of the code that runs the call.
 *   Exotic(kind)     returns a VARIANT of a type that the other members do
 *                    not return, by kind: 1 VT_UI2 65535, 2 VT_UI4
 *                    4000000000, 3 VT_I1 -5, 4 VT_UNKNOWN with a new test
 *                    object, 5 VT_UNKNOWN with a new object that has
 *                    IUnknown only, 6 VT_UNKNOWN NULL, 7 VT_DISPATCH NULL,
 *                    8 VT_BYREF | VT_I4 that points to a static LONG with
 *                    the value 1234, 9 the type 29 (VT_USERDEFINED) with
 *                    the other bytes zero. Any other kind gives E_INVALIDARG.
 *   Linger(ms)       returns no value. From then on the Release of the
 *                    last reference to this object sleeps for ms
 *                    milliseconds before it frees the object.
 *   Describe(what)   returns the text of the argument as a VT_BSTR, in
 *                    the notation of describe.h: the type and the value,
 *                    and of an array the bounds and every element, read
 *                    with SafeArrayGetElement. A text of more than 4000
 *                    characters gives DISP_E_OVERFLOW.
 *   MakeTyped(vt, n, [lower], [label])  a one-dimensional SAFEARRAY of
 *                    the element type vt with n elements (0 to 10000)
 *                    from the index lower (0 when absent). The result has
 *                    the type VT_ARRAY | vt, or with label the type
 *                    VT_ARRAY | label, which then does not say what the
 *                    array has: for a test of a reader, in the process
 *                    of the server only. Element k, counted from 0:
 *                    VT_I2, VT_I4 and VT_UI1 the number k; VT_BOOL true
 *                    for an odd k; VT_ERROR the SCODE 0x80040000 + k;
 *                    VT_R4 the number with the bits 0x3F000000 + k (0.5
 *                    for k 0); VT_R8 the number whose high half is
 *                    0x3FE00000 and whose low half is k; VT_DATE the same
 *                    with the high half 0x3FD00000; VT_CY the amount
 *                    k + 0.5; VT_BSTR the text "s" and k;
 *                    VT_VARIANT the VT_I4 k; VT_DISPATCH and VT_UNKNOWN a
 *                    new object each. For another type the low byte of
 *                    each element is k. A type that SafeArrayCreate makes
 *                    no array of gives DISP_E_BADVARTYPE.
 *   MakeNested(levels)  a SAFEARRAY of VARIANT with one element, which is
 *                    such an array again, levels (1 to 8) deep; the
 *                    innermost element is the VT_I4 7.
 *   MakeGrid(dims)   a SAFEARRAY of VARIANT with dims (1 to 3)
 *                    dimensions. Dimension d, counted from 1, has the
 *                    lower bound 10 * d and d + 1 elements. The element
 *                    at the indexes (i, j, k) is the VT_I4
 *                    i * 10000 + j * 100 + k, with 0 for an index that
 *                    the array does not have.
 *   MakeMixed(objects, texts, chars, [ms])  a SAFEARRAY of VARIANT,
 *                    lower bound 0: first `objects` (0 to 100) new
 *                    objects as VT_DISPATCH, then `texts` (0 to 1000)
 *                    VT_BSTR of `chars` (0 to 65535) times the letter x,
 *                    then `objects` new objects again. With ms it sleeps
 *                    for ms milliseconds first.
 *   Hidden()         returns the VT_I4 7. The type library gives the
 *                    function the flag FUNCFLAG_FRESTRICTED; GetIDsOfNames
 *                    and Invoke of the object treat it like any other
 *                    member.
 *   Release()        returns the VT_I4 8 and releases nothing. Its id is
 *                    0x60000002, the id of IUnknown::Release in the type
 *                    library of a dual interface. The daemon calls no
 *                    member with that id, so its client never gets the 8.
 *
 * OLE delivers every call of a local server to the thread that called
 * CoInitialize, so the counters need no interlocked access. The code
 * calls only the ANSI functions of KERNEL32 and USER32 and no function
 * of OLE that Windows 95 retail lacks.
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
#include <ole2.h>
#include <oleauto.h>
#include <string.h>
#include "modalsrv.h"
#include "testobj.h"
#include "describe.h"

#define BOX_CAPTION     "MODALSRV"
#define SOURCE_W        L"MCP9X.TestObj"
#define HELPFILE_W      L"mcp9x.hlp"
#define HELPCONTEXT     42
#define MAX_ELEMENTS    10000
#define MAX_OBJECTS     100
#define DEFER_CHARS     255

typedef struct TestObj {
    IDispatch disp;     /* first member: an IDispatch pointer of an object
                           is also the pointer to its TestObj */
    LONG      refs;
    LONG      counter;  /* number of Counter calls so far */
    VARIANT   value;
    VARIANT   tag;
    LONG      last_put; /* the value of LastPut */
    DWORD     linger;   /* the last Release sleeps this long first */
} TestObj;

#define NOP     { VT_EMPTY, VT_EMPTY, VT_EMPTY }
#define NONAMES { NULL, NULL, NULL }

/* A type library keeps one spelling of a name, without regard to case,
   for all its uses: with a parameter "value" in front of it, the property
   Value came back as "value" from Windows 95 and 98 SE. No parameter here
   has the name of a member. */
const TestFunc g_testobj_funcs[] = {
    { "Echo", DISPID_ECHO, INVOKE_FUNC, VT_VARIANT, 1, 0,
      { VT_VARIANT, VT_EMPTY, VT_EMPTY }, { "what", NULL, NULL } },
    { "ShowModal", DISPID_SHOWMODAL, INVOKE_FUNC, VT_I4, 1, 0,
      { VT_BSTR, VT_EMPTY, VT_EMPTY }, { "text", NULL, NULL } },
    { "Sleep", DISPID_SLEEP, INVOKE_FUNC, VT_VOID, 1, 0,
      { VT_I4, VT_EMPTY, VT_EMPTY }, { "ms", NULL, NULL } },
    { "Counter", DISPID_COUNTER, INVOKE_FUNC, VT_I4, 0, 0, NOP, NONAMES },
    { "Value", DISPID_VALUEPROP, INVOKE_PROPERTYGET, VT_VARIANT, 0, 0,
      NOP, NONAMES },
    { "Value", DISPID_VALUEPROP, INVOKE_PROPERTYPUT, VT_VOID, 1, 0,
      { VT_VARIANT, VT_EMPTY, VT_EMPTY }, { "newValue", NULL, NULL } },
    { "Value", DISPID_VALUEPROP, INVOKE_PROPERTYPUTREF, VT_VOID, 1, 0,
      { VT_VARIANT, VT_EMPTY, VT_EMPTY }, { "newValue", NULL, NULL } },
    { "Raise", DISPID_RAISE, INVOKE_FUNC, VT_VOID, 3, 1,
      { VT_I4, VT_BSTR, VT_VARIANT }, { "code", "text", "deferred" } },
    { "Child", DISPID_CHILD, INVOKE_FUNC, VT_DISPATCH, 1, 1,
      { VT_VARIANT, VT_EMPTY, VT_EMPTY }, { "ms", NULL, NULL } },
    { "Opt", DISPID_OPT, INVOKE_FUNC, VT_I4, 2, 1,
      { VT_VARIANT, VT_VARIANT, VT_EMPTY }, { "a", "b", NULL } },
    { "MakeArray", DISPID_MAKEARRAY, INVOKE_FUNC, VT_VARIANT, 2, 0,
      { VT_I4, VT_I4, VT_EMPTY }, { "rows", "cols", NULL } },
    { "MakeObjects", DISPID_MAKEOBJECTS, INVOKE_FUNC, VT_VARIANT, 1, 0,
      { VT_I4, VT_EMPTY, VT_EMPTY }, { "n", NULL, NULL } },
    { "Reject", DISPID_REJECT, INVOKE_FUNC, VT_VOID, 2, 1,
      { VT_I4, VT_VARIANT, VT_EMPTY }, { "ms", "mode", NULL } },
    { "Crash", DISPID_CRASH, INVOKE_FUNC, VT_VOID, 0, 0, NOP, NONAMES },
    { "Quit", DISPID_QUIT, INVOKE_FUNC, VT_VOID, 0, 0, NOP, NONAMES },
    { "ProcessId", DISPID_PROCESSID, INVOKE_PROPERTYGET, VT_I4, 0, 0,
      NOP, NONAMES },
    { "ThreadId", DISPID_THREADID, INVOKE_PROPERTYGET, VT_I4, 0, 0,
      NOP, NONAMES },
    { "Exotic", DISPID_EXOTIC, INVOKE_FUNC, VT_VARIANT, 1, 0,
      { VT_I4, VT_EMPTY, VT_EMPTY }, { "kind", NULL, NULL }, 0 },
    { "Linger", DISPID_LINGER, INVOKE_FUNC, VT_VOID, 1, 0,
      { VT_I4, VT_EMPTY, VT_EMPTY }, { "ms", NULL, NULL }, 0 },
    { "Describe", DISPID_DESCRIBE, INVOKE_FUNC, VT_BSTR, 1, 0,
      { VT_VARIANT, VT_EMPTY, VT_EMPTY }, { "what", NULL, NULL }, 0 },
    { "MakeTyped", DISPID_MAKETYPED, INVOKE_FUNC, VT_VARIANT, 4, 2,
      { VT_I4, VT_I4, VT_VARIANT, VT_VARIANT }, { "vt", "n", "lower", "label" },
      0 },
    { "MakeNested", DISPID_MAKENESTED, INVOKE_FUNC, VT_VARIANT, 1, 0,
      { VT_I4, VT_EMPTY, VT_EMPTY }, { "levels", NULL, NULL }, 0 },
    { "MakeGrid", DISPID_MAKEGRID, INVOKE_FUNC, VT_VARIANT, 1, 0,
      { VT_I4, VT_EMPTY, VT_EMPTY }, { "dims", NULL, NULL }, 0 },
    { "MakeMixed", DISPID_MAKEMIXED, INVOKE_FUNC, VT_VARIANT, 4, 1,
      { VT_I4, VT_I4, VT_I4, VT_VARIANT }, { "objects", "texts", "chars", "ms" },
      0 },
    { "Hidden", DISPID_HIDDEN, INVOKE_FUNC, VT_I4, 0, 0, NOP, NONAMES,
      FUNCFLAG_FRESTRICTED },
    { "Release", DISPID_BASERELEASE, INVOKE_FUNC, VT_I4, 0, 0, NOP, NONAMES,
      0 }
};
const UINT g_testobj_nfuncs = sizeof(g_testobj_funcs) /
                              sizeof(g_testobj_funcs[0]);

const TestVar g_testobj_vars[] = {
    { "Tag",     DISPID_TAG,     VT_VARIANT, 0 },
    { "LastPut", DISPID_LASTPUT, VT_I4,      VARFLAG_FREADONLY }
};
const UINT g_testobj_nvars = sizeof(g_testobj_vars) /
                             sizeof(g_testobj_vars[0]);

LONG g_testobj_count;

/* The value that Exotic(8) points to. */
static LONG s_exotic_long = 1234;

/* The text and the code that pfnDeferredFillIn gives to its caller. */
static LONG    s_defer_code;
static OLECHAR s_defer_text[DEFER_CHARS + 1];

/*
 * Returns the text of a BSTR as an ANSI string in a block of the process
 * heap, which the caller frees, or NULL when there is no memory.
 */
static char *bstr_to_ansi(BSTR s)
{
    UINT len = SysStringLen(s);
    int n = 0;
    char *out;

    if (len) {
        n = WideCharToMultiByte(CP_ACP, 0, s, (int)len, NULL, 0, NULL, NULL);
    }
    out = (char *)HeapAlloc(GetProcessHeap(), 0, (DWORD)n + 1);
    if (!out) {
        return NULL;
    }
    if (n) {
        WideCharToMultiByte(CP_ACP, 0, s, (int)len, out, n, NULL, NULL);
    }
    out[n] = '\0';
    return out;
}

/* ---- arguments ----------------------------------------------------- */

/* Returns the i-th argument of the call, counted in the order of the call. */
static VARIANT *arg_at(const DISPPARAMS *p, UINT i)
{
    return &p->rgvarg[p->cArgs - 1 - i];
}

/* Returns TRUE for the argument that a caller gives for an omitted one. */
static BOOL is_missing(const VARIANT *v)
{
    if (V_VT(v) == (VT_BYREF | VT_VARIANT) && V_UNION(v, pvarVal)) {
        v = V_UNION(v, pvarVal);
    }
    return V_VT(v) == VT_ERROR && V_ERROR(v) == DISP_E_PARAMNOTFOUND;
}

/*
 * Converts the i-th argument to a long. An omitted argument gives
 * DISP_E_PARAMNOTFOUND. A failure sets *arg_err to the index that
 * IDispatch::Invoke reports (the position in rgvarg).
 */
static HRESULT arg_long(const DISPPARAMS *p, UINT i, long *out,
                        UINT *arg_err)
{
    VARIANT *v = arg_at(p, i);
    VARIANT t;
    HRESULT hr;

    if (is_missing(v)) {
        hr = DISP_E_PARAMNOTFOUND;
    } else {
        VariantInit(&t);
        hr = VariantChangeType(&t, v, 0, VT_I4);
        if (SUCCEEDED(hr)) {
            *out = V_I4(&t);
            VariantClear(&t);
        }
    }
    if (FAILED(hr) && arg_err) {
        *arg_err = p->cArgs - 1 - i;
    }
    return hr;
}

/* ---- the members --------------------------------------------------- */

/*
 * ShowModal: the thread stays in MessageBoxA until the box is closed, so
 * the caller in the other process gets the result only then.
 */
static HRESULT show_modal(VARIANT *arg, VARIANT *result, UINT *arg_err)
{
    VARIANT text;
    char *ansi;
    HRESULT hr;
    int button;

    VariantInit(&text);
    hr = VariantChangeType(&text, arg, 0, VT_BSTR);
    if (FAILED(hr)) {
        if (arg_err) {
            *arg_err = 0;
        }
        return hr;
    }
    ansi = bstr_to_ansi(V_BSTR(&text));
    VariantClear(&text);
    if (!ansi) {
        return E_OUTOFMEMORY;
    }
    button = MessageBoxA(NULL, ansi, BOX_CAPTION,
                         MB_OKCANCEL | MB_SETFOREGROUND);
    HeapFree(GetProcessHeap(), 0, ansi);
    if (button == 0) {
        return E_FAIL;
    }
    if (result) {
        V_VT(result) = VT_I4;
        V_I4(result) = button;
    }
    return S_OK;
}

/*
 * Reads or writes the VARIANT slot of Value or Tag. Value is the property
 * that also takes PROPERTYPUTREF.
 */
static HRESULT slot_access(TestObj *obj, VARIANT *slot, BOOL is_value,
                           WORD flags, const DISPPARAMS *params,
                           VARIANT *result, UINT *arg_err)
{
    VARIANT tmp;
    BOOL putref;
    HRESULT hr;

    if (flags & (DISPATCH_PROPERTYPUT | DISPATCH_PROPERTYPUTREF)) {
        putref = (flags & DISPATCH_PROPERTYPUTREF) &&
                 !(flags & DISPATCH_PROPERTYPUT);
        if (putref && !is_value) {
            return DISP_E_MEMBERNOTFOUND;
        }
        if (params->cArgs != 1 || params->cNamedArgs != 1 ||
            !params->rgdispidNamedArgs ||
            params->rgdispidNamedArgs[0] != DISPID_PROPERTYPUT) {
            return DISP_E_PARAMNOTFOUND;
        }
        VariantInit(&tmp);
        hr = VariantCopyInd(&tmp, &params->rgvarg[0]);
        if (FAILED(hr)) {
            if (arg_err) {
                *arg_err = 0;
            }
            return hr;
        }
        if (putref && V_VT(&tmp) != VT_DISPATCH &&
            V_VT(&tmp) != VT_UNKNOWN) {
            VariantClear(&tmp);
            if (arg_err) {
                *arg_err = 0;
            }
            return DISP_E_TYPEMISMATCH;
        }
        VariantClear(slot);
        *slot = tmp;
        if (is_value) {
            obj->last_put = putref ? 2 : 1;
        }
        return S_OK;
    }
    if (!(flags & DISPATCH_PROPERTYGET)) {
        return DISP_E_MEMBERNOTFOUND;
    }
    if (params->cArgs != 0 || params->cNamedArgs != 0) {
        return DISP_E_BADPARAMCOUNT;
    }
    if (result) {
        return VariantCopy(result, slot);
    }
    return S_OK;
}

/*
 * The function that OLE calls to complete an EXCEPINFO that Raise left
 * incomplete. It gets only the EXCEPINFO, so the code and the text of the
 * last deferred Raise are kept in static variables.
 */
static HRESULT STDAPICALLTYPE deferred_fill_in(EXCEPINFO *e)
{
    if (!e) {
        return E_POINTER;
    }
    e->bstrSource = SysAllocString(SOURCE_W);
    e->bstrDescription = SysAllocString(s_defer_text);
    e->bstrHelpFile = SysAllocString(HELPFILE_W);
    e->dwHelpContext = HELPCONTEXT;
    e->scode = s_defer_code;
    e->pfnDeferredFillIn = NULL;
    return S_OK;
}

/* Raise(code, text, [deferred]): see the comment at the top of the file. */
static HRESULT do_raise(const DISPPARAMS *params, EXCEPINFO *excep,
                        UINT *arg_err)
{
    VARIANT text;
    VARIANT flag;
    long code;
    BOOL deferred = FALSE;
    UINT len;
    HRESULT hr;

    hr = arg_long(params, 0, &code, arg_err);
    if (FAILED(hr)) {
        return hr;
    }
    VariantInit(&text);
    hr = VariantChangeType(&text, arg_at(params, 1), 0, VT_BSTR);
    if (FAILED(hr)) {
        if (arg_err) {
            *arg_err = params->cArgs - 2;
        }
        return hr;
    }
    if (params->cArgs == 3 && !is_missing(arg_at(params, 2))) {
        VariantInit(&flag);
        hr = VariantChangeType(&flag, arg_at(params, 2), 0, VT_BOOL);
        if (FAILED(hr)) {
            VariantClear(&text);
            if (arg_err) {
                *arg_err = 0;
            }
            return hr;
        }
        deferred = V_BOOL(&flag) != VARIANT_FALSE;
    }

    if (excep) {
        memset(excep, 0, sizeof(*excep));
        if (deferred) {
            len = SysStringLen(V_BSTR(&text));
            if (len > DEFER_CHARS) {
                len = DEFER_CHARS;
            }
            memcpy(s_defer_text, V_BSTR(&text), len * sizeof(OLECHAR));
            s_defer_text[len] = 0;
            s_defer_code = code;
            excep->pfnDeferredFillIn = deferred_fill_in;
        } else {
            excep->scode = code;
            excep->bstrSource = SysAllocString(SOURCE_W);
            excep->bstrDescription = SysAllocStringLen(
                V_BSTR(&text), SysStringLen(V_BSTR(&text)));
            excep->bstrHelpFile = SysAllocString(HELPFILE_W);
            excep->dwHelpContext = HELPCONTEXT;
        }
    }
    VariantClear(&text);
    return DISP_E_EXCEPTION;
}

/* Opt(a, [b]): see the comment at the top of the file. */
static HRESULT do_opt(const DISPPARAMS *params, VARIANT *result)
{
    long mask = 0;

    if (is_missing(arg_at(params, 0))) {
        mask |= 1;
    }
    if (params->cArgs == 1 || is_missing(arg_at(params, 1))) {
        mask |= 2;
    }
    if (result) {
        V_VT(result) = VT_I4;
        V_I4(result) = mask;
    }
    return S_OK;
}

/* MakeArray(rows, cols): see the comment at the top of the file. */
static HRESULT make_array(long rows, long cols, VARIANT *result)
{
    SAFEARRAYBOUND bound[2];
    SAFEARRAY *psa;
    VARIANT v;
    long idx[2];
    long r;
    long c;
    HRESULT hr = S_OK;

    if (rows < 0 || cols < 0 || rows > MAX_ELEMENTS || cols > MAX_ELEMENTS ||
        (cols > 0 && rows * cols > MAX_ELEMENTS)) {
        return E_INVALIDARG;
    }
    if (cols == 0) {
        bound[0].lLbound = 0;
        bound[0].cElements = (ULONG)rows;
        psa = SafeArrayCreate(VT_VARIANT, 1, bound);
    } else {
        bound[0].lLbound = 1;
        bound[0].cElements = (ULONG)rows;
        bound[1].lLbound = 1;
        bound[1].cElements = (ULONG)cols;
        psa = SafeArrayCreate(VT_VARIANT, 2, bound);
    }
    if (!psa) {
        return E_OUTOFMEMORY;
    }
    VariantInit(&v);
    V_VT(&v) = VT_I4;
    if (cols == 0) {
        for (r = 0; r < rows && SUCCEEDED(hr); r++) {
            idx[0] = r;
            V_I4(&v) = r;
            hr = SafeArrayPutElement(psa, idx, &v);
        }
    } else {
        for (r = 1; r <= rows && SUCCEEDED(hr); r++) {
            for (c = 1; c <= cols && SUCCEEDED(hr); c++) {
                idx[0] = r;
                idx[1] = c;
                V_I4(&v) = r * 100 + c;
                hr = SafeArrayPutElement(psa, idx, &v);
            }
        }
    }
    if (FAILED(hr)) {
        SafeArrayDestroy(psa);
        return hr;
    }
    if (result) {
        V_VT(result) = VT_ARRAY | VT_VARIANT;
        V_ARRAY(result) = psa;
    } else {
        SafeArrayDestroy(psa);
    }
    return S_OK;
}

/* MakeObjects(n): see the comment at the top of the file. */
static HRESULT make_objects(long n, VARIANT *result)
{
    SAFEARRAYBOUND bound;
    SAFEARRAY *psa;
    VARIANT v;
    long i;
    HRESULT hr = S_OK;

    if (n < 0 || n > MAX_OBJECTS) {
        return E_INVALIDARG;
    }
    bound.lLbound = 0;
    bound.cElements = (ULONG)n;
    psa = SafeArrayCreate(VT_VARIANT, 1, &bound);
    if (!psa) {
        return E_OUTOFMEMORY;
    }
    for (i = 0; i < n && SUCCEEDED(hr); i++) {
        VariantInit(&v);
        V_DISPATCH(&v) = testobj_create();
        if (!V_DISPATCH(&v)) {
            hr = E_OUTOFMEMORY;
            break;
        }
        V_VT(&v) = VT_DISPATCH;
        /* SafeArrayPutElement copies the VARIANT and so takes its own
           reference; the one of the new object is released here. */
        hr = SafeArrayPutElement(psa, &i, &v);
        VariantClear(&v);
    }
    if (FAILED(hr)) {
        SafeArrayDestroy(psa);
        return hr;
    }
    if (result) {
        V_VT(result) = VT_ARRAY | VT_VARIANT;
        V_ARRAY(result) = psa;
    } else {
        SafeArrayDestroy(psa);
    }
    return S_OK;
}

/* Describe(what): see the comment at the top of the file. */
static HRESULT describe(const VARIANT *what, VARIANT *result)
{
    static DescText s_text;     /* too large for the stack of a call */
    VARIANT value;
    HRESULT hr;

    VariantInit(&value);
    hr = VariantCopyInd(&value, (VARIANT *)what);
    if (FAILED(hr)) {
        return hr;
    }
    s_text.len = 0;
    s_text.cut = FALSE;
    s_text.text[0] = 0;
    desc_value(&s_text, &value, 0);
    VariantClear(&value);
    if (s_text.cut) {
        return DISP_E_OVERFLOW;
    }
    if (result) {
        V_BSTR(result) = SysAllocStringLen(s_text.text, s_text.len);
        if (!V_BSTR(result)) {
            return E_OUTOFMEMORY;
        }
        V_VT(result) = VT_BSTR;
    }
    return S_OK;
}

/* Puts element k of MakeTyped at the index idx of the array. */
static HRESULT put_typed(SAFEARRAY *psa, VARTYPE vt, long idx, long k)
{
    BYTE raw[32];
    VARIANT v;
    OLECHAR text[16];
    char ansi[16];
    IDispatch *obj;
    BSTR s;
    HRESULT hr;
    int i;

    memset(raw, 0, sizeof(raw));
    switch (vt) {
    case VT_I2:
        *(SHORT *)raw = (SHORT)k;
        break;
    case VT_I4:
        *(LONG *)raw = k;
        break;
    case VT_UI1:
        raw[0] = (BYTE)k;
        break;
    case VT_BOOL:
        *(VARIANT_BOOL *)raw = (k & 1) ? VARIANT_TRUE : VARIANT_FALSE;
        break;
    case VT_ERROR:
        *(LONG *)raw = (LONG)(0x80040000UL + (ULONG)k);
        break;
    case VT_R4:
        /* The bits of the numbers, so that this module has no floating
           point code. */
        *(ULONG *)raw = 0x3F000000UL + (ULONG)k;
        break;
    case VT_R8:
        ((ULONG *)raw)[0] = (ULONG)k;
        ((ULONG *)raw)[1] = 0x3FE00000UL;
        break;
    case VT_DATE:
        ((ULONG *)raw)[0] = (ULONG)k;
        ((ULONG *)raw)[1] = 0x3FD00000UL;
        break;
    case VT_CY:
        /* The amount times 10000, as a 64-bit integer. */
        *(ULONG *)raw = (ULONG)k * 10000UL + 5000UL;
        break;
    case VT_BSTR:
        wsprintfA(ansi, "s%ld", k);
        for (i = 0; ansi[i]; i++) {
            text[i] = (OLECHAR)ansi[i];
        }
        s = SysAllocStringLen(text, (UINT)i);
        if (!s) {
            return E_OUTOFMEMORY;
        }
        /* For a BSTR and for an object SafeArrayPutElement takes the
           pointer itself, and copies the text or adds a reference. */
        hr = SafeArrayPutElement(psa, &idx, s);
        SysFreeString(s);
        return hr;
    case VT_DISPATCH:
    case VT_UNKNOWN:
        obj = testobj_create();
        if (!obj) {
            return E_OUTOFMEMORY;
        }
        hr = SafeArrayPutElement(psa, &idx, obj);
        obj->lpVtbl->Release(obj);
        return hr;
    case VT_VARIANT:
        VariantInit(&v);
        V_VT(&v) = VT_I4;
        V_I4(&v) = k;
        return SafeArrayPutElement(psa, &idx, &v);
    default:
        raw[0] = (BYTE)k;
        break;
    }
    return SafeArrayPutElement(psa, &idx, raw);
}

/* MakeTyped(vt, n, [lower], [label]): see the comment at the top of the
   file. label is 0 for none. */
static HRESULT make_typed(long vt, long n, long lower, long label,
                          VARIANT *result)
{
    SAFEARRAYBOUND bound;
    SAFEARRAY *psa;
    HRESULT hr = S_OK;
    long k;

    if (vt <= 0 || vt > 0x0FFF || n < 0 || n > MAX_ELEMENTS || label < 0 ||
        label > 0x0FFF) {
        return E_INVALIDARG;
    }
    bound.lLbound = lower;
    bound.cElements = (ULONG)n;
    psa = SafeArrayCreate((VARTYPE)vt, 1, &bound);
    if (!psa) {
        return DISP_E_BADVARTYPE;
    }
    if (psa->cbElements > 32) {
        SafeArrayDestroy(psa);
        return DISP_E_BADVARTYPE;
    }
    for (k = 0; k < n && SUCCEEDED(hr); k++) {
        hr = put_typed(psa, (VARTYPE)vt, lower + k, k);
    }
    if (FAILED(hr) || !result) {
        SafeArrayDestroy(psa);
        return hr;
    }
    V_VT(result) = (VARTYPE)(VT_ARRAY | (label ? label : vt));
    V_ARRAY(result) = psa;
    return S_OK;
}

/* MakeNested(levels): see the comment at the top of the file. */
static HRESULT make_nested(long levels, VARIANT *result)
{
    SAFEARRAYBOUND bound;
    SAFEARRAY *psa;
    VARIANT v;
    HRESULT hr;
    long zero = 0;
    long level;

    if (levels < 1 || levels > 8) {
        return E_INVALIDARG;
    }
    VariantInit(&v);
    V_VT(&v) = VT_I4;
    V_I4(&v) = 7;
    bound.lLbound = 0;
    bound.cElements = 1;
    for (level = 0; level < levels; level++) {
        psa = SafeArrayCreate(VT_VARIANT, 1, &bound);
        if (!psa) {
            VariantClear(&v);
            return E_OUTOFMEMORY;
        }
        /* SafeArrayPutElement copies v, the array of the level below
           with it. */
        hr = SafeArrayPutElement(psa, &zero, &v);
        VariantClear(&v);
        if (FAILED(hr)) {
            SafeArrayDestroy(psa);
            return hr;
        }
        V_VT(&v) = VT_ARRAY | VT_VARIANT;
        V_ARRAY(&v) = psa;
    }
    if (result) {
        *result = v;
    } else {
        VariantClear(&v);
    }
    return S_OK;
}

/* MakeGrid(dims): see the comment at the top of the file. */
static HRESULT make_grid(long dims, VARIANT *result)
{
    SAFEARRAYBOUND bound[3];
    SAFEARRAY *psa;
    VARIANT v;
    long idx[3];
    long last[3];
    HRESULT hr = S_OK;
    long d;

    if (dims < 1 || dims > 3) {
        return E_INVALIDARG;
    }
    for (d = 0; d < 3; d++) {
        bound[d].lLbound = 10 * (d + 1);
        bound[d].cElements = (ULONG)(d + 2);
        /* A dimension that the array does not have is walked once, with
           the index 0. */
        idx[d] = d < dims ? bound[d].lLbound : 0;
        last[d] = d < dims ? bound[d].lLbound + d + 1 : 0;
    }
    psa = SafeArrayCreate(VT_VARIANT, (UINT)dims, bound);
    if (!psa) {
        return E_OUTOFMEMORY;
    }
    VariantInit(&v);
    V_VT(&v) = VT_I4;
    while (SUCCEEDED(hr)) {
        V_I4(&v) = idx[0] * 10000 + idx[1] * 100 + idx[2];
        hr = SafeArrayPutElement(psa, idx, &v);
        /* The next element: the last index changes fastest. */
        d = dims - 1;
        while (d >= 0 && idx[d] == last[d]) {
            idx[d] = bound[d].lLbound;
            d--;
        }
        if (d < 0) {
            break;
        }
        idx[d]++;
    }
    if (FAILED(hr) || !result) {
        SafeArrayDestroy(psa);
        return hr;
    }
    V_VT(result) = VT_ARRAY | VT_VARIANT;
    V_ARRAY(result) = psa;
    return S_OK;
}

/* MakeMixed(objects, texts, chars): see the comment at the top of the
   file. */
static HRESULT make_mixed(long objects, long texts, long chars, VARIANT *result)
{
    SAFEARRAYBOUND bound;
    SAFEARRAY *psa;
    VARIANT v;
    BSTR text;
    long total;
    long i;
    long k;
    HRESULT hr = S_OK;

    if (objects < 0 || objects > MAX_OBJECTS || texts < 0 || texts > 1000 ||
        chars < 0 || chars > 65535) {
        return E_INVALIDARG;
    }
    total = 2 * objects + texts;
    bound.lLbound = 0;
    bound.cElements = (ULONG)total;
    psa = SafeArrayCreate(VT_VARIANT, 1, &bound);
    if (!psa) {
        return E_OUTOFMEMORY;
    }
    for (i = 0; i < total && SUCCEEDED(hr); i++) {
        VariantInit(&v);
        if (i >= objects && i < objects + texts) {
            text = SysAllocStringLen(NULL, (UINT)chars);
            if (!text) {
                hr = E_OUTOFMEMORY;
                break;
            }
            for (k = 0; k < chars; k++) {
                text[k] = 'x';
            }
            V_VT(&v) = VT_BSTR;
            V_BSTR(&v) = text;
        } else {
            V_DISPATCH(&v) = testobj_create();
            if (!V_DISPATCH(&v)) {
                hr = E_OUTOFMEMORY;
                break;
            }
            V_VT(&v) = VT_DISPATCH;
        }
        /* SafeArrayPutElement copies the VARIANT: the text, or a
           reference to the object. */
        hr = SafeArrayPutElement(psa, &i, &v);
        VariantClear(&v);
    }
    if (FAILED(hr) || !result) {
        SafeArrayDestroy(psa);
        return hr;
    }
    V_VT(result) = VT_ARRAY | VT_VARIANT;
    V_ARRAY(result) = psa;
    return S_OK;
}

/* The object of Exotic(5): it has IUnknown only. */
typedef struct PlainObj {
    IUnknown unk;       /* first member, as in TestObj */
    LONG     refs;
} PlainObj;

static HRESULT STDMETHODCALLTYPE plain_QueryInterface(IUnknown *This,
                                                      REFIID riid, void **out)
{
    if (!out) {
        return E_POINTER;
    }
    if (IsEqualIID(riid, &IID_IUnknown)) {
        *out = This;
        This->lpVtbl->AddRef(This);
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

static ULONG STDMETHODCALLTYPE plain_AddRef(IUnknown *This)
{
    PlainObj *obj = (PlainObj *)This;

    return (ULONG)++obj->refs;
}

static ULONG STDMETHODCALLTYPE plain_Release(IUnknown *This)
{
    PlainObj *obj = (PlainObj *)This;
    LONG refs = --obj->refs;

    if (refs == 0) {
        HeapFree(GetProcessHeap(), 0, obj);
        g_testobj_count--;
#ifndef TESTOBJ_DLL
        testobj_released();
#endif
    }
    return (ULONG)refs;
}

static IUnknownVtbl s_plain_vtbl = {
    plain_QueryInterface,
    plain_AddRef,
    plain_Release
};

/* Returns a new object with one reference and IUnknown only, or NULL. */
static IUnknown *plain_create(void)
{
    PlainObj *obj;

    obj = (PlainObj *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                                sizeof(*obj));
    if (!obj) {
        return NULL;
    }
    obj->unk.lpVtbl = &s_plain_vtbl;
    obj->refs = 1;
    g_testobj_count++;
    return &obj->unk;
}

/* Exotic(kind): see the comment at the top of the file. */
static HRESULT make_exotic(long kind, VARIANT *result)
{
    IUnknown *unk;

    switch (kind) {
    case 1:
        V_VT(result) = VT_UI2;
        V_UI2(result) = 65535;
        return S_OK;
    case 2:
        V_VT(result) = VT_UI4;
        V_UI4(result) = 4000000000UL;
        return S_OK;
    case 3:
        V_VT(result) = VT_I1;
        V_I1(result) = -5;
        return S_OK;
    case 4:
        unk = (IUnknown *)testobj_create();
        if (!unk) {
            return E_OUTOFMEMORY;
        }
        V_UNKNOWN(result) = unk;
        V_VT(result) = VT_UNKNOWN;
        return S_OK;
    case 5:
        unk = plain_create();
        if (!unk) {
            return E_OUTOFMEMORY;
        }
        V_UNKNOWN(result) = unk;
        V_VT(result) = VT_UNKNOWN;
        return S_OK;
    case 6:
        V_UNKNOWN(result) = NULL;
        V_VT(result) = VT_UNKNOWN;
        return S_OK;
    case 7:
        V_DISPATCH(result) = NULL;
        V_VT(result) = VT_DISPATCH;
        return S_OK;
    case 8:
        V_I4REF(result) = &s_exotic_long;
        V_VT(result) = VT_BYREF | VT_I4;
        return S_OK;
    case 9:
        memset(result, 0, sizeof(*result));
        V_VT(result) = 29;      /* VT_USERDEFINED */
        return S_OK;
    default:
        return E_INVALIDARG;
    }
}

/* ---- type information ---------------------------------------------- */

/*
 * Loads the type information of the dispinterface from the registered type
 * library. Fails when MODALSRV.EXE /regserver has not registered it.
 */
static HRESULT load_typeinfo(ITypeInfo **out)
{
    ITypeLib *lib;
    HRESULT hr;

    *out = NULL;
    hr = LoadRegTypeLib(&LIBID_Mcp9xTest, 1, 0, 0, &lib);
    if (FAILED(hr)) {
        return hr;
    }
    hr = lib->lpVtbl->GetTypeInfoOfGuid(lib, &DIID_ITestObj, out);
    lib->lpVtbl->Release(lib);
    return hr;
}

/* ---- the object ---------------------------------------------------- */

static HRESULT STDMETHODCALLTYPE obj_QueryInterface(IDispatch *This,
                                                    REFIID riid, void **out)
{
    if (!out) {
        return E_POINTER;
    }
    if (IsEqualIID(riid, &IID_IUnknown) || IsEqualIID(riid, &IID_IDispatch) ||
        IsEqualIID(riid, &DIID_ITestObj)) {
        *out = This;
        This->lpVtbl->AddRef(This);
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

static ULONG STDMETHODCALLTYPE obj_AddRef(IDispatch *This)
{
    TestObj *obj = (TestObj *)This;

    return (ULONG)++obj->refs;
}

static ULONG STDMETHODCALLTYPE obj_Release(IDispatch *This)
{
    TestObj *obj = (TestObj *)This;
    LONG refs = --obj->refs;

    if (refs == 0) {
        if (obj->linger) {
            Sleep(obj->linger);
        }
        VariantClear(&obj->value);
        VariantClear(&obj->tag);
        HeapFree(GetProcessHeap(), 0, obj);
        g_testobj_count--;
#ifndef TESTOBJ_DLL
        testobj_released();
#endif
    }
    return (ULONG)refs;
}

/* The count is 1 when the type library can be loaded, otherwise 0. */
static HRESULT STDMETHODCALLTYPE obj_GetTypeInfoCount(IDispatch *This,
                                                      UINT *count)
{
    ITypeInfo *info;

    (void)This;
    if (!count) {
        return E_POINTER;
    }
    *count = 0;
    if (SUCCEEDED(load_typeinfo(&info))) {
        info->lpVtbl->Release(info);
        *count = 1;
    }
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE obj_GetTypeInfo(IDispatch *This, UINT index,
                                                 LCID lcid, ITypeInfo **out)
{
    (void)This;
    (void)lcid;
    if (!out) {
        return E_POINTER;
    }
    *out = NULL;
    if (index != 0) {
        return DISP_E_BADINDEX;
    }
    return load_typeinfo(out);
}

/* Looks the member up in the tables; returns DISPID_UNKNOWN when absent. */
static DISPID find_member(const char *name)
{
    UINT k;

    for (k = 0; k < g_testobj_nfuncs; k++) {
        if (lstrcmpiA(name, g_testobj_funcs[k].name) == 0) {
            return g_testobj_funcs[k].id;
        }
    }
    for (k = 0; k < g_testobj_nvars; k++) {
        if (lstrcmpiA(name, g_testobj_vars[k].name) == 0) {
            return g_testobj_vars[k].id;
        }
    }
    return DISPID_UNKNOWN;
}

/*
 * names[0] is the name of a member. The further names are names of
 * parameters; no member here has named parameters, so each of them gets
 * DISPID_UNKNOWN.
 */
static HRESULT STDMETHODCALLTYPE obj_GetIDsOfNames(IDispatch *This,
                                                   REFIID riid,
                                                   LPOLESTR *names,
                                                   UINT count, LCID lcid,
                                                   DISPID *ids)
{
    char name[32];
    HRESULT hr = S_OK;
    UINT i;

    (void)This;
    (void)lcid;
    if (!IsEqualIID(riid, &IID_NULL)) {
        return DISP_E_UNKNOWNINTERFACE;
    }
    if (!names || !ids) {
        return E_INVALIDARG;
    }
    for (i = 0; i < count; i++) {
        ids[i] = DISPID_UNKNOWN;
        /* lstrcmpiW is a stub on Windows 95: the name is compared as an
           ANSI string. A name that does not fit the buffer is longer than
           every member name. */
        if (i == 0 && names[0] &&
            WideCharToMultiByte(CP_ACP, 0, names[0], -1, name, sizeof(name),
                                NULL, NULL)) {
            ids[0] = find_member(name);
        }
        if (ids[i] == DISPID_UNKNOWN) {
            hr = DISP_E_UNKNOWNNAME;
        }
    }
    return hr;
}

/* Calls of the members that are only methods (and Counter). */
static HRESULT invoke_method(TestObj *obj, DISPID id, WORD flags,
                             const DISPPARAMS *params, VARIANT *result,
                             EXCEPINFO *excep, UINT *arg_err)
{
    VARIANT num;
    UINT lo;
    UINT hi;
    long a;
    long b;
    long c;
    long d;
    HRESULT hr;

    switch (id) {
    case DISPID_ECHO:
    case DISPID_SHOWMODAL:
    case DISPID_SLEEP:
    case DISPID_MAKEOBJECTS:
    case DISPID_EXOTIC:
    case DISPID_LINGER:
    case DISPID_DESCRIBE:
    case DISPID_MAKENESTED:
    case DISPID_MAKEGRID:
        lo = hi = 1;
        break;
    case DISPID_MAKETYPED:
        lo = 2;
        hi = 4;
        break;
    case DISPID_MAKEMIXED:
        lo = 3;
        hi = 4;
        break;
    case DISPID_COUNTER:
    case DISPID_HIDDEN:
    case DISPID_BASERELEASE:
    case DISPID_CRASH:
    case DISPID_QUIT:
        lo = hi = 0;
        break;
    case DISPID_RAISE:
        lo = 2;
        hi = 3;
        break;
    case DISPID_CHILD:
        lo = 0;
        hi = 1;
        break;
    case DISPID_OPT:
    case DISPID_REJECT:
        lo = 1;
        hi = 2;
        break;
    case DISPID_MAKEARRAY:
        lo = hi = 2;
        break;
    default:
        return DISP_E_MEMBERNOTFOUND;
    }
    /* Counter can also be read as a property. */
    if (!(flags & DISPATCH_METHOD) &&
        !(id == DISPID_COUNTER && (flags & DISPATCH_PROPERTYGET))) {
        return DISP_E_MEMBERNOTFOUND;
    }
    if (params->cNamedArgs != 0) {
        return DISP_E_NONAMEDARGS;
    }
    if (params->cArgs < lo || params->cArgs > hi) {
        return DISP_E_BADPARAMCOUNT;
    }

    switch (id) {
    case DISPID_ECHO:
        /* VariantCopyInd gives the value also for an argument that was
           passed by reference. */
        if (result) {
            return VariantCopyInd(result, &params->rgvarg[0]);
        }
        return S_OK;
    case DISPID_SHOWMODAL:
        return show_modal(&params->rgvarg[0], result, arg_err);
    case DISPID_SLEEP:
        VariantInit(&num);
        hr = VariantChangeType(&num, &params->rgvarg[0], 0, VT_I4);
        if (FAILED(hr)) {
            if (arg_err) {
                *arg_err = 0;
            }
            return hr;
        }
        if (V_I4(&num) < 0) {
            return E_INVALIDARG;
        }
        Sleep((DWORD)V_I4(&num));
        return S_OK;
    case DISPID_COUNTER:
        obj->counter++;
        if (result) {
            V_VT(result) = VT_I4;
            V_I4(result) = obj->counter;
        }
        return S_OK;
    case DISPID_RAISE:
        return do_raise(params, excep, arg_err);
    case DISPID_CHILD:
        if (params->cArgs == 1 && !is_missing(arg_at(params, 0))) {
            hr = arg_long(params, 0, &a, arg_err);
            if (FAILED(hr)) {
                return hr;
            }
            if (a < 0) {
                return E_INVALIDARG;
            }
            Sleep((DWORD)a);
        }
        if (result) {
            V_DISPATCH(result) = testobj_create();
            if (!V_DISPATCH(result)) {
                return E_OUTOFMEMORY;
            }
            V_VT(result) = VT_DISPATCH;
        }
        return S_OK;
    case DISPID_OPT:
        return do_opt(params, result);
    case DISPID_MAKEARRAY:
        hr = arg_long(params, 0, &a, arg_err);
        if (SUCCEEDED(hr)) {
            hr = arg_long(params, 1, &b, arg_err);
        }
        if (FAILED(hr)) {
            return hr;
        }
        return make_array(a, b, result);
    case DISPID_MAKEOBJECTS:
        hr = arg_long(params, 0, &a, arg_err);
        if (FAILED(hr)) {
            return hr;
        }
        return make_objects(a, result);
    case DISPID_DESCRIBE:
        return describe(&params->rgvarg[0], result);
    case DISPID_MAKENESTED:
    case DISPID_MAKEGRID:
        hr = arg_long(params, 0, &a, arg_err);
        if (FAILED(hr)) {
            return hr;
        }
        return id == DISPID_MAKENESTED ? make_nested(a, result) : make_grid(a, result);
    case DISPID_MAKETYPED:
        hr = arg_long(params, 0, &a, arg_err);
        if (SUCCEEDED(hr)) {
            hr = arg_long(params, 1, &b, arg_err);
        }
        if (FAILED(hr)) {
            return hr;
        }
        c = 0;
        if (params->cArgs >= 3 && !is_missing(arg_at(params, 2))) {
            hr = arg_long(params, 2, &c, arg_err);
            if (FAILED(hr)) {
                return hr;
            }
        }
        d = 0;
        if (params->cArgs == 4 && !is_missing(arg_at(params, 3))) {
            hr = arg_long(params, 3, &d, arg_err);
            if (FAILED(hr)) {
                return hr;
            }
        }
        return make_typed(a, b, c, d, result);
    case DISPID_MAKEMIXED:
        hr = arg_long(params, 0, &a, arg_err);
        if (SUCCEEDED(hr)) {
            hr = arg_long(params, 1, &b, arg_err);
        }
        if (SUCCEEDED(hr)) {
            hr = arg_long(params, 2, &c, arg_err);
        }
        if (FAILED(hr)) {
            return hr;
        }
        if (params->cArgs == 4 && !is_missing(arg_at(params, 3))) {
            long ms;

            hr = arg_long(params, 3, &ms, arg_err);
            if (FAILED(hr)) {
                return hr;
            }
            if (ms < 0) {
                return E_INVALIDARG;
            }
            Sleep((DWORD)ms);
        }
        return make_mixed(a, b, c, result);
    case DISPID_REJECT:
        hr = arg_long(params, 0, &a, arg_err);
        if (FAILED(hr)) {
            return hr;
        }
        b = 0;
        if (params->cArgs == 2 && !is_missing(arg_at(params, 1))) {
            hr = arg_long(params, 1, &b, arg_err);
            if (FAILED(hr)) {
                return hr;
            }
        }
        if (a < 0 || (b != 0 && b != 1)) {
            return E_INVALIDARG;
        }
#ifdef TESTOBJ_DLL
        return E_NOTIMPL;
#else
        testobj_reject((DWORD)a, b);
        return S_OK;
#endif
    case DISPID_EXOTIC:
        hr = arg_long(params, 0, &a, arg_err);
        if (FAILED(hr)) {
            return hr;
        }
        if (!result) {
            return S_OK;
        }
        return make_exotic(a, result);
    case DISPID_LINGER:
        hr = arg_long(params, 0, &a, arg_err);
        if (FAILED(hr)) {
            return hr;
        }
        if (a < 0) {
            return E_INVALIDARG;
        }
        obj->linger = (DWORD)a;
        return S_OK;
    case DISPID_HIDDEN:
    case DISPID_BASERELEASE:
        if (result) {
            V_VT(result) = VT_I4;
            V_I4(result) = id == DISPID_HIDDEN ? 7 : 8;
        }
        return S_OK;
    case DISPID_CRASH:
        {
            volatile int *volatile null_ptr = NULL;

            /* The crash is the purpose of Crash. */
            /* cppcheck-suppress nullPointer */
            *null_ptr = 1;
        }
        return S_OK;
    default:    /* DISPID_QUIT */
#ifndef TESTOBJ_DLL
        testobj_quit();
#endif
        return S_OK;
    }
}

static HRESULT STDMETHODCALLTYPE obj_Invoke(IDispatch *This, DISPID id,
                                            REFIID riid, LCID lcid,
                                            WORD flags, DISPPARAMS *params,
                                            VARIANT *result,
                                            EXCEPINFO *excep, UINT *arg_err)
{
    TestObj *obj = (TestObj *)This;

    (void)lcid;
    if (!IsEqualIID(riid, &IID_NULL)) {
        return DISP_E_UNKNOWNINTERFACE;
    }
    if (!params) {
        return E_INVALIDARG;
    }
    if (result) {
        VariantInit(result);
    }

    switch (id) {
    case DISPID_VALUEPROP:
        return slot_access(obj, &obj->value, TRUE, flags, params, result,
                           arg_err);
    case DISPID_TAG:
        return slot_access(obj, &obj->tag, FALSE, flags, params, result,
                           arg_err);
    case DISPID_LASTPUT:
    case DISPID_PROCESSID:
    case DISPID_THREADID:
        /* Read-only properties of type VT_I4. */
        if (!(flags & DISPATCH_PROPERTYGET)) {
            return DISP_E_MEMBERNOTFOUND;
        }
        if (params->cNamedArgs != 0 || params->cArgs != 0) {
            return DISP_E_BADPARAMCOUNT;
        }
        if (result) {
            V_VT(result) = VT_I4;
            if (id == DISPID_LASTPUT) {
                V_I4(result) = obj->last_put;
            } else if (id == DISPID_PROCESSID) {
                V_I4(result) = (LONG)GetCurrentProcessId();
            } else {
                V_I4(result) = (LONG)GetCurrentThreadId();
            }
        }
        return S_OK;
    default:
        return invoke_method(obj, id, flags, params, result, excep, arg_err);
    }
}

static IDispatchVtbl s_obj_vtbl = {
    obj_QueryInterface,
    obj_AddRef,
    obj_Release,
    obj_GetTypeInfoCount,
    obj_GetTypeInfo,
    obj_GetIDsOfNames,
    obj_Invoke
};

IDispatch *testobj_create(void)
{
    TestObj *obj;

    obj = (TestObj *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                               sizeof(*obj));
    if (!obj) {
        return NULL;
    }
    obj->disp.lpVtbl = &s_obj_vtbl;
    obj->refs = 1;
    VariantInit(&obj->value);
    VariantInit(&obj->tag);
    g_testobj_count++;
    return &obj->disp;
}

/* IClassFactory::CreateInstance of both servers. */
HRESULT testobj_create_instance(IUnknown *outer, REFIID riid, void **out)
{
    IDispatch *disp;
    HRESULT hr;

    if (!out) {
        return E_POINTER;
    }
    *out = NULL;
    if (outer) {
        return CLASS_E_NOAGGREGATION;
    }
    disp = testobj_create();
    if (!disp) {
        return E_OUTOFMEMORY;
    }
    hr = obj_QueryInterface(disp, riid, out);
    /* Leaves the reference of *out; without it the object is freed here. */
    obj_Release(disp);
    return hr;
}
