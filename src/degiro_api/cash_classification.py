"""Label-based classification of Degiro cash movements.

Degiro does not expose a dedicated dividend endpoint for the cash ledger:
dividends, withholding taxes, deposits and withdrawals all appear as
``CASH_TRANSACTION`` rows in ``v6/accountoverview`` whose only semantic
signal is the human-readable ``description`` (localized in the account's
language). This module classifies those rows from multilanguage keyword
phrases, following the approach used by community Degiro tooling.

Classification rules (priority order):

1. ``FLATEX_CASH_SWEEP`` movements and sweep-transfer labels are internal
   bookkeeping (``SWEEP``) and must never be counted as cash flows.
2. Dividend-tax phrases are checked **before** dividend phrases, because
   tax labels contain the dividend keyword (e.g. "Dividendbelasting",
   "Impôts sur dividende").
3. Fees, interest and FX conversions are classified separately so they
   are not mistaken for dividends or cash in/out.
4. When no keyword matches, the sign of ``change`` decides between
   ``CASHIN`` and ``CASHOUT``; a missing ``change`` yields ``UNKNOWN``.

Matching is case-folded with word boundaries so that e.g. "Dividendenfonds"
does not match the keyword "dividende".
"""

from __future__ import annotations

import enum
import re
from collections.abc import Iterable

from degiro_api.models import CashMovement


class CashMovementKind(enum.Enum):
    """Normalized category of a Degiro cash movement."""

    DIVIDEND = "DIVIDEND"
    DIVIDEND_TAX = "DIVIDEND_TAX"
    CASHIN = "CASHIN"
    CASHOUT = "CASHOUT"
    FEE = "FEE"
    INTEREST = "INTEREST"
    FX = "FX"
    SWEEP = "SWEEP"
    UNKNOWN = "UNKNOWN"


# Multilanguage keyword phrases (EN/FR/NL/DE/ES/IT). Order within a category
# does not matter; categories are evaluated in the order below.
_TAX_PHRASES = (
    # EN
    "withholding tax",
    "withholding",
    "dividend tax",
    "dividend withholding",
    # FR
    "impôts sur dividende",
    "impots sur dividende",
    "taxes retenues",
    "retenue à la source",
    "retenue a la source",
    # NL
    "dividendbelasting",
    "transactiebelasting",
    # DE
    "kapitalertragsteuer",
    "quellensteuer",
    "solidaritätszuschlag",
    "solidaritaetszuschlag",
    # ES
    "retención",
    "retencion",
    # IT
    "ritenuta",
)

_DIVIDEND_PHRASES = (
    # EN
    "dividend",
    "dividends",
    "dividend payment",
    "dividend credit",
    # FR
    "dividende",
    "dividendes",
    # NL
    "uitkering",
    "fondsuitkering",
    # DE
    "dividende",
    # ES
    "dividendo",
    # IT
    "dividendo",
    "distribution",
)

_FEE_PHRASES = (
    "transaction fee",
    "transactiekosten",
    "aansluitingskosten",
    "service fee",
    "service-fee",
    "commission",
    "courtage",
    "frais de courtage",
    "frais degiro",
    "externe kosten",
    "stamp duty",
    "b.t.w",
)

_INTEREST_PHRASES = (
    "interest income",
    "flatex interest",
    "interest",
    "rente",
    "zinsen",
)

_FX_PHRASES = (
    "opération de change",
    "operation de change",
    "change de devise",
    "fx credit",
    "fx debit",
    "valuta creditering",
    "valuta debitering",
    "wisselkoers",
)

_CASHIN_PHRASES = (
    # EN
    "deposit",
    # FR
    "versement de fonds",
    "dépôt flatex",
    "depot flatex",
    # NL
    "storting",
    # DE
    "einzahlung",
    # ES
    "depósito",
    "deposito",
)

_CASHOUT_PHRASES = (
    # EN
    "withdrawal",
    "withdraw",
    "payout",
    # FR
    "retrait flatex",
    "retrait",
    # NL
    "terugstorting",
    # DE
    "auszahlung",
    # IT
    "levantamento",
)

_SWEEP_PHRASES = (
    "cash sweep transfer",
    "cash sweep",
    "degiro cash sweep",
)


def _phrase_pattern(phrases: Iterable[str]) -> re.Pattern[str]:
    """Build a case-insensitive word-boundary matcher for *phrases*."""
    alternatives = "|".join(re.escape(p) for p in phrases)
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


_TAX_RE = _phrase_pattern(_TAX_PHRASES)
_DIVIDEND_RE = _phrase_pattern(_DIVIDEND_PHRASES)
_FEE_RE = _phrase_pattern(_FEE_PHRASES)
_INTEREST_RE = _phrase_pattern(_INTEREST_PHRASES)
_FX_RE = _phrase_pattern(_FX_PHRASES)
_CASHIN_RE = _phrase_pattern(_CASHIN_PHRASES)
_CASHOUT_RE = _phrase_pattern(_CASHOUT_PHRASES)
_SWEEP_RE = _phrase_pattern(_SWEEP_PHRASES)


def classify_cash_movement(movement: CashMovement) -> CashMovementKind:
    """Classify one cash movement from its type and description label.

    Returns ``SWEEP`` for internal sweeps, ``DIVIDEND_TAX`` before
    ``DIVIDEND`` (tax labels embed the dividend keyword), then fees,
    interest and FX. Unlabeled movements fall back to the sign of
    ``change`` (``CASHIN``/``CASHOUT``); a missing ``change`` yields
    ``UNKNOWN``.
    """
    if movement.type == "FLATEX_CASH_SWEEP" or _SWEEP_RE.search(movement.description):
        return CashMovementKind.SWEEP

    description = movement.description
    # Tax before dividend: "Dividendbelasting" contains "dividend".
    if _TAX_RE.search(description):
        return CashMovementKind.DIVIDEND_TAX
    if _DIVIDEND_RE.search(description):
        return CashMovementKind.DIVIDEND
    if _FEE_RE.search(description):
        return CashMovementKind.FEE
    if _INTEREST_RE.search(description):
        return CashMovementKind.INTEREST
    if _FX_RE.search(description):
        return CashMovementKind.FX
    if _CASHIN_RE.search(description):
        return CashMovementKind.CASHIN
    if _CASHOUT_RE.search(description):
        return CashMovementKind.CASHOUT

    if movement.change is None:
        return CashMovementKind.UNKNOWN
    return (
        CashMovementKind.CASHIN
        if movement.change >= 0
        else CashMovementKind.CASHOUT
    )


def classify_cash_movements(
    movements: Iterable[CashMovement],
) -> list[CashMovementKind]:
    """Classify each movement, preserving input order."""
    return [classify_cash_movement(m) for m in movements]