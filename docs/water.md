# The value of waiting for another forecast

[Compare periods in the live demo](https://sonndre.github.io/norwegian-hydropower/) · [Full results](../results/water/summary.md) · [Study design](../studies/no3-water-v1.json) · [Saved opening decisions](../studies/no3-water-presaved.json)

Should a producer keep more water overnight if it expects to learn something about prices tomorrow? A forecast revision can change **which hour** is most valuable even if the expected price at every hour stays the same. This study compares a forecast at the mean, 14 possible updates with that exact mean and the earlier 4 MWh overnight target.

## What was known at the time

The previous NO3 study ended on 30 April 2024. We chose the next 112 days as one uninterrupted period. The rules, decision code fingerprints and opening schedules were saved locally before requesting these NO3 profiles from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api). This is a historical test. Local receipts have no external timestamp authority. All subsequent days are replayed in order.

The first issue uses the last 49 days of the [earlier archive](../data/no3-transfer/day-ahead/manifest.json). The [new archive](../data/no3-water/manifest.json) contains 2,688 hourly observations. The reader checks the URL, dates, UTC interval starts and ends, bytes and retrieval sequence. It rejects incomplete data. Price ticks are 0.0001 NOK/MWh.

At 11:45 Oslo on D−1, assume prices through D−1 are available. Previously scheduled generation and known inflow determine the opening water for D. Forecast D by fitting the [existing Blend](../hydropower/forecast.py) to the previous 21 days, using daily and weekly lag prices. Forecast D+1 at the same weight using D−1 and D−6. The first 35-day history window covers the spring clock change. The spring fallback uses the corresponding hour a week earlier when needed.

**Why 49 days?** For each target T from D−13 through D, compute the forecast made one day ahead minus the one made two days ahead. For T = D, even the newer forecast uses only D−1 prices. The oldest required issue uses 35 days ending on D−15. This makes 49 days of input. Keep each 24-hour revision together. Subtract its sample mean across the 14 revisions at each hour and add the result to the D+1 forecast. Each branch has probability 1/14. In integer arithmetic,

```text
14 × quote[j,h] = 14 × (mean[h] + revision[j,h]) − sum of revisions at h
```

The mean of all branch prices is exactly the single deterministic forecast. There is no rounding or clipping at this stage. The scenarios represent possible **forecast updates**. They have no claim to be calibrated probabilities of market prices. Fourteen days cover two weeks and can miss important events.

## One reservoir, two decisions

The fictional turbine generates 0 to 10 MW. Write stored water in MWh of electricity at a constant conversion rate. Each hour brings enough water for 4 MWh. Generation g takes one hour, so its numerical value in MW equals the energy sold in MWh. The balance is s' = s + 4 − g, with 0 ≤ s' ≤ 32 and no spill. All paths begin and end the 112 days with 16 MWh. Only the chosen first day becomes binding.

Let A(b) be the maximum forecast sales today from the current opening to b at midnight. Let V(q,b) be tomorrow’s maximum sales at forecast q, starting with b and ending with 16. All 14 branches share the same schedule today. Once a branch is known, tomorrow's release may differ.

| Model | Choice of b |
|---|---|
| Fixed | 4 MWh at every internal midnight |
| Mean | Maximize A(b) + V(average quote,b) |
| Scenario | Maximize A(b) + average of V(quote j,b) |

On 20 August all three must close at 16 MWh. There is no forecast beyond the study. The next real decision discards all tentative plans and rolls forward with that policy's stock. Only delivered hours count toward gross revenue. The separate perfect-information run sees all 112 days with one opening and final requirement.

**Why might adaptation help?** Any feasible schedule under the mean can be used unchanged on every branch, at the same average forecast value. Choosing the best schedule separately in each branch can only increase that planning value. It need not change the optimal target, and a better planning value need not increase realized revenue.

## Why the 33 stock levels suffice

[The recursion](../hydropower/water/model.py) moves forward from the actual opening to compute A and backward from 16 to compute V. Each transition considers releases 0 through 10. It keeps only feasible states, even when prices are negative.

For either day, store, release and carryover are flows on a time network with integer capacities and supplies. Treat the varying endpoint b as one more flow. The feasible network polytope has integral vertices. Projecting onto (b, sales) gives a polygon whose upper boundary is concave and whose corners come from integral endpoint values. Thus between successive integer endpoints each continuous value function is linear. The sum of these piecewise linear functions is also linear there. An optimum exists on the integer grid. This reasoning is specific to this constant-yield hourly model. Ramping, losses or fractional inflows would require a fresh argument.

The smallest maximizing stock breaks ties. The existing SciPy/HiGHS LP computes generation for that target. An exact forecast objective check compares it to the recursion. Only then do prices enter [settlement](../hydropower/water/evaluate.py). Cash bounds cover all forecast-optimal schedules at those targets. The hourly model uses the common plant and UTC grid template from the earlier NO5 study, with only NO3 price observations.

## Four days to understand the result

On 13 July both rolling policies start at 4 MWh. This is the earliest largest target disagreement from a common opening, selected without using realized revenue. The rebuilt curves (`build/water/curves.csv`) show the expected gain per extra MWh from tomorrow minus the forecast cost of selling less today.

| Step | Cost today | Expected value tomorrow | Net NOK/MWh |
|---|---:|---:|---:|
| 11 → 12 MWh | 267.2848 | 267.3564 | +0.0716 |
| 12 → 13 MWh | 272.8146 | 254.2521 | −18.5625 |

Scenario chooses 12 MWh. Mean would choose 4. Giving up 2,118.1688 NOK of forecast sales adds 2,180.5392 NOK of expected future value. The **62.37 NOK** difference compares those two targets under the same 14-branch model. The next table uses the original committed decisions and actual prices.

| Date | Scenario closes, MWh | Mean closes, MWh | Scenario sells, MWh | Mean sells, MWh | Difference NOK |
|---|---:|---:|---:|---:|---:|
| 13 July | 12 | 4 | 88 | 96 | −1,676.16 |
| 14 July | 16 | 12 | 92 | 88 | +937.36 |
| 15 July | 12 | 18 | 100 | 90 | +2,822.20 |
| 16 July | 0 | 0 | 108 | 114 | −1,747.68 |
| **Matched period** | | | **388** | **388** | **+335.72** |

With identical opening water and zero closing water, both policies sell 4 + 4 × 96 = 388 MWh. The 335.72 NOK includes later decisions. It cannot be attributed solely to 13 July. Conversely, over 11–12 May Scenario sold 4 MWh less on the first day and 4 more on the second. It lost 1,329.96 NOK and recovered 229.28 NOK, leaving **−1,100.68 NOK** on 204 MWh each. This losing period was selected after scoring.

## Audit trail

* [Independent forecasts](../tests/audit_water_forecasts.py) rebuild the historical weights and every branch from earlier NO3 quotes.
* [Independent continuous LPs](../tests/audit_water_lp.py) enforce a common first-day plan with separate balances for each possible next day. Integer primal and dual checks certify optimality. A different calculation using marginal release slots checks the full curves.
* [Physical and financial replay](../tests/audit_water_ledger.py) checks forecast ties, hourly releases, measured revenue, paired periods and the full-information ceiling. [Perturbation tests](../tests/audit_water.py) change a hidden price profile.

[Restore the water inputs](release.md), then rebuild with `uv run --locked --offline python -m hydropower water --output build/water`. In the CSV files divide tick fields by 10,000 for NOK or NOK/MWh. For the fields ending in `_x14` or `_x196` also divide by that factor. The latter includes both the 1/14 quote unit and the average across 14 branches.

The 112 days are now seen. Results concern forecast timing and water allocation under fixed inflow. Costs, head variation, uncertainty in water supply and ramp constraints are outside this study. The 4 MWh benchmark came from earlier experiments on a different area and later calendar dates. It has no claim to have been selected by a real operator in 2024.
