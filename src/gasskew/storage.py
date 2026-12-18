"""Gas storage of the EU, the Netherlands and Germany from GIE AGSI+.

Only the latest values exist: AGSI+ keeps no copy of what it first published.
Data credited to GIE AGSI+ (agsi.gie.eu).
"""

from __future__ import annotations

import json
import math
from datetime import date
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from gasskew.tables import SERIES, to_table

API = "https://agsi.gie.eu/api"
FIELDS = {"gasInStorage": "storage_twh", "full": "full_pct"}  # API field -> end of series name
STATUSES = ("C", "E", "N")  # confirmed, estimated, no data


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


def _is_number(value: str) -> bool:
    """Tell whether a value from the API reads as a finite number ("NaN" and "inf" do not)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)
