# Conclusion validation report

Generated from model outputs in `H:\chatgpt\co2_allocation_model`.

Summary: **10 PASS**, **1 WARN**, **0 FAIL**.

## Claim-by-claim validation

| Status | Claim | Recomputed value | Evidence | Logic check |
|---|---|---|---|---|
| PASS | Current commodity-like conditions do not support broad CO2 utilization. | All 12 pathway best cases are negative; closest route is geological_storage at -1.76 USD/tCO2. | `output/standard_profitability_matrix/standard_scenario_pathway_summary.csv` | A universal utilization claim would require at least one route family to be positive in the standard matrix. The current matrix instead makes storage the least-negative benchmark. |
| PASS | Profitability opens sequentially between 2035 and 2055 under the effort case. | mineralization=2035; geological_storage=2040; co2_h2_ft_saf=2040; rwgs_to_co=2040; electrolysis_to_formate=2040; co2_methanol_to_jet_saf=2040; co2_to_methanol=2040; co2_to_methane=2045; photoelectrochemical_to_formate=2050; electrolysis_to_co=2060; electrolysis_to_ethylene=not_positive; photocatalytic_to_co=not_positive | `output/china2060_optimistic_profitability/china2060_earliest_profit_windows.csv` | The positive conclusion is conditional on synchronized clean power, hydrogen, policy, product markets, and route learning; the timing table prevents the paper from implying immediate or universal profitability. |
| PASS | Lowering the point-source threshold expands diagnosis but not broad profitability. | 3585 lower-threshold sources, 344 city-chain records, 56 DAC fallback cities, DAC margin -105.0 USD/tCO2. | `docs/interactive_map/data/expanded_chain_summary.json` | This separates map completeness from economic success: DAC fallback is deliberately negative, and lower-threshold sources usually need aggregation rather than standalone plants. |
| PASS | The dynamic 2060 maximum-profit LP selects 332 Mt managed, 259 Mt durable, and about 151 BUSD/yr profit. | 332.5 Mt managed; 258.9 Mt durable; 151.1 BUSD/yr. | `output/china2060_deployment_optimization/lp_deployment_summary.csv` | This is the optimized profit frontier, not a greedy stress screen; the manuscript must keep LP and greedy allocator quantities distinct. |
| PASS | The optimized first wave is spatially concentrated rather than nationally diffuse. | Top five city chains carry 41.4% of selected flow; categories: geological_storage: 216.9 Mt (65.2%), synthetic_fuels: 51.7 Mt (15.6%), mineral_products: 42.0 Mt (12.6%), chemicals: 21.8 Mt (6.6%). | `output/china2060_frontier_upgrade/frontier_top_allocations.csv` | This supports the paper's planning logic: a 344-city diagnostic map does not imply hundreds of independent investable plants. |
| PASS | A 500 Mt/yr durable target is feasible under policy support, but 1.0 Gt/yr is infeasible in the screened network. | 500 Mt target success=1, profit=146.1 BUSD/yr; 1000 Mt target success=0. | `output/china2060_deployment_optimization/lp_deployment_summary.csv` | This is not a national impossibility theorem; it is a screened-network insufficiency result that justifies the storage/mineralization backbone argument. |
| PASS | Policy exit preserves some product profit but collapses durable climate service. | Supported=310.4 Mt managed/236.9 Mt durable/137.1 BUSD; policy exit=42.0 Mt durable; commodity-only=0.0 Mt durable; compound=50.1 Mt managed. | `output/china2060_market_stress/market_stress_summary.csv` | This is the core profit-versus-climate-service logic. Product markets can fund some short-cycle routes, but durable service needs explicit carbon value. |
| PASS | Monte Carlo results support route-specific rather than generic uncertainty claims. | FT-SAF=100.0%, mineralization=100.0%, storage=88.3%, E-ethylene=0.0%; storage driver=policy_credit, FT-SAF driver=product_price. | `output/china2060_deployment_optimization/uncertainty_positive_probability.csv; output/china2060_deployment_optimization/uncertainty_driver_rank.csv` | The logic is falsifiable: changing product price affects conversion routes first, while changing durable credit affects storage first. |
| PASS | EOR is not counted as durable neutrality capacity. | Central 75 USD/bbl EOR allocation=0.0 MtCO2/yr; screened EOR annual capacity=99.4 MtCO2/yr. | `output/china2060_market_stress/eor_overlay_summary.csv; data/processed/storage/eor_city_screening.csv` | The paper can discuss EOR as an oilfield-constrained private-revenue overlay, but not as a default carbon-neutrality route. |
| WARN | The remaining largest data-risk is cement/nonmetal-mineral source completeness. | Current cement source layer covers 4.5% of the screening-scale cement-process anchor. | `output/submission_upgrade_v2/industrial_source_balance_v2.csv` | This does not invalidate the current screening conclusions, but it limits any strong national cement-sector or mineralization-capacity claim before asset-layer expansion. |
| PASS | Main text and SI contain the current headline numbers and no known stale headline values. | stale=none; missing=none. | `docs/joule_submission/manuscript.md; docs/joule_submission/supplemental_information.md` | This is a surface-text check; it complements, but does not replace, table-level claim validation. |

## Logical synthesis

The validated evidence supports a sharper causal chain:

1. The standard scenario is negative, so current economics do not justify indiscriminate utilization.
2. The effort case creates profitability only after enabling systems improve together, so the positive conclusion is conditional rather than promotional.
3. The LP optimum is spatially concentrated, so expanded city coverage should be framed as diagnosis, not deployment.
4. Policy-exit and commodity-only stress tests split private product profit from durable climate service.
5. The 500 Mt durable target is feasible but lower-profit, while 1.0 Gt is infeasible in the screened network, so neutrality requires infrastructure expansion beyond the market-led portfolio.

## Remaining logic risks

- Cement and nonmetal-mineral sources remain undercovered; do not overclaim cement-sector mineralization capacity.
- SAF remains reduced-order; keep Aspen/IDAES/process-package language out of the main claim.
- DAC is a fallback/removal option with negative 2060 margin in this model; do not frame it as profitable commodity feedstock.
- EOR remains an oilfield-constrained overlay; do not count it as durable neutrality capacity.
- Several raw intermediate CSVs still contain mojibake city labels, although the public map and manuscript use standardized English city names. Clean raw CSV display names before external data release.
