# Does it matter which hours move together?

[Try the 1 MWh example](../results/dependence/example.html) · [Full report](../results/dependence/summary.md) · [Comparison chart](../results/dependence/comparison.png) · [Frozen rules](../studies/no3-dependence-v1.json)

Sell 1 MWh now for 60 NOK or wait until you know both future prices? Each future hour has a 50% chance of paying 100 NOK and otherwise pays zero. If the two prices always move together, waiting is worth 50 NOK on average. If one is always high when the other is low, waiting guarantees 100 NOK. The best choice reverses even though the forecast for each individual hour stays the same.

## The first decision, checked by hand

On 19–20 May 2025 the two NO3 schedules differed in just two hours. After the [historical rebuild](release.md), join `build/dependence/hourly.csv` and `build/dependence/dispatch.csv` by UTC start. The table shows Oslo time.

| Hour starting | Scenario MWh | Shuffled MWh | Actual NOK/MWh | Scenario minus Shuffled NOK |
|---|---:|---:|---:|---:|
| 19 May, 21:00 | 4 | 0 | 343.12 | +1,372.48 |
| 20 May, 00:00 | 0 | 4 | 33.74 | −134.96 |

Scenario sold 4 MWh earlier and gained **4 × (343.12 − 33.74) = 1,237.52 NOK**. Both started with 16 MWh, received 192 MWh and closed with 4 MWh. Each sold 204 MWh. The [matched periods](../results/dependence/matched.csv) end each time the midnight stocks agree again.

## What changed in the experiment

The [original water model](water.md) commits one schedule for day D at 11:45 Oslo time on D−1. Prices through D−1 are assumed available. It considers 14 equally weighted ways the forecast for D+1 might change. Each branch can adapt its second-day schedule, ending with 16 MWh. The next decision replaces those tentative schedules. Only committed generation earns sales.

**Scenario** preserves each historical 24-hour forecast revision. **Shuffled** rearranges the same 14 prices separately for each hour. The [permutation](../hydropower/dependence/model.py) numbers origins from 0 to 13, oldest first. At each hour h, sort the input indices j by the SHA-256 digest of the ASCII string `no3-dependence-v1|D|h|j`, breaking ties by j. D is the ISO date of the first delivery day. Use unpadded integers and place the sorted quotes into output paths in order. Both policies choose the lowest optimal midnight stock.

## Why 22 May needs two comparisons

The largest target gap from a common opening was 10 MWh, first seen on 22 May. Starting both calculations with Scenario's 14 MWh, compare keeping **12 versus 22 MWh**. Keeping 12 gave 340.3222 NOK more in first-day forecast sales. The value of the water given up depended on the second-day paths.

| Forecast for 23 May | Change in second-day value, NOK | Combined change, NOK |
|---|---:|---:|
| Scenario | −263.75 | +76.57 |
| Shuffled | −498.22 | −157.90 |
| Next issued Blend | −460.61 | −120.28 |

The [paired test](../results/dependence/scores.csv) uses that same 14 MWh opening in every row. The next Blend favored 22 MWh. In the actual replay, [Shuffled](../results/dependence/shuffled.csv) **opened with 20 MWh** and closed with 22. [Scenario](../results/dependence/daily.csv) opened with 14 and closed with 12. The −120.28 NOK is a revised planning value. It never enters realized sales.

## What the scores measure

The observation is the **next issued Blend forecast** for each D+1 hour. The [hourly CRPS](https://scoringrules.readthedocs.io/en/latest/crps_estimators.html) must match because every hourly distribution is unchanged. Both averaged 29.37 NOK/MWh across 3,168 hours. The [order-one variogram score](https://repository.library.noaa.gov/view/noaa/22327/) also checks how hours move together.

For every pair of hours, average the absolute price difference across the 14 paths. Subtract the absolute difference in the next Blend and square the error. Average across 276 pairs and 132 updates. Lower is better. Scenario scored **3,835.07** versus **4,433.13** for Shuffled, in (NOK/MWh)². The final day has no update.

One price tick is 0.0001 NOK/MWh and one cash tick is 0.0001 NOK. Divide `quote_x14` by 140,000 for NOK/MWh. Each daily `crps_x2744` sums 24 scores in units of 1/2,744 tick. For either `_vs` column, divide its sum by 132 × 276 × (196 × 10,000)². The 196 accounts for 14 quotes averaged in fourteenths of a tick. Use arbitrary-precision integers before division.

## Reproduce and interpret

We froze the rules before retrieving the [49-day history](../data/no3-dependence/history/manifest.json) ending on 18 May. We then saved [the opening schedules and model hashes](../studies/no3-dependence-presaved.json) before retrieving [19 May through 28 September 2025](../data/no3-dependence/day-ahead/manifest.json) from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api). The [run record](../results/dependence/run.json) identifies the inputs. The timestamps are local records. The deliveries are historical and overlap dates already studied in NO5.

After [restoring the dependence inputs](release.md), run the offline replay and the [dispatch](../tests/audit_dependence_replay.py) and [score](../tests/audit_dependence_scores.py) checks.

```sh
uv run --locked --offline python -m hydropower dependence --output build/dependence
uv run --locked --offline python -m unittest tests.audit_dependence_replay tests.audit_dependence_scores
```

Both policies sold 12,768 MWh. Scenario earned **5,154.74 NOK more** over 73 matched periods, including a loss of 677.22 NOK on 6–8 June. Allowing all hourly forecast ties at the chosen targets gives a range of 5,154.74 to 5,179.86 NOK. [Fixed](../results/dependence/totals.csv) still earned more than either policy. One deterministic shuffle in one area cannot establish a general advantage. The synthetic 10 MW plant assumes steady inflow, 32 MWh storage, no ramps, costs or imbalance settlement.
