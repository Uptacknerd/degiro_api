"""Tests for the portfolio mixin/client behavior."""

from .._fixtures import (
    ACCOUNT_INFO_PAYLOAD,
    PORTFOLIO_VALUE_PAYLOAD,
    POSITIONS_PAYLOAD,
    PRODUCT_INFO_PAYLOAD,
    DegiroError,
    PortfolioValuePoint,
    Position,
    json_response,
    make_session,
    pytest,
    query_of,
    route_by_path,
)


class TestGetPortfolios:
    async def test_returns_single_portfolio_with_session_int_account(
        self, mock_degiro
    ):
        mock = mock_degiro(
            route_by_path({"v5/account/info/11061182": json_response(ACCOUNT_INFO_PAYLOAD)})
        )
        client = mock.client()

        portfolios = await client.get_portfolios()

        assert isinstance(portfolios, list)
        assert len(portfolios) == 1
        entry = portfolios[0]
        # The identifier must be the session's intAccount, exposed under a
        # stable attribute name.
        assert entry.int_account == "11061182"
        # Best-effort metadata from get_account_info.
        assert entry.base_currency == "EUR"

    async def test_account_info_failure_is_best_effort(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v5/account/info/11061182": json_response({}, 500)})
        )
        client = mock.client()

        portfolios = await client.get_portfolios()

        # The portfolio entry is still returned even when the account-info
        # fetch fails; only the optional metadata is missing.
        assert isinstance(portfolios, list)
        assert len(portfolios) == 1
        assert portfolios[0].int_account == "11061182"
        assert portfolios[0].base_currency is None

    async def test_requires_session(self, mock_degiro):
        client = mock_degiro(lambda _r: json_response({})).client()
        client.session = None

        with pytest.raises(DegiroError, match="Not logged in"):
            await client.get_portfolios()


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
        assert products["1140761"].exchange_id == "XNAS"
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
