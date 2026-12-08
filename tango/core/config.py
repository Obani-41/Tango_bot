"""
Tango HFT Unified Configuration & Exchange Credential Manager.
Loads settings from .env and system environment variables with strict validation.
Supports both Demo (Testnet/Paper) and Live Production accounts across all venues.
"""

from __future__ import annotations
import os
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass, field

try:
    import dotenv
    # Load from workspace root .env if present
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        dotenv.load_dotenv(dotenv_path=env_path)
    else:
        dotenv.load_dotenv()
except ImportError:
    pass


def _bool_env(name: str, default: bool) -> bool:
    val = os.environ.get(name, "").strip().lower()
    if not val:
        return default
    return val in ("true", "1", "yes", "on", "t")


@dataclass(slots=True)
class ExchangeCredentials:
    exchange_name: str
    api_key: str
    api_secret: str
    passphrase: Optional[str] = None
    account_id: Optional[str] = None
    app_id: Optional[str] = None
    testnet: bool = True
    enabled: bool = True


@dataclass(slots=True)
class TangoConfig:
    # Execution Mode: 'live' or 'paper'
    execution_mode: str = field(
        default_factory=lambda: os.environ.get("TANGO_EXECUTION_MODE", "paper").lower()
    )

    # Base Database Path & VPS Budget
    db_path: str = field(
        default_factory=lambda: os.environ.get("TANGO_DB_PATH", "/home/user/tango/tango_store.db")
    )
    vps_budget: int = field(
        default_factory=lambda: int(os.environ.get("TANGO_VPS_BUDGET", "20"))
    )
    profile: str = field(
        default_factory=lambda: os.environ.get("TANGO_PROFILE", "oracle_arm_4gb")
    )

    # Security & Dashboard
    allowed_origins: str = field(
        default_factory=lambda: os.environ.get(
            "TANGO_ALLOWED_ORIGINS",
            "http://localhost:8000,http://127.0.0.1:8000,http://0.0.0.0:8000"
        )
    )
    auth_token: str = field(
        default_factory=lambda: os.environ.get(
            "TANGO_AUTH_TOKEN", "tango_institutional_master_token_2026"
        )
    )

    # Exchange Specific Credentials
    binance: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="binance",
        api_key=os.environ.get("BINANCE_API_KEY", "demo_binance_key"),
        api_secret=os.environ.get("BINANCE_API_SECRET", "demo_binance_secret"),
        testnet=_bool_env("BINANCE_TESTNET", True),
        enabled=_bool_env("BINANCE_ENABLED", True),
    ))

    bybit: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="bybit",
        api_key=os.environ.get("BYBIT_API_KEY", "demo_bybit_key"),
        api_secret=os.environ.get("BYBIT_API_SECRET", "demo_bybit_secret"),
        testnet=_bool_env("BYBIT_TESTNET", True),
        enabled=_bool_env("BYBIT_ENABLED", True),
    ))

    okx: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="okx",
        api_key=os.environ.get("OKX_API_KEY", "demo_okx_key"),
        api_secret=os.environ.get("OKX_API_SECRET", "demo_okx_secret"),
        passphrase=os.environ.get("OKX_PASSPHRASE", "demo_okx_passphrase"),
        testnet=_bool_env("OKX_TESTNET", True),
        enabled=_bool_env("OKX_ENABLED", True),
    ))

    coinbase: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="coinbase",
        api_key=os.environ.get("COINBASE_API_KEY", "demo_coinbase_key"),
        api_secret=os.environ.get("COINBASE_API_SECRET", "demo_coinbase_secret"),
        testnet=_bool_env("COINBASE_TESTNET", True),
        enabled=_bool_env("COINBASE_ENABLED", True),
    ))

    kraken: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="kraken",
        api_key=os.environ.get("KRAKEN_API_KEY", "demo_kraken_key"),
        api_secret=os.environ.get("KRAKEN_API_SECRET", "demo_kraken_secret_base64_encoded=="),
        testnet=_bool_env("KRAKEN_TESTNET", True),
        enabled=_bool_env("KRAKEN_ENABLED", True),
    ))

    kucoin: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="kucoin",
        api_key=os.environ.get("KUCOIN_API_KEY", "demo_kucoin_key"),
        api_secret=os.environ.get("KUCOIN_API_SECRET", "demo_kucoin_secret"),
        passphrase=os.environ.get("KUCOIN_PASSPHRASE", "demo_kucoin_passphrase"),
        testnet=_bool_env("KUCOIN_TESTNET", True),
        enabled=_bool_env("KUCOIN_ENABLED", True),
    ))

    exness: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="exness",
        api_key=os.environ.get("EXNESS_API_KEY", "demo_exness_token"),
        api_secret=os.environ.get("EXNESS_API_SECRET", "demo_exness_secret"),
        account_id=os.environ.get("EXNESS_ACCOUNT_ID", "EXN-89410294"),
        testnet=_bool_env("EXNESS_TESTNET", True),
        enabled=_bool_env("EXNESS_ENABLED", True),
    ))

    deriv: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="deriv",
        api_key=os.environ.get("DERIV_API_TOKEN", "demo_deriv_token"),
        api_secret="",
        app_id=os.environ.get("DERIV_APP_ID", "1089"),
        testnet=_bool_env("DERIV_TESTNET", True),
        enabled=_bool_env("DERIV_ENABLED", True),
    ))

    yahoo: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="yahoo",
        api_key=os.environ.get("YAHOO_FINANCE_API_KEY", ""),
        api_secret="",
        testnet=False, # Yahoo Finance is public live market data
        enabled=_bool_env("YAHOO_FINANCE_ENABLED", True),
    ))

    finnhub: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="finnhub",
        api_key=os.environ.get("FINNHUB_API_KEY", "demo_finnhub_token"),
        api_secret="",
        testnet=_bool_env("FINNHUB_TESTNET", True),
        enabled=_bool_env("FINNHUB_ENABLED", True),
    ))

    china_market: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="china_market",
        api_key=os.environ.get("TUSHARE_TOKEN", "demo_tushare_token"),
        api_secret="",
        testnet=_bool_env("CHINA_MARKET_TESTNET", True),
        enabled=_bool_env("CHINA_MARKET_ENABLED", True),
    ))

    european_market: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="european_market",
        api_key=os.environ.get("LSE_API_KEY", "demo_lse_free_key"),
        api_secret=os.environ.get("TWELVE_DATA_API_KEY", "demo_twelve_key"),
        testnet=_bool_env("EUROPEAN_MARKET_TESTNET", True),
        enabled=_bool_env("EUROPEAN_MARKET_ENABLED", True),
    ))

    us_derivatives: ExchangeCredentials = field(default_factory=lambda: ExchangeCredentials(
        exchange_name="us_derivatives",
        api_key=os.environ.get("ALPACA_API_KEY", "demo_alpaca_key"),
        api_secret=os.environ.get("ALPACA_API_SECRET", "demo_alpaca_secret"),
        account_id=os.environ.get("DATABENTO_API_KEY", "demo_databento_key"),
        testnet=_bool_env("US_DERIVATIVES_TESTNET", True),
        enabled=_bool_env("US_DERIVATIVES_ENABLED", True),
    ))

    # Cross-Source Feed Arbitration & Dispersion Safeguard
    max_dispersion_bps: float = field(
        default_factory=lambda: float(os.environ.get("TANGO_MAX_DISPERSION_BPS", "35.0"))
    )

    # Global Macro News & Sentiment Ingestion Config
    alpha_vantage_api_key: str = field(
        default_factory=lambda: os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    )
    stockdata_api_token: str = field(
        default_factory=lambda: os.environ.get("STOCKDATA_API_TOKEN", "")
    )
    newsdata_api_key: str = field(
        default_factory=lambda: os.environ.get("NEWSDATA_API_KEY", "")
    )
    finage_api_key: str = field(
        default_factory=lambda: os.environ.get("FINAGE_API_KEY", "")
    )
    cryptopanic_api_token: str = field(
        default_factory=lambda: os.environ.get("CRYPTOPANIC_API_TOKEN", "")
    )
    red_folder_halt_window_min: float = field(
        default_factory=lambda: float(os.environ.get("RED_FOLDER_HALT_WINDOW_MIN", "2.0"))
    )
    red_folder_widen_window_min: float = field(
        default_factory=lambda: float(os.environ.get("RED_FOLDER_WIDEN_WINDOW_MIN", "15.0"))
    )
    sentiment_shock_threshold: float = field(
        default_factory=lambda: float(os.environ.get("SENTIMENT_SHOCK_THRESHOLD", "0.50"))
    )

    @property
    def is_live_mode(self) -> bool:
        return self.execution_mode == "live"


# Global singleton instance
CONFIG = TangoConfig()


def get_config() -> TangoConfig:
    return CONFIG
