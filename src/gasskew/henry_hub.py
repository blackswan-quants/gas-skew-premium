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
    """Return the first day of the delivery month of a code such as `F7` or `F27` (January 2027)."""
    month = MONTHS.index(code[0]) + 1
    digits = code[1:]
    if len(digits) == 2:
        year = 2000 + int(digits)
    else:
        # One digit: the first year ending with it, not before the trade date's year.
        # (digit - year) % 10 is how many years ahead that is, from 0 to 9.
        year = trade_date.year + (int(digits) - trade_date.year) % 10
    return pd.Timestamp(year, month, 1)


def _check_not_delivered(df: pd.DataFrame) -> None:
    """Raise a ValueError listing the symbols and trade dates whose delivery month already began."""
    # A contract stops trading before its delivery month: this is a year read in the wrong decade.
    started = df[df["contract"] < df["trade_date"]]
    if not started.empty:
        where = started[["symbol", "trade_date"]].to_string(index=False)
        raise ValueError(f"delivery month starts before the trade date:\n{where}")


def parse_ln_symbol(symbol: str, trade_date: pd.Timestamp) -> tuple[pd.Timestamp, str, float]:
    """Read the delivery month, right and strike from an LN option symbol.

    `LNEF7 C4500` traded on 2 Nov 2026 is January 2027, a call, strike 4.5 USD/MMBtu.

    Parameters
    ----------
    symbol : str
        `LNE`, a month code with a one- or two-digit year, a space, C or P, and the strike in
        thousandths of a USD/MMBtu, such as `LNEF7 C4500`.
    trade_date : pd.Timestamp
        The day it traded, which tells the decade of a one-digit year.

    Returns
    -------
    tuple[pd.Timestamp, str, float]
        The first day of the delivery month, the right (C or P) and the strike in USD/MMBtu.

    Raises
    ------
    ValueError
        If the symbol is not an LN option symbol, naming it.
    """
    match = re.fullmatch(LN_OPTION, symbol)
    if match is None:
        raise ValueError(f"not an LN option symbol: {symbol!r}")
    code, right, strike = match.groups()
    return _contract_month(code, trade_date), right, int(strike) / 1000  # strike in 1/1000 USD


def ln_expiry(contract: pd.Timestamp) -> pd.Timestamp:
    """Return the expiry date of LN options on a delivery month.

    LN options expire on the 4th last business day before the delivery month, one business day
    before the NG future stops trading (CME rule 560.05).

    Parameters
    ----------
    contract : pd.Timestamp
        The first day of the delivery month.

    Returns
    -------
    pd.Timestamp
        The expiry date, with no time.
    """
    # Step back 4 business days from the 1st. When the 1st is a weekend, "forward" moves it to the
    # next business day, so the first step back is still the previous month's last business day.
    expiry = np.busday_offset(contract.date(), -4, roll="forward", busdaycal=BUSINESS_DAYS)
    return pd.Timestamp(expiry)


def load_ln(rows: pd.DataFrame) -> pd.DataFrame:
    """Build the OPTIONS table from Databento statistics rows of LN options.

    Keeps the rows of LN option symbols and skips spreads and other markets. Puts each
    option's numbers of a day on one line, reads delivery month, right and strike from the
    symbol and adds the expiry. Theoretical settlements are kept and marked in
    `settle_theoretical`.

    Parameters
    ----------
    rows : pd.DataFrame
        Databento `statistics` rows, as `gasskew.databento.rows.read_files` returns them;
        prices in USD/MMBtu.

    Returns
    -------
    pd.DataFrame
        The OPTIONS table of the LN options; strikes and settlements in USD/MMBtu.

    Raises
    ------
    ValueError
        If symbols start with `LNE` but have another shape, listing all of them; if a delivery
        month starts before its trade date, listing the symbols and dates; or if a row breaks a
        rule of `options_table`.
    """
    symbols = rows["symbol"]
    # Starts like an LN option but has another shape: a format we don't know, so we stop.
    unknown = symbols[symbols.str.startswith("LNE") & ~symbols.str.fullmatch(LN_OPTION)]
    if not unknown.empty:
        raise ValueError(f"unknown LN symbol format: {sorted(set(unknown))}")
    df = daily_values(rows[symbols.str.fullmatch(LN_OPTION)])
    # CME computed the price itself, with no trade behind it, when bit 1 (value 2) is not set.
    df["settle_theoretical"] = (df["settle_flags"] & 2) == 0
    parsed = [
        parse_ln_symbol(s, day) for s, day in zip(df["symbol"], df["trade_date"], strict=True)
    ]
    df = df.join(pd.DataFrame(parsed, columns=["contract", "right", "strike"], index=df.index))
    _check_not_delivered(df)
    df["expiry"] = df["contract"].map(ln_expiry)
    return options_table(df)


def load_ng(rows: pd.DataFrame) -> pd.DataFrame:
    """Build the FUTURES table from Databento statistics rows of NG futures.

    Keeps the rows of NG future symbols and skips calendar spreads (`NGV6-NGX6`) and other
    markets. Puts each future's settlement of a day on one line and reads the delivery month
    from the symbol.

    Parameters
    ----------
    rows : pd.DataFrame
        Databento `statistics` rows, as `gasskew.databento.rows.read_files` returns them;
        prices in USD/MMBtu.

    Returns
    -------
    pd.DataFrame
        The FUTURES table of the NG futures; settlements in USD/MMBtu.

    Raises
    ------
    ValueError
        If symbols start with `NG`, have no `-` and are not NG futures, listing all of them; if
        a delivery month starts before its trade date, listing the symbols and dates; or if two
        rows have the same trade date and contract.
    """
    symbols = rows["symbol"]
    # Spreads such as NGV6-NGX6 are expected and skipped; any other NG symbol must be a future.
    unknown = symbols[
        symbols.str.startswith("NG")
        & ~symbols.str.contains("-", regex=False)
        & ~symbols.str.fullmatch(NG_FUTURE)
    ]
    if not unknown.empty:
        raise ValueError(f"unknown NG symbol format: {sorted(set(unknown))}")
    df = daily_values(rows[symbols.str.fullmatch(NG_FUTURE)])
    df["contract"] = [
        _contract_month(s.removeprefix("NG"), day)
        for s, day in zip(df["symbol"], df["trade_date"], strict=True)
    ]
    _check_not_delivered(df)
    return to_table(df, FUTURES)
