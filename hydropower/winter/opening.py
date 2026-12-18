"""Issue the opening plans using the original model and only 49 prior days."""

import json
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path

from hydropower.forecast import DAY
from hydropower.hydrology.source import checked
from hydropower.protocol import ROOT
from hydropower.transfer.opening import local_profiles
from hydropower.water import receipt as summer
from hydropower.water.model import END, HISTORY, POLICIES, plan

RULE = "6bd9affb2f3501d94b26e235debfa7057dc97865ff2a4c60644a29aa4d78a0b1"
WARM = "b6c4f75eae6e55140f73f054987553bd24fb92432b4874446ec6e3df7152ecbb"
STUDIES = ROOT / "studies"
DATA = ROOT / "data/no3-winter"
RECEIPT = STUDIES / "no3-winter-presaved.json"
FIRST = date(2024, 12, 16)
DAYS = tuple(FIRST + i * DAY for i in range(98))
PRIOR = tuple(FIRST - i * DAY for i in range(HISTORY, 0, -1))


def rules():
    return json.loads(checked(STUDIES / "no3-winter-v1.json", RULE))


def prepare():
    rule = rules()
    if (
        rule["area"] != "NO3"
        or rule["test"] != [str(DAYS[0]), str(DAYS[-1])]
        or rule["history"] != [str(PRIOR[0]), str(PRIOR[-1])]
    ):
        raise ValueError("winter calendar changed")
    checked(STUDIES / "no3-water-v1.json", rule["original_design_sha256"])
    original = json.loads(checked(summer.RECEIPT, rule["original_receipt_sha256"]))
    sources = original["source_sha256"]
    if sources["water/model.py"] != rule["model_sha256"]:
        raise ValueError("unexpected water model")
    for file, digest in sources.items():
        checked(ROOT / "hydropower" / file, digest)
    warm, corrections, stamps = local_profiles(DATA / "history", PRIOR, WARM)
    if corrections or any(len(p.ticks) != 24 for p in warm):
        raise ValueError("expected ordinary days in history")
    f, curves, choices = plan(FIRST, warm, dict.fromkeys(POLICIES, END), final=False)
    record = {
        "design_sha256": RULE,
        "history_sha256": WARM,
        "source_sha256": sources,
        "adapter_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "replay_sha256": sha256((ROOT / "hydropower/water/evaluate.py").read_bytes()).hexdigest(),
        "day": str(FIRST),
        "latest_price": str(warm[-1].day),
        "weight": str(f.weight),
        "forecast_ticks": list(f.today.ticks),
        "tail_ticks": list(f.tomorrow.ticks),
        "quotes_x14": [list(q) for q in f.quotes],
        "today_ticks": list(choices["scenario"].curve),
        "mean_ticks": list(curves.mean),
        "expected_x196": list(curves.expected),
        "optima_mwh": {p: list(d.optima) for p, d in choices.items()},
        "mw": {p: list(d.mw) for p, d in choices.items()},
    }
    return warm, record, max(stamps)


def save():
    if (DATA / "day-ahead").exists() or RECEIPT.exists():
        raise FileExistsError("winter issue or test data already exist")
    _, record, latest = prepare()
    now = datetime.now(UTC).replace(microsecond=0)
    if now <= latest:
        raise ValueError("history must precede the opening schedules")
    record["saved_utc"] = now.isoformat()
    with RECEIPT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, indent=2) + "\n")
    return sha256(RECEIPT.read_bytes()).hexdigest()
