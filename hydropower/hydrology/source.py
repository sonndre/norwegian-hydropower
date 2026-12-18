"""Read the pinned July 2026 vintage without contacting NVE."""

import json
import re
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

DESIGN_SHA = "2e242748e93996f83f285ed0fcebd2c507cb8b2485e0b3db6de0b4069afbf8f7"
DAY = timedelta(days=1)
FIRST = date(1958, 1, 1)
LAST = date(2025, 12, 31)
HEADER = (
    '"62.5.0.1050.51  bulken  Fra:01.01.1958 12:00:00 Til:31.12.2025 12:00:00'
    '  HYDAG_POINT  Uke  Enhet:m³/s"'
)


def checked(file, digest):
    raw = Path(file).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"unexpected SHA-256 for {file}")
    return raw


def design(path):
    return json.loads(checked(path, DESIGN_SHA))


def parse(text: str) -> dict[date, int]:
    """Integer thousandths of m³/s. Treat each noon stamp strictly as a date label."""
    lines = text.splitlines()
    if not lines or lines[0] != HEADER:
        raise ValueError("unexpected station, period or units")
    if len(lines) != (LAST - FIRST).days + 2:
        raise ValueError("incomplete discharge archive")
    result = {}
    for i, row in enumerate(lines[1:]):
        day = FIRST + i * DAY
        stamp, sep, value = row.partition(";")
        if stamp != f"{day} 12:00" or not sep:
            raise ValueError(f"missing or shifted discharge label at {day}")
        # Check precision before converting. Never coerce missing values to zero.
        if not re.fullmatch(r" *[0-9]+\.[0-9]{3}", value):
            raise ValueError(f"invalid discharge at {day}")
        result[day] = int(value.replace(".", ""))
    return result


def provenance(workbook: bytes, rules: dict) -> list[dict]:
    """The pinned XLSX is a source table. Only its first six cells per row are needed."""
    with ZipFile(BytesIO(workbook)) as archive:
        strings = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
        labels = ["".join(s.itertext()) for s in strings]
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    rows = []
    origin = date(1899, 12, 30)
    for row in sheet.findall(".//{*}row"):
        cells = {}
        for c in row.findall("{*}c"):
            value = c.findtext("{*}v")
            if value is not None:
                cells[c.attrib["r"][0]] = labels[int(value)] if c.get("t") == "s" else value
        if cells.get("A") == rules["series"]:
            rows.append(
                {
                    "name": cells["B"],
                    "source": cells["C"],
                    "label": cells["D"],
                    "first": str(origin + int(cells["E"]) * DAY),
                    "last": str(origin + int(cells["F"]) * DAY),
                }
            )
    actual = [s for s in rows if s["first"] <= str(LAST) and s["last"] >= str(FIRST)]
    if actual != [
        {
            "name": "Bulken",
            "source": rules["expected_measurement"],
            "label": "Vannføring",
            "first": str(FIRST),
            "last": str(LAST),
        }
    ]:
        raise ValueError("unverified or modeled dates in the Bulken series")
    return rows


def load(location: Path, rules: dict):
    raw = checked(location / "bulken.txt", rules["member_sha256"])
    book = checked(location / "periods.xlsx", rules["metadata_sha256"])
    return parse(raw.decode("latin-1")), provenance(book, rules)


def extract(source: Path, location: Path, rules: dict):
    """Optional reconstruction from the two original downloads, without unpacking the ZIP."""
    file = source / rules["archive"].split("/")[-1]
    book = source / rules["metadata"].split("/")[-1]
    with ZipFile(BytesIO(checked(file, rules["archive_sha256"]))) as archive:
        raw = archive.read(rules["member"])
    metadata = checked(book, rules["metadata_sha256"])
    if sha256(raw).hexdigest() != rules["member_sha256"]:
        raise ValueError("unexpected archive member")
    parse(raw.decode("latin-1"))
    provenance(metadata, rules)
    location.mkdir(parents=True)
    (location / "bulken.txt").write_bytes(raw)
    (location / "periods.xlsx").write_bytes(metadata)
