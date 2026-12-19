"""URLs and endpoint paths used by the Degiro client."""

# Endpoints (relative to the login base URL), as found in the web app bundle.
LOGIN_URL = "https://trader.degiro.nl/login/"
TRADING_URL = "https://trader.degiro.nl/"

# Default service base URLs (as returned by ``/login/secure/config``).
# The web app fetches this config after login and uses the returned URLs;
# we fall back to these when the config is unavailable.
DEFAULT_SERVICE_URLS = {
    "tradingUrl": "https://trader.degiro.nl/trading/secure/",
    "reportingUrl": "https://trader.degiro.nl/portfolio-reports/secure/",
    "portfolioMetricsUrl": "https://trader.degiro.nl/portfolio-metrics/",
    "paUrl": "https://trader.degiro.nl/pa/secure/",
    "productSearchUrl": "https://trader.degiro.nl/productsearch/secure/",
}

# Portfolio / cash endpoints (relative to their service base URL).
PORTFOLIO_ENDPOINTS = {
    "accountInfo": "v5/account/info/{int_account}",
    "positionsUpdate": "v5/update/{int_account}",
    "portfolioAvailability": "secure/api/v1/portfolio/availability",
    "portfolioValue": "secure/api/v1/portfolio/value",
    "accountOverview": "v6/accountoverview",
    "transactions": "v4/transactions",
    "productInfo": "v1/products/info",
    "dictionary": "v1/config/dictionary",
}

ENDPOINTS = {
    "loginByPassword": "secure/login",
    "loginByPassCode": "secure/login/device",
    "loginByInAppTotp": "secure/login/in-app",
    "otpCheck": "secure/login/totp",
    "smsCheck": "secure/login/sms",
    "requestLoginWithSms": "secure/login/sms-new",
    "passCode": "secure/device/passCode",
    "device": "secure/device",
    "rememberDevice": "secure/remember-me",
    "passwordReset": "secure/resetpassword/v2/request",
    "passwordResetConfirmation": "secure/resetpassword/v2/confirm",
    "iexConnect": "secure/iex/connect",
    "iexReturnUrlParams": "secure/iex/generateReturnUrlParams",
    "loginSettings": "settings",
    "userConfig": "client",
}

# A realistic, current browser User-Agent (Chromium on Linux).
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# statusText values that mean "the account needs manual attention".
_BLOCKED_STATUSES = {
    "accountBlocked",
    "accountBlockedPassCode",
    "accountIncomplete",
    "addressConfirmationRequired",
    "clientInWaitingList",
    "jointAccountPersonNeeded",
}
