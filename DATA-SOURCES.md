# Data sources and scope

[Overview](README.md) · [Reproduction guide](docs/release.md)

**Strømpriser levert av [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api)** The provider describes its source as ENTSO-E and its currency conversion as based on Norges Bank. The studies use the provider's indicative NOK per kWh, excluding VAT, multiplied by 1,000 for NOK per MWh. They make no claim to reproduce an exchange invoice or an operator's realized settlement.

| Price area | Research window | Input manifests with retrieval times and SHA-256 |
|---|---|---|
| NO5 | February 2025 | [January history and February delivery](data/no5/manifest.json) |
| NO5 | April–September 2025 | [History and delivery](data/no5-holdout/manifest.json) |
| NO3 | May–August 2024 | [Prior archive](data/no3-transfer/day-ahead/manifest.json) · [Delivery](data/no3-water/manifest.json) |
| NO3 | December 2024–March 2025 | [History](data/no3-winter/history/manifest.json) · [Delivery](data/no3-winter/day-ahead/manifest.json) |
| NO3 | May–September 2025 | [History](data/no3-dependence/history/manifest.json) · [Delivery](data/no3-dependence/day-ahead/manifest.json) |

The simulation aligns delivery intervals in UTC and makes decisions in Europe/Oslo time. The hourly historical forecasts are model outputs. The daily summaries, score calculations, inventory paths and figures were produced for this project. The four-hour example, two-hour inflow contract and opening sell-or-wait exercise use invented inputs.

## What is included

The repository contains the provider URLs and digests, model decisions, aggregate research results and a few worked comparisons. Bulk price responses and the full historical hourly ledgers stay outside Git. Restoring inputs is a separate, explicit step. Check the provider's [API information](https://www.hvakosterstrommen.no/strompris-api) and [ENTSO-E terms](https://transparencyplatform.zendesk.com/hc/en-us/article_attachments/40921869376401) before redistributing third-party data.

The study rules and first decisions are local records. Their timestamps have no independent attestation. The historical snapshots do not establish what revisions a live trader could have observed. No data provider, operator or exchange sponsors this project. No third-party rights are granted here.
