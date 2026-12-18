"""Transfer the frozen NO5 decision algorithm to prior NO3 prices only."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from hydropower.hydrology.source import checked
from hydropower.prices import source
from hydropower.ridge.issue import DAYS, HISTORY, RULE, STUDIES, opening, parse

DESIGN = "78dbb1048639be8d815e20d37010763062bd4754fd3c26a23cbed8d4bc68402d"
WARM = "6e80a157ce4b29b0c0759808aea596489a9a0b5a43ada52f74de1a10ef492b62"


def local_profiles(folder, dates, digest):
    manifest = json.loads(checked(folder / "manifest.json", digest))
    if sorted(manifest) != list(map(str, dates)):
        raise ValueError("wrong NO3 calendar")
    data, corrections, stamps = [], [], []
    for day in dates:
        entry = manifest[str(day)]
        if entry["url"] != source(day).replace("_NO5.json", "_NO3.json"):
            raise ValueError("expected only NO3 market observations")
        raw = checked(folder / f"{day}_NO3.json", entry["sha256"])
        profile, changed = parse(day, raw)
        if changed:
            corrections.append(str(day))
        stamps.append(datetime.fromisoformat(entry["retrieved_at_utc"]))
        data.append(profile)
    return tuple(data), corrections, stamps


def first(rules_path, data):
    design = json.loads(checked(rules_path, DESIGN))
    if (
        design["area"] != "NO3"
        or design["reference_protocol_sha256"] != RULE
        or design["history"] != [str(HISTORY[0]), str(HISTORY[-1])]
        or design["test"] != [str(DAYS[0]), str(DAYS[-1])]
    ):
        raise ValueError("transfer changed the evaluation contract")
    checked(STUDIES / "no5-ridge-v1.json", RULE)
    original = json.loads(
        checked(STUDIES / "no5-ridge-presaved.json", design["reference_receipt_sha256"])
    )
    warm, corrected, stamps = local_profiles(data / "history", HISTORY, WARM)
    record = opening(warm)
    if (
        corrected
        or record["model_sha256"] != original["model_sha256"]
        or record.pop("design_sha256") != RULE
    ):
        raise ValueError("unexpected warm-up correction or different model source")
    record.update(
        area="NO3",
        design_sha256=DESIGN,
        reference_protocol_sha256=RULE,
        history_sha256=WARM,
        adapter_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    return warm, record, max(stamps)


def save(folder, data):
    if (data / "day-ahead").exists():
        raise FileExistsError("delivery price folder exists")
    _, record, latest = first(folder / "no3-transfer-v1.json", data)
    now = datetime.now(UTC)
    if now <= latest:
        raise ValueError("cannot save before the last warm-up record")
    record["saved_utc"] = now.isoformat(timespec="seconds")
    path = folder / "no3-transfer-presaved.json"
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, indent=2) + "\n")
    return sha256(path.read_bytes()).hexdigest()
