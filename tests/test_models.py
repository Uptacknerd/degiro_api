"""Unit tests for the data models (parsing of real API payloads)."""

from __future__ import annotations

from degiro_api.models import (
    AccountInfo,
    CashBalance,
    CashFundParticipation,
    CashMovement,
    CashOverview,
    PortfolioValuePoint,
    Position,
    ProductInfo,
    Session,
    Transaction,
    TransactionType,
)

from ._fixtures import _tx


class TestSession:
    def test_auth_params(self):
        s = Session(
            int_account="123",
            session_id="abc",
            username="u",
            device_id="d",
        )
        assert s.auth_params == {"intAccount": "123", "sessionId": "abc"}


class TestAccountInfo:
    def test_from_dict_full(self):
        data = {
            "clientId": 1240222,
            "baseCurrency": "EUR",
            "marginType": "SPENDING_LIMIT",
            "currencyPairs": {
                "EURUSD": {"id": 1, "price": "1.0969"},
                "EURXXX": {"id": 2, "price": "1.0000"},
            },
            "cashFunds": {
                "EUR": [
                    {"id": 10, "name": "Fund", "productIds": [1], "flatex": True}
                ]
            },
        }
        info = AccountInfo.from_dict(data)
        assert info.client_id == 1240222
        assert info.base_currency == "EUR"
        assert info.margin_type == "SPENDING_LIMIT"
        assert info.currency_pairs["EURUSD"]["price"] == "1.0969"
        assert info.cash_funds["EUR"][0]["id"] == 10
        assert info.raw is data

    def test_from_dict_empty(self):
        info = AccountInfo.from_dict({})
        assert info.client_id == 0
        assert info.base_currency == ""
        assert info.margin_type == ""
        assert info.currency_pairs == {}
        assert info.cash_funds == {}

    def test_convert_to_base_currency(self):
        info = AccountInfo(
            client_id=1,
            base_currency="EUR",
            margin_type="MARGIN",
            currency_pairs={
                "USDEUR": {"price": "0.9"},
                "EURGBP": {"price": "0.8"},
            },
        )

        assert info.convert_to_base(10, "EUR") == 10
        assert info.convert_to_base(10, "USD") == 9
        assert info.convert_to_base(10, "GBP") == 12.5
        assert info.convert_to_base(10, "CHF") is None
        assert info.convert_from_base(10, "EUR") == 10
        assert info.convert_from_base(10, "USD") == 10 / 0.9
        assert info.convert_from_base(10, "GBP") == 8
        assert info.convert_from_base(10, "CHF") is None


class TestPortfolioValuePoint:
    def test_fields(self):
        p = PortfolioValuePoint(date="2026-11-26", value=0.11)
        assert p.date == "2026-11-26"
        assert p.value == 0.11


def _row(pairs: list[tuple[str, object]]) -> dict:
    """Build a raw ``positionrow`` object from (name, value) pairs."""
    return {
        "id": "1140761",
        "isAdded": True,
        "name": "positionrow",
        "value": [{"name": n, "value": v} for n, v in pairs],
    }


class TestPosition:
    def test_from_row_product(self):
        row = _row(
            [
                ("id", "1140761"),
                ("positionType", "PRODUCT"),
                ("size", 3),
                ("price", 74.39),
                ("value", 204.066648),
                ("accruedInterest", None),
                ("plBase", {"EUR": -266.24}),
                ("todayPlBase", {"EUR": -204.066648}),
                ("portfolioValueCorrection", 0),
                ("breakEvenPrice", 101.32),
                ("averageFxRate", 0.8693255),
                ("realizedProductPl", -1.99982102),
                ("realizedFxPl", 0),
                ("todayRealizedProductPl", 0),
                ("todayRealizedFxPl", 0),
            ]
        )
        p = Position.from_row(row)
        assert p.id == "1140761"
        assert p.position_type == "PRODUCT"
        assert p.size == 3.0
        assert p.price == 74.39
        assert p.value == 204.066648
        assert p.accrued_interest is None
        assert p.pl_base == {"EUR": -266.24}
        assert p.today_pl_base == {"EUR": -204.066648}
        assert p.break_even_price == 101.32
        assert p.average_fx_rate == 0.8693255
        assert p.realized_product_pl == -1.99982102
        assert p.is_active is True

    def test_unrealized_pl_subtracts_realized_pl_from_total(self):
        p = Position.from_row(
            _row(
                [
                    ("positionType", "PRODUCT"),
                    ("size", 18),
                    ("value", 102.24),
                    ("plBase", {"EUR": -103.07}),
                    ("realizedProductPl", 1.0),
                    ("realizedFxPl", 0.15),
                ]
            )
        )

        assert round(p.unrealized_pl_base, 2) == -1.98

    def test_closed_position_has_no_unrealized_pl(self):
        p = Position.from_row(
            _row(
                [
                    ("positionType", "PRODUCT"),
                    ("size", 0),
                    ("value", 0),
                    ("plBase", {"EUR": 4.0}),
                ]
            )
        )

        assert p.unrealized_pl_base == 0

    def test_from_row_cash_with_accrued_interest(self):
        row = _row(
            [
                ("id", "5173554"),
                ("positionType", "CASH"),
                ("size", 540.82),
                ("price", 1),
                ("value", 540.82),
                ("accruedInterest", 1.5),
                ("plBase", {"EUR": 0}),
                ("todayPlBase", {"EUR": 0}),
                ("portfolioValueCorrection", 0),
                ("breakEvenPrice", 0),
                ("averageFxRate", 1),
                ("realizedProductPl", 0),
                ("realizedFxPl", 0),
                ("todayRealizedProductPl", 0),
                ("todayRealizedFxPl", 0),
            ]
        )
        p = Position.from_row(row)
        assert p.position_type == "CASH"
        assert p.accrued_interest == 1.5
        assert p.is_active is True

    def test_from_row_closed_position(self):
        row = _row(
            [
                ("id", "4629"),
                ("positionType", "PRODUCT"),
                ("size", 0),
                ("price", 11.065),
                ("value", 0),
                ("accruedInterest", None),
                ("plBase", {"EUR": 50.54}),
                ("todayPlBase", {"EUR": 0}),
                ("portfolioValueCorrection", 0),
                ("breakEvenPrice", 10.2),
                ("averageFxRate", 1),
                ("realizedProductPl", 50.54),
                ("realizedFxPl", 0),
                ("todayRealizedProductPl", 0),
                ("todayRealizedFxPl", 0),
            ]
        )
        p = Position.from_row(row)
        assert p.size == 0.0
        assert p.is_active is False

    def test_from_row_missing_fields_default(self):
        # A row with only the mandatory-ish fields still parses.
        row = _row([("id", "1"), ("positionType", "PRODUCT"), ("size", 2)])
        p = Position.from_row(row)
        assert p.id == "1"
        assert p.size == 2.0
        assert p.price == 0.0
        assert p.value == 0.0
        assert p.accrued_interest is None
        assert p.pl_base == {}
        assert p.average_fx_rate == 0.0

    def test_from_row_ignores_fields_without_values(self):
        row = _row([("id", "1"), ("positionType", "PRODUCT"), ("size", 2)])
        row["value"].append({"name": "removedField", "isAdded": False})

        p = Position.from_row(row)

        assert p.id == "1"
        assert p.position_type == "PRODUCT"
        assert p.size == 2.0

    def test_from_row_empty(self):
        p = Position.from_row({"value": []})
        assert p.id == ""
        assert p.position_type == ""
        assert p.size == 0.0
        assert p.is_active is False

    def test_product_defaults_to_none(self):
        row = _row([("id", "1"), ("positionType", "PRODUCT"), ("size", 2)])
        p = Position.from_row(row)
        assert p.product is None


class TestProductInfo:
    def test_from_dict_full(self):
        data = {
            "id": "1140761",
            "name": "FormFactor Inc",
            "isin": "US3463751087",
            "symbol": "FORM",
            "currency": "USD",
            "category": "D",
            "productTypeId": 1,
            "contractSize": 1,
            "active": True,
            "tradable": True,
            "exchangeId": "some-exchange",
            "closePrice": "74.39",
        }
        p = ProductInfo.from_dict(data)
        assert p.id == "1140761"
        assert p.name == "FormFactor Inc"
        assert p.isin == "US3463751087"
        assert p.symbol == "FORM"
        assert p.currency == "USD"
        assert p.category == "D"
        assert p.product_type_id == 1
        assert p.contract_size == 1.0
        assert p.active is True
        assert p.exchange_id == "some-exchange"

    def test_from_dict_missing_fields_default(self):
        p = ProductInfo.from_dict({"id": "4629", "name": "thyssenkrupp AG"})
        assert p.id == "4629"
        assert p.name == "thyssenkrupp AG"
        assert p.isin == ""
        assert p.symbol == ""
        assert p.currency == ""
        assert p.category == ""
        assert p.product_type_id == 0
        assert p.contract_size == 0.0
        assert p.active is False
        assert p.exchange_id is None

    def test_from_dict_empty(self):
        p = ProductInfo.from_dict({})
        assert p.id == ""
        assert p.name == ""
        assert p.active is False


class TestCashBalance:
    def test_from_dict_with_fund(self):
        data = {
            "total": 0.11,
            "flatexCash": 0.11,
            "unsettledCash": 0,
            "cashFund": [{"id": 7, "participation": 1.5, "price": 100.25}],
        }
        b = CashBalance.from_dict(data)
        assert b.total == 0.11
        assert b.flatex_cash == 0.11
        assert b.unsettled_cash == 0.0
        assert b.cash_fund == [
            CashFundParticipation(id=7, participation=1.5, price=100.25)
        ]

    def test_from_dict_missing_fund(self):
        b = CashBalance.from_dict({"total": 5})
        assert b.total == 5.0
        assert b.flatex_cash == 0.0
        assert b.unsettled_cash == 0.0
        assert b.cash_fund == []

    def test_from_dict_empty(self):
        b = CashBalance.from_dict({})
        assert b.total == 0.0
        assert b.cash_fund == []


class TestCashMovement:
    def test_from_dict_with_change(self):
        data = {
            "id": 42,
            "type": "CASH_TRANSACTION",
            "currency": "EUR",
            "date": "2026-10-04T00:00:00",
            "valueDate": "2026-10-04T00:00:00",
            "description": "Flatex Interest Income",
            "change": 0.01,
            "balance": {"total": 0.11, "flatexCash": 0.11, "unsettledCash": 0},
        }
        m = CashMovement.from_dict(data)
        assert m.id == 42
        assert m.type == "CASH_TRANSACTION"
        assert m.currency == "EUR"
        assert m.date == "2026-10-04T00:00:00"
        assert m.description == "Flatex Interest Income"
        assert m.change == 0.01
        assert m.balance.total == 0.11

    def test_from_dict_without_change(self):
        # Some movements (e.g. FLATEX_CASH_SWEEP) carry no "change" field.
        data = {
            "id": 43,
            "type": "FLATEX_CASH_SWEEP",
            "currency": "EUR",
            "date": "2026-09-01T00:00:00",
            "valueDate": "2026-09-01T00:00:00",
            "description": "Sweep",
            "balance": {"total": 0.10},
        }
        m = CashMovement.from_dict(data)
        assert m.change is None
        assert m.balance.total == 0.10

    def test_from_dict_empty(self):
        m = CashMovement.from_dict({})
        assert m.id == 0
        assert m.change is None
        assert m.balance.total == 0.0


class TestCashOverview:
    def test_defaults(self):
        o = CashOverview(balances={}, total_in_base=0.0, base_currency="EUR")
        assert o.as_of == ""


class TestTransactionModel:
    def test_from_dict_full(self):
        raw = _tx(100, 0, "B", 25564041, 2, 197.53, -395.06, "2026-01-05T15:30:00+01:00")
        t = Transaction.from_dict(raw)
        assert t.id == 100
        assert t.transaction_type_id == 0
        assert t.buy_sell == "B"
        assert t.product_id == 25564041
        assert t.quantity == 2.0
        assert t.price == 197.53
        assert t.total == -395.06
        assert t.fee_in_base_currency == -2.0
        assert t.is_buy is True
        assert t.is_sell is False

    def test_from_dict_sell(self):
        raw = _tx(200, 0, "S", 331821, -1, 947.24, 947.24, "2026-01-05T18:04:48+01:00")
        t = Transaction.from_dict(raw)
        assert t.is_sell is True
        assert t.quantity == -1.0

    def test_from_dict_minimal(self):
        t = Transaction.from_dict({})
        assert t.id == 0
        assert t.transaction_type_id == 0
        assert t.buy_sell == ""
        assert t.quantity == 0.0


class TestTransactionType:
    def test_is_dividend(self):
        assert TransactionType.is_dividend(100) is True  # STOCK_DIVIDEND
        assert TransactionType.is_dividend(107) is True  # OPTIONAL_DIVIDEND
        assert TransactionType.is_dividend(114) is True  # SCRIP_DIVIDEND
        assert TransactionType.is_dividend(0) is False
        assert TransactionType.is_dividend(101) is False  # STOCK_SPLIT

    def test_is_corporate_action(self):
        assert TransactionType.is_corporate_action(100) is True
        assert TransactionType.is_corporate_action(116) is True
        assert TransactionType.is_corporate_action(99) is False
        assert TransactionType.is_corporate_action(117) is False

    def test_is_transfer(self):
        assert TransactionType.is_transfer(200) is True
        assert TransactionType.is_transfer(299) is True
        assert TransactionType.is_transfer(199) is False
        assert TransactionType.is_transfer(300) is False

