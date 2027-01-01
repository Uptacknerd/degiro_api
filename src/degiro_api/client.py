"""Async client for the Degiro (trader.degiro.nl) web API.

The client mimics the behaviour of the official web app:

* a single shared :class:`httpx.AsyncClient` with a cookie jar,
* browser-like headers (``User-Agent``, ``Origin``, ``Referer``),
* the ``intAccount`` / ``sessionId`` query parameters on every
  authenticated call,
* sequential, low-rate requests (no parallelism, optional delay between
  calls) so the traffic looks like a regular human browsing the site.
"""

from __future__ import annotations

import uuid
from typing import Any

from typing_extensions import Self

import httpx
from connectors_contract import Capabilities, TwoFactorMethod

from degiro_api.constants import (
    DEFAULT_SERVICE_URLS,
    DEFAULT_USER_AGENT,
    ENDPOINTS,
    LOGIN_URL,
    PORTFOLIO_ENDPOINTS,
    TRADING_URL,
)
from degiro_api.mixins import (
    AccountMixin,
    AuthenticationMixin,
    CashMixin,
    OrdersMixin,
    PortfolioMixin,
    RequestMixin,
    TransactionsMixin,
)
from degiro_api.models import Session


class DegiroClient(
    RequestMixin,
    AuthenticationMixin,
    AccountMixin,
    PortfolioMixin,
    OrdersMixin,
    CashMixin,
    TransactionsMixin,
):
    """Async Degiro API client.

    Args:
        base_url: Root URL of the Degiro trader site.
        user_agent: User-Agent header sent with every request.
        request_delay: Minimum delay (seconds) between two HTTP requests.
            Defaults to a small randomised value to mimic human pacing.
        timeout: Per-request timeout in seconds.
        user_tokens: Optional previously stored ``userTokens`` (see
            :attr:`Session.user_tokens`). Passing them lets the server
            recognise the device and may skip the pass-code step.
        device_id: Optional stable device UUID. A random one is generated
            when omitted. Reusing the same id across logins mimics a
            persistent browser profile.
    """

    def __init__(
        self,
        base_url: str = LOGIN_URL,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        request_delay: float | None = None,
        timeout: float = 30.0,
        user_tokens: list[dict[str, Any]] | None = None,
        device_id: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.trading_url = TRADING_URL
        # Service base URLs, refreshed from /login/secure/config after login.
        self.service_urls: dict[str, str] = dict(DEFAULT_SERVICE_URLS)
        self.user_agent = user_agent
        self.request_delay = request_delay
        self.timeout = timeout
        self.device_id = device_id or str(uuid.uuid4())
        self._user_tokens = user_tokens
        self._last_request_at = 0.0
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Origin": "https://trader.degiro.nl",
            },
            follow_redirects=True,
            timeout=timeout,
        )
        self.session: Session | None = None
        self._pending_login: dict[str, Any] | None = None
        self._sms_resend_count = 0
        self._in_app_token: str | None = None

    broker = "degiro"
    """Broker identifier (``connectors_contract`` convention)."""

    @property
    def capabilities(self) -> Capabilities:
        """What this connector supports (``connectors_contract``).

        Degiro allows one portfolio per account and leaves session
        persistence to the application (pass ``user_tokens`` /
        ``device_id`` back to the constructor or :meth:`set_session`).
        """
        return Capabilities(
            two_factor=True,
            two_factor_methods=(
                TwoFactorMethod.TOTP,
                TwoFactorMethod.SMS,
                TwoFactorMethod.IN_APP,
                TwoFactorMethod.DEVICE_PASSCODE,
            ),
            session_persistence=False,
            multiple_accounts=False,
            positions=True,
            transactions=True,
            cash=True,
            portfolio_value_history=True,
            fractional_positions=False,
            currency_decimal_places=2,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    def set_session(self, session: Session) -> None:
        """Set an existing session for authenticated API calls.

        Session persistence belongs to the application using this client.
        Pass a session loaded from that application's secure storage.
        """
        self.session = session
        self.device_id = session.device_id
        self._user_tokens = session.user_tokens or None

    def export_auth_state(self) -> dict[str, Any]:
        """Export short-lived login state so a web UI can resume a challenge.

        Callers must protect this payload like a password: it contains pending
        credentials and broker cookies. Do not send it to the browser or logs.
        """
        cookies = [
            {
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain,
                "path": cookie.path or "/",
                "secure": bool(cookie.secure),
            }
            for cookie in self._client.cookies.jar
        ]
        return {
            "device_id": self.device_id,
            "user_tokens": self._user_tokens,
            "cookies": cookies,
            "pending_login": self._pending_login,
            "sms_resend_count": self._sms_resend_count,
            "in_app_token": self._in_app_token,
        }

    def restore_auth_state(self, state: dict[str, Any]) -> None:
        """Restore a previously exported challenge state into a fresh client."""
        self.device_id = str(state.get("device_id") or self.device_id)
        self._user_tokens = state.get("user_tokens")
        self._pending_login = state.get("pending_login")
        self._sms_resend_count = int(state.get("sms_resend_count") or 0)
        self._in_app_token = state.get("in_app_token")
        for cookie in state.get("cookies", []):
            if not isinstance(cookie, dict) or not cookie.get("name"):
                continue
            self._client.cookies.set(
                str(cookie["name"]),
                str(cookie.get("value", "")),
                domain=str(cookie.get("domain") or ""),
                path=str(cookie.get("path") or "/"),
            )


__all__ = [
    "DEFAULT_SERVICE_URLS",
    "DEFAULT_USER_AGENT",
    "ENDPOINTS",
    "LOGIN_URL",
    "PORTFOLIO_ENDPOINTS",
    "TRADING_URL",
    "DegiroClient",
]
