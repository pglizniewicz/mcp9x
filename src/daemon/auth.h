/*
 * auth.h - the two proofs of SYS_AUTH (docs/PROTOCOL.md).
 */
#ifndef MCP9X_AUTH_H
#define MCP9X_AUTH_H

#include "types.h"

/* HMAC-SHA-256(secret, "MCP9X-C1" || client_nonce || server_nonce) */
void auth_client_proof(const u8 *secret, u32 secret_len,
                       const u8 client_nonce[MCP9X_NONCE_SIZE],
                       const u8 server_nonce[MCP9X_NONCE_SIZE],
                       u8 out[MCP9X_MAC_SIZE]);

/* HMAC-SHA-256(secret, "MCP9X-S1" || server_nonce || client_nonce) */
void auth_server_proof(const u8 *secret, u32 secret_len,
                       const u8 client_nonce[MCP9X_NONCE_SIZE],
                       const u8 server_nonce[MCP9X_NONCE_SIZE],
                       u8 out[MCP9X_MAC_SIZE]);

#endif
