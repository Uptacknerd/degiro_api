"""Tests for the request mixin/client behavior."""

import httpx

from .._fixtures import (
    DegiroError,
    SessionExpiredError,
    json_response,
    pytest,
)


class TestAuthPlumbing:
    async def test_get_requires_session(self, mock_degiro):
        client = mock_degiro(lambda _r: json_response({})).client()
        client.session = None
        with pytest.raises(DegiroError, match="Not logged in"):
            await client.get("v5/account/info/1")

    async def test_401_raises_session_expired(self, mock_degiro):
        client = mock_degiro(lambda _r: json_response({}, 401)).client()
        with pytest.raises(SessionExpiredError):
            await client.get("v5/account/info/1", service="tradingUrl")


class TestTransientNetworkRetry:
    """Transient network failures must be retried before giving up.

    Degiro's trading endpoints can be slow or drop connections; a single
    blip used to fail the whole sync with a network error.
    """

    async def test_timeout_is_retried_then_succeeds(self, mock_degiro):
        attempts = {"count": 0}

        def handler(request):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise httpx.ReadTimeout("", request=request)
            return json_response({"ok": True})

        client = mock_degiro(handler).client()
        client._retry_delays = (0.0, 0.0)
        data = await client.get("v5/account/info/1", service="tradingUrl")
        assert data == {"ok": True}
        assert attempts["count"] == 2

    async def test_retries_are_exhausted_then_error_raised(self, mock_degiro):
        attempts = {"count": 0}

        def handler(request):
            attempts["count"] += 1
            raise httpx.ConnectError("", request=request)

        client = mock_degiro(handler).client()
        client._retry_delays = (0.0, 0.0)
        with pytest.raises(httpx.ConnectError):
            await client.get("v5/account/info/1", service="tradingUrl")
        # One initial attempt plus the configured retries.
        assert attempts["count"] == 3

    async def test_http_errors_are_not_retried(self, mock_degiro):
        attempts = {"count": 0}

        def handler(request):
            attempts["count"] += 1
            return json_response({"message": "nope"}, 500)

        client = mock_degiro(handler).client()
        client._retry_delays = (0.0, 0.0)
        with pytest.raises(DegiroError):
            await client.get("v5/account/info/1", service="tradingUrl")
        assert attempts["count"] == 1

    async def test_session_expired_is_not_retried(self, mock_degiro):
        attempts = {"count": 0}

        def handler(request):
            attempts["count"] += 1
            return json_response({}, 401)

        client = mock_degiro(handler).client()
        client._retry_delays = (0.0, 0.0)
        with pytest.raises(SessionExpiredError):
            await client.get("v5/account/info/1", service="tradingUrl")
        assert attempts["count"] == 1


class TestSecretRedactionInLogs:
    """Session tokens must never appear in log output.

    The project security policy requires credentials and session tokens to
    stay out of logs; the request mixin logs URLs and query params at DEBUG
    level, so ``sessionId`` (query auth) and ``;jsessionid=`` (path auth)
    must be redacted.
    """

    SESSION_ID = "7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3"

    async def test_session_id_not_logged_with_query_auth(
        self, mock_degiro, caplog
    ):
        import logging

        client = mock_degiro(lambda _r: json_response({})).client()
        with caplog.at_level(logging.DEBUG, logger="degiro_api"):
            await client.get("v5/account/info/1", service="tradingUrl")
        assert self.SESSION_ID not in caplog.text
        assert "'sessionId': '***'" in caplog.text

    async def test_session_id_not_logged_with_path_auth(
        self, mock_degiro, caplog
    ):
        import logging

        client = mock_degiro(lambda _r: json_response({})).client()
        with caplog.at_level(logging.DEBUG, logger="degiro_api"):
            await client.get(
                "v5/account/info/1", service="tradingUrl", auth_style="path"
            )
        assert self.SESSION_ID not in caplog.text
        assert "jsessionid=***" in caplog.text

    async def test_non_secret_params_still_logged(self, mock_degiro, caplog):
        import logging

        client = mock_degiro(lambda _r: json_response({})).client()
        with caplog.at_level(logging.DEBUG, logger="degiro_api"):
            await client.get(
                "v5/account/info/1",
                service="tradingUrl",
                params={"offset": 0},
            )
        assert "offset" in caplog.text
