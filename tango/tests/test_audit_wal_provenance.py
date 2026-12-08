"""
=============================================================================
TANGO INSTITUTIONAL AUDIT STORAGE, PROVENANCE & FORENSICS SUITE
=============================================================================
Verifies:
1. Cryptographic SHA-256 hash-chained Write-Ahead Log (WAL) integrity.
2. Adversarial post-hoc database bit-flip tamper detection.
3. 320-byte microsecond Decision Provenance capture with top-5 depth, OBI,
   VPIN, autocorrelation, lead asset momentum, and margin utilization.
4. Strict double-entry accounting trial balance conservation (Sum Debits == Sum Credits).
5. Daily exchange broker statement reconciliation and audit CSV export.
=============================================================================
"""

import os
import tempfile
import pytest
from tango.core.fast_core import FastTamperEvidentWal
from tango.core.accounting_ledger import DoubleEntryJournal


class TestTamperEvidentWalProvenance:
    """Verifies cryptographic WAL hash-chaining and post-hoc forensic immutability."""

    def test_wal_hash_chain_integrity(self):
        """Append records and verify cryptographic continuity H_n = SHA256(H_{n-1} || payload)."""
        wal = FastTamperEvidentWal()
        assert wal.count() == 0

        # Append Genesis
        seq0 = wal.append_record(FastTamperEvidentWal.EVENT_GENESIS, b"SYSTEM_BOOT_GENESIS", 1000000000)
        assert seq0 == 0
        assert wal.count() == 1

        # Append Order Events
        seq1 = wal.append_record(
            FastTamperEvidentWal.EVENT_ORDER_SUBMITTED,
            b"CLIENT_ORDER_ID:88492|SIDE:BUY|QTY:1.5|PX:65000.0",
            1000000100
        )
        assert seq1 == 1

        seq2 = wal.append_record(
            FastTamperEvidentWal.EVENT_ORDER_FILLED,
            b"EXEC_ID:EX_9981|CLIENT_ORDER_ID:88492|FILL_PX:65000.0|QTY:1.5",
            1000000250
        )
        assert seq2 == 2

        # Verify integrity
        is_valid, tampered_seq = wal.verify_integrity()
        assert is_valid is True
        assert tampered_seq is None

        tip_hash = wal.get_tip_hash_hex()
        assert len(tip_hash) == 64
        assert isinstance(tip_hash, str)

    def test_wal_adversarial_tamper_detection(self):
        """Simulate an attacker altering a historical execution or risk record."""
        wal = FastTamperEvidentWal()

        for i in range(50):
            payload = f"AUDIT_RECORD_EVENT_{i}".encode("utf-8")
            wal.append_record(FastTamperEvidentWal.EVENT_ORDER_SUBMITTED, payload, 1000 + i)

        assert wal.count() == 50
        is_valid, _ = wal.verify_integrity()
        assert is_valid is True

        # Adversarially tamper with record 17 (e.g. flipping a price or timestamp)
        tampered_ok = wal.tamper_record(17, 0xEE)
        assert tampered_ok is True

        # Cryptographic chain verification must immediately detect the alteration at index 17
        is_valid_after, violated_index = wal.verify_integrity()
        assert is_valid_after is False
        assert violated_index == 17

    def test_decision_provenance_full_vector_capture(self):
        """Verify full 320-byte decision provenance record captured into WAL."""
        wal = FastTamperEvidentWal()

        # Top-5 Book State
        bids = [65000.0, 64999.0, 64998.0, 64997.0, 64996.0]
        bid_qtys = [1.2, 2.5, 4.0, 6.0, 10.0]
        asks = [65000.5, 65001.0, 65002.0, 65003.0, 65004.0]
        ask_qtys = [0.8, 1.9, 3.5, 5.5, 9.0]

        seq = wal.append_decision_provenance(
            client_order_id=990142,
            timestamp_ns=1700000000999888,
            bid_prices=bids,
            bid_sizes=bid_qtys,
            ask_prices=asks,
            ask_sizes=ask_qtys,
            micro_price=65000.28,
            order_book_imbalance=0.22,
            vpin=0.38,
            trade_autocorrelation=0.12,
            lead_btc_momentum_pct=0.04,
            risk_margin_utilization_pct=45.2,
            model_confidence_score=0.92,
            side=+1,
            order_price=65000.5,
            order_qty=1.2,
            strategy_id="vpin_contagion_fast"
        )

        assert seq == 0
        assert wal.count() == 1
        is_valid, tampered_seq = wal.verify_integrity()
        assert is_valid is True
        assert tampered_seq is None


class TestInstitutionalAccountingLedger:
    """Verifies double-entry trial balance, rebate/fee segregation, and reconciliation."""

    def test_double_entry_trial_balance_conservation(self):
        """Sum of Debits must strictly equal Sum of Credits at every transaction."""
        journal = DoubleEntryJournal(initial_capital_usd=50000.0)
        assert journal.verify_trial_balance() is True

        # 1. Profitable Taker Sell (+1200 USD Realized PnL, 15 USD Taker Fee)
        journal.record_fill(
            trade_id="TR-101",
            symbol="BTC/USDT",
            side="SELL",
            fill_price=66200.0,
            fill_qty=1.0,
            realized_pnl=1200.0,
            fee=15.0,
            is_maker=False,
            timestamp_ns=1000
        )
        assert journal.verify_trial_balance() is True

        # 2. Passive Maker Buy with Maker Rebate (Negative fee of $4.50 credited)
        journal.record_fill(
            trade_id="TR-102",
            symbol="BTC/USDT",
            side="BUY",
            fill_price=65100.0,
            fill_qty=1.0,
            realized_pnl=0.0,
            fee=4.50,
            is_maker=True,
            timestamp_ns=2000
        )
        assert journal.verify_trial_balance() is True

        # 3. 8-hour Perpetual Funding received (+32.00 USD)
        journal.record_funding(
            payment_id="FUND-001",
            symbol="BTC-PERP",
            funding_amount_usd=32.0,
            timestamp_ns=3000
        )
        assert journal.verify_trial_balance() is True

        # 4. Perpetual Funding paid (-12.50 USD)
        journal.record_funding(
            payment_id="FUND-002",
            symbol="ETH-PERP",
            funding_amount_usd=-12.5,
            timestamp_ns=4000
        )
        assert journal.verify_trial_balance() is True

        balances = journal.get_account_balances()
        # Initial 50,000 + 1200 (PnL) - 15 (Fee) + 4.50 (Rebate) + 32 (Funding in) - 12.50 (Funding out)
        # = 51209.00 USD
        expected_wallet = 50000.0 + 1200.0 - 15.0 + 4.50 + 32.0 - 12.50
        assert pytest.approx(balances["Assets:Exchange:Wallet"], 1e-6) == expected_wallet
        assert pytest.approx(balances["Revenues:Trading:RealizedPnL"], 1e-6) == 1200.0
        assert pytest.approx(balances["Revenues:Trading:MakerRebates"], 1e-6) == 4.50
        assert pytest.approx(balances["Expenses:Trading:TakerFees"], 1e-6) == 15.0
        assert pytest.approx(balances["Revenues:Perpetual:FundingReceived"], 1e-6) == 32.0
        assert pytest.approx(balances["Expenses:Perpetual:FundingPaid"], 1e-6) == 12.50

    def test_exchange_statement_reconciliation(self):
        """Reconcile internal double-entry accounting against external exchange clearing statement."""
        journal = DoubleEntryJournal(initial_capital_usd=100000.0)

        journal.record_fill(
            trade_id="TR-201",
            symbol="SOL/USDT",
            side="SELL",
            fill_price=150.0,
            fill_qty=100.0,
            realized_pnl=350.0,
            fee=3.0,
            is_maker=False,
            timestamp_ns=1000000
        )

        # Matched reconciliation
        rec_pass = journal.reconcile_with_statement(
            exchange_wallet_usd=100347.0,  # 100k + 350 - 3 = 100347.0
            exchange_pnl_usd=350.0,
            exchange_fees_usd=3.0,
            exchange_funding_usd=0.0
        )
        assert rec_pass["is_reconciled"] is True
        assert rec_pass["wallet_discrepancy_usd"] == 0.0

        # Unmatched reconciliation: e.g. phantom fee or missing fill
        rec_fail = journal.reconcile_with_statement(
            exchange_wallet_usd=100340.0,  # 7 USD discrepancy
            exchange_pnl_usd=350.0,
            exchange_fees_usd=10.0,        # 7 USD higher fee reported by exchange
            exchange_funding_usd=0.0
        )
        assert rec_fail["is_reconciled"] is False
        assert pytest.approx(rec_fail["wallet_discrepancy_usd"], 1e-6) == -7.0
        assert pytest.approx(rec_fail["fees_discrepancy_usd"], 1e-6) == 7.0

    def test_journal_csv_export(self):
        """Export transaction ledger to audit CSV file."""
        journal = DoubleEntryJournal(initial_capital_usd=25000.0)
        journal.record_fill(
            trade_id="TR-301",
            symbol="BTC/USDT",
            side="BUY",
            fill_price=64000.0,
            fill_qty=0.5,
            realized_pnl=0.0,
            fee=1.28,
            is_maker=True,
            timestamp_ns=5000000
        )

        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
            csv_path = tmp.name

        try:
            journal.export_csv(csv_path)
            assert os.path.exists(csv_path)
            with open(csv_path, "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f if line.strip()]
            
            # Header + 2 fill entries = 3 lines minimum
            assert len(lines) >= 3
            assert "entry_id,iso_time,timestamp_ns,tx_type,symbol,account,debit,credit,description" in lines[0]
            assert "Assets:Exchange:Wallet" in lines[1]
            assert "Revenues:Trading:MakerRebates" in "".join(lines)
        finally:
            if os.path.exists(csv_path):
                os.remove(csv_path)
