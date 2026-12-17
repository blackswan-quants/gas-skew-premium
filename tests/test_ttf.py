"""Tests of the TTF loader."""

from __future__ import annotations

import pandas as pd

from gasskew.ttf import load_tfo, parse_tfo_symbol

TTF = "TFO FMV0026_OMCE0000030002092526"


def test_parse_symbol() -> None:
    """Catches the month, strike decimals or expiry read from the wrong digits."""
    contract, right, strike, expiry = parse_tfo_symbol("TFO FMZ0026_OMCE0000090002112626")
    assert (contract, right, strike) == (pd.Timestamp("2026-12-01"), "C", 90.0)
    assert expiry == pd.Timestamp("2026-11-26")


def test_volume_and_open_interest(rows: pd.DataFrame) -> None:
    """Catches the undated volume dropped and the next day's open interest put on the wrong day."""
    sent = pd.DataFrame(
        [
            (TTF, "2026-09-08 21:00", None, 6, None, 40, 0),  # volume, no trade date
            (TTF, "2026-09-09 11:20", "2026-09-08", 9, None, 1000, 0),  # open interest
        ],
        columns=rows.columns,
    )
    for column in ("ts_event", "ts_ref"):
        sent[column] = pd.to_datetime(sent[column], utc=True)
    table = load_tfo(pd.concat([rows[rows["symbol"] == TTF], sent], ignore_index=True))
    line = table.iloc[0]
    assert len(table) == 1
    assert line["trade_date"] == pd.Timestamp("2026-09-08")
    assert (line["volume"], line["open_interest"]) == (40, 1000)
    assert line["volume_oi_published_at"] == pd.Timestamp("2026-09-09 11:20", tz="UTC")


def test_open_interest_left_empty(rows: pd.DataFrame) -> None:
    """Catches missing open interest filled with 0, when empty can also mean unpublished or lost."""
    next_day = pd.DataFrame(
        [(TTF, "2026-09-09 17:43", "2026-09-09 12:00", 3, 1.90, None, 1)],  # settlement
        columns=rows.columns,
    )
    for column in ("ts_event", "ts_ref"):
        next_day[column] = pd.to_datetime(next_day[column], utc=True)
    table = load_tfo(pd.concat([rows[rows["symbol"] == TTF], next_day], ignore_index=True))
    assert len(table) == 2
    assert table["open_interest"].isna().all()


def test_june_2022_expiry() -> None:
    """Catches June 2022 given the 26 May its symbols carry, or the fix reaching other contracts."""
    symbols = [
        "TFO FMM0022_OMCE0000030002052622",  # June, carries 26 May
        "TFO FMM0022_OMCE0000040002052622",  # June, carries 26 May
        "TFO FMM0022_OMCE0000050002052722",  # June, carries 27 May
        "TFO FMN0022_OMCE0000050002062422",  # July, expires 24 June
    ]
    rows = pd.DataFrame({"symbol": symbols, "stat_type": 3, "price": 1.0, "quantity": None})
    rows["ts_event"] = pd.Timestamp("2022-05-20 17:40", tz="UTC")
    rows["ts_ref"] = pd.Timestamp("2022-05-20", tz="UTC")
    rows["stat_flags"] = 1
    expiry = load_tfo(rows).groupby("contract")["expiry"].unique().map(list).to_dict()
    assert expiry == {
        pd.Timestamp("2022-06-01"): [pd.Timestamp("2022-05-27")],
        pd.Timestamp("2022-07-01"): [pd.Timestamp("2022-06-24")],
    }
