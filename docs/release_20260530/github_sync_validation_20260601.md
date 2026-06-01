# GitHub model/data sync validation

Date: 2026-06-01

This repository was replaced with the model-only subset of the 20260530 local upload-ready reproducibility package.

The pre-replacement repository backup is stored at:

`H:\chatgpt\github_publish\_backup_before_model_replace_20260601_174538`

## Scope

Included in this GitHub repository:

- `src`
- `scripts`
- `tests`
- `data`
- `output`
- `pyproject.toml`
- release manifests and sync notes under `docs/release_20260530`

Excluded from this GitHub repository:

- manuscript Word files
- supplementary-information Word files
- main, extended-data, or supporting figure artwork
- PowerPoint figure editing files
- submission-package layout files

Raw third-party files retained under `data/raw` are provenance inputs for the model, not submission figures or manuscript artwork.

## Article-facing model alignment

The synced model matches the article framing as a reduced-order, annual 2030-2060 allocation screen with a common carbon-fate ledger and a climate-constrained LP objective. The key policy-supported 2060 LP row is:

- scenario: `policy_supported_effort`
- objective: `climate_constrained_profit_max`
- climate constraint: `positive_net_avoided`
- managed CO2: 86.204 Mt CO2 yr-1
- durable CO2: 54.617 Mt CO2 yr-1
- net avoided CO2e: 72.157 Mt CO2e yr-1
- profit: 49.716 BUSD yr-1
- negative-net-avoided selected flow: 0.0 Mt CO2 yr-1
- profitable-but-climate-negative selected flow: 0.0 Mt CO2 yr-1

The interactive-map data package reports:

- model version: `final_multiscenario_regression_2030_2060`
- policy case: `policy_supported_effort`
- objective: `climate_constrained_profit_max`
- climate constraint: `positive_net_avoided`
- years: 2030-2060 inclusive
- annual records: 31
- interactive-map city layer: 167 cities
- allocated 2060 cities: 9
- 2060 managed CO2: 86.204 Mt CO2 yr-1
- 2060 durable CO2: 54.617 Mt CO2 yr-1
- 2060 profit: 49.716 BUSD yr-1
- 2060 net avoided CO2e: 72.157 Mt CO2e yr-1

The interactive-map city layer is the final map-ready city/outlet layer. It should not be used as the broader lower-threshold aperture count reported in figure screening panels.

## AI/ML support layer

The AI/ML outputs are retained as support and QA artifacts, not as autonomous scientific conclusions. The synced package includes:

- `output/ai_enhancement_layer_optimistic_proxy_v2/ai_enhancement_model_inventory.csv`
- `output/ai_enhancement_layer_optimistic_proxy_v2/ai_enhancement_model_inventory.json`
- trained proxy and surrogate artifacts
- target-wise Monte Carlo emulator predictions and metrics
- correlated-uncertainty samples
- parameter-gap imputer validation
- anomaly-detection QA outputs
- `scripts/support_layer_20260512/train_ai_enhancement_layer.py`

The final allocation results remain governed by explicit source data, carbon-fate equations, route TEA/LCA equations, spatial routing and LP constraints.

## Validation checks

Repository checks completed after replacement:

- Python syntax check: `py -3 -m compileall -q src scripts`
- Unit tests: `PYTHONPATH=src; py -3 -m pytest -q tests`
- result: 10 tests passed
- interactive-map required JSON files present in both root `data` and static-site `docs/interactive_map_public/static_site/data`
- interactive-map root/static JSON hashes identical
- no files larger than 95 MB in the model repository
- stale old submission-package audit files removed from `docs`

## GitHub targets

Model/data repository:

`https://github.com/guanchulu/china-co2-allocation-screen-model-data`

Interactive-map repository:

`https://github.com/guanchulu/co2-interactive-map`
