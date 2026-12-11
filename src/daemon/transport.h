/*
 * transport.h - the wire as the net thread sees it (PLAN.md 4.1.1,
 * "Transport boundary"): open, poll, read, write, drop, wake.
 *
 * A link is one peer connection, numbered 0 .. TP_MAX_LINKS - 1. TCP
 * (transport_tcp.c) is the only implementation.
 */
#ifndef MCP9X_TRANSPORT_H
#define MCP9X_TRANSPORT_H

#include "types.h"

#define TP_MAX_LINKS 4

typedef struct {
    u32 accepted;   /* bit per link: a peer connected to this link */
    u32 readable;   /* bit per link: tp_read will not block */
    u32 writable;   /* bit per link: tp_write will not block */
    int woken;      /* tp_wake was called since the last poll */
    int error;      /* Winsock error of the wait, 0 when it worked */
} TpEvents;

/* Opens the listener. Retries a busy port for retry_ms. Returns 0 or a
   Winsock error code. */
int  tp_open(u32 retry_ms);
void tp_close(void);
/* Waits up to timeout_ms. want_write has a bit for every link with data
   to send. */
void tp_poll(u32 timeout_ms, u32 want_write, TpEvents *ev);
/* Returns the number of bytes, 0 when the call would block, -1 when the
   link is closed or failed. */
int  tp_read(int link, u8 *buf, u32 size);
int  tp_write(int link, const u8 *buf, u32 size);
/* Closes the link with a reset. Data that the peer has not received yet
   is lost: a caller that sent a last frame waits before it drops. */
void tp_drop(int link);
/* May be called from any thread. */
void tp_wake(void);
/* Returns 0 when the listener still has its local address, else the
   Winsock error. */
int  tp_check(void);

#endif
