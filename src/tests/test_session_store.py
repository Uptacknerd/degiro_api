"""Tests for OS-keyring session persistence.

A fake in-memory :class:`KeyringBackend` is installed via
``keyring.set_keyring`` so the tests never touch the real OS keyring. The
previous keyring is restored after each test.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import keyring
import pytest
from keyring.backend import KeyringBackend

from degiro_api.client import DegiroClient
from degiro_api.models import Session
from degiro_api.session_store import (
    SERVICE_NAME,
    delete_session,
    load_session,
    save_session,
)
from conftest import json_response, make_session


class FakeKeyring(KeyringBackend):
    """In-memory keyring. ``fail_*`` flags make the matching op raise."""

    priority = 100

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}
        self.fail_get = False
        self.fail_set = False
        self.fail_delete = False

    def get_password(self, service: str, username: str) -> str | None:
        if self.fail_get:
            raise keyring.errors.KeyringError("simulated keyring failure")
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        if self.fail_set:
            raise keyring.errors.PasswordSetError("simulated keyring failure")
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if self.fail_delete:
            raise keyring.errors.PasswordDeleteError("simulated keyring failure")
        self.store.pop((service, username), None)

    def get_credential(self, service: str, username: str) -> None:
        return None

    def set_credential(self, service: str, username: str, credential: Any) -> None:
        pass


@pytest.fixture
def fake_keyring() -> FakeKeyring:
    fake = FakeKeyring()
    previous = keyring.get_keyring()
    keyring.set_keyring(fake)
    try:
        yield fake
    finally:
        keyring.set_keyring(previous)


def _session(**overrides: Any) -> Session:
    base = make_session()
    return Session(
        int_account=overrides.get("int_account", base.int_account),
        session_id=overrides.get("session_id", base.session_id),
        username=overrides.get("username", base.username),
        device_id=overrides.get("device_id", base.device_id),
        user_tokens=overrides.get("user_tokens", base.user_tokens),
    )


class TestSessionStore:
    def test_save_stores_json_payload(self, fake_keyring: FakeKeyring) -> None:
        session = _session(user_tokens=[{"token": "abc"}])
        save_session(session)
        raw = fake_keyring.store[(SERVICE_NAME, session.username)]
        data = json.loads(raw)
        assert data["int_account"] == session.int_account
        assert data["session_id"] == session.session_id
        assert data["username"] == session.username
        assert data["device_id"] == session.device_id
        assert data["user_tokens"] == [{"token": "abc"}]
        # The bulky raw login payload is not persisted.
        assert "raw" not in data

    def test_load_roundtrip(self, fake_keyring: FakeKeyring) -> None:
        session = _session(user_tokens=[{"token": "abc"}])
        save_session(session)
        loaded = load_session(session.username)
        assert loaded is not None
        assert loaded.int_account == session.int_account
        assert loaded.session_id == session.session_id
        assert loaded.username == session.username
        assert loaded.device_id == session.device_id
        assert loaded.user_tokens == [{"token": "abc"}]

    def test_load_missing_returns_none(self, fake_keyring: FakeKeyring) -> None:
        assert load_session("nobody") is None

    def test_load_invalid_payload_returns_none(self, fake_keyring: FakeKeyring) -> None:
        fake_keyring.store[(SERVICE_NAME, "tester")] = "{not json"
        assert load_session("tester") is None

    def test_load_missing_fields_returns_none(self, fake_keyring: FakeKeyring) -> None:
        fake_keyring.store[(SERVICE_NAME, "tester")] = json.dumps({"int_account": "1"})
        assert load_session("tester") is None

    def test_delete_removes_entry(self, fake_keyring: FakeKeyring) -> None:
        save_session(_session())
        delete_session("tester")
        assert load_session("tester") is None

    def test_save_keyring_failure_does_not_raise(self, fake_keyring: FakeKeyring) -> None:
        fake_keyring.fail_set = True
        save_session(_session())  # must not raise

    def test_load_keyring_failure_returns_none(self, fake_keyring: FakeKeyring) -> None:
        fake_keyring.fail_get = True
        assert load_session("tester") is None

    def test_delete_keyring_failure_does_not_raise(self, fake_keyring: FakeKeyring) -> None:
        fake_keyring.fail_delete = True
        delete_session("tester")  # must not raise


class TestLoginSavesSession:
    async def test_login_persists_session(self, fake_keyring: FakeKeyring) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/login/":
                return json_response({})
            if request.url.path == "/login/secure/login":
                return json_response(
                    {
                        "statusText": "success",
                        "intAccount": "11061182",
                        "sessionId": "7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3",
                        "userTokens": [{"token": "abc"}],
                    }
                )
            return json_response({"error": "unexpected"}, status_code=404)

        client = DegiroClient()
        client._client = httpx.AsyncClient(
            base_url=client.base_url,
            transport=httpx.MockTransport(handler),
        )
        try:
            await client.login("tester", "secret")
        finally:
            await client.close()

        loaded = load_session("tester")
        assert loaded is not None
        assert loaded.int_account == "11061182"
        assert loaded.session_id == "7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3"
        assert loaded.user_tokens == [{"token": "abc"}]

    async def test_login_keyring_failure_still_succeeds(
        self, fake_keyring: FakeKeyring
    ) -> None:
        fake_keyring.fail_set = True

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/login/":
                return json_response({})
            if request.url.path == "/login/secure/login":
                return json_response(
                    {
                        "statusText": "success",
                        "intAccount": "11061182",
                        "sessionId": "7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3",
                    }
                )
            return json_response({"error": "unexpected"}, status_code=404)

        client = DegiroClient()
        client._client = httpx.AsyncClient(
            base_url=client.base_url,
            transport=httpx.MockTransport(handler),
        )
        try:
            result = await client.login("tester", "secret")
        finally:
            await client.close()

        assert result.session is not None
        assert result.session.int_account == "11061182"


class TestLogoutClearsSession:
    async def test_logout_removes_stored_session(self, fake_keyring: FakeKeyring) -> None:
        save_session(_session())
        assert load_session("tester") is not None

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="")

        client = DegiroClient()
        client.session = make_session()
        client._client = httpx.AsyncClient(
            base_url=client.base_url,
            transport=httpx.MockTransport(handler),
        )
        try:
            await client.logout()
        finally:
            await client.close()

        assert load_session("tester") is None

    async def test_logout_sends_get_to_trading_service(
        self, fake_keyring: FakeKeyring
    ) -> None:
        """The logout request must mimic the web app: a GET to the trading
        service's ``logout`` endpoint carrying the session id both as a
        ``;jsessionid=`` path segment and as query parameters."""
        session = make_session()
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, text="")

        client = DegiroClient()
        client.session = session
        client._client = httpx.AsyncClient(
            base_url=client.base_url,
            transport=httpx.MockTransport(handler),
        )
        try:
            await client.logout()
        finally:
            await client.close()

        assert len(requests) == 1
        request = requests[0]
        assert request.method == "GET"
        # Trading service, not the login base URL.
        assert request.url.host == "trader.degiro.nl"
        assert request.url.path == (
            f"/trading/secure/logout;jsessionid={session.session_id}"
        )
        # Both auth forms are present, exactly as the web app sends them.
        assert request.url.params["intAccount"] == session.int_account
        assert request.url.params["sessionId"] == session.session_id


class TestRestoreSession:
    async def test_restore_sets_active_session(self, fake_keyring: FakeKeyring) -> None:
        save_session(_session(user_tokens=[{"token": "abc"}]))
        client = DegiroClient()
        try:
            restored = client.restore_session("tester")
        finally:
            await client.close()

        assert restored is not None
        assert client.session is not None
        assert client.session.int_account == restored.int_account
        assert client.session.session_id == restored.session_id
        assert client.device_id == restored.device_id
        assert client._user_tokens == [{"token": "abc"}]

    async def test_restore_missing_returns_none(self, fake_keyring: FakeKeyring) -> None:
        client = DegiroClient()
        try:
            assert client.restore_session("nobody") is None
            assert client.session is None
        finally:
            await client.close()
