# degiro_api

Async Python client for the [Degiro](https://www.degiro.nl) web API
(`trader.degiro.nl`).

This library wraps the HTTP endpoints used by the official Degiro trader web
app. It is designed to be embedded in larger projects (for example an MCP
server) and to behave like a regular browser: requests are sent sequentially
with browser-like headers and a shared cookie jar, so the traffic mimics a
human navigating the site.

> **Disclaimer** — This is an unofficial client built by observing the public
> web app. It is not affiliated with or endorsed by Degiro. Use it only with
> your own account and at your own risk.

## Features

- **Login** with username and password (async).
- **Authenticated calls** to the secure endpoints (portfolio, news, …) using
  the `intAccount` / `sessionId` session parameters.
- **Transactions and cash movements**: download the transaction ledger and
  the cash ledger, with classification of cash movements (dividends, dividend
  tax withholding, cash-in/cash-out, currency conversions) based on
  multilingual transaction labels.
- **Exchange dictionary**: resolve market/exchange identifiers to human-readable
  names via `get_exchanges()`.
- Structured exceptions for the common failure modes (bad credentials,
  captcha required, account blocked, session expired).
- Optional device tokens (`userTokens`) to keep a device recognised across
  logins.

## Capabilities

The client advertises its supported features through the
[`connectors_contract`](../connector) `Capabilities`
descriptor, so generic
connector consumers can check what is available before calling an
operation:

```python
from degiro_api import DegiroClient

client = DegiroClient()
print(client.broker)        # "degiro"
print(client.capabilities)
# Capabilities(
#     two_factor=True,
#     two_factor_methods=(TOTP, SMS, IN_APP, DEVICE_PASSCODE),
#     session_persistence=False,   # the application owns session storage
#     multiple_accounts=False,     # one portfolio per Degiro account
#     positions=True,
#     transactions=True,
#     cash=True,
#     portfolio_value_history=True,
# )
```

## Project structure

```text
degiro_api/
└── src/
    ├── degiro_api/
    │   └── mixins/
    └── tests/
```

## Installation

```bash
pip install -e .
```

Requires Python 3.10+ and `httpx`. The API client does not persist sessions
or credentials; applications that need persistence are responsible for
storing returned `Session` objects securely.

## Usage

```python
import asyncio
from degiro_api import DegiroClient, BadCredentialsError

async def main():
    async with DegiroClient() as client:
        try:
            result = await client.login("your-username", "your-password")
        except BadCredentialsError as exc:
            print("Login failed:", exc.remaining_attempts, "attempts left")
            return

        session = result.session

        # Authenticated call (example):
        data = await client.get("/pa/secure/clienttasks")
        print(data)

asyncio.run(main())
```

### Keeping a device recognised

The login response may contain `userTokens`. Store them (e.g. in a file or
database) and pass them back on the next login to reduce the chance of being
asked for a device pass-code:

```python
tokens = result.session.user_tokens
# ... persist tokens ...
client = DegiroClient(user_tokens=stored_tokens, device_id=stored_device_id)
```

### Managing authenticated sessions

The client keeps the active session in memory. To use a session restored from
application-managed storage, pass it to `set_session`:

```python
client = DegiroClient()
client.set_session(stored_session)
data = await client.get("/pa/secure/clienttasks")
```

The application is responsible for persisting the session returned by
`login`, including `sessionId`, `intAccount`, `userTokens`, and the device
id. `logout()` clears the client's in-memory session but does not delete any
application-managed copy.

## Documentation

See [API.md](API.md) for the endpoint reference.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```
