"""
Unit Tests for Phase 1: Invariant Accounting Math, Decimal Zero-Loss Ledger, and Secure Memory.
"""

import pytest
from decimal import Decimal
from tango.risk.compounding_risk_manager import (
    AccountBalance,
    AccountLedger,
    AccountingInvariantViolationError,
    SecureMemoryManager,
    CompoundingLadderRiskManager,
    OpenPosition,
    InstrumentSpec,
    ExecutionStage,
)


class TestAccountBalanceInvariant:
    def test_valid_balance_initialization(self):
        balance = AccountBalance(
            total=Decimal("30.00"),
            locked=Decimal("5.00"),
            free=Decimal("25.00"),
        )
        assert balance.total == Decimal("30.00")
        assert balance.locked == Decimal("5.00")
        assert balance.free == Decimal("25.00")

    def test_invariant_violation_raises(self):
        with pytest.raises(AccountingInvariantViolationError, match="Accounting invariant violated"):
            AccountBalance(
                total=Decimal("30.00"),
                locked=Decimal("5.00"),
                free=Decimal("24.00"),  # 5 + 24 = 29 != 30
            )

    def test_negative_locked_raises(self):
        with pytest.raises(AccountingInvariantViolationError, match="Negative locked balance"):
            AccountBalance(
                total=Decimal("20.00"),
                locked=Decimal("-5.00"),
                free=Decimal("25.00"),
            )

    def test_negative_free_raises(self):
        with pytest.raises(AccountingInvariantViolationError, match="Negative free balance"):
            AccountBalance(
                total=Decimal("20.00"),
                locked=Decimal("25.00"),
                free=Decimal("-5.00"),
            )


class TestAccountLedger:
    def test_ledger_initialization(self):
        ledger = AccountLedger(initial_capital=30.0)
        assert ledger.total == Decimal("30.00000000")
        assert ledger.free == Decimal("30.00000000")
        assert ledger.locked == Decimal("0.00000000")

    def test_reserve_and_release(self):
        ledger = AccountLedger(initial_capital=30.0)
        ledger.reserve(amount=10.0, tag="pos_btc")
        assert ledger.locked == Decimal("10.00000000")
        assert ledger.free == Decimal("20.00000000")
        assert ledger.total == Decimal("30.00000000")

        ledger.release(amount=4.0, tag="pos_btc")
        assert ledger.locked == Decimal("6.00000000")
        assert ledger.free == Decimal("24.00000000")
        assert ledger.total == Decimal("30.00000000")

    def test_reserve_exceeding_free_raises(self):
        ledger = AccountLedger(initial_capital=30.0)
        with pytest.raises(AccountingInvariantViolationError, match="exceeds available free capital"):
            ledger.reserve(amount=35.0, tag="pos_btc")

    def test_commit_trade_with_profit(self):
        ledger = AccountLedger(initial_capital=30.0)
        ledger.reserve(amount=5.0, tag="pos_eth")
        ledger.commit_trade(pnl=2.50, tag="pos_eth", fee=0.10)
        # Net gain: +2.40. Total should be 32.40, locked 0, free 32.40
        assert ledger.total == Decimal("32.40000000")
        assert ledger.locked == Decimal("0.00000000")
        assert ledger.free == Decimal("32.40000000")

    def test_commit_trade_with_loss(self):
        ledger = AccountLedger(initial_capital=30.0)
        ledger.reserve(amount=5.0, tag="pos_sol")
        ledger.commit_trade(pnl=-1.50, tag="pos_sol", fee=0.05)
        # Net loss: -1.55. Total should be 28.45, locked 0, free 28.45
        assert ledger.total == Decimal("28.45000000")
        assert ledger.locked == Decimal("0.00000000")
        assert ledger.free == Decimal("28.45000000")

    def test_sync_equity(self):
        ledger = AccountLedger(initial_capital=30.0)
        ledger.sync_equity(42.50)
        assert ledger.total == Decimal("42.50000000")
        assert ledger.free == Decimal("42.50000000")
        assert ledger.locked == Decimal("0.00000000")


class TestSecureMemoryManager:
    def test_zeroize_bytearray(self):
        secret = bytearray(b"super_secret_binance_api_key_12345")
        assert any(b != 0 for b in secret)
        SecureMemoryManager.zeroize(secret)
        assert all(b == 0 for b in secret)

    def test_constant_time_compare(self):
        token_a = "Bearer_Tango_Auth_Token_XYZ"
        token_b = "Bearer_Tango_Auth_Token_XYZ"
        token_c = "Bearer_Tango_Auth_Token_WRONG"

        assert SecureMemoryManager.constant_time_compare(token_a, token_b) is True
        assert SecureMemoryManager.constant_time_compare(token_a, token_c) is False


class TestCompoundingRiskManagerLedgerIntegration:
    def test_risk_manager_has_active_ledger(self):
        manager = CompoundingLadderRiskManager(initial_capital=30.0)
        assert manager.ledger.total == Decimal("30.00000000")
        assert manager.ledger.free == Decimal("30.00000000")
        assert manager.ledger.locked == Decimal("0.00000000")

    def test_position_registration_and_closing_ledger_parity(self):
        manager = CompoundingLadderRiskManager(initial_capital=30.0)
        spec = InstrumentSpec(
            symbol="BTCUSDT",
            exchange="binance",
            min_equity_required=25.0,
            max_leverage=10.0,
            min_qty=0.001,
            qty_step=0.001,
            min_notional=5.0,
        )
        manager.register_instrument(spec)

        pos = OpenPosition(
            symbol="BTCUSDT",
            direction=1,
            qty=0.001,
            entry_price=60000.0,
            notional_usd=60.0,
            stop_loss=59500.0,
            risk_dollars=0.50,
        )
        manager.register_open_position(pos)
        # Margin required at 10x leverage = $60 / 10 = $6.00
        assert manager.ledger.locked == Decimal("6.00000000")
        assert manager.ledger.free == Decimal("24.00000000")
        assert manager.ledger.total == Decimal("30.00000000")

        # Close position with $1.50 profit
        manager.record_trade_close("BTCUSDT", pnl_dollars=1.50)
        assert manager.ledger.locked == Decimal("0.00000000")
        assert manager.ledger.total == Decimal("31.50000000")
        assert manager.ledger.free == Decimal("31.50000000")
        assert manager.equity == 31.50
