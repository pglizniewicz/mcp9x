/*
 * comwire.c - the wire form of the values of the COM commands
 * (docs/PROTOCOL.md, COM, "Values").
 */
#include "comwire.h"

int cw_read(Reader *r, CwValue *v)
{
    u32 i;

    v->tag = rd_u8(r);
    v->dims = 0;
    v->vt = 0;
    v->num = 0;
    v->bytes = 0;
    v->len = 0;
    v->lower[0] = v->lower[1] = 0;
    v->count[0] = v->count[1] = 0;
    v->elements = 0;
    if (r->failed) {
        return 0;
    }
    switch (v->tag) {
    case MCP9X_COM_V_EMPTY:
    case MCP9X_COM_V_NULL:
    case MCP9X_COM_V_MISSING:
        break;
    case MCP9X_COM_V_I2:
        v->num = rd_u16(r);
        if (v->num & 0x8000UL) {
            v->num |= 0xFFFF0000UL;
        }
        break;
    case MCP9X_COM_V_I4:
    case MCP9X_COM_V_DISPATCH:
    case MCP9X_COM_V_ERROR:
        v->num = rd_u32(r);
        break;
    case MCP9X_COM_V_BOOL:
        v->num = rd_u8(r);
        if (v->num > 1) {
            r->failed = 1;
        }
        break;
    case MCP9X_COM_V_UI1:
        v->num = rd_u8(r);
        break;
    case MCP9X_COM_V_R4:
        v->len = 4;
        v->bytes = rd_bytes(r, 4);
        break;
    case MCP9X_COM_V_R8:
    case MCP9X_COM_V_CY:
    case MCP9X_COM_V_DATE:
        v->len = 8;
        v->bytes = rd_bytes(r, 8);
        break;
    case MCP9X_COM_V_COERCED:
        v->vt = rd_u16(r);
        /* fall through */
    case MCP9X_COM_V_BSTR:
        v->bytes = rd_blob(r, &v->len);
        if (v->len & 1) {
            r->failed = 1;
        }
        break;
    case MCP9X_COM_V_UNSUPPORTED:
        v->vt = rd_u16(r);
        break;
    case MCP9X_COM_V_ARRAY:
        v->dims = rd_u8(r);
        if (v->dims != 1 && v->dims != 2) {
            r->failed = 1;
            break;
        }
        v->elements = 1;
        for (i = 0; i < v->dims; i++) {
            v->lower[i] = rd_u32(r);
            v->count[i] = rd_u32(r);
        }
        if (r->failed) {
            break;
        }
        /* An array with a dimension of no elements has no elements. */
        for (i = 0; i < v->dims; i++) {
            if (v->count[i] == 0) {
                v->elements = 0;
            }
        }
        /* Every element has at least its tag, so an array has no more
           elements than bytes are left. Each count is compared before
           the product is made, which then fits 32 bits. */
        for (i = 0; v->elements != 0 && i < v->dims; i++) {
            if (v->elements > r->left / v->count[i]) {
                r->failed = 1;
                break;
            }
            v->elements *= v->count[i];
        }
        break;
    default:
        r->failed = 1;
        break;
    }
    if (r->failed) {
        v->bytes = 0;
        v->len = 0;
        v->elements = 0;
        return 0;
    }
    return 1;
}

void cw_write(Buf *b, const CwValue *v)
{
    u32 i;

    buf_u8(b, v->tag);
    switch (v->tag) {
    case MCP9X_COM_V_I2:
        buf_u16(b, (u16)(v->num & 0xFFFFUL));
        break;
    case MCP9X_COM_V_I4:
    case MCP9X_COM_V_DISPATCH:
    case MCP9X_COM_V_ERROR:
        buf_u32(b, v->num);
        break;
    case MCP9X_COM_V_BOOL:
    case MCP9X_COM_V_UI1:
        buf_u8(b, (u8)(v->num & 0xFFUL));
        break;
    case MCP9X_COM_V_R4:
        buf_bytes(b, v->bytes, 4);
        break;
    case MCP9X_COM_V_R8:
    case MCP9X_COM_V_CY:
    case MCP9X_COM_V_DATE:
        buf_bytes(b, v->bytes, 8);
        break;
    case MCP9X_COM_V_COERCED:
        buf_u16(b, v->vt);
        /* fall through */
    case MCP9X_COM_V_BSTR:
        buf_blob(b, v->bytes, v->len);
        break;
    case MCP9X_COM_V_UNSUPPORTED:
        buf_u16(b, v->vt);
        break;
    case MCP9X_COM_V_ARRAY:
        buf_u8(b, v->dims);
        for (i = 0; i < v->dims && i < 2; i++) {
            buf_u32(b, v->lower[i]);
            buf_u32(b, v->count[i]);
        }
        break;
    default:
        /* EMPTY, NULL, MISSING: the tag alone. */
        break;
    }
}

/* Whether the bounds are ones that a request may have: no dimension has
   more than MCP9X_COM_MAX_COUNT elements, and the last index of every
   dimension, lower + count - 1, fits an i32. In 32-bit unsigned
   arithmetic 0x7FFFFFFF - lower is the distance from the lower bound to
   the highest index, for a negative lower bound too. */
static int bounds_fit(const CwValue *v)
{
    u32 i;

    for (i = 0; i < v->dims; i++) {
        u32 room = (0x7FFFFFFFUL - v->lower[i]) & 0xFFFFFFFFUL;

        if (v->count[i] > MCP9X_COM_MAX_COUNT) {
            return 0;
        }
        if (v->count[i] != 0 && v->count[i] - 1 > room) {
            return 0;
        }
    }
    return 1;
}

/* depth: the arrays that the values are inside. */
static int check_values(Reader *r, u32 count, int side, u32 depth)
{
    CwValue v;
    u32 i;

    for (i = 0; i < count; i++) {
        if (!cw_read(r, &v)) {
            return 0;
        }
        switch (v.tag) {
        case MCP9X_COM_V_MISSING:
            if (side != CW_REQUEST || depth != 0) {
                return 0;
            }
            break;
        case MCP9X_COM_V_COERCED:
        case MCP9X_COM_V_UNSUPPORTED:
            if (side != CW_RESPONSE) {
                return 0;
            }
            break;
        case MCP9X_COM_V_ARRAY:
            if (depth >= MCP9X_COM_MAX_DEPTH ||
                (side == CW_REQUEST && !bounds_fit(&v)) ||
                !check_values(r, v.elements, side, depth + 1)) {
                return 0;
            }
            break;
        default:
            break;
        }
    }
    return 1;
}

int cw_check(const u8 *data, u32 len, u32 count, int side, u32 *used)
{
    Reader r;

    rd_init(&r, data, len);
    *used = 0;
    if (!check_values(&r, count, side, 0)) {
        return 0;
    }
    *used = len - r.left;
    return 1;
}
