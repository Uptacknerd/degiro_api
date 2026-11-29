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
            print(session.int_account, session.session_id)

    asyncio.run(main())
"""

from degiro_api.client import DegiroClient
from degiro_api.session_store import (
    SERVICE_NAME,
    delete_session,
    load_session,
    save_session,
)
from degiro_api.models import (
    AccountInfo,
    CashBalance,
    CashFundParticipation,
    CashMovement,
    CashOverview,
    LoginResult,
    PortfolioValuePoint,
    Position,
    ProductInfo,
    Session,
)
from degiro_api.exceptions import (
    DegiroError,
    LoginError,
    BadCredentialsError,
    CaptchaRequiredError,
    AccountBlockedError,
    SessionExpiredError,
    TwoFactorRequiredError,
    TotpRequiredError,
    SmsRequiredError,
    InAppTotpRequiredError,
    InAppTotpDeclinedError,
    InAppTotpInvalidError,
)

__version__ = "0.1.0"

__all__ = [
    "DegiroClient",
    "LoginResult",
    "Session",
    "SERVICE_NAME",
    "save_session",
    "load_session",
    "delete_session",
    "AccountInfo",
    "PortfolioValuePoint",
    "Position",
    "ProductInfo",
    "CashFundParticipation",
    "CashBalance",
    "CashMovement",
    "CashOverview",
    "DegiroError",
    "LoginError",
    "BadCredentialsError",
    "CaptchaRequiredError",
    "AccountBlockedError",
    "SessionExpiredError",
    "TwoFactorRequiredError",
    "TotpRequiredError",
    "SmsRequiredError",
    "InAppTotpRequiredError",
    "InAppTotpDeclinedError",
    "InAppTotpInvalidError",
    "__version__",
]
