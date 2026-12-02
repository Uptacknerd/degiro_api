# 2FA login

The full flow is documented in `API.md` ("Two-factor authentication"). Step 1
is always `secure/login`; the `statusText` of the error response selects the
second factor.

- [x] `totpNeeded` → `login_totp(code)` → `POST secure/login/totp` (body
      repeats `username`/`password` + `oneTimePassword`).
- [x] `smsNeeded` → `request_sms_code()` → `POST secure/login/sms-new`
      (resend backoff `2^n * 30 s`), then `login_sms(code)` →
      `POST secure/login/sms`.
- [x] `inAppTOTPNeeded` → `request_in_app_token()` → `POST
      secure/login/sms-new` with `autoSendToken:false` (returns `inAppToken`),
      then `login_in_app()` → poll `POST secure/login/in-app` every 5 s.
- [x] `secure/login/device` (device pass-code) + `secure/device/passCode`
      (pass-code reset) — lower priority.
- [x] `secure/remember-me` + persisting `userTokens` for "remember me".
- [x] New exceptions: `TotpRequiredError`, `SmsRequiredError`,
      `InAppTotpRequiredError`, `InAppTotpDeclinedError`,
      `InAppTotpInvalidError` (mapped from `statusText` in `_login_error`).
- [x] Decide API shape: separate explicit methods vs. a single `login()` that
      auto-detects the factor and prompts for the code. Leaning toward
      explicit methods + a `login()` that raises the specific `*RequiredError`.
- [x] `settings` endpoint — **mapped** (hCaptcha `siteKey` + rate-limit /
      lockout thresholds). Wrap as `DegiroClient.get_login_settings()`.

# Session persistence (OS keyring)

- [x] Add `keyring` dependency.
- [x] `session_store.py`: `save_session` / `load_session` / `delete_session`
      (service `degiro`, per-username entry, JSON payload of
      `intAccount`/`sessionId`/`userTokens`/`deviceId`).
- [x] Save the session in the keyring on every successful login
      (`_finish_login`), best-effort (a keyring failure never breaks login).
- [x] Remove the stored session on `logout()`.
- [x] `DegiroClient.restore_session(username)` to reuse a saved session
      without re-authenticating.
- [x] Unit tests with a fake in-memory keyring (never the real OS keyring).

# Logout

- [x] Reverse-engineer the web app's logout (JS bundle + live browser
      capture): **GET** `trading/secure/logout;jsessionid=<sessionId>` with
      `intAccount`/`sessionId` query params → 200 text, then redirect to the
      login page (`reason=user_logout`).
- [x] Fix `DegiroClient.logout()` to send that exact request (was a guessed
      POST to the login base URL).
- [x] Document the endpoint in `API.md` ("Logout" + endpoint index).
- [x] Unit test asserting the GET method, trading-service URL, and both auth
      forms.

# Dividends
- [x] Get the dividend events (date, amount, fees, taxes) via
      `DegiroClient.get_dividends()` — filters `v4/transactions` for
      type ids 100, 107, 114.
- [ ] Future (incoming) dividends — no endpoint found yet.

# Cash in / out
- [x] Get the history of cash in and cash out via
      `DegiroClient.get_cash_flows()` — filters `v6/accountoverview`
      for `CASH_TRANSACTION` movements with a non-None `change`.

# Buy / sell assets
- [x] Get the history of buy/sell transactions via
      `DegiroClient.get_trades()` — filters `v4/transactions` for
      `transactionTypeId == 0`.

# CLI session reuse

- [x] All CLI query commands restore the keyring session via
      `restore_session()` and skip the password prompt when one is stored.
- [x] No stored session → error telling the user to run `degiro login` first
      (nonzero exit).
- [x] Stored session expired (`SessionExpiredError` on the query) → fail with
      "Session expired. Log in again." (nonzero exit, no prompt); only
      `degiro login` asks for input.
- [x] `login` keeps its always-full-login behavior; `logout` unchanged.
- [x] Unit tests with a fake client (stored / missing / expired session).

# Completed
- Split `DegiroClient` endpoint groups into documented mixins.
- Added the read-only `degiro` terminal client for login, account/config,
  portfolio values/positions, product lookups, transactions/trades/dividends,
  cash balances/movements/flows, and logout.
- Exposed the implemented API's portfolio, product, cash-flow, transaction,
  trade, and dividend queries as MCP tools.



