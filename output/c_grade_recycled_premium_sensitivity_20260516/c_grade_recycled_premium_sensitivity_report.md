# Conservative C-grade Recycled-carbon Product-premium Sensitivity

Generated: 2026-05-16

## Test definition

- Scenario: `policy_supported_effort`.
- LP constraint: `positive_net_avoided`.
- Years: annual `2030-2060`.
- Targeted rows: `result_evidence_grade == C` and `outlet_type == recycled_carbon_product`.
- Diagnostic case: remove only explicit positive product-price premium, defined as `(target_product_price - product_price) * marketable_product_kg_per_tCO2` when positive.
- Conservative cases: halve or remove `product_revenue_usd_per_tco2` for targeted C-grade recycled-carbon rows, because the selected 2060 rows have zero explicit target-price premium and their revenue is already embedded in base route margins.

## 2060 headline

| Stress case | Managed (MtCO2 yr-1) | Durable (MtCO2 yr-1) | Net avoided (MtCO2e yr-1) | Profit (BUSD yr-1) | C-grade recycled flow (MtCO2 yr-1) | C-grade recycled profit (BUSD yr-1) |
|---|---:|---:|---:|---:|---:|---:|
| Baseline effort case | 86.2 | 54.6 | 72.2 | 49.7 | 31.6 | 34.2 |
| Remove explicit C-grade recycled price premium only | 86.2 | 54.6 | 72.2 | 49.7 | 31.6 | 34.2 |
| Halve C-grade recycled product revenue embedded in margin | 86.2 | 54.6 | 72.2 | 30.0 | 31.6 | 14.4 |
| Remove C-grade recycled product revenue embedded in margin | 62.6 | 55.0 | 51.9 | 18.6 | 0.0 | 0.0 |

## Interpretation

- Removing explicit target-price premium alone does not change the 2060 LP result: profit remains 49.7 BUSD yr-1 versus 49.7 BUSD yr-1 in the baseline. This is because the selected C-grade recycled rows have zero explicit target-price premium under the current effort price table.
- Halving embedded product revenue lowers 2060 profit to 30.0 BUSD yr-1 but leaves durable service at 54.6 MtCO2 yr-1.
- Fully removing embedded product revenue from C-grade recycled-carbon rows lowers 2060 profit to 18.6 BUSD yr-1, while durable service remains 55.0 MtCO2 yr-1 and C-grade recycled-carbon flow falls to 0.0 MtCO2 yr-1.
- From the first durable-opening year (2034) through 2060, the minimum durable service remains 3.1 MtCO2 yr-1 and the minimum portfolio profit remains 0.04 BUSD yr-1. The conclusion therefore survives this conservative stress in the narrow sense that durable service is not created by recycled-carbon product revenue and must be reported separately from private profit.
- The zero-output years before durable opening are retained in the CSV for annual traceability, but they should not be used to judge whether the profit-versus-durable-service separation holds after the portfolio begins operating.

## Reviewer-facing wording

Use cautious language: the sensitivity does not prove product-market revenues are accurate. It shows that the paper's central accounting claim is not dependent on giving C-grade recycled-carbon products an additional effort-case price premium. Under a harsher revenue-removal stress, profit declines materially but durable climate service is still carried by geological storage and mineral products, not by recycled-carbon products.

## Output files

- `output/c_grade_recycled_premium_sensitivity_20260516/c_grade_recycled_premium_sensitivity_core.csv`
- `output/c_grade_recycled_premium_sensitivity_20260516/c_grade_recycled_premium_sensitivity_selected_allocations.csv`
- `output/c_grade_recycled_premium_sensitivity_20260516/c_grade_recycled_premium_sensitivity_2060_allocations.csv`
