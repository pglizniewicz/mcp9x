/*
 * frame.h - frame header coding and bounds-checked payload access.
 * Plain C89 without library calls: used by the daemon and by host tests.
 */
#ifndef MCP9X_FRAME_H
#define MCP9X_FRAME_H

#include "types.h"

u16 get_u16(const u8 *p);
u32 get_u32(const u8 *p);
void put_u16(u8 *p, u16 v);
void put_u32(u8 *p, u32 v);

/* Reads the 24 header bytes of the wire into *h. */
void frame_decode(const u8 raw[MCP9X_HEADER_SIZE], Mcp9xHeader *h);
/* Writes *h as the 24 header bytes of the wire. */
void frame_encode(const Mcp9xHeader *h, u8 raw[MCP9X_HEADER_SIZE]);

/* Reasons why the daemon does not accept a request header. */
#define FRAME_OK          0
#define FRAME_BAD_MAGIC   1
#define FRAME_BAD_VERSION 2
#define FRAME_BAD_KIND    3
#define FRAME_BAD_REQ_ID  4
#define FRAME_TOO_LARGE   5

/* Checks a header that a client sent. max_payload is the cap in force. */
int frame_check_request(const Mcp9xHeader *h, u32 max_payload);

/* Fills *h for a frame that the daemon sends. */
void frame_fill(Mcp9xHeader *h, u8 kind, u16 cmd_id, u16 flags, u16 status,
                u32 req_id, u32 payload_len);

/* Cursor over a received payload. A read past the end sets failed and
   returns 0; the caller checks failed once, after the last read. */
typedef struct {
    const u8 *p;
    u32       left;
    int       failed;
} Reader;

void rd_init(Reader *r, const u8 *data, u32 len);
u8  rd_u8(Reader *r);
u16 rd_u16(Reader *r);
u32 rd_u32(Reader *r);
/* Returns a pointer to n bytes inside the payload, or NULL. */
const u8 *rd_bytes(Reader *r, u32 n);
/* Reads a u16 length and that many bytes; *len gets the length. */
const u8 *rd_str(Reader *r, u16 *len);
/* Reads a u32 length and that many bytes; *len gets the length. */
const u8 *rd_blob(Reader *r, u32 *len);
/* Reads a str into out as a terminated string. Fails (and sets failed)
   when it does not fit out_size or contains a zero byte. */
int rd_cstr(Reader *r, char *out, u32 out_size);

#endif
