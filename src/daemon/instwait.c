/*
 * instwait.c - what /install concludes while it waits. It is plain C89
 * and calls no library.
 */
#include "instwait.h"

int inst_verdict(u32 state, u32 error, int ended, u32 elapsed_ms, u32 limit_ms)
{
    if (state == SH_LISTEN_OPEN) {
        return INST_OK;
    }
    /* A worker that gives up, or that goes on trying for its address,
       writes an error that is not 0, and writes it before the state. With
       one of these states and the error 0, the fields changed between the
       two reads: the supervisor cleared them for its next worker, or a
       worker that waited for its address has it now and writes the state
       "open" next. There is no result yet. */
    if ((state == SH_LISTEN_FAILED || state == SH_LISTEN_LATER) && error != 0) {
        if (error == INST_WSAEADDRNOTAVAIL) {
            return INST_BAD_ADDRESS;
        }
        if (error == INST_WSAEADDRINUSE) {
            return INST_PORT_IN_USE;
        }
        return INST_WINSOCK;
    }
    if (ended) {
        return INST_NO_RESULT;
    }
    if (elapsed_ms >= limit_ms) {
        /* When a worker still tries its port at the limit, the port is
           in use. This happens with a worker that started late, and with
           a worker that the supervisor started after one that gave up. */
        return state == SH_LISTEN_BUSY ? INST_PORT_IN_USE : INST_NO_RESULT;
    }
    return INST_WAIT;
}

u32 inst_seconds_left(u32 busy_ms, u32 retry_ms)
{
    if (busy_ms >= retry_ms) {
        return 0;
    }
    return (retry_ms - busy_ms + 999) / 1000;
}
