"""Automated audit test: ensure order_send / auto-trading code never exists."""

import ast
from pathlib import Path


def test_codebase_contains_no_order_send_or_auto_execution_calls() -> None:
    """Scan all Python files in app/ to verify no MT5 order execution APIs are used."""
    app_dir = Path(__file__).resolve().parents[2] / "app"
    assert app_dir.is_dir()

    forbidden_attributes = {
        "order_send",
        "order_calc_margin",
        "order_calc_profit",
        "order_check",
    }

    violations: list[str] = []

    for py_file in app_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in forbidden_attributes:
                violations.append(
                    f"{py_file.name}:{node.lineno} calls forbidden '{node.attr}'"
                )

    assert not violations, f"Forbidden order execution APIs detected: {violations}"
