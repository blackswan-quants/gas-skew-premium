"""Tests of the AGSI+ storage loader, on invented records."""

from __future__ import annotations

import io
import json
from datetime import date
from urllib.request import Request

import pandas as pd
import pytest

from gasskew import storage


def record(code: str, day: str, storage_twh: str, full: str, status: str = "C") -> dict[str, str]:
    """One API record with only the fields we read."""
    return {
        "code": code,
        "gasDayStart": day,
        "gasInStorage": storage_twh,
        "full": full,
        "status": status,
    }


def test_published_next_day_at_2300_amsterdam() -> None:
    """Catches a fixed UTC offset, or a value dated on its own gas day (look-ahead)."""
    records = [
        record("eu", "2026-09-08", "760.5", "67.3"),
        record("de", "2026-01-15", "136.1", "55.0"),
    ]
    table = storage.load_agsi(records)
    published = table.set_index(["series", "ref_date"])["published_at"]
    summer, winter = pd.Timestamp("2026-09-08"), pd.Timestamp("2026-01-15")
    assert published["eu_storage_twh", summer] == pd.Timestamp("2026-09-09 21:00", tz="UTC")
    assert published["de_storage_twh", winter] == pd.Timestamp("2026-01-16 22:00", tz="UTC")


def test_series_of_each_area_without_empty_days() -> None:
    """Catches a status N day kept, or a country code left upper case in the series name."""
    records = [
        record("eu", "2026-09-08", "760.5", "67.3"),
        record("DE", "2026-09-08", "136.1", "55.0"),
        record("DE", "2026-09-09", "-", "-", status="N"),
    ]
    table = storage.load_agsi(records)
    values = table.set_index("series")["value"].to_dict()
    assert values == {
        "de_full_pct": 55.0,
        "de_storage_twh": 136.1,
        "eu_full_pct": 67.3,
        "eu_storage_twh": 760.5,
    }


def test_empty_page_raises_naming_area_and_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """Catches an empty page accepted, which would give a shorter history that looks complete."""
    pages = [
        {"data": [record("NL", "2026-09-08", "130.2", "88.1")], "last_page": 2},
        {"data": [], "last_page": 2},
    ]

    def fake_urlopen(request: Request, timeout: int) -> io.BytesIO:
        return io.BytesIO(json.dumps(pages.pop(0)).encode())

    monkeypatch.setattr(storage, "urlopen", fake_urlopen)
    with pytest.raises(ValueError, match="page 2 of nl"):
        storage.fetch_agsi("key", "nl", date(2026, 1, 1), date(2026, 9, 30))


def test_missing_days_raise_listing_every_date() -> None:
    """Catches a gap between the first and last day passed on in silence; N days count as there."""
    records = [
        record("DE", "2026-09-01", "130.0", "52.0"),
        record("DE", "2026-09-03", "-", "-", status="N"),
        record("DE", "2026-09-06", "131.0", "53.0"),
        record("eu", "2026-09-01", "760.5", "67.3"),
        record("eu", "2026-09-02", "761.0", "67.4"),
    ]
    with pytest.raises(ValueError, match=r"de: 2026-09-02, 2026-09-04, 2026-09-05$"):
        storage.load_agsi(records)


def test_unknown_status_raises() -> None:
    """Catches a status other than C, E or N loaded as if it were a normal value."""
    records = [
        record("eu", "2026-09-08", "760.5", "67.3"),
        record("eu", "2026-09-09", "761.0", "67.4", status="X"),
    ]
    with pytest.raises(ValueError, match="eu 2026-09-09: 'X'"):
        storage.load_agsi(records)


def test_non_numeric_value_raises_naming_area_day_and_field() -> None:
    """Catches a C or E record without a number, every one listed and not only the first."""
    records = [
        record("eu", "2026-09-08", "-", "67.3"),
        record("eu", "2026-09-09", "761.0", "", status="E"),
    ]
    with pytest.raises(ValueError, match="eu 2026-09-08 gasInStorage '-'\neu 2026-09-09 full ''"):
        storage.load_agsi(records)


def test_nan_and_infinite_values_raise() -> None:
    """Catches "NaN" or "inf" taken as numbers: float() reads them, but they are no measure."""
    records = [
        record("eu", "2026-09-08", "NaN", "67.3"),
        record("eu", "2026-09-09", "761.0", "inf"),
    ]
    with pytest.raises(
        ValueError, match="eu 2026-09-08 gasInStorage 'NaN'\neu 2026-09-09 full 'inf'"
    ):
        storage.load_agsi(records)


def week(period: str, value: str = "3000") -> dict[str, str]:
    """One EIA API record with only the fields we read."""
    return {"period": period, "value": value}


def eia_published_at(*periods: str) -> pd.Series:
    """Publication times in UTC of invented weeks, by week-ending Friday."""
    table = storage.load_eia([week(p) for p in periods])
    return table.set_index("ref_date")["published_at"]


def test_eia_thursday_1030_new_york_in_winter_and_summer() -> None:
    """Catches a fixed UTC offset, or a week dated on its own Friday (look-ahead)."""
    winter = eia_published_at("2026-01-09")
    summer = eia_published_at("2026-07-10")
    assert winter[pd.Timestamp("2026-01-09")] == pd.Timestamp("2026-01-15 15:30", tz="UTC")
    assert summer[pd.Timestamp("2026-07-10")] == pd.Timestamp("2026-07-16 14:30", tz="UTC")


def test_eia_thanksgiving_week_goes_to_friday() -> None:
    """Catches a holiday Thursday kept, which would date the value before EIA published it."""
    published = eia_published_at("2026-11-20")
    assert published[pd.Timestamp("2026-11-20")] == pd.Timestamp("2026-11-27 15:30", tz="UTC")


def test_eia_november_2015_exception() -> None:
    """Catches the 16 Nov 2015 15:00 release replaced by the Thursday rule (three days early)."""
    published = eia_published_at("2015-10-30", "2015-11-06", "2015-11-13")
    assert published[pd.Timestamp("2015-11-06")] == pd.Timestamp("2015-11-16 20:00", tz="UTC")
    assert published[pd.Timestamp("2015-11-13")] == pd.Timestamp("2015-11-19 15:30", tz="UTC")


def test_eia_missing_week_raises_naming_it() -> None:
    """Catches a missing week passed on in silence."""
    with pytest.raises(ValueError, match=r"EIA weeks missing: 2026-01-16, 2026-01-23$"):
        storage.load_eia([week("2026-01-09"), week("2026-01-30")])


def test_eia_value_not_a_number_raises_naming_the_week() -> None:
    """Catches an empty or text value, every one listed and not only the first."""
    records = [week("2026-01-09", ""), week("2026-01-16"), week("2026-01-23", "NA")]
    with pytest.raises(ValueError, match=r"2026-01-09 '', 2026-01-23 'NA'$"):
        storage.load_eia(records)


def test_eia_short_answer_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Catches an answer cut short taken as the whole history."""
    answer = {"response": {"total": "3", "data": [week("2026-01-09"), week("2026-01-16")]}}

    def fake_urlopen(url: str, timeout: int) -> io.BytesIO:
        return io.BytesIO(json.dumps(answer).encode())

    monkeypatch.setattr(storage, "urlopen", fake_urlopen)
    with pytest.raises(ValueError, match="EIA sent 2 of 3 weeks"):
        storage.fetch_eia("key", date(2026, 1, 1), date(2026, 1, 31))
