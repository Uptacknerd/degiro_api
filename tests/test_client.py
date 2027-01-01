"""Tests for the client mixin/client behavior."""

from dataclasses import FrozenInstanceError

import pytest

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


class TestCapabilities:
    """Test the connectors_contract capabilities descriptor."""

    def test_broker_identifier(self):
        client = DegiroClient()
        assert client.broker == "degiro"

    def test_capabilities_descriptor(self):
        from connectors_contract import Capabilities, TwoFactorMethod

        client = DegiroClient()
        caps = client.capabilities
        assert isinstance(caps, Capabilities)
        assert caps.two_factor is True
        assert TwoFactorMethod.TOTP in caps.two_factor_methods
        assert TwoFactorMethod.SMS in caps.two_factor_methods
        assert TwoFactorMethod.IN_APP in caps.two_factor_methods
        assert TwoFactorMethod.DEVICE_PASSCODE in caps.two_factor_methods
        # Degiro leaves session persistence to the application.
        assert caps.session_persistence is False
        assert caps.multiple_accounts is False
        assert caps.positions is True
        assert caps.transactions is True
        assert caps.cash is True
        assert caps.portfolio_value_history is True

    def test_capabilities_frozen(self):
        client = DegiroClient()
        caps = client.capabilities
        with pytest.raises(FrozenInstanceError):
            caps.cash = False  # type: ignore[misc]
