"""Unit tests for DegiroClient portfolio/cash methods (mocked transport)."""

from __future__ import annotations

import json
from datetime import date
from typing import Callable
from urllib.parse import parse_qs

import httpx
import pytest

from degiro_api.client import DegiroClient
from degiro_api.exceptions import (
    DegiroError,
    InAppTotpDeclinedError,
    InAppTotpRequiredError,
    LoginError,
    SessionExpiredError,
    SmsRequiredError,
    TotpRequiredError,
)
from degiro_api.models import (
    AccountInfo,
    CashMovement,
    CashOverview,
    PortfolioValuePoint,
    Position,
    ProductInfo,
)
from conftest import json_response, make_session


# ---------------------------------------------------------------------------
# Fixtures / payloads
# ---------------------------------------------------------------------------
CONFIG_PAYLOAD = {
    "sessionId": "7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3",
    "clientId": 1240222,
    "tradingUrl": "https://trader.degiro.nl/trading/secure/",
    "reportingUrl": "https://trader.degiro.nl/portfolio-reports/secure/",
    "portfolioMetricsUrl": "https://trader.degiro.nl/portfolio-metrics/",
    "paUrl": "https://trader.degiro.nl/pa/secure/",
}

ACCOUNT_INFO_PAYLOAD = {
    "data": {
        "clientId": 1240222,
        "baseCurrency": "EUR",
        "marginType": "SPENDING_LIMIT",
        "currencyPairs": {
            "EURUSD": {"id": 1, "price": "1.0969"},
            "EURXXX": {"id": 2, "price": "1.0000"},
        },
        "cashFunds": {},
    }
}

PORTFOLIO_VALUE_PAYLOAD = [
    {"date": "2026-11-26", "value": 0.11},
    {"date": "2026-11-25", "value": 0.10},
]


def _position_row(
    id: str,
    position_type: str,
    size: float,
    value: float,
    price: float = 0.0,
) -> dict:
    """Build a raw ``positionrow`` (name/value-pair format)."""
    return {
        "id": id,
        "isAdded": True,
        "name": "positionrow",
        "value": [
            {"name": "id", "value": id},
            {"name": "positionType", "value": position_type},
            {"name": "size", "value": size},
            {"name": "price", "value": price},
            {"name": "value", "value": value},
            {"name": "accruedInterest", "value": None},
            {"name": "plBase", "value": {"EUR": 0}},
            {"name": "todayPlBase", "value": {"EUR": 0}},
            {"name": "portfolioValueCorrection", "value": 0},
            {"name": "breakEvenPrice", "value": 0},
            {"name": "averageFxRate", "value": 1},
            {"name": "realizedProductPl", "value": 0},
            {"name": "realizedFxPl", "value": 0},
            {"name": "todayRealizedProductPl", "value": 0},
            {"name": "todayRealizedFxPl", "value": 0},
        ],
    }


POSITIONS_PAYLOAD = {
    "orders": {"lastUpdated": 0, "name": "orders", "value": [], "isAdded": True},
    "transactions": {
        "lastUpdated": 0,
        "name": "transactions",
        "value": [],
        "isAdded": True,
    },
    "portfolio": {
        "lastUpdated": 0,
        "name": "portfolio",
        "value": [
            _position_row("1140761", "PRODUCT", 3, 204.07, price=74.39),
            _position_row("4629", "PRODUCT", 0, 0.0, price=11.065),  # closed
            _position_row("5173554", "CASH", 540.82, 540.82, price=1),
        ],
        "isAdded": True,
    },
    "totalPortfolio": {
        "lastUpdated": 0,
        "name": "totalPortfolio",
        "value": [
            {"name": "totalCash", "value": 540.82, "isAdded": True},
            {"name": "freeSpaceNew", "value": {"EUR": 540.82}, "isAdded": True},
        ],
        "isAdded": True,
    },
}

def _product(id: str, name: str, isin: str, symbol: str, currency: str) -> dict:
    return {
        "id": id,
        "name": name,
        "isin": isin,
        "symbol": symbol,
        "currency": currency,
        "category": "D",
        "productTypeId": 1,
        "contractSize": 1,
        "active": True,
    }


PRODUCT_INFO_PAYLOAD = {
    "data": {
        "1140761": _product("1140761", "FormFactor Inc", "US3463751087", "FORM", "USD"),
        "4629": _product("4629", "thyssenkrupp AG", "DE0007500001", "TKA", "EUR"),
    }
}

CASH_MOVEMENTS_PAYLOAD = {
    "data": {
        "cashMovements": [
            {
                "id": 1,
                "type": "CASH_TRANSACTION",
                "currency": "EUR",
                "date": "2026-09-01T00:00:00",
                "valueDate": "2026-09-01T00:00:00",
                "description": "Deposit",
                "change": 10.0,
                "balance": {"total": 10.0, "flatexCash": 10.0, "unsettledCash": 0},
            },
            {
                "id": 2,
                "type": "CASH_TRANSACTION",
                "currency": "EUR",
                "date": "2026-10-04T00:00:00",
                "valueDate": "2026-10-04T00:00:00",
                "description": "Flatex Interest Income",
                "change": 0.01,
                "balance": {"total": 0.11, "flatexCash": 0.11, "unsettledCash": 0},
            },
            {
                "id": 3,
                "type": "CASH_TRANSACTION",
                "currency": "USD",
                "date": "2026-08-15T00:00:00",
                "valueDate": "2026-08-15T00:00:00",
                "description": "Withdrawal",
                "balance": {"total": 50.0, "flatexCash": 0, "unsettledCash": 0},
            },
        ]
    }
}


def route_by_path(
    routes: dict[str, httpx.Response],
) -> Callable[[httpx.Request], httpx.Response]:
    """Return a handler that matches on the URL path (query ignored)."""

    def handler(request: httpx.Request) -> httpx.Response:
        # Strip the ;jsessionid=... path suffix used by the trading service.
        path = request.url.path.split(";", 1)[0]
        for key, response in routes.items():
            if path.endswith(key):
                return response
        return httpx.Response(404, json={"message": f"no route for {path}"})

    return handler


def query_of(request: httpx.Request) -> dict[str, list[str]]:
    """Parsed query params of a recorded request."""
    return parse_qs(request.url.query.decode())


# ---------------------------------------------------------------------------
# Session / auth plumbing
# ---------------------------------------------------------------------------
class TestAuthPlumbing:
    async def test_get_requires_session(self, mock_degiro):
        client = mock_degiro(lambda r: json_response({})).client()
        client.session = None
        with pytest.raises(DegiroError, match="Not logged in"):
            await client.get("v5/account/info/1")

    async def test_401_raises_session_expired(self, mock_degiro):
        client = mock_degiro(lambda r: json_response({}, 401)).client()
        with pytest.raises(SessionExpiredError):
            await client.get("v5/account/info/1", service="tradingUrl")


class TestTwoFactorLogin:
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
        client = mock_degiro(lambda r: json_response({})).client()
        client._pending_login = {
            "username": "tester",
            "password": "secret",
            "person_id": None,
            "save_device": False,
        }
        with pytest.raises(LoginError, match="6 digits"):
            await client.login_totp("12ab56")


class TestGetConfig:
    async def test_updates_service_urls(self, mock_degiro):
        mock = mock_degiro(lambda r: json_response(CONFIG_PAYLOAD))
        client = mock.client()
        data = await client.get_config()
        assert data["clientId"] == 1240222
        assert client.service_urls["reportingUrl"] == (
            "https://trader.degiro.nl/portfolio-reports/secure/"
        )
        # Requested the login service with query auth.
        request = mock.requests[0]
        assert request.url.path == "/login/secure/config"
        query = query_of(request)
        assert query["intAccount"] == ["11061182"]
        assert query["sessionId"] == [make_session().session_id]

    async def test_ignores_unknown_keys(self, mock_degiro):
        payload = dict(CONFIG_PAYLOAD, someNewUrl="https://x/")
        mock = mock_degiro(lambda r: json_response(payload))
        client = mock.client()
        await client.get_config()
        assert "someNewUrl" not in client.service_urls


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


class TestGetPortfolioValue:
    async def test_parses_series(self, mock_degiro):
        mock = mock_degiro(
            route_by_path(
                {"portfolio/value": json_response(PORTFOLIO_VALUE_PAYLOAD)}
            )
        )
        client = mock.client()
        points = await client.get_portfolio_value(period="THREE_YEARS")
        assert points == [
            PortfolioValuePoint(date="2026-11-26", value=0.11),
            PortfolioValuePoint(date="2026-11-25", value=0.10),
        ]

        request = mock.requests[0]
        assert request.url.path == "/portfolio-metrics/secure/api/v1/portfolio/value"
        query = query_of(request)
        assert query["period"] == ["THREE_YEARS"]
        assert query["intAccount"] == ["11061182"]
        assert query["sessionId"] == [make_session().session_id]

    async def test_default_period(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"portfolio/value": json_response([])})
        )
        client = mock.client()
        points = await client.get_portfolio_value()
        assert points == []
        query = query_of(mock.requests[0])
        assert query["period"] == ["ONE_YEAR"]


class TestGetPositions:
    async def test_returns_active_positions_only(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(POSITIONS_PAYLOAD)})
        )
        client = mock.client()
        positions = await client.get_positions()
        # The closed PRODUCT row (size 0) is filtered out.
        assert [p.id for p in positions] == ["1140761", "5173554"]
        assert all(isinstance(p, Position) for p in positions)
        assert positions[0].position_type == "PRODUCT"
        assert positions[0].size == 3.0
        assert positions[1].position_type == "CASH"

    async def test_include_closed(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(POSITIONS_PAYLOAD)})
        )
        client = mock.client()
        positions = await client.get_positions(include_closed=True)
        assert [p.id for p in positions] == ["1140761", "4629", "5173554"]
        assert positions[1].is_active is False

    async def test_uses_jsessionid_path_and_revision_params(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(POSITIONS_PAYLOAD)})
        )
        client = mock.client()
        await client.get_positions()

        request = mock.requests[0]
        # The trading service requires ;jsessionid= in the PATH.
        assert request.url.path == (
            "/trading/secure/v5/update/11061182"
            ";jsessionid=7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3"
        )
        # ...and the four revision params default to 0 (full snapshot).
        query = query_of(request)
        assert query["portfolio"] == ["0"]
        assert query["totalPortfolio"] == ["0"]
        assert query["orders"] == ["0"]
        assert query["transactions"] == ["0"]
        # No query-param auth (that form returns 401 on this endpoint).
        assert "intAccount" not in query
        assert "sessionId" not in query

    async def test_section_revisions_override(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(POSITIONS_PAYLOAD)})
        )
        client = mock.client()
        await client.get_positions(sections={"portfolio": 12345})
        query = query_of(mock.requests[0])
        assert query["portfolio"] == ["12345"]
        assert query["totalPortfolio"] == ["0"]

    async def test_empty_portfolio(self, mock_degiro):
        payload = {
            "portfolio": {
                "lastUpdated": 0,
                "name": "portfolio",
                "value": [],
                "isAdded": True,
            }
        }
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(payload)})
        )
        client = mock.client()
        assert await client.get_positions() == []


class TestGetProductInfo:
    async def test_query_auth_and_comma_ids(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v1/products/info": json_response(PRODUCT_INFO_PAYLOAD)})
        )
        client = mock.client()
        products = await client.get_product_info(["1140761", "4629"])

        # Result is keyed by id and parsed into ProductInfo.
        assert set(products) == {"1140761", "4629"}
        assert products["1140761"].name == "FormFactor Inc"
        assert products["1140761"].isin == "US3463751087"
        assert products["4629"].symbol == "TKA"

        request = mock.requests[0]
        assert request.url.path == "/productsearch/secure/v1/products/info"
        query = query_of(request)
        # Query-param auth: both intAccount and sessionId are required.
        assert query["intAccount"] == ["11061182"]
        assert query["sessionId"] == [make_session().session_id]
        # productIds is a single comma-joined value.
        assert query["productIds"] == ["1140761,4629"]

    async def test_accepts_int_ids(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v1/products/info": json_response(PRODUCT_INFO_PAYLOAD)})
        )
        client = mock.client()
        await client.get_product_info([1140761, 4629])
        assert query_of(mock.requests[0])["productIds"] == ["1140761,4629"]

    async def test_batches_in_chunks_of_500(self, mock_degiro):
        # 501 ids -> two requests (500 + 1).
        ids = [str(i) for i in range(501)]
        mock = mock_degiro(
            route_by_path({"v1/products/info": json_response({"data": {}})})
        )
        client = mock.client()
        await client.get_product_info(ids)

        assert len(mock.requests) == 2
        first = query_of(mock.requests[0])["productIds"][0].split(",")
        second = query_of(mock.requests[1])["productIds"][0].split(",")
        assert len(first) == 500
        assert len(second) == 1

    async def test_unknown_ids_absent(self, mock_degiro):
        # The service omits ids it does not know.
        mock = mock_degiro(
            route_by_path({"v1/products/info": json_response(PRODUCT_INFO_PAYLOAD)})
        )
        client = mock.client()
        products = await client.get_product_info(["1140761", "99999999"])
        assert "99999999" not in products
        assert "1140761" in products

    async def test_empty_list_makes_no_request(self, mock_degiro):
        mock = mock_degiro(route_by_path({}))
        client = mock.client()
        assert await client.get_product_info([]) == {}
        assert mock.requests == []


class TestGetPositionsWithProductInfo:
    async def test_attaches_product_to_product_positions(self, mock_degiro):
        routes = {
            "v5/update/11061182": json_response(POSITIONS_PAYLOAD),
            "v1/products/info": json_response(PRODUCT_INFO_PAYLOAD),
        }
        mock = mock_degiro(route_by_path(routes))
        client = mock.client()
        positions = await client.get_positions(with_product_info=True)

        by_id = {p.id: p for p in positions}
        # The active PRODUCT position gets its metadata attached.
        assert by_id["1140761"].product is not None
        assert by_id["1140761"].product.name == "FormFactor Inc"
        assert by_id["1140761"].product.symbol == "FORM"
        # The CASH position has no product metadata.
        assert by_id["5173554"].product is None
        # Only the active PRODUCT id was looked up (closed row filtered out).
        assert query_of(mock.requests[1])["productIds"] == ["1140761"]

    async def test_default_does_not_fetch_products(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(POSITIONS_PAYLOAD)})
        )
        client = mock.client()
        positions = await client.get_positions()
        # Only the positions request is made; no product lookup.
        assert len(mock.requests) == 1
        assert all(p.product is None for p in positions)


class TestGetCashMovements:
    async def test_parses_movements_and_formats_dates(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v6/accountoverview": json_response(CASH_MOVEMENTS_PAYLOAD)})
        )
        client = mock.client()
        movements = await client.get_cash_movements(
            from_date=date(2026, 1, 1), to_date=date(2026, 11, 26)
        )
        assert len(movements) == 3
        assert all(isinstance(m, CashMovement) for m in movements)
        assert movements[0].change == 10.0
        assert movements[2].change is None  # USD movement has no "change"

        request = mock.requests[0]
        assert request.url.path == "/portfolio-reports/secure/v6/accountoverview"
        query = query_of(request)
        # Dates must be DD/MM/YYYY for the Spring LocalDate parser.
        assert query["fromDate"] == ["01/01/2026"]
        assert query["toDate"] == ["26/11/2026"]
        assert query["intAccount"] == ["11061182"]

    async def test_empty_range(self, mock_degiro):
        mock = mock_degiro(route_by_path({"v6/accountoverview": json_response({"data": {}})}))
        client = mock.client()
        assert await client.get_cash_movements() == []


class TestGetCash:
    async def test_derives_latest_balance_per_currency(self, mock_degiro):
        routes = {
            "v6/accountoverview": json_response(CASH_MOVEMENTS_PAYLOAD),
            "v5/account/info/11061182": json_response(ACCOUNT_INFO_PAYLOAD),
        }
        mock = mock_degiro(route_by_path(routes))
        client = mock.client()
        overview = await client.get_cash()
        assert isinstance(overview, CashOverview)
        assert set(overview.balances) == {"EUR", "USD"}
        # Latest EUR movement (2026-10-04) wins over the 2026-09-01 one.
        assert overview.balances["EUR"].total == 0.11
        assert overview.balances["USD"].total == 50.0
        assert overview.base_currency == "EUR"
        assert overview.as_of == "2026-10-04T00:00:00"
        # EURUSD = "1.0969" means 1 EUR = 1.0969 USD, so 50 USD = 50/1.0969 EUR.
        expected = 0.11 + 50.0 / 1.0969
        assert overview.total_in_base == pytest.approx(expected)

    async def test_empty_movements(self, mock_degiro):
        routes = {
            "v6/accountoverview": json_response({"data": {}}),
            "v5/account/info/11061182": json_response(ACCOUNT_INFO_PAYLOAD),
        }
        mock = mock_degiro(route_by_path(routes))
        client = mock.client()
        overview = await client.get_cash()
        assert overview.balances == {}
        assert overview.total_in_base == 0.0
        assert overview.base_currency == "EUR"

    async def test_fx_failure_is_best_effort(self, mock_degiro):
        # account/info fails -> totals are summed unconverted.
        routes = {
            "v6/accountoverview": json_response(CASH_MOVEMENTS_PAYLOAD),
            "v5/account/info/11061182": json_response({"message": "boom"}, 500),
        }
        mock = mock_degiro(route_by_path(routes))
        client = mock.client()
        overview = await client.get_cash()
        assert overview.base_currency == ""
        assert overview.total_in_base == pytest.approx(0.11 + 50.0)

    async def test_unsorted_movements(self, mock_degiro):
        # Movements are not guaranteed sorted: newest EUR entry comes first.
        payload = {
            "data": {
                "cashMovements": [
                    {
                        "id": 2,
                        "type": "CASH_TRANSACTION",
                        "currency": "EUR",
                        "date": "2026-10-04T00:00:00",
                        "valueDate": "2026-10-04T00:00:00",
                        "description": "Interest",
                        "balance": {"total": 0.11},
                    },
                    {
                        "id": 1,
                        "type": "CASH_TRANSACTION",
                        "currency": "EUR",
                        "date": "2026-09-01T00:00:00",
                        "valueDate": "2026-09-01T00:00:00",
                        "description": "Deposit",
                        "balance": {"total": 10.0},
                    },
                ]
            }
        }
        routes = {
            "v6/accountoverview": json_response(payload),
            "v5/account/info/11061182": json_response(ACCOUNT_INFO_PAYLOAD),
        }
        mock = mock_degiro(route_by_path(routes))
        client = mock.client()
        overview = await client.get_cash()
        assert overview.balances["EUR"].total == 0.11
        assert overview.as_of == "2026-10-04T00:00:00"
