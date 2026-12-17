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
    """Read the delivery month, right, strike and expiry from a monthly TFO option symbol.

    Parameters
    ----------
    symbol : str
        Databento raw symbol of a monthly TFO option, such as
        `TFO FMZ0026_OMCE0000090002112626`: December 2026, call, strike 90 EUR/MWh, expiry
        26 Nov 2026.

    Returns
    -------
    tuple of (pd.Timestamp, str, float, pd.Timestamp)
        First day of the delivery month, `"C"` or `"P"`, strike in EUR/MWh and the expiry date
        the symbol carries.

    Raises
    ------
    ValueError
        If the symbol is not a monthly TFO option, naming it.
    """
    match = SYMBOL.fullmatch(symbol)
    if match is None:
        raise ValueError(f"not a monthly TFO option symbol: {symbol!r}")
    month, year, right, digits, decimals, expiry = match.groups()
    contract = pd.Timestamp(year=2000 + int(year), month=MONTHS.index(month) + 1, day=1)
    strike = int(digits) / 10 ** int(decimals)
    return contract, right, strike, pd.Timestamp(pd.to_datetime(expiry, format="%m%d%y"))


def load_tfo(rows: pd.DataFrame) -> pd.DataFrame:
    """Build the OPTIONS table from Databento statistics rows of monthly TFO options.

    Volume rows carry no trade date, so each takes the Amsterdam day it was sent. The rows then
    become one line per option and trade date, keeping the last settlement, volume and open
    interest sent. Each symbol gives the delivery month, right, strike and expiry, and June 2022
    gets its real expiry of 27 May. Open interest is kept as sent.

    Parameters
    ----------
    rows : pd.DataFrame
        Databento `statistics` rows of monthly TFO options, as `gasskew.databento.rows.read_files`
        returns them: prices in EUR/MWh, quantities in lots, times in UTC.

    Returns
    -------
    pd.DataFrame
        The OPTIONS table of `gasskew.tables`, one line per option and trade date: strike and
        settle in EUR/MWh, volume and open interest in lots, empty when not sent.

    Raises
    ------
    ValueError
        If a symbol is not a monthly TFO option, or a row breaks a rule of `options_table`.
    """
    rows = rows.copy()

    # Volume rows have no trade date: it is the Amsterdam day they were sent.
    undated = (rows["stat_type"] == VOLUME) & rows["ts_ref"].isna()
    amsterdam_day = rows.loc[undated, "ts_event"].dt.tz_convert("Europe/Amsterdam").dt.normalize()
    rows.loc[undated, "ts_ref"] = amsterdam_day.dt.tz_localize(None).dt.tz_localize("UTC")

    table = daily_values(rows)
    parsed = pd.DataFrame([parse_tfo_symbol(s) for s in table["symbol"]], index=table.index)
    table[["contract", "right", "strike", "expiry"]] = parsed

    # Some June 2022 symbols carry 26 May, the expiry before the Jubilee moved the
    # late-May bank holiday to 2 June; the options expired on 27 May.
    june_2022 = table["contract"] == pd.Timestamp("2022-06-01")  # contract = first delivery day
    table.loc[june_2022, "expiry"] = pd.Timestamp("2022-05-27")
    return options_table(table)
