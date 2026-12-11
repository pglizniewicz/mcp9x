"""SYS_AUTH proofs against tests/vectors/auth.txt."""

from __future__ import annotations

import hashlib
import hmac

import pytest
from mcp9x_bridge import auth
from mcp9x_bridge.proto import MAC_SIZE, NONCE_SIZE
from support import vector_lines

AUTH_VECTORS = [
    tuple(bytes.fromhex(field) for field in line) for line in vector_lines("auth.txt")
]


def test_vector_file_has_vectors() -> None:
    assert len(AUTH_VECTORS) >= 4
    assert all(len(vector) == 5 for vector in AUTH_VECTORS)


@pytest.mark.parametrize(
    "vector", AUTH_VECTORS, ids=lambda vector: vector[0].hex()[:16]
)
def test_client_proof_matches_vector(vector: tuple[bytes, ...]) -> None:
    secret, client_nonce, server_nonce, client_proof, _server_proof = vector
    assert auth.client_proof(secret, client_nonce, server_nonce) == client_proof


@pytest.mark.parametrize(
    "vector", AUTH_VECTORS, ids=lambda vector: vector[0].hex()[:16]
)
def test_server_proof_matches_vector(vector: tuple[bytes, ...]) -> None:
    secret, client_nonce, server_nonce, _client_proof, server_proof = vector
    assert auth.server_proof(secret, client_nonce, server_nonce) == server_proof


def test_the_two_proofs_differ() -> None:
    nonce = bytes(NONCE_SIZE)
    assert auth.client_proof(b"s", nonce, nonce) != auth.server_proof(
        b"s", nonce, nonce
    )


def test_proof_depends_on_secret_and_nonces() -> None:
    a, b = bytes(NONCE_SIZE), bytes([1]) * NONCE_SIZE
    base = auth.client_proof(b"secret", a, b)
    assert len(base) == MAC_SIZE
    assert auth.client_proof(b"secreT", a, b) != base
    assert auth.client_proof(b"secret", b, a) != base


def test_proof_rejects_a_nonce_of_wrong_size() -> None:
    with pytest.raises(ValueError, match="16 bytes"):
        auth.client_proof(b"s", b"short", bytes(NONCE_SIZE))
    with pytest.raises(ValueError, match="16 bytes"):
        auth.server_proof(b"s", bytes(NONCE_SIZE), bytes(NONCE_SIZE + 1))


def test_proofs_equal() -> None:
    proof = auth.client_proof(b"s", bytes(NONCE_SIZE), bytes(NONCE_SIZE))
    assert auth.proofs_equal(proof, bytes(proof))
    assert not auth.proofs_equal(proof, proof[:-1])
    assert not auth.proofs_equal(proof, proof + b"\x00")
    assert not auth.proofs_equal(proof, bytes(MAC_SIZE))
    assert not auth.proofs_equal(proof, b"")


def test_new_nonce_is_random_and_has_the_nonce_size() -> None:
    first, second = auth.new_nonce(), auth.new_nonce()
    assert len(first) == len(second) == NONCE_SIZE
    assert first != second


def test_sha256_vector_file_agrees_with_hashlib() -> None:
    """The daemon tests its own SHA-256 with this file; check the file itself."""
    checked = 0
    for line in vector_lines("sha256.txt"):
        if line[0] == "hmac":
            key, message, digest = (bytes.fromhex(field) for field in line[1:])
            assert hmac.new(key, message, hashlib.sha256).digest() == digest
        else:
            message = b"" if line[0] == "-" else bytes.fromhex(line[0])
            assert hashlib.sha256(message).hexdigest() == line[1]
        checked += 1
    assert checked >= 8
