"""Tests for the request mixin/client behavior."""

from .._fixtures import (
    DegiroError,
    SessionExpiredError,
    json_response,
    pytest,
)

class TestAuthPlumbing:
    async def test_get_requires_session(self, mock_degiro):
        client = mock_degiro(lambda r: json_response({})).client()
        client.session = None
        with pytest.raises(DegiroError, match="Not logged in"):
            await client.get("v5/account/info/1")

    async def test_401_raises_session_expired(self, mock_degiro):
        client = mock_degiro(lambda r: json_response({}, 401)).client()
        with pytest.raises(SessionExpiredError):
            await client.get("v5/account/info/1", service="tradingUrl")
