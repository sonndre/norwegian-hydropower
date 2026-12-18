"""One offline page with all forecast curves and actual matched-period outcomes."""

import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path


def build(output, records):
    curves = defaultdict(list)
    for r in records["curves.csv"]:
        curves[r["day"]].append(r)
    days = []
    for r in records["daily.csv"]:
        if r["policy"] != "scenario" or r["day"] not in curves:
            continue
        c = curves.pop(r["day"])
        if [x["stock_mwh"] for x in c] != list(range(33)):
            raise ValueError("expected all stock levels")
        days.append(
            {
                "date": r["day"],
                "open": r["opening_mwh"],
                "today": [x["today_ticks"] for x in c],
                "mean": [x["mean_ticks"] for x in c],
                "future": [x["expected_x196"] for x in c],
            }
        )
    if len(days) != 111 or curves:
        raise ValueError("incomplete two-day planning dates")
    periods = [
        r for r in records["periods.csv"] if r["left"] == "scenario" and r["right"] == "mean"
    ]
    files = ("daily.csv", "curves.csv", "periods.csv", "totals.csv")
    evidence = {
        "days": days,
        "periods": periods,
        "totals": {r["policy"]: r["cash_ticks"] for r in records["totals.csv"]},
        "hashes": {k: sha256((output / k).read_bytes()).hexdigest() for k in files},
    }
    source = Path(__file__).parent
    template = (source / "view.html").read_text(encoding="utf-8")
    for filename in ("view.css", "view.js", "math.js"):
        template = template.replace(
            "@" + filename + "@", (source / filename).read_text(encoding="utf-8").strip()
        )
    encoded = json.dumps(evidence, separators=(",", ":")).replace("<", r"\u003c")
    (output / "index.html").write_text(
        template.replace("@data@", encoded), encoding="utf-8", newline="\n"
    )
