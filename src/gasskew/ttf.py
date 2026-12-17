"""Load TTF options (ICE Endex, TFO) from Databento `statistics` rows."""

from __future__ import annotations

import re

import pandas as pd

from gasskew.databento.rows import VOLUME, daily_values
from gasskew.tables import options_table

MONTHS = "FGHJKMNQUVXZ"  # delivery month letters, January to December
# TFO FM<month>00<year>_OM<right>E<strike: 9 digits><decimals><expiry: MMDDYY>
SYMBOL = re.compile(r"TFO FM([FGHJKMNQUVXZ])00(\d{2})_OM([CP])E(\d{9})(\d)(\d{6})")


def parse_tfo_symbol(symbol: str) -> tuple[pd.Timestamp, str, float, pd.Timestamp]:
    """Contract month, right (C or P), strike and expiry.

    Parameters
    ----------
    symbol : str
        Databento raw symbol of a monthly TFO option, e.g. ``TFO FMZ0026_OMCE0000090002112626``.

    Returns
    -------
    tuple of (pd.Timestamp, str, float, pd.Timestamp)
        First day of the delivery month, ``"C"`` or ``"P"``, strike in EUR/MWh, expiry date.

    Raises
    ------
    ValueError
        If the symbol is not a monthly TFO option.
    """
    match = SYMBOL.fullmatch(symbol)
    if match is None:
        raise ValueError(f"not a monthly TFO option symbol: {symbol!r}")
    month, year, right, digits, decimals, expiry = match.groups()
    contract = pd.Timestamp(year=2000 + int(year), month=MONTHS.index(month) + 1, day=1)
    strike = int(digits) / 10 ** int(decimals)
    return contract, right, strike, pd.Timestamp(pd.to_datetime(expiry, format="%m%d%y"))


def load_tfo(rows: pd.DataFrame) -> pd.DataFrame:
    """daily_values(rows), add contract, right, strike, expiry, then options_table.

    Parameters
    ----------
    rows : pd.DataFrame
        Databento `statistics` rows of TFO options.

    Returns
    -------
    pd.DataFrame
        One line per option and trade date, with the OPTIONS columns of `gasskew.tables`.
    """
    rows = rows.copy()

    # Volume rows have no trade date: it is the Amsterdam day they were sent.
    undated = (rows["stat_type"] == VOLUME) & rows["ts_ref"].isna()
    amsterdam_day = rows.loc[undated, "ts_event"].dt.tz_convert("Europe/Amsterdam").dt.normalize()
    rows.loc[undated, "ts_ref"] = amsterdam_day.dt.tz_localize(None).dt.tz_localize("UTC")

    table = daily_values(rows)

    # Open interest is sent only when it isn't zero, so missing means 0,
    # except on the last day, where it hasn't been sent yet.
    before_last = table["trade_date"] < table["trade_date"].max()
    table.loc[before_last, "open_interest"] = table.loc[before_last, "open_interest"].fillna(0)

    parsed = pd.DataFrame([parse_tfo_symbol(s) for s in table["symbol"]], index=table.index)
    table[["contract", "right", "strike", "expiry"]] = parsed

    # Some June 2022 symbols carry 26 May, the expiry before the Jubilee moved the
    # late-May bank holiday to 2 June; the options expired on 27 May.
    june_2022 = table["contract"] == pd.Timestamp("2022-06-01")  # contract = first delivery day
    table.loc[june_2022, "expiry"] = pd.Timestamp("2022-05-27")
    return options_table(table)
