/*
 * com.h - what com.c and comvar.c share. Everything here is for the com
 * thread only.
 *
 * NONAMELESSUNION: the Open Watcom <oaidl.h> gives the unions of VARIANT
 * the names n1, n2 and n3 when it is compiled as C, and the V_VT, V_I4
 * and V_BSTR macros of <oleauto.h> use these names only with this
 * definition. It has to come before <windows.h>, so a module includes
 * this file first.
 */
#ifndef MCP9X_COM_H
#define MCP9X_COM_H

#define NONAMELESSUNION
#include "mcp9x.h"

#include <ole2.h>
#include <oleauto.h>

#include "comwire.h"

/* ---- com.c ---------------------------------------------------------- */

typedef HRESULT (*ComCall)(void *ctx);

/* Runs call(ctx) inside _try/_except. Returns 0 and the result of the
   call in *hr, or the code of the exception that the call raised. The
   header of com.c lists the calls that go through it. */
DWORD com_guarded(ComCall call, void *ctx, HRESULT *hr);

extern const GUID g_iid_dispatch;

/* The object of a handle that the session of the job holds, or NULL. The
   table keeps its reference. */
IDispatch *com_handle_object(const Job *job, u32 handle);
/* Makes the handle of an object for the response of the job, and takes
   over the reference of the caller. Returns 0 when the table is full or
   the session of the job has ended; the object is released then. */
u32 com_handle_new(const Job *job, IDispatch *obj);

/* ---- comvar.c ------------------------------------------------------- */

/* Why cv_result() could not write a value: the payload of E_HRESULT. */
typedef struct {
    u8      step;       /* MCP9X_COM_STEP_* */
    HRESULT hr;
    DWORD   fault;
} CvFailure;

/*
 * Makes in *v the VARIANT of the argument at r. cw_check() has accepted
 * the bytes. Returns MCP9X_OK, or the status of the request:
 * MCP9X_E_BAD_ARGS for a handle that is no handle of the session,
 * MCP9X_E_WIN32 when the text of a BSTR cannot be allocated or OLE makes
 * no array. *v is VT_EMPTY after a failure.
 */
u16 cv_arg(const Job *job, Reader *r, VARIANT *v);
/* Frees what cv_arg() allocated for *v. An object in *v or in an array
   in *v is not released: the table of handles holds the reference to
   it. */
void cv_arg_free(VARIANT *v);

/*
 * Appends the value of *v, the result of a member, to the response of
 * the job. An object in *v, or in an array in *v, gets a handle. The
 * handle of a VT_DISPATCH takes the reference out of *v; the handle of a
 * VT_UNKNOWN holds the reference that QueryInterface gave, and *v keeps
 * its own. Returns MCP9X_OK, MCP9X_E_TOO_LARGE when com_handle_new()
 * made no handle (the table is full, or the session has ended) or an
 * array has more elements than the response may have bytes, or
 * MCP9X_E_HRESULT with *why filled in when a call of the object raised
 * an exception. After a failure the response is not complete, and *v
 * holds what no handle took.
 */
u16 cv_result(Job *job, VARIANT *v, CvFailure *why);
/* VariantClear inside com_guarded(): the release of an object that *v
   still holds is a call into a server. */
void cv_clear(VARIANT *v);
/* Appends the fields of an EXCEPINFO from `code` on (docs/PROTOCOL.md,
   COM, "Errors") and frees its strings. */
void cv_excepinfo(Buf *out, EXCEPINFO *info);

#endif
