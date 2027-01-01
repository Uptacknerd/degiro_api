"""Tests for the transactions mixin/client behavior."""

from .._fixtures import (
    TRANSACTIONS_PAYLOAD,
    DegiroError,
    Transaction,
    TransactionType,
    _tx,
    date,
    json_response,
    pytest,
    query_of,
    route_by_path,
)


class TestGetTransactions:
    async def test_parses_all_transactions(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(TRANSACTIONS_PAYLOAD)})
        )
        client = mock.client()
        txs = await client.get_transactions(
            from_date=date(2026, 1, 1), to_date=date(2026, 12, 2)
        )
        assert len(txs) == 5
        assert all(isinstance(t, Transaction) for t in txs)
        # Sorted newest first.
        assert txs[0].id == 500
        assert txs[-1].id in (100, 200)  # both Jan 5

    async def test_filters_by_type_ids(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(TRANSACTIONS_PAYLOAD)})
        )
        client = mock.client()
        txs = await client.get_transactions(
            from_date=date(2026, 1, 1),
            to_date=date(2026, 12, 2),
            transaction_type_ids=[TransactionType.DEFAULT],
        )
        assert len(txs) == 2
        assert all(t.transaction_type_id == 0 for t in txs)

    async def test_empty_response(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response({"data": {}})})
        )
        client = mock.client()
        txs = await client.get_transactions()
        assert txs == []

    async def test_date_params_formatted_DD_MM_YYYY(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response({"data": {}})})
        )
        client = mock.client()
        await client.get_transactions(
            from_date=date(2026, 3, 15), to_date=date(2026, 11, 30)
        )
        query = query_of(mock.requests[0])
        assert query["fromDate"] == ["15/03/2026"]
        assert query["toDate"] == ["30/11/2026"]

    async def test_groupTransactionsByOrder_false(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response({"data": {}})})
        )
        client = mock.client()
        await client.get_transactions()
        query = query_of(mock.requests[0])
        assert query["groupTransactionsByOrder"] == ["false"]

    async def test_uses_reporting_url_and_query_auth(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response({"data": {}})})
        )
        client = mock.client()
        await client.get_transactions()
        request = mock.requests[0]
        assert request.url.path == "/portfolio-reports/secure/v4/transactions"
        query = query_of(request)
        assert query["intAccount"] == ["11061182"]
        assert "sessionId" in query


class TestGetTrades:
    async def test_returns_only_default_trades(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(TRANSACTIONS_PAYLOAD)})
        )
        client = mock.client()
        trades = await client.get_trades(
            from_date=date(2026, 1, 1), to_date=date(2026, 12, 2)
        )
        assert len(trades) == 2
        assert all(t.transaction_type_id == TransactionType.DEFAULT for t in trades)

    async def test_accepts_list_response(self, mock_degiro):
        payload = {
            "data": list(TRANSACTIONS_PAYLOAD["data"].values()),
        }
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(payload)})
        )
        client = mock.client()

        trades = await client.get_trades(
            from_date=date(2026, 1, 1), to_date=date(2026, 12, 2)
        )

        assert len(trades) == 2
        assert all(t.transaction_type_id == TransactionType.DEFAULT for t in trades)

    async def test_rejects_unexpected_response_shape(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response({"data": "invalid"})})
        )
        client = mock.client()

        with pytest.raises(DegiroError, match="transactions response"):
            await client.get_trades(
                from_date=date(2026, 1, 1), to_date=date(2026, 12, 2)
            )

    async def test_buy_sell_properties(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(TRANSACTIONS_PAYLOAD)})
        )
        client = mock.client()
        trades = await client.get_trades(
            from_date=date(2026, 1, 1), to_date=date(2026, 12, 2)
        )
        by_id = {t.id: t for t in trades}
        assert by_id[100].is_buy is True
        assert by_id[100].is_sell is False
        assert by_id[200].is_buy is False
        assert by_id[200].is_sell is True


class TestGetDividends:
    async def test_returns_dividend_types_only(self, mock_degiro):
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(TRANSACTIONS_PAYLOAD)})
        )
        client = mock.client()
        divs = await client.get_dividends(
            from_date=date(2026, 1, 1), to_date=date(2026, 12, 2)
        )
        assert len(divs) == 2
        assert divs[0].transaction_type_id == TransactionType.OPTIONAL_DIVIDEND
        assert divs[1].transaction_type_id == TransactionType.STOCK_DIVIDEND

    async def test_empty_when_no_dividends(self, mock_degiro):
        payload = {
            "data": {
                "0": _tx(100, 0, "B", 1, 2, 10, -20, "2026-01-01T00:00:00+01:00"),
            }
        }
        mock = mock_degiro(
            route_by_path({"v4/transactions": json_response(payload)})
        )
        client = mock.client()
        divs = await client.get_dividends()
        assert divs == []
