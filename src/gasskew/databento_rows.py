"""Read Databento `statistics` rows."""

from __future__ import annotations

import pandas as pd

SETTLEMENT, VOLUME, OPEN_INTEREST = 3, 6, 9  # Databento's stat_type


def daily_values(rows: pd.DataFrame) -> pd.DataFrame:
    """Put each symbol's settlement, volume and open interest of a day on one line.

    Databento sends every number as its own row, often more than once: the last one is kept. Rows
    with no trade date (`ts_ref`) are skipped, because on TTF they hold old open interest.
    """
    key = ["symbol", "trade_date"]
    rows = rows.dropna(subset=["ts_ref"]).sort_values("ts_event")
    rows["trade_date"] = rows["ts_ref"].dt.tz_localize(None).dt.normalize()
    last = rows.drop_duplicates([*key, "stat_type"], keep="last").set_index(key)
    settle, volume, oi = (last[last["stat_type"] == t] for t in (SETTLEMENT, VOLUME, OPEN_INTEREST))
    columns = {
        "settle": settle["price"],
        "settle_published_at": settle["ts_event"],
        "settle_flags": settle["stat_flags"],  # tells theoretical prices apart
        "volume": volume["quantity"],
        "open_interest": oi["quantity"],
        "volume_oi_published_at": oi["ts_event"],  # with volume or after it
    }
    return pd.DataFrame(columns, index=settle.index).reset_index()
