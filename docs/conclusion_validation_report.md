# Conclusion Validation Report

This file records the current model/data repository validation state after synchronization from the 20260530 reproducibility package. It replaces older pre-revision validation notes and should be read with `docs/release_20260530/github_sync_validation_20260601.md`.

## Current Headline Row

Source file:

```text
output/china2060_deployment_optimization/lp_deployment_summary.csv
```

Filter:

```text
year = 2060
scenario = policy_supported_effort
objective = climate_constrained_profit_max
climate_constraint = positive_net_avoided
```

Validated values:

| Metric | Value | Unit |
|---|---:|---|
| Managed CO2 | 86.20439305409383 | MtCO2 yr-1 |
| Durable CO2 | 54.61655903119801 | MtCO2 yr-1 |
| Net avoided emissions | 72.15683197439266 | MtCO2e yr-1 |
| Profit | 49.71579484166301 | BUSD yr-1 |
| Average margin | 576.7199684413533 | USD tCO2-1 |
| Selected negative-net-avoided allocation | 0.0 | MtCO2 yr-1 |
| Profitable but climate-negative selected flow | 0.0 | MtCO2 yr-1 |

## Article-Facing Logic Checks

| Check | Status | Evidence |
|---|---|---|
| Profit and durable service remain separate ledgers | PASS | LP summary reports managed, durable, net avoided and profit separately. |
| Negative-net-avoided selected flow is not hidden in total profit | PASS | `negative_net_avoided_allocated = 0.0`. |
| Profitable but climate-negative selected flow is not hidden in total profit | PASS | `profitable_but_climate_negative = 0.0`. |
| Interactive-map headline values match the LP summary | PASS | `data/summary.json` and static-site `summary.json` report the same 2060 managed, durable, net avoided and profit values after rounding. |
| AI/ML artifacts are support-layer records, not autonomous final results | PASS | Inventory and artifact outputs are stored under `output/ai_enhancement_layer_optimistic_proxy_v2/` with support-layer claim boundaries. |

## Interactive Map Summary

Source files:

```text
data/summary.json
docs/interactive_map_public/static_site/data/summary.json
```

Validated values:

| Metric | Value |
|---|---:|
| Model version | final_multiscenario_regression_2030_2060 |
| First year | 2030 |
| Last year | 2060 |
| Number of annual records | 31 |
| Selected 2060 cities | 9 |
| Managed CO2 in 2060 | 86.204 MtCO2 yr-1 |
| Durable CO2 in 2060 | 54.617 MtCO2 yr-1 |
| Net avoided emissions in 2060 | 72.157 MtCO2e yr-1 |
| Profit in 2060 | 49.716 BUSD yr-1 |

## Claim Boundary

The repository supports a national allocation-screening claim. It does not support investment-grade profitability, site permitting, reservoir-simulation, legal-eligibility or project-finance claims. Storage and selected mineralization routes support stronger deployability screening than early-stage conversion routes; SAF, electrochemical, photochemical and DAC-linked routes should remain framed as conditional positive-margin windows.

## Remaining Logic Risks

- Cement and nonmetal-mineral source completeness should remain a limitation rather than a strong national mineralization-capacity claim.
- SAF remains reduced-order and certification-limited; do not describe it as validated project-level offtake.
- DAC is a fallback/removal option in this model, not a profitable commodity-feedstock result.
- EOR remains an oilfield-constrained private-value overlay and is not counted as durable neutrality capacity.
- Interactive-map city counts are visualization-layer counts and should not be reused as the lower-threshold national aperture count without checking the underlying screening table.
