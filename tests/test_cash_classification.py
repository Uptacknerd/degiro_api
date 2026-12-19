"""Tests for label-based cash movement classification (degiro_api.cash_classification)."""

from degiro_api.cash_classification import (
    CashMovementKind,
    classify_cash_movement,
    classify_cash_movements,
)
from degiro_api.models import CashBalance, CashMovement


def _movement(description: str, change: float | None, movement_type: str = "CASH_TRANSACTION") -> CashMovement:
    return CashMovement(
        id=1,
        type=movement_type,
        currency="EUR",
        date="2026-06-15T00:00:00",
        value_date="2026-06-15T00:00:00",
        description=description,
        change=change,
        balance=CashBalance(total=0.0, flatex_cash=0.0, unsettled_cash=0.0),
    )


class TestDividendDetection:
    def test_english_dividend(self):
        m = _movement("Dividend", 12.34)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND

    def test_french_dividende(self):
        m = _movement("Dividende", 12.34)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND

    def test_dutch_dividendbelasting_is_tax_not_dividend(self):
        # "dividendbelasting" contains "dividend" but must classify as tax.
        m = _movement("Dividendbelasting", -3.21)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND_TAX

    def test_french_impots_sur_dividende_is_tax(self):
        m = _movement("Impôts sur dividende", -3.21)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND_TAX

    def test_german_kapitalertragsteuer_is_tax(self):
        m = _movement("Kapitalertragsteuer", -5.0)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND_TAX

    def test_spanish_retencion_is_tax(self):
        m = _movement("Retención sobre dividendo", -2.0)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND_TAX

    def test_italian_dividendo(self):
        m = _movement("Dividendo", 8.0)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND

    def test_english_withholding_tax(self):
        m = _movement("Withholding tax", -1.5)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND_TAX

    def test_case_insensitive(self):
        m = _movement("DIVIDENDE", 5.0)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND

    def test_dividend_payment_phrase(self):
        m = _movement("Dividend payment Apple Inc", 20.0)
        assert classify_cash_movement(m) is CashMovementKind.DIVIDEND

    def test_word_boundary_avoids_false_positive(self):
        # "Dividendenfonds" must not match the standalone keyword "dividende".
        m = _movement("Dividendenfonds Umbuchung", 0.0)
        assert classify_cash_movement(m) is not CashMovementKind.DIVIDEND


class TestCashInOutDetection:
    def test_deposit_is_cashin(self):
        m = _movement("Deposit", 500.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHIN

    def test_french_versement_de_fonds_is_cashin(self):
        m = _movement("Versement de fonds", 500.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHIN

    def test_dutch_storting_is_cashin(self):
        m = _movement("Storting", 300.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHIN

    def test_german_einzahlung_is_cashin(self):
        m = _movement("Einzahlung", 300.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHIN

    def test_withdrawal_is_cashout(self):
        m = _movement("Withdrawal", -500.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHOUT

    def test_french_retrait_is_cashout(self):
        m = _movement("Retrait Flatex", -200.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHOUT

    def test_dutch_terugstorting_is_cashout(self):
        m = _movement("Terugstorting", -300.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHOUT

    def test_german_auszahlung_is_cashout(self):
        m = _movement("Auszahlung", -100.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHOUT

    def test_sign_fallback_positive_unknown_label_is_cashin(self):
        m = _movement("Some unknown label", 42.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHIN

    def test_sign_fallback_negative_unknown_label_is_cashout(self):
        m = _movement("Some unknown label", -42.0)
        assert classify_cash_movement(m) is CashMovementKind.CASHOUT


class TestExclusions:
    def test_sweep_type_is_sweep(self):
        m = _movement("Virement", 10.0, movement_type="FLATEX_CASH_SWEEP")
        assert classify_cash_movement(m) is CashMovementKind.SWEEP

    def test_sweep_transfer_label_is_sweep(self):
        m = _movement("Degiro Cash Sweep Transfer", 10.0)
        assert classify_cash_movement(m) is CashMovementKind.SWEEP

    def test_transaction_fee_is_fee(self):
        m = _movement("DEGIRO transactiekosten", -1.0)
        assert classify_cash_movement(m) is CashMovementKind.FEE

    def test_french_courtage_fee_is_fee(self):
        m = _movement("Frais DEGIRO de courtage et/ou de parties tierces", -2.5)
        assert classify_cash_movement(m) is CashMovementKind.FEE

    def test_interest_is_not_dividend(self):
        m = _movement("Flatex Interest Income", 0.01)
        assert classify_cash_movement(m) is CashMovementKind.INTEREST

    def test_fx_conversion_is_fx(self):
        m = _movement("Opération de change - Débit", -1.0)
        assert classify_cash_movement(m) is CashMovementKind.FX

    def test_none_change_unknown_is_unknown(self):
        m = _movement("Mystery movement", None)
        assert classify_cash_movement(m) is CashMovementKind.UNKNOWN


class TestClassifyMovements:
    def test_classifies_list(self):
        movements = [
            _movement("Dividende", 12.0),
            _movement("Impôts sur dividende", -3.0),
            _movement("Versement de fonds", 500.0),
            _movement("Retrait Flatex", -200.0),
            _movement("Virement", 1.0, movement_type="FLATEX_CASH_SWEEP"),
        ]
        kinds = classify_cash_movements(movements)
        assert kinds == [
            CashMovementKind.DIVIDEND,
            CashMovementKind.DIVIDEND_TAX,
            CashMovementKind.CASHIN,
            CashMovementKind.CASHOUT,
            CashMovementKind.SWEEP,
        ]