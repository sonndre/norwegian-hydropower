"""Verify SMARD NO2 quarter-hours offline or download a new snapshot to a new folder."""

import argparse
import json
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

from .protocol import ALL_DAYS, ROOT, check_protocol

DATA_DIR = ROOT / "data" / "no2-smard"
OSLO = ZoneInfo("Europe/Oslo")
DAY = timedelta(days=1)
WEEK = 7 * DAY
STEP_MS = 900_000
MONDAYS = tuple(dict.fromkeys(day - day.weekday() * DAY for day in ALL_DAYS))
CREDIT = {
    "source": "Bundesnetzagentur | SMARD.de",
    "terms": "https://www.smard.de/en/datennutzung",
    "license": "https://creativecommons.org/licenses/by/4.0/",
    "series": "4997 (Norwegen 2 / NO2), day-ahead, EUR/MWh",
    "processing": "Original weekly JSON. Select Oslo delivery days and scale to 0.0001 EUR/MWh.",
}


def _midnight_ms(day: date) -> int:
    return int(datetime.combine(day, time.min, OSLO).timestamp()) * 1000


def _url(monday: date) -> str:
    # DE selects SMARD's chart context. Filter 4997 identifies the NO2 bidding zone.
    base = "https://www.smard.de/app/chart_data/4997/DE"
    return f"{base}/4997_DE_quarterhour_{_midnight_ms(monday)}.json"


def _week(
    monday: date, raw: bytes, *, selected: tuple[date, date] = (ALL_DAYS[0], ALL_DAYS[-1])
) -> dict[date, tuple[int, ...]]:
    """Check the UTC grid across a local calendar week, including both DST transitions."""
    body = json.loads(raw, parse_float=Decimal)
    rows = body.get("series") if isinstance(body, dict) else None
    first = _midnight_ms(monday)
    stop = _midnight_ms(monday + WEEK)
    if not isinstance(rows, list) or len(rows) != (stop - first) // STEP_MS:
        raise ValueError(f"{monday} incomplete SMARD week")

    days = {}
    index = 0
    for offset in range(7):
        day = monday + offset * DAY
        included = selected[0] <= day <= selected[1]
        values = []
        for expected in range(_midnight_ms(day), _midnight_ms(day + DAY), STEP_MS):
            row = rows[index]
            index += 1
            if (
                not isinstance(row, list)
                or len(row) != 2
                or type(row[0]) is not int
                or row[0] != expected
            ):
                raise ValueError(f"{day} expected SMARD interval start {expected} ms UTC")
            # Border weeks include two pre-transition days and one day after the study.
            if not included:
                continue
            price = row[1]
            if type(price) not in (int, Decimal):
                raise ValueError(f"{day} missing or invalid SMARD price at {expected}")
            ticks = price * 10_000
            if ticks != int(ticks):
                raise ValueError(f"{day} price exceeds 0.0001 EUR/MWh precision at {expected}")
            values.append(int(ticks))
        if included:
            days[day] = tuple(values)
    return days


def load_no2(folder: Path = DATA_DIR) -> dict[date, tuple[int, ...]]:
    """Return chronological quarter-hour prices as integer ticks of 0.0001 EUR/MWh."""
    check_protocol()
    manifest = json.loads((folder / "manifest.json").read_bytes())
    files = manifest.get("weeks", {})
    if manifest.get("credit") != CREDIT or sorted(files) != list(map(str, MONDAYS)):
        raise ValueError("incorrect SMARD source or week coverage")
    days = {}
    for monday in MONDAYS:
        record = files[str(monday)]
        raw = (folder / f"{monday}_NO2.json").read_bytes()
        if record["url"] != _url(monday) or record["sha256"] != sha256(raw).hexdigest():
            raise ValueError(f"{monday} SMARD URL or SHA-256 mismatch")
        if datetime.fromisoformat(record["retrieved_at_utc"]).utcoffset() != timedelta(0):
            raise ValueError(f"{monday} retrieval time must be UTC")
        days.update(_week(monday, raw))
    if tuple(days) != ALL_DAYS:
        raise ValueError("incomplete SMARD date coverage")
    return days


def fetch(folder: Path) -> None:
    """Fetch one source file at a time. Never overwrite an existing snapshot."""
    check_protocol()
    folder.mkdir(parents=True)
    files = {}
    curl = "curl.exe" if sys.platform == "win32" else "curl"
    for monday in MONDAYS:
        url = _url(monday)
        raw = subprocess.check_output(
            [curl, "--fail", "--silent", "--show-error", "--max-time", "30", "--retry", "2", url]
        )
        retrieved = datetime.now(UTC).isoformat(timespec="seconds")
        _week(monday, raw)
        (folder / f"{monday}_NO2.json").write_bytes(raw)
        files[str(monday)] = {
            "url": url,
            "retrieved_at_utc": retrieved,
            "sha256": sha256(raw).hexdigest(),
        }
        print(monday, "verified", flush=True)
    manifest = {"credit": CREDIT, "weeks": files}
    (folder / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
    load_no2(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    fetch(parser.parse_args().folder)
