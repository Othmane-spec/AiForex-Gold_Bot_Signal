"""Automated audit test: ensure order_send / auto-trading code never exists."""

import ast
from pathlib import Path


def test_codebase_contains_no_order_send_or_auto_execution_calls() -> None:
    """Scan all Python files in app/ to verify no MT5 order execution APIs are used."""
    app_dir = Path(__file__).resolve().parents[2] / "app"
    assert app_dir.is_dir()

    forbidden_attributes = {
        "order_send",
        "order_check",
    }
    calculation_only = {"order_calc_margin", "order_calc_profit"}

    violations: list[str] = []

    for py_file in app_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(py_file))
        # MQL5 documents these as numerical estimators, not order submissions.
        # Restrict even these to exactly one read-only adapter method.
        allowed_calc_nodes = set()
        if py_file == app_dir / "market_data" / "mt5_connector.py":
            for method in ast.walk(tree):
                if (
                    isinstance(method, ast.FunctionDef)
                    and method.name == "estimate_position_risk"
                ):
                    allowed_calc_nodes.update(ast.walk(method))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and (
                node.attr in forbidden_attributes
                or (node.attr in calculation_only and node not in allowed_calc_nodes)
            ):
                violations.append(
                    f"{py_file.name}:{node.lineno} calls forbidden '{node.attr}'"
                )

    assert not violations, f"Forbidden order execution APIs detected: {violations}"
