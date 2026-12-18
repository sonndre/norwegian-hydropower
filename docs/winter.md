# Why a better forecast score can still cost money

[Winter report](../results/winter/summary.md) · [Frozen design](../studies/no3-winter-v1.json) · [Opening decision](../studies/no3-winter-presaved.json) · [Original water model](water.md)

From 16 December 2024 through 23 March 2025 in NO3, the scenarios improved the score for the **next forecast update by 11.4%**. Scenario still earned **4,506.60 NOK less than Mean** and **11,250.34 NOK less than Fixed**, the primary comparison. Fixed held 4 MWh at every internal midnight. The forecast score gives every hour equal weight. Sales depend on the hours chosen and the prices at delivery.

## Reproduce the comparison

From the project root, [restore the winter inputs](release.md) and run the following offline.

```sh
uv run --locked --offline python -m hydropower winter --output build/winter
uv run --locked --offline python -m unittest tests.audit_water_forecasts tests.audit_water_lp tests.audit_water_ledger tests.audit_winter_scores
```

The [49-day history](../data/no3-winter/history/manifest.json) and [98 delivery days](../data/no3-winter/day-ahead/manifest.json) come from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api). The [run record](../results/winter/run.json) identifies the archived inputs and outputs. Local timestamps place the opening decision between the two downloads. Later decisions use historical replay. The earlier summer window supplies context only.

At 11:45 Oslo time on D−1, assume prices through D−1 are available. Blend combines yesterday's and last week's hourly profiles with a weight fitted to 21 days. For D+1 it uses D−1 and D−6. Fourteen recent changes from two-day to one-day forecasts supply 14 possible updates. Centering them by hour preserves the D+1 forecast as their exact mean.

## What the forecast score measures

For each delivery hour, compare the 14 quotes with the next issued Blend for that same hour. The [empirical continuous ranked probability score](https://scoringrules.readthedocs.io/en/latest/crps_estimators.html) is lower for a better forecast. For quotes q and next forecast y, count each pair once.

```text
CRPS = sum |qᵢ − y| / 14 − sum over i < j of |qᵢ − qⱼ| / 196
```

For a single quote the score reduces to absolute error. At midnight starting **2 February 2025**, the initial quote was 78.8882 NOK/MWh. The next Blend was 168.4575. The point score was 89.5693 and the scenario score was 56.6787. The actual price of 111.50 entered settlement only.

Check [updates.csv](../results/winter/updates.csv) using the 97 winter rows. The final day has no following issue. Divide summed `crps_x2744` by 2,744 × 10,000 × 2,328 to get **103.59 NOK/MWh**. Divide summed `point_ticks` by 10,000 × 2,328 to get **116.88**. Each quote uses fourteenths of a price tick, giving 14³ units per tick in the pairwise calculation. This hourly score cannot assess whether the scenarios captured price movements across hours.

## Follow 12 MWh through 1–2 February

Both rolling policies opened 1 February with 8 MWh. This was the first time their targets differed by 12 MWh from a common opening, the largest gap observed. Mean chose 0 MWh and Scenario chose 12. In the rebuilt value curves (`build/winter/curves.csv`), subtract the two `today_ticks` figures and divide by 10,000. Keeping 12 MWh cost 1,153.1416 NOK of forecast sales that day.

| Value of those 12 MWh on 2 February | Extra forecast sales | Net after 1 February |
|---|---:|---:|
| Optimize once at the mean | 1,116.41 NOK | −36.74 NOK |
| Optimize separately on each branch, then average | 1,640.83 NOK | +487.69 NOK |
| Revalue both targets at the next Blend | 1,915.70 NOK | +762.56 NOK |

All three calculations require 16 MWh at the end of day two. The last row keeps the first-day forecast fixed. The updated forecast favored Scenario's target on 12 of 30 disagreements and Mean's on 18. These planning comparisons never enter realized sales.

On 2 February the policies replanned and both closed with **32 MWh**. The committed schedules (`build/winter/hourly.csv`) each sold 8 + 48 × 4 − 32 = 168 MWh.

| Date | Scenario sold | Mean sold | Scenario minus Mean at delivery |
|---|---:|---:|---:|
| 1 February | 92 MWh | 104 MWh | −1,144.42 NOK |
| 2 February | 76 MWh | 64 MWh | +1,277.48 NOK |
| **Both days** | **168 MWh** | **168 MWh** | **+133.06 NOK** |

## How concentrated was the loss?

Each [matched period](../results/winter/periods.csv) starts and ends with equal stocks for the pair. On 28–29 January, Scenario earned 25,996.52 NOK less than Fixed on the first day and recovered 9,533.60 NOK on the second. Both sold 192 MWh. This **16,462.92 NOK loss** exceeded the full winter deficit. The remaining dates contributed +5,212.58 NOK. We identified this period after scoring and retained it in the result.

All policies sold 9,408 MWh from a synthetic plant with steady inflow, equal endpoints and no costs, imbalances or ramp limits. One winter cannot establish a seasonal effect or future profitability.
