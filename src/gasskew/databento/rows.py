"""Read Databento `statistics` rows."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import databento as db
import pandas as pd

SETTLEMENT, VOLUME, OPEN_INTEREST = 3, 6, 9  # Databento's stat_type
NO_QUANTITY = 2**63 - 1  # what Databento sends in `quantity` for a price
COLUMNS = ["symbol", "ts_event", "ts_ref", "stat_type", "price", "quantity", "stat_flags"]


def read_files(paths: Iterable[Path]) -> pd.DataFrame:
    """Read downloaded Databento `statistics` files into the rows the loaders take.

    Henry Hub files are large, so read a market a few files at a time and keep only what the
    loaders return.

    Parameters
    ----------
    paths : Iterable[Path]
        `.dbn.zst` files from `gasskew.databento.download`, such as
        `sorted(Path("data/raw/databento/ttf").glob("TFO_*.dbn.zst"))`.

    Returns
    -------
    pd.DataFrame
        One row per Databento record: `symbol`, `ts_event` and `ts_ref` (UTC), `stat_type`,
        `price` (USD/MMBtu for Henry Hub, EUR/MWh for TTF), `quantity` (lots, empty when
        Databento sends none) and `stat_flags`.

    Raises
    ------
    ValueError
        If `paths` is empty.
    """
    frames = [db.DBNStore.from_file(path).to_df() for path in paths]
    if not frames:
        raise ValueError("no Databento files given")
    rows = pd.concat(frames, ignore_index=True)[COLUMNS]
    rows["quantity"] = rows["quantity"].where(rows["quantity"] != NO_QUANTITY).astype(float)
    return rows


def daily_values(rows: pd.DataFrame) -> pd.DataFrame:
    """Turn Databento `statistics` rows into one line per symbol and day with its settlement.

    Databento sends every number as its own row, often more than once (a preliminary
    settlement, then the final one): the last one sent is kept. Rows with no trade date
    (`ts_ref`) are skipped, because on TTF they hold old open interest. A day with volume or
    open interest but no settlement gets no line.

    Parameters
    ----------
    rows : pd.DataFrame
        Databento `statistics` rows of one market, with columns `symbol`, `ts_event` and
        `ts_ref` (UTC), `stat_type`, `price`, `quantity` and `stat_flags`.

    Returns
    -------
    pd.DataFrame
        One line per symbol and trade date: `symbol`, `trade_date` (no time zone), `settle`
        (USD/MMBtu for Henry Hub, EUR/MWh for TTF), `settle_published_at` (UTC),
        `settle_flags` (Databento's `stat_flags`), `volume` and `open_interest` in lots, empty
        when not sent, and `volume_oi_published_at` (UTC, when open interest arrived).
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
