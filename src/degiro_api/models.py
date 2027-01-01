"""Data models for degiro_api."""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass, field
from typing import Any

from degiro_api.exceptions import DegiroError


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

    def convert_to_base(self, amount: float, currency: str) -> float | None:
        """Convert an amount using the account's FX rates.

        Returns ``None`` when the required currency pair is unavailable.
        """
        return self._convert_currency(amount, currency, self.base_currency)

    def convert_from_base(self, amount: float, currency: str) -> float | None:
        """Convert an amount from the account's base currency.

        Returns ``None`` when the required currency pair is unavailable.
        """
        return self._convert_currency(amount, self.base_currency, currency)

    def _convert_currency(
        self, amount: float, source_currency: str, target_currency: str
    ) -> float | None:
        if not source_currency or not target_currency:
            return None
        if source_currency == target_currency:
            return amount

        for pair, inverse in (
            (f"{source_currency}{target_currency}", False),
            (f"{target_currency}{source_currency}", True),
        ):
            rate_data = self.currency_pairs.get(pair, {})
            raw_rate = rate_data.get("price")
            if raw_rate is None or raw_rate == "":
                continue
            try:
                rate = float(raw_rate)
            except (TypeError, ValueError) as exc:
                raise DegiroError(f"Invalid FX rate for {pair}.") from exc
            if not math.isfinite(rate) or rate <= 0:
                raise DegiroError(f"Invalid FX rate for {pair}.")
            return amount / rate if inverse else amount * rate
        return None


@dataclass
class Portfolio:
    """One portfolio of the logged-in Degiro account.

    Degiro allows a single portfolio per account (see API.md "Portfolio /
    account list"); the list shape is kept for forward compatibility with
    brokers that allow several portfolios per account.

    Attributes:
        int_account: The portfolio/account identifier (``intAccount``), the
            same identifier the Degiro web UI uses everywhere.
        base_currency: The account's base currency, when it could be
            resolved (best-effort; ``None`` when the account-info lookup
            failed).
    """

    int_account: str
    base_currency: str | None = None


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
        pl_base: Signed P/L basis amount per base currency, e.g.
            ``{"EUR": -266.24}``. Add it to ``value`` for total P/L.
        today_pl_base: Today's P/L per base currency.
        portfolio_value_correction: Value correction (usually 0).
        break_even_price: Break-even price in the position currency.
        average_fx_rate: Average FX rate applied (1 for base currency).
        realized_product_pl: Lifetime realized product P/L.
        realized_fx_pl: Lifetime realized FX P/L.
        today_realized_product_pl: Today's realized product P/L.
        today_realized_fx_pl: Today's realized FX P/L.
        unrealized_pl_base: Latent P/L in the account's base currency.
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

    @property
    def unrealized_pl_base(self) -> float:
        """Return latent P/L in base currency, excluding realized P/L."""
        if not self.is_active:
            return 0.0
        total_pl = self.value + sum(self.pl_base.values())
        return total_pl - self.realized_product_pl - self.realized_fx_pl


# ---------------------------------------------------------------------------
# Open orders (trading/secure/v5/update/{intAccount}, "orders" section)
# ---------------------------------------------------------------------------


@dataclass
class Order:
    """A single open order from the ``orders`` section of ``v5/update``.

    Parsed from one row of ``orders.value`` in the ``v5/update`` response.
    Like position rows, the fields arrive as a list of ``{name, value}``
    pairs (see :func:`_pairs_to_dict`); :meth:`from_dict` folds them and
    builds the model.

    The section lists the orders that are **currently open** (pending, not
    yet executed); an order disappears once it is executed, cancelled, or
    rejected. The row carries no exchange/venue — resolve it from
    ``product_id`` via the productsearch service.

    Attributes:
        id: Order id (UUID) — used to cancel/modify the order.
        date: Order placement date/time (``YYYY-MM-DDTHH:MM:SS``).
        product_id: Product id (key into the productsearch service).
        product: Product name (present in some captures; not guaranteed).
        buysell: ``"B"`` (buy) or ``"S"`` (sell).
        size: Ordered units.
        price: Limit price in the product currency (0 for market orders).
        stop_price: Stop price (0 when not a stop order).
        total_order_value: ``size * price`` in the product currency.
        order_type_id: Order type id (0=LIMIT, 1=STOP_LIMITED, 2=MARKET,
            3=STOP_LOSS, 4=AMOUNT).
        order_type: Human-readable order type (e.g. ``"LIMIT"``).
        order_time_type_id: Validity id (1=DAY, 3=PERMANENT/GTC).
        order_time_type: Human-readable validity (e.g. ``"DAY"``).
        currency: Product currency.
        is_modifiable: Whether the order can still be modified.
        is_deletable: Whether the order can still be cancelled.
        product_info: Resolved product metadata (name/ticker/ISIN) when the
            order was enriched via the productsearch service, else ``None``.
        raw: The raw folded field dict, kept for fields the model does not
            expose.
    """

    id: str
    date: str
    product_id: int
    product: str | None
    buysell: str
    size: float
    price: float
    stop_price: float
    total_order_value: float
    order_type_id: int
    order_type: str
    order_time_type_id: int
    order_time_type: str
    currency: str
    is_modifiable: bool
    is_deletable: bool
    product_info: "ProductInfo | None" = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Order":
        """Build an :class:`Order` from a folded field dict.

        The ``v5/update`` rows carry ``{name, value}`` pairs; callers fold
        them first (see :func:`_pairs_to_dict`) and pass the resulting dict.
        Missing or null fields fall back to defaults.
        """
        return cls(
            id=str(data.get("id", "")),
            date=str(data.get("date", "") or ""),
            product_id=int(data.get("productId", data.get("product_id", 0)) or 0),
            product=(
                str(data["product"]) if data.get("product") is not None else None
            ),
            buysell=str(data.get("buysell", "")),
            size=float(data.get("size", 0) or 0),
            price=float(data.get("price", 0) or 0),
            stop_price=float(data.get("stopPrice", data.get("stop_price", 0)) or 0),
            total_order_value=float(
                data.get("totalOrderValue", data.get("total_order_value", 0)) or 0
            ),
            order_type_id=int(
                data.get("orderTypeId", data.get("order_type_id", 0)) or 0
            ),
            order_type=str(
                data.get("orderType", data.get("order_type", "")) or ""
            ),
            order_time_type_id=int(
                data.get("orderTimeTypeId", data.get("order_time_type_id", 0)) or 0
            ),
            order_time_type=str(
                data.get("orderTimeType", data.get("order_time_type", "")) or ""
            ),
            currency=str(data.get("currency", "") or ""),
            is_modifiable=bool(
                data.get("isModifiable", data.get("is_modifiable", False))
            ),
            is_deletable=bool(data.get("isDeletable", data.get("is_deletable", False))),
            raw=data,
        )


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
        exchange_id: Degiro's exchange identifier (when provided).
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
    exchange_id: str | None = None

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
            exchange_id=(
                str(data["exchangeId"])
                if data.get("exchangeId") is not None
                else None
            ),
        )


@dataclass
class Exchange:
    """A trading venue from the productsearch reference dictionary.

    Parsed from one entry of the ``exchanges`` array in the
    ``productsearch/secure/v1/config/dictionary`` response. The
    ``exchangeId`` carried by products and positions is the key into this
    mapping.

    Attributes:
        id: Degiro exchange id (matches ``exchangeId`` on products).
        name: Display name (e.g. ``"Euronext Paris"``).
        code: MIC-style code (e.g. ``"XPAR"``).
        mic_code: ISO 10383 MIC code (usually equal to ``code``).
        hiq_abbr: Degiro HIQ abbreviation (e.g. ``"EPA"``).
        city: Venue city.
        country: ISO 3166-1 alpha-2 country code.
    """

    id: str
    name: str
    code: str
    mic_code: str
    hiq_abbr: str
    city: str
    country: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Exchange":
        """Build an :class:`Exchange` from a raw dictionary entry."""
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            code=str(data.get("code", "")),
            mic_code=str(data.get("micCode", "") or data.get("code", "")),
            hiq_abbr=str(data.get("hiqAbbr", "")),
            city=str(data.get("city", "")),
            country=str(data.get("country", "")),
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
        id: Cash movement id. In observed account history, it matched the ID
            of the corresponding transaction in the separate transactions
            endpoint; this is not documented as a universal API guarantee.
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

# ---------------------------------------------------------------------------
# Transaction models (portfolio-reports/secure/v4/transactions)
# ---------------------------------------------------------------------------

class TransactionType(enum.IntEnum):
    """Transaction type ids from the Degiro web app bundle.

    The ``v4/transactions`` endpoint returns all transaction types in a single
    call. The ``transactionTypeId`` field selects the category:
    ``0`` = regular buy/sell, ``100-116`` = corporate actions (dividends,
    splits, …), ``200+`` = transfers, ``300+`` = bond events, etc.
    """

    DEFAULT = 0  # Regular buy / sell trade
    MANUAL = 1
    # Corporate actions (100-116)
    STOCK_DIVIDEND = 100
    STOCK_SPLIT = 101
    RIGHTS_ISSUE = 102
    SPIN_OFF = 103
    TENDER_OFFER = 104
    STOCK_SPLIT_CONTINUE_USE_OF_PRODUCT_ID = 105
    ISIN_CHANGE = 106
    OPTIONAL_DIVIDEND = 107
    MERGER = 108
    EXCHANGE_OFFER = 109
    SUBSCRIPTION_OFFER = 110
    LAPSED_SECURITIES = 111
    DELISTING = 112
    IPO = 113
    SCRIP_DIVIDEND = 114
    TAKE_OVER = 115
    REPORTABLE_TAKE_OVER = 116
    # Transfers (200-299)
    TRANSFER_FOP = 200
    INTERNAL_TRANSFER = 201
    INCOMING_TRANSFER = 202
    OUTGOING_TRANSFER = 203
    PRODUCT_CHANGE = 204
    ADR_CONVERSION = 205
    INHOUSE_TRANSFER = 206
    ADMINISTRATIVE_TRANSFER_MIFID2_IGNORABLE = 207
    DECEASED_CLIENT_TRANSFER = 208
    BLOCKTRADE = 209
    SPLIT_JOINT_ACCOUNT_DIVORCE = 210
    SPLIT_JOINT_ACCOUNT_MINOR = 211
    TEMPORARY_PID_TRANSFER = 299
    # Bond events (300-302)
    MATURED_BOND = 300
    PARTIAL_REDEMPTION = 301
    BOND_CONVERSION = 302
    # Options (500-504)
    ASSIGNMENT_OPTION = 500
    EXERCISE_OPTION = 501
    EXPIRATION_OPTION_OUT_OF_THE_MONEY = 502
    EXPIRATION_OPTION_IN_THE_MONEY = 503
    OPTION_ADJUSTMENTS_CORP_ACTION = 504
    # Leveraged products (600)
    REDEEMED_LEVERAGED_PRODUCT_TURBO_WARRANTS = 600
    # Futures (700-701)
    EXPIRATION_FUTURE = 700
    FUTURE_CASH_SETTLEMENT = 701

    @classmethod
    def is_dividend(cls, tid: int) -> bool:
        """Return True if *tid* is a dividend type."""
        return tid in (cls.STOCK_DIVIDEND, cls.OPTIONAL_DIVIDEND, cls.SCRIP_DIVIDEND)

    @classmethod
    def is_corporate_action(cls, tid: int) -> bool:
        """Return True if *tid* is a corporate action (100-116)."""
        return 100 <= tid <= 116

    @classmethod
    def is_transfer(cls, tid: int) -> bool:
        """Return True if *tid* is a transfer (200-299)."""
        return 200 <= tid <= 299


@dataclass
class Transaction:
    """A single transaction from the ``v4/transactions`` endpoint.

    Attributes:
        id: Transaction id. In observed account history, it matched the ID of
            the corresponding cash movement from the separate accountoverview
            endpoint; this is not documented as a universal API guarantee.
        date: Transaction date-time (ISO 8601 with timezone).
        transaction_type_id: Numeric type id (see :class:`TransactionType`).
        buy_sell: ``"B"`` for buy, ``"S"`` for sell.
        product_id: Product id (key into the productsearch service).
        quantity: Number of units (negative for sells).
        price: Price per unit.
        total: Gross total in the trading currency.
        total_in_base_currency: Total converted to the base currency.
        fee_in_base_currency: Commission fee in the base currency.
        auto_fx_fee_in_base_currency: Auto FX fee in the base currency.
        total_fees_in_base_currency: Sum of all fees.
        total_plus_fee_in_base_currency: Total + commission.
        total_plus_all_fees_in_base_currency: Total + all fees.
        fx_rate: FX rate applied.
        trading_venue: Trading venue code (e.g. ``"XNYS"``).
        counter_party: Counter party code (e.g. ``"MK"``).
        executing_entity_id: Executing entity identifier.
        order_type_id: Order type id.
        transferred: Whether the transaction was transferred.
        product: Resolved product metadata (when enriched), else ``None``.
    """

    id: int
    date: str
    transaction_type_id: int
    buy_sell: str
    product_id: int
    quantity: float
    price: float
    total: float
    total_in_base_currency: float
    fee_in_base_currency: float
    auto_fx_fee_in_base_currency: float
    total_fees_in_base_currency: float
    total_plus_fee_in_base_currency: float
    total_plus_all_fees_in_base_currency: float
    fx_rate: float
    trading_venue: str = ""
    counter_party: str = ""
    executing_entity_id: str = ""
    order_type_id: int = 0
    transferred: bool = False
    product: "ProductInfo | None" = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transaction":
        """Build a :class:`Transaction` from a raw transaction object."""
        return cls(
            id=int(data.get("id", 0)),
            date=str(data.get("date", "")),
            transaction_type_id=int(data.get("transactionTypeId", 0)),
            buy_sell=str(data.get("buysell", "")),
            product_id=int(data.get("productId", 0)),
            quantity=float(data.get("quantity", 0) or 0),
            price=float(data.get("price", 0) or 0),
            total=float(data.get("total", 0) or 0),
            total_in_base_currency=float(
                data.get("totalInBaseCurrency", 0) or 0
            ),
            fee_in_base_currency=float(
                data.get("feeInBaseCurrency", 0) or 0
            ),
            auto_fx_fee_in_base_currency=float(
                data.get("autoFxFeeInBaseCurrency", 0) or 0
            ),
            total_fees_in_base_currency=float(
                data.get("totalFeesInBaseCurrency", 0) or 0
            ),
            total_plus_fee_in_base_currency=float(
                data.get("totalPlusFeeInBaseCurrency", 0) or 0
            ),
            total_plus_all_fees_in_base_currency=float(
                data.get("totalPlusAllFeesInBaseCurrency", 0) or 0
            ),
            fx_rate=float(data.get("fxRate", 0) or 0),
            trading_venue=str(data.get("tradingVenue", "")),
            counter_party=str(data.get("counterParty", "")),
            executing_entity_id=str(data.get("executingEntityId", "")),
            order_type_id=int(data.get("orderTypeId", 0)),
            transferred=bool(data.get("transfered", False)),
        )

    @property
    def is_buy(self) -> bool:
        """True if this is a buy transaction."""
        return self.buy_sell == "B"

    @property
    def is_sell(self) -> bool:
        """True if this is a sell transaction."""
        return self.buy_sell == "S"
