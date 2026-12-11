/*
 * buf.h - growable byte buffer for building payloads, and the memory
 * functions of the daemon.
 *
 * The daemon allocates with HeapAlloc on the process heap (mem.c): that
 * call was measured to return while Win16Mutex is held (docs/STALL.md).
 * Host tests provide the same three functions on top of malloc.
 */
#ifndef MCP9X_BUF_H
#define MCP9X_BUF_H

#include "types.h"

void *mem_alloc(u32 size);
void *mem_realloc(void *p, u32 size);
void  mem_free(void *p);

typedef struct {
    u8  *data;
    u32  len;
    u32  cap;
    int  failed;    /* an allocation failed; the content is not complete */
} Buf;

void buf_init(Buf *b);
void buf_free(Buf *b);
/* Makes room for n more bytes and returns where they go, or NULL. */
u8  *buf_extend(Buf *b, u32 n);
void buf_u8(Buf *b, u8 v);
void buf_u16(Buf *b, u16 v);
void buf_u32(Buf *b, u32 v);
void buf_bytes(Buf *b, const void *p, u32 n);
/* u16 length, then the bytes. A string longer than 65535 bytes is cut. */
void buf_str(Buf *b, const char *s, u32 n);
/* The same for a terminated string. */
void buf_cstr(Buf *b, const char *s);
/* u32 length, then the bytes. */
void buf_blob(Buf *b, const void *p, u32 n);
/* Overwrites four bytes at offset with v (for lengths known afterwards). */
void buf_patch_u32(Buf *b, u32 offset, u32 v);

#endif
