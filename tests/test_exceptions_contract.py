"""Tests that degiro_api exceptions are rooted on the shared connectors_contract bases.

The degiro hierarchy keeps all existing names, attributes, and constructor
behavior, but each class must also inherit from its connectors_contract
counterpart (multiple inheritance), so callers can catch connector errors
polymorphically.
"""

from __future__ import annotations

import pytest

import connectors_contract
from connectors_contract import exceptions as contract
from degiro_api.exceptions import (
    AccountBlockedError,
    BadCredentialsError,
    CaptchaRequiredError,
    DegiroError,
    InAppTotpDeclinedError,
    InAppTotpInvalidError,
    InAppTotpRequiredError,
    LoginError,
    SessionExpiredError,
    SmsRequiredError,
    TotpRequiredError,
    TwoFactorRequiredError,
)


class TestContractRooting:
    def test_degiro_error_subclasses_connector_error(self):
        assert issubclass(DegiroError, contract.ConnectorError)

    def test_login_error_subclasses_authentication_error(self):
        assert issubclass(LoginError, DegiroError)
        assert issubclass(LoginError, contract.AuthenticationError)

    def test_bad_credentials_error_subclasses_contract_bad_credentials(self):
        assert issubclass(BadCredentialsError, contract.BadCredentialsError)

    def test_captcha_required_error_subclasses_contract_captcha(self):
        assert issubclass(CaptchaRequiredError, contract.CaptchaRequiredError)

    def test_account_blocked_error_subclasses_contract_account_blocked(self):
        assert issubclass(AccountBlockedError, contract.AccountBlockedError)

    def test_session_expired_error_subclasses_contract_session_expired(self):
        assert issubclass(SessionExpiredError, contract.SessionExpiredError)

    @pytest.mark.parametrize(
        "cls",
        [TotpRequiredError, SmsRequiredError, InAppTotpRequiredError],
    )
    def test_two_factor_errors_subclass_contract_two_factor(self, cls):
        assert issubclass(cls, TwoFactorRequiredError)
        assert issubclass(cls, contract.TwoFactorRequiredError)

    @pytest.mark.parametrize(
        "cls",
        [InAppTotpDeclinedError, InAppTotpInvalidError],
    )
    def test_in_app_terminal_errors_have_no_contract_two_factor_base(self, cls):
        # No contract counterpart: they stay plain LoginError subclasses.
        assert issubclass(cls, LoginError)
        assert not issubclass(cls, contract.TwoFactorRequiredError)


class TestPolymorphicCatching:
    def test_connector_error_catches_degiro_error(self):
        with pytest.raises(contract.ConnectorError):
            raise DegiroError("boom")

    def test_authentication_error_catches_bad_credentials(self):
        with pytest.raises(contract.AuthenticationError):
            raise BadCredentialsError("nope")

    def test_contract_two_factor_catches_totp_required(self):
        with pytest.raises(contract.TwoFactorRequiredError):
            raise TotpRequiredError("totp")

    def test_contract_session_expired_catches_degiro_session_expired(self):
        with pytest.raises(contract.SessionExpiredError):
            raise SessionExpiredError("gone")


class TestAttributesPreserved:
    def test_login_error_attributes(self):
        payload = {"statusText": "badCredentials"}
        err = LoginError(
            "login failed",
            status=401,
            status_text="badCredentials",
            remaining_attempts=2,
            login_failures=3,
            payload=payload,
        )
        assert str(err) == "login failed"
        assert err.status == 401
        assert err.status_text == "badCredentials"
        assert err.remaining_attempts == 2
        assert err.login_failures == 3
        assert err.payload == payload

    def test_login_error_defaults(self):
        err = LoginError("login failed")
        assert err.status is None
        assert err.status_text is None
        assert err.remaining_attempts is None
        assert err.login_failures is None
        assert err.payload == {}

    def test_two_factor_required_error_person_id(self):
        err = TotpRequiredError("totp needed", person_id=42)
        assert err.person_id == 42
        # Still a LoginError with the usual attributes.
        assert isinstance(err, LoginError)
        assert err.status is None

    def test_two_factor_required_error_person_id_defaults_to_none(self):
        err = SmsRequiredError("sms needed")
        assert err.person_id is None

    def test_bad_credentials_error_keeps_remaining_attempts(self):
        err = BadCredentialsError(
            "bad credentials", remaining_attempts=1, status=401
        )
        assert err.remaining_attempts == 1
        assert err.status == 401
        assert isinstance(err, DegiroError)

    def test_contract_bad_credentials_remaining_attempts_attribute(self):
        # The contract base exposes remaining_attempts; the degiro subclass
        # must keep it readable through the degiro constructor too.
        err = BadCredentialsError("bad credentials", remaining_attempts=5)
        assert err.remaining_attempts == 5
        assert isinstance(err, contract.BadCredentialsError)


class TestPublicExports:
    def test_contract_module_exposes_expected_bases(self):
        # Sanity check on the contract API the tests above rely on.
        assert issubclass(contract.AuthenticationError, contract.ConnectorError)
        assert issubclass(contract.BadCredentialsError, contract.AuthenticationError)
        assert issubclass(contract.TwoFactorRequiredError, contract.AuthenticationError)
        assert issubclass(contract.CaptchaRequiredError, contract.AuthenticationError)
        assert issubclass(contract.AccountBlockedError, contract.AuthenticationError)
        assert issubclass(contract.SessionExpiredError, contract.AuthenticationError)
        assert connectors_contract.exceptions is contract