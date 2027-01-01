"""Portfolio value, position, and product metadata endpoints."""

from __future__ import annotations

from degiro_api.constants import PORTFOLIO_ENDPOINTS
from degiro_api.exceptions import DegiroError
from degiro_api.models import (
    Exchange,
    Portfolio,
    PortfolioValuePoint,
    Position,
    ProductInfo,
)


class PortfolioMixin:
    """Implement portfolio and product metadata operations."""

    async def get_portfolio_value(
        self, period: str = "ONE_YEAR"
    ) -> list[PortfolioValuePoint]:
        """Fetch the total-account-value time series.

        ``GET portfolio-metrics/secure/api/v1/portfolio/value?period=...``
        returns a JSON array of ``{"date": "YYYY-MM-DD", "value": float}``
        points, newest first. The latest point equals the "Total Compte"
        shown in the web UI.

        Args:
            period: One of ``"ONE_MONTH"``, ``"THREE_MONTHS"``,
                ``"SIX_MONTHS"``, ``"ONE_YEAR"``, ``"TWO_YEARS"``,
                ``"THREE_YEARS"`` (values used by the web app).

        Returns:
            The series as :class:`PortfolioValuePoint` objects, newest first.
        """
        data = await self.get(
            PORTFOLIO_ENDPOINTS["portfolioValue"],
            params={"period": period},
            service="portfolioMetricsUrl",
        )
        points = data if isinstance(data, list) else data.get("data", []) or []
        return [
            PortfolioValuePoint(
                date=str(point.get("date", "")),
                value=float(point.get("value", 0.0)),
            )
            for point in points
        ]

    async def get_portfolios(self) -> list[Portfolio]:
        """List the portfolios available to the logged-in user.

        Degiro allows a single portfolio per account (see API.md "Portfolio /
        account list"): there is no multi-portfolio endpoint, so this returns
        exactly one entry — the logged-in account, identified by its
        ``intAccount`` (the identifier the web UI uses everywhere). The list
        shape is forward-compatible with brokers that allow several
        portfolios per account.

        The entry carries best-effort account metadata (``base_currency``
        from ``account/info``); when that lookup fails the portfolio is
        still returned with ``base_currency=None``.

        Returns:
            A list with one :class:`Portfolio` per portfolio.
        """
        session = self._require_session()
        base_currency: str | None = None
        try:
            account_info = await self.get_account_info()
            base_currency = account_info.base_currency or None
        except DegiroError:
            # Metadata is best-effort; the portfolio itself is known from
            # the session.
            pass
        return [Portfolio(int_account=session.int_account, base_currency=base_currency)]

    async def get_positions(
        self,
        *,
        include_closed: bool = False,
        with_product_info: bool = False,
        sections: dict[str, int] | None = None,
    ) -> list[Position]:
        """Fetch the current portfolio positions.

        ``GET trading/secure/v5/update/{intAccount}`` is the endpoint behind
        the live "Portfolio" page. Each of the four query params
        (``portfolio``, ``totalPortfolio``, ``orders``, ``transactions``) is a
        revision: ``0`` requests a full snapshot, a ``lastUpdated`` value
        requests only the rows changed since then. This method requests full
        snapshots and returns the ``portfolio`` section.

        The trading service requires the ``;jsessionid=`` path form of the
        session id (the query-param form returns 401).

        Args:
            include_closed: When False (default) only positions with
                ``size != 0`` (current holdings) are returned; when True the
                flat/closed rows (history) are included as well.
            with_product_info: When True, resolve each position's product
                ``id`` to its name/ticker/ISIN via the productsearch service
                and attach the result to :attr:`Position.product`. Costs one
                extra (batched) request.
            sections: Override the revision values per section. Defaults to
                ``0`` (full snapshot) for all four sections.

        Returns:
            The positions as :class:`Position` objects.
        """
        self._require_session()
        path = PORTFOLIO_ENDPOINTS["positionsUpdate"].format(
            int_account=self.session.int_account
        )
        params = {
            "portfolio": 0,
            "totalPortfolio": 0,
            "orders": 0,
            "transactions": 0,
        }
        if sections:
            params.update(sections)
        data = await self.get(
            path, params=params, service="tradingUrl", auth_style="path"
        )
        rows = (data.get("portfolio", {}) or {}).get("value", []) or []
        positions = [Position.from_row(row) for row in rows]
        if not include_closed:
            positions = [position for position in positions if position.is_active]
        if with_product_info:
            await self._attach_product_info(positions)
        return positions

    async def _attach_product_info(self, positions: list[Position]) -> None:
        """Resolve product metadata for the given positions in place."""
        ids = sorted(
            {
                position.id
                for position in positions
                if position.position_type == "PRODUCT" and position.id
            }
        )
        if not ids:
            return
        products = await self.get_product_info(ids)
        for position in positions:
            position.product = products.get(position.id)

    async def get_product_info(
        self, product_ids: list[str] | list[int]
    ) -> dict[str, ProductInfo]:
        """Fetch product metadata (name, ticker, ISIN, ...) by product id.

        The web app batches ids in groups of 500; this method does the same,
        using sequential requests for larger lists.

        Args:
            product_ids: Product ids to look up (as returned in
                :attr:`Position.id`).

        Returns:
            A dict mapping each requested id (as a string) to its
            :class:`ProductInfo`. Ids the service does not know are absent
            from the result.
        """
        self._require_session()
        ids = [str(product_id) for product_id in product_ids]
        result: dict[str, ProductInfo] = {}
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            data = await self.get(
                PORTFOLIO_ENDPOINTS["productInfo"],
                params={"productIds": ",".join(chunk)},
                service="productSearchUrl",
            )
            payload = data.get("data", {}) or {}
            for product_id, raw in payload.items():
                result[str(product_id)] = ProductInfo.from_dict(raw)
        return result

    async def get_exchanges(self) -> dict[str, Exchange]:
        """Fetch the exchange reference dictionary (exchangeId → venue).

        ``GET productsearch/secure/v1/config/dictionary`` returns the
        web app's reference data; its ``exchanges`` array maps Degiro's
        numeric ``exchangeId`` (as carried by products and positions) to
        the venue name, MIC code and country. The web app caches this
        response for 60 minutes.

        Returns:
            A dict mapping each exchange id (as a string) to its
            :class:`Exchange`. Entries without an id are skipped.
        """
        self._require_session()
        data = await self.get(
            PORTFOLIO_ENDPOINTS["dictionary"],
            service="productSearchUrl",
        )
        result: dict[str, Exchange] = {}
        for raw in data.get("exchanges", []) or []:
            exchange = Exchange.from_dict(raw)
            if exchange.id:
                result[exchange.id] = exchange
        return result
