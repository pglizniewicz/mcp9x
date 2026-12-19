/*
 * comwire.h - the wire form of the values of the COM commands
 * (docs/PROTOCOL.md, COM, "Values"). It is plain C89, calls no library
 * function and uses no floating point; the daemon and the host tests use
 * it.
 */
#ifndef MCP9X_COMWIRE_H
#define MCP9X_COMWIRE_H

#include "buf.h"
#include "frame.h"

/* One value. Of an array it has the bounds; the elements are the values
   that follow it. */
typedef struct {
    u8        tag;          /* MCP9X_COM_V_* */
    u8        dims;         /* ARRAY: 1 or 2 */
    u16       vt;           /* COERCED, UNSUPPORTED: the VARTYPE */
    u32       num;          /* I2 and I4: the bits, those of an I2 extended
                               with its sign; DISPATCH, ERROR, BOOL, UI1:
                               the number */
    const u8 *bytes;        /* R4: 4 bytes of the wire; R8, CY, DATE: 8;
                               BSTR, COERCED: the UTF-16LE text */
    u32       len;          /* bytes at `bytes` */
    u32       lower[2];     /* ARRAY: the lower bounds, the bits of an i32 */
    u32       count[2];     /* ARRAY: the elements of each dimension */
    u32       elements;     /* ARRAY: the values that follow */
} CwValue;

#define CW_REQUEST  0
#define CW_RESPONSE 1

/*
 * Reads one value at r: the tag and its content, of an array the bounds.
 * `bytes` points into the payload. Returns 1, or 0 with r->failed set
 * when the bytes are no value: the payload ends before the value does,
 * the tag is none of the table, a BOOL is not 0 or 1, a text has an odd
 * length, an array has a number of dimensions other than 1 or 2, or an
 * array has more elements than bytes are left.
 */
int cw_read(Reader *r, CwValue *v);

/* Appends the value: the tag and its content, of an array the bounds. */
void cw_write(Buf *b, const CwValue *v);

/*
 * Checks `count` values in a row, with the elements of their arrays,
 * for the side that receives them (CW_REQUEST: what the daemon accepts
 * as arguments; CW_RESPONSE: what a client accepts). Beyond cw_read():
 * MISSING only in a request and not inside an array; COERCED and
 * UNSUPPORTED only in a response; arrays inside arrays to
 * MCP9X_COM_MAX_DEPTH levels; in a request no dimension of more than
 * MCP9X_COM_MAX_COUNT elements, and none whose last index is above
 * 2147483647. Returns 1 and the bytes that the values take in *used, or
 * 0.
 */
int cw_check(const u8 *data, u32 len, u32 count, int side, u32 *used);

#endif
