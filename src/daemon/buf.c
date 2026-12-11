/*
 * buf.c - growable byte buffer for building payloads.
 */
#include "buf.h"
#include "frame.h"

void buf_init(Buf *b)
{
    b->data = 0;
    b->len = 0;
    b->cap = 0;
    b->failed = 0;
}

void buf_free(Buf *b)
{
    if (b->data) {
        mem_free(b->data);
    }
    buf_init(b);
}

u8 *buf_extend(Buf *b, u32 n)
{
    u8 *p;

    if (b->failed || n > 0x7FFFFFFFUL - b->len) {
        b->failed = 1;
        return 0;
    }
    if (b->len + n > b->cap) {
        u32 cap = b->cap ? b->cap : 256;
        u8 *grown;

        while (cap < b->len + n) {
            cap *= 2;
        }
        grown = (u8 *)(b->data ? mem_realloc(b->data, cap) : mem_alloc(cap));
        if (!grown) {
            b->failed = 1;
            return 0;
        }
        b->data = grown;
        b->cap = cap;
    }
    p = b->data + b->len;
    b->len += n;
    return p;
}

void buf_u8(Buf *b, u8 v)
{
    u8 *p = buf_extend(b, 1);

    if (p) {
        p[0] = v;
    }
}

void buf_u16(Buf *b, u16 v)
{
    u8 *p = buf_extend(b, 2);

    if (p) {
        put_u16(p, v);
    }
}

void buf_u32(Buf *b, u32 v)
{
    u8 *p = buf_extend(b, 4);

    if (p) {
        put_u32(p, v);
    }
}

void buf_bytes(Buf *b, const void *src, u32 n)
{
    u8 *p = buf_extend(b, n);
    const u8 *s = (const u8 *)src;
    u32 i;

    if (p) {
        for (i = 0; i < n; i++) {
            p[i] = s[i];
        }
    }
}

void buf_str(Buf *b, const char *s, u32 n)
{
    if (n > 0xFFFFUL) {
        n = 0xFFFFUL;
    }
    buf_u16(b, (u16)n);
    buf_bytes(b, s, n);
}

void buf_cstr(Buf *b, const char *s)
{
    u32 n = 0;

    while (s[n]) {
        n++;
    }
    buf_str(b, s, n);
}

void buf_patch_u32(Buf *b, u32 offset, u32 v)
{
    if (!b->failed && offset + 4 <= b->len) {
        put_u32(b->data + offset, v);
    }
}

void buf_blob(Buf *b, const void *p, u32 n)
{
    buf_u32(b, n);
    buf_bytes(b, p, n);
}
