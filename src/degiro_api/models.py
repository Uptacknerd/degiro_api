"""Data models for degiro_api."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Session:
    """An authenticated Degiro session.

    Attributes:
        int_account: The internal account id (``intAccount``). Used as a query
            parameter on every authenticated endpoint.
        session_id: The session id (``sessionId``). Used as a query parameter
            on every authenticated endpoint.
        username: The username used to log in.
        device_id: The device id (UUID) associated with this login.
        user_tokens: Long-lived tokens returned by the server (``userTokens``).
            Persist these to skip the device pass-code step on next login.
        raw: The full JSON body of the login response.
    """

    int_account: str
    session_id: str
    username: str
    device_id: str
    user_tokens: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def auth_params(self) -> dict[str, str]:
        """Query parameters required by authenticated endpoints."""
        return {"intAccount": self.int_account, "sessionId": self.session_id}


@dataclass
class LoginResult:
    """Result of a successful login.

    Attributes:
        session: The authenticated session.
        users: The list of account persons (``users``) returned by the server.
            A joint account may contain several persons.
    """

    session: Session
    users: list[dict[str, Any]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Portfolio / cash models
# ---------------------------------------------------------------------------
@dataclass
class AccountInfo:
    """Account metadata (no balances).

    Attributes:
        client_id: The Degiro client id.
        base_currency: The account's base currency (e.g. ``"EUR"``).
        margin_type: ``"SPENDING_LIMIT"`` or ``"MARGIN"``.
        currency_pairs: FX rates keyed by pair code (e.g. ``"EURUSD"``),
            each ``{"id": int, "price": str}``.
        cash_funds: Available cash funds per currency.
        raw: The full JSON body of the ``account/info`` response.
    """

    client_id: int
    base_currency: str
    margin_type: str
    currency_pairs: dict[str, dict[str, Any]] = field(default_factory=dict)
    cash_funds: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AccountInfo":
        return cls(
            client_id=int(data.get("clientId", 0)),
            base_currency=str(data.get("baseCurrency", "")),
            margin_type=str(data.get("marginType", "")),
            currency_pairs=data.get("currencyPairs", {}) or {},
            cash_funds=data.get("cashFunds", {}) or {},
            raw=data,
        )


@dataclass
class PortfolioValuePoint:
    """One point of the total-account-value time series.

    Attributes:
        date: ISO date (``YYYY-MM-DD``).
        value: Total account value in the base currency.
    """

    date: str
    value: float


# ---------------------------------------------------------------------------
# Positions (trading/secure/v5/update/{intAccount})
# ---------------------------------------------------------------------------


def _pairs_to_dict(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    """Fold a list of ``{"name": ..., "value": ...}`` pairs into a dict.

    The ``v5/update`` endpoint carries each position row's fields as a list of
    name/value pairs rather than a flat object, so they must be folded before
    they can be read by name.
    """
    return {p["name"]: p["value"] for p in pairs if "value" in p}


@dataclass
class Position:
    """A single portfolio position (product or cash).

    Parsed from one row of ``portfolio.value`` in the ``v5/update`` response.
    The row's fields arrive as a list of ``{name, value}`` pairs (see
    :func:`_pairs_to_dict`); :meth:`from_row` folds them and builds the model.

    ``size == 0`` marks a closed/flat position (history); current holdings are
    the rows with ``size != 0``. The row carries no product name/ticker/ISIN —
    those are resolved from ``id`` via the productsearch service.

    Attributes:
        id: Product id (key into the productsearch service).
        position_type: ``"PRODUCT"`` or ``"CASH"``.
        size: Units held (0 = closed/flat).
        price: Current price in the position currency.
        value: Market value in the base currency.
        accrued_interest: Accrued interest (cash positions), or ``None``.
        pl_base: Total P/L per base currency, e.g. ``{"EUR": -266.24}``.
        today_pl_base: Today's P/L per base currency.
        portfolio_value_correction: Value correction (usually 0).
        break_even_price: Break-even price in the position currency.
        average_fx_rate: Average FX rate applied (1 for base currency).
        realized_product_pl: Realized product P/L.
        realized_fx_pl: Realized FX P/L.
        today_realized_product_pl: Today's realized product P/L.
        today_realized_fx_pl: Today's realized FX P/L.
        product: Resolved product metadata (name/ticker/ISIN) when the
            position was enriched via the productsearch service, else
            ``None``.
    """

    id: str
    position_type: str
    size: float
    price: float
    value: float
    accrued_interest: float | None
    pl_base: dict[str, float]
    today_pl_base: dict[str, float]
    portfolio_value_correction: float
    break_even_price: float
    average_fx_rate: float
    realized_product_pl: float
    realized_fx_pl: float
    today_realized_product_pl: float
    today_realized_fx_pl: float
    product: "ProductInfo | None" = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Position":
        """Build a :class:`Position` from a raw ``positionrow`` object."""
        fields = _pairs_to_dict(row.get("value", []))
        return cls(
            id=str(fields.get("id", "")),
            position_type=str(fields.get("positionType", "")),
            size=float(fields.get("size", 0) or 0),
            price=float(fields.get("price", 0) or 0),
            value=float(fields.get("value", 0) or 0),
            accrued_interest=(
                float(fields["accruedInterest"])
                if fields.get("accruedInterest") is not None
                else None
            ),
            pl_base=dict(fields.get("plBase") or {}),
            today_pl_base=dict(fields.get("todayPlBase") or {}),
            portfolio_value_correction=float(
                fields.get("portfolioValueCorrection", 0) or 0
            ),
            break_even_price=float(fields.get("breakEvenPrice", 0) or 0),
            average_fx_rate=float(fields.get("averageFxRate", 0) or 0),
            realized_product_pl=float(fields.get("realizedProductPl", 0) or 0),
            realized_fx_pl=float(fields.get("realizedFxPl", 0) or 0),
            today_realized_product_pl=float(
                fields.get("todayRealizedProductPl", 0) or 0
            ),
            today_realized_fx_pl=float(fields.get("todayRealizedFxPl", 0) or 0),
        )

    @property
    def is_active(self) -> bool:
        """True if the position is currently held (``size != 0``)."""
        return self.size != 0


@dataclass
class ProductInfo:
    """Metadata for a single product, from the productsearch service.

    Parsed from one entry of the ``data`` object in the
    ``productsearch/secure/v1/products/info`` response, keyed by product id.
    The positions endpoint only carries the product ``id``; this model
    resolves it to a human-readable name, ticker and ISIN.

    Attributes:
        id: Product id (string).
        name: Display name (e.g. ``"FormFactor Inc"``).
        isin: International Securities Identification Number.
        symbol: Ticker symbol (e.g. ``"FORM"``).
        currency: Trading currency of the product (e.g. ``"USD"``).
        category: Degiro product category code (e.g. ``"D"``, ``"C"``).
        product_type_id: Degiro product type id.
        contract_size: Contract size (1 for most stocks/ETFs).
        active: Whether the product is currently tradable/active.
    """

    id: str
    name: str
    isin: str
    symbol: str
    currency: str
    category: str
    product_type_id: int
    contract_size: float
    active: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProductInfo":
        """Build a :class:`ProductInfo` from a raw product object."""
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            isin=str(data.get("isin", "")),
            symbol=str(data.get("symbol", "")),
            currency=str(data.get("currency", "")),
            category=str(data.get("category", "")),
            product_type_id=int(data.get("productTypeId", 0) or 0),
            contract_size=float(data.get("contractSize", 0) or 0),
            active=bool(data.get("active", False)),
        )


@dataclass
class CashFundParticipation:
    """A participation in a cash fund (swept idle cash).

    Attributes:
        id: The fund product id.
        participation: Number of fund units held.
        price: Price per unit.
    """

    id: int
    participation: float
    price: float


@dataclass
class CashBalance:
    """A per-currency cash snapshot (the running balance after a movement).

    Attributes:
        total: Total cash in this currency (available / "free" cash).
        flatex_cash: Cash held at the Flatex bank.
        unsettled_cash: Cash from trades not yet settled.
        cash_fund: Participations in cash funds.
    """

    total: float
    flatex_cash: float
    unsettled_cash: float
    cash_fund: list[CashFundParticipation] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CashBalance":
        fund = [
            CashFundParticipation(
                id=int(f.get("id", 0)),
                participation=float(f.get("participation", 0.0)),
                price=float(f.get("price", 0.0)),
            )
            for f in (data.get("cashFund") or [])
        ]
        return cls(
            total=float(data.get("total", 0.0)),
            flatex_cash=float(data.get("flatexCash", 0.0)),
            unsettled_cash=float(data.get("unsettledCash", 0.0)),
            cash_fund=fund,
        )


@dataclass
class CashMovement:
    """A single cash movement with the resulting per-currency balance.

    Attributes:
        id: Movement id.
        type: ``"CASH_TRANSACTION"`` or ``"FLATEX_CASH_SWEEP"``.
        currency: ISO currency code (e.g. ``"EUR"``).
        date: Movement date (ISO 8601).
        value_date: Settlement date (ISO 8601).
        description: Human-readable description.
        change: The amount changed (may be absent for some movements).
        balance: The running per-currency balance *after* this movement.
    """

    id: int
    type: str
    currency: str
    date: str
    value_date: str
    description: str
    change: float | None
    balance: CashBalance

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CashMovement":
        change = data.get("change")
        return cls(
            id=int(data.get("id", 0)),
            type=str(data.get("type", "")),
            currency=str(data.get("currency", "")),
            date=str(data.get("date", "")),
            value_date=str(data.get("valueDate", "")),
            description=str(data.get("description", "")),
            change=float(change) if change is not None else None,
            balance=CashBalance.from_dict(data.get("balance", {}) or {}),
        )


@dataclass
class CashOverview:
    """The current cash position, derived from the latest movement per currency.

    Attributes:
        balances: Mapping of currency -> latest :class:`CashBalance`.
        total_in_base: Sum of all currencies' ``total`` converted to the
            account's base currency.
        base_currency: The account's base currency.
        as_of: The date of the most recent movement overall (ISO 8601).
    """

    balances: dict[str, CashBalance]
    total_in_base: float
    base_currency: str
    as_of: str = ""
