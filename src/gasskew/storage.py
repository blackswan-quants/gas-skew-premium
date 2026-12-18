"""Gas storage of the EU, the Netherlands and Germany from GIE AGSI+, and of the US from EIA.

AGSI+: only the latest values exist, AGSI+ keeps no copy of what it first published.
Data credited to GIE AGSI+ (agsi.gie.eu).
EIA: weekly Lower 48 working gas, latest values only for now. Public domain, credited to the
US Energy Information Administration (eia.gov).
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from gasskew.tables import SERIES, to_table

API = "https://agsi.gie.eu/api"
FIELDS = {"gasInStorage": "storage_twh", "full": "full_pct"}  # API field -> end of series name
STATUSES = ("C", "E", "N")  # confirmed, estimated, no data

EIA_API = "https://api.eia.gov/v2/natural-gas/stor/wkly/data/"
EIA_SERIES = "NW2_EPG0_SWO_R48_BCF"  # Lower 48 working gas in underground storage, Bcf
# Weeks EIA published at another time than the Thursday rule in `load_eia`, New York time.
EIA_RELEASES = {
    # First report with five regions (ir.eia.gov/ngs/faqregions.html).
    date(2015, 11, 6): datetime(2015, 11, 16, 15, 0),
}


def fetch_agsi(key: str, area: str, start: date, end: date) -> list[dict[str, str]]:
    """Download the daily AGSI+ records of one area between two gas days, as the API sends them.

    Parameters
    ----------
    key : str
        Personal AGSI+ API key.
    area : str
        "eu" for the EU total, or a country code such as "nl" or "de".
    start, end : date
        First and last gas day, both included.

    Returns
    -------
    list[dict[str, str]]
        One record per gas day, with the API's fields; gas in storage in TWh, fill level in
        percent.

    Raises
    ------
    ValueError
        If a page of the answer comes back empty, naming the area and the page.
    """
    query: dict[str, str | int] = {"from": start.isoformat(), "to": end.isoformat(), "size": 300}
    if area == "eu":  # the API asks for the EU total and for countries in different ways
        query["type"] = "eu"
    else:
        query["country"] = area
    # The API refuses Python's default user agent (403), so we send our own.
    headers = {"x-key": key, "User-Agent": "gasskew"}
    records: list[dict[str, str]] = []
    page, last_page = 1, 1
    while page <= last_page:
        query["page"] = page
        url = f"{API}?{urlencode(query)}"
        with urlopen(Request(url, headers=headers), timeout=60) as response:
            body = json.load(response)
        # A page once came back empty: fail rather than return a shorter history.
        if not body["data"]:
            raise ValueError(f"AGSI+ sent an empty page {page} of {area}")
        records += body["data"]
        last_page = body["last_page"]
        page += 1
    return records


def load_agsi(records: list[dict[str, str]]) -> pd.DataFrame:
    """Build the SERIES table of gas in storage and fill level from AGSI+ records.

    Parameters
    ----------
    records : list[dict[str, str]]
        Records of one or more areas, as `fetch_agsi` returns them.

    Returns
    -------
    pd.DataFrame
        The SERIES table with two series per area: `<area>_storage_twh` (gas in storage, TWh)
        and `<area>_full_pct` (fill level, percent of capacity). `ref_date` is the gas day,
        `version` is "latest", `published_at` is in UTC.

    Raises
    ------
    ValueError
        If a status is not C, E or N; if a gas day between an area's first and last record is
        missing; or if a C or E record has a value that is not a number. The message lists
        every area and day concerned, and the field for values.

    Notes
    -----
    Days with status N (no data) are expected and skipped, but they count as present when
    looking for missing days.
    """
    df = pd.DataFrame(records)
    df["area"] = df["code"].str.lower()
    df["gas_day"] = pd.to_datetime(df["gasDayStart"])

    bad = []
    for area, day, status in zip(df["area"], df["gasDayStart"], df["status"], strict=True):
        if status not in STATUSES:
            bad.append(f"{area} {day}: {status!r}")
    if bad:
        raise ValueError("AGSI+ status not C, E or N:\n" + "\n".join(bad))

    missing = []
    for area in sorted(df["area"].unique()):
        days = pd.DatetimeIndex(df.loc[df["area"] == area, "gas_day"])
        every_day = pd.date_range(days.min(), days.max(), freq="D")
        gaps = every_day.difference(days)
        if len(gaps) > 0:
            missing.append(f"{area}: " + ", ".join(gaps.strftime("%Y-%m-%d")))
    if missing:
        raise ValueError("AGSI+ gas days missing:\n" + "\n".join(missing))

    df = df[df["status"] != "N"]  # N: no data for that day
    bad = []
    for row in df.to_dict("records"):
        for field in FIELDS:
            if not _is_number(row[field]):
                bad.append(f"{row['area']} {row['gasDayStart']} {field} {row[field]!r}")
    if bad:
        raise ValueError("AGSI+ value not a number:\n" + "\n".join(bad))

    # Gas day D is published on D+1 at 19:30 Amsterdam time, and again at 23:00 with late
    # reports. We take 23:00: by then the value is surely out.
    published_at = df["gas_day"] + pd.Timedelta(days=1, hours=23)
    published_at = published_at.dt.tz_localize("Europe/Amsterdam").dt.tz_convert("UTC")
    tables = []
    for field, name in FIELDS.items():  # one table per series kind, then stacked
        table = pd.DataFrame()
        table["series"] = df["area"] + "_" + name
        table["ref_date"] = df["gas_day"]
        table["version"] = "latest"
        table["value"] = df[field].astype(float)
        table["published_at"] = published_at
        tables.append(table)
    return to_table(pd.concat(tables), SERIES)


def fetch_eia(key: str, start: date, end: date) -> list[dict[str, str]]:
    """Download the weekly EIA records of Lower 48 working gas between two dates, as sent.

    Parameters
    ----------
    key : str
        Personal EIA API key (eia.gov/opendata).
    start, end : date
        First and last week-ending Friday wanted, both included.

    Returns
    -------
    list[dict[str, str]]
        One record per week, oldest first, with the API's fields; `period` is the Friday
        the week ends, `value` is in Bcf.

    Raises
    ------
    ValueError
        If the answer has fewer weeks than the API says it holds, naming both counts.
    """
    query: dict[str, str | int] = {
        "api_key": key,
        "frequency": "weekly",
        "data[0]": "value",
        "facets[series][]": EIA_SERIES,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "length": 5000,  # the most the API sends at once, about a century of weeks
    }
    # The URL carries the key: never print or log it.
    url = f"{EIA_API}?{urlencode(query)}"
    with urlopen(url, timeout=60) as response:
        body = json.load(response)["response"]
    records: list[dict[str, str]] = body["data"]
    # A cut answer must not look like the whole history; `total` comes as text or a number.
    if len(records) != int(body["total"]):
        raise ValueError(f"EIA sent {len(records)} of {body['total']} weeks")
    return records


def load_eia(records: list[dict[str, str]]) -> pd.DataFrame:
    """Build the SERIES table of US Lower 48 working gas in storage from EIA weekly records.

    Parameters
    ----------
    records : list[dict[str, str]]
        Records as `fetch_eia` returns them.

    Returns
    -------
    pd.DataFrame
        The SERIES table with one series, `us_storage_bcf` (Bcf). `ref_date` is the Friday the
        week ends, `version` is "latest", `published_at` is in UTC.

    Raises
    ------
    ValueError
        If a week between the first and the last is missing, or if a value is not a number,
        listing every week concerned.

    Notes
    -----
    EIA publishes on Thursday at 10:30 New York time, for the week that ended the Friday
    before. If that Thursday is a US federal holiday we take the next working day at 10:30:
    in those weeks EIA sometimes publishes a day early, and a day late is safe while a day
    early would not be. Weeks in `EIA_RELEASES` take the time written there.
    """
    df = pd.DataFrame(records)
    df["week"] = pd.to_datetime(df["period"])

    weeks = pd.DatetimeIndex(df["week"])
    every_week = pd.date_range(weeks.min(), weeks.max(), freq="W-FRI")
    gaps = every_week.difference(weeks)
    if len(gaps) > 0:
        raise ValueError("EIA weeks missing: " + ", ".join(gaps.strftime("%Y-%m-%d")))

    bad = []
    for week, value in zip(df["period"], df["value"], strict=True):
        if not _is_number(value):
            bad.append(f"{week} {value!r}")
    if bad:
        raise ValueError("EIA value not a number: " + ", ".join(bad))

    first, last = weeks.min(), weeks.max() + pd.Timedelta(days=30)
    holidays = set(USFederalHolidayCalendar().holidays(first, last).date)
    published_at = []
    for week in weeks.date:
        published_at.append(_eia_published_at(week, holidays))

    table = pd.DataFrame()
    table["series"] = ["us_storage_bcf"] * len(df)
    table["ref_date"] = df["week"]
    table["version"] = "latest"
    table["value"] = df["value"].astype(float)
    table["published_at"] = published_at
    return to_table(table, SERIES)


def _eia_published_at(week: date, holidays: set[date]) -> pd.Timestamp:
    """Give the UTC time EIA published the week ending on Friday `week`."""
    if week in EIA_RELEASES:
        local = EIA_RELEASES[week]
    else:
        day = week + timedelta(days=6)  # the Thursday after
        while day.weekday() >= 5 or day in holidays:  # Saturday, Sunday or a holiday
            day += timedelta(days=1)
        local = datetime(day.year, day.month, day.day, 10, 30)
    return pd.Timestamp(local, tz="America/New_York").tz_convert("UTC")


def _is_number(value: str) -> bool:
    """Tell whether a value from the API reads as a finite number ("NaN" and "inf" do not)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)
