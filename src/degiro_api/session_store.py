"""Persist Degiro session data in the operating-system keyring.

After a successful login the session (``intAccount``, ``sessionId``,
``userTokens`` and the device id) is stored in the OS keyring under the
service name :data:`SERVICE_NAME` and the user's username. A later process
can then restore the session with :func:`load_session` without
re-authenticating.

The keyring is a *best-effort* convenience: a failure to read, write or
delete it is logged and swallowed so it never breaks login or logout.
Only the keyring I/O is guarded; a bug in the (de)serialisation of the
payload still raises, so it is not hidden.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import keyring

from degiro_api.models import Session

logger = logging.getLogger(__name__)

#: Keyring service name under which Degiro sessions are stored.
SERVICE_NAME = "degiro"


def _payload(session: Session) -> dict[str, Any]:
    """Return the JSON-serialisable subset of *session* to persist."""
    return {
        "int_account": session.int_account,
        "session_id": session.session_id,
        "username": session.username,
        "device_id": session.device_id,
        "user_tokens": session.user_tokens,
    }


def save_session(session: Session) -> None:
    """Store *session* in the OS keyring (best-effort, never raises)."""
    payload = json.dumps(_payload(session))
    try:
        keyring.set_password(SERVICE_NAME, session.username, payload)
    except Exception as exc:  # noqa: BLE001 - best-effort OS integration
        logger.warning("Could not save Degiro session to the keyring: %s", exc)


def load_session(username: str) -> Session | None:
    """Load the stored session for *username*.

    Returns a :class:`Session`, or ``None`` if nothing is stored, the
    keyring is unavailable, or the stored data is invalid.
    """
    try:
        raw = keyring.get_password(SERVICE_NAME, username)
    except Exception as exc:  # noqa: BLE001 - best-effort OS integration
        logger.warning("Could not read Degiro session from the keyring: %s", exc)
        return None
    if raw is None:
        return None
    try:
        data = json.loads(raw)
        return Session(
            int_account=data["int_account"],
            session_id=data["session_id"],
            username=data["username"],
            device_id=data["device_id"],
            user_tokens=data.get("user_tokens", []),
        )
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("Stored Degiro session is invalid: %s", exc)
        return None


def delete_session(username: str) -> None:
    """Remove the stored session for *username* (best-effort, never raises)."""
    try:
        keyring.delete_password(SERVICE_NAME, username)
    except Exception as exc:  # noqa: BLE001 - best-effort OS integration
        logger.warning("Could not delete Degiro session from the keyring: %s", exc)


__all__ = ["SERVICE_NAME", "save_session", "load_session", "delete_session"]
