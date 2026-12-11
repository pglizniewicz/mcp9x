/*
 * reg.c - registry commands (docs/PROTOCOL.md, REG). They run on the io
 * worker; the registry calls were measured to return while Win16Mutex is
 * held (docs/STALL.md).
 */
#include "mcp9x.h"

#define MAX_KEY_PATH   512
#define MAX_NAME       1024
#define MAX_VALUE_DATA 0x100000UL

static int valid_root(u32 root)
{
    return root == (u32)HKEY_CLASSES_ROOT || root == (u32)HKEY_CURRENT_USER ||
           root == (u32)HKEY_LOCAL_MACHINE || root == (u32)HKEY_USERS ||
           root == (u32)HKEY_CURRENT_CONFIG || root == (u32)HKEY_DYN_DATA;
}

/* Reads root and path; returns 1 when both are valid. */
static int read_key(Job *job, Reader *r, HKEY *root, char *path)
{
    u32 v = rd_u32(r);

    rd_cstr(r, path, MAX_KEY_PATH);
    if (r->failed || !valid_root(v)) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return 0;
    }
    *root = (HKEY)v;
    return 1;
}

/* Opens root\path. With an empty path the result is the root itself. */
static LONG open_key(HKEY root, const char *path, REGSAM access, HKEY *key)
{
    if (path[0] == '\0') {
        *key = root;
        return ERROR_SUCCESS;
    }
    return RegOpenKeyExA(root, path, 0, access, key);
}

static void close_key(HKEY root, HKEY key)
{
    if (key != root) {
        RegCloseKey(key);
    }
}

void reg_enum(Job *job)
{
    char path[MAX_KEY_PATH], name[MAX_NAME];
    Reader r;
    HKEY root, key;
    u32 max_items, max_data, count, at;
    int truncated = 0;
    DWORD i;
    LONG rc;

    rd_init(&r, job->in, job->in_len);
    if (!read_key(job, &r, &root, path)) {
        return;
    }
    max_items = rd_u32(&r);
    max_data = rd_u32(&r);
    if (r.failed) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (max_items == 0) {
        max_items = 1000;
    }
    rc = open_key(root, path, KEY_READ, &key);
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
        return;
    }
    buf_u8(&job->out, 0);

    at = job->out.len;
    buf_u32(&job->out, 0);
    count = 0;
    for (i = 0;; i++) {
        DWORD n = sizeof(name);

        rc = RegEnumKeyExA(key, i, name, &n, NULL, NULL, NULL, NULL);
        if (rc != ERROR_SUCCESS) {
            break;
        }
        if (count == max_items) {
            truncated = 1;
            break;
        }
        buf_str(&job->out, name, n);
        count++;
    }
    buf_patch_u32(&job->out, at, count);

    at = job->out.len;
    buf_u32(&job->out, 0);
    count = 0;
    for (i = 0;; i++) {
        DWORD n = sizeof(name), type = 0, size = 0;

        rc = RegEnumValueA(key, i, name, &n, NULL, &type, NULL, &size);
        if (rc != ERROR_SUCCESS && rc != ERROR_MORE_DATA) {
            break;
        }
        if (count == max_items) {
            truncated = 1;
            break;
        }
        buf_str(&job->out, name, n);
        buf_u32(&job->out, type);
        buf_u32(&job->out, size);
        if (max_data == 0 || size == 0 || size > MAX_VALUE_DATA) {
            buf_u32(&job->out, 0);
        } else {
            u8 *data = (u8 *)mem_alloc(size);
            DWORD got = size;

            if (data && RegQueryValueExA(key, name, NULL, NULL, data, &got) == ERROR_SUCCESS) {
                buf_blob(&job->out, data, got < max_data ? got : max_data);
            } else {
                buf_u32(&job->out, 0);
            }
            mem_free(data);
        }
        count++;
    }
    buf_patch_u32(&job->out, at, count);
    close_key(root, key);
    if (!job->out.failed) {
        job->out.data[0] = (u8)truncated;
    }
}

void reg_get(Job *job)
{
    char path[MAX_KEY_PATH], name[MAX_NAME];
    Reader r;
    HKEY root, key;
    DWORD type = 0, size = 0;
    LONG rc;
    u8 *dst;

    rd_init(&r, job->in, job->in_len);
    if (!read_key(job, &r, &root, path)) {
        return;
    }
    rd_cstr(&r, name, sizeof(name));
    if (r.failed) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    rc = open_key(root, path, KEY_READ, &key);
    if (rc == ERROR_SUCCESS) {
        rc = RegQueryValueExA(key, name, NULL, &type, NULL, &size);
        if (rc == ERROR_SUCCESS && size > MAX_VALUE_DATA) {
            close_key(root, key);
            job_fail(job, MCP9X_E_TOO_LARGE);
            return;
        }
        if (rc == ERROR_SUCCESS) {
            buf_u32(&job->out, type);
            buf_u32(&job->out, size);
            dst = buf_extend(&job->out, size);
            if (dst) {
                DWORD got = size;

                rc = RegQueryValueExA(key, name, NULL, NULL, dst, &got);
                if (rc == ERROR_SUCCESS && got < size) {
                    job->out.len -= size - got;
                    buf_patch_u32(&job->out, 4, got);
                }
            }
        }
        close_key(root, key);
    }
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
    }
}

void reg_set(Job *job)
{
    char path[MAX_KEY_PATH], name[MAX_NAME];
    Reader r;
    HKEY root, key;
    const u8 *data;
    u32 type, len;
    LONG rc;

    rd_init(&r, job->in, job->in_len);
    if (!read_key(job, &r, &root, path)) {
        return;
    }
    rd_cstr(&r, name, sizeof(name));
    type = rd_u32(&r);
    data = rd_blob(&r, &len);
    if (r.failed || r.left != 0) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    rc = open_key(root, path, KEY_SET_VALUE, &key);
    if (rc == ERROR_SUCCESS) {
        rc = RegSetValueExA(key, name, 0, type, data, len);
        close_key(root, key);
    }
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
    }
}

void reg_create_key(Job *job)
{
    char path[MAX_KEY_PATH];
    Reader r;
    HKEY root, key;
    DWORD disposition = 0;
    LONG rc;

    rd_init(&r, job->in, job->in_len);
    if (!read_key(job, &r, &root, path)) {
        return;
    }
    if (path[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    rc = RegCreateKeyExA(root, path, 0, NULL, REG_OPTION_NON_VOLATILE, KEY_WRITE, NULL, &key,
                         &disposition);
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
        return;
    }
    RegCloseKey(key);
    buf_u32(&job->out, disposition == REG_CREATED_NEW_KEY);
}

void reg_delete_value(Job *job)
{
    char path[MAX_KEY_PATH], name[MAX_NAME];
    Reader r;
    HKEY root, key;
    LONG rc;

    rd_init(&r, job->in, job->in_len);
    if (!read_key(job, &r, &root, path)) {
        return;
    }
    rd_cstr(&r, name, sizeof(name));
    if (r.failed) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    rc = open_key(root, path, KEY_SET_VALUE, &key);
    if (rc == ERROR_SUCCESS) {
        rc = RegDeleteValueA(key, name);
        close_key(root, key);
    }
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
    }
}

/*
 * Deletes parent\name with its subkeys. RegDeleteKey does that by itself
 * on Windows 9x and refuses a key with subkeys on the NT family; deleting
 * the subkeys first gives the same result on both. depth bounds the
 * recursion.
 */
static LONG delete_tree(HKEY parent, const char *name, int depth)
{
    char sub[MAX_PATH];
    HKEY key;
    LONG rc;

    if (depth > 32) {
        return ERROR_ACCESS_DENIED;
    }
    rc = RegOpenKeyExA(parent, name, 0, KEY_READ | KEY_WRITE, &key);
    if (rc != ERROR_SUCCESS) {
        return rc;
    }
    for (;;) {
        DWORD n = sizeof(sub);

        if (RegEnumKeyExA(key, 0, sub, &n, NULL, NULL, NULL, NULL) != ERROR_SUCCESS) {
            break;
        }
        rc = delete_tree(key, sub, depth + 1);
        if (rc != ERROR_SUCCESS) {
            RegCloseKey(key);
            return rc;
        }
    }
    RegCloseKey(key);
    return RegDeleteKeyA(parent, name);
}

void reg_delete_key(Job *job)
{
    char path[MAX_KEY_PATH];
    Reader r;
    HKEY root, key;
    DWORD subkeys = 0;
    u8 recursive;
    LONG rc;

    rd_init(&r, job->in, job->in_len);
    if (!read_key(job, &r, &root, path)) {
        return;
    }
    recursive = rd_u8(&r);
    if (r.failed || path[0] == '\0') {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    if (!job_allowed(job, MCP9X_W_GENERAL)) {
        return;
    }
    rc = RegOpenKeyExA(root, path, 0, KEY_READ, &key);
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
        return;
    }
    RegQueryInfoKeyA(key, NULL, NULL, NULL, &subkeys, NULL, NULL, NULL, NULL, NULL, NULL, NULL);
    RegCloseKey(key);
    if (subkeys && !recursive) {
        job_fail(job, MCP9X_E_BAD_ARGS);
        return;
    }
    rc = delete_tree(root, path, 0);
    if (rc != ERROR_SUCCESS) {
        job_fail_win32(job, (DWORD)rc);
    }
}
