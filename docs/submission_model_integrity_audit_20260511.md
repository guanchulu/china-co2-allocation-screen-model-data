# Submission Model Integrity Audit

Generated: 2026-05-11 20:51:25

This audit checks for hidden inconsistencies after adding temporal source, market, policy, capture, and destination dynamics.

## Summary

- HIGH: 3
- MEDIUM: 3

## Findings

### [HIGH] Reproducibility: python resolves to the Windows Store launcher, not a usable scientific Python runtime.

- Evidence: C:\Users\lugua\AppData\Local\Microsoft\WindowsApps\python.exe
- Required action: Install or expose a real Python interpreter, then record the environment lockfile before regenerating figures and SI.

### [HIGH] Optimization display: Infeasible LP target rows carry numeric zeros, which can be misread as real zero deployment.

- Evidence: Rows: policy_supported_effort/1000.0 Mt; policy_exit_green_premium/1000.0 Mt; commodity_only_no_support/1000.0 Mt
- Required action: Figure and table builders must render infeasible rows as 'infeasible' or NA, not zero bars/cells.

### [HIGH] Figures: Main Python figure script still reads old Origin/SI workbooks for several panels.

- Evidence: DATA_XLSX/SI_CSV in scripts\make_python_nature_main_figures.py
- Required action: Replace all panel inputs with current model outputs or regenerated figure-input CSVs with provenance metadata.

### [MEDIUM] Markets: Several product-market volume limits are fixed across 2030-2060.

- Evidence: carbonate_product, carbon_monoxide, methanol, formic_acid_equivalent, ethylene, methane
- Required action: Either add time-varying market-capacity trajectories or explicitly state that these are static saturation ceilings.

### [MEDIUM] Markets: Some national/regional product markets are still represented by one destination/hub row.

- Evidence: chemical_market=1; fuel_market=1; mineral_market=1; renewable_h2_chemical_hub=1
- Required action: Split product markets into regional capacity nodes before making strong city-level siting claims.

### [MEDIUM] City dynamics: CEADs city caps use a single national non-DAC decline factor, not city- or sector-specific trajectories.

- Evidence: kind=city_non_dac_cap has only key=default
- Required action: For final submission, derive city-sector future caps from province/city sector trajectories or label this as a national decline scenario.

## Rule

The manuscript, SI, figures, interactive map, Word/PPT/ZIP packages, and public source data are not submission-ready unless this audit has no HIGH findings.
