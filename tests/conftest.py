"""Shared fixtures: a DegiroClient wired to an in-memory httpx mock transport.

No network access and no real login are needed — the transport handler
routes by URL path and records every request so tests can assert on the
URL, query params and auth style.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from degiro_api.client import DegiroClient
from degiro_api.models import Session


def make_session() -> Session:
    return Session(
        int_account="11061182",
        session_id="7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3",
        username="tester",
        device_id="device-uuid",
    )


class MockDegiro:
    """Builds a DegiroClient backed by a MockTransport.

    ``handler`` maps a request to an ``httpx.Response``. Every request is
    appended to :attr:`requests`.
    """

    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]):
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def _route(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)

    def client(self) -> DegiroClient:
        client = DegiroClient()
        client.session = make_session()
        # Swap the real transport for the mock. The real client never made a
        # request, so it holds no open connections.
        client._client = httpx.AsyncClient(
            base_url=client.base_url,
            transport=httpx.MockTransport(self._route),
        )
        return client


def json_response(payload: Any, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, json=payload)


@pytest.fixture
def mock_degiro() -> type[MockDegiro]:
    return MockDegiro
