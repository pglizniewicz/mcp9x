/*
 * test_core.c - host tests of the plain C modules of the daemon:
 * sha256.c, auth.c, frame.c, ini.c, buf.c, comwire.c, instwait.c,
 * vxdsum.c, and of ioctl.c, ioseq.c and geom.c of the driver.
 *
 * Usage: test_core VECTOR_DIR      (tests/vectors)
 * Built with gcc -fsanitize=address,undefined by "make hosttest".
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "auth.h"
#include "buf.h"
#include "comwire.h"
#include "frame.h"
#include "ini.h"
#include "instwait.h"
#include "ioctl.h"
#include "ioseq.h"
#include "geom.h"
#include "sha256.h"
#include "vxdsum.h"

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

/* ---- comwire.c -------------------------------------------------------- */

/* The text of the value at r in the notation of comvalues.txt, appended
   to out at *n. Returns 0 when the bytes are no value. */
static int note_value(Reader *r, char *out, size_t size, size_t *n)
{
    static const char *const names[] = {
        "EMPTY", "NULL", "I2", "I4", "R4", "R8", "CY", "DATE", "BSTR",
        "DISPATCH", "ERROR", "BOOL"
    };
    CwValue v;
    u32 i;

#define NOTE(...) \
    do { \
        if (*n < size) { \
            *n += (size_t)snprintf(out + *n, size - *n, __VA_ARGS__); \
        } \
    } while (0)

    if (!cw_read(r, &v)) {
        return 0;
    }
    switch (v.tag) {
    case MCP9X_COM_V_EMPTY:
    case MCP9X_COM_V_NULL:
        NOTE("%s", names[v.tag]);
        break;
    case MCP9X_COM_V_MISSING:
        NOTE("MISSING");
        break;
    case MCP9X_COM_V_I2:
    case MCP9X_COM_V_I4:
        NOTE("%s:%ld", names[v.tag], (long)(int32_t)v.num);
        break;
    case MCP9X_COM_V_UI1:
        NOTE("UI1:%lu", (unsigned long)v.num);
        break;
    case MCP9X_COM_V_BOOL:
    case MCP9X_COM_V_DISPATCH:
        NOTE("%s:%lu", names[v.tag], (unsigned long)v.num);
        break;
    case MCP9X_COM_V_ERROR:
        NOTE("ERROR:%08lx", (unsigned long)v.num);
        break;
    case MCP9X_COM_V_COERCED:
    case MCP9X_COM_V_UNSUPPORTED:
        NOTE("%s:%u", v.tag == MCP9X_COM_V_COERCED ? "COERCED" : "UNSUPPORTED", (unsigned)v.vt);
        if (v.tag == MCP9X_COM_V_UNSUPPORTED) {
            break;
        }
        NOTE(":");
        /* fall through */
    case MCP9X_COM_V_R4:
    case MCP9X_COM_V_R8:
    case MCP9X_COM_V_CY:
    case MCP9X_COM_V_DATE:
    case MCP9X_COM_V_BSTR:
        if (v.tag != MCP9X_COM_V_COERCED) {
            NOTE("%s:", names[v.tag]);
        }
        for (i = 0; i < v.len; i++) {
            NOTE("%02x", v.bytes[i]);
        }
        if (v.len == 0) {
            NOTE("-");
        }
        break;
    case MCP9X_COM_V_ARRAY:
        NOTE("ARRAY[");
        for (i = 0; i < v.dims; i++) {
            NOTE("%s%ld,%lu", i ? ";" : "", (long)(int32_t)v.lower[i], (unsigned long)v.count[i]);
        }
        NOTE("](");
        for (i = 0; i < v.elements; i++) {
            if (i) {
                NOTE(",");
            }
            if (!note_value(r, out, size, n)) {
                return 0;
            }
        }
        NOTE(")");
        break;
    default:
        return 0;
    }
#undef NOTE
    return 1;
}

/* Reads the value at r with cw_read() and appends it to b with
   cw_write(), the elements of an array too. */
static int copy_value(Reader *r, Buf *b)
{
    CwValue v;
    u32 i;

    if (!cw_read(r, &v)) {
        return 0;
    }
    cw_write(b, &v);
    for (i = 0; i < v.elements; i++) {
        if (!copy_value(r, b)) {
            return 0;
        }
    }
    return 1;
}

/* A copy in a block of exactly len bytes, so that the sanitizer sees a
   read past the end. */
static u8 *exact(const u8 *data, u32 len)
{
    u8 *copy = malloc(len ? len : 1);

    memcpy(copy, data, len);
    return len ? copy : (free(copy), (u8 *)NULL);
}

static int one_value(const u8 *data, u32 len, int side)
{
    u8 *copy = exact(data, len);
    u32 used = 0;
    int ok = cw_check(copy, len, 1, side, &used) && used == len;

    free(copy);
    return ok;
}

static void test_comvalues(const char *dir)
{
    FILE *f = open_vectors(dir, "comvalues.txt");
    char line[8192], name[256], req[16], resp[16], hex[4096], text[4096];
    int cases = 0, arrays = 0;

    while (fgets(line, sizeof(line), f)) {
        int ok[2];
        int side;
        u8 *data;
        u32 len;

        if (line[0] == '#' ||
            sscanf(line, "%255s %15s %15s %4095s %4095s", name, req, resp, hex, text) != 5) {
            continue;
        }
        data = unhex(hex, &len);
        ok[CW_REQUEST] = strcmp(req, "ok") == 0;
        ok[CW_RESPONSE] = strcmp(resp, "ok") == 0;
        for (side = CW_REQUEST; side <= CW_RESPONSE; side++) {
            u32 cut;

            if (one_value(data, len, side) != ok[side]) {
                s_checks++;
                s_failed++;
                printf("FAILED comvalues %s: side %d is not %s\n", name, side,
                       ok[side] ? "ok" : "bad");
                continue;
            }
            s_checks++;
            /* No shorter input is a value. */
            for (cut = 0; ok[side] && cut < len; cut++) {
                CHECK(!one_value(data, cut, side));
            }
        }
        if (ok[CW_REQUEST] || ok[CW_RESPONSE]) {
            char noted[4096];
            size_t n = 0;
            u8 *copy = exact(data, len);
            Reader r;
            Buf b;

            noted[0] = '\0';
            rd_init(&r, copy, len);
            CHECK(note_value(&r, noted, sizeof(noted), &n) && r.left == 0);
            if (strcmp(noted, text) != 0) {
                s_failed++;
                printf("FAILED comvalues %s: read as %s\n", name, noted);
            }
            s_checks++;
            buf_init(&b);
            rd_init(&r, copy, len);
            CHECK(copy_value(&r, &b) && !b.failed);
            CHECK(b.len == len && memcmp(b.data, copy, len) == 0);
            buf_free(&b);
            free(copy);
            if (data[0] == MCP9X_COM_V_ARRAY) {
                arrays++;
            }
        } else {
            CHECK(strcmp(text, "-") == 0);
        }
        free(data);
        cases++;
    }
    fclose(f);
    CHECK(cases >= 60 && arrays >= 10);
}

static void test_comwire(void)
{
    /* I4 7, MISSING, BSTR "a", then one byte that is part of no value. */
    static const u8 args[] = {
        0x03, 0x07, 0x00, 0x00, 0x00, 0x80, 0x08, 0x02, 0x00, 0x00, 0x00, 0x61, 0x00, 0xEE
    };
    /* A count of 0xFFFFFFFF in each of two dimensions. */
    static const u8 wide[] = {
        0x83, 0x02, 0, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF, 0, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF, 0
    };
    CwValue v;
    Reader r;
    u32 used = 99;

    CHECK(cw_check(args, sizeof(args), 3, CW_REQUEST, &used) && used == sizeof(args) - 1);
    CHECK(cw_check(args, sizeof(args), 0, CW_REQUEST, &used) && used == 0);
    CHECK(cw_check(args, sizeof(args), 1, CW_RESPONSE, &used) && used == 5);
    CHECK(!cw_check(args, sizeof(args), 2, CW_RESPONSE, &used) && used == 0);
    CHECK(!cw_check(args, sizeof(args), 4, CW_REQUEST, &used));
    CHECK(!cw_check(args, sizeof(args) - 2, 3, CW_REQUEST, &used));
    CHECK(!cw_check(NULL, 0, 1, CW_REQUEST, &used));
    CHECK(cw_check(NULL, 0, 0, CW_REQUEST, &used) && used == 0);
    CHECK(!cw_check(wide, sizeof(wide), 1, CW_RESPONSE, &used));

    rd_init(&r, args, sizeof(args));
    CHECK(cw_read(&r, &v) && v.tag == MCP9X_COM_V_I4 && v.num == 7);
    CHECK(cw_read(&r, &v) && v.tag == MCP9X_COM_V_MISSING);
    CHECK(cw_read(&r, &v) && v.tag == MCP9X_COM_V_BSTR && v.len == 2 && v.bytes == args + 11);
    CHECK(!cw_read(&r, &v) && r.failed && v.bytes == NULL && v.len == 0);
    /* After a failure every read fails. */
    CHECK(!cw_read(&r, &v));
}

/* What /install concludes from the result of the worker (PLAN.md 3.2). */
static void test_instwait(void)
{
    const u32 limit = 35000;

    /* No result: the wait goes on until the limit or the end of the
       supervisor. */
    CHECK(inst_verdict(SH_LISTEN_NONE, 0, 0, 0, limit) == INST_WAIT);
    CHECK(inst_verdict(SH_LISTEN_NONE, 0, 0, limit - 1, limit) == INST_WAIT);
    CHECK(inst_verdict(SH_LISTEN_NONE, 0, 0, limit, limit) == INST_NO_RESULT);
    CHECK(inst_verdict(SH_LISTEN_NONE, 0, 1, 100, limit) == INST_NO_RESULT);
    /* A port in use is no result before the limit. A worker that still
       tries the port at the limit: the port is in use. */
    CHECK(inst_verdict(SH_LISTEN_BUSY, 10048, 0, 29999, limit) == INST_WAIT);
    CHECK(inst_verdict(SH_LISTEN_BUSY, 0, 0, 29999, limit) == INST_WAIT);
    CHECK(inst_verdict(SH_LISTEN_BUSY, 10048, 0, limit, limit) == INST_PORT_IN_USE);
    CHECK(inst_verdict(SH_LISTEN_BUSY, 10048, 1, 5000, limit) == INST_NO_RESULT);
    CHECK(inst_verdict(SH_LISTEN_BUSY, 10048, 1, limit, limit) == INST_NO_RESULT);
    /* A result counts before the limit and before the end of the
       supervisor. */
    CHECK(inst_verdict(SH_LISTEN_OPEN, 0, 0, 500, limit) == INST_OK);
    CHECK(inst_verdict(SH_LISTEN_OPEN, 0, 1, limit + 1, limit) == INST_OK);
    CHECK(inst_verdict(SH_LISTEN_FAILED, 10049, 0, 300, limit) == INST_BAD_ADDRESS);
    CHECK(inst_verdict(SH_LISTEN_FAILED, 10048, 0, 30500, limit) == INST_PORT_IN_USE);
    CHECK(inst_verdict(SH_LISTEN_FAILED, 10048, 1, limit + 1, limit) == INST_PORT_IN_USE);
    CHECK(inst_verdict(SH_LISTEN_FAILED, 10050, 0, 300, limit) == INST_WINSOCK);
    /* A worker that goes on trying for its address is a result too. */
    CHECK(inst_verdict(SH_LISTEN_LATER, 10049, 0, 300, limit) == INST_BAD_ADDRESS);
    CHECK(inst_verdict(SH_LISTEN_LATER, 10049, 1, limit + 1, limit) == INST_BAD_ADDRESS);
    CHECK(inst_verdict(SH_LISTEN_LATER, 10050, 0, 300, limit) == INST_WINSOCK);
    CHECK(inst_verdict(SH_LISTEN_LATER, 0, 0, 300, limit) == INST_WAIT);
    /* "failed" with the error 0 is a read while the supervisor clears the
       fields: no result. */
    CHECK(inst_verdict(SH_LISTEN_FAILED, 0, 0, 300, limit) == INST_WAIT);
    CHECK(inst_verdict(SH_LISTEN_FAILED, 0, 0, limit, limit) == INST_NO_RESULT);
    CHECK(inst_verdict(SH_LISTEN_FAILED, 0, 1, 300, limit) == INST_NO_RESULT);
    /* The values are the exit statuses of /install. */
    CHECK(INST_OK == 0 && INST_NO_RESULT == 3 && INST_BAD_ADDRESS == 4);
    CHECK(INST_PORT_IN_USE == 5 && INST_WINSOCK == 6);

    CHECK(inst_seconds_left(0, 30000) == 30);
    CHECK(inst_seconds_left(1, 30000) == 30);
    CHECK(inst_seconds_left(1000, 30000) == 29);
    CHECK(inst_seconds_left(3000, 30000) == 27);
    CHECK(inst_seconds_left(29001, 30000) == 1);
    CHECK(inst_seconds_left(30000, 30000) == 0);
    CHECK(inst_seconds_left(40000, 30000) == 0);
}

/* The checksum of a file that holds "abc" (the hash is the example of
   FIPS 180-4), then the same with each byte changed in turn. */
static void test_vxdsum(void)
{
    static const u8 end[VXDSUM_SIZE] = {
        'M',  '9',  'X',  'S',  3,    0,    0,    0,    0xBA, 0x78, 0x16, 0xBF, 0x8F, 0x01,
        0xCF, 0xEA, 0x41, 0x41, 0x40, 0xDE, 0x5D, 0xAE, 0x22, 0x23, 0xB0, 0x03, 0x61, 0xA3,
        0x96, 0x17, 0x7A, 0x9C, 0xB4, 0x10, 0xFF, 0x61, 0xF2, 0x00, 0x15, 0xAD
    };
    u8 bad[VXDSUM_SIZE], hash[SHA256_SIZE];
    Sha256 sum;
    u32 i;

    sha256_init(&sum);
    sha256_update(&sum, "abc", 3);
    sha256_final(&sum, hash);
    CHECK(vxdsum_check(end, 3, hash) == VXDSUM_OK);
    CHECK(vxdsum_check(end, 2, hash) == VXDSUM_LENGTH);
    CHECK(vxdsum_check(end, 4, hash) == VXDSUM_LENGTH);
    for (i = 0; i < VXDSUM_SIZE; i++) {
        memcpy(bad, end, sizeof(bad));
        bad[i] ^= 0x01;
        CHECK(vxdsum_check(bad, 3, hash) ==
              (i < 4 ? VXDSUM_NONE : i < 8 ? VXDSUM_LENGTH : VXDSUM_DAMAGED));
    }
    hash[31] ^= 0x80;
    CHECK(vxdsum_check(end, 3, hash) == VXDSUM_DAMAGED);
}

/* The checks of a device control call in the driver (src/vxd/ioctl.c). */
static void test_ioctl(void)
{
    const u32 iface = 0x11223344UL;
    const IoctlDef *def = 0;
    IoctlDef strict;
    IoctlIn in;
    Dioc good;
    Dioc p;
    u32 n;

    /* These checks of ioctl_pages() cover the first and the last address
       that a program can use, and lengths that pass the end or wrap. */
    CHECK(ioctl_pages(0x00400000UL, 1) == 1);
    CHECK(ioctl_pages(0x00400000UL, 4096) == 1);
    CHECK(ioctl_pages(0x00400000UL, 4097) == 2);
    CHECK(ioctl_pages(0x00400FFFUL, 2) == 2);
    CHECK(ioctl_pages(0x00400FFFUL, 4098) == 3);
    CHECK(ioctl_pages(0x003FFFFFUL, 2) == 0);
    CHECK(ioctl_pages(0, 8) == 0);
    CHECK(ioctl_pages(0x00500000UL, 0) == 0);
    CHECK(ioctl_pages(0xBFFFFFFFUL, 1) == 1);
    CHECK(ioctl_pages(0xBFFFFFFFUL, 2) == 0);
    CHECK(ioctl_pages(0xC0000000UL, 1) == 0);
    CHECK(ioctl_pages(0xFFFFFFFCUL, 8) == 0);
    CHECK(ioctl_pages(0x00400000UL, 0xFFFFFFFFUL) == 0);
    CHECK(ioctl_pages(0x00400000UL, 0xBFC00000UL) == 0xBFC00UL);
    CHECK(ioctl_pages(0x00400000UL, 0xBFC00001UL) == 0);

    memset(&good, 0, sizeof(good));
    good.code = MCP9X_IOCTL_GET_VERSION;
    good.in_buf = 0x00401000UL;
    good.in_size = 8;
    good.out_buf = 0x00402000UL;
    good.out_size = 16;
    good.returned = 0x00403000UL;
    CHECK(ioctl_check(&good, &def) == 0);
    CHECK(def && def->code == MCP9X_IOCTL_GET_VERSION && def->in_size == 8 &&
          def->out_size == 16 && def->any_iface);
    p = good;
    p.returned = 0;
    CHECK(ioctl_check(&p, &def) == 0);
    p = good;
    p.out_size = 0x10000UL;
    CHECK(ioctl_check(&p, &def) == 0);

    def = 0;
    p = good;
    p.code = 99;
    CHECK(ioctl_check(&p, &def) == ERR_NOT_SUPPORTED);
    p = good;
    p.in_size = 7;
    CHECK(ioctl_check(&p, &def) == ERR_INVALID_PARAMETER);
    p.in_size = 9;
    CHECK(ioctl_check(&p, &def) == ERR_INVALID_PARAMETER);
    p = good;
    p.overlapped = 0x00404000UL;
    CHECK(ioctl_check(&p, &def) == ERR_INVALID_PARAMETER);
    p = good;
    p.out_size = 15;
    CHECK(ioctl_check(&p, &def) == ERR_INSUFFICIENT_BUFFER);
    p = good;
    p.in_buf = 0;
    CHECK(ioctl_check(&p, &def) == ERR_NOACCESS);
    p = good;
    p.out_buf = 0xBFFFFFF1UL;
    CHECK(ioctl_check(&p, &def) == ERR_NOACCESS);
    p.out_buf = 0xBFFFFFF0UL;
    CHECK(ioctl_check(&p, &def) == 0);
    def = 0;
    p = good;
    p.returned = 0xC0000000UL;
    CHECK(ioctl_check(&p, &def) == ERR_NOACCESS);
    CHECK(def == 0);

    /* The version call accepts any interface; another call does not. */
    memset(&in, 0, sizeof(in));
    in.head.size = 8;
    in.head.iface = iface;
    memset(&strict, 0, sizeof(strict));
    strict.code = 99;
    strict.in_size = 8;
    strict.out_size = 16;
    CHECK(ioctl_check_in(&strict, &good, &in, iface, &n) == 0 && n == 16);
    CHECK(ioctl_check_in(&strict, &good, &in, iface + 1, &n) == ERR_REVISION_MISMATCH);
    strict.any_iface = 1;
    CHECK(ioctl_check_in(&strict, &good, &in, iface + 1, &n) == 0);
    in.head.size = 12;
    CHECK(ioctl_check_in(&strict, &good, &in, iface, &n) == ERR_INVALID_PARAMETER);
}

/* The calls with a range of memory. */
static u32 call_check(Dioc *p, const IoctlIn *in, u32 *n)
{
    const IoctlDef *def = 0;
    u32 err = ioctl_check(p, &def);

    *n = 0;
    return err ? err : ioctl_check_in(def, p, in, in->head.iface, n);
}

static void test_ioctl_mem(void)
{
    IoctlIn in;
    Dioc p;
    u32 n;

    CHECK(sizeof(in.mem) == 20);
    memset(&in, 0, sizeof(in));
    in.head.size = 20;
    in.head.iface = 7;
    in.mem.addr = 0xFFFF0000UL;
    in.mem.len = 0x10000UL;
    memset(&p, 0, sizeof(p));
    p.code = MCP9X_IOCTL_PHYS_READ;
    p.in_buf = 0x00401000UL;
    p.in_size = 20;
    p.out_buf = 0x00500000UL;
    p.out_size = 0x10000UL;

    /* A read: up to 64 KB, to the last address, into a buffer that holds it. */
    CHECK(call_check(&p, &in, &n) == 0 && n == 0x10000UL);
    in.mem.flags = MCP9X_MEM_DEVICE;
    CHECK(call_check(&p, &in, &n) == 0);
    in.mem.flags = 2;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.mem.flags = 0;
    in.mem.addr++;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.mem.addr = 0;
    in.mem.len = 0x10001UL;
    p.out_size = 0x20000UL;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.mem.len = 0;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.mem.len = 100;
    p.out_size = 99;
    CHECK(call_check(&p, &in, &n) == ERR_INSUFFICIENT_BUFFER);
    p.out_size = 100;
    CHECK(call_check(&p, &in, &n) == 0 && n == 100);
    p.out_buf = 0xBFFFFFF0UL;
    CHECK(call_check(&p, &in, &n) == ERR_NOACCESS);
    p.out_buf = 0x00500000UL;
    p.in_size = 21;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 20;

    /* The memory of the system begins at C0000000h. */
    p.code = MCP9X_IOCTL_KERN_READ;
    in.mem.addr = 0xBFFFFFFFUL;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.mem.addr = 0xC0000000UL;
    CHECK(call_check(&p, &in, &n) == 0 && n == 100);
    in.mem.flags = MCP9X_MEM_DEVICE;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.mem.flags = 0;

    /* A write: the data follow the structure, and nothing is returned. */
    p.code = MCP9X_IOCTL_PHYS_WRITE;
    p.out_buf = 0;
    p.out_size = 0;
    p.in_size = 120;
    CHECK(call_check(&p, &in, &n) == 0 && n == 0);
    p.in_size = 119;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 121;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 20 + 0x10001UL;
    in.mem.len = 0x10001UL;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 19;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);

    CHECK(mem_pages(0, 1) == 1);
    CHECK(mem_pages(0xFFF, 2) == 2);
    CHECK(mem_pages(1, 0x10000UL) == 17);
    CHECK(mem_pages(0xFFFF0000UL, 0x10000UL) == 16);
}

static void set_step(Mcp9xVxdStep *s, u32 op, u32 port, u32 width)
{
    memset(s, 0, sizeof(*s));
    s->op = op;
    s->port = port;
    s->width = width;
}

/* The index ports that a list of two steps makes the driver restore. */
static u32 pairs_of(u32 op1, u32 port1, u32 width1, u32 op2, u32 port2, u32 width2)
{
    Mcp9xVxdStep s[2];

    set_step(&s[0], op1, port1, width1);
    set_step(&s[1], op2, port2, width2);
    return ioseq_check(s, 2) ? 0xFFFFFFFFUL : ioseq_pairs(s, 2);
}

static void put_le32(u8 *p, u32 v)
{
    p[0] = (u8)v;
    p[1] = (u8)(v >> 8);
    p[2] = (u8)(v >> 16);
    p[3] = (u8)(v >> 24);
}

/* The input of the DISK calls (src/vxd/ioctl.c). */
static void test_ioctl_disk(void)
{
    IoctlIn in;
    Dioc p;
    u32 n;
    u32 code;

    CHECK(sizeof(in.disk) == 20 && sizeof(Mcp9xVxdDiskInfo) == 24);
    memset(&in, 0, sizeof(in));
    in.head.size = 20;
    in.disk.disk = 127;
    in.disk.count = 7;
    in.disk.lba = 0xFFFFFFFFUL;     /* geom_check() refuses it, not ioctl.c */
    memset(&p, 0, sizeof(p));
    p.code = MCP9X_IOCTL_DISK_READ;
    p.in_buf = 0x00401000UL;
    p.in_size = 20;
    p.out_buf = 0x00500000UL;
    p.out_size = 7 * 512;
    CHECK(call_check(&p, &in, &n) == 0 && n == 7 * 512);
    p.out_size--;
    CHECK(call_check(&p, &in, &n) == ERR_INSUFFICIENT_BUFFER);
    p.out_size = 4096;
    CHECK(call_check(&p, &in, &n) == 0 && n == 7 * 512);
    in.disk.count = 8;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.count = 0;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.count = 1;
    in.disk.disk = 128;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.disk = 0;
    p.in_size = 21;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 20;
    p.out_buf = 0xBFFFFF00UL;
    CHECK(call_check(&p, &in, &n) == ERR_NOACCESS);

    p.code = MCP9X_IOCTL_VOL_FLUSH;
    p.in_size = in.head.size = 12;
    p.out_buf = p.out_size = 0;
    in.vol.unit = 25;
    CHECK(call_check(&p, &in, &n) == 0 && n == 0);
    in.vol.unit = 26;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.vol.unit = 2;
    p.in_size = 13;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);

    /* The two calls of the reset take only a Mcp9xVxdIn, and refuse a
       caller with another interface. */
    p.code = MCP9X_IOCTL_RESET_ARM;
    p.in_size = in.head.size = 8;
    CHECK(call_check(&p, &in, &n) == 0 && n == 0);
    p.code = MCP9X_IOCTL_RESET;
    CHECK(call_check(&p, &in, &n) == 0 && n == 0);
    p.in_size = 9;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 8;
    for (code = MCP9X_IOCTL_RESET_ARM; code <= MCP9X_IOCTL_RESET; code++) {
        const IoctlDef *def = 0;

        p.code = code;
        CHECK(ioctl_check(&p, &def) == 0 && def && def->code == code);
        CHECK(def && ioctl_check_in(def, &p, &in, in.head.iface + 1, &n) ==
                         ERR_REVISION_MISMATCH);
    }
    p.code = 15;
    CHECK(call_check(&p, &in, &n) == ERR_NOT_SUPPORTED);

    /* DISK_WRITE: the sectors follow the structure, and there are as many
       bytes of them as `count` says. */
    p.code = MCP9X_IOCTL_DISK_WRITE;
    in.head.size = 20;
    in.disk.disk = 127;
    in.disk.lba = 0xFFFFFFFFUL;
    in.disk.count = 7;
    p.in_size = 20 + 7 * 512;
    CHECK(call_check(&p, &in, &n) == 0 && n == 0);
    p.in_size--;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 20 + 8 * 512;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.count = 8;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.count = 1;
    p.in_size = 20 + 2 * 512;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 20;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 20 + 512;
    CHECK(call_check(&p, &in, &n) == 0 && n == 0);
    in.disk.count = 0;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.count = 1;
    in.disk.disk = 128;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.disk = 0;
    {
        const IoctlDef *def = 0;

        CHECK(ioctl_check(&p, &def) == 0 && def && def->code == MCP9X_IOCTL_DISK_WRITE);
        CHECK(def && ioctl_check_in(def, &p, &in, in.head.iface + 1, &n) ==
                         ERR_REVISION_MISMATCH);
    }

    p.code = MCP9X_IOCTL_DISK_INFO;
    p.in_size = in.head.size = 20;
    memset(&in.disk.disk, 0, 12);
    p.out_buf = 0x00500000UL;
    p.out_size = 24;
    in.disk.count = 0;
    in.disk.lba = 0;
    CHECK(call_check(&p, &in, &n) == 0 && n == 24);
    p.out_size = 23;
    CHECK(call_check(&p, &in, &n) == ERR_INSUFFICIENT_BUFFER);
    p.out_size = 24;
    in.disk.count = 1;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    in.disk.count = 0;
    in.disk.lba = 1;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
}

/* What a result of Get Drive Map Info shows about a unit of interrupt 13h
   (geom_off_unit of src/vxd/geom.c). */
static void test_drive_answers(void)
{
    u8 info[16];
    u32 i;

    for (i = 0; i < sizeof(info); i++) {
        info[i] = 0;
    }
    info[0] = 16;
    info[1] = 16;
    info[2] = 0x03;
    info[3] = 0x81;
    /* A drive on the unit, and on another one. */
    CHECK(geom_off_unit(0, 0x440D, info, 0x81) == 0);
    CHECK(geom_off_unit(0, 0x440D, info, 0x80) == 1);
    CHECK(geom_off_unit(0, 0x440D, info, 0x82) == 1);
    /* A drive without a unit, such as a CD-ROM drive. */
    info[3] = 0xFF;
    CHECK(geom_off_unit(0, 0x440D, info, 0x81) == 1);
    /* A structure that Windows did not fill up to the unit is no evidence
       of another unit. */
    info[1] = 3;
    CHECK(geom_off_unit(0, 0x440D, info, 0x81) == 0);
    info[1] = 0;
    CHECK(geom_off_unit(0, 0x440D, info, 0x81) == 0);
    info[1] = 4;
    CHECK(geom_off_unit(0, 0x440D, info, 0x81) == 1);
    /* Only the error "no such drive" means that the letter is no drive. The
       unit in the structure does not count then. */
    info[3] = 0x80;
    CHECK(geom_off_unit(1, 0x000F, info, 0x81) == 1);
    CHECK(geom_off_unit(1, 0x0001, info, 0x81) == 0);
    CHECK(geom_off_unit(1, 0x0005, info, 0x81) == 0);
    CHECK(geom_off_unit(1, 0x0015, info, 0x81) == 0);
    CHECK(geom_off_unit(1, 0x440D, info, 0x81) == 0);
    CHECK(geom_off_unit(1, 0x1234000FUL, info, 0x81) == 1);     /* AX is 16 bits */
}

/* The size and the geometry of a disk (src/vxd/geom.c). The registers and
   the block of the first disk are those that Windows 98 SE returned on the
   bench. */
static void test_geom(void)
{
    static const u8 bench[26] = { 0x1A, 0, 2, 0, 0x20, 8, 0, 0, 0x10, 0, 0, 0, 0x3F, 0, 0, 0,
                                  0, 0xFE, 0x1F, 0, 0, 0, 0, 0, 0, 2 };
    Mcp9xVxdDiskInfo g;
    u8 block[26];
    u32 head, cx, lba;

    geom_from_chs(&g, 0x06BF, 0x3F02);
    CHECK(g.disks == 2 && g.extended == 0);
    CHECK(g.cylinders == 519 && g.heads == 64 && g.per_track == 63);
    CHECK(g.sectors == 519UL * 64 * 63);
    /* Cylinder, head and sector convert back to the number of the sector. */
    for (lba = 0; lba < g.sectors; lba += 4001) {
        u32 cylinder;

        cx = geom_cx(&g, lba, &head);
        cylinder = (cx >> 8) | ((cx & 0xC0) << 2);
        CHECK(head < 64 && (cx & 0x3F) >= 1 && cylinder < 519);
        CHECK((cylinder * 64 + head) * 63 + (cx & 0x3F) - 1 == lba);
    }
    CHECK(geom_cx(&g, 0, &head) == 1 && head == 0);
    CHECK(geom_cx(&g, 62, &head) == 63 && head == 0);
    CHECK(geom_cx(&g, 63, &head) == 1 && head == 1);
    CHECK(geom_cx(&g, 64UL * 63 - 1, &head) == 63 && head == 63);
    CHECK(geom_cx(&g, 64UL * 63, &head) == 0x0101 && head == 0);
    CHECK(geom_cx(&g, 256UL * 64 * 63, &head) == 0x0041 && head == 0);
    /* A call ends at the end of the track. */
    CHECK(geom_part(&g, 0, 7) == 7);
    CHECK(geom_part(&g, 56, 7) == 7);
    CHECK(geom_part(&g, 57, 7) == 6);
    CHECK(geom_part(&g, 62, 7) == 1);
    CHECK(geom_part(&g, 63, 7) == 7);
    CHECK(geom_part(&g, 62, 1) == 1);

    CHECK(geom_from_block(&g, bench) == 1);
    CHECK(g.extended == 1 && g.sectors == 2096640UL && g.per_track == 63);
    /* Function 02h reads the 519 cylinders of the geometry, and function 42h
       reads the cylinder after them. */
    CHECK(geom_by_chs(&g) == 2092608UL);
    CHECK(geom_part(&g, 57, 7) == 6);
    CHECK(geom_part(&g, 2092607UL, 7) == 1);
    CHECK(geom_part(&g, 2092608UL + 57, 7) == 7);
    CHECK(geom_check(&g, 0, 1) == 0);
    CHECK(geom_check(&g, 2096639UL, 1) == 0);
    CHECK(geom_check(&g, 2096633UL, 7) == 0);
    CHECK(geom_check(&g, 2096634UL, 7) == MCP9X_VXD_ERR_SECTOR);
    CHECK(geom_check(&g, 2096640UL, 1) == MCP9X_VXD_ERR_SECTOR);
    CHECK(geom_check(&g, 0xFFFFFFFFUL, 2) == MCP9X_VXD_ERR_SECTOR);
    CHECK(geom_check(&g, 0xFFFFFFFFUL, 7) == MCP9X_VXD_ERR_SECTOR);

    /* Larger than the driver of Windows can address. */
    memcpy(block, bench, sizeof(block));
    put_le32(block + 16, 0x10000000UL);
    CHECK(geom_from_block(&g, block) == 1 && g.sectors == 0x10000000UL);
    put_le32(block + 16, 0x10000001UL);
    CHECK(geom_from_block(&g, block) == 1 && g.sectors == 0x10000000UL);
    put_le32(block + 16, 5);
    put_le32(block + 20, 1);
    CHECK(geom_from_block(&g, block) == 1 && g.sectors == 0x10000000UL);
    CHECK(geom_check(&g, 0x0FFFFFFFUL, 1) == 0);
    CHECK(geom_check(&g, 0x10000000UL, 1) == MCP9X_VXD_ERR_SECTOR);

    /* No size, or a short block: the geometry of 08h stays in use. */
    geom_from_chs(&g, 0x06BF, 0x3F02);
    memset(block + 16, 0, 8);
    CHECK(geom_from_block(&g, block) == 0 && g.extended == 0 && g.sectors == 2092608UL);
    memcpy(block, bench, sizeof(block));
    block[0] = 0x19;
    CHECK(geom_from_block(&g, block) == 0 && g.sectors == 2092608UL);
    /* Sectors of another size: the driver refuses the disk. */
    memcpy(block, bench, sizeof(block));
    block[25] = 8;
    CHECK(geom_from_block(&g, block) == 0 && g.sectors == 0);
    CHECK(geom_check(&g, 0, 1) == MCP9X_VXD_ERR_SECTOR);
    /* Registers that do not hold a valid geometry. */
    geom_from_chs(&g, 0, 0x0001);
    CHECK(g.sectors == 0 && geom_by_chs(&g) == 0);
    CHECK(geom_from_block(&g, bench) == 1 && geom_part(&g, 0, 7) == 7);
    /* The largest geometry of 08h. */
    geom_from_chs(&g, 0xFFFF, 0xFF01);
    CHECK(g.cylinders == 1024 && g.heads == 256 && g.sectors == 1024UL * 256 * 63);
}

static void test_ioseq(void)
{
    Mcp9xVxdStep s;
    IoctlIn in;
    Dioc p;
    u32 n;

    CHECK(sizeof(in.io) == 12 && sizeof(s) == 16);
    memset(&in, 0, sizeof(in));
    in.head.size = 12;
    in.io.count = 64;
    memset(&p, 0, sizeof(p));
    p.code = MCP9X_IOCTL_IO_SEQ;
    p.in_buf = 0x00401000UL;
    p.in_size = 12 + 64 * 16;
    p.out_buf = 0x00500000UL;
    p.out_size = 256;
    CHECK(call_check(&p, &in, &n) == 0 && n == 256);
    p.out_size = 255;
    CHECK(call_check(&p, &in, &n) == ERR_INSUFFICIENT_BUFFER);
    p.out_size = 256;
    p.out_buf = 0xBFFFFF01UL;
    CHECK(call_check(&p, &in, &n) == ERR_NOACCESS);
    p.out_buf = 0x00500000UL;
    in.io.count = 63;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size += 16;
    in.io.count = 65;
    p.out_size = 260;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    p.in_size = 12;
    in.io.count = 0;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);
    /* A count whose product with the size of a step has the right low bits. */
    p.in_size = 12 + 16;
    in.io.count = 0x10000001UL;
    CHECK(call_check(&p, &in, &n) == ERR_INVALID_PARAMETER);

    set_step(&s, MCP9X_IO_IN, 0xFFFF, 1);
    CHECK(ioseq_check(&s, 1) == 0);
    s.width = 2;
    CHECK(ioseq_check(&s, 1) == ERR_INVALID_PARAMETER);
    set_step(&s, MCP9X_IO_OUT, 0xFFFC, 4);
    CHECK(ioseq_check(&s, 1) == 0);
    s.port = 0x10000UL;
    CHECK(ioseq_check(&s, 1) == ERR_INVALID_PARAMETER);
    set_step(&s, 2, 0x70, 1);
    CHECK(ioseq_check(&s, 1) == ERR_INVALID_PARAMETER);
    set_step(&s, MCP9X_IO_IN, 0x70, 3);
    CHECK(ioseq_check(&s, 1) == ERR_INVALID_PARAMETER);
    s.width = 0;
    CHECK(ioseq_check(&s, 1) == ERR_INVALID_PARAMETER);

    /* The index port is restored when the list also uses the data port. */
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF8, 4, MCP9X_IO_IN, 0xCFC, 4) == 1);
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF8, 4, MCP9X_IO_OUT, 0xCFF, 1) == 1);
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF8, 4, MCP9X_IO_IN, 0xD00, 1) == 0);
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF8, 4, MCP9X_IO_IN, 0xCF8, 4) == 0);
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF8, 1, MCP9X_IO_IN, 0xCFC, 4) == 0);
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF9, 1, MCP9X_IO_IN, 0xCFC, 4) == 0);
    CHECK(pairs_of(MCP9X_IO_IN, 0xCF8, 4, MCP9X_IO_IN, 0xCFC, 4) == 0);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3C4, 1, MCP9X_IO_IN, 0x3C5, 1) == 2);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3CE, 2, MCP9X_IO_IN, 0x80, 1) == 4);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3B4, 1, MCP9X_IO_OUT, 0x3B5, 1) == 8);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3D4, 1, MCP9X_IO_IN, 0x3D4, 2) == 16);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x70, 1, MCP9X_IO_IN, 0x71, 1) == 0);
    /* A step that starts below the index port writes it too. */
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3C3, 2, MCP9X_IO_IN, 0x3C5, 1) == 2);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3CC, 4, MCP9X_IO_IN, 0x3CF, 1) == 4);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3D3, 2, MCP9X_IO_IN, 0x3D5, 1) == 16);
    CHECK(pairs_of(MCP9X_IO_OUT, 0x3C2, 2, MCP9X_IO_IN, 0x3C5, 1) == 0);
    CHECK(pairs_of(MCP9X_IO_OUT, 0xCF6, 4, MCP9X_IO_IN, 0xCFC, 4) == 0);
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
    test_comvalues(dir);
    test_comwire();
    test_instwait();
    test_vxdsum();
    test_ioctl();
    test_ioctl_mem();
    test_ioctl_disk();
    test_geom();
    test_drive_answers();
    test_ioseq();
    printf("%d checks, %d failed\n", s_checks, s_failed);
    return s_failed ? 1 : 0;
}
