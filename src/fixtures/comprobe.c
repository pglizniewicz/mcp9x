/*
 * COMPROBE - probe for the com thread of MCP9X.EXE (PLAN.md 4.1.3 and
 * section 10). Not part of the product.
 *
 * Usage: COMPROBE.EXE outfile test [arguments]
 *
 * The program has no window and no console. It does what the com thread
 * of the daemon is planned to do, and writes one line per step to outfile:
 * the main thread starts one other thread, the "com" thread, before
 * anything else; that thread calls CoInitialize, registers an
 * IMessageFilter that writes a line for its calls, and runs the test.
 * Every creation, Invoke and Release of a test object is made inside
 * _try/_except. The main
 * thread plays the part of the other threads of the daemon: it sends a
 * message to a dialog, ends a process, or waits.
 *
 * A line begins with the milliseconds since the start and the id of the
 * thread that wrote it. The file is flushed after each line, so another
 * program can read it while this one runs. The servers are those of
 * MODALSRV.EXE /regserver: MCP9X.ModalSrv (local server) and
 * MCP9X.TestSrv (in-process server, TESTSRV.DLL).
 *
 * Tests ("where" is local or inproc; times are in milliseconds):
 *
 *   basic
 *       Local server: create, Counter, ProcessId, ThreadId, Release. The
 *       same for the in-process server. Then GetActiveObject of the
 *       class of the local server and Counter on that object.
 *   modal where click|noclick wait|nowait|cancel [after] [post] [drain]
 *       ShowModal on the com thread. Two seconds later the main thread
 *       looks for the message box, reads its text with
 *       SendMessageTimeoutA and, with "click", posts the command of its
 *       OK button three seconds after that. The third word is what
 *       IMessageFilter::MessagePending returns: PENDINGMSG_WAITDEFPROCESS,
 *       PENDINGMSG_WAITNOPROCESS, or PENDINGMSG_CANCELCALL once the call
 *       has waited for "after" ms. With "post" the main thread posts four
 *       thread messages to the com thread, one per second (WM_USER + 1,
 *       WM_TIMER, WM_KEYDOWN, WM_MOUSEMOVE). With "drain" MessagePending
 *       removes a pending thread message after it wrote its line.
 *   reject ms mode retry|giveup|nofilter [bound]
 *       Reject(ms, mode) on the local server, then Counter at once.
 *       "retry": RetryRejectedCall answers 100 (try again in 100 ms)
 *       until the call is "bound" ms old, then -1. "giveup": it answers
 *       -1 at once. "nofilter": no message filter is registered. After
 *       ms + 500 the test calls Counter once more.
 *   stall where total
 *       For "total" ms: Counter every 500 ms, and Sleep(1500) of the
 *       server as every fourth call, with the time each call took. Start
 *       HANG16 while it runs.
 *   die held|incall
 *       Creates the local object and writes the process id of the
 *       server. "incall" then calls Sleep(20000) of the server. Two
 *       seconds later the main thread ends this process with
 *       TerminateProcess, without a Release.
 *   sleepcall ms
 *       Sleep(ms) of the local server; keeps the server busy for a
 *       second instance of the probe.
 *   release wait
 *       Creates the local object, waits, then times the Release and the
 *       creation of another object. Run while "sleepcall" keeps the
 *       server busy.
 *   busycall wait
 *       Creates the local object, waits, then times one Counter call. Run
 *       while "sleepcall" keeps the server busy.
 *   crash where
 *       Crash, then Counter on the same object, Release, and a new
 *       object.
 *   kill sleep|modal [after]
 *       Sleep(30000) or ShowModal on the local server; "after" ms
 *       (default 2000) into the call the main thread ends the server
 *       process with TerminateProcess. Then Counter, Release and a new
 *       object.
 *   typeinfo progid [where]
 *       Creates the class of the ProgID and writes what its type
 *       information says: kind, the functions and the variables with
 *       their flags. For the description of a dual interface it writes
 *       the same for the dispatch view of that interface.
 *   unload none|Apartment|Both|Free [seconds]
 *       Writes the word as the ThreadingModel value of TESTSRV.DLL
 *       ("none" deletes the value), creates and releases the in-process
 *       object, and calls CoFreeUnusedLibraries 0, 1, 5 and 30 seconds
 *       after the Release and then once a minute, for "seconds" (default
 *       780). Before and after each call it writes whether the DLL is
 *       loaded and whether its file can be renamed. Between the calls
 *       the thread dispatches its messages, as the com thread of the
 *       daemon does. The test ends when the DLL is unloaded and the
 *       file can be renamed.
 *   unloadfault 1|2 [model]
 *       Writes the word as the UnloadFault value of TESTSRV.DLL (1 makes
 *       the DLL raise an access violation in DllCanUnloadNow, 2 makes it
 *       raise one in DllMain for DLL_PROCESS_DETACH), creates and
 *       releases the in-process object and calls CoFreeUnusedLibraries.
 *       Then the main thread calls GetModuleHandleA and LoadLibraryA of
 *       another DLL and starts a thread, and the com thread calls
 *       CoFreeUnusedLibraries again, creates and releases a new
 *       in-process object and an object of the local server. "model" is
 *       a ThreadingModel as in "unload".
 *
 * unload and unloadfault install a filter for the exceptions that no
 * _except block takes: it writes a line and ends the process with exit
 * code 3, so the system shows no dialog.
 *
 * The exit code is 0, or 2 when outfile cannot be created or the command
 * line names no test. A test that never returns is ended by the main
 * thread after 180 seconds; the test unload is ended 120 seconds after
 * its last call.
 *
 * Written for Windows 95 retail (OLE 2 without DCOM95), like MODALSRV:
 * CoInitialize, not CoInitializeEx, and the ANSI functions of KERNEL32
 * and USER32.
 */
/* See testobj.c for the enumeration size and for NONAMELESSUNION. */
#pragma enum int
#define NONAMELESSUNION
#include <windows.h>
#include <stdarg.h>
#include <process.h>
#include <excpt.h>
#include <ole2.h>
#include <oleauto.h>

#define PROGID_LOCAL    L"MCP9X.ModalSrv"
#define PROGID_INPROC   L"MCP9X.TestSrv"
#define BOX_CAPTION     "MODALSRV"

#define MAX_WORDS       8
#define MAIN_WAIT_MS    180000UL

/* The InprocServer32 key of the class of TESTSRV.DLL under
   HKEY_CLASSES_ROOT; the CLSID is CLSID_TestSrv of modalsrv.h. */
#define INPROC_KEY      "CLSID\\{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}\\InprocServer32"
#define INPROC_DLL      "TESTSRV.DLL"
/* A system DLL that this program does not load otherwise; Windows 95
   retail and Windows 98 SE have it. */
#define OTHER_DLL       "LZ32.DLL"

static HANDLE           s_out = INVALID_HANDLE_VALUE;
static CRITICAL_SECTION s_log_lock;
static DWORD            s_start;

/* The words of the command line after the output file. */
static char  s_word[MAX_WORDS][64];
static int   s_words;

static unsigned s_com_tid;
static HANDLE   s_com_ready;    /* CoInitialize has returned */
static HANDLE   s_com_done;     /* the test has ended */
static HANDLE   s_main_go;      /* the com thread is about to make the call
                                   that the main thread acts on */
static DWORD    s_server_pid;   /* ProcessId of the object in use */
static DWORD    s_main_wait = MAIN_WAIT_MS; /* the main thread ends a test
                                               that takes longer */
static HANDLE   s_checks_done;  /* unloadfault: the main thread has made
                                   its checks */
static char     s_dll_path[MAX_PATH];   /* the file of TESTSRV.DLL */
static DWORD    s_n_dispatched; /* messages that pump_until() dispatched */

/* What the message filter answers; set before the com thread starts. */
static int   s_no_filter;
static DWORD s_pending_answer = PENDINGMSG_WAITDEFPROCESS;
static DWORD s_cancel_after;    /* 0 = never PENDINGMSG_CANCELCALL */
static DWORD s_retry_bound;     /* 0 = RetryRejectedCall answers -1 at once */
static int   s_drain;

static DWORD s_n_incoming;
static DWORD s_n_retry;
static DWORD s_n_pending;

/* The exception code of the last call that ended in the handler, else 0. */
static DWORD s_exception;

/* ---- output -------------------------------------------------------- */

/*
 * Writes one line with the time and the thread id in front and flushes
 * the file. wvsprintfA writes at most 1024 characters.
 */
static void line(const char *fmt, ...)
{
    char buf[1024 + 40];
    va_list ap;
    DWORD written;
    int n;

    EnterCriticalSection(&s_log_lock);
    n = wsprintfA(buf, "%7lu [%08lX] ", (unsigned long)(GetTickCount() - s_start),
                  (unsigned long)GetCurrentThreadId());
    va_start(ap, fmt);
    n += wvsprintfA(buf + n, fmt, ap);
    va_end(ap);
    buf[n++] = '\r';
    buf[n++] = '\n';
    WriteFile(s_out, buf, (DWORD)n, &written, NULL);
    FlushFileBuffers(s_out);
    LeaveCriticalSection(&s_log_lock);
}

/* ---- command line -------------------------------------------------- */

/* Copies the next word of *cmd to out and moves *cmd behind it. */
static BOOL next_word(const char **cmd, char *out, int size)
{
    const char *p = *cmd;
    int n = 0;

    while (*p == ' ' || *p == '\t') {
        p++;
    }
    while (*p && *p != ' ' && *p != '\t') {
        if (n < size - 1) {
            out[n++] = *p;
        }
        p++;
    }
    out[n] = '\0';
    *cmd = p;
    return n > 0;
}

static BOOL word_is(int index, const char *text)
{
    return index < s_words && lstrcmpiA(s_word[index], text) == 0;
}

/* TRUE when a word from index on is the given text. */
static BOOL has_word(int index, const char *text)
{
    for (; index < s_words; index++) {
        if (lstrcmpiA(s_word[index], text) == 0) {
            return TRUE;
        }
    }
    return FALSE;
}

/* The word as a decimal number, or fallback when it is absent or no number. */
static DWORD word_num(int index, DWORD fallback)
{
    const char *p;
    DWORD v = 0;

    if (index >= s_words || s_word[index][0] < '0' || s_word[index][0] > '9') {
        return fallback;
    }
    for (p = s_word[index]; *p >= '0' && *p <= '9'; p++) {
        v = v * 10 + (DWORD)(*p - '0');
    }
    return v;
}

/* ---- the message filter -------------------------------------------- */

static HRESULT STDMETHODCALLTYPE mf_QueryInterface(IMessageFilter *This, REFIID riid,
                                                   void **out)
{
    if (IsEqualIID(riid, &IID_IUnknown) || IsEqualIID(riid, &IID_IMessageFilter)) {
        *out = This;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

/* The filter is a static object: the counts are not used. */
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

static DWORD STDMETHODCALLTYPE mf_HandleInComingCall(IMessageFilter *This, DWORD call_type,
                                                     HTASK caller, DWORD tick,
                                                     LPINTERFACEINFO info)
{
    (void)This;
    (void)info;
    s_n_incoming++;
    line("filter: HandleInComingCall type %lu caller %08lX tick %lu",
         (unsigned long)call_type, (unsigned long)caller, (unsigned long)tick);
    return SERVERCALL_ISHANDLED;
}

static DWORD STDMETHODCALLTYPE mf_RetryRejectedCall(IMessageFilter *This, HTASK callee,
                                                    DWORD tick, DWORD reject_type)
{
    DWORD answer = (DWORD)-1;

    (void)This;
    s_n_retry++;
    if (tick < s_retry_bound) {
        answer = 100;
    }
    line("filter: RetryRejectedCall callee %08lX tick %lu type %lu -> %ld",
         (unsigned long)callee, (unsigned long)tick, (unsigned long)reject_type,
         (long)answer);
    return answer;
}

/*
 * Writes a line for the first 20 calls and then for every 100th: OLE can
 * call this in a loop for as long as a message stays in the queue.
 */
static DWORD STDMETHODCALLTYPE mf_MessagePending(IMessageFilter *This, HTASK callee,
                                                 DWORD tick, DWORD pending_type)
{
    DWORD answer = s_pending_answer;
    MSG msg;
    BOOL have;

    (void)This;
    s_n_pending++;
    if (s_cancel_after && tick >= s_cancel_after) {
        answer = PENDINGMSG_CANCELCALL;
    }
    have = PeekMessageA(&msg, NULL, 0, 0, PM_NOREMOVE);
    if (s_n_pending <= 20 || s_n_pending % 100 == 0 || answer == PENDINGMSG_CANCELCALL) {
        line("filter: MessagePending #%lu callee %08lX tick %lu type %lu msg %04X "
             "hwnd %08lX -> %lu",
             (unsigned long)s_n_pending, (unsigned long)callee, (unsigned long)tick,
             (unsigned long)pending_type, have ? (unsigned)msg.message : 0xFFFFu,
             have ? (unsigned long)msg.hwnd : 0UL, (unsigned long)answer);
    }
    if (s_drain && have && msg.hwnd == NULL) {
        PeekMessageA(&msg, NULL, msg.message, msg.message, PM_REMOVE);
    }
    return answer;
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

/* ---- calls into objects -------------------------------------------- */

/*
 * A function with _try keeps its own variables in memory, but it saves
 * only the registers that its own code changes, and after an exception
 * that its _except block took, only EBP and ESP have their values again.
 * Its caller then finds other values in the registers that the function
 * was to keep: without seh_regs() the label that step() held in ESI was
 * empty after the exception of Crash. seh_regs() is one NOP that is
 * declared to change every register a function may have to keep, so a
 * function that calls it saves them on entry and restores them on return
 * (__saveregs does not: on a 32-bit target it saves GS only). Every
 * function with _try calls it.
 */
extern void seh_regs(void);
#pragma aux seh_regs = "nop" modify [ebx ecx edx esi edi];

/*
 * Creates an object of the class of a ProgID and writes the result and
 * the time the creation took.
 */
static IDispatch *create(const OLECHAR *progid, DWORD clsctx, const char *label)
{
    IDispatch *disp = NULL;
    CLSID clsid;
    HRESULT hr;
    DWORD t0 = GetTickCount();

    hr = CLSIDFromProgID(progid, &clsid);
    if (FAILED(hr)) {
        line("%s: CLSIDFromProgID failed 0x%08lX", label, (unsigned long)hr);
        return NULL;
    }
    s_exception = 0;
    seh_regs();
    _try {
        hr = CoCreateInstance(&clsid, NULL, clsctx, &IID_IDispatch, (void **)&disp);
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        s_exception = GetExceptionCode();
        hr = E_UNEXPECTED;
        disp = NULL;
    }
    if (s_exception) {
        line("%s: CoCreateInstance raised the exception 0x%08lX after %lu ms", label,
             (unsigned long)s_exception, (unsigned long)(GetTickCount() - t0));
    } else {
        line("%s: CoCreateInstance 0x%08lX after %lu ms", label, (unsigned long)hr,
             (unsigned long)(GetTickCount() - t0));
    }
    return SUCCEEDED(hr) ? disp : NULL;
}

static IDispatch *create_where(BOOL inproc, const char *label)
{
    if (inproc) {
        return create(PROGID_INPROC, CLSCTX_INPROC_SERVER, label);
    }
    return create(PROGID_LOCAL, CLSCTX_LOCAL_SERVER, label);
}

/*
 * Calls a member. args are in the order of rgvarg (the last argument of
 * the call first). The caller clears *result.
 */
static HRESULT invoke(IDispatch *disp, OLECHAR *name, WORD flags, VARIANT *args,
                      UINT count, VARIANT *result)
{
    DISPPARAMS params;
    DISPID id;
    UINT arg_err = 0;
    HRESULT hr;

    VariantInit(result);
    s_exception = 0;
    seh_regs();
    _try {
        hr = disp->lpVtbl->GetIDsOfNames(disp, &IID_NULL, &name, 1, LOCALE_USER_DEFAULT,
                                         &id);
        if (SUCCEEDED(hr)) {
            params.rgvarg = args;
            params.rgdispidNamedArgs = NULL;
            params.cArgs = count;
            params.cNamedArgs = 0;
            hr = disp->lpVtbl->Invoke(disp, id, &IID_NULL, LOCALE_USER_DEFAULT, flags,
                                      &params, result, NULL, &arg_err);
        }
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        s_exception = GetExceptionCode();
        hr = E_UNEXPECTED;
    }
    return hr;
}

/*
 * Calls a member with no argument, or with one or two VT_I4 arguments
 * (count says how many of a and b are passed), and writes the result.
 * Returns the HRESULT; *value gets a VT_I4 result.
 */
static HRESULT step(IDispatch *disp, const char *label, OLECHAR *name, WORD flags,
                    UINT count, LONG a, LONG b, LONG *value)
{
    VARIANT args[2];
    VARIANT result;
    HRESULT hr;
    DWORD t0 = GetTickCount();
    DWORD ms;

    /* rgvarg holds the arguments in reverse order. */
    V_VT(&args[0]) = VT_I4;
    V_I4(&args[0]) = count == 2 ? b : a;
    V_VT(&args[1]) = VT_I4;
    V_I4(&args[1]) = a;
    hr = invoke(disp, name, flags, count ? args : NULL, count, &result);
    ms = GetTickCount() - t0;
    if (s_exception) {
        line("%s: raised the exception 0x%08lX after %lu ms", label,
             (unsigned long)s_exception, (unsigned long)ms);
    } else if (SUCCEEDED(hr) && V_VT(&result) == VT_I4) {
        line("%s: 0x%08lX after %lu ms, value %ld", label, (unsigned long)hr,
             (unsigned long)ms, (long)V_I4(&result));
        if (value) {
            *value = V_I4(&result);
        }
    } else {
        line("%s: 0x%08lX after %lu ms, result type %u", label, (unsigned long)hr,
             (unsigned long)ms, (unsigned)V_VT(&result));
    }
    VariantClear(&result);
    return hr;
}

static HRESULT counter(IDispatch *disp, const char *label)
{
    return step(disp, label, L"Counter", DISPATCH_METHOD, 0, 0, 0, NULL);
}

/* ShowModal with a text; writes a line before and after the call. */
static HRESULT show_modal(IDispatch *disp)
{
    VARIANT arg;
    VARIANT result;
    HRESULT hr;
    DWORD t0;

    V_VT(&arg) = VT_BSTR;
    V_BSTR(&arg) = SysAllocString(L"probe");
    line("ShowModal: calling");
    t0 = GetTickCount();
    hr = invoke(disp, L"ShowModal", DISPATCH_METHOD, &arg, 1, &result);
    if (s_exception) {
        line("ShowModal: raised the exception 0x%08lX after %lu ms",
             (unsigned long)s_exception, (unsigned long)(GetTickCount() - t0));
    } else {
        line("ShowModal: 0x%08lX after %lu ms, result type %u value %ld",
             (unsigned long)hr, (unsigned long)(GetTickCount() - t0),
             (unsigned)V_VT(&result),
             V_VT(&result) == VT_I4 ? (long)V_I4(&result) : 0L);
    }
    VariantClear(&result);
    VariantClear(&arg);
    return hr;
}

/* Release inside _try/_except, with the time it took. */
static void release(IDispatch *disp, const char *label)
{
    DWORD t0 = GetTickCount();
    ULONG left = 0;

    if (!disp) {
        return;
    }
    s_exception = 0;
    seh_regs();
    _try {
        left = disp->lpVtbl->Release(disp);
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        s_exception = GetExceptionCode();
    }
    if (s_exception) {
        line("%s: Release raised the exception 0x%08lX after %lu ms", label,
             (unsigned long)s_exception, (unsigned long)(GetTickCount() - t0));
    } else {
        line("%s: Release returned %lu after %lu ms", label, (unsigned long)left,
             (unsigned long)(GetTickCount() - t0));
    }
}

/* Writes ProcessId and ThreadId of the object; returns the process id. */
static DWORD where_runs(IDispatch *disp, const char *label)
{
    LONG pid = 0;
    LONG tid = 0;

    step(disp, label, L"ProcessId", DISPATCH_PROPERTYGET, 0, 0, 0, &pid);
    step(disp, label, L"ThreadId", DISPATCH_PROPERTYGET, 0, 0, 0, &tid);
    line("%s: the object runs in process %lu (%08lX), thread %08lX; this is process "
         "%lu (%08lX)",
         label, (unsigned long)pid, (unsigned long)pid, (unsigned long)tid,
         (unsigned long)GetCurrentProcessId(), (unsigned long)GetCurrentProcessId());
    return (DWORD)pid;
}

/* ---- the unload of the in-process server --------------------------- */

/*
 * Writes a REG_SZ value of the InprocServer32 key of TESTSRV.DLL, or
 * deletes the value when text is NULL.
 */
static void inproc_value(const char *name, const char *text)
{
    HKEY key;
    LONG err;

    err = RegOpenKeyExA(HKEY_CLASSES_ROOT, INPROC_KEY, 0, KEY_SET_VALUE, &key);
    if (err != ERROR_SUCCESS) {
        line("registry: cannot open the InprocServer32 key, error %ld", (long)err);
        return;
    }
    if (text) {
        err = RegSetValueExA(key, name, 0, REG_SZ, (const BYTE *)text,
                             (DWORD)lstrlenA(text) + 1);
        line("registry: %s = \"%s\", error %ld", name, text, (long)err);
    } else {
        err = RegDeleteValueA(key, name);
        line("registry: %s deleted, error %ld", name, (long)err);
    }
    RegCloseKey(key);
}

/* "none" deletes the ThreadingModel value; another word is written. */
static void set_model(const char *word)
{
    inproc_value("ThreadingModel", lstrcmpiA(word, "none") == 0 ? NULL : word);
}

/*
 * Writes whether TESTSRV.DLL is loaded in this process and whether its
 * file can be renamed; a file that was renamed gets its name back.
 * Returns TRUE when the DLL is not loaded and the file was renamed. The
 * first call has to find the DLL loaded: it reads the name of the file.
 */
static BOOL dll_state(const char *label)
{
    HMODULE mod = GetModuleHandleA(INPROC_DLL);
    char other[MAX_PATH];
    DWORD back = 0;
    int n;

    if (mod && !s_dll_path[0]) {
        GetModuleFileNameA(mod, s_dll_path, sizeof(s_dll_path));
    }
    n = lstrlenA(s_dll_path);
    if (n == 0) {
        line("%s: module %08lX, the name of the file is not known", label,
             (unsigned long)mod);
        return FALSE;
    }
    lstrcpyA(other, s_dll_path);
    other[n - 1] = '_';
    if (!MoveFileA(s_dll_path, other)) {
        line("%s: module %08lX, MoveFileA failed with error %lu", label,
             (unsigned long)mod, (unsigned long)GetLastError());
        return FALSE;
    }
    if (!MoveFileA(other, s_dll_path)) {
        back = GetLastError();
    }
    line("%s: module %08lX, MoveFileA succeeded (the move back: error %lu)", label,
         (unsigned long)mod, (unsigned long)back);
    return mod == NULL;
}

/* CoFreeUnusedLibraries inside _try/_except, with the time it took. */
static void free_unused(const char *label)
{
    DWORD t0 = GetTickCount();

    s_exception = 0;
    seh_regs();
    _try {
        CoFreeUnusedLibraries();
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        s_exception = GetExceptionCode();
    }
    if (s_exception) {
        line("%s: CoFreeUnusedLibraries raised the exception 0x%08lX after %lu ms", label,
             (unsigned long)s_exception, (unsigned long)(GetTickCount() - t0));
    } else {
        line("%s: CoFreeUnusedLibraries returned after %lu ms", label,
             (unsigned long)(GetTickCount() - t0));
    }
}

/*
 * Waits until the tick count is start + offset and dispatches the
 * messages of the thread meanwhile, as the com thread of the daemon does
 * between two jobs.
 */
static void pump_until(DWORD start, DWORD offset)
{
    MSG msg;

    for (;;) {
        DWORD spent = GetTickCount() - start;

        if (spent >= offset) {
            return;
        }
        MsgWaitForMultipleObjects(0, NULL, FALSE, offset - spent, QS_ALLINPUT);
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            s_n_dispatched++;
            DispatchMessageA(&msg);
        }
    }
}

/*
 * The filter of unload and unloadfault for an exception that no _except
 * block takes.
 */
static LONG WINAPI on_unhandled(EXCEPTION_POINTERS *info)
{
    line("unhandled exception 0x%08lX at %08lX; ending the process",
         (unsigned long)info->ExceptionRecord->ExceptionCode,
         (unsigned long)info->ExceptionRecord->ExceptionAddress);
    TerminateProcess(GetCurrentProcess(), 3);
    return EXCEPTION_EXECUTE_HANDLER;
}

/* ---- the tests (com thread) ---------------------------------------- */

static void test_basic(void)
{
    IDispatch *disp;
    IUnknown *unk = NULL;
    CLSID clsid;
    HRESULT hr;

    disp = create_where(FALSE, "local");
    if (disp) {
        counter(disp, "local Counter");
        where_runs(disp, "local");
        release(disp, "local");
    }
    disp = create_where(TRUE, "inproc");
    if (disp) {
        counter(disp, "inproc Counter");
        where_runs(disp, "inproc");
        release(disp, "inproc");
    }
    hr = CLSIDFromProgID(PROGID_LOCAL, &clsid);
    if (SUCCEEDED(hr)) {
        hr = GetActiveObject(&clsid, NULL, &unk);
    }
    line("active: GetActiveObject 0x%08lX", (unsigned long)hr);
    if (SUCCEEDED(hr) && unk) {
        disp = NULL;
        hr = unk->lpVtbl->QueryInterface(unk, &IID_IDispatch, (void **)&disp);
        line("active: QueryInterface(IDispatch) 0x%08lX", (unsigned long)hr);
        unk->lpVtbl->Release(unk);
        if (SUCCEEDED(hr) && disp) {
            counter(disp, "active Counter");
            where_runs(disp, "active");
            release(disp, "active");
        }
    }
}

static void test_modal(void)
{
    IDispatch *disp = create_where(word_is(1, "inproc"), "modal");

    if (!disp) {
        return;
    }
    counter(disp, "Counter before");
    SetEvent(s_main_go);
    show_modal(disp);
    counter(disp, "Counter after");
    release(disp, "modal");
}

static void test_reject(void)
{
    DWORD ms = word_num(1, 3000);
    DWORD mode = word_num(2, 0);
    IDispatch *disp = create_where(FALSE, "reject");

    if (!disp) {
        return;
    }
    counter(disp, "Counter before");
    step(disp, "Reject", L"Reject", DISPATCH_METHOD, 2, (LONG)ms, (LONG)mode, NULL);
    counter(disp, "Counter while the server rejects");
    line("reject: waiting %lu ms", (unsigned long)(ms + 500));
    Sleep(ms + 500);
    counter(disp, "Counter after the time of Reject");
    release(disp, "reject");
}

static void test_stall(void)
{
    DWORD total = word_num(2, 20000);
    IDispatch *disp = create_where(word_is(1, "inproc"), "stall");
    DWORD t0 = GetTickCount();
    int i = 0;

    if (!disp) {
        return;
    }
    while (GetTickCount() - t0 < total) {
        if (i % 4 == 3) {
            step(disp, "Sleep(1500)", L"Sleep", DISPATCH_METHOD, 1, 1500, 0, NULL);
        } else {
            counter(disp, "Counter");
        }
        i++;
        Sleep(500);
    }
    release(disp, "stall");
}

static void test_die(void)
{
    IDispatch *disp = create_where(FALSE, "die");

    if (!disp) {
        return;
    }
    counter(disp, "Counter");
    s_server_pid = where_runs(disp, "die");
    SetEvent(s_main_go);
    if (word_is(1, "incall")) {
        step(disp, "Sleep(20000)", L"Sleep", DISPATCH_METHOD, 1, 20000, 0, NULL);
    }
    /* The main thread ends the process; the object is never released. */
    Sleep(INFINITE);
}

static void test_sleepcall(void)
{
    DWORD ms = word_num(1, 15000);
    IDispatch *disp = create_where(FALSE, "sleepcall");

    if (!disp) {
        return;
    }
    step(disp, "Sleep", L"Sleep", DISPATCH_METHOD, 1, (LONG)ms, 0, NULL);
    release(disp, "sleepcall");
}

static void test_release(void)
{
    DWORD wait = word_num(1, 3000);
    IDispatch *disp = create_where(FALSE, "release");
    IDispatch *again;

    if (!disp) {
        return;
    }
    counter(disp, "Counter");
    line("release: waiting %lu ms", (unsigned long)wait);
    Sleep(wait);
    release(disp, "release");
    again = create_where(FALSE, "release, second object");
    if (again) {
        counter(again, "Counter of the second object");
        release(again, "release, second object");
    }
}

static void test_busycall(void)
{
    DWORD wait = word_num(1, 3000);
    IDispatch *disp = create_where(FALSE, "busycall");

    if (!disp) {
        return;
    }
    counter(disp, "Counter");
    line("busycall: waiting %lu ms", (unsigned long)wait);
    Sleep(wait);
    counter(disp, "Counter while the server is busy");
    release(disp, "busycall");
}

static void test_crash(void)
{
    BOOL inproc = word_is(1, "inproc");
    IDispatch *disp = create_where(inproc, "crash");
    IDispatch *again;

    if (!disp) {
        return;
    }
    counter(disp, "Counter before");
    s_server_pid = where_runs(disp, "crash");
    step(disp, "Crash", L"Crash", DISPATCH_METHOD, 0, 0, 0, NULL);
    counter(disp, "Counter after Crash");
    release(disp, "crash");
    again = create_where(inproc, "crash, new object");
    if (again) {
        counter(again, "Counter of the new object");
        where_runs(again, "crash, new object");
        release(again, "crash, new object");
    }
}

static void test_kill(void)
{
    IDispatch *disp = create_where(FALSE, "kill");
    IDispatch *again;

    if (!disp) {
        return;
    }
    s_server_pid = where_runs(disp, "kill");
    SetEvent(s_main_go);
    if (word_is(1, "modal")) {
        show_modal(disp);
    } else {
        step(disp, "Sleep(30000)", L"Sleep", DISPATCH_METHOD, 1, 30000, 0, NULL);
    }
    counter(disp, "Counter after the kill");
    release(disp, "kill");
    again = create_where(FALSE, "kill, new object");
    if (again) {
        counter(again, "Counter of the new object");
        where_runs(again, "kill, new object");
        release(again, "kill, new object");
    }
}

/* Writes the line of a member of a type description: its id, its name
   and `rest`. */
static void member_line(ITypeInfo *ti, const char *label, const char *kind, MEMBERID id,
                        const char *rest)
{
    BSTR name = NULL;
    char ansi[64];

    ansi[0] = '\0';
    if (SUCCEEDED(ti->lpVtbl->GetDocumentation(ti, id, &name, NULL, NULL, NULL)) && name) {
        WideCharToMultiByte(CP_ACP, 0, name, -1, ansi, sizeof(ansi), NULL, NULL);
        ansi[sizeof(ansi) - 1] = '\0';
    }
    SysFreeString(name);
    line("%s: %s id %ld \"%s\" %s", label, kind, (long)id, ansi, rest);
}

#define TYPE_LINES 100  /* members of each kind that get a line */

/*
 * Writes what a type description says: its kind, its counts and its
 * flags, then a line for each function (the invoke kind, the number of
 * parameters, the function flags, the type of the result) and for each
 * variable (the variable flags, the type). A GetFuncDesc or GetVarDesc
 * that fails has a line with its HRESULT. Returns TRUE for the
 * description of a dual interface: TKIND_INTERFACE with TYPEFLAG_FDUAL.
 */
static BOOL type_lines(ITypeInfo *ti, const char *label)
{
    TYPEATTR *attr = NULL;
    char rest[80];
    BOOL dual;
    HRESULT hr;
    UINT i;

    hr = ti->lpVtbl->GetTypeAttr(ti, &attr);
    line("%s: GetTypeAttr 0x%08lX", label, (unsigned long)hr);
    if (FAILED(hr) || !attr) {
        return FALSE;
    }
    line("%s: kind %d, %u functions, %u variables, flags 0x%04X", label,
         (int)attr->typekind, (unsigned)attr->cFuncs, (unsigned)attr->cVars,
         (unsigned)attr->wTypeFlags);
    for (i = 0; i < attr->cFuncs && i < TYPE_LINES; i++) {
        FUNCDESC *fd = NULL;

        hr = ti->lpVtbl->GetFuncDesc(ti, i, &fd);
        if (FAILED(hr) || !fd) {
            line("%s: GetFuncDesc(%u) 0x%08lX", label, i, (unsigned long)hr);
            continue;
        }
        wsprintfA(rest, "invkind %d params %d flags 0x%X vt %d", (int)fd->invkind,
                  (int)fd->cParams, (unsigned)fd->wFuncFlags,
                  (int)fd->elemdescFunc.tdesc.vt);
        member_line(ti, label, "function", fd->memid, rest);
        ti->lpVtbl->ReleaseFuncDesc(ti, fd);
    }
    for (i = 0; i < attr->cVars && i < TYPE_LINES; i++) {
        VARDESC *vd = NULL;

        hr = ti->lpVtbl->GetVarDesc(ti, i, &vd);
        if (FAILED(hr) || !vd) {
            line("%s: GetVarDesc(%u) 0x%08lX", label, i, (unsigned long)hr);
            continue;
        }
        wsprintfA(rest, "flags 0x%X vt %d", (unsigned)vd->wVarFlags,
                  (int)vd->elemdescVar.tdesc.vt);
        member_line(ti, label, "variable", vd->memid, rest);
        ti->lpVtbl->ReleaseVarDesc(ti, vd);
    }
    dual = attr->typekind == TKIND_INTERFACE && (attr->wTypeFlags & TYPEFLAG_FDUAL) != 0;
    ti->lpVtbl->ReleaseTypeAttr(ti, attr);
    return dual;
}

static void test_typeinfo(void)
{
    OLECHAR progid[64];
    IDispatch *disp;
    ITypeInfo *ti = NULL;
    ITypeInfo *view = NULL;
    HREFTYPE ref = 0;
    DWORD clsctx = CLSCTX_INPROC_SERVER | CLSCTX_LOCAL_SERVER;
    UINT count = 99;
    HRESULT hr;

    if (s_words < 2 ||
        !MultiByteToWideChar(CP_ACP, 0, s_word[1], -1, progid, 64)) {
        line("typeinfo: no ProgID");
        return;
    }
    if (word_is(2, "inproc")) {
        clsctx = CLSCTX_INPROC_SERVER;
    } else if (word_is(2, "local")) {
        clsctx = CLSCTX_LOCAL_SERVER;
    }
    disp = create(progid, clsctx, "typeinfo");
    if (!disp) {
        return;
    }
    s_exception = 0;
    seh_regs();
    _try {
        hr = disp->lpVtbl->GetTypeInfoCount(disp, &count);
        line("typeinfo: GetTypeInfoCount 0x%08lX, count %u", (unsigned long)hr, count);
        hr = disp->lpVtbl->GetTypeInfo(disp, 0, LOCALE_USER_DEFAULT, &ti);
        line("typeinfo: GetTypeInfo 0x%08lX", (unsigned long)hr);
        if (SUCCEEDED(hr) && ti && type_lines(ti, "typeinfo")) {
            /* The dispatch view of a dual interface is the type at the
               index -1 of its implemented types. */
            hr = ti->lpVtbl->GetRefTypeOfImplType(ti, (UINT)-1, &ref);
            line("dispatch view: GetRefTypeOfImplType(-1) 0x%08lX", (unsigned long)hr);
            if (SUCCEEDED(hr)) {
                hr = ti->lpVtbl->GetRefTypeInfo(ti, ref, &view);
                line("dispatch view: GetRefTypeInfo 0x%08lX", (unsigned long)hr);
            }
            if (SUCCEEDED(hr) && view) {
                type_lines(view, "dispatch view");
                view->lpVtbl->Release(view);
            }
        }
        if (ti) {
            ti->lpVtbl->Release(ti);
        }
    }
    _except (EXCEPTION_EXECUTE_HANDLER) {
        s_exception = GetExceptionCode();
    }
    if (s_exception) {
        line("typeinfo: raised the exception 0x%08lX", (unsigned long)s_exception);
    }
    release(disp, "typeinfo");
}

/* The seconds of the unload test, in milliseconds. */
static DWORD unload_total(void)
{
    return word_num(2, 780) * 1000UL;
}

static void test_unload(void)
{
    static const DWORD first[4] = { 0, 1000, 5000, 30000 };
    DWORD total = unload_total();
    IDispatch *disp;
    char label[48];
    DWORD start;
    DWORD at;
    int call = 0;

    set_model(s_word[1]);
    disp = create(PROGID_INPROC, CLSCTX_INPROC_SERVER, "unload");
    if (disp) {
        counter(disp, "Counter");
        where_runs(disp, "unload");
        dll_state("with the object");
        release(disp, "unload");
        start = GetTickCount();
        dll_state("after Release");
        for (;;) {
            at = call < 4 ? first[call] : 60000UL * (DWORD)(call - 3);
            if (at > total) {
                line("unload: the DLL is still loaded %lu ms after the Release",
                     (unsigned long)(GetTickCount() - start));
                break;
            }
            pump_until(start, at);
            call++;
            wsprintfA(label, "%lu ms, before call %d", (unsigned long)(GetTickCount() - start),
                      call);
            if (dll_state(label)) {
                line("unload: unloaded before call %d", call);
                break;
            }
            wsprintfA(label, "call %d", call);
            free_unused(label);
            wsprintfA(label, "after call %d", call);
            if (dll_state(label)) {
                line("unload: unloaded by call %d", call);
                break;
            }
        }
        line("unload: %lu messages dispatched between the calls",
             (unsigned long)s_n_dispatched);
    }
    inproc_value("ThreadingModel", NULL);
}

static void test_unloadfault(void)
{
    IDispatch *disp;

    inproc_value("UnloadFault", s_word[1]);
    set_model(s_words > 2 ? s_word[2] : "none");
    disp = create(PROGID_INPROC, CLSCTX_INPROC_SERVER, "unloadfault");
    if (disp) {
        counter(disp, "Counter");
        where_runs(disp, "unloadfault");
        dll_state("with the object");
        release(disp, "unloadfault");
        free_unused("first call");
        dll_state("after the first call");
    }
    /* The DLL reads the value when an object is made: the new object
       below switches the fault off in a DLL that is still loaded. */
    inproc_value("UnloadFault", NULL);
    if (disp) {
        SetEvent(s_main_go);
        if (WaitForSingleObject(s_checks_done, 30000) != WAIT_OBJECT_0) {
            line("com: the main thread has not finished its checks after 30 s");
        }
        free_unused("second call");
        dll_state("after the second call");
        disp = create(PROGID_INPROC, CLSCTX_INPROC_SERVER, "new object");
        if (disp) {
            counter(disp, "Counter of the new object");
            dll_state("with the new object");
            release(disp, "new object");
            free_unused("third call");
            dll_state("after the third call");
        }
        disp = create(PROGID_LOCAL, CLSCTX_LOCAL_SERVER, "local object");
        if (disp) {
            counter(disp, "Counter of the local object");
            release(disp, "local object");
        }
    }
    inproc_value("ThreadingModel", NULL);
}

static unsigned __stdcall com_thread(void *arg)
{
    IMessageFilter *old = NULL;
    DWORD t0 = GetTickCount();
    HRESULT hr;

    (void)arg;
    hr = CoInitialize(NULL);
    line("com: CoInitialize 0x%08lX after %lu ms", (unsigned long)hr,
         (unsigned long)(GetTickCount() - t0));
    SetEvent(s_com_ready);
    if (FAILED(hr)) {
        SetEvent(s_com_done);
        return 1;
    }
    if (!s_no_filter) {
        hr = CoRegisterMessageFilter(&s_filter, &old);
        line("com: CoRegisterMessageFilter 0x%08lX, filter before %08lX",
             (unsigned long)hr, (unsigned long)old);
    }

    if (word_is(0, "basic")) {
        test_basic();
    } else if (word_is(0, "modal")) {
        test_modal();
    } else if (word_is(0, "reject")) {
        test_reject();
    } else if (word_is(0, "stall")) {
        test_stall();
    } else if (word_is(0, "die")) {
        test_die();
    } else if (word_is(0, "sleepcall")) {
        test_sleepcall();
    } else if (word_is(0, "release")) {
        test_release();
    } else if (word_is(0, "busycall")) {
        test_busycall();
    } else if (word_is(0, "crash")) {
        test_crash();
    } else if (word_is(0, "kill")) {
        test_kill();
    } else if (word_is(0, "typeinfo")) {
        test_typeinfo();
    } else if (word_is(0, "unload")) {
        test_unload();
    } else if (word_is(0, "unloadfault")) {
        test_unloadfault();
    } else {
        line("com: unknown test \"%s\"", s_word[0]);
    }

    line("com: filter calls: HandleInComingCall %lu, RetryRejectedCall %lu, "
         "MessagePending %lu",
         (unsigned long)s_n_incoming, (unsigned long)s_n_retry,
         (unsigned long)s_n_pending);
    if (!s_no_filter) {
        CoRegisterMessageFilter(NULL, &old);
    }
    t0 = GetTickCount();
    CoUninitialize();
    line("com: CoUninitialize returned after %lu ms", (unsigned long)(GetTickCount() - t0));
    SetEvent(s_com_done);
    return 0;
}

/* ---- the main thread ----------------------------------------------- */

/* Waits for the com thread to reach its call. FALSE: it did not. */
static BOOL wait_go(void)
{
    HANDLE both[2];

    both[0] = s_main_go;
    both[1] = s_com_done;
    if (WaitForMultipleObjects(2, both, FALSE, 60000) != WAIT_OBJECT_0) {
        line("main: the com thread did not reach its call");
        return FALSE;
    }
    return TRUE;
}

/*
 * modal: what the ui thread of the daemon would do while the com thread
 * waits in ShowModal.
 */
static void main_modal(void)
{
    static const UINT posts[4] = { WM_USER + 1, WM_TIMER, WM_KEYDOWN, WM_MOUSEMOVE };
    char text[64];
    HWND box;
    HWND ok;
    DWORD result = 0;
    DWORD t0;
    LRESULT sent;
    int i;

    if (!wait_go()) {
        return;
    }
    Sleep(2000);
    box = FindWindowA("#32770", BOX_CAPTION);
    line("main: FindWindowA of the message box: %08lX", (unsigned long)box);
    if (box) {
        text[0] = '\0';
        t0 = GetTickCount();
        sent = SendMessageTimeoutA(box, WM_GETTEXT, sizeof(text), (LPARAM)text,
                                   SMTO_ABORTIFHUNG, 2000, &result);
        line("main: SendMessageTimeoutA(WM_GETTEXT) returned %ld after %lu ms, error "
             "%lu, text \"%s\"",
             (long)sent, (unsigned long)(GetTickCount() - t0),
             (unsigned long)(sent ? 0 : GetLastError()), text);
    }
    if (has_word(1, "post")) {
        for (i = 0; i < 4; i++) {
            BOOL posted = PostThreadMessageA(s_com_tid, posts[i], 0, 0);

            line("main: PostThreadMessageA(%04X) returned %d", posts[i], (int)posted);
            Sleep(1000);
        }
    }
    if (word_is(2, "click") && box) {
        Sleep(3000);
        ok = GetDlgItem(box, IDOK);
        line("main: posting the command of the OK button %08lX", (unsigned long)ok);
        PostMessageA(box, WM_COMMAND, MAKEWPARAM(IDOK, BN_CLICKED), (LPARAM)ok);
    }
}

/* die: ends this process while the com thread holds an object. */
static void main_die(void)
{
    if (!wait_go()) {
        return;
    }
    Sleep(2000);
    line("main: TerminateProcess of this process; the server is process %lu",
         (unsigned long)s_server_pid);
    TerminateProcess(GetCurrentProcess(), 7);
}

/* kill: ends the server process while the com thread waits in a call. */
static void main_kill(void)
{
    HANDLE server;
    BOOL ok;

    if (!wait_go()) {
        return;
    }
    Sleep(word_num(2, 2000));
    server = OpenProcess(PROCESS_TERMINATE, FALSE, s_server_pid);
    if (!server) {
        line("main: OpenProcess of the server %lu failed, error %lu",
             (unsigned long)s_server_pid, (unsigned long)GetLastError());
        return;
    }
    ok = TerminateProcess(server, 9);
    line("main: TerminateProcess of the server %lu returned %d, error %lu",
         (unsigned long)s_server_pid, (int)ok, (unsigned long)(ok ? 0 : GetLastError()));
    CloseHandle(server);
}

static unsigned __stdcall check_thread(void *arg)
{
    line("check: the new thread runs");
    SetEvent((HANDLE)arg);
    return 0;
}

/*
 * unloadfault: what another thread of the process can still do after the
 * com thread took an exception of the unload. A line is written before
 * each call, so a call that never returns shows in the file.
 */
static void main_unloadfault(void)
{
    HMODULE mod;
    HANDLE ran;
    HANDLE thread;
    unsigned tid = 0;
    DWORD t0;
    DWORD waited;

    if (!wait_go()) {
        return;
    }
    line("check: calling GetModuleHandleA");
    mod = GetModuleHandleA("KERNEL32");
    line("check: KERNEL32 is module %08lX, " INPROC_DLL " %08lX, " OTHER_DLL " %08lX",
         (unsigned long)mod, (unsigned long)GetModuleHandleA(INPROC_DLL),
         (unsigned long)GetModuleHandleA(OTHER_DLL));
    line("check: calling LoadLibraryA(\"" OTHER_DLL "\")");
    t0 = GetTickCount();
    mod = LoadLibraryA(OTHER_DLL);
    line("check: LoadLibraryA returned %08lX after %lu ms, error %lu", (unsigned long)mod,
         (unsigned long)(GetTickCount() - t0), (unsigned long)(mod ? 0 : GetLastError()));
    if (mod) {
        line("check: calling FreeLibrary");
        line("check: FreeLibrary returned %d", (int)FreeLibrary(mod));
    }
    ran = CreateEventA(NULL, TRUE, FALSE, NULL);
    line("check: starting a thread");
    t0 = GetTickCount();
    thread = (HANDLE)_beginthreadex(NULL, 0, check_thread, ran, 0, &tid);
    line("check: _beginthreadex returned %08lX, thread %08lX", (unsigned long)thread,
         (unsigned long)tid);
    if (thread) {
        waited = WaitForSingleObject(ran, 10000);
        line("check: the wait for the signal of the thread returned %lu after %lu ms",
             (unsigned long)waited, (unsigned long)(GetTickCount() - t0));
        waited = WaitForSingleObject(thread, 10000);
        line("check: the wait for the end of the thread returned %lu after %lu ms",
             (unsigned long)waited, (unsigned long)(GetTickCount() - t0));
        CloseHandle(thread);
    }
    SetEvent(s_checks_done);
}

/* Sets what the message filter answers from the words of the test. */
static void configure(void)
{
    if (word_is(0, "modal")) {
        if (word_is(3, "nowait")) {
            s_pending_answer = PENDINGMSG_WAITNOPROCESS;
        } else if (word_is(3, "cancel")) {
            s_cancel_after = word_num(4, 5000);
        }
        s_drain = has_word(1, "drain");
    } else if (word_is(0, "reject")) {
        if (word_is(3, "nofilter")) {
            s_no_filter = 1;
        } else if (word_is(3, "retry")) {
            s_retry_bound = word_num(4, 2000);
        }
    } else if (word_is(0, "unload")) {
        s_main_wait = unload_total() + 120000UL;
        SetUnhandledExceptionFilter(on_unhandled);
    } else if (word_is(0, "unloadfault")) {
        SetUnhandledExceptionFilter(on_unhandled);
    }
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    const char *p = cmd;
    char path[MAX_PATH];
    OSVERSIONINFOA ver;
    HANDLE thread;
    int i;

    (void)inst;
    (void)prev;
    (void)show;
    if (!next_word(&p, path, sizeof(path))) {
        return 2;
    }
    while (s_words < MAX_WORDS && next_word(&p, s_word[s_words], sizeof(s_word[0]))) {
        s_words++;
    }
    if (s_words == 0) {
        return 2;
    }
    s_out = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                        FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_out == INVALID_HANDLE_VALUE) {
        return 2;
    }
    InitializeCriticalSection(&s_log_lock);
    s_start = GetTickCount();

    ver.dwOSVersionInfoSize = sizeof(ver);
    if (!GetVersionExA(&ver)) {
        ver.dwMajorVersion = ver.dwMinorVersion = ver.dwBuildNumber = 0;
        ver.dwPlatformId = 0;
    }
    line("COMPROBE: process %lu, Windows %lu.%lu build %lu platform %lu, tick %lu",
         (unsigned long)GetCurrentProcessId(), (unsigned long)ver.dwMajorVersion,
         (unsigned long)ver.dwMinorVersion,
         (unsigned long)(ver.dwBuildNumber & 0xFFFF), (unsigned long)ver.dwPlatformId,
         (unsigned long)s_start);
    for (i = 0; i < s_words; i++) {
        line("COMPROBE: word %d \"%s\"", i, s_word[i]);
    }
    /* The taskbar exists once a user is logged on and the shell runs. */
    line("COMPROBE: the taskbar window is %08lX",
         (unsigned long)FindWindowA("Shell_TrayWnd", NULL));

    configure();
    s_com_ready = CreateEventA(NULL, TRUE, FALSE, NULL);
    s_com_done = CreateEventA(NULL, TRUE, FALSE, NULL);
    s_main_go = CreateEventA(NULL, TRUE, FALSE, NULL);
    s_checks_done = CreateEventA(NULL, TRUE, FALSE, NULL);
    thread = (HANDLE)_beginthreadex(NULL, 0, com_thread, NULL, 0, &s_com_tid);
    if (!s_com_ready || !s_com_done || !s_main_go || !s_checks_done || !thread) {
        line("main: cannot create the events or the thread, error %lu",
             (unsigned long)GetLastError());
        CloseHandle(s_out);
        return 0;
    }
    line("main: the com thread is %08lX", (unsigned long)s_com_tid);
    if (WaitForSingleObject(s_com_ready, 60000) != WAIT_OBJECT_0) {
        line("main: CoInitialize has not returned after 60 s");
    }

    if (word_is(0, "modal")) {
        main_modal();
    } else if (word_is(0, "die")) {
        main_die();
    } else if (word_is(0, "kill")) {
        main_kill();
    } else if (word_is(0, "unloadfault")) {
        main_unloadfault();
    }

    if (WaitForSingleObject(s_com_done, s_main_wait) != WAIT_OBJECT_0) {
        line("main: the com thread has not ended after %lu ms; ending the process",
             (unsigned long)s_main_wait);
        CloseHandle(s_out);
        ExitProcess(0);
    }
    line("End");
    CloseHandle(s_out);
    return 0;
}
