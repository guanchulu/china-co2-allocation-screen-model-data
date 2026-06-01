# Reproducibility Notes

## Environment

The model is Python-native. A local editable install is sufficient for most checks:

```powershell
py -3 -m pip install -e .
```

Set the package path before running scripts directly:

```powershell
$env:PYTHONPATH = "src"
```

Run the lightweight checks:

```powershell
py -3 -m compileall -q src scripts
py -3 -m pytest -q tests
```

## Core Scripts

The current release focuses on the annual 2030-2060 allocation workflow and its audit outputs:

```powershell
py -3 scripts/run_annual_optimistic_proxy_pipeline.py
py -3 scripts/run_china2060_optimistic_profitability.py
py -3 scripts/run_model_credibility_constraint_audit.py
py -3 scripts/run_c_grade_recycled_premium_sensitivity_20260516.py
py -3 scripts/validate_current_model_release.py
```

Interactive-map data are produced or updated by:

```powershell
py -3 scripts/build_interactive_map_data.py
py -3 scripts/build_interactive_map_release.py
py -3 scripts/update_interactive_map_from_final_regression.py
```

The plotting and source-data scripts are included to preserve the figure-data interface, but the GitHub repository is primarily a model/data release. High-resolution submission figures and manuscript layout files remain outside this repository.

## Expected Headline Values

The current manuscript-facing 2060 policy-supported, climate-constrained LP values are:

```text
managed CO2:            86.204 MtCO2 yr-1
durable CO2:            54.617 MtCO2 yr-1
net avoided emissions:  72.157 MtCO2e yr-1
profit:                 49.716 BUSD yr-1
negative-net selected:   0.000 MtCO2 yr-1
climate-negative profit: 0.000 MtCO2 yr-1
```

Use these files to trace rounded manuscript values:

```text
output/china2060_deployment_optimization/lp_deployment_summary.csv
output/china2060_deployment_optimization/uncertainty_positive_probability.csv
output/c_grade_recycled_premium_sensitivity_20260516/
output/final_multiscenario_regression/
output/ai_enhancement_layer_optimistic_proxy_v2/
docs/release_20260530/github_sync_validation_20260601.md
```

## Interactive Map Consistency

The map repository uses the same synchronized JSON files as the model release. The required map files are:

```text
annual_lp_summary_2030_2060.json
city_boundaries.geojson
city_metrics.json
city_names_en.json
city_overlay.json
expanded_chain_delta.json
expanded_chain_summary.json
final_dynamic_map_summary.json
route_links.json
summary.json
supporting_tables.json
```

The release check verifies that the model and static-site copies are byte-identical and parse as valid JSON.

## Known Non-Reproducible-From-GitHub Items

This GitHub repository excludes:

- raw third-party datasets that cannot be redistributed cleanly;
- large annual hourly electricity files;
- large full scenario allocation matrices;
- high-resolution submission figures;
- Word/PPT/Origin manuscript working products.

These exclusions are deliberate. They keep the repository usable and avoid redistributing raw data that may have provider-specific terms. Exact large intermediate preservation should be handled by a DOI-backed archive if required.
