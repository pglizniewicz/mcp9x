/*
 * MODALSRV - out-of-process OLE Automation server whose test object has a
 * method that returns only after a message box is closed. The object
 * (testobj.c) is the same as that of the in-process server TESTSRV.DLL
 * (testsrv.c); this file has the class factory, the registration and the
 * life cycle of the local server.
 *
 * Usage: MODALSRV.EXE /regserver     write the registry entries and the
 *                                    type library, then end
 *        MODALSRV.EXE /unregserver   remove them, then end
 *        MODALSRV.EXE [-Embedding]   serve objects (OLE starts the server
 *                                    this way for a client)
 *        MODALSRV.EXE /active        serve objects, and keep one object
 *                                    registered as the active object of
 *                                    the class (see below)
 *
 * The class has the ProgID MCP9X.ModalSrv and the CLSID of modalsrv.h.
 * /regserver writes the default values of these keys under
 * HKEY_CLASSES_ROOT, /unregserver deletes the keys with their subkeys:
 *   MCP9X.ModalSrv                  a description of the class
 *   MCP9X.ModalSrv\CLSID            the CLSID as a string
 *   CLSID\{...}                     the same description
 *   CLSID\{...}\LocalServer32       the full path of this EXE in its
 *                                   short (8.3) form
 *   CLSID\{...}\ProgID              MCP9X.ModalSrv
 * When TESTSRV.DLL lies in the directory of this EXE, /regserver also
 * registers the in-process class MCP9X.TestSrv in the same way, with
 * CLSID\{...}\InprocServer32 = the short path of the DLL. The keys are
 * written by this program because Windows 95 retail has no REGSVR32.
 *
 * /regserver also writes the type library MODALSRV.TLB in the directory of
 * this EXE and registers it (LIBID of modalsrv.h, version 1.0, language
 * neutral). The library describes the dispinterface of the object. It is
 * made with CreateTypeLib, because no type library compiler is needed on
 * the test systems. /unregserver deletes the registry keys
 * TypeLib\{LIBID} and Interface\{DIID} with their subkeys, and the file.
 * The exit code of both is 0 on success and 1 on failure.
 *
 * When it serves objects the program has no window of its own. It ends
 * when the last object is released and no IClassFactory::LockServer lock
 * is held. A server that was started by hand and from which no client
 * ever takes an object does not end.
 *
 * With /active the server creates one object after it has registered its
 * class object, and registers the object in the running object table with
 * RegisterActiveObject (strong registration) under the CLSID of the class.
 * A client gets the object with GetActiveObject. The registration holds a
 * reference, so the server runs until the object method Quit has revoked
 * the registration and the last object is released.
 *
 * The members of the object are described in testobj.c. This program
 * gives it three functions: testobj_released ends the message loop when no
 * object is left, testobj_reject sets the window in which the message
 * filter of the server rejects incoming calls, and testobj_quit revokes
 * the active-object registration. The message filter is registered with
 * CoRegisterMessageFilter after CoInitialize. It answers the top-level
 * calls that arrive in the window of Reject with SERVERCALL_RETRYLATER or
 * SERVERCALL_REJECTED, and every other call with SERVERCALL_ISHANDLED.
 *
 * The program is written for Windows 95 retail (OLE 2 without DCOM95): it
 * calls CoInitialize, not CoInitializeEx, and the ANSI functions of
 * KERNEL32, USER32 and ADVAPI32. Only the strings of OLE are wide.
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
#include <initguid.h>
#include "modalsrv.h"
#include "testobj.h"

#define SERVER_DESC     "MCP9X modal test server"
#define TESTSRV_DESC    "MCP9X in-process test server"
#define TLB_NAME        "MODALSRV.TLB"
#define DLL_NAME        "TESTSRV.DLL"

/*
 * OLE delivers every call to the thread that called CoInitialize, through
 * the message loop of that thread, so the counts need no interlocked
 * access.
 */
static LONG  s_locks;       /* LockServer(TRUE) calls not yet undone */
static DWORD s_active_reg;  /* RegisterActiveObject cookie, 0 = none */

/* The window of Reject: starts at s_reject_start, lasts s_reject_ms. */
static DWORD s_reject_start;
static DWORD s_reject_ms;
static long  s_reject_mode;

/* Ends the message loop when no object exists and no lock is held. */
static void quit_if_unused(void)
{
    if (g_testobj_count == 0 && s_locks == 0) {
        PostQuitMessage(0);
    }
}

/* ---- functions for the object -------------------------------------- */

void testobj_released(void)
{
    quit_if_unused();
}

void testobj_reject(DWORD ms, long mode)
{
    s_reject_start = GetTickCount();
    s_reject_ms = ms;
    s_reject_mode = mode;
}

void testobj_quit(void)
{
    DWORD reg = s_active_reg;

    if (reg) {
        s_active_reg = 0;
        RevokeActiveObject(reg, NULL);
    }
}

/* ---- the message filter -------------------------------------------- */

static HRESULT STDMETHODCALLTYPE mf_QueryInterface(IMessageFilter *This,
                                                   REFIID riid, void **out)
{
    if (!out) {
        return E_POINTER;
    }
    if (IsEqualIID(riid, &IID_IUnknown) ||
        IsEqualIID(riid, &IID_IMessageFilter)) {
        *out = This;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

/* The filter is a static variable, so it has no reference count. */
static ULONG STDMETHODCALLTYPE mf_AddRef(IMessageFilter *This)
{
    (void)This;
    return 2;
}

static ULONG STDMETHODCALLTYPE mf_Release(IMessageFilter *This)
{
    (void)This;
    return 1;
}

static DWORD STDMETHODCALLTYPE mf_HandleInComingCall(IMessageFilter *This,
                                                     DWORD call_type,
                                                     HTASK caller,
                                                     DWORD tick,
                                                     LPINTERFACEINFO info)
{
    (void)This;
    (void)caller;
    (void)tick;
    (void)info;
    if (call_type == CALLTYPE_TOPLEVEL && s_reject_ms != 0 &&
        GetTickCount() - s_reject_start < s_reject_ms) {
        return s_reject_mode == 1 ? SERVERCALL_REJECTED
                                  : SERVERCALL_RETRYLATER;
    }
    return SERVERCALL_ISHANDLED;
}

/* The server makes no outgoing calls; -1 cancels a rejected one. */
static DWORD STDMETHODCALLTYPE mf_RetryRejectedCall(IMessageFilter *This,
                                                    HTASK callee, DWORD tick,
                                                    DWORD reject_type)
{
    (void)This;
    (void)callee;
    (void)tick;
    (void)reject_type;
    return (DWORD)-1;
}

static DWORD STDMETHODCALLTYPE mf_MessagePending(IMessageFilter *This,
                                                 HTASK callee, DWORD tick,
                                                 DWORD pending_type)
{
    (void)This;
    (void)callee;
    (void)tick;
    (void)pending_type;
    return PENDINGMSG_WAITDEFPROCESS;
}

static IMessageFilterVtbl s_mf_vtbl = {
    mf_QueryInterface,
    mf_AddRef,
    mf_Release,
    mf_HandleInComingCall,
    mf_RetryRejectedCall,
    mf_MessagePending
};

static IMessageFilter s_filter = { &s_mf_vtbl };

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
    (void)This;
    return testobj_create_instance(outer, riid, out);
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

/* Writes the GUID in the form {XXXXXXXX-XXXX-...} to out as ANSI text. */
static BOOL guid_string(const GUID *guid, char *out, int size)
{
    OLECHAR wide[40];

    if (!StringFromGUID2(guid, wide, 40)) {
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

/*
 * Deletes HKEY_CLASSES_ROOT\key and all its subkeys; a key that does not
 * exist is no error. RegDeleteKeyA of Windows NT does not delete a key
 * that has subkeys, so the subkeys are deleted before their parent.
 */
static BOOL delete_tree(const char *key)
{
    HKEY h;
    char sub[256];
    char path[512];
    LONG rc;
    BOOL ok = TRUE;

    rc = RegOpenKeyExA(HKEY_CLASSES_ROOT, key, 0,
                       KEY_ENUMERATE_SUB_KEYS | KEY_QUERY_VALUE, &h);
    if (rc == ERROR_FILE_NOT_FOUND) {
        return TRUE;
    }
    if (rc != ERROR_SUCCESS) {
        return FALSE;
    }
    while (ok && RegEnumKeyA(h, 0, sub, sizeof(sub)) == ERROR_SUCCESS) {
        wsprintfA(path, "%s\\%s", key, sub);
        ok = delete_tree(path);
    }
    RegCloseKey(h);
    if (!ok) {
        return FALSE;
    }
    rc = RegDeleteKeyA(HKEY_CLASSES_ROOT, key);
    return rc == ERROR_SUCCESS || rc == ERROR_FILE_NOT_FOUND;
}

/*
 * Writes into out the path of the file name in the directory of this EXE.
 * Returns FALSE when the path does not fit.
 */
static BOOL sibling_path(const char *name, char *out, DWORD size)
{
    DWORD n = GetModuleFileNameA(NULL, out, size);

    if (n == 0 || n >= size) {
        return FALSE;
    }
    while (n > 0 && out[n - 1] != '\\') {
        n--;
    }
    if (n + (DWORD)lstrlenA(name) + 1 > size) {
        return FALSE;
    }
    lstrcpyA(out + n, name);
    return TRUE;
}

/*
 * Writes the keys of one class: the ProgID, the CLSID with its description
 * and ProgID, and the server key (LocalServer32 or InprocServer32) with
 * the path. The short form of the path has no space. OLE starts a local
 * server with a command line that begins with the registered value, and an
 * OLE version that does not put the value in quotation marks cannot start
 * a program whose path has a space.
 */
static BOOL register_class(const char *progid, const GUID *clsid,
                           const char *desc, const char *server_key,
                           const char *path)
{
    char id[40];
    char short_path[MAX_PATH];
    char key[128];
    DWORD n;

    if (!guid_string(clsid, id, sizeof(id))) {
        return FALSE;
    }
    n = GetShortPathNameA(path, short_path, sizeof(short_path));
    if (n == 0 || n >= sizeof(short_path)) {
        lstrcpyA(short_path, path);
    }
    if (!set_key(progid, desc)) {
        return FALSE;
    }
    wsprintfA(key, "%s\\CLSID", progid);
    if (!set_key(key, id)) {
        return FALSE;
    }
    wsprintfA(key, "CLSID\\%s", id);
    if (!set_key(key, desc)) {
        return FALSE;
    }
    wsprintfA(key, "CLSID\\%s\\%s", id, server_key);
    if (!set_key(key, short_path)) {
        return FALSE;
    }
    wsprintfA(key, "CLSID\\%s\\ProgID", id);
    return set_key(key, progid);
}

static BOOL unregister_class(const char *progid, const GUID *clsid)
{
    char id[40];
    char key[128];
    BOOL ok;

    if (!guid_string(clsid, id, sizeof(id))) {
        return FALSE;
    }
    wsprintfA(key, "CLSID\\%s", id);
    ok = delete_tree(key);
    return delete_tree(progid) && ok;
}

/* Converts an ANSI string to the wide string of OLE. */
static BOOL to_wide(const char *s, OLECHAR *out, int size)
{
    return MultiByteToWideChar(CP_ACP, 0, s, -1, out, size) != 0;
}

/*
 * Writes the type library file at path. The library has one dispinterface,
 * with the functions and the variables that the tables of testobj.c list.
 */
static HRESULT build_typelib(const char *path)
{
    OLECHAR wpath[MAX_PATH];
    OLECHAR names[TESTOBJ_MAXPARAMS + 1][32];
    LPOLESTR name_ptrs[TESTOBJ_MAXPARAMS + 1];
    ELEMDESC params[TESTOBJ_MAXPARAMS];
    FUNCDESC fd;
    VARDESC vd;
    ICreateTypeLib *lib = NULL;
    ICreateTypeInfo *info = NULL;
    const TestFunc *f;
    UINT k;
    UINT p;
    HRESULT hr;

    if (!to_wide(path, wpath, MAX_PATH)) {
        return E_FAIL;
    }
    hr = CreateTypeLib(SYS_WIN32, wpath, &lib);
    if (FAILED(hr)) {
        return hr;
    }
    hr = lib->lpVtbl->SetGuid(lib, &LIBID_Mcp9xTest);
    if (SUCCEEDED(hr)) {
        hr = lib->lpVtbl->SetVersion(lib, 1, 0);
    }
    if (SUCCEEDED(hr)) {
        hr = lib->lpVtbl->SetLcid(lib, 0);
    }
    if (SUCCEEDED(hr)) {
        hr = lib->lpVtbl->SetName(lib, L"Mcp9xTest");
    }
    if (SUCCEEDED(hr)) {
        hr = lib->lpVtbl->CreateTypeInfo(lib, L"ITestObj", TKIND_DISPATCH,
                                         &info);
    }
    if (SUCCEEDED(hr)) {
        hr = info->lpVtbl->SetGuid(info, &DIID_ITestObj);
    }
    if (SUCCEEDED(hr)) {
        hr = info->lpVtbl->SetVersion(info, 1, 0);
    }

    for (k = 0; SUCCEEDED(hr) && k < g_testobj_nfuncs; k++) {
        f = &g_testobj_funcs[k];
        ZeroMemory(&fd, sizeof(fd));
        ZeroMemory(params, sizeof(params));
        to_wide(f->name, names[0], 32);
        name_ptrs[0] = names[0];
        for (p = 0; p < f->nparams; p++) {
            params[p].tdesc.vt = f->ptype[p];
            params[p].paramdesc.wParamFlags = PARAMFLAG_FIN;
            if (p >= f->nparams - f->nopt) {
                params[p].paramdesc.wParamFlags |= PARAMFLAG_FOPT;
            }
            to_wide(f->pname[p], names[p + 1], 32);
            name_ptrs[p + 1] = names[p + 1];
        }
        fd.memid = f->id;
        fd.funckind = FUNC_DISPATCH;
        fd.invkind = f->kind;
        fd.callconv = CC_STDCALL;
        fd.cParams = (SHORT)f->nparams;
        fd.cParamsOpt = (SHORT)f->nopt;
        fd.lprgelemdescParam = f->nparams ? params : NULL;
        fd.elemdescFunc.tdesc.vt = f->ret;
        fd.wFuncFlags = f->funcflags;
        hr = info->lpVtbl->AddFuncDesc(info, k, &fd);
        if (SUCCEEDED(hr)) {
            /* The names of the parameters only for plain functions: Wine
               rejects them for the accessors of a property (the second
               name of Value put gives TYPE_E_ELEMENTNOTFOUND). */
            hr = info->lpVtbl->SetFuncAndParamNames(
                info, k, name_ptrs,
                f->kind == INVOKE_FUNC ? f->nparams + 1 : 1);
        }
    }
    for (k = 0; SUCCEEDED(hr) && k < g_testobj_nvars; k++) {
        ZeroMemory(&vd, sizeof(vd));
        vd.memid = g_testobj_vars[k].id;
        vd.elemdescVar.tdesc.vt = g_testobj_vars[k].vt;
        vd.wVarFlags = g_testobj_vars[k].flags;
        vd.varkind = VAR_DISPATCH;
        hr = info->lpVtbl->AddVarDesc(info, k, &vd);
        if (SUCCEEDED(hr)) {
            to_wide(g_testobj_vars[k].name, names[0], 32);
            hr = info->lpVtbl->SetVarName(info, k, names[0]);
        }
    }
    if (SUCCEEDED(hr)) {
        hr = info->lpVtbl->LayOut(info);
    }
    if (info) {
        info->lpVtbl->Release(info);
    }
    if (SUCCEEDED(hr)) {
        hr = lib->lpVtbl->SaveAllChanges(lib);
    }
    lib->lpVtbl->Release(lib);
    return hr;
}

/* Writes the type library file and registers it. */
static BOOL register_typelib(const char *path)
{
    OLECHAR wpath[MAX_PATH];
    ITypeLib *lib = NULL;
    HRESULT hr;

    hr = build_typelib(path);
    if (FAILED(hr) || !to_wide(path, wpath, MAX_PATH)) {
        return FALSE;
    }
    hr = LoadTypeLib(wpath, &lib);
    if (FAILED(hr)) {
        return FALSE;
    }
    hr = RegisterTypeLib(lib, wpath, NULL);
    lib->lpVtbl->Release(lib);
    return SUCCEEDED(hr);
}

static int register_server(void)
{
    char path[MAX_PATH];
    char dll[MAX_PATH];
    char tlb[MAX_PATH];
    BOOL ok = TRUE;

    if (GetModuleFileNameA(NULL, path, sizeof(path)) == 0 ||
        !sibling_path(DLL_NAME, dll, sizeof(dll)) ||
        !sibling_path(TLB_NAME, tlb, sizeof(tlb))) {
        return 1;
    }
    ok = register_class(MODALSRV_PROGID_A, &CLSID_ModalSrv, SERVER_DESC,
                        "LocalServer32", path);
    /* The in-process class only when the DLL is there. */
    if (GetFileAttributesA(dll) != 0xFFFFFFFFUL) {
        ok = register_class(TESTSRV_PROGID_A, &CLSID_TestSrv, TESTSRV_DESC,
                            "InprocServer32", dll) && ok;
    }
    /* OLE needs CoInitialize for the type library functions. */
    if (FAILED(CoInitialize(NULL))) {
        return 1;
    }
    ok = register_typelib(tlb) && ok;
    CoUninitialize();
    return ok ? 0 : 1;
}

static int unregister_server(void)
{
    char tlb[MAX_PATH];
    char key[128];
    char id[40];
    BOOL ok;

    ok = unregister_class(MODALSRV_PROGID_A, &CLSID_ModalSrv);
    ok = unregister_class(TESTSRV_PROGID_A, &CLSID_TestSrv) && ok;
    if (guid_string(&LIBID_Mcp9xTest, id, sizeof(id))) {
        wsprintfA(key, "TypeLib\\%s", id);
        ok = delete_tree(key) && ok;
    } else {
        ok = FALSE;
    }
    if (guid_string(&DIID_ITestObj, id, sizeof(id))) {
        wsprintfA(key, "Interface\\%s", id);
        ok = delete_tree(key) && ok;
    } else {
        ok = FALSE;
    }
    if (!sibling_path(TLB_NAME, tlb, sizeof(tlb))) {
        return 1;
    }
    if (!DeleteFileA(tlb) && GetLastError() != ERROR_FILE_NOT_FOUND) {
        ok = FALSE;
    }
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

/*
 * Creates one object and registers it as the strong active object of
 * CLSID_ModalSrv. The registration holds the only reference that remains.
 */
static BOOL register_active(void)
{
    IDispatch *disp = testobj_create();
    HRESULT hr;

    if (!disp) {
        return FALSE;
    }
    hr = RegisterActiveObject((IUnknown *)disp, &CLSID_ModalSrv,
                              ACTIVEOBJECT_STRONG, &s_active_reg);
    disp->lpVtbl->Release(disp);
    if (FAILED(hr)) {
        s_active_reg = 0;
        return FALSE;
    }
    return TRUE;
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    DWORD reg;
    MSG msg;
    int rc = 0;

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
    CoRegisterMessageFilter(&s_filter, NULL);
    if (FAILED(CoRegisterClassObject(&CLSID_ModalSrv, (IUnknown *)&s_factory,
                                     CLSCTX_LOCAL_SERVER, REGCLS_MULTIPLEUSE,
                                     &reg))) {
        CoRegisterMessageFilter(NULL, NULL);
        CoUninitialize();
        return 1;
    }
    if (has_switch(cmd, "active") && !register_active()) {
        rc = 1;
    } else {
        /* OLE delivers the calls of the clients through this loop. It
           ends with the WM_QUIT message of quit_if_unused. */
        while (GetMessageA(&msg, NULL, 0, 0)) {
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }
    }
    CoRevokeClassObject(reg);
    testobj_quit();
    CoRegisterMessageFilter(NULL, NULL);
    CoUninitialize();
    return rc;
}
