/*
 * The Automation test object (testobj.c) that MODALSRV.EXE and TESTSRV.DLL
 * serve. Each of the two programs contains its own compiled copy of
 * testobj.c; the copy of the DLL is compiled with TESTOBJ_DLL defined.
 *
 * The object implements IDispatch only; the members are listed in
 * modalsrv.c. The table s_funcs of testobj.c is also the description from
 * which MODALSRV.EXE /regserver builds the type library.
 */
#ifndef TESTOBJ_H
#define TESTOBJ_H

/* DISPIDs of the members. The first four are those of earlier versions. */
#define DISPID_ECHO         1
#define DISPID_SHOWMODAL    2
#define DISPID_SLEEP        3
#define DISPID_COUNTER      4
#define DISPID_VALUEPROP        5
#define DISPID_LASTPUT      6
#define DISPID_TAG          7
#define DISPID_RAISE        8
#define DISPID_CHILD        9
#define DISPID_OPT          10
#define DISPID_MAKEARRAY    11
#define DISPID_MAKEOBJECTS  12
#define DISPID_REJECT       13
#define DISPID_CRASH        14
#define DISPID_QUIT         15
#define DISPID_PROCESSID    16
#define DISPID_THREADID     17
#define DISPID_EXOTIC       18
#define DISPID_HIDDEN       19
#define DISPID_LINGER       20
#define DISPID_DESCRIBE     21
#define DISPID_MAKETYPED    22
#define DISPID_MAKENESTED   23
#define DISPID_MAKEGRID     24
#define DISPID_MAKEMIXED    25
/* The id that a type library gives IUnknown::Release. */
#define DISPID_BASERELEASE  0x60000002L

#define TESTOBJ_MAXPARAMS   4

/* A member that the type library describes as a function. */
typedef struct TestFunc {
    const char *name;
    DISPID      id;
    INVOKEKIND  kind;       /* INVOKE_FUNC, INVOKE_PROPERTYGET, ... */
    VARTYPE     ret;        /* VT_VOID for none */
    UINT        nparams;
    UINT        nopt;       /* the last nopt parameters are optional */
    VARTYPE     ptype[TESTOBJ_MAXPARAMS];
    const char *pname[TESTOBJ_MAXPARAMS];
    WORD        funcflags;  /* FUNCFLAG_... */
} TestFunc;

/* A member that the type library describes as a variable. */
typedef struct TestVar {
    const char *name;
    DISPID      id;
    VARTYPE     vt;
    WORD        flags;      /* VARFLAG_... */
} TestVar;

extern const TestFunc g_testobj_funcs[];
extern const UINT     g_testobj_nfuncs;
extern const TestVar  g_testobj_vars[];
extern const UINT     g_testobj_nvars;

/* The number of objects that exist in this module. */
extern LONG g_testobj_count;

/* Creates an object with one reference, or returns NULL. */
IDispatch *testobj_create(void);

/* IClassFactory::CreateInstance of both servers. */
HRESULT testobj_create_instance(IUnknown *outer, REFIID riid, void **out);

#ifndef TESTOBJ_DLL
/*
 * Functions that MODALSRV.EXE (modalsrv.c) provides to the object. The DLL
 * has no such functions: its Reject returns E_NOTIMPL and its Quit does
 * nothing.
 */
/* Called after an object was freed. */
void testobj_released(void);
/* Starts the window of Reject; mode is 0 (retry later) or 1 (rejected). */
void testobj_reject(DWORD ms, long mode);
/* Revokes the registration of the active object. */
void testobj_quit(void);
#endif

#endif
