/*
 * MODALSRV - out-of-process OLE Automation server with a method that
 * returns only after a message box is closed.
 *
 * Usage: MODALSRV.EXE /regserver     write the registry entries, then end
 *        MODALSRV.EXE /unregserver   remove the registry entries, then end
 *        MODALSRV.EXE [-Embedding]   serve objects (OLE starts the server
 *                                    this way for a client)
 *
 * The class has the ProgID MCP9X.ModalSrv and the CLSID of modalsrv.h.
 * /regserver writes the default values of these keys under
 * HKEY_CLASSES_ROOT, /unregserver deletes the keys:
 *   MCP9X.ModalSrv                  a description of the class
 *   MCP9X.ModalSrv\CLSID            the CLSID as a string
 *   CLSID\{...}                     the same description
 *   CLSID\{...}\LocalServer32       the full path of this EXE in its
 *                                   short (8.3) form
 *   CLSID\{...}\ProgID              MCP9X.ModalSrv
 * The exit code of both is 0 on success and 1 on failure.
 *
 * When it serves objects the program has no window of its own. It ends
 * when the last object is released and no IClassFactory::LockServer lock
 * is held. A server that was started by hand and from which no client
 * ever takes an object does not end.
 *
 * An object implements IDispatch only, without type information. The
 * names are compared without case:
 *   Echo(value)      returns the argument unchanged.
 *   ShowModal(text)  shows a message box with the text, the caption
 *                    MODALSRV and the buttons OK and Cancel. Returns the
 *                    id of the pressed button (1 = OK, 2 = Cancel) as
 *                    VT_I4 after the box is closed.
 *   Sleep(ms)        sleeps for ms milliseconds and returns no value.
 *   Counter          method without arguments, also readable as a
 *                    property: returns as VT_I4 the number of Counter
 *                    calls on this object, this call included (1, 2, ...).
 *
 * The program is written for Windows 95 retail (OLE 2 without DCOM95): it
 * calls CoInitialize, not CoInitializeEx, and the ANSI functions of
 * KERNEL32, USER32 and ADVAPI32. Only the strings of OLE are wide; they
 * are converted with WideCharToMultiByte.
 */
/* The Open Watcom <oaidl.h> gives the unions of VARIANT the names n1, n2
   and n3 when it is compiled as C, but the V_VT, V_I4 and V_BSTR macros of
   <oleauto.h> use these names only when NONAMELESSUNION is defined. */
#define NONAMELESSUNION
#include <windows.h>
#include <ole2.h>
#include <oleauto.h>
#include <initguid.h>
#include "modalsrv.h"

#define SERVER_DESC     "MCP9X modal test server"
#define BOX_CAPTION     "MODALSRV"

#define DISPID_ECHO         1
#define DISPID_SHOWMODAL    2
#define DISPID_SLEEP        3
#define DISPID_COUNTER      4

typedef struct ModalObj {
    IDispatch disp;     /* first member: an IDispatch pointer of an object
                           is also the pointer to its ModalObj */
    LONG      refs;
    LONG      counter;  /* number of Counter calls so far */
} ModalObj;

static const struct {
    const char *name;
    DISPID      id;
} s_members[] = {
    { "Echo",      DISPID_ECHO },
    { "ShowModal", DISPID_SHOWMODAL },
    { "Sleep",     DISPID_SLEEP },
    { "Counter",   DISPID_COUNTER }
};

/*
 * OLE delivers every call to the thread that called CoInitialize, through
 * the message loop of that thread, so the counts need no interlocked
 * access.
 */
static LONG s_objects;  /* objects that exist */
static LONG s_locks;    /* LockServer(TRUE) calls not yet undone */

/* Ends the message loop when no object exists and no lock is held. */
static void quit_if_unused(void)
{
    if (s_objects == 0 && s_locks == 0) {
        PostQuitMessage(0);
    }
}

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

/* ---- the object ---------------------------------------------------- */

static HRESULT STDMETHODCALLTYPE obj_QueryInterface(IDispatch *This,
                                                    REFIID riid, void **out)
{
    if (!out) {
        return E_POINTER;
    }
    if (IsEqualIID(riid, &IID_IUnknown) || IsEqualIID(riid, &IID_IDispatch)) {
        *out = This;
        This->lpVtbl->AddRef(This);
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

static ULONG STDMETHODCALLTYPE obj_AddRef(IDispatch *This)
{
    ModalObj *obj = (ModalObj *)This;

    return (ULONG)++obj->refs;
}

static ULONG STDMETHODCALLTYPE obj_Release(IDispatch *This)
{
    ModalObj *obj = (ModalObj *)This;
    LONG refs = --obj->refs;

    if (refs == 0) {
        HeapFree(GetProcessHeap(), 0, obj);
        s_objects--;
        quit_if_unused();
    }
    return (ULONG)refs;
}

static HRESULT STDMETHODCALLTYPE obj_GetTypeInfoCount(IDispatch *This,
                                                      UINT *count)
{
    (void)This;
    if (!count) {
        return E_POINTER;
    }
    *count = 0;
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE obj_GetTypeInfo(IDispatch *This, UINT index,
                                                 LCID lcid, ITypeInfo **out)
{
    (void)This;
    (void)index;
    (void)lcid;
    if (out) {
        *out = NULL;
    }
    return E_NOTIMPL;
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
    UINT k;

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
            for (k = 0; k < sizeof(s_members) / sizeof(s_members[0]); k++) {
                if (lstrcmpiA(name, s_members[k].name) == 0) {
                    ids[0] = s_members[k].id;
                    break;
                }
            }
        }
        if (ids[i] == DISPID_UNKNOWN) {
            hr = DISP_E_UNKNOWNNAME;
        }
    }
    return hr;
}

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

static HRESULT STDMETHODCALLTYPE obj_Invoke(IDispatch *This, DISPID id,
                                            REFIID riid, LCID lcid,
                                            WORD flags, DISPPARAMS *params,
                                            VARIANT *result,
                                            EXCEPINFO *excep, UINT *arg_err)
{
    ModalObj *obj = (ModalObj *)This;
    VARIANT num;
    HRESULT hr;
    UINT want;

    (void)lcid;
    (void)excep;
    if (!IsEqualIID(riid, &IID_NULL)) {
        return DISP_E_UNKNOWNINTERFACE;
    }
    if (!params) {
        return E_INVALIDARG;
    }
    if (result) {
        VariantInit(result);
    }

    /* Every member is a method; Counter can also be read as a property. */
    switch (id) {
    case DISPID_ECHO:
    case DISPID_SHOWMODAL:
    case DISPID_SLEEP:
        if (!(flags & DISPATCH_METHOD)) {
            return DISP_E_MEMBERNOTFOUND;
        }
        want = 1;
        break;
    case DISPID_COUNTER:
        if (!(flags & (DISPATCH_METHOD | DISPATCH_PROPERTYGET))) {
            return DISP_E_MEMBERNOTFOUND;
        }
        want = 0;
        break;
    default:
        return DISP_E_MEMBERNOTFOUND;
    }
    if (params->cNamedArgs != 0) {
        return DISP_E_NONAMEDARGS;
    }
    if (params->cArgs != want) {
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
    default:    /* DISPID_COUNTER */
        obj->counter++;
        if (result) {
            V_VT(result) = VT_I4;
            V_I4(result) = obj->counter;
        }
        return S_OK;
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

/* ---- the class object ---------------------------------------------- */

static HRESULT STDMETHODCALLTYPE cf_QueryInterface(IClassFactory *This,
                                                   REFIID riid, void **out)
{
    if (!out) {
        return E_POINTER;
    }
    if (IsEqualIID(riid, &IID_IUnknown) ||
        IsEqualIID(riid, &IID_IClassFactory)) {
        *out = This;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

/*
 * The class object is a static variable, so it has no reference count.
 * Its references do not keep the server running: OLE holds references to
 * it from CoRegisterClassObject until CoRevokeClassObject, and the server
 * calls CoRevokeClassObject only after the message loop has ended.
 */
static ULONG STDMETHODCALLTYPE cf_AddRef(IClassFactory *This)
{
    (void)This;
    return 2;
}

static ULONG STDMETHODCALLTYPE cf_Release(IClassFactory *This)
{
    (void)This;
    return 1;
}

static HRESULT STDMETHODCALLTYPE cf_CreateInstance(IClassFactory *This,
                                                   IUnknown *outer,
                                                   REFIID riid, void **out)
{
    ModalObj *obj;
    HRESULT hr;

    (void)This;
    if (!out) {
        return E_POINTER;
    }
    *out = NULL;
    if (outer) {
        return CLASS_E_NOAGGREGATION;
    }
    obj = (ModalObj *)HeapAlloc(GetProcessHeap(), 0, sizeof(*obj));
    if (!obj) {
        return E_OUTOFMEMORY;
    }
    obj->disp.lpVtbl = &s_obj_vtbl;
    obj->refs = 1;
    obj->counter = 0;
    s_objects++;
    hr = obj_QueryInterface(&obj->disp, riid, out);
    /* Leaves the reference of *out; without it the object is freed here. */
    obj_Release(&obj->disp);
    /* cppcheck-suppress memleak */
    return hr;
}

static HRESULT STDMETHODCALLTYPE cf_LockServer(IClassFactory *This, BOOL lock)
{
    (void)This;
    if (lock) {
        s_locks++;
    } else if (s_locks > 0) {
        s_locks--;
        quit_if_unused();
    }
    return S_OK;
}

static IClassFactoryVtbl s_cf_vtbl = {
    cf_QueryInterface,
    cf_AddRef,
    cf_Release,
    cf_CreateInstance,
    cf_LockServer
};

static IClassFactory s_factory = { &s_cf_vtbl };

/* ---- registry ------------------------------------------------------ */

/* Writes the CLSID in the form {XXXXXXXX-XXXX-...} to out as ANSI text. */
static BOOL clsid_string(char *out, int size)
{
    OLECHAR wide[40];

    if (!StringFromGUID2(&CLSID_ModalSrv, wide, 40)) {
        return FALSE;
    }
    return WideCharToMultiByte(CP_ACP, 0, wide, -1, out, size,
                               NULL, NULL) != 0;
}

/* Sets the default value of the key HKEY_CLASSES_ROOT\key. */
static BOOL set_key(const char *key, const char *value)
{
    HKEY h;
    DWORD created;
    LONG rc;

    if (RegCreateKeyExA(HKEY_CLASSES_ROOT, key, 0, "",
                        REG_OPTION_NON_VOLATILE, KEY_WRITE, NULL, &h,
                        &created) != ERROR_SUCCESS) {
        return FALSE;
    }
    rc = RegSetValueExA(h, NULL, 0, REG_SZ, (const BYTE *)value,
                        (DWORD)lstrlenA(value) + 1);
    RegCloseKey(h);
    return rc == ERROR_SUCCESS;
}

/* Deletes HKEY_CLASSES_ROOT\key; a key that does not exist is no error. */
static BOOL delete_key(const char *key)
{
    LONG rc = RegDeleteKeyA(HKEY_CLASSES_ROOT, key);

    return rc == ERROR_SUCCESS || rc == ERROR_FILE_NOT_FOUND;
}

static int register_server(void)
{
    char clsid[40];
    char path[MAX_PATH];
    char short_path[MAX_PATH];
    char key[128];
    DWORD n;

    if (!clsid_string(clsid, sizeof(clsid))) {
        return 1;
    }
    n = GetModuleFileNameA(NULL, path, sizeof(path));
    if (n == 0 || n >= sizeof(path)) {
        return 1;
    }
    /* The short form of the path has no space. OLE starts the server with
       a command line that begins with the registered value, and an OLE
       version that does not put the value in quotation marks cannot
       start a program whose path has a space. */
    n = GetShortPathNameA(path, short_path, sizeof(short_path));
    if (n == 0 || n >= sizeof(short_path)) {
        lstrcpyA(short_path, path);
    }

    if (!set_key(MODALSRV_PROGID_A, SERVER_DESC) ||
        !set_key(MODALSRV_PROGID_A "\\CLSID", clsid)) {
        return 1;
    }
    wsprintfA(key, "CLSID\\%s", clsid);
    if (!set_key(key, SERVER_DESC)) {
        return 1;
    }
    wsprintfA(key, "CLSID\\%s\\LocalServer32", clsid);
    if (!set_key(key, short_path)) {
        return 1;
    }
    wsprintfA(key, "CLSID\\%s\\ProgID", clsid);
    if (!set_key(key, MODALSRV_PROGID_A)) {
        return 1;
    }
    return 0;
}

/*
 * RegDeleteKeyA of Windows NT does not delete a key that has subkeys, so
 * the subkeys are deleted before their parent.
 */
static int unregister_server(void)
{
    char clsid[40];
    char key[128];
    BOOL ok = TRUE;

    if (!clsid_string(clsid, sizeof(clsid))) {
        return 1;
    }
    wsprintfA(key, "CLSID\\%s\\LocalServer32", clsid);
    ok = delete_key(key) && ok;
    wsprintfA(key, "CLSID\\%s\\ProgID", clsid);
    ok = delete_key(key) && ok;
    wsprintfA(key, "CLSID\\%s", clsid);
    ok = delete_key(key) && ok;
    ok = delete_key(MODALSRV_PROGID_A "\\CLSID") && ok;
    ok = delete_key(MODALSRV_PROGID_A) && ok;
    return ok ? 0 : 1;
}

/* ---- program ------------------------------------------------------- */

/*
 * Returns TRUE when a word of the command line is the switch name,
 * written as /name or -name in upper or lower case.
 */
static BOOL has_switch(const char *cmd, const char *name)
{
    char word[32];
    int n;

    while (*cmd) {
        while (*cmd == ' ' || *cmd == '\t') {
            cmd++;
        }
        n = 0;
        while (*cmd && *cmd != ' ' && *cmd != '\t') {
            if (n < (int)sizeof(word) - 1) {
                word[n++] = *cmd;
            }
            cmd++;
        }
        word[n] = '\0';
        if ((word[0] == '/' || word[0] == '-') &&
            lstrcmpiA(word + 1, name) == 0) {
            return TRUE;
        }
    }
    return FALSE;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    DWORD reg;
    MSG msg;

    (void)inst;
    (void)prev;
    (void)show;
    if (has_switch(cmd, "regserver")) {
        return register_server();
    }
    if (has_switch(cmd, "unregserver")) {
        return unregister_server();
    }

    if (FAILED(CoInitialize(NULL))) {
        return 1;
    }
    if (FAILED(CoRegisterClassObject(&CLSID_ModalSrv, (IUnknown *)&s_factory,
                                     CLSCTX_LOCAL_SERVER, REGCLS_MULTIPLEUSE,
                                     &reg))) {
        CoUninitialize();
        return 1;
    }
    /* OLE delivers the calls of the clients through this loop. It ends
       with the WM_QUIT message of quit_if_unused. */
    while (GetMessageA(&msg, NULL, 0, 0)) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    CoRevokeClassObject(reg);
    CoUninitialize();
    return 0;
}
