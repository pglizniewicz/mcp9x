/*
 * describe.h - the text of a VARIANT, for Describe of the test object
 * (testobj.c) and for MODALCLI, which writes what it received. One module
 * of each program includes this file after <windows.h> and <oleauto.h>
 * with NONAMELESSUNION defined.
 *
 * The text of a value:
 *
 *   E, N                 VT_EMPTY, VT_NULL
 *   I2:n, I4:n, U1:n     the number in decimal
 *   B:0, B:1             VT_BOOL
 *   X:hhhhhhhh           VT_ERROR, the SCODE
 *   R4:h, R8:h, CY:h, D:h  the bytes of the number in hexadecimal, the
 *                        highest byte first (VT_DATE is D)
 *   S:text               VT_BSTR, the characters as they are
 *   O, O0                VT_DISPATCH with an object, and without
 *   K, K0                VT_UNKNOWN with an object, and without
 *   A1[l:c](e,e,...)     a VT_ARRAY | VT_VARIANT of one dimension: the
 *                        lower bound, the number of elements, and the
 *                        text of each element
 *   A2[l:c][l:c](e,...)  the same of two dimensions; the elements row by
 *                        row, the second index changing fastest
 *   A1/t[l:c](e,...)     an array of the element type t (a decimal
 *                        VARTYPE) of one of the types above
 *   ?t                   a value of another type t; inside an array of
 *                        such a type each element is ?
 *
 * An array of more than two dimensions has its bounds and "(...)" for
 * its elements. The elements are read one by one with
 * SafeArrayGetElement and the indexes of the element, so the text does
 * not depend on how the memory of the array is ordered.
 */
#ifndef DESCRIBE_H
#define DESCRIBE_H

#define DESCRIBE_CHARS  4000
#define DESCRIBE_DEPTH  8

typedef struct DescText {
    OLECHAR text[DESCRIBE_CHARS + 1];
    UINT    len;
    BOOL    cut;        /* the text did not fit */
} DescText;

static void desc_char(DescText *t, OLECHAR c)
{
    if (t->len < DESCRIBE_CHARS) {
        t->text[t->len++] = c;
        t->text[t->len] = 0;
    } else {
        t->cut = TRUE;
    }
}

static void desc_ascii(DescText *t, const char *s)
{
    while (*s) {
        desc_char(t, (OLECHAR)(unsigned char)*s++);
    }
}

static void desc_long(DescText *t, long n)
{
    char buf[16];

    wsprintfA(buf, "%ld", n);
    desc_ascii(t, buf);
}

/* The n bytes at p as hexadecimal digits, the last byte first. */
static void desc_hex(DescText *t, const BYTE *p, UINT n)
{
    char buf[4];

    while (n > 0) {
        n--;
        wsprintfA(buf, "%02X", (UINT)p[n]);
        desc_ascii(t, buf);
    }
}

static void desc_value(DescText *t, const VARIANT *v, int depth);

/* The text of one element of an array of the element type vt; raw has
   the bytes that SafeArrayGetElement gave. */
static void desc_element(DescText *t, VARTYPE vt, void *raw, int depth)
{
    VARIANT v;

    VariantInit(&v);
    switch (vt) {
    case VT_VARIANT:
        desc_value(t, (VARIANT *)raw, depth);
        return;
    case VT_I2:
    case VT_BOOL:
        V_I2(&v) = *(SHORT *)raw;
        break;
    case VT_I4:
    case VT_ERROR:
    case VT_R4:
        V_I4(&v) = *(LONG *)raw;
        break;
    case VT_UI1:
        V_UI1(&v) = *(BYTE *)raw;
        break;
    case VT_R8:
    case VT_CY:
    case VT_DATE:
        memcpy(&V_I4(&v), raw, 8);
        break;
    case VT_BSTR:
        V_BSTR(&v) = *(BSTR *)raw;
        break;
    case VT_DISPATCH:
    case VT_UNKNOWN:
        V_UNKNOWN(&v) = *(IUnknown **)raw;
        break;
    default:
        desc_char(t, '?');
        return;
    }
    V_VT(&v) = vt;
    desc_value(t, &v, depth);
}

/* Frees what SafeArrayGetElement put into raw for the element type vt. */
static void desc_element_free(VARTYPE vt, void *raw)
{
    if (vt == VT_VARIANT) {
        VariantClear((VARIANT *)raw);
    } else if (vt == VT_BSTR) {
        SysFreeString(*(BSTR *)raw);
    } else if ((vt == VT_DISPATCH || vt == VT_UNKNOWN) && *(IUnknown **)raw) {
        (*(IUnknown **)raw)->lpVtbl->Release(*(IUnknown **)raw);
    }
}

static void desc_array(DescText *t, SAFEARRAY *psa, VARTYPE vt, int depth)
{
    VARIANT raw;        /* the largest element, and aligned for each */
    long lower[2];
    long count[2];
    long idx[2];
    long l;
    long u;
    UINT dims;
    UINT d;
    BOOL first = TRUE;
    BOOL empty = FALSE;

    if (!psa) {
        desc_ascii(t, "A0");
        return;
    }
    dims = SafeArrayGetDim(psa);
    desc_char(t, 'A');
    desc_long(t, (long)dims);
    if (vt != VT_VARIANT) {
        desc_char(t, '/');
        desc_long(t, (long)vt);
    }
    for (d = 1; d <= dims; d++) {
        l = 0;
        u = -1;
        if (FAILED(SafeArrayGetLBound(psa, d, &l)) ||
            FAILED(SafeArrayGetUBound(psa, d, &u))) {
            desc_ascii(t, "[!]");
            empty = TRUE;
            continue;
        }
        desc_char(t, '[');
        desc_long(t, l);
        desc_char(t, ':');
        desc_long(t, u - l + 1);
        desc_char(t, ']');
        if (d <= 2) {
            lower[d - 1] = l;
            count[d - 1] = u - l + 1;
        }
        if (u - l + 1 <= 0) {
            empty = TRUE;
        }
    }
    if (dims < 1 || dims > 2) {
        desc_ascii(t, "(...)");
        return;
    }
    if (dims == 1) {
        lower[1] = 0;
        count[1] = 1;
    }
    desc_char(t, '(');
    if (!empty && depth < DESCRIBE_DEPTH) {
        for (idx[0] = lower[0]; idx[0] - lower[0] < count[0] && !t->cut; idx[0]++) {
            for (idx[1] = lower[1]; idx[1] - lower[1] < count[1] && !t->cut;
                 idx[1]++) {
                if (!first) {
                    desc_char(t, ',');
                }
                first = FALSE;
                memset(&raw, 0, sizeof(raw));
                if (psa->cbElements > sizeof(raw)) {
                    /* SafeArrayGetElement would write past raw. */
                    desc_char(t, '?');
                    continue;
                }
                if (FAILED(SafeArrayGetElement(psa, idx, &raw))) {
                    desc_char(t, '!');
                    continue;
                }
                desc_element(t, vt, &raw, depth + 1);
                desc_element_free(vt, &raw);
            }
        }
    }
    desc_char(t, ')');
}

static void desc_value(DescText *t, const VARIANT *v, int depth)
{
    VARTYPE vt = V_VT(v);
    UINT i;
    UINT n;

    if (vt & VT_ARRAY) {
        desc_array(t, V_ARRAY(v), (VARTYPE)(vt & ~VT_ARRAY), depth);
        return;
    }
    switch (vt) {
    case VT_EMPTY:
        desc_char(t, 'E');
        break;
    case VT_NULL:
        desc_char(t, 'N');
        break;
    case VT_I2:
        desc_ascii(t, "I2:");
        desc_long(t, V_I2(v));
        break;
    case VT_I4:
        desc_ascii(t, "I4:");
        desc_long(t, V_I4(v));
        break;
    case VT_UI1:
        desc_ascii(t, "U1:");
        desc_long(t, V_UI1(v));
        break;
    case VT_BOOL:
        desc_ascii(t, V_BOOL(v) != VARIANT_FALSE ? "B:1" : "B:0");
        break;
    case VT_ERROR:
        desc_ascii(t, "X:");
        desc_hex(t, (const BYTE *)&V_I4(v), 4);
        break;
    case VT_R4:
        desc_ascii(t, "R4:");
        desc_hex(t, (const BYTE *)&V_I4(v), 4);
        break;
    case VT_R8:
        desc_ascii(t, "R8:");
        desc_hex(t, (const BYTE *)&V_I4(v), 8);
        break;
    case VT_CY:
        desc_ascii(t, "CY:");
        desc_hex(t, (const BYTE *)&V_I4(v), 8);
        break;
    case VT_DATE:
        desc_ascii(t, "D:");
        desc_hex(t, (const BYTE *)&V_I4(v), 8);
        break;
    case VT_BSTR:
        desc_ascii(t, "S:");
        n = SysStringLen(V_BSTR(v));
        for (i = 0; i < n; i++) {
            desc_char(t, V_BSTR(v)[i]);
        }
        break;
    case VT_DISPATCH:
        desc_ascii(t, V_DISPATCH(v) ? "O" : "O0");
        break;
    case VT_UNKNOWN:
        desc_ascii(t, V_UNKNOWN(v) ? "K" : "K0");
        break;
    default:
        desc_char(t, '?');
        desc_long(t, (long)vt);
        break;
    }
}

#endif
