"""Tests of the Henry Hub loaders."""

from __future__ import annotations

import pandas as pd
import pytest

from gasskew.henry_hub import ln_expiry, load_ln, load_ng, parse_ln_symbol


@pytest.mark.parametrize(
    ("symbol", "trade_date", "contract", "right", "strike"),
    [
        ("LNEF7 C4500", "2026-11-02", "2027-01-01", "C", 4.5),
        ("LNEG27 P2000", "2026-11-02", "2027-02-01", "P", 2.0),
        ("LNEF0 C4500", "2029-11-02", "2030-01-01", "C", 4.5),  # the next decade
    ],
)
def test_parse_ln_symbol(
    symbol: str, trade_date: str, contract: str, right: str, strike: float
) -> None:
    """Catches a year put in the wrong decade and a strike in the wrong unit."""
    parsed = parse_ln_symbol(symbol, pd.Timestamp(trade_date))
    assert parsed == (pd.Timestamp(contract), right, strike)


@pytest.mark.parametrize(
    ("contract", "expiry"),
    [
        ("2026-12-01", "2026-11-24"),  # Thanksgiving
        ("2021-06-01", "2021-05-25"),  # Memorial Day
        ("2024-04-01", "2024-03-25"),  # Good Friday
        ("2026-08-01", "2026-07-28"),  # the 1st is a Saturday
    ],
)
def test_ln_expiry(contract: str, expiry: str) -> None:
    """Catches a holiday counted as a business day, or the count started on the wrong day."""
    assert ln_expiry(pd.Timestamp(contract)) == pd.Timestamp(expiry)


def test_loaders_keep_only_their_symbols(rows: pd.DataFrame) -> None:
    """Catches a spread or another market's rows read as an LN option or an NG future."""
    october = pd.Timestamp("2026-10-01")
    ln = load_ln(rows)[["contract", "right", "strike", "expiry"]]
    assert ln.to_dict("records") == [
        {"contract": october, "right": "C", "strike": 3.0, "expiry": pd.Timestamp("2026-09-25")}
    ]
    ng = load_ng(rows)[["contract", "settle"]]
    assert ng.to_dict("records") == [{"contract": october, "settle": 3.105}]
