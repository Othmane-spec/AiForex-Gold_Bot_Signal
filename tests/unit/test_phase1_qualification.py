"""Explicit historical calendar exceptions must not become universal rules."""

import pandas as pd

from ops.phase1_qualification import expected_quarters


def test_observed_calendar_handles_european_and_us_transition_week():
    quarters = expected_quarters()
    # During the unusual week, UTC close is 21:00 and reopen is 22:00.
    assert pd.Timestamp("2026-10-26T20:45Z") in quarters
    assert pd.Timestamp("2026-10-26T21:00Z") not in quarters
    assert pd.Timestamp("2026-10-26T22:00Z") in quarters
    assert pd.Timestamp("2026-11-02T22:00Z") not in quarters
    assert pd.Timestamp("2026-11-02T23:00Z") in quarters


def test_observed_holiday_partial_hours_are_not_filled():
    quarters = expected_quarters()
    assert pd.Timestamp("2026-09-07T18:15Z") in quarters
    assert pd.Timestamp("2026-09-07T18:30Z") not in quarters
    assert pd.Timestamp("2026-09-07T22:00Z") in quarters
    assert pd.Timestamp("2026-11-26T19:15Z") in quarters
    assert pd.Timestamp("2026-11-26T19:30Z") not in quarters
    assert pd.Timestamp("2026-11-27T19:30Z") in quarters
    assert pd.Timestamp("2026-11-27T19:45Z") not in quarters
