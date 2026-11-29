"""Account configuration and account metadata endpoints."""

from __future__ import annotations

from typing import Any

from degiro_api.constants import DEFAULT_SERVICE_URLS, PORTFOLIO_ENDPOINTS
from degiro_api.models import AccountInfo


class AccountMixin:
    """Implement account configuration and account-info operations."""

    async def get_config(self) -> dict[str, Any]:
        """Fetch the web app's service configuration.

        ``GET /login/secure/config`` returns the base URLs of every backend
        service (``tradingUrl``, ``reportingUrl``, ``portfolioMetricsUrl``,
        ...) plus the current ``sessionId`` and ``clientId``. The returned
        service URLs are stored on :attr:`service_urls` and used by the
        portfolio/cash methods.

        Returns:
            The raw config dict.
        """
        self._require_session()
        response = await self._request("GET", "secure/config", auth=True)
        data = self._handle_auth_response(response)
        for key in DEFAULT_SERVICE_URLS:
            if isinstance(data.get(key), str):
                self.service_urls[key] = data[key]
        return data

    async def get_account_info(self) -> AccountInfo:
        """Fetch account metadata (base currency, margin type, FX rates).

        Uses the ``trading`` service, which requires the ``;jsessionid=``
        path form of the session id (the query-param form returns 401).

        Returns:
            An :class:`AccountInfo` with ``base_currency``, ``margin_type``
            and ``currency_pairs`` (FX rates as strings, e.g.
            ``"EURUSD": {"id": 1, "price": "1.0969"}``).
        """
        self._require_session()
        path = PORTFOLIO_ENDPOINTS["accountInfo"].format(
            int_account=self.session.int_account
        )
        data = await self.get(path, service="tradingUrl", auth_style="path")
        return AccountInfo.from_dict(data.get("data", {}) or {})
