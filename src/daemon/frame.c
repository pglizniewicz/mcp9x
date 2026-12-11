/*
 * frame.c - frame header coding and bounds-checked payload access.
 */
#include "frame.h"

u16 get_u16(const u8 *p)
{
    return (u16)(p[0] | ((u16)p[1] << 8));
}

u32 get_u32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

void put_u16(u8 *p, u16 v)
{
    p[0] = (u8)v;
    p[1] = (u8)(v >> 8);
}

void put_u32(u8 *p, u32 v)
{
    p[0] = (u8)v;
    p[1] = (u8)(v >> 8);
    p[2] = (u8)(v >> 16);
    p[3] = (u8)(v >> 24);
}

void frame_decode(const u8 raw[MCP9X_HEADER_SIZE], Mcp9xHeader *h)
{
    h->magic[0] = raw[0];
    h->magic[1] = raw[1];
    h->magic[2] = raw[2];
    h->magic[3] = raw[3];
    h->version = raw[4];
    h->kind = raw[5];
    h->cmd_id = get_u16(raw + 6);
    h->flags = get_u16(raw + 8);
    h->status = get_u16(raw + 10);
    h->req_id = get_u32(raw + 12);
    h->timeout_ms = get_u32(raw + 16);
    h->payload_len = get_u32(raw + 20);
}

void frame_encode(const Mcp9xHeader *h, u8 raw[MCP9X_HEADER_SIZE])
{
    raw[0] = h->magic[0];
    raw[1] = h->magic[1];
    raw[2] = h->magic[2];
    raw[3] = h->magic[3];
    raw[4] = h->version;
    raw[5] = h->kind;
    put_u16(raw + 6, h->cmd_id);
    put_u16(raw + 8, h->flags);
    put_u16(raw + 10, h->status);
    put_u32(raw + 12, h->req_id);
    put_u32(raw + 16, h->timeout_ms);
    put_u32(raw + 20, h->payload_len);
}

int frame_check_request(const Mcp9xHeader *h, u32 max_payload)
{
    if (h->magic[0] != MCP9X_MAGIC0 || h->magic[1] != MCP9X_MAGIC1 ||
        h->magic[2] != MCP9X_MAGIC2 || h->magic[3] != MCP9X_MAGIC3) {
        return FRAME_BAD_MAGIC;
    }
    if (h->version != MCP9X_PROTO_VERSION) {
        return FRAME_BAD_VERSION;
    }
    if (h->kind != MCP9X_KIND_REQUEST) {
        return FRAME_BAD_KIND;
    }
    if (h->req_id == 0) {
        return FRAME_BAD_REQ_ID;
    }
    if (h->payload_len > max_payload) {
        return FRAME_TOO_LARGE;
    }
    return FRAME_OK;
}

void frame_fill(Mcp9xHeader *h, u8 kind, u16 cmd_id, u16 flags, u16 status,
                u32 req_id, u32 payload_len)
{
    h->magic[0] = MCP9X_MAGIC0;
    h->magic[1] = MCP9X_MAGIC1;
    h->magic[2] = MCP9X_MAGIC2;
    h->magic[3] = MCP9X_MAGIC3;
    h->version = MCP9X_PROTO_VERSION;
    h->kind = kind;
    h->cmd_id = cmd_id;
    h->flags = flags;
    h->status = status;
    h->req_id = req_id;
    h->timeout_ms = 0;
    h->payload_len = payload_len;
}

void rd_init(Reader *r, const u8 *data, u32 len)
{
    r->p = data;
    r->left = len;
    r->failed = 0;
}

const u8 *rd_bytes(Reader *r, u32 n)
{
    const u8 *p = r->p;

    if (r->failed || n > r->left) {
        r->failed = 1;
        return 0;
    }
    r->p += n;
    r->left -= n;
    return p;
}

u8 rd_u8(Reader *r)
{
    const u8 *p = rd_bytes(r, 1);

    return p ? p[0] : 0;
}

u16 rd_u16(Reader *r)
{
    const u8 *p = rd_bytes(r, 2);

    return p ? get_u16(p) : 0;
}

u32 rd_u32(Reader *r)
{
    const u8 *p = rd_bytes(r, 4);

    return p ? get_u32(p) : 0;
}

const u8 *rd_str(Reader *r, u16 *len)
{
    *len = rd_u16(r);
    return rd_bytes(r, *len);
}

const u8 *rd_blob(Reader *r, u32 *len)
{
    *len = rd_u32(r);
    return rd_bytes(r, *len);
}

int rd_cstr(Reader *r, char *out, u32 out_size)
{
    u16 len;
    const u8 *p = rd_str(r, &len);
    u32 i;

    if (out_size) {
        out[0] = '\0';
    }
    if (!p || (u32)len + 1 > out_size) {
        r->failed = 1;
        return 0;
    }
    for (i = 0; i < len; i++) {
        if (p[i] == 0) {
            r->failed = 1;
            out[0] = '\0';
            return 0;
        }
        out[i] = (char)p[i];
    }
    out[len] = '\0';
    return 1;
}
