# NO5 hydropower dispatch · February 2025

Weekly scheduling earned **+356,459.68 NOK** versus flat generation (+15.67%). It captured **74.82%** of the improvement available with perfect price information.

| Schedule | Gross revenue (NOK) | vs flat (NOK) | Below hindsight (NOK) | MWh | NOK/MWh |
|---|---:|---:|---:|---:|---:|
| Flat | 2,275,092.44 | +0.00 | 476,436.44 | 2,688 | 846.39 |
| Weekly | 2,631,552.12 | +356,459.68 | 119,976.76 | 2,688 | 979.00 |
| Hindsight | 2,751,528.88 | +476,436.44 | 0.00 | 2,688 | 1,023.63 |

The synthetic 10 MW plant starts and ends each day at 16 MWh in a 32 MWh reservoir. Steady inflow supplies 4 MW. All three schedules produce 96 MWh each day with no spill.

- Weekly won 28 days, tied 0 and lost 0 against flat. Median daily difference was +10,373.13 NOK.
- Best difference on 14 February was +40,614.78 NOK. Excluding that day leaves +315,844.90 NOK.
- Lowest difference on 24 February was +664.56 NOK.
- The largest gap to hindsight was 19,697.26 NOK on 04 February.
- Mean absolute error across the 672 hourly forecasts was 485.63 NOK/MWh.

The weekly rule copies the same Oslo hour from seven days earlier and fixes dispatch at 11:45 on the preceding day. Hindsight is an upper bound. These gross revenues assume full delivery, constant conversion and zero costs.

This one-month comparison measures the value of timing against a flat schedule. Equal forecast prices can lead to different realized revenues. We retain the locked solver's choice without selecting ties on realized prices.

Historical prices from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api) use the provider's indicative NOK conversion, excluding VAT.

![Cumulative and daily revenue differences](month.png)

[Daily results](daily.csv) · [Storage sensitivity](storage.csv) · [Run settings](run.json)

[Rebuild the hourly files](../../docs/release.md) from the original inputs. The run record describes the full research output. This page is abridged for the public edition.
