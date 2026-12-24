/*
 * worker.c - the worker process (MCP9X.EXE /worker): reads the settings,
 * collects the constant system data, creates every thread and then runs
 * the net thread on the main thread of the process.
 */
#include "mcp9x.h"

/*
 * An unhandled exception ends the process without the fault dialog, so
 * that the supervisor can start a new worker. The log gets the code of
 * the exception, its address and the file of the module at that address:
 * the code of an in-process COM server runs in this process, and an
 * exception of such a server at its unload reaches this filter (com.c).
 * A stack overflow ends the process without these lines: the thread can
 * have too little stack left to write them.
 */
static LONG WINAPI on_fault(EXCEPTION_POINTERS *info)
{
    const EXCEPTION_RECORD *rec = info->ExceptionRecord;
    MEMORY_BASIC_INFORMATION mem;
    char line[32 + MAX_PATH];
    char *name;

    if (rec->ExceptionCode == EXCEPTION_STACK_OVERFLOW) {
        TerminateProcess(GetCurrentProcess(), EXIT_FAULT);
    }
    name = str_put(line, "worker: the module there is ");
    log_text_x("worker: unhandled exception 0x", (u32)rec->ExceptionCode);
    log_text_x("worker: at the address 0x", (u32)rec->ExceptionAddress);
    if (VirtualQuery(rec->ExceptionAddress, &mem, sizeof(mem)) == sizeof(mem) &&
        mem.AllocationBase &&
        GetModuleFileNameA((HMODULE)mem.AllocationBase, name, MAX_PATH)) {
        log_text(line);
    }
    log_flush();
    TerminateProcess(GetCurrentProcess(), EXIT_FAULT);
    return EXCEPTION_EXECUTE_HANDLER;
}

typedef DWORD (WINAPI *RegisterServiceFn)(DWORD, DWORD);

/* Keeps the process running when the user logs off (Windows 9x only;
   the function is absent on the NT family). */
void register_service(void)
{
    RegisterServiceFn fn;

    fn = (RegisterServiceFn)GetProcAddress(GetModuleHandleA("KERNEL32.DLL"),
                                           "RegisterServiceProcess");
    if (fn) {
        fn(0, 1);
    }
}

static void open_shared(void)
{
    HANDLE map = OpenFileMappingA(FILE_MAP_WRITE, FALSE, NAME_SHARED);
    Shared *view;

    if (!map) {
        return;                 /* started by hand, without a supervisor */
    }
    view = (Shared *)MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(Shared));
    if (view && view->magic == SHARED_MAGIC) {
        g_shared = view;
    }
}

int worker_main(void)
{
    int code;

    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    SetUnhandledExceptionFilter(on_fault);
    register_service();

    if (config_load() != 0) {
        return EXIT_CONFIG;
    }
    open_shared();
    g_shared->worker_pid = GetCurrentProcessId();
    log_init();
    log_text("worker: start");
    sysinfo_gather();
    driver_open();
    com_init();
    if (jobs_init() != 0 || threads_start() != 0) {
        log_text("worker: cannot create the threads");
        log_flush();
        return EXIT_INIT;
    }
    code = net_run();
    com_stop();
    log_text_u("worker: exit code ", (u32)code);
    log_flush();
    return code;
}
