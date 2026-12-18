"""Compile the checked reports into a single file that works without a server."""

import csv
import io
import json
from hashlib import sha256
from pathlib import Path

ASSETS = Path(__file__).parent
EXAMPLE = "results/dependence/example.html"
# Verify the archived inputs before embedding data or executable HTML.
INPUTS = {
    EXAMPLE: "809b5eaab5be24c0cc7f4969838f1de1e6fcb89c7c5ad4395ef4499775c31ccc",
    "results/dependence/daily.csv": "6cb7b2066c6b95619c632f08fa6c1f01000bea10142c16d766e22075d523669f",
    "results/dependence/shuffled.csv": "433f7c968dae07a59d7ab10f2e477311750f650cf009b0faa22b7b1b430e8a97",
    "results/dependence/matched.csv": "a8d179afeabfb197adc71f59ce2a633f982c0e17ac29f7d4f8e936b7f4eaa0f7",
    "results/dependence/periods.csv": "99d89568c654cc8f7d2bace23b19b050128579a9642c1dc84187e9bc837f12c3",
    "results/dependence/metrics.json": "23b353501065a6d7615885eb4996c7f20d701c3bd999f45175fc4400a1e87946",
    "results/water/periods.csv": "91397d6cca63c051a22137ed9a158109afc2730e9108add1703e3dfbfc109255",
    "results/water/daily.csv": "c46758951d4ade009a1564728c9ab600650abac3855f384682add82329cce1f3",
    "results/winter/daily.csv": "1df78fb9c59694e9d552248cf16521a885acbea136b391503f3477e4fdc0f59c",
    "results/winter/periods.csv": "ae2c4784f867f99489e5f4e81e29a96330a6d43e4bab0b49623cf55a0434860c",
    "results/winter/diagnostics.json": "1b342eb32404da182cb25be4282fda790f0d0d3b81cf20948688763ffe9a5367",
}


def checked(root: Path, name: str) -> str:
    raw = (root / name).read_bytes()
    if sha256(raw).hexdigest() != INPUTS[name]:
        raise ValueError(f"Changed showcase input: {name}")
    return raw.decode("utf-8")


def _dependence_metrics(root: Path) -> dict:
    raw = json.loads(checked(root, "results/dependence/metrics.json"))
    return {
        "days": raw["updates"] + 1,
        "hours": raw["updates"] * 24,
        "mwh": raw["energy_each_mwh"],
        "changed": raw["different_targets"],
        **{key: raw[key] for key in ("supported", "opposed", "crps_x2744")},
        **{f"{p}_ticks": value for p, value in raw["gross_ticks"].items()},
        # The variogram sums exceed the exact integer range of a JS Number.
        **{key: str(raw[key]) for key in ("scenario_vs", "shuffled_vs")},
    }


def _ledger(root: Path, folder: str, name: str) -> list[dict]:
    csv_text = checked(root, f"results/{folder}/{name}.csv")
    return list(csv.DictReader(io.StringIO(csv_text)))


def _evidence(root: Path) -> dict:
    metrics = json.loads(checked(root, "results/winter/diagnostics.json"))
    data = {}
    for window, folder in (("summer", "water"), ("winter", "winter"), ("dependence", "dependence")):
        daily = _ledger(root, folder, "daily")
        periods = _ledger(root, folder, "periods")
        if window == "dependence":
            daily.extend(_ledger(root, folder, "shuffled"))
            periods.extend(_ledger(root, folder, "matched"))
            metrics[window] = _dependence_metrics(root)
        data[window] = {
            "daily": [
                {
                    "day": row["day"],
                    "policy": row["policy"],
                    **{k: int(row[k]) for k in ("opening_mwh", "closing_mwh", "mwh", "cash_ticks")},
                }
                for row in daily
            ],
            "periods": [
                {**row, **{k: int(row[k]) for k in ("days", "mwh_each", "difference_ticks")}}
                for row in periods
            ],
            "metrics": metrics[window],
        }
    return data


def _script_data(payload: dict | str) -> str:
    return json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")


def render(root: Path, output: Path) -> None:
    assets = {
        p: (ASSETS / p).read_text(encoding="utf-8")
        for p in ("view.css", "math.js", "tabs.js", "view.js")
    }
    assets["evidence"] = _script_data(_evidence(root))
    assets["example"] = _script_data(checked(root, EXAMPLE))
    html = (ASSETS / "view.html").read_text(encoding="utf-8")
    for name, value in assets.items():
        marker = f"<!--{name}-->"
        if html.count(marker) != 1:
            raise ValueError(f"Missing or duplicate placeholder: {marker}")
        html = html.replace(marker, value)
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_bytes(html.encode("utf-8"))
