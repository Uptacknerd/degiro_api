"""Tests for the open-orders feature (``get_open_orders`` / ``Order``).

Contract: API.md section "GET ``trading/secure/v5/update/{intAccount}`` — open
orders (the ``orders`` section).

No network access: the client is wired to an in-memory httpx MockTransport
(see conftest.MockDegiro / _fixtures.route_by_path).
"""

from __future__ import annotations

from .._fixtures import (
    DegiroError,
    PRODUCT_INFO_PAYLOAD,
    json_response,
    pytest,
    query_of,
    route_by_path,
)


# ---------------------------------------------------------------------------
# Fixtures / payloads
# ---------------------------------------------------------------------------


def _order_row(
    order_id: str,
    product_id: int,
    buysell: str,
    size: float,
    price: float,
    **extra,
) -> dict:
    """Build a raw ``order`` row (name/value-pair format, as v5/update)."""
    pairs = [
        {"isAdded": True, "name": "id", "value": order_id},
        {"isAdded": True, "name": "productId", "value": product_id},
        {"isAdded": True, "name": "buysell", "value": buysell},
        {"isAdded": True, "name": "size", "value": size},
        {"isAdded": True, "name": "price", "value": price},
    ]
    for name, value in extra.items():
        pairs.append({"isAdded": True, "name": name, "value": value})
    return {
        "id": order_id,
        "isAdded": True,
        "name": "order",
        "value": pairs,
    }


# The API.md example row (minimal field set) plus two rows carrying the full
# field set observed in the live capture documented in API.md.
ORDERS_PAYLOAD = {
    "orders": {
        "lastUpdated": 1652364513000,
        "name": "orders",
        "value": [
            _order_row(
                "52401b7d-00ed-4aed-979d-a2476e331b26", 255931, "B", 100.0, 24.7
            ),
            _order_row(
                "aaaaaaaa-0000-4aed-979d-a2476e331b27",
                1140761,
                "S",
                3,
                74.39,
                date="2026-12-01T09:15:00",
                product="FormFactor Inc",
                quantity=3,
                stopPrice=0,
                totalOrderValue=223.17,
                orderTypeId=0,
                orderType="LIMIT",
                orderTimeTypeId=1,
                orderTimeType="DAY",
                contractType=1,
                contractSize=1,
                currency="USD",
                isModifiable=True,
                isDeletable=True,
            ),
            _order_row(
                "bbbbbbbb-0000-4aed-979d-a2476e331b28",
                4629,
                "B",
                10,
                0,
                date="2026-12-02T14:30:00",
                stopPrice=11.05,
                totalOrderValue=0,
                orderTypeId=2,
                orderType="MARKET",
                orderTimeTypeId=3,
                orderTimeType="PERMANENT",
                currency="EUR",
                isModifiable=False,
                isDeletable=False,
            ),
        ],
        "isAdded": True,
    }
}

EMPTY_ORDERS_PAYLOAD = {
    "orders": {
        "lastUpdated": 1652364513000,
        "name": "orders",
        "value": [],
        "isAdded": True,
    }
}


# ---------------------------------------------------------------------------
# Request shape
# ---------------------------------------------------------------------------


class TestGetOpenOrdersRequest:
    async def test_uses_trading_service_path_auth_and_orders_param(
        self, mock_degiro
    ):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(ORDERS_PAYLOAD)})
        )
        client = mock.client()

        await client.get_open_orders()

        request = mock.requests[0]
        # Same endpoint and auth style as positions: ;jsessionid= in the PATH.
        assert request.url.path == (
            "/trading/secure/v5/update/11061182"
            ";jsessionid=7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3"
        )
        query = query_of(request)
        # orders=0 requests the full snapshot of the orders section.
        assert query["orders"] == ["0"]
        # No query-param auth (that form returns 401 on the trading service).
        assert "intAccount" not in query
        assert "sessionId" not in query


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


class TestGetOpenOrdersParsing:
    async def test_parses_all_order_fields(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(ORDERS_PAYLOAD)})
        )
        client = mock.client()

        orders = await client.get_open_orders()

        assert len(orders) == 3
        # The API.md example row (minimal field set).
        first = orders[0]
        assert first.id == "52401b7d-00ed-4aed-979d-a2476e331b26"
        assert first.product_id == 255931
        assert first.buysell == "B"
        assert first.size == 100.0
        assert first.price == 24.7
        # Full-field row.
        second = orders[1]
        assert second.id == "aaaaaaaa-0000-4aed-979d-a2476e331b27"
        assert second.product_id == 1140761
        assert second.date == "2026-12-01T09:15:00"
        assert second.product == "FormFactor Inc"
        assert second.buysell == "S"
        assert second.size == 3.0
        assert second.price == 74.39
        assert second.stop_price == 0.0
        assert second.total_order_value == 223.17
        assert second.order_type_id == 0
        assert second.order_type == "LIMIT"
        assert second.order_time_type_id == 1
        assert second.order_time_type == "DAY"
        assert second.currency == "USD"
        assert second.is_modifiable is True
        assert second.is_deletable is True
        # Market order row: price 0, stop price set, not modifiable.
        third = orders[2]
        assert third.buysell == "B"
        assert third.price == 0.0
        assert third.stop_price == 11.05
        assert third.order_type == "MARKET"
        assert third.order_time_type == "PERMANENT"
        assert third.is_modifiable is False
        assert third.is_deletable is False

    async def test_skips_valueless_pair_entries(self, mock_degiro):
        # Entries without a "value" key must be skipped when folding the row.
        row = _order_row("cccccccc-0000-4aed-979d-a2476e331b29", 42, "B", 5, 1.5)
        row["value"].append({"isAdded": True, "name": "stopPrice"})
        row["value"].append({"isAdded": True, "name": "product"})
        payload = {
            "orders": {
                "lastUpdated": 0,
                "name": "orders",
                "value": [row],
                "isAdded": True,
            }
        }
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(payload)})
        )
        client = mock.client()

        orders = await client.get_open_orders()

        assert len(orders) == 1
        order = orders[0]
        assert order.id == "cccccccc-0000-4aed-979d-a2476e331b29"
        assert order.product_id == 42
        # Valueless entries fall back to defaults instead of crashing.
        assert order.stop_price == 0.0
        assert order.product is None

    async def test_empty_orders_section_returns_empty_list(self, mock_degiro):
        mock = mock_degiro(
            route_by_path(
                {"v5/update/11061182": json_response(EMPTY_ORDERS_PAYLOAD)}
            )
        )
        client = mock.client()

        assert await client.get_open_orders() == []

    async def test_missing_orders_section_returns_empty_list(self, mock_degiro):
        # The envelope may omit the section entirely.
        mock = mock_degiro(route_by_path({"v5/update/11061182": json_response({})}))
        client = mock.client()

        assert await client.get_open_orders() == []


# ---------------------------------------------------------------------------
# Product info enrichment
# ---------------------------------------------------------------------------


class TestGetOpenOrdersWithProductInfo:
    async def test_attaches_product_info_when_requested(self, mock_degiro):
        routes = {
            "v5/update/11061182": json_response(ORDERS_PAYLOAD),
            "v1/products/info": json_response(PRODUCT_INFO_PAYLOAD),
        }
        mock = mock_degiro(route_by_path(routes))
        client = mock.client()

        orders = await client.get_open_orders(with_product_info=True)

        # Two requests: the orders snapshot, then the batched product lookup.
        assert len(mock.requests) == 2
        assert mock.requests[1].url.path == "/productsearch/secure/v1/products/info"
        by_id = {order.id: order for order in orders}
        # Known product ids get their metadata attached.
        assert by_id["aaaaaaaa-0000-4aed-979d-a2476e331b27"].product_info is not None
        assert (
            by_id["aaaaaaaa-0000-4aed-979d-a2476e331b27"].product_info.name
            == "FormFactor Inc"
        )
        assert by_id["bbbbbbbb-0000-4aed-979d-a2476e331b28"].product_info.symbol == "TKA"
        # Ids the service does not know stay None.
        assert by_id["52401b7d-00ed-4aed-979d-a2476e331b26"].product_info is None

    async def test_does_not_fetch_products_by_default(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/update/11061182": json_response(ORDERS_PAYLOAD)})
        )
        client = mock.client()

        orders = await client.get_open_orders()

        # Only the orders request is made; no product lookup.
        assert len(mock.requests) == 1
        assert all(order.product_info is None for order in orders)


# ---------------------------------------------------------------------------
# Session guard
# ---------------------------------------------------------------------------


class TestGetOpenOrdersSession:
    async def test_requires_session(self, mock_degiro):
        client = mock_degiro(lambda r: json_response({})).client()
        client.session = None

        with pytest.raises(DegiroError, match="Not logged in"):
            await client.get_open_orders()


# ---------------------------------------------------------------------------
# Order model parsing edge cases
# ---------------------------------------------------------------------------


class TestOrderModel:
    def test_from_dict_defaults_for_missing_optional_fields(self):
        from degiro_api.models import Order

        order = Order.from_dict(
            {
                "id": "52401b7d-00ed-4aed-979d-a2476e331b26",
                "productId": 255931,
                "buysell": "B",
                "size": 100.0,
                "price": 24.7,
            }
        )

        assert order.id == "52401b7d-00ed-4aed-979d-a2476e331b26"
        assert order.product_id == 255931
        assert order.buysell == "B"
        assert order.size == 100.0
        assert order.price == 24.7
        # Missing optional fields fall back to sensible defaults.
        assert order.date == ""
        assert order.product is None
        assert order.stop_price == 0.0
        assert order.total_order_value == 0.0
        assert order.order_type_id == 0
        assert order.order_type == ""
        assert order.order_time_type_id == 0
        assert order.order_time_type == ""
        assert order.currency == ""
        assert order.is_modifiable is False
        assert order.is_deletable is False

    def test_from_dict_keeps_raw_payload(self):
        from degiro_api.models import Order

        raw = {
            "id": "52401b7d-00ed-4aed-979d-a2476e331b26",
            "productId": 255931,
            "buysell": "B",
            "size": 100.0,
            "price": 24.7,
            "unknownField": "kept",
        }
        order = Order.from_dict(raw)

        # The raw dict is preserved for fields the model does not expose.
        assert order.raw == raw
        assert order.raw["unknownField"] == "kept"

    def test_from_dict_handles_null_numeric_fields(self):
        from degiro_api.models import Order

        order = Order.from_dict(
            {
                "id": "x",
                "productId": None,
                "buysell": "S",
                "size": None,
                "price": None,
                "stopPrice": None,
                "totalOrderValue": None,
            }
        )

        # Defensive parsing: nulls become defaults, not crashes.
        assert order.product_id == 0
        assert order.size == 0.0
        assert order.price == 0.0
        assert order.stop_price == 0.0
        assert order.total_order_value == 0.0