from tango.strategies.base import Strategy
from tango.strategies.cvd_vwap_scalper import CVDVWAPScalper
from tango.strategies.deriv_synthetic_scalper import DerivSyntheticScalper
from tango.strategies.metals_forex_scalper import MetalsForexScalper
from tango.strategies.obi_microprice_scalper import OBIMicroPriceScalper
from tango.strategies.pure_market_maker import AvellanedaStoikovPMM
from tango.strategies.cross_exchange_arb import CrossExchangeArbScalper
from tango.strategies.regime_detector import QuantitativeRegimeDetector
from tango.strategies.institutional_maker_scalper import InstitutionalMakerScalper
from tango.strategies.rentec_alpha_engine import RentecAlphaEngine
from tango.strategies.crypto_scalpers import (
    BitcoinMicrostructureScalper,
    EthereumL2Scalper,
    SolanaVelocityScalper,
    UniversalAltcoinSweeper,
)
from tango.strategies.futures_scalper import FuturesBasisScalper
from tango.strategies.stocks_scalper import EquityMicrostructureScalper
from tango.strategies.options_scalper import OptionsGammaScalper
from tango.strategies.prediction_market_scalper import PredictionMarketBinaryScalper

__all__ = [
    "Strategy",
    "CVDVWAPScalper",
    "DerivSyntheticScalper",
    "MetalsForexScalper",
    "OBIMicroPriceScalper",
    "AvellanedaStoikovPMM",
    "CrossExchangeArbScalper",
    "QuantitativeRegimeDetector",
    "InstitutionalMakerScalper",
    "RentecAlphaEngine",
    "BitcoinMicrostructureScalper",
    "EthereumL2Scalper",
    "SolanaVelocityScalper",
    "UniversalAltcoinSweeper",
    "FuturesBasisScalper",
    "EquityMicrostructureScalper",
    "OptionsGammaScalper",
    "PredictionMarketBinaryScalper",
]
