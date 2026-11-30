"""
Static AST Analyzer and Security Auditor for User-Submitted & AI-Generated Strategies.
Enforces strict import allowlists and structural validation.
"""

from __future__ import annotations
import ast
import logging
from typing import Dict, List, Tuple, Any

logger = logging.getLogger("tango.pipeline.analyzer")

ALLOWED_MODULES = {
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

FORBIDDEN_CALLS = {
    "eval",
    "exec",
    "__import__",
    "open",
    "compile",
    "globals",
    "locals",
}


class StrategySecurityVisitor(ast.NodeVisitor):
    def __init__(self):
        self.errors: List[str] = []
        self.has_strategy_class = False

    def visit_Import(self, node: ast.Import):
        for alias in node.names:
            base_module = alias.name.split(".")[0]
            if base_module not in ALLOWED_MODULES and alias.name not in ALLOWED_MODULES:
                self.errors.append(f"Disallowed import: '{alias.name}'. Only quantitative modules are permitted.")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom):
        if node.module:
            base_module = node.module.split(".")[0]
            if base_module not in ALLOWED_MODULES and node.module not in ALLOWED_MODULES:
                self.errors.append(f"Disallowed import: 'from {node.module}'.")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call):
        if isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_CALLS:
                self.errors.append(f"Forbidden function call: '{node.func.id}()'.")
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef):
        for base in node.bases:
            if isinstance(base, ast.Name) and "Strategy" in base.id:
                self.has_strategy_class = True
        self.generic_visit(node)


def analyze_strategy_source(source_code: str) -> Tuple[bool, List[str]]:
    """
    Parses Python source code and runs static AST security analysis.
    Returns (passed, list_of_errors).
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError as e:
        return False, [f"Syntax Error: {e.msg} at line {e.lineno}"]

    visitor = StrategySecurityVisitor()
    visitor.visit(tree)

    if not visitor.has_strategy_class:
        visitor.errors.append("Code must define a class that inherits from 'Strategy'.")

    passed = len(visitor.errors) == 0
    return passed, visitor.errors
