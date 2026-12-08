"""Tests of read_files and daily_values."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import databento as db
import pandas as pd
import pytest

from gasskew.databento.rows import daily_values, read_files


def test_read_files(rows: pd.DataFrame, monkeypatch: pytest.MonkeyPatch) -> None:
    """Catches Databento's 'no quantity' number read as a huge volume, or a file left out."""
    quantity = [2**63 - 1 if pd.isna(q) else int(q) for q in rows["quantity"]]
    record = rows.assign(quantity=pd.Series(quantity, dtype="int64"))
    record = record.assign(instrument_id=1).set_index(rows["ts_event"].rename("ts_recv"))
    store = Mock()
    store.to_df.return_value = record
    monkeypatch.setattr(db.DBNStore, "from_file", Mock(return_value=store))
    read = read_files([Path("a.dbn.zst"), Path("b.dbn.zst")])
    assert list(read) == list(rows)
    assert len(read) == 2 * len(rows)
    assert read["quantity"].max() == 1200
    with pytest.raises(ValueError, match="no Databento files"):
        read_files([])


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
