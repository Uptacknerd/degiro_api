"""Tests for the authentication mixin/client behavior."""

from .._fixtures import (
    DegiroClient,
    InAppTotpDeclinedError,
    InAppTotpRequiredError,
    LoginError,
    SmsRequiredError,
    TotpRequiredError,
    httpx,
    json,
    json_response,
    make_session,
    pytest,
    query_of,
)


class TestLogout:
    async def test_sends_logout_request_and_clears_active_session(self):
        session = make_session()
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, text="")

        client = DegiroClient()
        client.session = session
        client._client = httpx.AsyncClient(
            base_url=client.base_url,
            transport=httpx.MockTransport(handler),
        )
        try:
            await client.logout()
        finally:
            await client.close()

        assert client.session is None
        assert len(requests) == 1
        request = requests[0]
        assert request.method == "GET"
        assert request.url.host == "trader.degiro.nl"
        assert request.url.path == (
            f"/trading/secure/logout;jsessionid={session.session_id}"
        )
        assert request.url.params["intAccount"] == session.int_account
        assert request.url.params["sessionId"] == session.session_id


class TestTwoFactorLogin:
    async def test_captcha_solution_is_sent_with_login(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/":
                return json_response({})
            if request.url.path == "/login/secure/login":
                body = json.loads(request.content)
                assert body["solution"] == "captcha-token"
                return json_response({
                    "statusText": "success",
                    "intAccount": "11061182",
                    "sessionId": "captcha-session",
                })
            return json_response({}, 404)

        client = mock_degiro(handler).client()
        client.session = None
        try:
            result = await client.login(
                "captcha@example.com", "secret", solution="captcha-token"
            )
            assert result.session.session_id == "captcha-session"
        finally:
            await client.close()

    async def test_auth_state_can_be_restored_to_resume_a_challenge(self, mock_degiro):
        mock = mock_degiro(lambda request: json_response({}))
        original = mock.client()
        original.session = None
        original._pending_login = {
            "username": "challenge@example.com",
            "password": "secret",
            "person_id": None,
            "save_device": False,
        }
        original._client.cookies.set(
            "csrf-token", "cookie-value", domain="trader.degiro.nl", path="/"
        )
        state = original.export_auth_state()

        resumed = mock.client()
        resumed.restore_auth_state(state)
        try:
            assert resumed._pending_login["password"] == "secret"
            assert resumed._client.cookies.get(
                "csrf-token", domain="trader.degiro.nl", path="/"
            ) == "cookie-value"
        finally:
            await original.close()
            await resumed.close()

    async def test_success_status_text_with_nested_session_payload(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/":
                return json_response({})
            if request.url.path == "/login/secure/login":
                return json_response({
                    "statusText": "success",
                    "data": {
                        "intAccount": "11061182",
                        "sessionId": "nested-session",
                        "userTokens": [{"token": "saved"}],
                    },
                })
            return json_response({}, 404)

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None

        result = await client.login("nested@example.com", "secret")

        assert result.session.session_id == "nested-session"
        assert result.session.int_account == "11061182"

    async def test_success_status_text_is_accepted_as_success(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/":
                return json_response({})
            if request.url.path == "/login/secure/login":
                return json_response({
                    "statusText": "success",
                    "intAccount": "11061182",
                    "sessionId": "success-session",
                })
            return json_response({}, 404)

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None

        result = await client.login("success@example.com", "secret")

        assert result.session.session_id == "success-session"

    async def test_totp_needed_and_completion(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/secure/login":
                return json_response({"statusText": "totpNeeded"})
            if request.url.path == "/login/secure/login/totp":
                body = json.loads(request.content)
                assert body["oneTimePassword"] == "123456"
                assert body["saveDevice"] is False
                return json_response({
                    "statusText": "success",
                    "intAccount": "11061182",
                    "sessionId": "totp-session",
                    "userTokens": [{"token": "saved"}],
                })
            return json_response({}, 404)

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None
        with pytest.raises(TotpRequiredError):
            await client.login("User@Example.com", "secret")

        result = await client.login_totp("123456")
        assert result.session.session_id == "totp-session"
        assert client._user_tokens == [{"token": "saved"}]

    async def test_sms_request_and_completion(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/secure/login":
                return json_response({"statusText": "smsNeeded"})
            if request.url.path == "/login/secure/login/sms-new":
                return json_response({"statusText": "smsNeeded"})
            if request.url.path == "/login/secure/login/sms":
                body = json.loads(request.content)
                assert body["smsCode"] == "654321"
                return json_response({
                    "statusText": "success",
                    "intAccount": "11061182",
                    "sessionId": "sms-session",
                })
            return json_response({}, 404)

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None
        with pytest.raises(SmsRequiredError):
            await client.login("sms@example.com", "secret")

        await client.request_sms_code()
        result = await client.login_sms("654321")
        assert result.session.session_id == "sms-session"

    async def test_in_app_flow(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/secure/login":
                return json_response({"statusText": "inAppTOTPNeeded"})
            if request.url.path == "/login/secure/login/sms-new":
                body = json.loads(request.content)
                assert body["autoSendToken"] is False
                return json_response({"meta": {"inAppToken": "in-app-token"}})
            if request.url.path == "/login/secure/login/in-app":
                body = json.loads(request.content)
                assert body["inAppToken"] == "in-app-token"
                return json_response({
                    "statusText": "success",
                    "sessionId": "in-app-session",
                    "isPassCodeEnabled": True,
                })
            if request.url.path == "/pa/secure/client":
                assert query_of(request) == {"sessionId": ["in-app-session"]}
                return json_response({
                    "data": {
                        "intAccount": "11061182",
                        "id": 1240222,
                    }
                })
            return json_response({}, 404)

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None
        with pytest.raises(InAppTotpRequiredError):
            await client.login("app@example.com", "secret")

        token = await client.request_in_app_token()
        result = await client.login_in_app(poll_interval=0)
        assert token == "in-app-token"
        assert result.session.session_id == "in-app-session"
        assert result.session.int_account == "11061182"

    async def test_in_app_declined(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/secure/login":
                return json_response({"statusText": "inAppTOTPNeeded"})
            if request.url.path == "/login/secure/login/sms-new":
                return json_response({"meta": {"inAppToken": "token"}})
            return json_response({"statusText": "inAppTOTPDeclined"})

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None
        with pytest.raises(InAppTotpRequiredError):
            await client.login("app@example.com", "secret")
        await client.request_in_app_token()
        with pytest.raises(InAppTotpDeclinedError):
            await client.login_in_app(poll_interval=0)

    async def test_device_passcode_and_settings(self, mock_degiro):
        def handler(request):
            if request.url.path == "/login/secure/login/device":
                body = json.loads(request.content)
                assert body["passCode"] == "112233"
                return json_response({
                    "intAccount": "11061182",
                    "sessionId": "device-session",
                })
            if request.url.path == "/login/settings":
                return json_response({"siteKey": "captcha-key"})
            return json_response({}, 404)

        mock = mock_degiro(handler)
        client = mock.client()
        client.session = None
        client._pending_login = {
            "username": "device@example.com",
            "password": "secret",
            "person_id": None,
            "save_device": False,
        }
        result = await client.login_device("112233")
        assert result.session.session_id == "device-session"
        settings = await client.get_login_settings()
        assert settings["siteKey"] == "captcha-key"

    async def test_invalid_totp_code_is_rejected(self, mock_degiro):
        client = mock_degiro(lambda _r: json_response({})).client()
        client._pending_login = {
            "username": "tester",
            "password": "secret",
            "person_id": None,
            "save_device": False,
        }
        with pytest.raises(LoginError, match="6 digits"):
            await client.login_totp("12ab56")
