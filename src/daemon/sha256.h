/*
 * sha256.h - SHA-256 and HMAC-SHA-256 (FIPS 180-4, RFC 2104).
 * Retail Windows 95 has no CryptoAPI, so SYS_AUTH brings its own hash.
 */
#ifndef MCP9X_SHA256_H
#define MCP9X_SHA256_H

#include "types.h"

#define SHA256_SIZE  32
#define SHA256_BLOCK 64

typedef struct {
    u32 h[8];
    u32 bits_lo;
    u32 bits_hi;
    u8  buf[SHA256_BLOCK];
    u32 used;
} Sha256;

void sha256_init(Sha256 *c);
void sha256_update(Sha256 *c, const void *data, u32 len);
void sha256_final(Sha256 *c, u8 out[SHA256_SIZE]);

void hmac_sha256(const u8 *key, u32 key_len, const u8 *msg, u32 msg_len,
                 u8 out[SHA256_SIZE]);

/* Compares n bytes in time that does not depend on where they differ. */
int bytes_equal(const u8 *a, const u8 *b, u32 n);

#endif
