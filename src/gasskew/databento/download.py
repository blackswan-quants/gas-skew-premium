"""Price and download a list of Databento files. Run only by the holder of the API key.

Price, free:
    uv run --env-file .env python -m gasskew.databento.download data/requests.json
Buy, at most 2 dollars:
    uv run --env-file .env python -m gasskew.databento.download data/requests.json --buy 2

The list is JSON: one {"file", "dataset", "symbols", "start", "end"} per file.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import databento as db

log = logging.getLogger("download")

TRIES = 3
WAIT_SECONDS = 15  # before the second try, twice that before the third


def run(client: Any, requests: list[dict[str, Any]], folder: Path, limit: float | None) -> float:  # noqa: ANN401
    """Price the requested files not on disk yet and, given a limit in dollars, buy them.

    Pricing is free. Buying downloads four files at a time. Each goes to a `.part` file that
    is renamed only when complete, so a file on disk is never bought again; a broken stream
    is tried up to three times.

    Parameters
    ----------
    client : Any
        A `databento.Historical` client, or a stand-in with `metadata.get_cost` and
        `timeseries.get_range`.
    requests : list[dict[str, Any]]
        One per file: `file` (its path in `folder`, such as `ttf/TFO_2026-03.dbn.zst`),
        `dataset`, `symbols` (raw symbols), `start` and `end`, for the `statistics` schema.
    folder : Path
        Where the files go, such as `data/raw/databento`.
    limit : float | None
        The most dollars to spend; None only prices.

    Returns
    -------
    float
        The price in dollars of the files that were not on disk.

    Raises
    ------
    ValueError
        If the price is over `limit`; nothing is bought.
    RuntimeError
        If files are still broken after three tries, naming them; the others are kept.
    """
    todo = {}
    for request in requests:
        query = {**request, "schema": "statistics", "stype_in": "raw_symbol"}
        path = folder / query.pop("file")
        if not path.exists():
            todo[path] = query
    with ThreadPoolExecutor(8) as pool:
        price = float(sum(pool.map(lambda q: client.metadata.get_cost(**q), todo.values())))
    log.info("%d files to buy, $%.4f", len(todo), price)
    if limit is None:
        return price
    if price > limit:
        raise ValueError(f"${price:.2f} is over ${limit:.2f}: nothing bought")

    with ThreadPoolExecutor(4) as pool:
        bought = list(pool.map(lambda item: _fetch(client, *item), todo.items()))
    failed = sorted(path.name for path, ok in zip(todo, bought, strict=True) if not ok)
    if failed:
        raise RuntimeError(f"still broken after {TRIES} tries: {', '.join(failed)}")
    return price


def _fetch(client: Any, path: Path, query: dict[str, Any]) -> bool:  # noqa: ANN401
    """Download one file, trying again when the stream breaks; return whether it worked."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")  # so a broken download never looks complete
    for attempt in range(1, TRIES + 1):
        part.unlink(missing_ok=True)  # Databento refuses to write over the last try
        try:
            client.timeseries.get_range(**query, path=part)
        except (db.BentoError, OSError) as error:
            # Each try may be billed again, so the person paying should see it.
            log.warning("%s: try %d of %d broke: %s", path.name, attempt, TRIES, error)
            if attempt < TRIES:
                time.sleep(WAIT_SECONDS * attempt)
            continue
        part.replace(path)
        return True
    return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("requests", type=Path)
    parser.add_argument("--buy", type=float, metavar="DOLLARS")
    args = parser.parse_args()
    databento = db.Historical(os.environ["DATABENTO_API_KEY"].strip())
    run(databento, json.loads(args.requests.read_text()), Path("data/raw/databento"), args.buy)
