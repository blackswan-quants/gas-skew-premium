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
