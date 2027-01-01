"""Tests for the cash mixin/client behavior."""

from .._fixtures import (
    ACCOUNT_INFO_PAYLOAD,
    CASH_MOVEMENTS_PAYLOAD,
    CashMovement,
    CashOverview,
    date,
    json_response,
    pytest,
    query_of,
    route_by_path,
)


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


class TestGetCashFlows:
    async def test_filters_cash_transactions_with_change(self, mock_degiro):
        payload = {
            "data": {
                "cashMovements": [
                    {
                        "id": 1,
                        "type": "CASH_TRANSACTION",
                        "currency": "EUR",
                        "date": "2026-10-04T00:00:00",
                        "valueDate": "2026-10-04T00:00:00",
                        "description": "Deposit",
                        "change": 100.0,
                        "balance": {"total": 100.0},
                    },
                    {
                        "id": 2,
                        "type": "CASH_TRANSACTION",
                        "currency": "EUR",
                        "date": "2026-09-01T00:00:00",
                        "valueDate": "2026-09-01T00:00:00",
                        "description": "Withdrawal",
                        "change": -50.0,
                        "balance": {"total": 50.0},
                    },
                    {
                        "id": 3,
                        "type": "FLATEX_CASH_SWEEP",
                        "currency": "EUR",
                        "date": "2026-08-01T00:00:00",
                        "valueDate": "2026-08-01T00:00:00",
                        "description": "Sweep",
                        "balance": {"total": 50.0},
                    },
                    {
                        "id": 4,
                        "type": "CASH_TRANSACTION",
                        "currency": "EUR",
                        "date": "2026-07-01T00:00:00",
                        "valueDate": "2026-07-01T00:00:00",
                        "description": "Interest",
                        "balance": {"total": 50.0},
                    },
                ]
            }
        }
        mock = mock_degiro(
            route_by_path({"v6/accountoverview": json_response(payload)})
        )
        client = mock.client()
        flows = await client.get_cash_flows(
            from_date=date(2026, 1, 1), to_date=date(2026, 12, 31)
        )
        # Only CASH_TRANSACTION with non-None change.
        assert len(flows) == 2
        assert flows[0].id == 1  # newest first
        assert flows[0].change == 100.0
        assert flows[1].id == 2
        assert flows[1].change == -50.0

    async def test_empty_when_no_cash_flows(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v6/accountoverview": json_response({"data": {}})})
        )
        client = mock.client()
        flows = await client.get_cash_flows()
        assert flows == []

    async def test_excludes_sweeps(self, mock_degiro):
        payload = {
            "data": {
                "cashMovements": [
                    {
                        "id": 1,
                        "type": "FLATEX_CASH_SWEEP",
                        "currency": "EUR",
                        "date": "2026-01-01T00:00:00",
                        "valueDate": "2026-01-01T00:00:00",
                        "description": "Sweep",
                        "balance": {"total": 10.0},
                    }
                ]
            }
        }
        mock = mock_degiro(
            route_by_path({"v6/accountoverview": json_response(payload)})
        )
        client = mock.client()
        flows = await client.get_cash_flows()
        assert flows == []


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
