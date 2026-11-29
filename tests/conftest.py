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
    df["volume"] = 10.0
    df["open_interest"] = 100.0
    df["volume_oi_published_at"] = pd.Timestamp("2026-09-08 21:05", tz="UTC")
    return df
