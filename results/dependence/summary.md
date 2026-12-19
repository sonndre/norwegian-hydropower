# Can the same hourly prices change the decision?

[Try the synthetic example](example.html) · [Protocol](../../studies/no3-dependence-v1.json) · [Opening schedules](../../studies/no3-dependence-presaved.json) · [Worked calculations](../../docs/dependence.md)

**NO3 · 19 May to 28 September 2025.** Keeping the 14 historical forecast revisions together earned **5,154.74 NOK more** than shuffling their hours, or **0.404 NOK/MWh**. The simpler Fixed policy still earned **16,168.40 NOK more** than Scenario.

![Cumulative difference in simulated gross sales, Scenario minus Shuffled, at matching reservoir levels in central Norway (NO3), 19 May–28 September 2025. Scenario finished 5,154.74 NOK ahead.](comparison.png)

## One change to the forecast

Scenario keeps each revision as a 24-hour path. Shuffled reassigns its prices across paths separately within each hour, following one rule chosen before retrieval. Both use exactly the same hourly distributions, optimizer, information cutoff and plant. Each schedule commits the first day before delivery prices enter the replay.

| Forecast score against the next issued Blend | Scenario | Shuffled | Scenario minus Shuffled |
|---|---:|---:|---:|
| Hourly CRPS, NOK/MWh | 29.3737 | 29.3737 | 0 |
| Variogram score, (NOK/MWh)² | 3,835.07 | 4,433.13 | -598.06 |

Lower scores are better. Scenario's score for absolute hourly spreads was **13.49% lower** over 132 updates and 36,432 pairs. Hourly scores agreed across 3,168 hours. The target is the next forecast for each hour. Actual prices enter the cash calculation separately.

From Scenario's opening stock, the targets differed on 60 of 132 occasions. Revaluing tomorrow at the next forecast favored Scenario 43 times, Shuffled 17 times and tied 0 times. The earliest largest gap was on 2025-05-22, at 12 versus 22 MWh. This comparison holds today's forecast fixed.

## Sales over 133 days

Each policy carried its own water between days, sold 12,768 MWh and began and finished with 16 MWh. Hindsight knows the full window and serves as an upper bound.

| Policy | Fixed | Mean | Scenario | Shuffled | Hindsight |
|---|---:|---:|---:|---:|---:|
| Gross NOK | 1,590,055.74 | 1,572,833.76 | 1,573,887.34 | 1,568,732.60 | 2,001,317.98 |

Over 73 periods ending when inventories matched, Scenario won 22, lost 14 and tied 37. Its largest gain occurred from 2025-09-17 to 2025-09-19 (1,478.22 NOK). Its largest loss occurred from 2025-06-06 to 2025-06-08 (−677.22 NOK). No overnight target tied. Across hourly schedules tied at the selected targets, the gross advantage ranges from 5,154.74 to 5,179.86 NOK.

This historical sample uses a synthetic 10 MW plant, steady inflow, no costs and a single deterministic shuffle. The same dates have already been studied in NO5. The comparison gives limited evidence about other markets, years and ways of rearranging paths.

[Inputs and digests](run.json) · [Exact totals](metrics.json) · [Forecast comparisons](scores.csv) · [Matched periods](matched.csv) · [Original stocks](daily.csv) · [Shuffled stocks](shuffled.csv)

[Rebuild the hourly files](../../docs/release.md) from the original inputs. The run record describes the full research output. This page is abridged for the public edition.
