"""Tests of the downloader, with a fake Databento: no key, no network, no money."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import databento as db
import pytest

from gasskew.databento import download
from gasskew.databento.download import run

REQUESTS = [
    {"file": "ttf/a.dbn.zst", "symbols": ["A"]},
    {"file": "henry_hub/b.dbn.zst", "symbols": ["B"]},
]


def writes(path: Path, **_: object) -> None:
    """Write a file like Databento, which refuses to write over one that exists."""
    if path.exists():
        raise FileExistsError(path)
    path.write_bytes(b"data")


@pytest.fixture
def databento(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Every file costs $1 and downloads fine; tries again without waiting."""
    monkeypatch.setattr(download, "WAIT_SECONDS", 0)
    client = Mock()
    client.metadata.get_cost.return_value = 1.0
    client.timeseries.get_range.side_effect = writes
    return client


def test_spends_nothing_without_a_sufficient_limit(databento: Mock, tmp_path: Path) -> None:
    """Catches buying when only the price was asked for, or over the limit."""
    assert run(databento, REQUESTS, tmp_path, None) == 2.0
    with pytest.raises(ValueError, match="over"):
        run(databento, REQUESTS, tmp_path, 1.99)
    databento.timeseries.get_range.assert_not_called()


def test_never_buys_the_same_file_twice(databento: Mock, tmp_path: Path) -> None:
    """Catches paying again for what is on disk."""
    assert run(databento, REQUESTS, tmp_path, 2.0) == 2.0
    assert run(databento, REQUESTS, tmp_path, 2.0) == 0.0
    assert databento.timeseries.get_range.call_count == 2


def test_a_broken_stream_is_tried_again(databento: Mock, tmp_path: Path) -> None:
    """Catches one broken stream ending the run, or its half-written file blocking the next try."""
    tries: list[Path] = []

    def breaks_once(path: Path, **query: object) -> None:
        if query["symbols"] == ["A"] and not tries:
            tries.append(path)
            path.write_bytes(b"half")
            raise db.BentoError("Response ended prematurely")
        writes(path)

    databento.timeseries.get_range.side_effect = breaks_once
    run(databento, REQUESTS, tmp_path, 2.0)
    assert (tmp_path / "ttf" / "a.dbn.zst").read_bytes() == b"data"


def test_files_that_keep_failing_are_named(databento: Mock, tmp_path: Path) -> None:
    """Catches a half-written file kept as complete, or a file left out without saying which."""

    def a_always_breaks(path: Path, **query: object) -> None:
        if query["symbols"] == ["A"]:
            path.write_bytes(b"half")
            raise db.BentoError("Response ended prematurely")
        writes(path)

    databento.timeseries.get_range.side_effect = a_always_breaks
    with pytest.raises(RuntimeError, match=r"a\.dbn\.zst"):
        run(databento, REQUESTS, tmp_path, 2.0)
    assert sorted(p.name for p in tmp_path.rglob("*.zst")) == ["b.dbn.zst"]
