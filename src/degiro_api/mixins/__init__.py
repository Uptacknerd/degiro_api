"""Method groups composed by :class:`degiro_api.client.DegiroClient`."""

from degiro_api.mixins.account import AccountMixin
from degiro_api.mixins.authentication import AuthenticationMixin
from degiro_api.mixins.cash import CashMixin
from degiro_api.mixins.orders import OrdersMixin
from degiro_api.mixins.portfolio import PortfolioMixin
from degiro_api.mixins.request import RequestMixin
from degiro_api.mixins.transactions import TransactionsMixin

__all__ = [
    "AccountMixin",
    "AuthenticationMixin",
    "CashMixin",
    "OrdersMixin",
    "PortfolioMixin",
    "RequestMixin",
    "TransactionsMixin",
]
