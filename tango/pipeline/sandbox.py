"""
Sandboxed Execution Harness for Strategy Validation.
Runs candidate strategies through synthetic market test fixtures in an isolated scope.
"""

from __future__ import annotations
import sys
import time
from decimal import Decimal
from typing import Dict, List, Tuple, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import Bar, Tick, OrderBook, OrderBookLevel, utc_now
from tango.strategies.base import Strategy

ALLOWED_IMPORT_MODULES = {
    "math",
    "decimal",
    "typing",
    "dataclasses",
    "collections",
    "datetime",
    "time",
    "numpy",
    "pandas",
    "tango.core.enums",
    "tango.core.models",
    "tango.strategies.base",
}


def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    base = name.split(".")[0]
    if base not in ALLOWED_IMPORT_MODULES and name not in ALLOWED_IMPORT_MODULES:
        raise ImportError(f"Disallowed module import: {name}")
    return __import__(name, globals, locals, fromlist, level)


def run_sandbox_validation(source_code: str) -> Tuple[bool, str, Any]:
    """
    Executes candidate code in an isolated dictionary namespace.
    Injects synthetic bars/ticks to verify runtime safety.
    """
    safe_builtins = {
        "__import__": safe_import,
        "__build_class__": __build_class__,
        "range": range,
        "len": len,
        "min": min,
        "max": max,
        "abs": abs,
        "round": round,
        "sum": sum,
        "float": float,
        "int": int,
        "str": str,
        "bool": bool,
        "dict": dict,
        "list": list,
        "tuple": tuple,
        "set": set,
        "isinstance": isinstance,
        "issubclass": issubclass,
        "super": super,
        "print": lambda *args: None,
    }

    safe_globals = {
        "__name__": "__strategy_sandbox__",
        "__builtins__": safe_builtins,
        "Decimal": Decimal,
        "OrderSide": OrderSide,
        "OrderType": OrderType,
        "StrategyArchetype": StrategyArchetype,
        "ExchangeId": ExchangeId,
        "Bar": Bar,
        "Tick": Tick,
        "OrderBook": OrderBook,
        "OrderBookLevel": OrderBookLevel,
        "Strategy": Strategy,
    }
    local_scope: Dict[str, Any] = {}

    try:
        compiled = compile(source_code, "<strategy_sandbox>", "exec")
        exec(compiled, safe_globals, local_scope)

        # Locate Strategy class
        strategy_cls = None
        for val in local_scope.values():
            if isinstance(val, type) and issubclass(val, Strategy) and val is not Strategy:
                strategy_cls = val
                break

        if not strategy_cls:
            return False, "No Strategy subclass found in the submitted code.", None

        # Instantiate instance with default parameters
        instance = strategy_cls(strategy_id="sandbox_test", display_name="Sandbox Test")
        instance.on_start()

        # Feed synthetic tick fixture
        mock_tick = Tick(
            symbol=instance.symbols[0] if instance.symbols else "BTC/USDT",
            timestamp=utc_now(),
            bid=Decimal("67400.00"),
            ask=Decimal("67401.00"),
            last=Decimal("67400.50"),
        )
        instance.on_tick(mock_tick)

        # Feed synthetic L2 order book
        mock_book = OrderBook(
            symbol=instance.symbols[0] if instance.symbols else "BTC/USDT",
            timestamp=utc_now(),
            bids=[OrderBookLevel(Decimal("67400.00"), Decimal("1.5"))],
            asks=[OrderBookLevel(Decimal("67401.00"), Decimal("1.2"))],
        )
        instance.on_order_book(mock_book)

        # Feed synthetic bar
        mock_bar = Bar(
            symbol=instance.symbols[0] if instance.symbols else "BTC/USDT",
            timestamp=utc_now(),
            open=Decimal("67350.00"),
            high=Decimal("67450.00"),
            low=Decimal("67320.00"),
            close=Decimal("67420.00"),
            volume=Decimal("150.0"),
        )
        instance.on_bar(mock_bar)
        instance.on_stop()

        return True, "Sandbox validation passed: All handlers executed cleanly.", instance

    except Exception as e:
        return False, f"Sandbox runtime error: {type(e).__name__} - {str(e)}", None
