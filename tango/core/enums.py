"""
Core Enums for the Tango Institutional Scalping System.
Strict type safety across exchanges, risk management, and execution modes.
"""

from enum import Enum


class OrderSide(str, Enum):
    LONG = "long"
    SHORT = "short"
    FLAT = "flat"
    BUY = "buy"
    SELL = "sell"

    @classmethod
    def normalize(cls, side: str) -> "OrderSide":
        s = side.lower().strip()
        if s in ("buy", "long"):
            return cls.LONG
        if s in ("sell", "short"):
            return cls.SHORT
        return cls.FLAT


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP_LOSS = "stop_loss"
    STOP_LIMIT = "stop_limit"
    TAKE_PROFIT = "take_profit"
    OCO = "oco"


class OrderStatus(str, Enum):
    PENDING_CREATE = "pending_create"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"
    FAILED = "failed"


class ExecutionMode(str, Enum):
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"


class LifecycleState(str, Enum):
    WARMING_UP = "warming_up"
    SHADOW = "shadow"
    LIVE = "live"
    DRAINING = "draining"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


class RegimeType(str, Enum):
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGING = "ranging"
    HIGH_VOLATILITY = "high_volatility"
    LOW_VOLATILITY = "low_volatility"


class CapitalState(str, Enum):
    NORMAL = "normal"
    PROBATION = "probation"
    SUSPENDED = "suspended"


class RiskDecisionType(str, Enum):
    APPROVED = "approved"
    RESIZED = "resized"
    REJECTED = "rejected"
    CIRCUIT_BREAKER = "circuit_breaker"


class ExchangeId(str, Enum):
    BINANCE = "binance"
    EXNESS = "exness"
    KRAKEN = "kraken"
    DERIV = "deriv"
    BYBIT = "bybit"
    COINBASE = "coinbase"
    OKX = "okx"
    KUCOIN = "kucoin"
    YAHOO = "yahoo"
    FINNHUB = "finnhub"
    CHINA_MARKET = "china_market"
    EUROPEAN_MARKET = "european_market"
    US_DERIVATIVES = "us_derivatives"
    SIMULATED = "simulated"


class AssetClass(str, Enum):
    CRYPTO = "crypto"
    METALS = "metals"
    FOREX = "forex"
    SYNTHETICS = "synthetics"
    FUTURES = "futures"
    STOCKS = "stocks"
    OPTIONS = "options"


class StrategyArchetype(str, Enum):
    TREND_FOLLOWING = "trend_following"
    MEAN_REVERSION = "mean_reversion"
    MARKET_MAKING = "market_making"
    ARBITRAGE = "arbitrage"
    SCALPING = "scalping"
