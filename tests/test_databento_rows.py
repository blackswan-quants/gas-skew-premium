"""Tests of daily_values."""

from __future__ import annotations

import pandas as pd

from gasskew.databento.rows import daily_values


def test_henry_hub(rows: pd.DataFrame) -> None:
    """Catches a preliminary price kept, or volume and open interest swapped or dated too early."""
    table = daily_values(rows[rows["symbol"] == "LNEV6 C3000"])
    assert table["settle"].tolist() == [0.152]
    line = table.iloc[0]
    assert (line["volume"], line["open_interest"]) == (50, 1200)
    assert line["volume_oi_published_at"] == pd.Timestamp("2026-09-14 14:00", tz="UTC")


def test_ttf(rows: pd.DataFrame) -> None:
    """Catches the undated open interest, which is the day before's, put on the wrong day."""
    table = daily_values(rows[rows["symbol"].str.startswith("TFO")])
    assert table["trade_date"].tolist() == [pd.Timestamp("2026-09-08")]
    assert table["settle_flags"].tolist() == [1]
    assert table["open_interest"].isna().all()
