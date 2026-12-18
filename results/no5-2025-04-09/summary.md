# NO5 · April–September 2025

**The weekly schedule earned 132,835.22 NOK more than the fixed January plan.** Weekly won 111 days, lost 72 and tied 0.

| Policy | Gross NOK | vs flat (NOK) | Below hindsight (NOK) | MWh | NOK/MWh | Opportunity captured |
|---|---:|---:|---:|---:|---:|---:|
| Flat | 7,207,609.32 | +0.00 | 1,257,385.32 | 17,568 | 410.27 | 0.00% |
| January | 7,728,669.40 | +521,060.08 | 736,325.24 | 17,568 | 439.93 | 41.44% |
| Weekly | 7,861,504.62 | +653,895.30 | 603,490.02 | 17,568 | 447.49 | 52.00% |
| Hindsight | 8,464,994.64 | +1,257,385.32 | 0.00 | 17,568 | 481.84 | 100.00% |

Each delivery day starts and ends at 16 MWh. All four policies use the same synthetic 10 MW plant, 32 MWh reservoir and 4 MW steady inflow. Hindsight is a daily upper bound.

![Cumulative gross revenue relative to flat and monthly weekly minus January](comparison.png)

## Weekly schedule compared with the fixed January plan

| Month | Net difference (NOK) | Weekly wins | Low under ties (NOK) | High under ties (NOK) |
|---|---:|---:|---:|---:|
| 2025-04 | +4,682.52 | 21/30 | +4,651.74 | +4,707.16 |
| 2025-05 | +83,823.38 | 24/31 | +83,650.26 | +84,172.46 |
| 2025-06 | +25,895.98 | 20/30 | +22,707.20 | +27,928.18 |
| 2025-07 | +757.40 | 15/31 | +664.42 | +819.02 |
| 2025-08 | +101.52 | 18/31 | -563.92 | +788.96 |
| 2025-09 | +17,574.42 | 13/30 | +17,574.42 | +19,022.62 |

The median daily difference was +256.34 NOK. The largest gain was +16,514.84 NOK on 07 September. The largest loss was -25,724.66 NOK on 08 May.

Equally optimal weekly plans could settle differently on 26 days. Across all ties, weekly minus January ranged from +128,684.12 to +137,438.40 NOK. These bounds were calculated after commitment.

Weekly price MAE was 170.07 NOK/MWh over 4,392 hours. The forecast used the same local hour seven days earlier, except 6 April at 02:00, which used 23 March because of the spring clock change.

Historical prices from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api) use the provider’s NOK conversion excluding VAT. Gross revenue assumes full delivery and zero costs.

[Monthly detail](monthly.csv) · [Daily detail](daily.csv) · [Run record](run.json)

[Rebuild the hourly files](../../docs/release.md) from the original inputs. The run record describes the full research output. This page is abridged for the public edition.
