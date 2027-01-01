# TODO

## Complete

### 2FA login

The full flow is documented in `API.md` ("Two-factor authentication"). Step 1
is always `secure/login`; the `statusText` of the error response selects the
second factor.

- [x] `totpNeeded` → `login_totp(code)` → `POST secure/login/totp` (body repeats
  `username`/`password` + `oneTimePassword`).
- [x] `smsNeeded` → `request_sms_code()` → `POST secure/login/sms-new`
  (resend backoff `2^n * 30 s`), then `login_sms(code)` →
  `POST secure/login/sms`.
- [x] `inAppTOTPNeeded` → `request_in_app_token()` → `POST
  secure/login/sms-new` with `autoSendToken:false` (returns `inAppToken`),
  then `login_in_app()` → poll `POST secure/login/in-app` every 5 s.
- [x] `secure/login/device` (device pass-code) + `secure/device/passCode`
  (pass-code reset).
- [x] `secure/remember-me` + persisting `userTokens` for "remember me".
- [x] Exceptions: `TotpRequiredError`, `SmsRequiredError`,
  `InAppTotpRequiredError`, `InAppTotpDeclinedError`,
  and `InAppTotpInvalidError`, mapped from `statusText` in `_login_error`.
- [x] API shape uses explicit methods plus `login()` raising the specific
  `*RequiredError`.
- [x] `settings` endpoint mapped for hCaptcha `siteKey` and rate-limit / lockout
  thresholds; wrapped as `DegiroClient.get_login_settings()`.

### Session persistence ownership

The API previously persisted sessions in the OS keyring. That responsibility
has moved to `degiro_cli`; the API now keeps sessions in memory and accepts
application-restored sessions through `DegiroClient.set_session`.

#### Historical API-owned implementation (removed)

- [x] Added the `keyring` dependency.
- [x] `session_store.py` implemented `save_session`, `load_session`, and
  `delete_session` using per-username JSON entries.
- [x] Successful logins saved sessions via `_finish_login`.
- [x] `logout()` removed the stored session.
- [x] `DegiroClient.restore_session(username)` reused a saved session.
- [x] Unit tests used a fake in-memory keyring, never the real OS keyring.

#### Current ownership

- [x] Removed the API's `keyring` dependency and keyring integration.
- [x] CLI now saves, loads, and deletes session data in its own keyring store.
- [x] MCP keeps sessions only in its shared client for the current process.
- [x] API tests cover session injection and logout without persistent storage.
- [ ] Publish a versioned API release documenting the session-storage migration.

### Logout

- [x] Reverse-engineered logout using the web app and browser capture:
  `GET trading/secure/logout;jsessionid=<sessionId>` with
  `intAccount` and `sessionId` query parameters, followed by the
  `reason=user_logout` login-page redirect.
- [x] `DegiroClient.logout()` sends the verified request.
- [x] Documented the endpoint in `API.md` ("Logout" and endpoint index).
- [x] Unit test verifies the GET method, trading-service URL, and both auth forms.

### Dividends

- [x] `DegiroClient.get_dividends()` returns dividend events (date, amount, fees,
  and taxes) by filtering `v4/transactions` for type IDs 100, 107, and 114.

### Cash in / out

- [x] `DegiroClient.get_cash_flows()` returns cash-in and cash-out history by
  filtering `v6/accountoverview` for `CASH_TRANSACTION` movements with a
  non-None `change`.

### Buy / sell assets

- [x] `DegiroClient.get_trades()` returns buy/sell history by filtering
  `v4/transactions` for `transactionTypeId == 0`.

### CLI session reuse

- [x] All CLI query commands restore sessions from the CLI-owned keyring and
  skip password prompts.
- [x] Missing sessions return a nonzero error directing the user to
  `degiro login`.
- [x] Expired sessions return "Session expired. Log in again." with a nonzero
  exit and no prompt.
- [x] Login always performs a full login; logout remains unchanged.
- [x] Unit tests cover stored, missing, and expired sessions with a fake client.

### Portfolio list (`get_portfolios` / `degiro portfolios`)

- [x] Research: Degiro has **no multi-portfolio endpoint** — each account has
  a single `intAccount` (see `API.md`, "Portfolio / account list"). The web
  UI's account switcher is client-side only (localStorage usernames).
- [x] `DegiroClient.get_portfolios()` returns a list with one `Portfolio`
  entry (the logged-in account's `intAccount` plus best-effort
  `base_currency`); the list shape is forward-compatible with
  multi-portfolio brokers.
- [x] `degiro portfolios` CLI command (text and `--json` output) prints the
  list; missing-session and API-failure paths covered by tests.

### Other completed work

- [x] Split `DegiroClient` endpoint groups into documented mixins.
- [x] Added the read-only `degiro` terminal client for login, account/config,
  portfolio values/positions, product lookups, transactions/trades/dividends,
  cash balances/movements/flows, and logout.
- [x] Exposed the implemented API's portfolio, product, cash-flow, transaction,
  trade, and dividend queries as MCP tools.
- [x] Corrected portfolio latent P/L to reconcile market value, `plBase`, and
  realized product/FX P/L; documented the field semantics.
- [x] Added reverse account-FX conversion for portfolio amounts displayed in
  product market currency.

### Open orders (`get_open_orders`)

- [x] `DegiroClient.get_open_orders()` reads the `orders` section of
  `GET trading/secure/v5/update/{intAccount}` (`orders=0`, path jsessionid
  auth) and returns `Order` objects; contract verified from open-source
  clients and documented in `API.md` ("open orders (the `orders` section)").
  Rows use the same `{name, value}` pair encoding as positions;
  `with_product_info=True` batch-resolves product metadata. Not yet
  exercised against the live service.

## In progress

- None.

## To do

- [ ] Future (incoming) dividends — no endpoint found yet.
- [ ] when geting ows in a portfolio, add the name of the marketplace





## Quality control - 2027-01-01

- [x] Remove unused imports, restore fixture re-exports, and fix the `date` redefinition.
- [ ] Reduce priority complexity: `_login_error` (17), `Position.from_row` (14), `Order`/`Order.from_dict` (14/13), `classify_cash_movement` (12).
- [ ] Split the large responsibilities in `src/degiro_api/models.py` (759 lines) and `src/degiro_api/mixins/authentication.py` (557 lines) if they continue to grow.
- [x] Rename unused test callback variables; Ruff and Vulture pass locally.
