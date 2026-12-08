"""Tests of the AGSI+ storage loader, on invented records."""

from __future__ import annotations

import pandas as pd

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
        record("eu", "2026-01-15", "586.4", "51.8"),
    ]
    table = storage.load_agsi(records)
    published = table.set_index(["series", "ref_date"])["published_at"]
    summer, winter = pd.Timestamp("2026-09-08"), pd.Timestamp("2026-01-15")
    assert published["eu_storage_twh", summer] == pd.Timestamp("2026-09-09 21:00", tz="UTC")
    assert published["eu_storage_twh", winter] == pd.Timestamp("2026-01-16 22:00", tz="UTC")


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
