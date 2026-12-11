/*
 * test_core.c - host tests of the plain C modules of the daemon:
 * sha256.c, auth.c, frame.c, ini.c, buf.c.
 *
 * Usage: test_core VECTOR_DIR      (tests/vectors)
 * Built with gcc -fsanitize=address,undefined by "make hosttest".
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "auth.h"
#include "buf.h"
#include "frame.h"
#include "ini.h"
#include "sha256.h"

static int s_checks;
static int s_failed;

#define CHECK(cond) \
    do { \
        s_checks++; \
        if (!(cond)) { \
            s_failed++; \
            printf("FAILED %s:%d: %s\n", __FILE__, __LINE__, #cond); \
        } \
    } while (0)

void *mem_alloc(u32 size) { return malloc(size); }
void *mem_realloc(void *p, u32 size) { return realloc(p, size); }
void mem_free(void *p) { free(p); }

/* Decodes hex ("-" is the empty string) into a malloc'ed buffer. */
static u8 *unhex(const char *s, u32 *len)
{
    size_t n = strcmp(s, "-") == 0 ? 0 : strlen(s) / 2;
    u8 *out = malloc(n + 1);
    size_t i;

    for (i = 0; i < n; i++) {
        unsigned v = 0;

        sscanf(s + i * 2, "%2x", &v);
        out[i] = (u8)v;
    }
    *len = (u32)n;
    return out;
}

static FILE *open_vectors(const char *dir, const char *name)
{
    char path[1024];
    FILE *f;

    snprintf(path, sizeof(path), "%s/%s", dir, name);
    f = fopen(path, "r");
    if (!f) {
        printf("cannot open %s\n", path);
        exit(2);
    }
    return f;
}

static void test_sha256(const char *dir)
{
    FILE *f = open_vectors(dir, "sha256.txt");
    char line[8192], a[4096], b[4096], c[4096], d[4096];
    int hashes = 0, hmacs = 0;

    while (fgets(line, sizeof(line), f)) {
        int n = sscanf(line, "%4095s %4095s %4095s %4095s", a, b, c, d);
        u8 out[SHA256_SIZE];
        u32 la, lb, lc;

        if (line[0] == '#' || n < 2) {
            continue;
        }
        if (n == 4 && strcmp(a, "hmac") == 0) {
            u8 *key = unhex(b, &la), *msg = unhex(c, &lb), *want = unhex(d, &lc);

            hmac_sha256(key, la, msg, lb, out);
            CHECK(lc == SHA256_SIZE && memcmp(out, want, SHA256_SIZE) == 0);
            free(key);
            free(msg);
            free(want);
            hmacs++;
        } else if (n == 2) {
            u8 *msg = unhex(a, &la), *want = unhex(b, &lb);
            Sha256 ctx;
            u32 i;

            sha256_init(&ctx);
            sha256_update(&ctx, msg, la);
            sha256_final(&ctx, out);
            CHECK(lb == SHA256_SIZE && memcmp(out, want, SHA256_SIZE) == 0);
            /* The same message one byte at a time. */
            sha256_init(&ctx);
            for (i = 0; i < la; i++) {
                sha256_update(&ctx, msg + i, 1);
            }
            sha256_final(&ctx, out);
            CHECK(memcmp(out, want, SHA256_SIZE) == 0);
            free(msg);
            free(want);
            hashes++;
        }
    }
    fclose(f);
    CHECK(hashes >= 4);
    CHECK(hmacs >= 4);
    CHECK(bytes_equal((const u8 *)"abc", (const u8 *)"abc", 3));
    CHECK(!bytes_equal((const u8 *)"abc", (const u8 *)"abd", 3));
}

static void test_auth(const char *dir)
{
    FILE *f = open_vectors(dir, "auth.txt");
    char line[4096], a[1024], b[1024], c[1024], d[1024], e[1024];
    int cases = 0;

    while (fgets(line, sizeof(line), f)) {
        u8 out[MCP9X_MAC_SIZE];
        u32 ls, lc, ln, l1, l2;
        u8 *secret, *cn, *sn, *want_c, *want_s;

        if (line[0] == '#' || sscanf(line, "%1023s %1023s %1023s %1023s %1023s", a, b, c, d, e) != 5) {
            continue;
        }
        secret = unhex(a, &ls);
        cn = unhex(b, &lc);
        sn = unhex(c, &ln);
        want_c = unhex(d, &l1);
        want_s = unhex(e, &l2);
        CHECK(lc == MCP9X_NONCE_SIZE && ln == MCP9X_NONCE_SIZE);
        auth_client_proof(secret, ls, cn, sn, out);
        CHECK(memcmp(out, want_c, MCP9X_MAC_SIZE) == 0);
        auth_server_proof(secret, ls, cn, sn, out);
        CHECK(memcmp(out, want_s, MCP9X_MAC_SIZE) == 0);
        free(secret);
        free(cn);
        free(sn);
        free(want_c);
        free(want_s);
        cases++;
    }
    fclose(f);
    CHECK(cases >= 4);
}

static void test_frames(const char *dir)
{
    FILE *f = open_vectors(dir, "frames.txt");
    char line[4096], name[128], payload_hex[2048], frame_hex[2048];
    unsigned kind, cmd, flags, status, req_id, timeout;
    int cases = 0;

    while (fgets(line, sizeof(line), f)) {
        Mcp9xHeader h;
        u8 raw[MCP9X_HEADER_SIZE];
        u8 *frame, *payload;
        u32 frame_len, payload_len;

        if (line[0] == '#' ||
            sscanf(line, "%127s %u %x %x %u %u %u %2047s %2047s", name, &kind, &cmd, &flags,
                   &status, &req_id, &timeout, payload_hex, frame_hex) != 9) {
            continue;
        }
        frame = unhex(frame_hex, &frame_len);
        payload = unhex(payload_hex, &payload_len);
        CHECK(frame_len == MCP9X_HEADER_SIZE + payload_len);
        frame_decode(frame, &h);
        CHECK(h.magic[0] == 'M' && h.magic[1] == 'C' && h.magic[2] == '9' && h.magic[3] == 'X');
        CHECK(h.version == MCP9X_PROTO_VERSION);
        CHECK(h.kind == kind);
        CHECK(h.cmd_id == cmd);
        CHECK(h.flags == flags);
        CHECK(h.status == status);
        CHECK(h.req_id == req_id);
        CHECK(h.timeout_ms == timeout);
        CHECK(h.payload_len == payload_len);
        CHECK(memcmp(frame + MCP9X_HEADER_SIZE, payload, payload_len) == 0);
        frame_encode(&h, raw);
        CHECK(memcmp(raw, frame, MCP9X_HEADER_SIZE) == 0);
        /* The packed struct has the layout of the wire on this machine. */
        CHECK(memcmp(&h, frame, MCP9X_HEADER_SIZE) == 0);
        free(frame);
        free(payload);
        cases++;
    }
    fclose(f);
    CHECK(cases >= 8);
}

static void test_frame_checks(void)
{
    Mcp9xHeader h;
    u8 raw[MCP9X_HEADER_SIZE];

    frame_fill(&h, MCP9X_KIND_REQUEST, MCP9X_SYS_PING, 0, 0, 7, 100);
    CHECK(frame_check_request(&h, 100) == FRAME_OK);
    CHECK(frame_check_request(&h, 99) == FRAME_TOO_LARGE);
    h.payload_len = 0xFFFFFFFFUL;
    CHECK(frame_check_request(&h, MCP9X_MAX_PAYLOAD) == FRAME_TOO_LARGE);
    h.payload_len = 0;
    h.req_id = 0;
    CHECK(frame_check_request(&h, 100) == FRAME_BAD_REQ_ID);
    h.req_id = 1;
    h.kind = MCP9X_KIND_RESPONSE;
    CHECK(frame_check_request(&h, 100) == FRAME_BAD_KIND);
    h.kind = MCP9X_KIND_REQUEST;
    h.version = 2;
    CHECK(frame_check_request(&h, 100) == FRAME_BAD_VERSION);
    h.version = MCP9X_PROTO_VERSION;
    h.magic[3] = 'Y';
    CHECK(frame_check_request(&h, 100) == FRAME_BAD_MAGIC);

    frame_fill(&h, MCP9X_KIND_RESPONSE, 0x1234, 0x0002, MCP9X_E_TIMEOUT, 0xA1B2C3D4UL, 0x01020304UL);
    frame_encode(&h, raw);
    CHECK(raw[6] == 0x34 && raw[7] == 0x12);
    CHECK(raw[12] == 0xD4 && raw[15] == 0xA1);
    CHECK(raw[20] == 0x04 && raw[23] == 0x01);
}

static void test_reader(void)
{
    static const u8 data[] = { 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x03, 0x00, 'a', 'b', 'c' };
    Reader r;
    const u8 *s;
    u16 len;

    rd_init(&r, data, sizeof(data));
    CHECK(rd_u8(&r) == 0x01);
    CHECK(rd_u16(&r) == 0x0302);
    CHECK(rd_u32(&r) == 0x07060504UL);
    s = rd_str(&r, &len);
    CHECK(s && len == 3 && memcmp(s, "abc", 3) == 0);
    CHECK(!r.failed && r.left == 0);
    CHECK(rd_u8(&r) == 0 && r.failed);

    /* A string whose length field points past the end. */
    rd_init(&r, data + 7, 4);
    s = rd_str(&r, &len);
    CHECK(s == NULL && r.failed);
    /* After a failure every read fails. */
    CHECK(rd_bytes(&r, 0) == NULL);

    rd_init(&r, data, 3);
    CHECK(rd_u32(&r) == 0 && r.failed);
    rd_init(&r, NULL, 0);
    CHECK(rd_bytes(&r, 0) == NULL || !r.failed);
}

static void test_buf(void)
{
    Buf b;
    u32 i;

    buf_init(&b);
    buf_u8(&b, 0xAB);
    buf_u16(&b, 0x1234);
    buf_u32(&b, 0xDEADBEEFUL);
    buf_cstr(&b, "hey");
    CHECK(!b.failed && b.len == 1 + 2 + 4 + 2 + 3);
    CHECK(b.data[0] == 0xAB && b.data[1] == 0x34 && b.data[2] == 0x12);
    CHECK(get_u32(b.data + 3) == 0xDEADBEEFUL);
    CHECK(get_u16(b.data + 7) == 3 && memcmp(b.data + 9, "hey", 3) == 0);
    buf_patch_u32(&b, 3, 5);
    CHECK(get_u32(b.data + 3) == 5);
    for (i = 0; i < 100000; i++) {
        buf_u32(&b, i);
    }
    CHECK(!b.failed && b.len == 12 + 400000);
    CHECK(get_u32(b.data + 12 + 4 * 99999) == 99999);
    buf_free(&b);
    CHECK(b.data == NULL && b.len == 0);
}

static void test_ini(void)
{
    static const char text[] =
        "; comment\r\n"
        "stray=1\r\n"
        "[Other]\r\n"
        "Port=1\r\n"
        "\r\n"
        "[mcp9x]\r\n"
        "  Port = 9800  \r\n"
        "Secret= two words \t\r\n"
        "# another comment\r\n"
        "Empty=\r\n"
        "Hex=0x1F\r\n"
        "Bad=12a\r\n"
        "Big=4294967295\r\n"
        "TooBig=4294967296\r\n"
        "NoEquals\r\n"
        "[Write]\n"
        "Port=1\n"
        "last=value";
    u32 len = sizeof(text) - 1;
    char out[32];
    char small[4];
    u8 ip[4];

    CHECK(ini_get(text, len, "mcp9x", "Port", out, sizeof(out)) == 4 && strcmp(out, "9800") == 0);
    CHECK(ini_get(text, len, "MCP9X", "port", out, sizeof(out)) == 4);
    CHECK(ini_get(text, len, "mcp9x", "Secret", out, sizeof(out)) == 9 && strcmp(out, "two words") == 0);
    CHECK(ini_get(text, len, "mcp9x", "Empty", out, sizeof(out)) == 0 && out[0] == '\0');
    CHECK(ini_get(text, len, "mcp9x", "Missing", out, sizeof(out)) == -1);
    CHECK(ini_get(text, len, "mcp9x", "stray", out, sizeof(out)) == -1);
    CHECK(ini_get(text, len, "mcp9x", "NoEquals", out, sizeof(out)) == -1);
    CHECK(ini_get(text, len, "nosuch", "Port", out, sizeof(out)) == -1);
    CHECK(ini_get(text, len, "write", "Port", out, sizeof(out)) == 1 && strcmp(out, "1") == 0);
    CHECK(ini_get(text, len, "write", "last", out, sizeof(out)) == 5 && strcmp(out, "value") == 0);
    CHECK(ini_get(text, len, "mcp9x", "Secret", small, sizeof(small)) == -1);
    CHECK(ini_get(text, 0, "mcp9x", "Port", out, sizeof(out)) == -1);

    CHECK(ini_get_u32(text, len, "mcp9x", "Port", 1) == 9800);
    CHECK(ini_get_u32(text, len, "mcp9x", "Hex", 1) == 31);
    CHECK(ini_get_u32(text, len, "mcp9x", "Bad", 77) == 77);
    CHECK(ini_get_u32(text, len, "mcp9x", "Empty", 77) == 77);
    CHECK(ini_get_u32(text, len, "mcp9x", "Missing", 77) == 77);
    CHECK(ini_get_u32(text, len, "mcp9x", "Big", 77) == 0xFFFFFFFFUL);
    CHECK(ini_get_u32(text, len, "mcp9x", "TooBig", 77) == 77);

    CHECK(parse_ipv4("10.0.9.1", ip) && ip[0] == 10 && ip[1] == 0 && ip[2] == 9 && ip[3] == 1);
    CHECK(parse_ipv4("255.255.255.255", ip) && ip[3] == 255);
    CHECK(!parse_ipv4("10.0.9", ip));
    CHECK(!parse_ipv4("10.0.9.256", ip));
    CHECK(!parse_ipv4("10.0.9.1.", ip));
    CHECK(!parse_ipv4("10..9.1", ip));
    CHECK(!parse_ipv4("", ip));
    CHECK(!parse_ipv4("a.b.c.d", ip));
}

int main(int argc, char **argv)
{
    const char *dir = argc > 1 ? argv[1] : "tests/vectors";

    test_sha256(dir);
    test_auth(dir);
    test_frames(dir);
    test_frame_checks();
    test_reader();
    test_buf();
    test_ini();
    printf("%d checks, %d failed\n", s_checks, s_failed);
    return s_failed ? 1 : 0;
}
