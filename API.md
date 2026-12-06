# Degiro Web API — Endpoint Reference

Reverse-engineered from the official web app (`trader.degiro.nl`) JavaScript
bundle. This documents the HTTP contract the web UI uses, so the Python
library can mimic a regular browser.

> **Status:** password login and the documented 2FA flows are implemented.
> The portfolio and cash endpoints in [Portfolio & cash endpoints](#portfolio--cash-endpoints)
> are verified against the live web app and implemented in the library. The
> remaining endpoints below are documented from the bundle but not yet
> exercised end-to-end.

## Base URLs

| Purpose | Base URL |
| --- | --- |
| Login / auth endpoints | `https://trader.degiro.nl/login/` |
| Authenticated trading endpoints | `https://trader.degiro.nl/` |
| Trading service | `https://trader.degiro.nl/trading/secure/` |
| Portfolio reports service | `https://trader.degiro.nl/portfolio-reports/secure/` |
| Portfolio metrics service | `https://trader.degiro.nl/portfolio-metrics/` |
| Personal account service | `https://trader.degiro.nl/pa/secure/` |
| Product search service | `https://trader.degiro.nl/productsearch/secure/` |

All relative paths in this document are resolved against the base URL that
matches their purpose (login endpoints against the login base, trading
endpoints against the trading base).

The four service base URLs are **not hardcoded by the web app**: it fetches
them from `GET /login/secure/config` after login (see
[GET `secure/config`](#get-secureconfig--service-configuration)). The library
does the same and falls back to the values above when the config is
unavailable.

## Common request conventions

- **Method:** almost everything is `POST` with a JSON body, even "read"
  operations.
- **Headers:**
  - `Accept: application/json, text/plain, */*`
  - `Content-Type: application/json;charset=UTF-8` (on POST)
  - `Origin: https://trader.degiro.nl`
  - `Referer: https://trader.degiro.nl/login/` (login flow)
  - `X-CSRF-Token: <value of the __Host-csrf_token cookie>` — required on the
    login POST. The cookie is set by loading the login page first.
- **Cookies:** the client must keep a cookie jar (`credentials: include` in
  the web app). The CSRF token and session cookies live here.
- **Device identity:** a stable `deviceId` (UUID) is generated once per
  device and sent with login requests. The web app persists it in
  `localStorage`. Reusing the same id across logins makes the server
  recognise the device.

## Authenticated call pattern

Every authenticated (post-login) endpoint requires the account and session
identifiers:

- `intAccount` — the internal account id
- `sessionId` — the session id

Both are returned by the login response (and re-confirmed by
`GET /login/secure/config`). A `401` response means the session is no longer
valid.

**There are two auth styles, and they are not interchangeable:**

| Style | Where used | How the session is passed |
| --- | --- | --- |
| **Query params** | `portfolio-metrics`, `portfolio-reports` services | `?intAccount=...&sessionId=...` appended to the query string |
| **Path jsessionid** | `trading` service | `;jsessionid=<sessionId>` appended to the **path** (no query params) |

The `trading` service returns **401** when the session id is sent as a query
parameter — it only accepts the `;jsessionid=` path form (the classic
Servlet session-cookie fallback). The library implements both via
`DegiroClient.get(..., auth_style="query" | "path")`.

## Python client structure

`DegiroClient` is the public client and retains its constructor, context
manager behavior, and endpoint method API. Its implementation is composed
from focused mixins in `degiro_api/mixins/`:

| Mixin | Responsibility |
| --- | --- |
| `RequestMixin` | Shared HTTP lifecycle, throttling, session checks, service URL resolution, and authenticated GET/POST handling |
| `AuthenticationMixin` | `login`, login-response/session handling, and `logout` |
| `AccountMixin` | `get_config` and `get_account_info` |
| `PortfolioMixin` | `get_portfolio_value`, `get_positions`, and product metadata lookup/attachment |
| `CashMixin` | `get_cash_movements` and `get_cash` |

`DegiroClient` initializes the shared HTTP client and inherits these method
groups as one facade. The mixins are implementation units, not separate
session-owning clients; callers should continue using `DegiroClient`. This
organization does not change request behavior or the public endpoint
signatures.

---

## login

URL: `https://trader.degiro.nl/login/`

The login flow is two steps:

1. **GET** the login page (`https://trader.degiro.nl/login/`) so the server
   sets its cookies, including `__Host-csrf_token`.
2. **POST** the credentials to `secure/login` (see below).

### POST `secure/login` — login by password

Full URL: `https://trader.degiro.nl/login/secure/login`

**Request body:**

```json
{
  "username": "user@example.com",
  "password": "secret",
  "queryParams": {},
  "deviceId": "123e4567-e89b-12d3-a456-426614174000",
  "personId": "optional, for joint accounts",
  "saveDevice": false,
  "userTokens": []
}
```

| Field | Type | Notes |
| --- | --- | --- |
| `username` | string | Lowercased and trimmed by the web app. |
| `password` | string | Plain text (transport is TLS). |
| `queryParams` | object | Always `{}` in the web app. |
| `deviceId` | string (UUID) | Stable per device. |
| `personId` | string? | Only for joint accounts (selects the account person). |
| `saveDevice` | bool? | Ask the server to remember this device. |
| `userTokens` | array? | Previously stored tokens; lets the server recognise the device and may skip the pass-code step. |

**Success response (HTTP 200):**

```json
{
  "intAccount": "123456789",
  "sessionId": "abcdef0123456789",
  "users": [ { "personId": "...", "name": "..." } ],
  "userTokens": [ { "token": "...", "type": "..." } ]
}
```

- `intAccount` + `sessionId` → used as query params on all authenticated calls.
- `users` → the account persons (a joint account has several).
- `userTokens` → long-lived tokens; persist these to skip the device
  pass-code step on the next login.
- `statusText` may be `"success"` in successful login responses; it does not
  indicate an error. Other `statusText` values select 2FA or terminal login
  errors as described below.
- The library accepts the standard flat session fields and may also find
  `intAccount`, `sessionId`, `userTokens`, and `users` inside nested response
  objects such as `data`.
- Some successful login responses contain `sessionId` but omit `intAccount`.
  In that case the library requests `GET pa/secure/client?sessionId=...` and
  reads `data.intAccount` before completing login.

**Failure response:** Degiro usually returns **HTTP 200** with a `statusText`
field (not an HTTP error code). Hard errors come back as HTTP 400/401.

```json
{
  "statusText": "badCredentials",
  "remainingAttempts": 3,
  "loginFailures": 2,
  "captchaRequired": false
}
```

| Field | Type | Notes |
| --- | --- | --- |
| `statusText` | string | One of the codes in [Error statusText codes](#error-statustext-codes). |
| `remainingAttempts` | int? | Attempts left before throttling. |
| `loginFailures` | int? | Consecutive failed attempts. |
| `captchaRequired` | bool? | When true, a captcha must be solved. |

---

## Portfolio / account list

**There is no dedicated "list portfolios" endpoint in the Degiro web app.**
This was verified by static analysis of the public login web app
(`https://trader.degiro.nl/login/` and its bundle
`scripts/app.b72538d88c412d3a6f66.js`); no live authenticated requests were
made.

Findings:

1. **No account-list API call.** The login bundle contains no endpoint that
   returns a list of portfolios or accounts.
2. **The account switcher is client-side only.** The web UI's account
   switcher (`/login/users` page) lists previously logged-in **usernames**,
   not portfolios. The list is stored in the browser's `localStorage` under
   the key `DEGIROApp/dgLoginStore` (field `users`, each entry
   `{username, locale, deviceId}`) plus a `tokens` key holding `userTokens`.
   Selecting a user simply re-runs the login flow with that username; it is
   not a server-side portfolio list.
3. **The only server-provided multi-entity list is the joint-account login
   error.** When an account has several persons, `secure/login` responds with
   `statusText`/`code` = `jointAccountPersonNeeded` (or
   `jointAccountContactNeeded`) and a `persons` array; each person has an
   `id` that is sent back as `personId` on a re-POST of `secure/login`. This
   selects an account **person** within one account, not separate portfolios.
4. **One account = one `intAccount`.** Each Degiro account has exactly one
   `intAccount` identifier, returned by `secure/login` (or resolved via
   `GET pa/secure/client` when omitted). The web UI uses `intAccount` as the
   portfolio/account identifier everywhere (positions endpoint path, query
   params, etc.).
5. **Library implication.** A "list portfolios" feature can only return the
   single portfolio of the logged-in account, identified by `intAccount`
   (plus optional account metadata). For future multi-portfolio brokers, the
   API method should return a **list** so the shape is forward-compatible.

---

## Other login methods

These are the alternative authentication paths the web app supports. They are
documented from the bundle; the library currently implements only
`loginByPassword`.

### POST `secure/login/device` — login by device pass-code

Used when the device is not yet trusted and Degiro sends a one-time pass-code
(e.g. by email/SMS).

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": "123e4567-e89b-12d3-a456-426614174000",
  "queryParams": {},
  "isBiometricLogin": false,
  "passCode": "123456"
}
```

### POST `secure/login/in-app` — login by in-app TOTP

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": "123e4567-e89b-12d3-a456-426614174000",
  "queryParams": {},
  "oneTimePassword": "123456"
}
```

### POST `secure/login/totp` — verify a TOTP code

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": 123e4567-e89b-12d3-a456-426614174000,
  "queryParams": {},
  "oneTimePassword": "123456",
  "solution": "captcha solution, if required"
}
```

### POST `secure/login/sms` — verify an SMS code

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": 123e4567-e89b-12d3-a456-426614174000,
  "queryParams": {},
  "smsCode": "123456",
  "solution": "captcha solution, if required"
}
```

### POST `secure/login/sms-new` — request an SMS login code

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": 123e4567-e89b-12d3-a456-426614174000,
  "queryParams": {}
}
```

---

## Device endpoints

### POST `secure/device/passCode` — request a device pass-code

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": "123e4567-e89b-12d3-a456-426614174000",
  "queryParams": {}
}
```

### POST `secure/device` — register / update device info

**Request body:**

```json
{
  "deviceId": "123e4567-e89b-12d3-a456-426614174000",
  "deviceInfo": "{\"browser\":\"...\",\"os\":\"...\"}"
}
```

`deviceInfo` is a **JSON-encoded string** (stringified object), not a nested
object.

### POST `secure/remember-me` — remember this device

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": "123e4567-e89b-12d3-a456-426614174000",
  "queryParams": {}
}
```

---

## Password reset

### POST `secure/resetpassword/v2/request` — start a password reset

**Request body:**

```json
{
  "username": "user@example.com",
  "queryParams": {}
}
```

### POST `secure/resetpassword/v2/confirm` — confirm a password reset

**Request body:**

```json
{
  "username": "user@example.com",
  "activationCode": "code-from-email",
  "newPassword": "new-secret",
  "queryParams": {}
}
```

---

## Two-factor authentication (2FA)

Degiro's login is a **two-step protocol**. Step 1 is always the password
login (`secure/login`). The server then decides, per account, whether the
login is complete or a second factor is required. The decision is signalled
in the **error** response's `statusText` (the `code` field of the web app's
`LoginError`), which the web app uses to pick the 2FA UI.

### Flow

```
POST secure/login  {username, password, ...}
        │
        ├─ 200 OK  → done (no 2FA, or device already trusted)
        │
        └─ error, statusText =
             ├─ totpNeeded        → POST secure/login/totp      (authenticator app)
             ├─ smsNeeded         → POST secure/login/sms-new   (request SMS)
             │                          then POST secure/login/sms (verify SMS)
             ├─ inAppTOTPNeeded   → POST secure/login/sms-new   (autoSendToken:false)
             │                          then poll POST secure/login/in-app
             ├─ jointAccountPersonNeeded → re-POST secure/login with personId
             └─ (other)           → terminal error (see statusText table)
```

The 2FA request bodies **repeat `username` and `password`** — the server does
not keep a partial login state keyed by a token; the second factor is
validated together with the credentials. (The in-app flow additionally carries
an `inAppToken` returned by the `sms-new` call.)

### POST `secure/login/totp` — verify an authenticator-app TOTP code

**Request body:**

```json
{
  "username": "user@example.com",
  "password": "secret",
  "personId": 123,
  "queryParams": {},
  "deviceId": "uuid",
  "oneTimePassword": "123456",
  "solution": null,
  "saveDevice": false
}
```

* `oneTimePassword` — the 6-digit code from the TOTP authenticator app
  (validated client-side against `^\d{6}$`).
* `personId` — required for joint accounts (from the `jointAccountPersonNeeded`
  step); `null` otherwise.
* `saveDevice` — `true` to have the device remembered (skips 2FA next time).

**Response:** `200 OK` with the standard login payload (`intAccount`,
`sessionId`, `userTokens`, ...) on success; an error with a `statusText`
(e.g. `badCredentials`, `totpNeeded` again if the code was wrong) on failure.

### POST `secure/login/sms-new` — request an SMS code (or start in-app flow)

**Request body:**

```json
{
  "username": "user@example.com",
  "password": "secret",
  "personId": null,
  "deviceId": "uuid",
  "queryParams": {},
  "confirmation": true,
  "solution": null
}
```

* `confirmation` — `true` for the SMS flow.
* `autoSendToken` — when present and `false`, this starts the **in-app TOTP**
  flow instead of sending an SMS; the response then carries an `inAppToken`
  (in the error `meta`) that the in-app verification step uses.

**Response:** on the SMS path the server sends the SMS and returns an error
with `statusText: "smsNeeded"` (the code is not in the response — it arrives
by SMS). On the in-app path the response `meta` carries `inAppToken`.

**Resend backoff:** the web app re-requests the SMS with an exponential
backoff of `2^n * 30` seconds (n = number of resends). A library should
respect a similar delay before re-requesting to avoid triggering the
rate-limit / lockout (see `settings` below).

### POST `secure/login/sms` — verify the SMS code

**Request body:**

```json
{
  "username": "user@example.com",
  "password": "secret",
  "personId": null,
  "inAppToken": null,
  "queryParams": {},
  "deviceId": "uuid",
  "smsCode": "123456",
  "solution": null,
  "saveDevice": false
}
```

* `smsCode` — the 6-digit code received by SMS.
* `inAppToken` — `null` for the SMS flow (set for the in-app flow).

**Response:** `200 OK` with the login payload on success.

### POST `secure/login/in-app` — verify an in-app (Degiro app) TOTP

Used when the account's 2FA is the Degiro mobile app. The flow is:

1. `POST secure/login/sms-new` with `autoSendToken: false` → returns
   `inAppToken` (in the error `meta`).
2. Poll `POST secure/login/in-app` every **5 s** until the user approves in
   the app (or declines / the code goes invalid).

**Request body:**

```json
{
  "username": "user@example.com",
  "password": "secret",
  "personId": null,
  "deviceId": "uuid",
  "queryParams": {},
  "inAppToken": "token-from-sms-new"
}
```

**Response:** `200 OK` with the login payload once approved. Errors:
`inAppTOTPDeclined` (user tapped "no"), `inAppTOTPInvalid` (token expired —
re-run step 1).

### POST `secure/login/device` — login with a device pass-code

Used when the account is configured for a **device pass-code** (a 6-digit
code shown in the Degiro app / on a trusted device) instead of TOTP/SMS.

**Request body:**

```json
{
  "username": "user@example.com",
  "deviceId": "uuid",
  "queryParams": {},
  "isBiometricLogin": false,
  "passCode": "123456"
}
```

Note: this body does **not** include the password — the pass-code is the
second factor for an already-credential-checked device.

### POST `secure/device/passCode` — request a device pass-code (reset)

**Request body:** `{ "username": "user@example.com", "queryParams": {} }`
with a `sessionId` in the request config. Sends a pass-code to the trusted
device so the user can complete a `secure/login/device` login.

### POST `secure/remember-me` — remember this device

**Request body:** `{ "username": "user@example.com", "queryParams": {} }`
with a `sessionId` in the request config. Marks the current device as
trusted so future logins skip 2FA.

### `userTokens` — device trust

The login response carries `userTokens` (a JSON string). The web app stores
it in `localStorage` and **merges it back into the next login body**. When
present, the server recognises the device and skips the 2FA step. A library
that wants "remember me" behaviour should persist `userTokens` and include
them in subsequent `secure/login` calls.

### `settings` — login settings (rate-limit / lockout config)

Full URL: `https://trader.degiro.nl/login/settings` (no auth).

**Response:**

```json
{
  "data": {
    "siteKey": "FCMQVOLP84V24O9L",
    "failedAttemptsThreshold": 4,
    "humanIdentificationThreshold": 3,
    "maxLoginAttempts": 7,
    "startLockoutMinutes": 1
  }
}
```

* `siteKey` — the hCaptcha site key. After `failedAttemptsThreshold` failed
  logins the server starts requiring a captcha (`solution`); after
  `maxLoginAttempts` it locks the account for `startLockoutMinutes`.
* **Library guidance:** treat `captchaRequired` as a hard stop (the library
  cannot solve hCaptcha), and back off aggressively on repeated failures to
  stay under `maxLoginAttempts`.

---

## iDEAL / iex integration

### POST `secure/iex/connect` — connect an iDEAL/iex session

### POST `secure/iex/generateReturnUrlParams` — generate return-URL params

Both are used by the iDEAL bank-login flow. Bodies are not fully mapped yet.

---

## Settings

### `settings` — login settings

See the [2FA section](#two-factor-authentication-2fa) — `settings` returns the
hCaptcha site key and the rate-limit / lockout thresholds.

---

## Logout

Verified against the live web app (captured from the browser's network log
when clicking **Déconnexion**).

### GET `trading/secure/logout` — end the session

Full URL: `https://trader.degiro.nl/trading/secure/logout;jsessionid=<sessionId>?intAccount=<intAccount>&sessionId=<sessionId>`

Method: **GET** (not POST).

Auth: **both** forms are sent — the `;jsessionid=<sessionId>` path segment
*and* the `intAccount` / `sessionId` query parameters. The `trading` service
requires the path form (query-only is rejected with 401); the web app sends
both, so the library does the same.

Response: HTTP **200** with a plain-text (non-JSON) body. The web app then
redirects to the login page with `?reason=user_logout`; the library does not
replicate the redirect.

**Use:** `DegiroClient.logout()` issues this single request, then clears the
client's in-memory session state. The API client does not persist or delete
application-managed session data. The request is best-effort: a failure
(e.g. the session already expired) is swallowed, and the local cleanup still
runs.

---

## Portfolio & cash endpoints

These endpoints are verified against the live web app and implemented in the
library. They answer the two questions the web UI answers on its home page:
**"what is my total account value?"** and **"how much cash do I have?"**

### GET `secure/config` — service configuration

Full URL: `https://trader.degiro.nl/login/secure/config`
Auth: query params (`intAccount`, `sessionId`).

Returns the base URLs of every backend service plus the current session
identifiers:

```json
{
  "tradingUrl": "https://trader.degiro.nl/trading/secure/",
  "reportingUrl": "https://trader.degiro.nl/portfolio-reports/secure/",
  "portfolioMetricsUrl": "https://trader.degiro.nl/portfolio-metrics/",
  "paUrl": "https://trader.degiro.nl/pa/secure/",
  "sessionId": "7840D022570D6C090D9E2A7BD0FA2E33.prod_dcv_ch59_3",
  "clientId": 1240222,
  "...": "other service URLs and feature flags"
}
```

**Use:** the web app calls this right after login and uses the returned URLs
for all subsequent calls. The library does the same
(`DegiroClient.get_config()`), which also refreshes `service_urls`.

### GET `trading/secure/v5/account/info/{intAccount}` — account metadata

Full URL: `https://trader.degiro.nl/trading/secure/v5/account/info/11061182;jsessionid=<sessionId>`
Auth: **path jsessionid** (the query-param form returns 401).

```json
{
  "data": {
    "clientId": 1240222,
    "baseCurrency": "EUR",
    "marginType": "SPENDING_LIMIT",
    "currencyPairs": {
      "EURUSD": { "id": 1, "price": "1.0969" },
      "EURGBP": { "id": 2, "price": "0.8512" }
    },
    "cashFunds": { "EUR": [ { "id": 1, "name": "..." } ] }
  }
}
```

**Use:** `baseCurrency` tells you which currency the UI's "Total Compte" and
"Espace libre" are shown in; `currencyPairs` are the FX rates (prices are
**strings**, `EURUSD` = "1 EUR in USD") used to convert per-currency cash
balances into the base currency. `AccountInfo.convert_to_base(amount,
currency)` uses a source-to-base pair as a multiplier or the inverse pair as a
divisor, and returns `None` when no rate is available.
`DegiroClient.get_account_info()`.

### GET `portfolio-metrics/secure/api/v1/portfolio/value` — total account value

Full URL: `https://trader.degiro.nl/portfolio-metrics/secure/api/v1/portfolio/value?period=ONE_YEAR&intAccount=...&sessionId=...`
Auth: query params.

**Query params:** `period` — one of `ONE_MONTH`, `THREE_MONTHS`, `SIX_MONTHS`,
`ONE_YEAR`, `TWO_YEARS`, `THREE_YEARS`.

**Response:** a JSON array of points, **newest first**:

```json
[
  { "date": "2026-11-26", "value": 12345.67 },
  { "date": "2026-11-25", "value": 12300.00 }
]
```

**Use:** the latest point equals the "Total Compte" figure in the web UI
(cash + positions + pending). `DegiroClient.get_portfolio_value(period)`.

There is a sibling endpoint `secure/api/v1/portfolio/availability` (same
service, same auth) that reports which periods are available for the account.

### GET `portfolio-reports/secure/v6/accountoverview` — cash movements (the cash endpoint)

Full URL: `https://trader.degiro.nl/portfolio-reports/secure/v6/accountoverview?fromDate=01/01/2026&toDate=26/11/2026&intAccount=...&sessionId=...`
Auth: query params.

**Query params:** `fromDate` and `toDate` are **both required** and must be in
`DD/MM/YYYY` format (Spring `LocalDate` parsing — ISO dates or missing dates
return HTTP 500).

**Response:**

```json
{
  "data": {
    "cashMovements": [
      {
        "id": 123,
        "type": "CASH_TRANSACTION",
        "currency": "EUR",
        "date": "2026-10-04T14:11:35+02:00",
        "valueDate": "2026-10-04",
        "description": "Virement",
        "change": 100.00,
        "balance": {
          "total": 0.11,
          "flatexCash": 0.11,
          "unsettledCash": 0.0,
          "cashFund": [ { "id": 1, "participation": 0.0, "price": 1.0 } ]
        }
      }
    ]
  }
}
```

**Key insight:** each movement carries the **running per-currency balance
*after* the movement** (`balance`). Therefore the **latest movement per
currency is the current cash position** — this is exactly what the UI shows
as "Espace libre" (free cash). `change` is sometimes absent (e.g.
`FLATEX_CASH_SWEEP` entries); `balance` is always present. When the account
had no movements in the range the response is `{ "data": {} }`.

**Use:** `DegiroClient.get_cash_movements(from_date, to_date)` returns the
raw movements; `DegiroClient.get_cash()` derives the current cash: latest
balance per currency, plus a base-currency total using the `account/info`
FX rates (best-effort — if the FX call fails, unconverted amounts are summed
as-is).

### GET `portfolio-reports/secure/v4/transactions` — trade transactions

Full URL: `https://trader.degiro.nl/portfolio-reports/secure/v4/transactions?fromDate=...&toDate=...&intAccount=...&sessionId=...`
Auth: query params. Same `DD/MM/YYYY` date convention as `accountoverview`.

**Use:** executed trades and other account transactions from the "Orders &
trades" page. The response's `data` field may be an object keyed by numeric
strings or a list of transaction objects; the library accepts either shape.

### GET `pa/secure/v3/ca/{intAccount}` — personal account data

Full URL: `https://trader.degiro.nl/pa/secure/v3/ca/11061182?intAccount=...&sessionId=...`
Auth: query params.

**Use:** account-holder / contract data for the "My account" pages. Not yet
wrapped in the library.

### GET `pa/secure/client` — current user/account configuration

Full URL: `https://trader.degiro.nl/pa/secure/client?sessionId=...`

The login response may omit `intAccount`; this endpoint returns it inside
`data` (along with client/account profile fields). The library calls it only
when the login response includes a session id but no account id.

### GET `trading/secure/v5/update/{intAccount}` — current positions (the positions endpoint)

Full URL: `https://trader.degiro.nl/trading/secure/v5/update/11018948;jsessionid=DF76BB...prod_dcv_ch65_4?portfolio=0&totalPortfolio=0&orders=0&transactions=0`
Auth: **path jsessionid** — the session id is appended to the path as
`;jsessionid={sessionId}` *before* the `?`. The query-param form
(`?intAccount=...&sessionId=...`) returns **401** on this endpoint, so the
`trading` service must be called with `auth_style="path"`.

This is the endpoint behind the live "Portfolio" page. The web app does not
use a WebSocket: a Web Worker long-polls this URL every ~2 s. Each of the four
query params is a **revision** (a `lastUpdated` timestamp). Passing `0` for a
section requests a **full snapshot** of that section; passing the last seen
`lastUpdated` requests only the rows that changed since then (incremental
update). For a one-shot read of the current portfolio, request all four as `0`.

**Query params (revisions):** `portfolio`, `totalPortfolio`, `orders`,
`transactions` — each `0` (full snapshot) or a `lastUpdated` value (delta).

**Response:** an object with the four sections, each shaped
`{ lastUpdated, name, value, isAdded }`:

```json
{
  "orders":         { "lastUpdated": 0, "name": "orders",         "value": [], "isAdded": true },
  "transactions":   { "lastUpdated": 0, "name": "transactions",   "value": [], "isAdded": true },
  "portfolio":      { "lastUpdated": 0, "name": "portfolio",      "value": [ ...position rows... ], "isAdded": true },
  "totalPortfolio": { "lastUpdated": 0, "name": "totalPortfolio", "value": [ ...cash aggregates... ], "isAdded": true }
}
```

**`portfolio.value`** — an array of position rows. Each row is
`{ id, isAdded, name: "positionrow", value: [ {name, value}, ... ] }`: the
row's fields are carried as a **list of `{name, value}` pairs** (not a flat
object), so a parser must fold them into a dict. Both `PRODUCT` and `CASH`
rows use the same 15 fields. Field entries without a `value` are ignored,
because update responses can include valueless markers:


| field | type | meaning |
| --- | --- | --- |
| `id` | string | product id (key into `productsearch/.../products/info`) |
| `positionType` | string | `"PRODUCT"` or `"CASH"` |
| `size` | number | units held (0 = closed/flat position) |
| `price` | number | current price in the position currency |
| `value` | number | market value in the **base currency** (EUR) |
| `accruedInterest` | number \| null | accrued interest (cash positions) |
| `plBase` | object | signed P/L basis amount per base currency, e.g. `{"EUR": -266.24}`; add it to `value` for total P/L |
| `todayPlBase` | object | today's P/L per base currency |
| `portfolioValueCorrection` | number | value correction (usually 0) |
| `breakEvenPrice` | number | break-even price in the position currency |
| `averageFxRate` | number | average FX rate applied (1 for base-currency) |
| `realizedProductPl` | number | lifetime realized product P/L |
| `realizedFxPl` | number | lifetime realized FX P/L |
| `todayRealizedProductPl` | number | today's realized product P/L |
| `todayRealizedFxPl` | number | today's realized FX P/L |

For an open position, latent P/L is `value + sum(plBase) -
realizedProductPl - realizedFxPl`. The raw `plBase` amount alone is not the
latent P/L. Closed positions have no latent P/L.

Rows with `size == 0` are **closed/flat** positions (history). The current
holdings are the rows with `size != 0`. **The rows carry no product name,
ticker or ISIN** — those must be resolved from the product id via the
`productsearch` service (`products/info`), which is a separate lookup.

**`totalPortfolio.value`** — a flat array of `{name, value, isAdded}` cash
aggregates (not name/value-pair rows): `degiroCash`, `flatexCash`,
`totalCash`, `totalDepositWithdrawal`, `todayDepositWithdrawal`,
`cashFundCompensationCurrency`, `cashFundCompensation`,
`cashFundCompensationWithdrawn`, `cashFundCompensationPending`,
`todayNonProductFees`, `totalNonProductFees`, `freeSpaceNew` (per-currency
object, e.g. `{"EUR": 540.82, "USD": 0, ...}`), `pendingSettlement`,
`cryptoTotalCash`. `totalCash` matches the "EUR cash" figure in the UI.

**Use:** `DegiroClient.get_positions()` returns the current holdings (rows
with `size != 0`) as `Position` objects; `include_closed=True` also returns
the flat rows.

### GET `productsearch/secure/v1/products/info` — product metadata (name, ticker, ISIN)

The positions endpoint only carries each product's numeric `id`. This
endpoint resolves one or more ids to their human-readable metadata. The web
app calls it (with a 20-minute client-side cache) whenever it needs to label
a position.

**Request**

```
GET https://trader.degiro.nl/productsearch/secure/v1/products/info
    ?intAccount={intAccount}
    &sessionId={sessionId}
    &productIds={id1,id2,...}
```

* **Auth:** query-param style — `intAccount` **and** `sessionId` are both
  required (omitting `sessionId` returns `400 Bad Request`). This is the
  same style as `portfolio-metrics` / `portfolio-reports`, *not* the
  `;jsessionid=` path form used by the `trading` service.
* **`productIds`:** a **comma-separated** list of product ids (the same
  string ids that appear in `Position.id`). The web app batches ids in
  groups of **500** per request; a large list should be split the same way.

**Response** — `200 OK`

```json
{
  "data": {
    "1140761": {
      "id": "1140761",
      "name": "FormFactor Inc",
      "isin": "US3463751087",
      "symbol": "FORM",
      "currency": "USD",
      "category": "D",
      "productTypeId": 1,
      "contractSize": 1,
      "active": true,
      "tradable": true,
      "exchangeId": "...",
      "closePrice": "...",
      "closePriceDate": "..."
    },
    "4629": { "id": "4629", "name": "thyssenkrupp AG", "isin": "DE0007500001", "symbol": "TKA", "currency": "EUR", "category": "C", "productTypeId": 1, "contractSize": 1, "active": true }
  }
}
```

`data` is an **object keyed by product id (string)**. Each value is a product
object; the fields the library models are:

| field | type | meaning |
| --- | --- | --- |
| `id` | string | product id (matches the key) |
| `name` | string | display name, e.g. `"FormFactor Inc"` |
| `isin` | string | International Securities Identification Number |
| `symbol` | string | ticker symbol, e.g. `"FORM"` |
| `currency` | string | trading currency of the product, e.g. `"USD"` |
| `category` | string | Degiro product category code (e.g. `"D"`, `"C"`) |
| `productTypeId` | number | Degiro product type id |
| `contractSize` | number | contract size (1 for most stocks/ETFs) |
| `active` | boolean | whether the product is currently active |

The response also carries many trading-detail fields (`tradable`,
`exchangeId`, `closePrice`, `orderTimeTypes`, `buyOrderTypes`, ...) that the
library does not model. Ids the service does not know are simply **absent**
from `data`.

**Use:** `DegiroClient.get_product_info([id, ...])` returns
`{id: ProductInfo}` (batched in 500s). `DegiroClient.get_positions(
with_product_info=True)` resolves every position's product and attaches it to
`Position.product`.

---

## Error statusText codes

The `statusText` field on login responses uses these values (from the web app
enum). The library maps the common ones to specific exceptions.

| statusText | Meaning | Library exception |
| --- | --- | --- |
| `badCredentials` | Wrong username or password | `BadCredentialsError` |
| `captchaRequired` | Too many failed attempts, captcha needed | `CaptchaRequiredError` |
| `accountBlocked` | Account is blocked | `AccountBlockedError` |
| `accountBlockedPassCode` | Blocked, pass-code required | `AccountBlockedError` |
| `accountIncomplete` | Account setup incomplete | `AccountBlockedError` |
| `addressConfirmationRequired` | Address must be confirmed | `AccountBlockedError` |
| `clientInWaitingList` | Client is on a waiting list | `AccountBlockedError` |
| `jointAccountPersonNeeded` | A joint-account person must be selected | `AccountBlockedError` |
| `totpNeeded` | **2FA:** authenticator-app TOTP required → `secure/login/totp` | `TotpRequiredError` |
| `smsNeeded` | **2FA:** SMS code required → `secure/login/sms-new` + `secure/login/sms` | `SmsRequiredError` |
| `inAppTOTPNeeded` | **2FA:** Degiro-app TOTP required → `secure/login/sms-new` + `secure/login/in-app` | `InAppTotpRequiredError` |
| `inAppTOTPDeclined` | In-app TOTP declined by the user | `InAppTotpDeclinedError` |
| `inAppTOTPInvalid` | In-app TOTP token expired | `InAppTotpInvalidError` |
| `activationCodeDoesNotMatch` | Activation code is wrong | `LoginError` |
| `certificateTestNeeded` | Certificate test required | `LoginError` |
| `confirmationPasswordDoesNotMatch` | Confirmation password mismatch | `LoginError` |
| `emailDoesNotMatch` | Email does not match | `LoginError` |
| `KeyPermanentlyInvalidatedException` | Key permanently invalidated | `LoginError` |
| `HTTP_AUTH_ERROR` | Generic auth error | `LoginError` |

Any unrecognised `statusText` is raised as a generic `LoginError` carrying the
raw payload.

---

## Endpoint index

| Key | Path | Purpose |
| --- | --- | --- |
| `loginByPassword` | `secure/login` | Login with username + password |
| `loginByPassCode` | `secure/login/device` | Login with a device pass-code |
| `loginByTotp` | `secure/login/in-app` | Login with in-app TOTP |
| `otpCheck` | `secure/login/totp` | Verify a TOTP code |
| `smsCheck` | `secure/login/sms` | Verify an SMS code |
| `requestLoginWithSms` | `secure/login/sms-new` | Request an SMS login code |
| `passCode` | `secure/device/passCode` | Request a device pass-code |
| `device` | `secure/device` | Register / update device info |
| `rememberDevice` | `secure/remember-me` | Remember this device |
| `passwordReset` | `secure/resetpassword/v2/request` | Start a password reset |
| `passwordResetConfirmation` | `secure/resetpassword/v2/confirm` | Confirm a password reset |
| `iexConnect` | `secure/iex/connect` | iDEAL/iex connect |
| `iexReturnUrlParams` | `secure/iex/generateReturnUrlParams` | iDEAL/iex return-URL params |
| `loginSettings` | `settings` | Login settings |
| `userConfig` | `pa/secure/client` | Resolve account identifiers after login (no portfolio-list endpoint exists; see [Portfolio / account list](#portfolio--account-list)) |
| `config` | `login/secure/config` | Service base URLs + session ids (GET, query auth) |
| `accountInfo` | `trading/secure/v5/account/info/{intAccount}` | Base currency, margin type, FX rates (GET, **path jsessionid**) |
| `positionsUpdate` | `trading/secure/v5/update/{intAccount}` | Current positions + cash aggregates (GET, **path jsessionid**, revision params) |
| `productInfo` | `productsearch/secure/v1/products/info` | Product name/ticker/ISIN by id (GET, query auth, `productIds` comma list, batched 500) |
| `portfolioValue` | `portfolio-metrics/secure/api/v1/portfolio/value` | Total account value time series (GET, query auth) |
| `portfolioAvailability` | `portfolio-metrics/secure/api/v1/portfolio/availability` | Available value periods (GET, query auth) |
| `accountOverview` | `portfolio-reports/secure/v6/accountoverview` | Cash movements → current cash (GET, query auth, `DD/MM/YYYY` dates) |
| `transactions` | `portfolio-reports/secure/v4/transactions` | Executed trades (GET, query auth, `DD/MM/YYYY` dates) |
| `personalAccount` | `pa/secure/v3/ca/{intAccount}` | Account-holder / contract data (GET, query auth) |
| `logout` | `trading/secure/logout` | End the session (GET, **path jsessionid** + query params, 200 text) |

