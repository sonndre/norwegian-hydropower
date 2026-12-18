"""Two questions about forecast updates and the value of overnight water."""

import json
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from hydropower.forecast import TICKS
from hydropower.formatting import nok
from hydropower.walk_ledger import write_csv
from hydropower.water.evaluate import PAIRS

from .diagnostics import SCORE_SCALE
from .evaluate import OPENING, PRICES, evaluate
from .figure import draw
from .opening import RULE, WARM, rules


def scores(info):
    divisor = Decimal(info["hours"] * TICKS)
    return info["crps_x2744"] / (divisor * SCORE_SCALE), info["point_ticks"] / divisor


def summary(records, diagnostics):
    s, w = diagnostics["summer"], diagnostics["winter"]
    score, point = scores(w)
    old, old_point = scores(s)
    sf = w["scenario_ticks"] - w["fixed_ticks"]
    sm = w["scenario_ticks"] - w["mean_ticks"]
    comparisons = []
    for left, right in PAIRS:
        periods = [r for r in records["periods.csv"] if (r["left"], r["right"]) == (left, right)]
        values = [r["difference_ticks"] for r in periods]
        net = w[left + "_ticks"] - w[right + "_ticks"]
        if (
            sum(values) != net
            or sum(r["days"] for r in periods) != w["days"]
            or sum(r["mwh_each"] for r in periods) != w["mwh"]
        ):
            raise ArithmeticError("period accounting differs from full study")
        rate = Decimal(net) / (TICKS * w["mwh"])
        comparisons.append(
            f"| {left.title()} minus {right.title()} | {nok(net)} | {rate:.3f} | "
            f"{sum(x > 0 for x in values)} / {sum(x < 0 for x in values)} / {values.count(0)} |"
        )
    comparison = "\n".join(comparisons)
    winter = [r for r in records["updates.csv"] if r["window"] == "winter"]
    example = max(winter, key=lambda r: abs(r["scenario_target_mwh"] - r["mean_target_mwh"]))
    main = [r for r in records["periods.csv"] if (r["left"], r["right"]) == PAIRS[0]]
    worst = min(main, key=lambda r: r["difference_ticks"])
    ties = [r for r in records["daily.csv"] if r["last_optimal_mwh"] != r["closing_mwh"]]
    if ties or any(r["low_ticks"] != r["high_ticks"] for r in records["totals.csv"]):
        raise ValueError("review tie sensitivity before describing this frozen run")
    return f"""# Better scores for forecast updates, lower simulated sales

[Design](../../studies/no3-winter-v1.json) · [Opening schedules](../../studies/no3-winter-presaved.json) · [Worked examples](../../docs/winter.md) · [Original comparison](../water/summary.md)

**NO3 · 16 December 2024 through 23 March 2025.** The 14 scenarios reduced the score for the next hourly forecast by {(1 - score / point) * 100:.1f}% against a single forecast at their mean. Over the same 98 days the Scenario schedule earned **{nok(-sm)} NOK less than Mean**. Its primary comparison against Fixed was **{nok(sf)} NOK**.

![Price revision scores and simulated earnings in two NO3 windows](comparison.png)

## One water budget

Every strategy sold {w["mwh"]:,} MWh and began and ended with 16 MWh. Fixed kept the previously selected 4 MWh at internal midnights. Mean planned the second day at one forecast. Scenario allowed the second day's schedule to change after a forecast update. Each committed only the first day.

| Policy | Fixed | Mean | Scenario | Hindsight |
|---|---:|---:|---:|---:|
| Gross NOK | {nok(w["fixed_ticks"])} | {nok(w["mean_ticks"])} | {nok(w["scenario_ticks"])} | {nok(w["perfect_ticks"])} |

| Difference | NOK | NOK/MWh | Matched periods ahead / behind / equal |
|---|---:|---:|---:|
{comparison}

We end a period each time the two reservoirs hold equal stock again. No midnight targets tied. At those targets equally good hourly schedules gave identical gross sales. The largest loss against Fixed occurred on {worst["start"]} through {worst["end"]} ({nok(worst["difference_ticks"])} NOK). Leaving out this period after observing the outcome would give {nok(sf - worst["difference_ticks"])} NOK. The primary result includes every day.

## What did the forecasts predict?

The continuous ranked probability score (CRPS) measures how well the distribution described the next issued Blend forecast for each hour. Lower is better. The benchmark is a point forecast, so its score is mean absolute error. Both use exactly the same expected hourly price. The score does not assess actual delivery prices or dependence between hours.

| Window | Scenario CRPS | Point CRPS | Hours inside scenario range | Revised target supported / opposed / tied |
|---|---:|---:|---:|---:|
| May–August 2024, exploratory | {old:.2f} | {old_point:.2f} | {s["hourly_hits"]:,} / {s["hours"]:,} | {s["supported"]} / {s["opposed"]} / {s["tied"]} |
| December–March, prespecified | {score:.2f} | {point:.2f} | {w["hourly_hits"]:,} / {w["hours"]:,} | {w["supported"]} / {w["opposed"]} / {w["tied"]} |

Both scores are in NOK/MWh. Winter's updated daily mean fell in range on {w["levels"]} of 97 days. After removing each forecast's own daily mean, {w["shape_hits"]:,} of {w["hours"]:,} hourly updates fell in range. These are observed minima and maxima, with no nominal coverage guarantee.

On {w["changed"]} of 97 choices, the two models disagreed on the overnight target from Scenario's opening. We kept the first-day forecast fixed and replaced only the second-day price vector with the next issued forecast. The updated valuation favored Scenario's target {w["supported"]} times. On {example["day"]}, the first largest disagreement, Scenario kept {example["scenario_target_mwh"]} MWh while Mean would have kept {example["mean_target_mwh"]}. [Follow both days of actual sales](../../docs/winter.md).

The two windows differ in dates and length. These historical results cannot isolate a seasonal effect. Generation is hypothetical. Steady inflow, constant conversion, no ramp limits and no costs keep the question limited to timing.

[All hours](hourly.csv) · [Targets](daily.csv) · [Matched cash](periods.csv) · [Totals](totals.csv) · [Forecast changes](updates.csv) · [Branches](scenarios.csv) · [Curves](curves.csv) · [Exact results](diagnostics.json) · [Hashes](run.json)
"""


def run(output: Path):
    records, diagnostics = evaluate()
    report = summary(records, diagnostics)
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in records.items():
        write_csv(output / name, rows)
    draw(output, diagnostics)
    (output / "diagnostics.json").write_text(
        json.dumps(diagnostics, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (output / "summary.md").write_text(report, encoding="utf-8", newline="\n")
    record = {
        "design_sha256": RULE,
        "opening_sha256": OPENING,
        "history_sha256": WARM,
        "prices_sha256": PRICES,
        "reference_sha256": rules()["original_report_sha256"],
        "files": {
            name: sha256((output / name).read_bytes()).hexdigest()
            for name in (*records, "diagnostics.json", "summary.md", "comparison.png")
        },
    }
    (output / "run.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return report
