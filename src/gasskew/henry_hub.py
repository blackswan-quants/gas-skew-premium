"""Load Henry Hub LN options and NG futures from Databento `statistics` rows.

Prices and strikes are in USD/MMBtu. Symbols look like `LNEF7 C4500` (LN option on January 2027,
call, strike 4.500) and `NGF7` (NG future, January 2027).
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
from pandas.tseries.holiday import GoodFriday, USMemorialDay, USThanksgivingDay

from gasskew.databento.rows import daily_values
from gasskew.tables import FUTURES, options_table, to_table

MONTHS = "FGHJKMNQUVXZ"  # CME month codes, January to December

# Spreads and other markets share the feed: their symbols don't match, so they are skipped.
LN_OPTION = r"LNE([FGHJKMNQUVXZ]\d{1,2}) ([CP])(\d+)"  # month and year, right, strike
NG_FUTURE = r"NG([FGHJKMNQUVXZ]\d{1,2})"  # month and year

# The only exchange holidays that can fall in the last 4 business days of a month, so the only
# ones that move an expiry. Not the US federal calendar: it closes 31 Dec when 1 Jan is a
# Saturday, CME doesn't (NG January 2022 expired on 29 Dec 2021). 2010 to 2040 covers our data
# and every contract listed during it. Built once, because busday_offset is slow otherwise.
BUSINESS_DAYS = np.busdaycalendar(
    holidays=[
        day.date()
        for rule in (GoodFriday, USMemorialDay, USThanksgivingDay)
        for day in rule.dates(pd.Timestamp("2010-01-01"), pd.Timestamp("2040-12-31"))
    ]
)


def _contract_month(code: str, trade_date: pd.Timestamp) -> pd.Timestamp:
    """First day of the delivery month of a code such as `F7` or `F27` (January 2027)."""
    month = MONTHS.index(code[0]) + 1
    digits = code[1:]
    if len(digits) == 2:
        year = 2000 + int(digits)
    else:
        # One digit: the first year ending with it, not before the trade date's year.
        # (digit - year) % 10 is how many years ahead that is, from 0 to 9.
        year = trade_date.year + (int(digits) - trade_date.year) % 10
    return pd.Timestamp(year, month, 1)


def parse_ln_symbol(symbol: str, trade_date: pd.Timestamp) -> tuple[pd.Timestamp, str, float]:
    """Contract month, right (C or P) and strike of an LN option symbol.

    `LNEF7 C4500` traded on 2 Nov 2026 is January 2027, a call, strike 4.5 USD/MMBtu.
    """
    match = re.fullmatch(LN_OPTION, symbol)
    if match is None:
        raise ValueError(f"not an LN option symbol: {symbol!r}")
    code, right, strike = match.groups()
    return _contract_month(code, trade_date), right, int(strike) / 1000  # strike in 1/1000 USD


def ln_expiry(contract: pd.Timestamp) -> pd.Timestamp:
    """4th last business day before the delivery month.

    One business day before the NG future stops trading (CME rule 560.05).
    """
    # Step back 4 business days from the 1st. When the 1st is a weekend, "forward" moves it to the
    # next business day, so the first step back is still the previous month's last business day.
    expiry = np.busday_offset(contract.date(), -4, roll="forward", busdaycal=BUSINESS_DAYS)
    return pd.Timestamp(expiry)


def load_ln(rows: pd.DataFrame) -> pd.DataFrame:
    """OPTIONS table of the LN options in Databento `statistics` rows.

    Theoretical settlements (`settle_flags` without value 2) are kept, like the others.
    """
    rows = rows[rows["symbol"].str.fullmatch(LN_OPTION)]
    df = daily_values(rows)
    parsed = [
        parse_ln_symbol(s, day) for s, day in zip(df["symbol"], df["trade_date"], strict=True)
    ]
    df = df.join(pd.DataFrame(parsed, columns=["contract", "right", "strike"], index=df.index))
    df["expiry"] = df["contract"].map(ln_expiry)
    return options_table(df)


def load_ng(rows: pd.DataFrame) -> pd.DataFrame:
    """FUTURES table of the NG futures in Databento `statistics` rows."""
    rows = rows[rows["symbol"].str.fullmatch(NG_FUTURE)]
    df = daily_values(rows)
    df["contract"] = [
        _contract_month(s.removeprefix("NG"), day)
        for s, day in zip(df["symbol"], df["trade_date"], strict=True)
    ]
    return to_table(df, FUTURES)
