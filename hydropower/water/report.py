"""Separate the value of the forecast plan from cash on matched storage paths."""

import json
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from hydropower.forecast import TICKS
from hydropower.formatting import nok
from hydropower.walk_ledger import write_csv

from .evaluate import OPENING, PAIRS, PRICES, simulate, sources
from .figure import draw
from .model import SCALE
from .receipt import DESIGN
from .view import build


def summary(records):
    totals = {r["policy"]: r for r in records["totals.csv"]}
    trial = [
        r for r in records["daily.csv"] if r["policy"] == "scenario" and r["mean_target_mwh"] != ""
    ]

    def gap(r):
        return abs(r["closing_mwh"] - r["mean_target_mwh"])

    example = max(trial, key=gap)
    changed = sum(gap(r) > 0 for r in trial)
    ties = sum(r["closing_mwh"] != r["last_optimal_mwh"] for r in records["daily.csv"])
    table = []
    for a, b in PAIRS:
        periods = [r for r in records["periods.csv"] if r["left"] == a and r["right"] == b]
        cash = [r["difference_ticks"] for r in periods]
        delta = totals[a]["cash_ticks"] - totals[b]["cash_ticks"]
        if sum(cash) != delta or sum(r["days"] for r in periods) != 112:
            raise ArithmeticError("matched periods do not reconcile")
        table.append(
            f"| {a.title()} minus {b.title()} | {nok(delta)} | {len(periods)} | "
            f"{sum(x > 0 for x in cash)} | {sum(x < 0 for x in cash)} | {cash.count(0)} |"
        )
    comparisons = "\n".join(table)
    loss = totals["fixed"]["cash_ticks"] - totals["scenario"]["cash_ticks"]
    percent = Decimal(loss) * 100 / totals["fixed"]["cash_ticks"]
    low = totals["scenario"]["low_ticks"] - totals["fixed"]["high_ticks"]
    high = totals["scenario"]["high_ticks"] - totals["fixed"]["low_ticks"]
    sensitivity = (
        "Every midnight choice was unique. Equally good hourly schedules also gave the "
        "same primary cash difference."
        if not ties and low == high
        else f"Multiple targets tied on {ties} decisions. With the selected stocks, "
        f"the primary difference ranges from {nok(low)} to {nok(high)} NOK."
    )
    gain = Decimal(example["planning_gain_x196"]) / (SCALE * TICKS)
    return f"""# Is it worth planning for tomorrow’s forecast to change?

[Explore 111 decisions offline](index.html) · [Assumptions and proof](../../docs/water.md) · [Frozen rules](../../studies/no3-water-v1.json) · [First schedules](../../studies/no3-water-presaved.json)

**The fixed target won this test.** Over 112 days in NO3, Scenario earned **{nok(loss)} NOK less** than Fixed ({percent:.3f}%). Every strategy sold 10,752 MWh. Each began and ended with 16 MWh in the same synthetic reservoir.

![Cumulative gross sales differences and the cost and value of each extra MWh](comparison.png)

## Gross sales from 1 May to 20 August 2024

| Schedule | Overnight rule | Gross NOK |
|---|---|---:|
| Fixed | Keep the earlier study’s 4 MWh target | {nok(totals["fixed"]["cash_ticks"])} |
| Mean | Plan tomorrow at one forecast | {nok(totals["mean"]["cash_ticks"])} |
| Scenario | Adapt tomorrow’s plan to 14 possible revisions | {nok(totals["scenario"]["cash_ticks"])} |
| Perfect information | Know all prices before the study starts | {nok(totals["perfect"]["cash_ticks"])} |

Only the first day of each plan was binding. The last day had a compulsory closing stock. The two rolling models used exactly the same average forecast prices. Scenario chose a different target on {changed} of 111 decisions when starting both calculations with Scenario’s water.

## Wait until the water balances agree

A schedule that sells more today can finish with less water. Cut the comparison whenever the pair reaches the same stock. Count each delivery exactly once within a pair. These periods can differ in length and depend on the decisions.

| Gross sales difference | NOK | Periods | Ahead | Behind | Equal |
|---|---:|---:|---:|---:|---:|
{comparisons}

The cumulative chart shows cash alone. Its intermediate points can have different water balances. {sensitivity}

## Try one decision

On **{example["day"]}**, the earliest largest disagreement, Scenario kept {example["closing_mwh"]} MWh and Mean would keep {example["mean_target_mwh"]} MWh from the same opening. The estimated gain in the two-day plan was **{gain:.2f} NOK**. Select **Mean** in the explorer to recover it. The realized result needs the whole matched period. [Follow the four days and a losing example](../../docs/water.md).

The study uses historical prices, a fictional 10 MW turbine and constant inflow. Gross sales exclude costs and imbalances. The 14 past forecast changes are illustrative scenarios. This one period cannot establish a general ranking.

[All hours](hourly.csv) · [Daily ledger](daily.csv) · [Paired periods](periods.csv) · [Totals](totals.csv) · [Water values](curves.csv) · [Forecast scenarios](scenarios.csv) · [File hashes](run.json)
"""


def run(output: Path):
    records = simulate(*sources())
    report = summary(records)
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in records.items():
        write_csv(output / name, rows)
    draw(output, records["daily.csv"], records["curves.csv"])
    build(output, records)
    (output / "summary.md").write_text(report, encoding="utf-8", newline="\n")
    record = {
        "design_sha256": DESIGN,
        "opening_sha256": OPENING,
        "prices_sha256": PRICES,
        "files": {
            k: sha256((output / k).read_bytes()).hexdigest()
            for k in (*records, "summary.md", "comparison.png", "index.html")
        },
    }
    (output / "run.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return report
