/*
 * TCPPEER - answers messages on one TCP connection. It has no code of
 * MCP9X: tools/memleak_run.py sends it messages with the lengths of the
 * frames that the daemon got and sent in another run, to see which memory
 * Windows takes for the same traffic without the daemon. It is not part of
 * the product.
 *
 * Usage: TCPPEER.EXE PORT
 *
 * The program listens on PORT on every address and accepts one connection.
 * A message starts with two numbers of 32 bits, low byte first: the length
 * of the whole message, 8 or more, and the length of the answer. The
 * program reads the message and sends an answer of that length, whose
 * bytes are 0. Neither length may be above LIMIT. The program ends when
 * the peer closes the connection between two messages or sends a message
 * whose first number is 0. It sets no option of the socket. The daemon
 * sets one, SO_LINGER, when it closes a connection; its sockets are also
 * non-blocking, and those of this program are not. TCPPEER has no window.
 *
 * The exit status is 0 when the connection ends or fails between two
 * messages, or after a message whose first number is 0. It is 2 for a
 * wrong PORT, or when Winsock could not be started or the port could not
 * be opened. It is 3 when no connection could be accepted, after a wrong
 * length, or when the connection ends or fails inside a message or an
 * answer.
 */
#include <windows.h>
#include <winsock.h>

#define LIMIT  0x20000UL
#define CHUNK  0x4000

static char s_in[CHUNK];        /* what the peer sent; not used */
static char s_zero[LIMIT];      /* the answer */

/* Reads n bytes; `to` is 0 for bytes that are not kept. Returns the number
   of bytes read, which is less than n when the connection ended or failed. */
static unsigned long take(SOCKET s, char *to, unsigned long n)
{
    unsigned long done = 0;

    while (done < n) {
        unsigned long want = n - done;
        int got;

        if (!to && want > CHUNK) {
            want = CHUNK;
        }
        got = recv(s, to ? to + done : s_in, (int)want, 0);
        if (got <= 0) {
            break;
        }
        done += (unsigned long)got;
    }
    return done;
}

static int answer(SOCKET s, unsigned long n)
{
    unsigned long done = 0;

    while (done < n) {
        int sent = send(s, s_zero + done, (int)(n - done), 0);

        if (sent <= 0) {
            return 0;
        }
        done += (unsigned long)sent;
    }
    return 1;
}

static int serve(SOCKET s)
{
    for (;;) {
        unsigned long head[2];
        unsigned long got = take(s, (char *)head, sizeof(head));

        if (got == 0 || (got == sizeof(head) && head[0] == 0)) {
            return 0;
        }
        if (got != sizeof(head) || head[0] < sizeof(head) || head[0] > LIMIT ||
            head[1] > LIMIT) {
            return 3;
        }
        if (take(s, NULL, head[0] - sizeof(head)) != head[0] - sizeof(head) ||
            !answer(s, head[1])) {
            return 3;
        }
    }
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    struct sockaddr_in addr;
    unsigned long port = 0;
    WSADATA wsa;
    SOCKET listener, peer;
    int status;

    (void)inst;
    (void)prev;
    (void)show;
    while (*cmd >= '0' && *cmd <= '9') {
        port = port * 10 + (unsigned long)(*cmd++ - '0');
    }
    if (port == 0 || port > 65535 || WSAStartup(MAKEWORD(1, 1), &wsa) != 0) {
        return 2;
    }
    listener = socket(AF_INET, SOCK_STREAM, 0);
    ZeroMemory(&addr, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons((u_short)port);
    if (listener == INVALID_SOCKET ||
        bind(listener, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
        listen(listener, 1) != 0) {
        WSACleanup();
        return 2;
    }
    peer = accept(listener, NULL, NULL);
    closesocket(listener);
    if (peer == INVALID_SOCKET) {
        WSACleanup();
        return 3;
    }
    status = serve(peer);
    closesocket(peer);
    WSACleanup();
    return status;
}
