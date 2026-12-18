"""Small invented data that tests start from. No market data."""

from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def options() -> pd.DataFrame:
    """One day, one contract, two strikes, with put-call parity (F = 30)."""
    df = pd.DataFrame({"right": ["C", "P", "C", "P"], "strike": [28.0, 28.0, 32.0, 32.0]})
    df["settle"] = [3.0, 1.0, 1.0, 3.0]
    df["trade_date"] = pd.Timestamp("2026-09-08")
    df["contract"] = pd.Timestamp("2026-10-01")
    df["expiry"] = pd.Timestamp("2026-09-25")
    df["settle_published_at"] = pd.Timestamp("2026-09-08 17:40", tz="UTC")
    df["settle_theoretical"] = False
    df["volume"] = 10.0
    df["open_interest"] = 100.0
    df["volume_oi_published_at"] = pd.Timestamp("2026-09-08 21:05", tz="UTC")
    return df


@pytest.fixture
def rows() -> pd.DataFrame:
    """Databento rows of an LN option on a Friday, its NG future and of a TTF option, invented."""
    ln, ttf = "LNEV6 C3000", "TFO FMV0026_OMCE0000030002092526"
    df = pd.DataFrame(
        [
            ("NGV6", "2026-09-11 18:35", "2026-09-11", 3, 3.105, None, 3),
            ("NGV6-NGX6", "2026-09-11 18:35", "2026-09-11", 3, -0.120, None, 3),  # a spread
            (ln, "2026-09-13 18:04", "2026-09-11", 3, 0.152, None, 3),  # final, sent on Sunday
            (ln, "2026-09-11 19:06", "2026-09-11", 3, 0.150, None, 2),  # preliminary
            (ln, "2026-09-13 17:00", "2026-09-11", 6, None, 50, 0),  # volume
            (ln, "2026-09-14 14:00", "2026-09-11", 9, None, 1200, 0),  # open interest
            (ln, "2026-09-11 14:00", "2026-09-10", 9, None, 1100, 0),  # a day with no settlement
            (ttf, "2026-09-08 17:43", "2026-09-08 12:00", 3, 1.85, None, 1),
            (ttf, "2026-09-08 21:00", None, 9, None, 900, 0),  # the day before's open interest
        ],
        columns=["symbol", "ts_event", "ts_ref", "stat_type", "price", "quantity", "stat_flags"],
    )
    for column in ("ts_event", "ts_ref"):
        df[column] = pd.to_datetime(df[column], utc=True, format="ISO8601")
    return df
