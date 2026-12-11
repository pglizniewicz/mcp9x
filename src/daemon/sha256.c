/*
 * sha256.c - SHA-256 and HMAC-SHA-256. Plain C89, no library calls.
 */
#include "sha256.h"

static const u32 K[64] = {
    0x428a2f98UL, 0x71374491UL, 0xb5c0fbcfUL, 0xe9b5dba5UL, 0x3956c25bUL, 0x59f111f1UL,
    0x923f82a4UL, 0xab1c5ed5UL, 0xd807aa98UL, 0x12835b01UL, 0x243185beUL, 0x550c7dc3UL,
    0x72be5d74UL, 0x80deb1feUL, 0x9bdc06a7UL, 0xc19bf174UL, 0xe49b69c1UL, 0xefbe4786UL,
    0x0fc19dc6UL, 0x240ca1ccUL, 0x2de92c6fUL, 0x4a7484aaUL, 0x5cb0a9dcUL, 0x76f988daUL,
    0x983e5152UL, 0xa831c66dUL, 0xb00327c8UL, 0xbf597fc7UL, 0xc6e00bf3UL, 0xd5a79147UL,
    0x06ca6351UL, 0x14292967UL, 0x27b70a85UL, 0x2e1b2138UL, 0x4d2c6dfcUL, 0x53380d13UL,
    0x650a7354UL, 0x766a0abbUL, 0x81c2c92eUL, 0x92722c85UL, 0xa2bfe8a1UL, 0xa81a664bUL,
    0xc24b8b70UL, 0xc76c51a3UL, 0xd192e819UL, 0xd6990624UL, 0xf40e3585UL, 0x106aa070UL,
    0x19a4c116UL, 0x1e376c08UL, 0x2748774cUL, 0x34b0bcb5UL, 0x391c0cb3UL, 0x4ed8aa4aUL,
    0x5b9cca4fUL, 0x682e6ff3UL, 0x748f82eeUL, 0x78a5636fUL, 0x84c87814UL, 0x8cc70208UL,
    0x90befffaUL, 0xa4506cebUL, 0xbef9a3f7UL, 0xc67178f2UL
};

#define ROR(x, n) ((((x) & 0xFFFFFFFFUL) >> (n)) | (((x) << (32 - (n))) & 0xFFFFFFFFUL))

static void transform(Sha256 *c, const u8 *p)
{
    u32 w[64];
    u32 a, b, d, e, f, g, h, cc, t1, t2;
    int i;

    for (i = 0; i < 16; i++) {
        w[i] = ((u32)p[i * 4] << 24) | ((u32)p[i * 4 + 1] << 16) |
               ((u32)p[i * 4 + 2] << 8) | (u32)p[i * 4 + 3];
    }
    for (i = 16; i < 64; i++) {
        u32 s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3);
        u32 s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10);

        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) & 0xFFFFFFFFUL;
    }
    a = c->h[0];
    b = c->h[1];
    cc = c->h[2];
    d = c->h[3];
    e = c->h[4];
    f = c->h[5];
    g = c->h[6];
    h = c->h[7];
    for (i = 0; i < 64; i++) {
        t1 = h + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
        t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & cc) ^ (b & cc));
        h = g;
        g = f;
        f = e;
        e = (d + t1) & 0xFFFFFFFFUL;
        d = cc;
        cc = b;
        b = a;
        a = (t1 + t2) & 0xFFFFFFFFUL;
    }
    c->h[0] = (c->h[0] + a) & 0xFFFFFFFFUL;
    c->h[1] = (c->h[1] + b) & 0xFFFFFFFFUL;
    c->h[2] = (c->h[2] + cc) & 0xFFFFFFFFUL;
    c->h[3] = (c->h[3] + d) & 0xFFFFFFFFUL;
    c->h[4] = (c->h[4] + e) & 0xFFFFFFFFUL;
    c->h[5] = (c->h[5] + f) & 0xFFFFFFFFUL;
    c->h[6] = (c->h[6] + g) & 0xFFFFFFFFUL;
    c->h[7] = (c->h[7] + h) & 0xFFFFFFFFUL;
}

void sha256_init(Sha256 *c)
{
    c->h[0] = 0x6a09e667UL;
    c->h[1] = 0xbb67ae85UL;
    c->h[2] = 0x3c6ef372UL;
    c->h[3] = 0xa54ff53aUL;
    c->h[4] = 0x510e527fUL;
    c->h[5] = 0x9b05688cUL;
    c->h[6] = 0x1f83d9abUL;
    c->h[7] = 0x5be0cd19UL;
    c->bits_lo = 0;
    c->bits_hi = 0;
    c->used = 0;
}

void sha256_update(Sha256 *c, const void *data, u32 len)
{
    const u8 *p = (const u8 *)data;
    u32 bits = (len << 3) & 0xFFFFFFFFUL;

    c->bits_lo = (c->bits_lo + bits) & 0xFFFFFFFFUL;
    if (c->bits_lo < bits) {
        c->bits_hi++;
    }
    c->bits_hi += len >> 29;
    while (len) {
        u32 room = SHA256_BLOCK - c->used;
        u32 n = len < room ? len : room;
        u32 i;

        for (i = 0; i < n; i++) {
            c->buf[c->used + i] = p[i];
        }
        c->used += n;
        p += n;
        len -= n;
        if (c->used == SHA256_BLOCK) {
            transform(c, c->buf);
            c->used = 0;
        }
    }
}

void sha256_final(Sha256 *c, u8 out[SHA256_SIZE])
{
    u32 lo = c->bits_lo, hi = c->bits_hi;
    u8 pad = 0x80;
    u8 zero = 0;
    u8 len[8];
    int i;

    sha256_update(c, &pad, 1);
    while (c->used != 56) {
        sha256_update(c, &zero, 1);
    }
    for (i = 0; i < 4; i++) {
        len[i] = (u8)(hi >> (24 - i * 8));
        len[4 + i] = (u8)(lo >> (24 - i * 8));
    }
    sha256_update(c, len, 8);
    for (i = 0; i < 8; i++) {
        out[i * 4] = (u8)(c->h[i] >> 24);
        out[i * 4 + 1] = (u8)(c->h[i] >> 16);
        out[i * 4 + 2] = (u8)(c->h[i] >> 8);
        out[i * 4 + 3] = (u8)c->h[i];
    }
}

void hmac_sha256(const u8 *key, u32 key_len, const u8 *msg, u32 msg_len,
                 u8 out[SHA256_SIZE])
{
    Sha256 c;
    u8 block[SHA256_BLOCK];
    u8 inner[SHA256_SIZE];
    u32 i;

    for (i = 0; i < SHA256_BLOCK; i++) {
        block[i] = 0;
    }
    if (key_len > SHA256_BLOCK) {
        sha256_init(&c);
        sha256_update(&c, key, key_len);
        sha256_final(&c, block);
    } else {
        for (i = 0; i < key_len; i++) {
            block[i] = key[i];
        }
    }
    for (i = 0; i < SHA256_BLOCK; i++) {
        block[i] ^= 0x36;
    }
    sha256_init(&c);
    sha256_update(&c, block, SHA256_BLOCK);
    sha256_update(&c, msg, msg_len);
    sha256_final(&c, inner);

    for (i = 0; i < SHA256_BLOCK; i++) {
        block[i] ^= 0x36 ^ 0x5c;
    }
    sha256_init(&c);
    sha256_update(&c, block, SHA256_BLOCK);
    sha256_update(&c, inner, SHA256_SIZE);
    sha256_final(&c, out);
}

int bytes_equal(const u8 *a, const u8 *b, u32 n)
{
    u8 diff = 0;
    u32 i;

    for (i = 0; i < n; i++) {
        diff |= (u8)(a[i] ^ b[i]);
    }
    return diff == 0;
}
