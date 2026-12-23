"""Reconciliation planning must preserve IDs and stay within the approved window."""

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("MetaTrader5")

from ops.phase1_reconcile import START, diff, same  # noqa: E402


def row(tf, at, identity, close="100"):
    return {
        "id": identity,
        "symbol_id": "symbol",
        "timeframe": tf,
        "open_time": at.isoformat(),
        "open": "100",
        "high": "110",
        "low": "90",
        "close": close,
        "tick_volume": "10",
        "spread": "15",
        "is_complete": True,
    }


def test_reconciliation_plan_scopes_updates_inserts_and_removals():
    h = timedelta(hours=1)
    before = [
        row("H1", START - h, "old"),
        row("H1", START, "keep-id", "101"),
        row("H1", START + h, "extra"),
        row("H1", START + 3 * h, "future"),
        row("M15", START, "same"),
    ]
    candidate = [
        row("H1", START, "candidate"),
        row("H1", START + 2 * h, "new"),
        row("M15", START, "candidate-m15"),
    ]
    # Broker candidate contains no actual database identifiers.
    candidate = [
        {k: v for k, v in r.items() if k not in ("id", "symbol_id")} for r in candidate
    ]
    plan = diff(before, candidate, START + 4 * h)
    assert [r["id"] for r in plan["updates"]] == ["keep-id"]
    assert len(plan["inserts"]) == 1
    assert plan["deletes"] == ["extra"]
    assert plan["unchanged"] == 1


def test_numeric_equivalence_and_completeness():
    r = row("H1", datetime(2026, 12, 1, tzinfo=UTC), "id")
    assert same(r, {**r, "close": "100.0000000000"})
    assert not same(r, {**r, "is_complete": False})
