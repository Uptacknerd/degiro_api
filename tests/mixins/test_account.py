"""Tests for the account mixin/client behavior."""

from .._fixtures import (
    ACCOUNT_INFO_PAYLOAD,
    CONFIG_PAYLOAD,
    AccountInfo,
    json_response,
    make_session,
    query_of,
    route_by_path,
)


class TestGetAccountInfo:
    async def test_uses_jsessionid_path_form(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/account/info/11061182": json_response(ACCOUNT_INFO_PAYLOAD)})
        )
        client = mock.client()
        info = await client.get_account_info()
        assert isinstance(info, AccountInfo)
        assert info.base_currency == "EUR"
        assert info.currency_pairs["EURUSD"]["price"] == "1.0969"

        request = mock.requests[0]
        # The trading service requires ;jsessionid= in the PATH.
        assert request.url.path == (
            "/trading/secure/v5/account/info/11061182"
            ";jsessionid=7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3"
        )
        # ...and NO query params.
        assert request.url.query == b""


class TestGetConfig:
    async def test_updates_service_urls(self, mock_degiro):
        mock = mock_degiro(lambda _r: json_response(CONFIG_PAYLOAD))
        client = mock.client()
        data = await client.get_config()
        assert data["clientId"] == 1240222
        assert client.service_urls["reportingUrl"] == (
            "https://trader.degiro.nl/portfolio-reports/secure/"
        )
        request = mock.requests[0]
        assert request.url.path == "/login/secure/config"
        query = query_of(request)
        assert query["intAccount"] == ["11061182"]
        assert query["sessionId"] == [make_session().session_id]

    async def test_ignores_unknown_keys(self, mock_degiro):
        payload = dict(CONFIG_PAYLOAD, someNewUrl="https://x/")
        mock = mock_degiro(lambda _r: json_response(payload))
        client = mock.client()
        await client.get_config()
        assert "someNewUrl" not in client.service_urls
