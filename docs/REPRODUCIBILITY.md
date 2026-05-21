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

Run tests:

```powershell
py -3 -m pytest -q
```

## Core Scripts

The current release focuses on the annual 2030-2060 allocation workflow and its audit outputs:

```powershell
py -3 scripts/run_annual_optimistic_proxy_pipeline.py
py -3 scripts/run_china2060_optimistic_profitability.py
py -3 scripts/run_model_credibility_constraint_audit.py
py -3 scripts/run_c_grade_recycled_premium_sensitivity_20260516.py
py -3 scripts/validate_manuscript_conclusions.py
```

The plotting and source-data scripts are included to preserve the figure-data interface, but the GitHub repository is primarily a model/data release. High-resolution submission figures and manuscript layout files remain outside this repository.

## Expected Headline Values

The current manuscript-facing 2060 policy-supported values are:

```text
managed CO2:            86.2 MtCO2 yr-1
durable CO2:            54.6 MtCO2 yr-1
net avoided emissions:  72.2 MtCO2e yr-1
profit:                 49.7 BUSD yr-1
```

Use the CSV files in `data/figure_source_data/`, `output/conclusion_validation/`, `output/c_grade_recycled_premium_sensitivity_20260516/` and `output/model_credibility_upgrade/` to trace rounded manuscript values back to generated source data.

## Known Non-Reproducible-From-GitHub Items

This GitHub repository excludes:

- raw third-party datasets;
- large annual hourly electricity files;
- large full scenario allocation matrices;
- high-resolution submission figures;
- Word/PPT/Origin manuscript working products.

These exclusions are deliberate. They keep the repository usable and avoid redistributing raw data that may have provider-specific terms. Exact large intermediate preservation should be handled by a DOI-backed archive if required.
