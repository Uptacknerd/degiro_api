"""degiro_api — async Python client for the Degiro web API.

This package wraps the HTTP endpoints used by the Degiro trader web app
(``https://trader.degiro.nl``). It is designed to be embedded in larger
projects (e.g. an MCP server) and to behave like a regular browser:
requests are sent sequentially, with browser-like headers and a shared
cookie jar.

Typical usage::

    import asyncio
    from degiro_api import DegiroClient

    async def main():
        async with DegiroClient() as client:
            session = await client.login("username", "password")
            print(session.int_account)

    asyncio.run(main())
"""

from degiro_api.cash_classification import CashMovementKind, classify_cash_movement
from degiro_api.client import DegiroClient
from degiro_api.exceptions import (
    AccountBlockedError,
    BadCredentialsError,
    CaptchaRequiredError,
    DegiroError,
    InAppTotpDeclinedError,
    InAppTotpInvalidError,
    InAppTotpRequiredError,
    LoginError,
    SessionExpiredError,
    SmsRequiredError,
    TotpRequiredError,
    TwoFactorRequiredError,
)
from degiro_api.models import (
    AccountInfo,
    CashBalance,
    CashFundParticipation,
    CashMovement,
    CashOverview,
    Exchange,
    LoginResult,
    Order,
    PortfolioValuePoint,
    Position,
    ProductInfo,
    Session,
)

__version__ = "0.1.0"

__all__ = [
    "AccountBlockedError",
    "AccountInfo",
    "BadCredentialsError",
    "CaptchaRequiredError",
    "CashBalance",
    "CashFundParticipation",
    "CashMovement",
    "CashMovementKind",
    "CashOverview",
    "DegiroClient",
    "DegiroError",
    "Exchange",
    "InAppTotpDeclinedError",
    "InAppTotpInvalidError",
    "InAppTotpRequiredError",
    "LoginError",
    "LoginResult",
    "Order",
    "PortfolioValuePoint",
    "Position",
    "ProductInfo",
    "Session",
    "SessionExpiredError",
    "SmsRequiredError",
    "TotpRequiredError",
    "TwoFactorRequiredError",
    "__version__",
    "classify_cash_movement",
]
