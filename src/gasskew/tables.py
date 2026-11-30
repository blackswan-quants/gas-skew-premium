"""Columns every loader returns.

Each market has its own tables, so units never mix: USD/MMBtu for Henry Hub, EUR/MWh for TTF.
`contract` is the first day of the delivery month.
Times are UTC.
Volume and open interest are in lots; their publication time is the later of the two.
A series name ends with its unit, such as `us_storage_bcf`.

As-of rule: a price belongs to its trade date; anything else counts only if published before that
day's settlement window starts.
"""

from __future__ import annotations

import pandas as pd

DATE, TIME = "datetime64[us]", "datetime64[us, UTC]"

OPTIONS = {
    "trade_date": DATE,
    "contract": DATE,
    "expiry": DATE,
    "right": "str",  # C or P
    "strike": "float",
    "settle": "float",
    "settle_published_at": TIME,
    "volume": "float",
    "open_interest": "float",
    "volume_oi_published_at": TIME,
}
FUTURES = {
    "trade_date": DATE,
    "contract": DATE,
    "settle": "float",
    "settle_published_at": TIME,
}
SERIES = {  # storage and rates
    "series": "str",
    "ref_date": DATE,  # the day the value describes
    "version": "str",  # original (first print) or latest (revised)
    "value": "float",
    "published_at": TIME,
}


KEY = ("trade_date", "contract", "strike", "right", "series", "ref_date", "version")


def to_table(df: pd.DataFrame, columns: dict[str, str]) -> pd.DataFrame:
    """Return the given columns with their types, sorted. Fails on duplicate rows."""
    table = df[list(columns)].astype(columns)
    key = [name for name in KEY if name in columns]
    assert not table.duplicated(key).any(), "duplicate rows"
    return table.sort_values(key, ignore_index=True)


def options_table(df: pd.DataFrame) -> pd.DataFrame:
    """Return the OPTIONS columns of one market, sorted. Fails on impossible rows."""
    table = to_table(df, OPTIONS)
    assert table["right"].isin(["C", "P"]).all(), "right must be C or P"
    assert (table["settle"] >= 0).all(), "settle missing or negative"
    assert (table["trade_date"] <= table["expiry"]).all(), "trade date after expiry"
    assert (table["expiry"] < table["contract"]).all(), "expiry after delivery starts"
    assert (table.groupby("contract")["expiry"].nunique() == 1).all(), "two expiries"
    return table
