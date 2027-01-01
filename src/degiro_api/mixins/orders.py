"""Open orders endpoint (the ``orders`` section of ``v5/update``)."""

from __future__ import annotations

from degiro_api.constants import PORTFOLIO_ENDPOINTS
from degiro_api.models import Order, _pairs_to_dict


class OrdersMixin:
    """Implement open-order operations."""

    async def get_open_orders(
        self, *, with_product_info: bool = False
    ) -> list[Order]:
        """Fetch the currently open orders.

        ``GET trading/secure/v5/update/{intAccount}?orders=0`` is the same
        endpoint as the positions call; requesting only the ``orders``
        revision returns the orders that are **currently open** (pending,
        not yet executed). An order disappears from this section once it is
        executed, cancelled, or rejected.

        The trading service requires the ``;jsessionid=`` path form of the
        session id (the query-param form returns 401).

        Args:
            with_product_info: When True, resolve each order's product id
                to its name/ticker/ISIN via the productsearch service and
                attach the result to :attr:`Order.product_info`. Costs one
                extra (batched) request.

        Returns:
            The open orders as :class:`Order` objects.
        """
        self._require_session()
        path = PORTFOLIO_ENDPOINTS["positionsUpdate"].format(
            int_account=self.session.int_account
        )
        data = await self.get(
            path, params={"orders": 0}, service="tradingUrl", auth_style="path"
        )
        rows = (data.get("orders", {}) or {}).get("value", []) or []
        orders = [
            Order.from_dict(_pairs_to_dict(row.get("value", []) or []))
            for row in rows
        ]
        if with_product_info:
            await self._attach_order_product_info(orders)
        return orders

    async def _attach_order_product_info(self, orders: list[Order]) -> None:
        """Resolve product metadata for the given orders in place."""
        ids = sorted({order.product_id for order in orders if order.product_id})
        if not ids:
            return
        products = await self.get_product_info(ids)
        for order in orders:
            order.product_info = products.get(str(order.product_id))