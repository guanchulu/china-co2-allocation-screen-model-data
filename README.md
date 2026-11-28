# Data S1 — source data and model code

This supplement contains the numerical release for the policy-supported, high-product-price allocation in the accompanying manuscript. Run the commands below from the directory containing this README after extracting the entire ZIP. The numerical workflow runs offline after its Python dependencies are installed.

## Locate the evidence

- `outputs/optimistic_proxy_lp_summary_annual_2030_2060.csv`, `outputs/optimistic_proxy_lp_allocations_annual_2030_2060.csv` and the target-frontier table contain scenario, year, objective and climate-filter identifiers. Use policy_supported_effort, climate_constrained_profit_max and positive_net_avoided for the reference allocation.
- `outputs/selected_routes_carbon_ledger_2060.csv` contains the 183 positive 2060 allocations, route flows in Mt CO₂/year, coefficients, gross retention, net avoidance, fuel output and model margin. The route-cost field is in USD per tonne of CO₂ feed.
- `Figure_panel_data_index.csv` points to the numerical inputs for each of the 68 figure panels. Related CSVs contain the fuel indicator, the 1,000 portfolio reoptimizations, route-level Monte Carlo summaries, city-level statistics and the regional hydrogen scenarios. Original map artwork is in the supplied figures.
- `checks/Regional_limits_2060.csv`, `checks/DAC_capture_charges.csv` and `checks/Jet_cost_2060.csv` expose the parameter boundaries and denominators used in Table S40 and Note S26. `checks/Hydrogen_source_register.csv` documents the five extrapolation inputs, the three target–capacity comparisons and separate alternative policy vintages. Numerical inputs and quoted source records for the regional test are in `work/llm_claude/policy_verified.csv`. A verified quotation records wording and a number. A capacity, production volume and target date must be read with their original scope.
- `checks/source_registry.csv` identifies source datasets and upstream distributors. Only model-ready inputs for the reported numerical runs are distributed here. Original commercial or third-party raw downloads are obtained from the original provider.
- `model_fixed/src`, `model_fixed/scripts` and `model_fixed/data` contain the model code used by the supplied drivers, the normalized source and destination tables, regional constraints, and year-specific destination and hourly scenario inputs for 2030–2060. The exact corrected source files are included. The SHA-256 manifest covers every distributed file except the manifest itself.

## Verify and run

The tested numerical environment is Python 3.13.13, NumPy 2.4.4, SciPy 1.17.1 (HiGHS) and pandas 3.0.2. Scripts use the Python interpreter that has these packages. `python check_results.py --hashes` checks the transmitted files and archived numerical identities with the Python standard library alone.

From the extracted root, reproduce the 2060 inventory, reference solution, figure-independent fuel-screen checks and regional sensitivity with:

```
python -P scripts/run_fixed_pipeline.py scan 2060
python -P scripts/lp_build_fixed.py 2060 verify
python -P scripts/exp10_saf_eligibility.py
python -P scripts/ground_electrolyzer.py
python check_results.py --replayed
```

The 2060 scan, fast/slow matrix check, reference allocation and all three regional hydrogen cases were checked with the supplied root layout. The source table for 2060 contains 172,745 candidate records. The reference solution manages 263.893551 Mt CO₂/year. Fuel output is 0.643039 Mt/year in the original regional limits and 0.363039 Mt/year in the scaled regional case. Raw CSV hashes are platform-sensitive to line endings and library versions; numerical expected values are listed separately.

For the 31-year scenario and target suite, run `python -P scripts/run_fixed_pipeline.py scan all 4` followed by `python -P scripts/run_fixed_pipeline.py lp`. For the 1,000-draw portfolio sensitivity run `python -P scripts/exp7f_mc.py 1000 4` after building the 2060 LP. Annual inventories and solver caches are generated locally and require several GB of additional disk space. The published annual output tables and the 1,000-draw output accompany the package.

The execution directory matters: run from the root containing this README, not from model_fixed. The scan supplies named inputs explicitly from model_fixed/data. Legacy optional current-directory lookups for product quality, per-route MRV costs and city labels use the original fallback behavior in this configuration. The separately coded regional MRV throughput cap remains active.

