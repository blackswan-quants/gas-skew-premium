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
    "settle_theoretical": "boolean",  # computed by the exchange, not traded; empty for TTF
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
    """Build an OPTIONS, FUTURES or SERIES table from a loader's rows.

    Keeps only the table's columns, in the table's order, gives each column its type and
    sorts the rows by the table's key: the `KEY` columns it has, such as trade date,
    contract, strike and right for OPTIONS.

    Parameters
    ----------
    df : pd.DataFrame
        A loader's rows, with at least the table's columns; any other column is dropped.
    columns : dict[str, str]
        The table: `OPTIONS`, `FUTURES` or `SERIES`.

    Returns
    -------
    pd.DataFrame
        The table, with a fresh index and the units of `df`.

    Raises
    ------
    ValueError
        If two rows have the same key, listing those keys.
    """
    table = df[list(columns)].astype(columns)
    key = [name for name in KEY if name in columns]
    duplicated = table.duplicated(key, keep=False)
    if duplicated.any():
        raise ValueError(f"duplicate rows:\n{_distinct(table[duplicated], key)}")
    return table.sort_values(key, ignore_index=True)


def options_table(df: pd.DataFrame) -> pd.DataFrame:
    """Build the OPTIONS table from one market's decoded option rows and check every row.

    Every row needs a right of C or P, a settlement that is there and not negative, a trade
    date on or before expiry and an expiry before delivery starts, and every contract needs
    one expiry. A row that breaks this comes from a symbol read wrongly, a settlement chosen
    wrongly or a fault in the data.

    Parameters
    ----------
    df : pd.DataFrame
        Option rows of one market with at least the `OPTIONS` columns; strike and settle in
        USD/MMBtu for Henry Hub, EUR/MWh for TTF.

    Returns
    -------
    pd.DataFrame
        The OPTIONS table, sorted by trade date, contract, strike and right.

    Raises
    ------
    ValueError
        If a row breaks one of these rules, or two rows have the same key, naming the rule
        and listing the contracts and dates.
    """
    table = to_table(df, OPTIONS)
    rules = {  # what every row needs; a missing value breaks the rule too
        "right C or P": table["right"].isin(["C", "P"]),
        "settle there and not negative": table["settle"] >= 0,
        "trade date on or before expiry": table["trade_date"] <= table["expiry"],
        "expiry before delivery starts": table["expiry"] < table["contract"],
        "one expiry per contract": table.groupby("contract")["expiry"].transform("nunique") == 1,
    }
    for rule, ok in rules.items():
        if not ok.all():
            where = _distinct(table[~ok], ["trade_date", "contract", "expiry"])
            raise ValueError(f"rows break '{rule}':\n{where}")
    return table


def _distinct(rows: pd.DataFrame, columns: list[str]) -> str:
    """Show the distinct values of some columns of the rows, one line each, for a message."""
    return rows[columns].drop_duplicates().to_string(index=False)
