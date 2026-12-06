"""Tests for the client mixin/client behavior."""

from ._fixtures import (
    DegiroClient,
    make_session,
)

class TestSetSession:
    async def test_activates_session_and_device_credentials(self):
        client = DegiroClient()
        session = make_session()
        session.user_tokens = [{"token": "test-token"}]
        try:
            client.set_session(session)
            assert client.session is session
            assert client.device_id == session.device_id
            assert client._user_tokens == session.user_tokens
            client._user_tokens = [{"token": "stale-token"}]
            session.user_tokens = []
            client.set_session(session)
            assert client._user_tokens is None
        finally:
            await client.close()
