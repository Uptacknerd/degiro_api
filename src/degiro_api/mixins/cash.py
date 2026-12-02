"""Cash movement, balance, and cash flow endpoints."""

from __future__ import annotations

from datetime import date, timedelta

from degiro_api.constants import PORTFOLIO_ENDPOINTS
from degiro_api.exceptions import DegiroError
from degiro_api.models import CashMovement, CashOverview


class CashMixin:
    """Implement cash movement, balance, and cash flow operations."""

    async def get_cash_movements(
        self,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> list[CashMovement]:
        """Fetch cash movements (deposits, withdrawals, interest, sweeps).

        ``GET portfolio-reports/secure/v6/accountoverview`` returns
        ``{"data": {"cashMovements": [...]}}``. Each movement carries the
        running per-currency balance *after* it, so the latest movement per
        currency is the current cash position.

        Args:
            from_date: Start of the range (default: one year ago).
            to_date: End of the range (default: today).

        Returns:
            The movements as :class:`CashMovement` objects.
        """
        to_date = to_date or date.today()
        from_date = from_date or to_date - timedelta(days=365)
        data = await self.get(
            PORTFOLIO_ENDPOINTS["accountOverview"],
            params={
                "fromDate": from_date.strftime("%d/%m/%Y"),
                "toDate": to_date.strftime("%d/%m/%Y"),
            },
            service="reportingUrl",
        )
        movements = (data.get("data", {}) or {}).get("cashMovements", []) or []
        return [CashMovement.from_dict(movement) for movement in movements]

    async def get_cash(
        self,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> CashOverview:
        """Fetch the current cash position (per currency + base-currency total).

        Derived from :meth:`get_cash_movements`: for each currency the
        balance of the most recent movement is the current cash. The
        ``total_in_base`` field sums all currencies converted to the
        account's base currency using the ``account/info`` FX rates.

        Args:
            from_date: Start of the movement range (default: one year ago).
            to_date: End of the movement range (default: today).

        Returns:
            A :class:`CashOverview` with ``balances`` (currency ->
            :class:`CashBalance`), ``total_in_base`` and ``base_currency``.
        """
        movements = await self.get_cash_movements(from_date, to_date)
        if not movements:
            info = await self.get_account_info()
            return CashOverview(
                balances={}, total_in_base=0.0, base_currency=info.base_currency
            )

        # Latest movement per currency (movements are not guaranteed sorted).
        latest: dict[str, CashMovement] = {}
        for movement in movements:
            current = latest.get(movement.currency)
            if current is None or movement.date >= current.date:
                latest[movement.currency] = movement
        balances = {currency: movement.balance for currency, movement in latest.items()}

        # Convert to the base currency using the account's FX rates.
        base_currency = ""
        fx: dict[str, float] = {}
        try:
            info = await self.get_account_info()
            base_currency = info.base_currency
            for pair, rate in info.currency_pairs.items():
                price = rate.get("price")
                if isinstance(price, str) and price:
                    fx[pair] = float(price)
        except DegiroError:
            pass  # FX conversion is best-effort; totals stay per-currency.

        total_in_base = 0.0
        for currency, balance in balances.items():
            if currency == base_currency:
                total_in_base += balance.total
            elif (pair := f"{currency}{base_currency}") in fx:
                total_in_base += balance.total * fx[pair]
            elif (pair := f"{base_currency}{currency}") in fx:
                total_in_base += balance.total / fx[pair]
            else:
                total_in_base += balance.total  # no rate: add unconverted

        as_of = max(movement.date for movement in latest.values())
        return CashOverview(
            balances=balances,
            total_in_base=total_in_base,
            base_currency=base_currency,
            as_of=as_of,
        )

    async def get_cash_flows(
        self,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> list[CashMovement]:
        """Fetch cash in/out movements (deposits and withdrawals).

        Derived from :meth:`get_cash_movements`: filters for
        ``CASH_TRANSACTION`` type movements with a non-None ``change``
        value, excluding internal sweeps (``FLATEX_CASH_SWEEP``).

        Args:
            from_date: Start of the range (default: one year ago).
            to_date: End of the range (default: today).

        Returns:
            The cash flow movements as :class:`CashMovement` objects,
            sorted by date (newest first).
        """
        movements = await self.get_cash_movements(from_date, to_date)
        cash_flows = [
            m for m in movements
            if m.type == "CASH_TRANSACTION" and m.change is not None
        ]
        cash_flows.sort(key=lambda m: m.date, reverse=True)
        return cash_flows
