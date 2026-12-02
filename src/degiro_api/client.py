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

import httpx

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
    PortfolioMixin,
    RequestMixin,
    TransactionsMixin,
)
from degiro_api.models import Session
from degiro_api.session_store import load_session


class DegiroClient(
    RequestMixin,
    AuthenticationMixin,
    AccountMixin,
    PortfolioMixin,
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

    async def __aenter__(self) -> "DegiroClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    def restore_session(self, username: str) -> Session | None:
        """Restore a previously saved session from the OS keyring.

        Loads the session stored by a prior :meth:`login` for *username*
        and makes it the active session, so authenticated calls can be
        made without re-authenticating.

        Returns:
            The restored :class:`Session`, or ``None`` if no session is
            stored for *username* (or the keyring is unavailable).
        """
        session = load_session(username)
        if session is None:
            return None
        self.session = session
        self.device_id = session.device_id
        if session.user_tokens:
            self._user_tokens = session.user_tokens
        return session


__all__ = [
    "DegiroClient",
    "LOGIN_URL",
    "TRADING_URL",
    "DEFAULT_SERVICE_URLS",
    "PORTFOLIO_ENDPOINTS",
    "ENDPOINTS",
    "DEFAULT_USER_AGENT",
]
