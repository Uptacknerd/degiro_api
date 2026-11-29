"""Login and logout operations."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from degiro_api.constants import ENDPOINTS, _BLOCKED_STATUSES
from degiro_api.exceptions import (
    AccountBlockedError,
    BadCredentialsError,
    CaptchaRequiredError,
    DegiroError,
    InAppTotpDeclinedError,
    InAppTotpInvalidError,
    InAppTotpRequiredError,
    LoginError,
    SmsRequiredError,
    TotpRequiredError,
)
from degiro_api.models import LoginResult, Session
from degiro_api.session_store import delete_session, save_session


class AuthenticationMixin:
    """Implement Degiro login and logout operations."""

    async def login(
        self,
        username: str,
        password: str,
        *,
        person_id: str | None = None,
        save_device: bool = False,
    ) -> LoginResult:
        """Log in with a username and password.

        Args:
            username: Degiro username (email or login name).
            password: Account password.
            person_id: For joint accounts, the id of the account person to
                select. Omit for single-person accounts.
            save_device: Whether to ask the server to remember this device.

        Returns:
            A :class:`LoginResult` containing the authenticated session.

        Raises:
            BadCredentialsError: wrong username or password.
            CaptchaRequiredError: too many failed attempts, captcha needed.
            AccountBlockedError: the account is blocked / needs action.
            LoginError: any other login failure.
        """
        # 1. Load the login page so the server sets its cookies
        #    (e.g. __Host-csrf_token) before we authenticate.
        await self._request("GET", "", referer=self.base_url)

        # 2. Submit the credentials.
        self._pending_login = {
            "username": username.strip().lower(),
            "password": password,
            "person_id": person_id,
            "save_device": save_device,
        }
        self._sms_resend_count = 0
        self._in_app_token: str | None = None
        body: dict[str, Any] = {
            "username": self._pending_login["username"],
            "password": password,
            "queryParams": {},
            "deviceId": self.device_id,
        }
        if person_id:
            body["personId"] = person_id
        if save_device:
            body["saveDevice"] = True
        if self._user_tokens:
            body["userTokens"] = self._user_tokens

        response = await self._request(
            "POST",
            ENDPOINTS["loginByPassword"],
            body=body,
            use_csrf=True,
        )
        data = self._parse_json(response)

        # Degiro returns 200 with a statusText on failure, 400/401 on hard
        # errors, and 200 with session data on success.
        status_text = data.get("statusText")
        if (
            response.status_code in (400, 401)
            or (status_text and status_text != "success")
            or data.get("captchaRequired")
        ):
            raise self._login_error(response, data)

        if response.status_code >= 400:
            raise LoginError(
                f"Login failed with HTTP {response.status_code}",
                status=response.status_code,
                payload=data,
            )

        return await self._finish_login(username, data)

    def _pending_credentials(self) -> dict[str, Any]:
        pending = getattr(self, "_pending_login", None)
        if not pending:
            raise LoginError("No pending 2FA login. Call login() first.")
        return pending

    async def _finish_login(self, username: str, data: dict[str, Any]) -> LoginResult:
        payload = self._extract_login_payload(data)
        if not payload.get("intAccount") and payload.get("sessionId"):
            account_data = await self._get_user_config(str(payload["sessionId"]))
            payload = self._extract_login_payload({"data": account_data, **payload})
        session = self._build_session(username, payload)
        self.session = session
        if session.user_tokens:
            self._user_tokens = session.user_tokens
        self._pending_login = None
        self._sms_resend_count = 0
        self._in_app_token = None
        # Persist the session in the OS keyring so a later process can
        # restore it without re-authenticating. Best-effort: a keyring
        # failure is logged and never breaks the login.
        save_session(session)
        return LoginResult(session=session, users=payload.get("users", []))

    async def _get_user_config(self, session_id: str) -> dict[str, Any]:
        """Fetch account identifiers omitted from the login response."""
        response = await self._request(
            "GET",
            self._service_url("paUrl", ENDPOINTS["userConfig"]),
            params={"sessionId": session_id},
        )
        data = self._parse_json(response)
        if response.status_code >= 400:
            raise LoginError(
                f"Could not retrieve account configuration "
                f"(HTTP {response.status_code}).",
                status=response.status_code,
                payload=data,
            )
        return data

    @staticmethod
    def _extract_login_payload(data: dict[str, Any]) -> dict[str, Any]:
        """Merge login fields found in nested response objects."""
        payload = dict(data)
        queue: list[Any] = [data]
        while queue:
            value = queue.pop(0)
            if isinstance(value, dict):
                for key, nested in value.items():
                    if key in (
                        "intAccount",
                        "sessionId",
                        "userTokens",
                        "users",
                        "statusText",
                    ):
                        payload.setdefault(key, nested)
                    queue.append(nested)
            elif isinstance(value, list):
                queue.extend(value)
        return payload

    async def login_totp(
        self,
        code: str,
        *,
        save_device: bool | None = None,
        solution: str | None = None,
    ) -> LoginResult:
        """Complete login by authenticator-app TOTP."""
        if not code or not code.isdigit() or len(code) != 6:
            raise LoginError("TOTP code must contain exactly 6 digits.")
        pending = self._pending_credentials()
        body = {
            "username": pending["username"],
            "password": pending["password"],
            "personId": pending["person_id"],
            "queryParams": {},
            "deviceId": self.device_id,
            "oneTimePassword": code,
            "solution": solution,
            "saveDevice": (
                pending["save_device"] if save_device is None else save_device
            ),
        }
        response = await self._request(
            "POST", ENDPOINTS["otpCheck"], body=body, use_csrf=True
        )
        data = self._parse_json(response)
        status_text = data.get("statusText")
        if response.status_code >= 400 or (
            status_text and status_text != "success"
        ):
            raise self._login_error(response, data)
        return await self._finish_login(pending["username"], data)

    async def request_sms_code(self) -> dict[str, Any]:
        """Request a new SMS login code, respecting resend backoff."""
        pending = self._pending_credentials()
        resend = getattr(self, "_sms_resend_count", 0)
        if resend:
            await asyncio.sleep(30 * (2 ** (resend - 1)))
        body = {
            "username": pending["username"],
            "password": pending["password"],
            "personId": pending["person_id"],
            "deviceId": self.device_id,
            "queryParams": {},
            "confirmation": True,
            "solution": None,
        }
        response = await self._request(
            "POST",
            ENDPOINTS["requestLoginWithSms"],
            body=body,
            use_csrf=True,
        )
        data = self._parse_json(response)
        self._sms_resend_count = resend + 1
        if response.status_code >= 400 or data.get("statusText") not in (
            None,
            "success",
            "smsNeeded",
        ):
            raise self._login_error(response, data)
        return data

    async def login_sms(
        self,
        code: str,
        *,
        save_device: bool | None = None,
        solution: str | None = None,
    ) -> LoginResult:
        """Complete login with the code received by SMS."""
        if not code or not code.isdigit() or len(code) != 6:
            raise LoginError("SMS code must contain exactly 6 digits.")
        pending = self._pending_credentials()
        body = {
            "username": pending["username"],
            "password": pending["password"],
            "personId": pending["person_id"],
            "inAppToken": None,
            "queryParams": {},
            "deviceId": self.device_id,
            "smsCode": code,
            "solution": solution,
            "saveDevice": (
                pending["save_device"] if save_device is None else save_device
            ),
        }
        response = await self._request(
            "POST", ENDPOINTS["smsCheck"], body=body, use_csrf=True
        )
        data = self._parse_json(response)
        status_text = data.get("statusText")
        if response.status_code >= 400 or (
            status_text and status_text != "success"
        ):
            raise self._login_error(response, data)
        return await self._finish_login(pending["username"], data)

    async def request_in_app_token(self) -> str:
        """Start the Degiro app in-app approval flow."""
        pending = self._pending_credentials()
        body = {
            "username": pending["username"],
            "password": pending["password"],
            "personId": pending["person_id"],
            "deviceId": self.device_id,
            "queryParams": {},
            "confirmation": True,
            "autoSendToken": False,
            "solution": None,
        }
        response = await self._request(
            "POST",
            ENDPOINTS["requestLoginWithSms"],
            body=body,
            use_csrf=True,
        )
        data = self._parse_json(response)
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        token = meta.get("inAppToken") or data.get("inAppToken")
        if not token:
            raise self._login_error(
                response,
                data or {"statusText": "inAppTOTPInvalid"},
            )
        self._in_app_token = str(token)
        return str(token)

    async def login_in_app(
        self,
        *,
        timeout: float = 300.0,
        poll_interval: float = 5.0,
    ) -> LoginResult:
        """Poll until the user approves the login in the Degiro app."""
        pending = self._pending_credentials()
        token = getattr(self, "_in_app_token", None)
        if not token:
            raise LoginError("No in-app token. Call request_in_app_token() first.")
        deadline = time.monotonic() + timeout
        while True:
            body = {
                "username": pending["username"],
                "password": pending["password"],
                "personId": pending["person_id"],
                "deviceId": self.device_id,
                "queryParams": {},
                "inAppToken": token,
            }
            response = await self._request(
                "POST",
                ENDPOINTS["loginByInAppTotp"],
                body=body,
                use_csrf=True,
            )
            data = self._parse_json(response)
            status_text = data.get("statusText")
            if response.status_code < 400 and status_text in (None, "success"):
                return await self._finish_login(pending["username"], data)
            if status_text in ("inAppTOTPDeclined",):
                raise InAppTotpDeclinedError(
                    "The in-app login was declined.", status=response.status_code,
                    status_text=status_text, payload=data,
                )
            if status_text in ("inAppTOTPInvalid",):
                raise InAppTotpInvalidError(
                    "The in-app login token expired.", status=response.status_code,
                    status_text=status_text, payload=data,
                )
            if time.monotonic() >= deadline:
                raise LoginError(
                    "Timed out waiting for in-app login approval.",
                    status=response.status_code,
                    status_text=status_text,
                    payload=data,
                )
            await asyncio.sleep(poll_interval)

    async def login_device(self, pass_code: str) -> LoginResult:
        """Complete login using a pass-code from a trusted device."""
        if not pass_code or not pass_code.isdigit() or len(pass_code) != 6:
            raise LoginError("Device pass-code must contain exactly 6 digits.")
        pending = getattr(self, "_pending_login", None)
        username = (
            pending["username"]
            if pending
            else getattr(getattr(self, "session", None), "username", "")
        )
        if not username:
            raise LoginError("No username available for device login.")
        body = {
            "username": username,
            "deviceId": self.device_id,
            "queryParams": {},
            "isBiometricLogin": False,
            "passCode": pass_code,
        }
        response = await self._request(
            "POST", ENDPOINTS["loginByPassCode"], body=body, use_csrf=True
        )
        data = self._parse_json(response)
        status_text = data.get("statusText")
        if response.status_code >= 400 or (
            status_text and status_text != "success"
        ):
            raise self._login_error(response, data)
        return await self._finish_login(username, data)

    async def login_by_device_passcode(self, pass_code: str) -> LoginResult:
        """Alias for :meth:`login_device`."""
        return await self.login_device(pass_code)

    async def login_device_passcode(self, pass_code: str) -> LoginResult:
        """Alias for :meth:`login_device`."""
        return await self.login_device(pass_code)

    async def request_device_pass_code(self, username: str | None = None) -> dict[str, Any]:
        """Request a pass-code reset for a trusted device."""
        if username is None:
            pending = getattr(self, "_pending_login", None)
            username = (
                pending["username"]
                if pending
                else getattr(getattr(self, "session", None), "username", "")
            )
        if not username:
            raise LoginError("Username is required to request a device pass-code.")
        response = await self._request(
            "POST",
            ENDPOINTS["passCode"],
            body={"username": username.lower().strip(), "queryParams": {}},
            use_csrf=True,
            auth=self.session is not None,
        )
        data = self._parse_json(response)
        status_text = data.get("statusText")
        if response.status_code >= 400 or (
            status_text and status_text != "success"
        ):
            raise self._login_error(response, data)
        return data

    async def request_device_passcode(
        self, username: str | None = None
    ) -> dict[str, Any]:
        """Alias for :meth:`request_device_pass_code`."""
        return await self.request_device_pass_code(username)

    async def remember_device(self) -> dict[str, Any]:
        """Mark the current device as trusted."""
        session = self._require_session()
        response = await self._request(
            "POST",
            ENDPOINTS["rememberDevice"],
            body={
                "username": session.username.lower().strip(),
                "queryParams": {},
            },
            use_csrf=True,
            auth=True,
        )
        data = self._parse_json(response)
        status_text = data.get("statusText")
        if response.status_code >= 400 or (
            status_text and status_text != "success"
        ):
            raise self._login_error(response, data)
        return data

    async def get_login_settings(self) -> dict[str, Any]:
        """Return Degiro login rate-limit and captcha settings."""
        response = await self._request("GET", ENDPOINTS["loginSettings"])
        data = self._parse_json(response)
        if response.status_code >= 400:
            raise LoginError(
                f"Could not get login settings (HTTP {response.status_code}).",
                status=response.status_code,
                payload=data,
            )
        return data

    def _build_session(self, username: str, data: dict[str, Any]) -> Session:
        int_account = data.get("intAccount")
        session_id = data.get("sessionId")
        if not int_account or not session_id:
            available_keys = sorted(str(key) for key in data)
            raise LoginError(
                "Login response did not contain intAccount/sessionId "
                f"(top-level keys: {', '.join(available_keys) or 'none'})",
                payload=data,
            )
        return Session(
            int_account=str(int_account),
            session_id=str(session_id),
            username=username,
            device_id=self.device_id,
            user_tokens=data.get("userTokens", []) or [],
            raw=data,
        )

    @staticmethod
    def _login_error(response: httpx.Response, data: dict[str, Any]) -> LoginError:
        status_text = data.get("statusText")
        remaining = data.get("remainingAttempts")
        failures = data.get("loginFailures")
        base = dict(
            status=response.status_code,
            status_text=status_text,
            remaining_attempts=remaining,
            login_failures=failures,
            payload=data,
        )
        if data.get("captchaRequired") or status_text == "captchaRequired":
            return CaptchaRequiredError(
                "Degiro requires a captcha (too many failed attempts).", **base
            )
        if status_text == "badCredentials":
            return BadCredentialsError("Invalid username or password.", **base)
        if status_text == "totpNeeded":
            person_id = data.get("personId")
            if isinstance(person_id, str) and person_id.isdigit():
                person_id = int(person_id)
            return TotpRequiredError(
                "Authenticator-app TOTP code required.",
                person_id=person_id,
                **base,
            )
        if status_text == "smsNeeded":
            person_id = data.get("personId")
            if isinstance(person_id, str) and person_id.isdigit():
                person_id = int(person_id)
            return SmsRequiredError(
                "SMS verification code required.",
                person_id=person_id,
                **base,
            )
        if status_text == "inAppTOTPNeeded":
            person_id = data.get("personId")
            if isinstance(person_id, str) and person_id.isdigit():
                person_id = int(person_id)
            return InAppTotpRequiredError(
                "Degiro app approval required.",
                person_id=person_id,
                **base,
            )
        if status_text == "inAppTOTPDeclined":
            return InAppTotpDeclinedError(
                "The in-app login was declined.", **base
            )
        if status_text == "inAppTOTPInvalid":
            return InAppTotpInvalidError(
                "The in-app login token expired.", **base
            )
        if status_text in _BLOCKED_STATUSES:
            return AccountBlockedError(
                f"Account requires manual action ({status_text}).", **base
            )
        return LoginError(
            f"Login failed ({status_text or response.status_code}).", **base
        )

    async def logout(self) -> None:
        """Log out and clear the local session state.

        Mimics the web app: a ``GET`` to the trading service's ``logout``
        endpoint carrying the session id both as a ``;jsessionid=`` path
        segment and as ``intAccount``/``sessionId`` query parameters. The
        server answers with plain text (not JSON) and the web app then
        redirects to the login page.
        """
        username = self.session.username if self.session is not None else None
        if self.session is not None:
            try:
                await self.get(
                    "logout",
                    params=self.session.auth_params,
                    service="tradingUrl",
                    auth_style="path",
                )
            except DegiroError:
                pass
        self.session = None
        self._pending_login = None
        self._sms_resend_count = 0
        self._in_app_token = None
        self._client.cookies.clear()
        # Drop the persisted session so it cannot be restored after logout.
        if username is not None:
            delete_session(username)
