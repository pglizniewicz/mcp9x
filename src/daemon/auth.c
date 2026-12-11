/*
 * auth.c - the two proofs of SYS_AUTH. Plain C89, no library calls.
 */
#include "auth.h"
#include "sha256.h"

static void proof(const char *label, const u8 *secret, u32 secret_len,
                  const u8 *first, const u8 *second, u8 out[MCP9X_MAC_SIZE])
{
    u8 msg[8 + 2 * MCP9X_NONCE_SIZE];
    int i;

    for (i = 0; i < 8; i++) {
        msg[i] = (u8)label[i];
    }
    for (i = 0; i < MCP9X_NONCE_SIZE; i++) {
        msg[8 + i] = first[i];
        msg[8 + MCP9X_NONCE_SIZE + i] = second[i];
    }
    hmac_sha256(secret, secret_len, msg, sizeof(msg), out);
}

void auth_client_proof(const u8 *secret, u32 secret_len,
                       const u8 client_nonce[MCP9X_NONCE_SIZE],
                       const u8 server_nonce[MCP9X_NONCE_SIZE],
                       u8 out[MCP9X_MAC_SIZE])
{
    proof("MCP9X-C1", secret, secret_len, client_nonce, server_nonce, out);
}

void auth_server_proof(const u8 *secret, u32 secret_len,
                       const u8 client_nonce[MCP9X_NONCE_SIZE],
                       const u8 server_nonce[MCP9X_NONCE_SIZE],
                       u8 out[MCP9X_MAC_SIZE])
{
    proof("MCP9X-S1", secret, secret_len, server_nonce, client_nonce, out);
}
