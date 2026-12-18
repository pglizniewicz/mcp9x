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
 * The registry value UnloadFault of the key CLSID\{...}\InprocServer32
 * (a REG_SZ) makes the DLL raise an access violation when OLE unloads it.
 * DllGetClassObject reads the value on every call: the first character
 * '1' makes DllCanUnloadNow write through a null pointer at the moment it
 * would return S_OK, '2' makes DllMain do so for DLL_PROCESS_DETACH, and
 * any other value, a missing value or a missing key switch the fault off.
 * MODALSRV.EXE /regserver does not write the value; the key is deleted by
 * /unregserver with all its values. The members of the object do not use
 * the value, and MODALCLI does not set it.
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
static LONG s_fault;    /* 0 none, 1 in DllCanUnloadNow, 2 in DllMain */

/* The key of the CLSID_TestSrv of modalsrv.h, under HKEY_CLASSES_ROOT. */
#define FAULT_KEY   "CLSID\\{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}\\" \
                    "InprocServer32"
#define FAULT_VALUE "UnloadFault"

/* Writes through a null pointer; the fault is the purpose of the caller. */
static void raise_fault(void)
{
    volatile int *volatile null_ptr = NULL;

    /* cppcheck-suppress nullPointer */
    *null_ptr = 1;
}

/*
 * Sets s_fault from the value UnloadFault of the InprocServer32 key: the
 * first character '1' gives 1, '2' gives 2, anything else (also a missing
 * key or value, or a value that is not a REG_SZ) gives 0.
 */
static void read_fault(void)
{
    HKEY h;
    char buf[260];
    DWORD type = 0;
    DWORD size = sizeof(buf);

    s_fault = 0;
    if (RegOpenKeyExA(HKEY_CLASSES_ROOT, FAULT_KEY, 0, KEY_QUERY_VALUE,
                      &h) != ERROR_SUCCESS) {
        return;
    }
    if (RegQueryValueExA(h, FAULT_VALUE, NULL, &type, (BYTE *)buf,
                         &size) == ERROR_SUCCESS &&
        type == REG_SZ && size > 0) {
        if (buf[0] == '1') {
            s_fault = 1;
        } else if (buf[0] == '2') {
            s_fault = 2;
        }
    }
    RegCloseKey(h);
}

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
    (void)reserved;
    if (reason == DLL_PROCESS_DETACH && s_fault == 2) {
        raise_fault();
    }
    return TRUE;
}

HRESULT WINAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void **out)
{
    read_fault();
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
    if (g_testobj_count != 0 || s_locks != 0) {
        return S_FALSE;
    }
    if (s_fault == 1) {
        raise_fault();
    }
    return S_OK;
}
