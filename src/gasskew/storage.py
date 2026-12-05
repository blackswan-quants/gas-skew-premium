"""Gas storage of the EU, the Netherlands and Germany from GIE AGSI+.

Only the latest values exist: AGSI+ keeps no copy of what it first published.
Data credited to GIE AGSI+ (agsi.gie.eu).
"""

from __future__ import annotations

import json
from datetime import date
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from gasskew.tables import SERIES, to_table

API = "https://agsi.gie.eu/api"
FIELDS = {"gasInStorage": "storage_twh", "full": "full_pct"}  # API field -> end of series name


def fetch_agsi(key: str, area: str, start: date, end: date) -> list[dict[str, str]]:
    """Raw daily records of one area from the API.

    `area` is "eu" for the EU total or a country code ("nl", "de"); `start` and `end` are the first
    and last gas day, both included.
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
        assert body["data"], f"empty page {page} of {area}"
        records += body["data"]
        last_page = body["last_page"]
        page += 1
    return records


def load_agsi(records: list[dict[str, str]]) -> pd.DataFrame:
    """SERIES table from those records.

    Two series per area: gas in storage in TWh (`<area>_storage_twh`) and percent of capacity
    (`<area>_full_pct`). `ref_date` is the gas day.
    """
    df = pd.DataFrame(records)
    df = df[df["status"] != "N"]  # N: no data for that day
    gas_day = pd.to_datetime(df["gasDayStart"])
    # Gas day D is published on D+1 at 19:30 Amsterdam time, and again at 23:00 with late
    # reports. We take 23:00: by then the value is surely out.
    published_at = gas_day + pd.Timedelta(days=1, hours=23)
    published_at = published_at.dt.tz_localize("Europe/Amsterdam").dt.tz_convert("UTC")
    tables = []
    for field, name in FIELDS.items():  # one table per series kind, then stacked
        table = pd.DataFrame()
        table["series"] = df["code"].str.lower() + "_" + name
        table["ref_date"] = gas_day
        table["version"] = "latest"
        table["value"] = df[field].astype(float)
        table["published_at"] = published_at
        tables.append(table)
    return to_table(pd.concat(tables), SERIES)
