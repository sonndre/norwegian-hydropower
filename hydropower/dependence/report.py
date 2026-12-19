"""Compile the paired forecast comparison and standalone synthetic example."""

import json
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from hydropower.forecast import TICKS
from hydropower.formatting import nok
from hydropower.walk_ledger import write_csv
from hydropower.water.model import SCALE
from hydropower.winter.diagnostics import SCORE_SCALE

from .evaluate import OPENING, PRICES, evaluate
from .figure import draw
from .model import PAIRS
from .opening import DAYS, RULE, WARM

ASSETS = Path(__file__).parent


def example():
    html = (ASSETS / "example.html").read_text(encoding="utf-8")
    for name in ("pairing.js", "view.js"):
        marker = f"<!--{name}-->"
        if html.count(marker) != 1:
            raise ValueError("expected a single script placeholder")
        html = html.replace(marker, (ASSETS / name).read_text(encoding="utf-8"))
    return html.encode("utf-8")


def aggregate(records):
    mixed = records["shuffled.csv"]
    original = records["daily.csv"]
    updates = records["scores.csv"]
    matched = records["matched.csv"]
    if [r["day"] for r in updates] != [str(d) for d in DAYS[:-1]]:
        raise ValueError("incomplete forecast comparison")
    if any(r["last_optimal_mwh"] != r["closing_mwh"] for r in original + mixed):
        raise ValueError("review stock ties before combining ranges across days")
    totals = {r["policy"]: r for r in records["totals.csv"]}
    totals["shuffled"] = {
        key: sum(r[key] for r in mixed) for key in ("cash_ticks", "low_ticks", "high_ticks", "mwh")
    }
    energy = 96 * len(DAYS)
    if any(
        r["mwh"] != energy
        or not r["low_ticks"]
        <= r["cash_ticks"]
        <= r["high_ticks"]
        <= totals["perfect"]["cash_ticks"]
        for r in totals.values()
    ):
        raise ArithmeticError("invalid water budget or hindsight bound")
    a, b = totals["scenario"], totals["shuffled"]
    net = a["cash_ticks"] - b["cash_ticks"]
    if (
        sum(r["difference_ticks"] for r in matched) != net
        or sum(r["days"] for r in matched) != len(DAYS)
        or sum(r["mwh_each"] for r in matched) != energy
    ):
        raise ArithmeticError("unreconciled periods")
    changed = [r for r in updates if r["scenario_target_mwh"] != r["shuffled_target_mwh"]]
    return {
        "gross_ticks": {p: r["cash_ticks"] for p, r in totals.items()},
        "energy_each_mwh": energy,
        "difference_ticks": net,
        "low_ticks": a["low_ticks"] - b["high_ticks"],
        "high_ticks": a["high_ticks"] - b["low_ticks"],
        "periods": len(matched),
        "wins": sum(r["difference_ticks"] > 0 for r in matched),
        "losses": sum(r["difference_ticks"] < 0 for r in matched),
        "updates": len(updates),
        "different_targets": len(changed),
        "supported": sum(r["updated_delta_ticks"] > 0 for r in changed),
        "opposed": sum(r["updated_delta_ticks"] < 0 for r in changed),
        **{k: sum(r[k] for r in updates) for k in ("crps_x2744", "scenario_vs", "shuffled_vs")},
    }


def summary(records, s):
    cash = s["gross_ticks"]
    n = s["updates"]
    scale = Decimal(n * len(PAIRS) * (SCALE * TICKS) ** 2)
    vs = s["scenario_vs"] / scale
    shuffled = s["shuffled_vs"] / scale
    crps = s["crps_x2744"] / Decimal(n * 24 * TICKS * SCORE_SCALE)
    gap = s["difference_ticks"]
    rate = Decimal(gap) / (TICKS * s["energy_each_mwh"])
    tied = s["periods"] - s["wins"] - s["losses"]
    unchanged = s["different_targets"] - s["supported"] - s["opposed"]
    widest = max(
        records["scores.csv"],
        key=lambda r: abs(r["scenario_target_mwh"] - r["shuffled_target_mwh"]),
    )
    periods = records["matched.csv"]

    def interval(fn):
        row = fn(periods, key=lambda r: r["difference_ticks"])
        return f"{row['start']} to {row['end']} ({nok(row['difference_ticks'])} NOK)"

    return f"""# Can the same hourly prices change the decision?

[Try the synthetic example](example.html) · [Protocol](../../studies/no3-dependence-v1.json) · [Opening schedules](../../studies/no3-dependence-presaved.json) · [Worked calculations](../../docs/dependence.md)

**NO3 · 19 May to 28 September 2025.** Keeping the 14 historical forecast revisions together earned **{nok(gap)} NOK more** than shuffling their hours, or **{rate:.3f} NOK/MWh**. The simpler Fixed policy still earned **{nok(cash["fixed"] - cash["scenario"])} NOK more** than Scenario.

![Cumulative difference in simulated gross sales, Scenario minus Shuffled, at matching reservoir levels in central Norway (NO3), 19 May–28 September 2025. Scenario finished {nok(gap)} NOK ahead.](comparison.png)

## One change to the forecast

Scenario keeps each revision as a 24-hour path. Shuffled reassigns its prices across paths separately within each hour, following one rule chosen before retrieval. Both use exactly the same hourly distributions, optimizer, information cutoff and plant. Each schedule commits the first day before delivery prices enter the replay.

| Forecast score against the next issued Blend | Scenario | Shuffled | Scenario minus Shuffled |
|---|---:|---:|---:|
| Hourly CRPS, NOK/MWh | {crps:.4f} | {crps:.4f} | 0 |
| Variogram score, (NOK/MWh)² | {vs:,.2f} | {shuffled:,.2f} | {vs - shuffled:,.2f} |

Lower scores are better. Scenario's score for absolute hourly spreads was **{100 * (1 - vs / shuffled):.2f}% lower** over {n} updates and {n * len(PAIRS):,} pairs. Hourly scores agreed across {n * 24:,} hours. The target is the next forecast for each hour. Actual prices enter the cash calculation separately.

From Scenario's opening stock, the targets differed on {s["different_targets"]} of {n} occasions. Revaluing tomorrow at the next forecast favored Scenario {s["supported"]} times, Shuffled {s["opposed"]} times and tied {unchanged} times. The earliest largest gap was on {widest["day"]}, at {widest["scenario_target_mwh"]} versus {widest["shuffled_target_mwh"]} MWh. This comparison holds today's forecast fixed.

## Sales over 133 days

Each policy carried its own water between days, sold {s["energy_each_mwh"]:,} MWh and began and finished with 16 MWh. Hindsight knows the full window and serves as an upper bound.

| Policy | Fixed | Mean | Scenario | Shuffled | Hindsight |
|---|---:|---:|---:|---:|---:|
| Gross NOK | {nok(cash["fixed"])} | {nok(cash["mean"])} | {nok(cash["scenario"])} | {nok(cash["shuffled"])} | {nok(cash["perfect"])} |

Over {s["periods"]} periods ending when inventories matched, Scenario won {s["wins"]}, lost {s["losses"]} and tied {tied}. Its largest gain occurred from {interval(max)}. Its largest loss occurred from {interval(min)}. No overnight target tied. Across hourly schedules tied at the selected targets, the gross advantage ranges from {nok(s["low_ticks"])} to {nok(s["high_ticks"])} NOK.

This historical sample uses a synthetic 10 MW plant, steady inflow, no costs and a single deterministic shuffle. The same dates have already been studied in NO5. The comparison gives limited evidence about other markets, years and ways of rearranging paths.

[Inputs and digests](run.json) · [Exact totals](metrics.json) · [Forecast comparisons](scores.csv) · [Matched periods](matched.csv) · [Original commitments](hourly.csv) · [Shuffled commitments](dispatch.csv) · [Original stocks](daily.csv) · [Shuffled stocks](shuffled.csv) · [Path quotes](scenarios.csv)
"""


def run(output: Path):
    records = evaluate()
    metrics = aggregate(records)
    report = summary(records, metrics)
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in records.items():
        write_csv(output / name, rows)
    draw(output)
    (output / "example.html").write_bytes(example())
    (output / "summary.md").write_bytes(report.encode("utf-8"))
    (output / "metrics.json").write_bytes((json.dumps(metrics, indent=2) + "\n").encode())
    names = (*records, "example.html", "summary.md", "comparison.png", "metrics.json")
    manifest = {
        "design_sha256": RULE,
        "opening_sha256": OPENING,
        "history_sha256": WARM,
        "prices_sha256": PRICES,
        "files": {name: sha256((output / name).read_bytes()).hexdigest() for name in names},
    }
    (output / "run.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
    return report
