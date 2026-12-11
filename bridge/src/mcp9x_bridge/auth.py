"""The SYS_AUTH proofs (docs/PROTOCOL.md, `SYS_AUTH`).

Each side proves that it holds the shared secret with an HMAC-SHA-256 over
a label and the two nonces of SYS_HELLO. The labels differ, so the proof of
one side cannot be sent back as the proof of the other.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from .proto import MAC_SIZE, NONCE_SIZE

CLIENT_LABEL = b"MCP9X-C1"
SERVER_LABEL = b"MCP9X-S1"


def new_nonce() -> bytes:
    """Returns a random SYS_HELLO nonce."""
    return secrets.token_bytes(NONCE_SIZE)


def _check_nonces(client_nonce: bytes, server_nonce: bytes) -> None:
    if len(client_nonce) != NONCE_SIZE or len(server_nonce) != NONCE_SIZE:
        raise ValueError(f"a nonce has {NONCE_SIZE} bytes")


def client_proof(secret: bytes, client_nonce: bytes, server_nonce: bytes) -> bytes:
    """The proof the client sends in the SYS_AUTH request."""
    _check_nonces(client_nonce, server_nonce)
    message = CLIENT_LABEL + client_nonce + server_nonce
    return hmac.new(secret, message, hashlib.sha256).digest()


def server_proof(secret: bytes, client_nonce: bytes, server_nonce: bytes) -> bytes:
    """The proof the daemon sends in the SYS_AUTH response."""
    _check_nonces(client_nonce, server_nonce)
    message = SERVER_LABEL + server_nonce + client_nonce
    return hmac.new(secret, message, hashlib.sha256).digest()


def proofs_equal(expected: bytes, received: bytes) -> bool:
    """Compares two proofs in constant time; False for a wrong length too."""
    return len(received) == MAC_SIZE and hmac.compare_digest(expected, received)
