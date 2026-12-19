/*
 * comvar.c - VARIANT values to and from their wire form
 * (docs/PROTOCOL.md, COM, "Values"; comwire.c reads and writes the
 * bytes). Com thread only.
 *
 * The numbers of the types R4, R8, DATE and CY are copied as bytes: the
 * daemon has no floating point instruction, and a copy keeps every bit.
 * The copy goes through VALUE_BYTES() and names no float or double
 * member of the VARIANT: a module that takes the address of such a
 * member refers to _fltused_, and the linker adds the floating point
 * conversions of the C runtime (math387r.lib) to the program.
 *
 * Arrays. An ARRAY argument becomes a SAFEARRAY of VARIANT with the
 * bounds of the wire. An array in a result is sent as an ARRAY when it
 * has one or two dimensions and its elements are VARIANTs or of one type
 * of the table of values, and as UNSUPPORTED otherwise.
 *
 * An element is read and written where it is in the array: the array is
 * locked, and SafeArrayPtrOfIndex gives the address of the element for
 * its indexes, so this module does not depend on the order of the
 * elements in memory. Nothing is copied with SafeArrayGetElement or
 * SafeArrayPutElement, which call AddRef of an object that the element
 * holds; the references are kept as follows.
 *   An argument: an object in an array is the object of a handle, as an
 *   object argument is, and the array holds no reference to it. So
 *   cv_arg_free() takes the objects out of the array before
 *   SafeArrayDestroy, which would release them.
 *   A result: the handle of a VT_DISPATCH element takes the reference of
 *   the element, which is emptied; every other element keeps what it
 *   holds, and cv_clear() of the result releases it with the array.
 */
#include "com.h"

#include <stddef.h>

/* The locale of the text of a COERCED value. */
#define COERCE_LCID 0x0409

/* Where the value of a VARIANT is: every member of its union starts at
   the address of the VT_I4 member. */
#define VALUE_BYTES(v) ((u8 *)&V_I4(v))
typedef char cv_value_at_8[offsetof(VARIANT, n1.n2.n3.lVal) == 8 ? 1 : -1];
typedef char cv_variant_is_16[sizeof(VARIANT) == 16 ? 1 : -1];

static void variant_init(VARIANT *v)
{
    mem_zero(v, sizeof(*v));
    V_VT(v) = VT_EMPTY;
}

/* The bounds of an array of one or two dimensions. With one dimension
   the second has the lower bound 0 and one element. */
typedef struct {
    u32  dims;
    LONG lower[2];
    u32  count[2];
    u32  elements;      /* 0xFFFFFFFF for a number that does not fit */
} Shape;

static void shape_count(Shape *s)
{
    u32 i;

    s->elements = 1;
    for (i = 0; i < 2; i++) {
        if (s->count[i] == 0) {
            s->elements = 0;
        }
    }
    for (i = 0; s->elements != 0 && i < 2; i++) {
        if (s->count[i] > 0xFFFFFFFFUL / s->elements) {
            s->elements = 0xFFFFFFFFUL;
            break;
        }
        s->elements *= s->count[i];
    }
}

/* The bounds of the array. Returns 0 when the array has another number
   of dimensions than 1 or 2, or OLE does not give its bounds. */
static int shape_of(SAFEARRAY *psa, Shape *s)
{
    LONG upper;
    u32 i;

    s->dims = SafeArrayGetDim(psa);
    if (s->dims != 1 && s->dims != 2) {
        return 0;
    }
    s->lower[1] = 0;
    s->count[1] = 1;
    for (i = 0; i < s->dims; i++) {
        if (FAILED(SafeArrayGetLBound(psa, i + 1, &s->lower[i])) ||
            FAILED(SafeArrayGetUBound(psa, i + 1, &upper))) {
            return 0;
        }
        /* In 32-bit unsigned arithmetic this is the number of elements
           also where OLE let the upper bound wrap: Windows 95 makes an
           array of no elements with a dimension of 4294967295, and
           gives the upper bound -2 for it. */
        s->count[i] = ((u32)upper - (u32)s->lower[i] + 1) & 0xFFFFFFFFUL;
    }
    shape_count(s);
    return 1;
}

/* The address of element n of a locked array, counted in the order of
   the wire: row by row, the second index changes fastest. NULL when OLE
   does not give the address. */
static void *slot_at(SAFEARRAY *psa, const Shape *s, u32 n)
{
    LONG idx[2];
    void *slot = NULL;

    idx[0] = (LONG)((u32)s->lower[0] + n / s->count[1]);
    idx[1] = (LONG)((u32)s->lower[1] + n % s->count[1]);
    if (FAILED(SafeArrayPtrOfIndex(psa, idx, &slot))) {
        return NULL;
    }
    return slot;
}

static u16 arg_value(const Job *job, Reader *r, VARIANT *v);

/* The SAFEARRAY of VARIANT of an ARRAY argument; its elements follow at
   r. After a failure *v is VT_EMPTY. */
static u16 arg_array(const Job *job, Reader *r, const CwValue *w, VARIANT *v)
{
    SAFEARRAYBOUND bound[2];
    SAFEARRAY *psa;
    Shape s;
    void *slot;
    u32 n;
    u16 status = MCP9X_OK;

    s.dims = w->dims;
    s.lower[1] = 0;
    s.count[1] = 1;
    for (n = 0; n < w->dims; n++) {
        s.lower[n] = (LONG)w->lower[n];
        s.count[n] = w->count[n];
        bound[n].lLbound = (LONG)w->lower[n];
        bound[n].cElements = w->count[n];
    }
    shape_count(&s);
    psa = SafeArrayCreate(VT_VARIANT, w->dims, bound);
    if (!psa) {
        return MCP9X_E_WIN32;
    }
    /* SafeArrayCreate made every element VT_EMPTY, which the elements
       after one that fails stay. */
    if (s.elements != 0) {
        if (FAILED(SafeArrayLock(psa))) {
            SafeArrayDestroy(psa);
            return MCP9X_E_WIN32;
        }
        for (n = 0; n < s.elements && status == MCP9X_OK; n++) {
            slot = slot_at(psa, &s, n);
            status = slot ? arg_value(job, r, (VARIANT *)slot) : MCP9X_E_WIN32;
        }
        SafeArrayUnlock(psa);
    }
    V_VT(v) = VT_ARRAY | VT_VARIANT;
    V_ARRAY(v) = psa;
    if (status != MCP9X_OK) {
        cv_arg_free(v);
    }
    return status;
}

static u16 arg_value(const Job *job, Reader *r, VARIANT *v)
{
    CwValue w;

    variant_init(v);
    if (!cw_read(r, &w)) {
        return MCP9X_E_BAD_ARGS;
    }
    switch (w.tag) {
    case MCP9X_COM_V_EMPTY:
        break;
    case MCP9X_COM_V_NULL:
        V_VT(v) = VT_NULL;
        break;
    case MCP9X_COM_V_I2:
        V_VT(v) = VT_I2;
        V_I2(v) = (SHORT)(w.num & 0xFFFFUL);
        break;
    case MCP9X_COM_V_I4:
        V_VT(v) = VT_I4;
        V_I4(v) = (LONG)w.num;
        break;
    case MCP9X_COM_V_R4:
        V_VT(v) = VT_R4;
        mem_copy(VALUE_BYTES(v), w.bytes, 4);
        break;
    case MCP9X_COM_V_R8:
        V_VT(v) = VT_R8;
        mem_copy(VALUE_BYTES(v), w.bytes, 8);
        break;
    case MCP9X_COM_V_CY:
        V_VT(v) = VT_CY;
        mem_copy(VALUE_BYTES(v), w.bytes, 8);
        break;
    case MCP9X_COM_V_DATE:
        V_VT(v) = VT_DATE;
        mem_copy(VALUE_BYTES(v), w.bytes, 8);
        break;
    case MCP9X_COM_V_BSTR: {
        BSTR text = SysAllocStringLen(NULL, w.len / 2);

        if (!text) {
            return MCP9X_E_WIN32;
        }
        mem_copy(text, w.bytes, w.len);
        V_VT(v) = VT_BSTR;
        V_BSTR(v) = text;
        break;
    }
    case MCP9X_COM_V_DISPATCH: {
        IDispatch *obj = NULL;

        if (w.num != 0) {
            obj = com_handle_object(job, w.num);
            if (!obj) {
                return MCP9X_E_BAD_ARGS;
            }
        }
        /* The call uses the reference that the table holds and adds
           none: the com thread runs one job at a time, and only
           COM_RELEASE of this session and the end of the session release
           that reference. */
        V_VT(v) = VT_DISPATCH;
        V_DISPATCH(v) = obj;
        break;
    }
    case MCP9X_COM_V_ERROR:
        V_VT(v) = VT_ERROR;
        V_ERROR(v) = (SCODE)w.num;
        break;
    case MCP9X_COM_V_BOOL:
        V_VT(v) = VT_BOOL;
        V_BOOL(v) = w.num ? VARIANT_TRUE : VARIANT_FALSE;
        break;
    case MCP9X_COM_V_UI1:
        V_VT(v) = VT_UI1;
        V_UI1(v) = (BYTE)w.num;
        break;
    case MCP9X_COM_V_MISSING:
        V_VT(v) = VT_ERROR;
        V_ERROR(v) = DISP_E_PARAMNOTFOUND;
        break;
    case MCP9X_COM_V_ARRAY:
        return arg_array(job, r, &w, v);
    default:
        return MCP9X_E_BAD_ARGS;
    }
    return MCP9X_OK;
}

u16 cv_arg(const Job *job, Reader *r, VARIANT *v)
{
    return arg_value(job, r, v);
}

/* Empties the object elements of an array that arg_array() made, and
   those of the arrays inside it: the references to these objects are
   the ones of the table of handles. */
static void forget_objects(SAFEARRAY *psa)
{
    Shape s;
    VARIANT *e;
    u32 n;

    if (!shape_of(psa, &s) || s.elements == 0 || FAILED(SafeArrayLock(psa))) {
        return;
    }
    for (n = 0; n < s.elements; n++) {
        e = (VARIANT *)slot_at(psa, &s, n);
        if (!e) {
            continue;
        }
        if (V_VT(e) == VT_DISPATCH) {
            variant_init(e);
        } else if (V_VT(e) == (VT_ARRAY | VT_VARIANT) && V_ARRAY(e)) {
            forget_objects(V_ARRAY(e));
        }
    }
    SafeArrayUnlock(psa);
}

void cv_arg_free(VARIANT *v)
{
    if (V_VT(v) == VT_BSTR) {
        SysFreeString(V_BSTR(v));
    } else if (V_VT(v) == (VT_ARRAY | VT_VARIANT) && V_ARRAY(v)) {
        forget_objects(V_ARRAY(v));
        /* Frees the texts and the arrays inside. */
        SafeArrayDestroy(V_ARRAY(v));
    }
    variant_init(v);
}

typedef struct {
    IUnknown  *unk;
    IDispatch *disp;
} Query;

static HRESULT call_query(void *ctx)
{
    Query *q = (Query *)ctx;

    return q->unk->lpVtbl->QueryInterface(q->unk, &g_iid_dispatch, (void **)&q->disp);
}

typedef struct {
    VARIANT *from;
    VARIANT  text;
} Coercion;

static HRESULT call_coerce(void *ctx)
{
    Coercion *c = (Coercion *)ctx;

    return VariantChangeTypeEx(&c->text, c->from, COERCE_LCID, 0, VT_BSTR);
}

static HRESULT call_clear(void *ctx)
{
    return VariantClear((VARIANT *)ctx);
}

void cv_clear(VARIANT *v)
{
    HRESULT hr;

    com_guarded(call_clear, v, &hr);
    variant_init(v);
}

static void put_text(CwValue *w, BSTR text)
{
    w->bytes = (const u8 *)text;
    w->len = text ? SysStringLen(text) * 2 : 0;
}

/* The bytes of one element of an array of the type, or 0 for a type
   whose arrays are not sent. */
static u32 element_size(VARTYPE type)
{
    switch (type) {
    case VT_UI1:
        return 1;
    case VT_I2:
    case VT_BOOL:
        return 2;
    case VT_I4:
    case VT_R4:
    case VT_ERROR:
    case VT_BSTR:
    case VT_DISPATCH:
    case VT_UNKNOWN:
        return 4;
    case VT_R8:
    case VT_CY:
    case VT_DATE:
        return 8;
    case VT_VARIANT:
        return sizeof(VARIANT);
    default:
        return 0;
    }
}

static u16 result_value(Job *job, VARIANT *v, CvFailure *why, u32 depth);

/* The array in *v, which is `depth` arrays deep inside the result. */
static u16 result_array(Job *job, VARIANT *v, CvFailure *why, u32 depth)
{
    VARTYPE vt = V_VT(v);
    VARTYPE type = (VARTYPE)(vt & VT_TYPEMASK);
    SAFEARRAY *psa = V_ARRAY(v);
    u32 size = element_size(type);
    Shape s;
    CwValue w;
    VARIANT e;
    void *slot;
    u32 n;
    u16 status = MCP9X_OK;

    mem_zero(&w, sizeof(w));
    w.tag = MCP9X_COM_V_UNSUPPORTED;
    w.vt = vt;
    /* cbElements: the elements are read with the size of the type, and
       an array whose elements have another size is not read. */
    if (depth >= MCP9X_COM_MAX_DEPTH || vt != (VARTYPE)(VT_ARRAY | type) || !psa ||
        size == 0 || psa->cbElements != size || !shape_of(psa, &s)) {
        cw_write(&job->out, &w);
        return MCP9X_OK;
    }
    /* Every element takes a byte or more of the response. */
    if (s.elements > g_cfg.max_response) {
        return MCP9X_E_TOO_LARGE;
    }
    if (s.elements != 0 && FAILED(SafeArrayLock(psa))) {
        cw_write(&job->out, &w);
        return MCP9X_OK;
    }
    w.tag = MCP9X_COM_V_ARRAY;
    w.dims = (u8)s.dims;
    for (n = 0; n < s.dims; n++) {
        w.lower[n] = (u32)s.lower[n];
        w.count[n] = s.count[n];
    }
    cw_write(&job->out, &w);
    for (n = 0; n < s.elements && status == MCP9X_OK; n++) {
        slot = slot_at(psa, &s, n);
        if (!slot) {
            /* The response has announced the element. */
            w.tag = MCP9X_COM_V_UNSUPPORTED;
            w.vt = type;
            cw_write(&job->out, &w);
        } else if (type == VT_VARIANT) {
            status = result_value(job, (VARIANT *)slot, why, depth + 1);
        } else {
            variant_init(&e);
            V_VT(&e) = type;
            mem_copy(VALUE_BYTES(&e), slot, size);
            if (type == VT_DISPATCH) {
                /* The reference of the element is now the one of e,
                   which result_value() gives to the handle. */
                mem_zero(slot, size);
            }
            status = result_value(job, &e, why, depth + 1);
        }
        /* A response that is too large already is not continued: the
           elements that follow would get handles for nothing. */
        if (status == MCP9X_OK &&
            (job->out.failed || job->out.len > g_cfg.max_response)) {
            status = MCP9X_E_TOO_LARGE;
        }
    }
    if (s.elements != 0) {
        SafeArrayUnlock(psa);
    }
    return status;
}

static u16 result_value(Job *job, VARIANT *v, CvFailure *why, u32 depth)
{
    VARTYPE vt = V_VT(v);
    Coercion c;
    CwValue w;
    HRESULT hr = E_UNEXPECTED;
    DWORD fault;

    if (vt & VT_ARRAY) {
        return result_array(job, v, why, depth);
    }
    mem_zero(&w, sizeof(w));
    w.tag = (u8)vt;
    switch (vt) {
    case VT_EMPTY:
    case VT_NULL:
        break;
    case VT_I2:
        w.num = (u32)(LONG)V_I2(v);
        break;
    case VT_I4:
        w.num = (u32)V_I4(v);
        break;
    case VT_R4:
    case VT_R8:
    case VT_CY:
    case VT_DATE:
        w.bytes = VALUE_BYTES(v);
        break;
    case VT_BSTR:
        put_text(&w, V_BSTR(v));
        break;
    case VT_ERROR:
        w.num = (u32)V_ERROR(v);
        break;
    case VT_BOOL:
        w.num = V_BOOL(v) != VARIANT_FALSE;
        break;
    case VT_UI1:
        w.num = V_UI1(v);
        break;
    case VT_DISPATCH:
    case VT_UNKNOWN: {
        IDispatch *obj = NULL;

        if (vt == VT_DISPATCH) {
            /* The handle takes the reference of the VARIANT. */
            obj = V_DISPATCH(v);
            variant_init(v);
        } else if (V_UNKNOWN(v)) {
            Query q;

            q.unk = V_UNKNOWN(v);
            q.disp = NULL;
            fault = com_guarded(call_query, &q, &hr);
            if (fault) {
                why->step = MCP9X_COM_STEP_QUERY;
                why->hr = hr;
                why->fault = fault;
                return MCP9X_E_HRESULT;
            }
            if (FAILED(hr) || !q.disp) {
                w.tag = MCP9X_COM_V_UNSUPPORTED;
                w.vt = vt;
                break;
            }
            obj = q.disp;
        }
        w.tag = MCP9X_COM_V_DISPATCH;
        if (obj) {
            w.num = com_handle_new(job, obj);
            if (w.num == 0) {
                return MCP9X_E_TOO_LARGE;
            }
        }
        break;
    }
    default:
        w.tag = MCP9X_COM_V_UNSUPPORTED;
        w.vt = vt;
        if (vt & (VT_BYREF | VT_VECTOR | VT_RESERVED)) {
            break;
        }
        /* The type is not in the table of values, and the value is sent
           as text. The source is no object here, so the conversion calls
           no server; it is guarded because OLEAUT32 gets a VARIANT that
           a server filled in. */
        c.from = v;
        variant_init(&c.text);
        fault = com_guarded(call_coerce, &c, &hr);
        if (!fault && SUCCEEDED(hr) && V_VT(&c.text) == VT_BSTR) {
            w.tag = MCP9X_COM_V_COERCED;
            put_text(&w, V_BSTR(&c.text));
            cw_write(&job->out, &w);
            SysFreeString(V_BSTR(&c.text));
            return MCP9X_OK;
        }
        break;
    }
    cw_write(&job->out, &w);
    return MCP9X_OK;
}

u16 cv_result(Job *job, VARIANT *v, CvFailure *why)
{
    return result_value(job, v, why, 0);
}

static void put_bstr(Buf *out, BSTR text)
{
    buf_blob(out, text, text ? SysStringLen(text) * 2 : 0);
    SysFreeString(text);
}

void cv_excepinfo(Buf *out, EXCEPINFO *info)
{
    buf_u16(out, info->wCode);
    buf_u32(out, (u32)info->scode);
    put_bstr(out, info->bstrSource);
    put_bstr(out, info->bstrDescription);
    put_bstr(out, info->bstrHelpFile);
    buf_u32(out, info->dwHelpContext);
    info->bstrSource = NULL;
    info->bstrDescription = NULL;
    info->bstrHelpFile = NULL;
}
