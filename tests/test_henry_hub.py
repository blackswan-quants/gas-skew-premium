"""Tests of the Henry Hub loaders."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import pytest

from gasskew.henry_hub import ln_expiry, load_ln, load_ng, parse_ln_symbol

Loader = Callable[[pd.DataFrame], pd.DataFrame]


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


def test_theoretical_settlements_flagged(rows: pd.DataFrame) -> None:
    """Catches the flag read the wrong way round, or a theoretical settlement dropped."""
    final = rows[(rows["symbol"] == "LNEV6 C3000") & (rows["stat_flags"] == 3)]  # actual
    theoretical = final.assign(symbol="LNEV6 C9000", stat_flags=1)
    table = load_ln(pd.concat([rows, theoretical], ignore_index=True))
    assert table.set_index("strike")["settle_theoretical"].to_dict() == {3.0: False, 9.0: True}


def _with_settlements(rows: pd.DataFrame, symbols: list[str], trade_date: str) -> pd.DataFrame:
    """Add a settlement row for each symbol on the trade date to the sample rows."""
    day = pd.Timestamp(trade_date, tz="UTC")
    extra = [rows.iloc[[0]].assign(symbol=symbol, ts_ref=day) for symbol in symbols]
    return pd.concat([rows, *extra], ignore_index=True)


@pytest.mark.parametrize(
    ("loader", "symbols"),
    [
        (load_ln, ["LNEV2026 C3000", "LNEV6 C30.5"]),  # four-digit year, strike with a dot
        (load_ng, ["NGV2026", "NGV6 C3000"]),  # four-digit year, an option
    ],
)
def test_unknown_formats_raise(rows: pd.DataFrame, loader: Loader, symbols: list[str]) -> None:
    """Catches a symbol we can't read skipped in silence, or only the first one named."""
    with pytest.raises(ValueError, match="unknown") as error:
        loader(_with_settlements(rows, symbols, "2026-09-11"))
    assert all(symbol in str(error.value) for symbol in symbols)


@pytest.mark.parametrize(("loader", "symbol"), [(load_ln, "LNEF6 C3000"), (load_ng, "NGF6")])
def test_delivered_contract_raises(rows: pd.DataFrame, loader: Loader, symbol: str) -> None:
    """Catches a contract read in the wrong decade: F6 on 2 Feb 2026 would be January 2026."""
    with pytest.raises(ValueError, match="delivery") as error:
        loader(_with_settlements(rows, [symbol], "2026-02-02"))
    assert symbol in str(error.value)
    assert "2026-02-02" in str(error.value)
