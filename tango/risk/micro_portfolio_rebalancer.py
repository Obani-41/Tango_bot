"""
Micro-Capital Portfolio Target Rebalancer (Adapted from OctoBot Daily Trading Mode & Baskets)
==========================================================================================
Maintains target weight allocations across a multi-asset cryptocurrency portfolio
specifically calibrated for micro-capital accounts ($30 to $100+).

Key Invariants:
1. Sells overweight assets first to liberate cash reserves before buying underweight assets.
2. Enforces exchange minimum notional gating (min $5.00 on Binance) so tiny drift amounts
   do not incur fee-inefficient fractional trades.
3. Drift threshold gating prevents unnecessary churn when weights deviate by negligible amounts.
"""

from decimal import Decimal
from typing import Dict, List, Optional, Tuple


class MicroPortfolioRebalancer:
    def __init__(
        self,
        target_weights: Dict[str, Decimal],
        quote_currency: str = "USDT",
        min_trade_notional: Decimal = Decimal("5.00"),  # Binance min notional
        min_drift_pct: Decimal = Decimal("0.05"),        # 5% drift required to rebalance
    ):
        self.quote_currency = quote_currency
        self.min_trade_notional = min_trade_notional
        self.min_drift_pct = min_drift_pct

        # Validate weights sum to 1.0
        total_w = sum(target_weights.values())
        if abs(total_w - Decimal("1.0")) > Decimal("0.001"):
            raise ValueError(f"Target weights must sum to 1.0 (got {total_w})")
        self.target_weights = target_weights

    def calculate_rebalance(
        self,
        current_holdings: Dict[str, Decimal],  # Asset -> quantity held (e.g. 'BTC': 0.0005, 'USDT': 15.0)
        current_prices: Dict[str, Decimal],    # Asset -> price in quote currency (e.g. 'BTC': 60000.0)
    ) -> Dict:
        """
        Calculates portfolio value, drift against target weights, and produces
        an ordered sequence of rebalancing orders (SELLs first, then BUYs).
        """
        # 1. Calculate Asset Notionals and Total Portfolio Equity
        asset_notionals: Dict[str, Decimal] = {}
        total_equity = Decimal("0.0")

        for asset, qty in current_holdings.items():
            if asset == self.quote_currency:
                notional = qty
            else:
                price = current_prices.get(asset, Decimal("0.0"))
                notional = qty * price
            asset_notionals[asset] = notional
            total_equity += notional

        if total_equity <= Decimal("0.0"):
            return {
                "total_equity": Decimal("0.0"),
                "rebalance_required": False,
                "orders": [],
            }

        # 2. Compute Current Weights and Drift
        current_weights: Dict[str, Decimal] = {}
        sell_orders: List[Dict] = []
        buy_orders: List[Dict] = []

        for asset, target_w in self.target_weights.items():
            cur_notional = asset_notionals.get(asset, Decimal("0.0"))
            cur_w = cur_notional / total_equity
            current_weights[asset] = Decimal(str(round(cur_w, 4)))

            # If asset is quote currency itself (e.g. USDT), it serves as cash buffer
            if asset == self.quote_currency:
                continue

            drift = cur_w - target_w
            target_notional = total_equity * target_w
            diff_notional = target_notional - cur_notional  # positive = BUY, negative = SELL
            abs_diff = abs(diff_notional)

            # Check if drift exceeds minimum drift pct AND trade notional exceeds min_trade_notional
            if abs(drift) >= self.min_drift_pct and abs_diff >= self.min_trade_notional:
                price = current_prices.get(asset, Decimal("0.0"))
                if price <= Decimal("0.0"):
                    continue

                qty = Decimal(str(round(abs_diff / price, 6)))
                notional_dec = Decimal(str(round(abs_diff, 2)))
                symbol = f"{asset}/{self.quote_currency}"

                if diff_notional < Decimal("0.0"):
                    # Overweight -> SELL
                    sell_orders.append({
                        "symbol": symbol,
                        "asset": asset,
                        "side": "SELL",
                        "quantity": qty,
                        "notional": notional_dec,
                        "current_weight": current_weights[asset],
                        "target_weight": target_w,
                        "drift": Decimal(str(round(drift, 4))),
                    })
                else:
                    # Underweight -> BUY
                    buy_orders.append({
                        "symbol": symbol,
                        "asset": asset,
                        "side": "BUY",
                        "quantity": qty,
                        "notional": notional_dec,
                        "current_weight": current_weights[asset],
                        "target_weight": target_w,
                        "drift": Decimal(str(round(drift, 4))),
                    })

        # Order sequence: Execute SELLs first to generate free cash, then execute BUYs
        all_orders = sell_orders + buy_orders

        return {
            "total_equity": Decimal(str(round(total_equity, 2))),
            "current_weights": current_weights,
            "target_weights": self.target_weights,
            "rebalance_required": len(all_orders) > 0,
            "orders": all_orders,
        }
