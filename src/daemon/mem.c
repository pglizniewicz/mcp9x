/*
 * mem.c - memory and string helpers of the daemon.
 *
 * HeapAlloc on the process heap was measured to return while Win16Mutex
 * is held (docs/STALL.md), so every thread, the net thread included,
 * allocates through these functions.
 */
#include "mcp9x.h"

void *mem_alloc(u32 size)
{
    return HeapAlloc(GetProcessHeap(), 0, size ? size : 1);
}

void *mem_realloc(void *p, u32 size)
{
    return HeapReAlloc(GetProcessHeap(), 0, p, size ? size : 1);
}

void mem_free(void *p)
{
    if (p) {
        HeapFree(GetProcessHeap(), 0, p);
    }
}

void mem_copy(void *dst, const void *src, u32 n)
{
    u8 *d = (u8 *)dst;
    const u8 *s = (const u8 *)src;

    while (n--) {
        *d++ = *s++;
    }
}

void mem_zero(void *dst, u32 n)
{
    u8 *d = (u8 *)dst;

    while (n--) {
        *d++ = 0;
    }
}

u32 str_len(const char *s)
{
    u32 n = 0;

    while (s[n]) {
        n++;
    }
    return n;
}

char *str_put(char *dst, const char *src)
{
    while (*src) {
        *dst++ = *src++;
    }
    *dst = '\0';
    return dst;
}

char *str_put_u(char *dst, u32 v)
{
    char tmp[12];
    int n = 0;

    do {
        tmp[n++] = (char)('0' + v % 10);
        v /= 10;
    } while (v);
    while (n) {
        *dst++ = tmp[--n];
    }
    *dst = '\0';
    return dst;
}
