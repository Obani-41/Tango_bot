"""
Tango Quantitative Risk Management Package.
Includes:
- DynamicCorrelationEngine (Rolling 60m Pearson correlation graph clustering)
- CompoundingLadderRiskManager (10-Tier $30 Compounding Ladder)
- MultiExchangeRiskManager (Multi-venue granular risk allocation)
- Non-bypassable 8-rule RiskManager
"""

from tango.risk.compounding_risk_manager import (
    ExecutionStage,
    InstrumentSpec,
    OpenPosition,
    TradeApproval,
    CompoundingLadderRiskManager,
    build_compounding_ladder,
)
from tango.risk.correlation_engine import DynamicCorrelationEngine
from tango.risk.risk_manager import RiskManager, RiskLimits, MultiExchangeRiskManager

__all__ = [
    "ExecutionStage",
    "InstrumentSpec",
    "OpenPosition",
    "TradeApproval",
    "CompoundingLadderRiskManager",
    "build_compounding_ladder",
    "DynamicCorrelationEngine",
    "RiskManager",
    "RiskLimits",
    "MultiExchangeRiskManager",
]
