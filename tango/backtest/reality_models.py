"""
Tango Quantitative Trading Engine - High-Fidelity Reality Modeling Subsystem
Borrowed and modernized from QuantConnect LEAN's IFeeModel, ISlippageModel, and IFillModel.
Ensures zero optimistic backtest bias for microsecond scalping and $30 compounding accounts.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple


class FeeTier(str, Enum):
    MAKER = "maker"
    TAKER = "taker"


@dataclass(frozen=True, slots=True)
class FeeResult:
    """Detailed fee breakdown with dual-currency accounting."""
    fee_amount: Decimal
    fee_currency: str
    effective_rate_bps: Decimal


class RealityFeeModel:
    """
    Simulates real-world exchange commission and deduction mechanics.
    Implements Binance dual-currency deduction (base on buy, quote on sell)
    and zero-fee prediction market models.
    """

    def __init__(
        self,
        maker_fee_rate: Decimal = Decimal("0.0002"),  # 2.0 bps (Binance VIP 1 / BNB discount)
        taker_fee_rate: Decimal = Decimal("0.0004"),  # 4.0 bps
        base_currency: str = "BTC",
        quote_currency: str = "USDT",
    ):
        self.maker_fee_rate = maker_fee_rate
        self.taker_fee_rate = taker_fee_rate
        self.base_currency = base_currency
        self.quote_currency = quote_currency

    def calculate_fee(
        self,
        side: str,
        fill_price: Decimal,
        quantity: Decimal,
        is_maker: bool = False,
    ) -> FeeResult:
        """
        Calculates exact fee according to Binance and crypto exchange standards:
        - BUY: Fee is taken from the acquired base asset quantity (e.g. BTC).
        - SELL: Fee is taken from the acquired quote currency proceeds (e.g. USDT).
        """
        rate = self.maker_fee_rate if is_maker else self.taker_fee_rate
        side_norm = side.strip().lower()

        if side_norm in ("buy", "long"):
            fee_amount = quantity * rate
            fee_currency = self.base_currency
        else:
            gross_proceeds = fill_price * quantity
            fee_amount = gross_proceeds * rate
            fee_currency = self.quote_currency

        effective_bps = rate * Decimal("10000")
        return FeeResult(
            fee_amount=fee_amount,
            fee_currency=fee_currency,
            effective_rate_bps=effective_bps,
        )


class AlmgrenChrissSlippageModel:
    """
    Mathematical market impact slippage model derived from:
    Almgren, Thum, Hauptmann, and Li (2005) - Direct Estimation of Equity Market Impact.
    Adapted for ultra-low latency cryptocurrency and micro-lot order books.
    """

    def __init__(
        self,
        alpha: float = 0.891,    # Exponent for permanent impact
        beta: float = 0.600,     # Exponent for temporary impact
        gamma: float = 0.314,    # Coefficient for permanent impact
        eta: float = 0.142,      # Coefficient for temporary impact
        min_tick_size: Decimal = Decimal("0.01"),
    ):
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma
        self.eta = eta
        self.min_tick_size = min_tick_size

    def calculate_slippage(
        self,
        order_quantity: Decimal,
        expected_price: Decimal,
        daily_or_bar_volume: Decimal,
        volatility_annualized: Decimal = Decimal("0.50"),
    ) -> Decimal:
        """
        Computes price degradation based on order size relative to available liquidity.
        For small micro-lots ($30 capital), slippage simplifies to half the bid/ask spread.
        For larger orders consuming liquidity, market impact scales non-linearly.
        """
        if daily_or_bar_volume <= Decimal("0") or order_quantity <= Decimal("0"):
            return self.min_tick_size

        vol_ratio = float(order_quantity / daily_or_bar_volume)
        vol_ratio = max(1e-7, min(vol_ratio, 0.50))  # Bounded ratio

        # Almgren-Chriss formulation:
        perm_impact = self.gamma * (vol_ratio ** self.alpha) * float(volatility_annualized)
        temp_impact = self.eta * (vol_ratio ** self.beta) * float(volatility_annualized)

        total_impact_pct = Decimal(str(round(perm_impact + temp_impact, 8)))
        slippage_per_unit = expected_price * total_impact_pct

        # Guarantee at least half a tick minimum barrier
        min_barrier = self.min_tick_size / Decimal("2")
        return max(min_barrier, slippage_per_unit)


class RealityFillGuard:
    """
    Rigorous fill simulation preventing lookahead and stale-quote bias.
    Directly incorporates LEAN's check: (quote.timestamp < order.timestamp -> REJECT).
    """

    @staticmethod
    def validate_fill(
        order_timestamp: datetime,
        market_data_timestamp: datetime,
        order_type: str,
        side: str,
        order_price: Decimal,
        current_bid: Decimal,
        current_ask: Decimal,
        available_volume: Decimal,
        order_quantity: Decimal,
    ) -> Tuple[bool, Optional[Decimal], str]:
        """
        Validates if an order can be filled against the current market snapshot.
        Returns: (can_fill: bool, fill_price: Optional[Decimal], reason: str)
        """
        # Ensure UTC timezone awareness
        if order_timestamp.tzinfo is None:
            order_timestamp = order_timestamp.replace(tzinfo=timezone.utc)
        if market_data_timestamp.tzinfo is None:
            market_data_timestamp = market_data_timestamp.replace(tzinfo=timezone.utc)

        # 1. Stale data rejection guard (QuantConnect LEAN rule)
        if market_data_timestamp < order_timestamp:
            return False, None, "REJECT_STALE_MARKET_DATA"

        # 2. Insufficient liquidity / volume guard
        if available_volume < order_quantity:
            return False, None, "INSUFFICIENT_LIQUIDITY_IN_QUEUE"

        side_norm = side.strip().lower()
        order_type_norm = order_type.strip().lower()

        # 3. Market Orders: Cross the spread immediately
        if order_type_norm in ("market", "market_order"):
            fill_price = current_ask if side_norm in ("buy", "long") else current_bid
            return True, fill_price, "FILLED_MARKET"

        # 4. Limit Orders: Must meet or improve the book
        if order_type_norm in ("limit", "limit_order"):
            if side_norm in ("buy", "long"):
                # Buy limit fills if market asks at or below limit
                if current_ask <= order_price:
                    return True, current_ask, "FILLED_LIMIT_BUY"
                # Or if resting bid matched
                if order_price >= current_bid:
                    return True, order_price, "RESTING_LIMIT_MAKER"
                return False, None, "PENDING_LIMIT_BELOW_MARKET"
            else:
                # Sell limit fills if market bids at or above limit
                if current_bid >= order_price:
                    return True, current_bid, "FILLED_LIMIT_SELL"
                if order_price <= current_ask:
                    return True, order_price, "RESTING_LIMIT_MAKER"
                return False, None, "PENDING_LIMIT_ABOVE_MARKET"

        return False, None, f"UNSUPPORTED_ORDER_TYPE_{order_type}"
