"""Shared HTTP transport and authenticated request helpers."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import httpx

from degiro_api.constants import DEFAULT_SERVICE_URLS
from degiro_api.exceptions import DegiroError, SessionExpiredError
from degiro_api.models import Session

logger = logging.getLogger("degiro_api")

# Session tokens must never reach the logs (project security policy).
_SECRET_PARAM_RE = re.compile(r"(sessionId=)[^&;]+", re.IGNORECASE)
_JSESSIONID_RE = re.compile(r";jsessionid=[^;/]*", re.IGNORECASE)


def _redact(url: str) -> str:
    """Strip session tokens from a URL before logging it."""
    return _JSESSIONID_RE.sub(";jsessionid=***", _SECRET_PARAM_RE.sub(r"\1***", url))


def _redact_params(params: dict[str, Any] | None) -> dict[str, Any] | None:
    """Mask session tokens in query parameters before logging them."""
    if not params:
        return params
    return {
        key: ("***" if key.lower() == "sessionid" else value)
        for key, value in params.items()
    }


class RequestMixin:
    """Provide shared HTTP transport behavior to client endpoint mixins."""

    # Transient network failures are retried with a short backoff. Degiro's
    # endpoints occasionally drop connections or stall; a single blip must
    # not fail a whole synchronization.
    _retry_attempts: int = 2
    _retry_delays: tuple[float, ...] = (1.0, 3.0)

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()

    async def _throttle(self) -> None:
        """Enforce a minimum delay between requests (human-like pacing)."""
        if self.request_delay is None:
            return
        import random

        delay = self.request_delay + random.uniform(0, 0.5)
        elapsed = asyncio.get_event_loop().time() - self._last_request_at
        if elapsed < delay:
            await asyncio.sleep(delay - elapsed)

    async def _request(
        self,
        method: str,
        url: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        referer: str | None = None,
        use_csrf: bool = False,
        auth: bool = False,
        auth_style: str = "query",
    ) -> httpx.Response:
        """Perform a single HTTP request, mimicking the web app.

        Args:
            method: HTTP method.
            url: Absolute or base-relative URL.
            body: JSON body (for POST/PUT).
            params: Extra query parameters.
            referer: Referer header (defaults to the login page).
            use_csrf: Attach the ``X-CSRF-Token`` header from the
                ``__Host-csrf_token`` cookie when present.
            auth: Attach the session credentials.
            auth_style: How to attach the credentials when ``auth`` is set:

                * ``"query"`` — ``intAccount`` + ``sessionId`` query
                  parameters. Used by the ``portfolio-metrics`` and
                  ``portfolio-reports`` services.
                * ``"path"`` — ``;jsessionid=<sessionId>`` appended to the
                  URL path (no query params). Required by the ``trading``
                  service; the query form is rejected with 401.
        """
        await self._throttle()
        self._last_request_at = asyncio.get_event_loop().time()

        headers = {"Referer": referer or self.base_url}
        if use_csrf:
            token = self._client.cookies.get("__Host-csrf_token")
            if token:
                headers["X-CSRF-Token"] = token

        if auth and self.session is not None:
            if auth_style == "path":
                url = f"{url};jsessionid={self.session.session_id}"
            else:
                params = {**(params or {}), **self.session.auth_params}

        if body is not None or method in ("POST", "PUT"):
            headers["Content-Type"] = "application/json;charset=UTF-8"

        logger.debug("degiro %s %s params=%s", method, _redact(url), _redact_params(params))
        return await self._request_with_retry(method, url, body=body, params=params, headers=headers)

    async def _request_with_retry(
        self,
        method: str,
        url: str,
        *,
        body: dict[str, Any] | None,
        params: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> httpx.Response:
        """Send the request, retrying transient network failures.

        Only transport-level errors (timeouts, connection drops) are retried;
        HTTP error responses are returned as-is for the caller to handle.
        """
        payload = body if body is not None else ({} if method in ("POST", "PUT") else None)
        attempts = self._retry_attempts + 1
        for attempt in range(attempts):
            try:
                response = await self._client.request(
                    method,
                    url,
                    json=payload,
                    params=params,
                    headers=headers,
                )
                logger.debug("degiro %s %s -> %s", method, _redact(url), response.status_code)
                return response
            except httpx.TransportError as exc:
                if attempt >= attempts - 1:
                    raise
                delay = self._retry_delays[attempt] if attempt < len(self._retry_delays) else self._retry_delays[-1]
                logger.warning(
                    "degiro %s %s failed (%s); retrying in %.1fs (attempt %d/%d)",
                    method, _redact(url), type(exc).__name__, delay, attempt + 1, attempts,
                )
                await asyncio.sleep(delay)
        raise DegiroError("unreachable")  # pragma: no cover

    @staticmethod
    def _parse_json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            data = {}
        return data if isinstance(data, dict) else {"data": data}

    def _require_session(self) -> Session:
        if self.session is None:
            raise DegiroError("Not logged in. Call login() first.")
        return self.session

    def _service_url(self, service: str, path: str) -> str:
        """Build an absolute URL for a service endpoint.

        Args:
            service: A key of :attr:`service_urls` (e.g. ``"tradingUrl"``).
            path: Endpoint path relative to the service base URL.
        """
        base = self.service_urls.get(service, DEFAULT_SERVICE_URLS[service])
        return base + path.lstrip("/")

    async def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        service: str | None = None,
        auth_style: str = "query",
    ) -> Any:
        """Perform an authenticated GET and return the parsed JSON body.

        Args:
            path: Endpoint path. If it starts with ``http`` it is used as-is;
                otherwise it is resolved against ``service`` (default: the
                trading base URL).
            params: Extra query parameters.
            service: Service key from :attr:`service_urls` (e.g.
                ``"reportingUrl"``).
            auth_style: ``"query"`` (default) or ``"path"`` (see
                :meth:`_request`).
        """
        self._require_session()
        if path.startswith("http"):
            url = path
        elif service is not None:
            url = self._service_url(service, path)
        else:
            url = self.trading_url + path.lstrip("/")
        response = await self._request(
            "GET", url, params=params, auth=True, auth_style=auth_style
        )
        return self._handle_auth_response(response)

    async def post(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        params: dict[str, Any] | None = None,
        service: str | None = None,
        auth_style: str = "query",
    ) -> Any:
        """Perform an authenticated POST and return the parsed JSON body."""
        self._require_session()
        if path.startswith("http"):
            url = path
        elif service is not None:
            url = self._service_url(service, path)
        else:
            url = self.trading_url + path.lstrip("/")
        response = await self._request(
            "POST", url, body=body, params=params, auth=True, auth_style=auth_style
        )
        return self._handle_auth_response(response)

    def _handle_auth_response(self, response: httpx.Response) -> Any:
        if response.status_code == 401:
            raise SessionExpiredError("Session expired. Log in again.")
        if response.status_code >= 400:
            data = self._parse_json(response)
            raise DegiroError(
                f"Request failed with HTTP {response.status_code}: "
                f"{data.get('message', response.text[:200])}"
            )
        return self._parse_json(response)
