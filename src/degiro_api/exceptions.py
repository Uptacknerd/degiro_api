"""Exception hierarchy for degiro_api.

The hierarchy is rooted on the shared ``connectors_contract`` exception
bases via multiple inheritance, so callers can catch connector errors
polymorphically (e.g. ``connectors_contract.AuthenticationError``) while
keeping all degiro-specific names, attributes, and constructor behavior.
"""

from __future__ import annotations

from typing import Any

import connectors_contract.exceptions as contract


class DegiroError(contract.ConnectorError):
    """Base class for all degiro_api errors."""


class LoginError(DegiroError, contract.AuthenticationError):
    """Raised when the login request fails.

    Attributes:
        status: HTTP status code of the response (if any).
        status_text: Degiro's ``statusText`` field (e.g. ``"badCredentials"``).
        remaining_attempts: Attempts left before the account is throttled.
        login_failures: Number of consecutive failed attempts.
        payload: The raw JSON body returned by the server.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        status_text: str | None = None,
        remaining_attempts: int | None = None,
        login_failures: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.status_text = status_text
        self.remaining_attempts = remaining_attempts
        self.login_failures = login_failures
        self.payload = payload or {}


class BadCredentialsError(LoginError, contract.BadCredentialsError):
    """Raised when the username or password is wrong (``statusText == "badCredentials"``)."""


class CaptchaRequiredError(LoginError, contract.CaptchaRequiredError):
    """Raised when Degiro demands a captcha (too many failed attempts)."""


class TwoFactorRequiredError(LoginError):
    """Base class for "a second factor is required" login responses.

    These are not terminal failures: the password step succeeded and the
    server is asking for a second factor. The specific subclass tells the
    caller which 2FA method to use. ``person_id`` is set when the account is
    a joint account and a person must be selected first.
    """

    def __init__(
        self,
        message: str,
        *,
        person_id: int | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.person_id = person_id


class TotpRequiredError(TwoFactorRequiredError, contract.TwoFactorRequiredError):
    """``statusText: totpNeeded`` — an authenticator-app TOTP code is required.

    Complete the login with :meth:`DegiroClient.login_totp`.
    """


class SmsRequiredError(TwoFactorRequiredError, contract.TwoFactorRequiredError):
    """``statusText: smsNeeded`` — an SMS code is required.

    Request the code with :meth:`DegiroClient.request_sms_code`, then complete
    the login with :meth:`DegiroClient.login_sms`.
    """


class InAppTotpRequiredError(TwoFactorRequiredError, contract.TwoFactorRequiredError):
    """``statusText: inAppTOTPNeeded`` — the Degiro-app TOTP is required.

    Start the flow with :meth:`DegiroClient.request_in_app_token`, then
    complete the login with :meth:`DegiroClient.login_in_app`.
    """


class InAppTotpDeclinedError(LoginError):
    """``statusText: inAppTOTPDeclined`` — the user declined the in-app prompt."""


class InAppTotpInvalidError(LoginError):
    """``statusText: inAppTOTPInvalid`` — the in-app token expired.

    Re-run :meth:`DegiroClient.request_in_app_token` to get a fresh token.
    """


class AccountBlockedError(LoginError, contract.AccountBlockedError):
    """Raised when the account is blocked or requires manual action."""


class SessionExpiredError(DegiroError, contract.SessionExpiredError):
    """Raised when an authenticated call returns 401 (session no longer valid)."""
