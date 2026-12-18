# Better scores for forecast updates, lower simulated sales

[Design](../../studies/no3-winter-v1.json) · [Opening schedules](../../studies/no3-winter-presaved.json) · [Worked examples](../../docs/winter.md) · [Original comparison](../water/summary.md)

**NO3 · 16 December 2024 through 23 March 2025.** The 14 scenarios reduced the score for the next hourly forecast by 11.4% against a single forecast at their mean. Over the same 98 days the Scenario schedule earned **4,506.60 NOK less than Mean**. Its primary comparison against Fixed was **−11,250.34 NOK**.

![Price revision scores and simulated earnings in two NO3 windows](comparison.png)

## One water budget

Every strategy sold 9,408 MWh and began and ended with 16 MWh. Fixed kept the previously selected 4 MWh at internal midnights. Mean planned the second day at one forecast. Scenario allowed the second day's schedule to change after a forecast update. Each committed only the first day.

| Policy | Fixed | Mean | Scenario | Hindsight |
|---|---:|---:|---:|---:|
| Gross NOK | 2,736,687.62 | 2,729,943.88 | 2,725,437.28 | 3,229,298.60 |

| Difference | NOK | NOK/MWh | Matched periods ahead / behind / equal |
|---|---:|---:|---:|
| Scenario minus Fixed | −11,250.34 | -1.196 | 10 / 10 / 6 |
| Scenario minus Mean | −4,506.60 | -0.479 | 5 / 12 / 51 |
| Mean minus Fixed | −6,743.74 | -0.717 | 8 / 11 / 7 |

We end a period each time the two reservoirs hold equal stock again. No midnight targets tied. At those targets equally good hourly schedules gave identical gross sales. The largest loss against Fixed occurred on 2025-01-28 through 2025-01-29 (−16,462.92 NOK). Leaving out this period after observing the outcome would give 5,212.58 NOK. The primary result includes every day.

## What did the forecasts predict?

The continuous ranked probability score (CRPS) measures how well the distribution described the next issued Blend forecast for each hour. Lower is better. The benchmark is a point forecast, so its score is mean absolute error. Both use exactly the same expected hourly price. The score does not assess actual delivery prices or dependence between hours.

| Window | Scenario CRPS | Point CRPS | Hours inside scenario range | Revised target supported / opposed / tied |
|---|---:|---:|---:|---:|
| May–August 2024, exploratory | 30.43 | 39.76 | 2,351 / 2,664 | 9 / 17 / 0 |
| December–March, prespecified | 103.59 | 116.88 | 2,013 / 2,328 | 12 / 18 / 0 |

Both scores are in NOK/MWh. Winter's updated daily mean fell in range on 84 of 97 days. After removing each forecast's own daily mean, 2,036 of 2,328 hourly updates fell in range. These are observed minima and maxima, with no nominal coverage guarantee.

On 30 of 97 choices, the two models disagreed on the overnight target from Scenario's opening. We kept the first-day forecast fixed and replaced only the second-day price vector with the next issued forecast. The updated valuation favored Scenario's target 12 times. On 2025-02-01, the first largest disagreement, Scenario kept 12 MWh while Mean would have kept 0. [Follow both days of actual sales](../../docs/winter.md).

The two windows differ in dates and length. These historical results cannot isolate a seasonal effect. Generation is hypothetical. Steady inflow, constant conversion, no ramp limits and no costs keep the question limited to timing.

[Targets](daily.csv) · [Matched cash](periods.csv) · [Totals](totals.csv) · [Forecast changes](updates.csv) · [Exact results](diagnostics.json) · [Hashes](run.json)

[Rebuild the hourly files](../../docs/release.md) from the original inputs. The run record describes the full research output. This page is abridged for the public edition.
