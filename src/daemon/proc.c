/*
 * proc.c - process commands (docs/PROTOCOL.md, PROC).
 *
 * PROC_LIST and the memory commands run on the io worker. PROC_EXEC and
 * PROC_KILL run on an exec thread: CreateProcess and TerminateProcess
 * wait while a 16-bit task holds Win16Mutex (docs/STALL.md).
 */
#include "mcp9x.h"

#include <tlhelp32.h>

#define MAX_MEM 0x100000UL

void proc_list(Job *job)
{
    PROCESSENTRY32 pe;
    HANDLE snap;
    u32 count = 0;

    snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) {
        job_fail_win32(job, GetLastError());
        return;
    }
    buf_u32(&job->out, 0);
    mem_zero(&pe, sizeof(pe));
    pe.dwSize = sizeof(pe);
    if (Process32First(snap, &pe)) {
        do {
            buf_u32(&job->out, pe.th32ProcessID);
            buf_u32(&job->out, pe.th32ParentProcessID);
            buf_u32(&job->out, pe.cntThreads);
            buf_u32(&job->out, (u32)pe.pcPriClassBase);
            buf_cstr(&job->out, pe.szExeFile);
            count++;
            pe.dwSize = sizeof(pe);
        } while (Process32Next(snap, &pe));
    }
    CloseHandle(snap);
    buf_patch_u32(&job->out, 0, count);
}

void proc_kill(Job *job)
{
    Reader r;
    HANDLE proc;
    u32 pid, code;

    rd_init(&r, job->in, job->in_len);
    pid = rd_u32(&r);
    code = rd_u32(&r);
    if (r.failed || pid == GetCurrentProcessId()) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    proc = OpenProcess(PROCESS_TERMINATE, FALSE, pid);
    if (!proc) {
        job_fail_win32(job, GetLastError());
        return;
    }
    if (!TerminateProcess(proc, code)) {
        job_fail_win32(job, GetLastError());
    }
    CloseHandle(proc);
}

/* Appends up to max bytes of the file to out as a blob. */
static void append_file(Buf *out, const char *path, u32 max)
{
    HANDLE file;
    DWORD size, got = 0;
    u32 at = out->len;
    u8 *dst;

    buf_u32(out, 0);
    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                       OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        return;
    }
    size = GetFileSize(file, NULL);
    if (size == 0xFFFFFFFFUL) {
        size = 0;
    }
    if (size > max) {
        size = max;
    }
    dst = buf_extend(out, size);
    if (dst) {
        ReadFile(file, dst, size, &got, NULL);
        out->len -= size - got;
        buf_patch_u32(out, at, got);
    }
    CloseHandle(file);
}

void proc_exec(Job *job)
{
    static const char redirect[] = " > ";
    char command[1024], dir[MAX_PATH], temp_dir[MAX_PATH], temp[MAX_PATH], shell[MAX_PATH];
    char line[1024 + 2 * MAX_PATH + 16];
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    Reader r;
    u32 flags, wait_ms, max_output;
    DWORD code = 0;
    int exited = 0, capture;

    rd_init(&r, job->in, job->in_len);
    flags = rd_u32(&r);
    wait_ms = rd_u32(&r);
    max_output = rd_u32(&r);
    rd_cstr(&r, command, sizeof(command));
    rd_cstr(&r, dir, sizeof(dir));
    if (r.failed || command[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    if (max_output == 0) {
        max_output = 65536;
    }
    if (max_output > MAX_MEM) {
        max_output = MAX_MEM;
    }
    capture = (flags & MCP9X_EXEC_CAPTURE) != 0;

    mem_zero(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_SHOWNORMAL;
    if (flags & MCP9X_EXEC_MINIMIZE) {
        si.wShowWindow = SW_SHOWMINNOACTIVE;
    }
    if ((flags & MCP9X_EXEC_HIDE) || capture) {
        si.wShowWindow = SW_HIDE;
    }

    temp[0] = '\0';
    if (capture) {
        char *p;

        /* The file name has to be one that COMMAND.COM takes after ">":
           GetTempFileName makes an 8.3 name; the directory is made short. */
        if (!GetTempPathA(sizeof(temp_dir), temp_dir) ||
            !GetTempFileNameA(temp_dir, "MC9", 0, temp)) {
            job_fail_win32(job, GetLastError());
            return;
        }
        GetShortPathNameA(temp, temp, sizeof(temp));
        if (!GetEnvironmentVariableA("COMSPEC", shell, sizeof(shell))) {
            str_put(shell, "COMMAND.COM");
        }
        p = str_put(line, shell);
        p = str_put(p, " /C ");
        p = str_put(p, command);
        p = str_put(p, redirect);
        str_put(p, temp);
    } else {
        str_put(line, command);
    }

    if (!CreateProcessA(NULL, line, NULL, NULL, FALSE, 0, NULL, dir[0] ? dir : NULL, &si, &pi)) {
        DWORD err = GetLastError();

        if (temp[0]) {
            DeleteFileA(temp);
        }
        job_fail_win32(job, err);
        return;
    }
    CloseHandle(pi.hThread);
    if (capture || (flags & MCP9X_EXEC_WAIT)) {
        if (WaitForSingleObject(pi.hProcess, wait_ms) == WAIT_OBJECT_0) {
            exited = 1;
            GetExitCodeProcess(pi.hProcess, &code);
        }
    }
    CloseHandle(pi.hProcess);

    buf_u32(&job->out, pi.dwProcessId);
    buf_u8(&job->out, (u8)exited);
    buf_u32(&job->out, code);
    if (capture) {
        append_file(&job->out, temp, max_output);
        /* Fails while the program still runs and has the file open; the
           file then stays in the temporary directory. */
        DeleteFileA(temp);
    } else {
        buf_u32(&job->out, 0);
    }
}

void proc_read_mem(Job *job)
{
    Reader r;
    HANDLE proc;
    u32 pid, address, length;
    DWORD got = 0;
    u8 *dst;

    rd_init(&r, job->in, job->in_len);
    pid = rd_u32(&r);
    address = rd_u32(&r);
    length = rd_u32(&r);
    if (r.failed || length > MAX_MEM) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    proc = OpenProcess(PROCESS_VM_READ, FALSE, pid);
    if (!proc) {
        job_fail_win32(job, GetLastError());
        return;
    }
    buf_u32(&job->out, length);
    dst = buf_extend(&job->out, length);
    if (dst) {
        if (!ReadProcessMemory(proc, (LPCVOID)address, dst, length, &got)) {
            job_fail_win32(job, GetLastError());
        } else if (got < length) {
            /* The blob holds the bytes that the call reported as read. */
            job->out.len -= length - got;
            buf_patch_u32(&job->out, 0, got);
        }
    }
    CloseHandle(proc);
}

void proc_write_mem(Job *job)
{
    Reader r;
    HANDLE proc;
    const u8 *data;
    u32 pid, address, length;
    DWORD put = 0;

    rd_init(&r, job->in, job->in_len);
    pid = rd_u32(&r);
    address = rd_u32(&r);
    data = rd_blob(&r, &length);
    if (r.failed || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_PROCMEM)) {
        return;
    }
    proc = OpenProcess(PROCESS_VM_WRITE | PROCESS_VM_OPERATION, FALSE, pid);
    if (!proc) {
        job_fail_win32(job, GetLastError());
        return;
    }
    if (!WriteProcessMemory(proc, (LPVOID)address, (LPVOID)data, length, &put)) {
        job_fail_win32(job, GetLastError());
    }
    CloseHandle(proc);
}
