/*
 * TESTSRV - in-process OLE Automation server (TESTSRV.DLL) for the test
 * object of testobj.c, the same object that MODALSRV.EXE serves from
 * another process.
 *
 * The class has the ProgID MCP9X.TestSrv and the CLSID_TestSrv of
 * modalsrv.h. MODALSRV.EXE /regserver registers it (Windows 95 retail has
 * no REGSVR32) when this DLL lies next to the EXE. The DLL exports
 * DllGetClassObject and DllCanUnloadNow under these undecorated names. It
 * unloads when no object exists and no IClassFactory::LockServer lock is
 * held.
 *
 * In this server Reject returns E_NOTIMPL and Quit does nothing: there is
 * no message filter and no process of its own to end.
 *
 * The code is written for Windows 95 retail: ANSI functions only, and no
 * function of the C run-time library other than the inline memory
 * functions.
 */
/* See the comment at the top of testobj.c about NONAMELESSUNION. */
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

static LONG s_locks;    /* LockServer(TRUE) calls not yet undone */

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
 * The class object is a static variable, so it has no reference count;
 * DllCanUnloadNow does not count references to it.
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

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
    (void)inst;
    (void)reason;
    (void)reserved;
    return TRUE;
}

HRESULT WINAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void **out)
{
    if (!out) {
        return E_POINTER;
    }
    *out = NULL;
    if (!IsEqualCLSID(clsid, &CLSID_TestSrv)) {
        return CLASS_E_CLASSNOTAVAILABLE;
    }
    return cf_QueryInterface(&s_factory, riid, out);
}

HRESULT WINAPI DllCanUnloadNow(void)
{
    return (g_testobj_count == 0 && s_locks == 0) ? S_OK : S_FALSE;
}
