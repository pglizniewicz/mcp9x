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
 * Arrays (VT_ARRAY) are not converted here: an ARRAY argument gives
 * MCP9X_E_UNSUPPORTED, and an array in a result is sent as UNSUPPORTED.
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

u16 cv_arg(const Job *job, Reader *r, VARIANT *v)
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
        return MCP9X_E_UNSUPPORTED;
    default:
        return MCP9X_E_BAD_ARGS;
    }
    return MCP9X_OK;
}

void cv_arg_free(VARIANT *v)
{
    if (V_VT(v) == VT_BSTR) {
        SysFreeString(V_BSTR(v));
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

u16 cv_result(Job *job, VARIANT *v, CvFailure *why)
{
    VARTYPE vt = V_VT(v);
    Coercion c;
    CwValue w;
    HRESULT hr = E_UNEXPECTED;
    DWORD fault;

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
        if (vt & (VT_BYREF | VT_ARRAY | VT_VECTOR | VT_RESERVED)) {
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
