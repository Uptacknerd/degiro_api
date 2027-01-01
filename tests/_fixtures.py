"""Shared mocked responses and helpers for API tests."""

# ruff: noqa: PLC0414 - explicit reexports are part of the test fixture API

from __future__ import annotations

import json as json
from collections.abc import Callable
from datetime import date as date
from urllib.parse import parse_qs

import httpx as httpx
import pytest as pytest
from degiro_api.client import DegiroClient as DegiroClient
from degiro_api.exceptions import DegiroError as DegiroError
from degiro_api.exceptions import InAppTotpDeclinedError as InAppTotpDeclinedError
from degiro_api.exceptions import InAppTotpRequiredError as InAppTotpRequiredError
from degiro_api.exceptions import LoginError as LoginError
from degiro_api.exceptions import SessionExpiredError as SessionExpiredError
from degiro_api.exceptions import SmsRequiredError as SmsRequiredError
from degiro_api.exceptions import TotpRequiredError as TotpRequiredError
from degiro_api.models import AccountInfo as AccountInfo
from degiro_api.models import CashMovement as CashMovement
from degiro_api.models import CashOverview as CashOverview
from degiro_api.models import Exchange as Exchange
from degiro_api.models import PortfolioValuePoint as PortfolioValuePoint
from degiro_api.models import Position as Position
from degiro_api.models import ProductInfo as ProductInfo
from degiro_api.models import Transaction as Transaction
from degiro_api.models import TransactionType as TransactionType

from .conftest import json_response as json_response
from .conftest import make_session as make_session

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
        "exchangeId": "XNAS",
    }


PRODUCT_INFO_PAYLOAD = {
    "data": {
        "1140761": _product("1140761", "FormFactor Inc", "US3463751087", "FORM", "USD"),
        "4629": _product("4629", "thyssenkrupp AG", "DE0007500001", "TKA", "EUR"),
    }
}

DICTIONARY_PAYLOAD = {
    "exchanges": [
        {
            "id": 710,
            "name": "Euronext Paris",
            "code": "XPAR",
            "micCode": "XPAR",
            "hiqAbbr": "EPA",
            "city": "Paris",
            "country": "FR",
        },
        {
            "id": 194,
            "name": "Xetra",
            "code": "XETR",
            "micCode": "XETR",
            "hiqAbbr": "XET",
            "city": "Frankfurt",
            "country": "DE",
        },
    ]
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


def _tx(
    tx_id: int,
    tx_type: int,
    bs: str,
    product_id: int,
    qty: float,
    price: float,
    total: float,
    date: str,
) -> dict:
    return {
        "id": tx_id,
        "date": date,
        "transactionTypeId": tx_type,
        "buysell": bs,
        "productId": product_id,
        "quantity": qty,
        "price": price,
        "total": total,
        "totalInBaseCurrency": total * 1.1,
        "feeInBaseCurrency": -2,
        "autoFxFeeInBaseCurrency": -0.5,
        "totalFeesInBaseCurrency": -2.5,
        "totalPlusFeeInBaseCurrency": total * 1.1 - 2,
        "totalPlusAllFeesInBaseCurrency": total * 1.1 - 2.5,
        "fxRate": 1.1,
        "tradingVenue": "XNYS",
        "counterParty": "MK",
        "executingEntityId": "ENT123",
        "orderTypeId": 0,
        "transfered": False,
    }


TRANSACTIONS_PAYLOAD = {
    "data": {
        "0": _tx(100, 0, "B", 25564041, 2, 197.53, -395.06, "2026-01-05T15:30:00+01:00"),
        "1": _tx(200, 0, "S", 331821, -1, 947.24, 947.24, "2026-01-05T18:04:48+01:00"),
        "2": _tx(300, 100, "S", 867106, 0, 0, 0, "2026-06-25T00:00:00+02:00"),
        "3": _tx(400, 107, "S", 6840570, -4, 91.43, 365.72, "2026-08-11T00:00:00+02:00"),
        "4": _tx(500, 202, "B", 109359182, 1, 0, 0, "2026-10-28T00:00:00+01:00"),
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
