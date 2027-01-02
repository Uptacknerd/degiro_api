"""Transaction, cash flow, and dividend endpoints."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from degiro_api.constants import PORTFOLIO_ENDPOINTS
from degiro_api.exceptions import DegiroError
from degiro_api.models import Transaction, TransactionType


class TransactionsMixin:
    """Implement transaction, cash flow, and dividend operations."""

    async def get_transactions(
        self,
        from_date: date | None = None,
        to_date: date | None = None,
        *,
        transaction_type_ids: list[int] | None = None,
        with_product_info: bool = False,
    ) -> list[Transaction]:
        """Fetch transactions from the portfolio-reports service.

        ``GET portfolio-reports/secure/v4/transactions`` returns all
        transaction types in a single call. Its ``data`` field may be an
        object with numeric keys or a list of transaction objects.

        Args:
            from_date: Start of the range (default: one year ago).
            to_date: End of the range (default: today).
            transaction_type_ids: Filter by specific transaction type ids.
                When ``None`` (default) all types are returned. Use
                :class:`TransactionType` for the id constants.
            with_product_info: When True, resolve each transaction's product
                id to its name/ticker/ISIN via the productsearch service.

        Returns:
            The transactions as :class:`Transaction` objects, sorted by date
            (newest first).
        """
        to_date = to_date or datetime.now(UTC).date()
        from_date = from_date or to_date - timedelta(days=365)
        data = await self.get(
            PORTFOLIO_ENDPOINTS["transactions"],
            params={
                "fromDate": from_date.strftime("%d/%m/%Y"),
                "toDate": to_date.strftime("%d/%m/%Y"),
                "groupTransactionsByOrder": False,
            },
            service="reportingUrl",
        )
        raw_transactions = data.get("data", {}) or {}
        if isinstance(raw_transactions, dict):
            raw_transactions = raw_transactions.values()
        elif not isinstance(raw_transactions, list):
            raise DegiroError(
                "Invalid transactions response: expected 'data' to be "
                "an object or a list."
            )
        transactions = [
            Transaction.from_dict(raw) for raw in raw_transactions
        ]
        if transaction_type_ids is not None:
            transactions = [
                t for t in transactions if t.transaction_type_id in transaction_type_ids
            ]
        # Sort by date, newest first.
        transactions.sort(key=lambda t: t.date, reverse=True)
        if with_product_info:
            await self._attach_product_info_to_transactions(transactions)
        return transactions

    async def get_trades(
        self,
        from_date: date | None = None,
        to_date: date | None = None,
        *,
        with_product_info: bool = False,
    ) -> list[Transaction]:
        """Fetch buy/sell trades (regular market transactions).

        Convenience wrapper around :meth:`get_transactions` that filters
        for ``transactionTypeId == 0`` (DEFAULT / regular trades).

        Args:
            from_date: Start of the range (default: one year ago).
            to_date: End of the range (default: today).
            with_product_info: When True, attach product metadata.

        Returns:
            The trades as :class:`Transaction` objects.
        """
        return await self.get_transactions(
            from_date,
            to_date,
            transaction_type_ids=[TransactionType.DEFAULT],
            with_product_info=with_product_info,
        )

    async def get_dividends(
        self,
        from_date: date | None = None,
        to_date: date | None = None,
        *,
        with_product_info: bool = False,
    ) -> list[Transaction]:
        """Fetch dividend transactions.

        Returns transactions with type ids for STOCK_DIVIDEND (100),
        OPTIONAL_DIVIDEND (107), and SCRIP_DIVIDEND (114).

        Args:
            from_date: Start of the range (default: one year ago).
            to_date: End of the range (default: today).
            with_product_info: When True, attach product metadata.

        Returns:
            The dividend transactions as :class:`Transaction` objects.
        """
        dividend_types = [
            TransactionType.STOCK_DIVIDEND,
            TransactionType.OPTIONAL_DIVIDEND,
            TransactionType.SCRIP_DIVIDEND,
        ]
        return await self.get_transactions(
            from_date,
            to_date,
            transaction_type_ids=dividend_types,
            with_product_info=with_product_info,
        )

    async def _attach_product_info_to_transactions(
        self, transactions: list[Transaction]
    ) -> None:
        """Resolve product metadata for the given transactions in place."""
        ids = sorted(
            {
                str(t.product_id)
                for t in transactions
                if t.product_id
            }
        )
        if not ids:
            return
        products = await self.get_product_info(ids)
        for t in transactions:
            if t.product_id:
                t.product = products.get(str(t.product_id))
