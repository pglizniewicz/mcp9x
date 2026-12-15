/*
 * transport_tcp.c - TCP transport on Winsock 1.1.
 *
 * Every socket is non-blocking. One select() call with a timeout waits
 * for all of them; on Windows 95 and 98 SE that call keeps running while
 * Win16Mutex is held (docs/STALL.md). Other threads wake the select()
 * with one datagram to a UDP socket bound to 127.0.0.1.
 *
 * A connection is always closed with a reset (SO_LINGER, zero timeout),
 * never with the normal four-way close. Measured on Windows 95 retail and
 * on Windows 98 SE (docs/TESTING.md): after a normal close, a connection
 * that the peer has not closed yet stays in the stack when the worker
 * process ends, and while it is there the stack refuses every connection
 * to the listener of the next worker. The same holds for a connection
 * that waits in the backlog of the listener when the listener is closed:
 * the stack closes it the normal way. tp_close() therefore accepts and
 * resets what waits there before it closes the listener.
 */
#include "mcp9x.h"
#include "transport.h"

static SOCKET s_listen = INVALID_SOCKET;
static SOCKET s_wake_rx = INVALID_SOCKET;
static SOCKET s_wake_tx = INVALID_SOCKET;
static SOCKET s_link[TP_MAX_LINKS];
static int    s_wsa_up;             /* 1 from a WSAStartup that succeeded
                                       until the next WSACleanup */

static int set_nonblocking(SOCKET s)
{
    u_long on = 1;

    return ioctlsocket(s, FIONBIO, &on);
}

/* Closes a connection with a reset; nothing of it stays in the stack. */
static void reset_socket(SOCKET s)
{
    struct linger lg;

    lg.l_onoff = 1;
    lg.l_linger = 0;
    setsockopt(s, SOL_SOCKET, SO_LINGER, (const char *)&lg, sizeof(lg));
    closesocket(s);
}

static int open_wake(void)
{
    struct sockaddr_in addr;
    int len = sizeof(addr);

    s_wake_rx = socket(AF_INET, SOCK_DGRAM, 0);
    s_wake_tx = socket(AF_INET, SOCK_DGRAM, 0);
    if (s_wake_rx == INVALID_SOCKET || s_wake_tx == INVALID_SOCKET) {
        return WSAGetLastError();
    }
    mem_zero(&addr, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = 0;
    if (bind(s_wake_rx, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
        getsockname(s_wake_rx, (struct sockaddr *)&addr, &len) != 0 ||
        connect(s_wake_tx, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
        set_nonblocking(s_wake_rx) != 0 || set_nonblocking(s_wake_tx) != 0) {
        return WSAGetLastError();
    }
    return 0;
}

int tp_open(u32 retry_ms)
{
    struct sockaddr_in addr;
    DWORD start = GetTickCount();
    WSADATA wsa;
    int i, err;

    for (i = 0; i < TP_MAX_LINKS; i++) {
        s_link[i] = INVALID_SOCKET;
    }
    err = WSAStartup(MAKEWORD(1, 1), &wsa);
    if (err != 0) {
        return err;
    }
    s_wsa_up = 1;
    err = open_wake();
    if (err != 0) {
        return err;
    }
    s_listen = socket(AF_INET, SOCK_STREAM, 0);
    if (s_listen == INVALID_SOCKET) {
        return WSAGetLastError();
    }
    mem_zero(&addr, sizeof(addr));
    addr.sin_family = AF_INET;
    mem_copy(&addr.sin_addr, g_cfg.bind_addr, 4);
    addr.sin_port = htons(g_cfg.port);
    /* No SO_REUSEADDR: on Windows it lets a second socket take over a port
       that is in use. The port of a worker that has just ended becomes
       free within moments, so a busy port is tried again. */
    for (;;) {
        if (bind(s_listen, (struct sockaddr *)&addr, sizeof(addr)) == 0) {
            break;
        }
        err = WSAGetLastError();
        if (err != WSAEADDRINUSE || GetTickCount() - start >= retry_ms) {
            return err;
        }
        Sleep(250);
    }
    /* The socket is made non-blocking before listen(), because tp_close()
       calls accept() on the listening socket until accept() fails. */
    if (set_nonblocking(s_listen) != 0 || listen(s_listen, TP_MAX_LINKS) != 0) {
        return WSAGetLastError();
    }
    return 0;
}

void tp_close(void)
{
    int i;

    for (i = 0; i < TP_MAX_LINKS; i++) {
        tp_drop(i);
    }
    if (s_listen != INVALID_SOCKET) {
        /* A connection that arrives between the last accept() and the
           closesocket() is not covered. */
        for (;;) {
            SOCKET s = accept(s_listen, NULL, NULL);

            if (s == INVALID_SOCKET) {
                break;
            }
            reset_socket(s);
        }
        closesocket(s_listen);
        s_listen = INVALID_SOCKET;
    }
    if (s_wake_rx != INVALID_SOCKET) {
        closesocket(s_wake_rx);
        s_wake_rx = INVALID_SOCKET;
    }
    if (s_wake_tx != INVALID_SOCKET) {
        closesocket(s_wake_tx);
        s_wake_tx = INVALID_SOCKET;
    }
    /* The caller closes the transport also after a tp_open() that failed,
       and WSAStartup may be the call that failed there. */
    if (s_wsa_up) {
        s_wsa_up = 0;
        WSACleanup();
    }
}

/* Takes one waiting connection. Returns the link, or -1. */
static int accept_one(void)
{
    struct sockaddr_in peer;
    int len = sizeof(peer);
    SOCKET s;
    int i;

    s = accept(s_listen, (struct sockaddr *)&peer, &len);
    if (s == INVALID_SOCKET) {
        return -1;
    }
    if ((g_cfg.bridge_addr[0] | g_cfg.bridge_addr[1] | g_cfg.bridge_addr[2] |
         g_cfg.bridge_addr[3]) != 0) {
        const u8 *a = (const u8 *)&peer.sin_addr;

        if (a[0] != g_cfg.bridge_addr[0] || a[1] != g_cfg.bridge_addr[1] ||
            a[2] != g_cfg.bridge_addr[2] || a[3] != g_cfg.bridge_addr[3]) {
            reset_socket(s);
            return -1;
        }
    }
    for (i = 0; i < TP_MAX_LINKS; i++) {
        if (s_link[i] == INVALID_SOCKET) {
            break;
        }
    }
    if (i == TP_MAX_LINKS || set_nonblocking(s) != 0) {
        reset_socket(s);
        return -1;
    }
    s_link[i] = s;
    return i;
}

void tp_poll(u32 timeout_ms, u32 want_write, TpEvents *ev)
{
    fd_set rd, wr;
    struct timeval tv;
    int i, n;

    ev->accepted = 0;
    ev->readable = 0;
    ev->writable = 0;
    ev->woken = 0;
    ev->error = 0;

    FD_ZERO(&rd);
    FD_ZERO(&wr);
    FD_SET(s_listen, &rd);
    FD_SET(s_wake_rx, &rd);
    for (i = 0; i < TP_MAX_LINKS; i++) {
        if (s_link[i] != INVALID_SOCKET) {
            FD_SET(s_link[i], &rd);
            if (want_write & (1UL << i)) {
                FD_SET(s_link[i], &wr);
            }
        }
    }
    tv.tv_sec = (long)(timeout_ms / 1000);
    tv.tv_usec = (long)(timeout_ms % 1000) * 1000;
    n = select(0, &rd, &wr, NULL, &tv);
    if (n == SOCKET_ERROR) {
        ev->error = WSAGetLastError();
        if (ev->error == 0) {
            ev->error = -1;
        }
        return;
    }
    if (n == 0) {
        return;
    }
    if (FD_ISSET(s_wake_rx, &rd)) {
        char byte[16];

        while (recv(s_wake_rx, byte, sizeof(byte), 0) > 0) {
            /* Many wake-ups collapse into one pass. */
        }
        ev->woken = 1;
    }
    for (i = 0; i < TP_MAX_LINKS; i++) {
        if (s_link[i] != INVALID_SOCKET) {
            if (FD_ISSET(s_link[i], &rd)) {
                ev->readable |= 1UL << i;
            }
            if (FD_ISSET(s_link[i], &wr)) {
                ev->writable |= 1UL << i;
            }
        }
    }
    if (FD_ISSET(s_listen, &rd)) {
        int link;

        while ((link = accept_one()) >= 0) {
            ev->accepted |= 1UL << link;
            /* Data that came with the connection is read on the next pass. */
            ev->readable &= ~(1UL << link);
        }
    }
}

int tp_check(void)
{
    struct sockaddr_in addr;
    int len = sizeof(addr);

    if (getsockname(s_listen, (struct sockaddr *)&addr, &len) == SOCKET_ERROR) {
        int err = WSAGetLastError();

        return err ? err : -1;
    }
    return 0;
}

int tp_read(int link, u8 *buf, u32 size)
{
    int n;

    if (s_link[link] == INVALID_SOCKET) {
        return -1;
    }
    n = recv(s_link[link], (char *)buf, (int)size, 0);
    if (n > 0) {
        return n;
    }
    if (n == SOCKET_ERROR && WSAGetLastError() == WSAEWOULDBLOCK) {
        return 0;
    }
    return -1;
}

int tp_write(int link, const u8 *buf, u32 size)
{
    int n;

    if (s_link[link] == INVALID_SOCKET) {
        return -1;
    }
    n = send(s_link[link], (const char *)buf, (int)size, 0);
    if (n >= 0) {
        return n;
    }
    if (WSAGetLastError() == WSAEWOULDBLOCK) {
        return 0;
    }
    return -1;
}

void tp_drop(int link)
{
    if (s_link[link] != INVALID_SOCKET) {
        reset_socket(s_link[link]);
        s_link[link] = INVALID_SOCKET;
    }
}

void tp_wake(void)
{
    if (s_wake_tx != INVALID_SOCKET) {
        send(s_wake_tx, "w", 1, 0);
    }
}
