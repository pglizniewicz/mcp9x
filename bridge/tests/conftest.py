"""Fixtures shared by the tests of the bridge."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from fakeguest import FakeGuest
from mcp9x_bridge.client import GuestClient
from support import ClientFactory


@pytest.fixture
async def guest() -> AsyncIterator[FakeGuest]:
    """A fake daemon that listens on a port of 127.0.0.1 chosen by the system."""
    async with FakeGuest() as fake:
        yield fake


@pytest.fixture
async def make_client(guest: FakeGuest) -> AsyncIterator[ClientFactory]:
    """Builds clients of the fake daemon and closes them after the test."""
    clients: list[GuestClient] = []

    def factory(**overrides: object) -> GuestClient:
        options: dict[str, object] = {
            "secret": guest.secret,
            "connect_timeout": 2.0,
            "backoff_initial": 0.05,
            "backoff_max": 0.2,
        }
        options.update(overrides)
        client = GuestClient("127.0.0.1", guest.port, **options)  # type: ignore[arg-type]
        clients.append(client)
        return client

    yield factory
    for client in clients:
        await client.close()


@pytest.fixture
def client(make_client: ClientFactory) -> GuestClient:
    """A client of the fake daemon with the right secret; not connected yet."""
    return make_client()
