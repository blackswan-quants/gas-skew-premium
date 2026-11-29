"""Tests of the shared tables."""

from __future__ import annotations

import pandas as pd
import pytest

from gasskew.tables import OPTIONS, SERIES, options_table, to_table


def test_valid_options_pass(options: pd.DataFrame) -> None:
    """Catches a rule so strict that correct data is refused."""
    assert list(options_table(options)) == list(OPTIONS)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("strike", 32.0, "duplicate"),  # preliminary and final settlement both kept
        ("right", "Call", "right"),
        ("settle", None, "settle"),
        ("trade_date", pd.Timestamp("2026-09-28"), "after expiry"),
        ("contract", pd.Timestamp("2026-09-01"), "delivery"),  # month decoded one too early
        ("expiry", pd.Timestamp("2026-09-24"), "two expiries"),  # TFO June 2022 has two
    ],
)
def test_impossible_option(options: pd.DataFrame, column: str, value: object, message: str) -> None:
    """Catches symbols decoded wrongly and settlements chosen wrongly."""
    options.loc[0, column] = value
    with pytest.raises(AssertionError, match=message):
        options_table(options)


def test_first_print_and_revision_are_both_kept() -> None:
    """Catches a revised storage value replacing the one the market saw."""
    week = {
        "series": "us_storage_bcf",
        "ref_date": pd.Timestamp("2026-09-04"),
        "published_at": pd.NaT,
    }
    rows = [
        {**week, "version": "original", "value": 3100.0},
        {**week, "version": "latest", "value": 3104.0},
    ]
    df = pd.DataFrame(rows)
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True)
    assert len(to_table(df, SERIES)) == 2
