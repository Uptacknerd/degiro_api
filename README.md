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
- Structured exceptions for the common failure modes (bad credentials,
  captcha required, account blocked, session expired).
- Optional device tokens (`userTokens`) to keep a device recognised across
  logins.

## Installation

```bash
pip install -e .
```

Requires Python 3.10+ and `httpx` (plus `keyring` for session persistence).

The installation also provides a read-only terminal client:

```bash
degiro --help
```

See [`degiro_cli/README.md`](degiro_cli/README.md) for CLI commands,
credential handling, and output formats.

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
        print("intAccount:", session.int_account)
        print("sessionId:", session.session_id)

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

### Session persistence in the OS keyring

On every successful login the session (`intAccount`, `sessionId`,
`userTokens` and the device id) is saved in the operating-system keyring
(via the [`keyring`](https://pypi.org/project/keyring/) library) under the
service name `degiro`, keyed by the username. A later process can then
restore the session without re-authenticating:

```python
client = DegiroClient()
session = client.restore_session("your-username")
if session is not None:
    data = await client.get("/pa/secure/clienttasks")  # already authenticated
```

The keyring is a best-effort convenience: if it is unavailable (for example
in a headless environment without a keychain backend) the login still
succeeds and a warning is logged. `logout()` removes the stored session.

The low-level helpers are also exported directly:

```python
from degiro_api import save_session, load_session, delete_session
```

## Documentation

See [API.md](API.md) for the endpoint reference.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```
