"""Method groups composed by :class:`degiro_api.client.DegiroClient`."""

from degiro_api.mixins.account import AccountMixin
from degiro_api.mixins.authentication import AuthenticationMixin
from degiro_api.mixins.cash import CashMixin
from degiro_api.mixins.portfolio import PortfolioMixin
from degiro_api.mixins.request import RequestMixin

__all__ = [
    "RequestMixin",
    "AuthenticationMixin",
    "AccountMixin",
    "PortfolioMixin",
    "CashMixin",
]
