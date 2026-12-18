/*
 * nonce.c - nonces of SYS_HELLO. Runs on the net thread, and once before
 * the net loop starts, while no other thread exists (com_init()).
 *
 * Windows 95 has no random number source. A nonce is a SHA-256 digest of
 * a seed that sysinfo_gather() made at startup (it includes the secret),
 * a counter, the tick count and the client nonce. The seed changes after
 * every nonce.
 */
#include "mcp9x.h"
#include "sha256.h"

static LONG s_nonce_counter;

void nonce_make(u8 out[MCP9X_NONCE_SIZE], const u8 *mix, u32 mix_len)
{
    Sha256 sha;
    u8 digest[SHA256_SIZE];
    DWORD tick = GetTickCount();
    LONG counter = ++s_nonce_counter;

    sha256_init(&sha);
    sha256_update(&sha, g_sys.seed, sizeof(g_sys.seed));
    sha256_update(&sha, g_cfg.secret, g_cfg.secret_len);
    sha256_update(&sha, &counter, sizeof(counter));
    sha256_update(&sha, &tick, sizeof(tick));
    sha256_update(&sha, mix, mix_len);
    sha256_final(&sha, digest);
    mem_copy(out, digest, MCP9X_NONCE_SIZE);

    /* The next nonce starts from a state that this one does not reveal. */
    sha256_init(&sha);
    sha256_update(&sha, g_sys.seed, sizeof(g_sys.seed));
    sha256_update(&sha, digest, sizeof(digest));
    sha256_final(&sha, g_sys.seed);
}
