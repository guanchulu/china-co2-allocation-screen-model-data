# China CO2 Allocation Screen Model and Data

**November 2026 manuscript data.** [Download the versioned Data S1 release](https://github.com/guanchulu/china-co2-allocation-screen-model-data/releases/tag/data-s1-20261128) or [browse the corrected model, inputs and source data](https://github.com/guanchulu/china-co2-allocation-screen-model-data/tree/data-s1-20261128). The 2060 reference allocation in this release is 263.893551 Mt CO₂ per year.

The model and results on the default branch below describe the earlier 86.204 Mt CO₂ per year allocation.

This repository contains the current reduced-order, city-resolved CO2 allocation screening model and model-ready data used for the 2030-2060 China captured-CO2 route-choice analysis.

This is a model and data reproducibility package. It is not the complete manuscript submission package. Manuscript Word files, Supplementary Information Word files, PowerPoint files, reviewer drafts, high-resolution submission figures and rollback figure folders are intentionally excluded.

## Contents

```text
src/                                      Python package for the reduced-order screening model
scripts/                                  Model-building, scenario, audit, map-data and QA scripts
tests/                                    Regression tests for accounting and model balances
data/raw/                                 Lightweight raw/provenance inputs allowed in this release
data/processed/                           Processed derivatives and model support tables
data/real_inputs/                         Baseline model-ready source and destination inputs
data/real_inputs_top300/                  Top-source screening input layer
data/real_inputs_top300_with_dac/         Current top-source plus DAC model-ready input layer
output/china2060_deployment_optimization/ LP allocation, uncertainty and target outputs
output/final_multiscenario_regression/    Interactive-map-facing annual model outputs
output/ai_enhancement_layer_optimistic_proxy_v2/
                                          AI/ML support-layer artifacts and diagnostics
docs/                                     Model-lineage, data-availability and reproducibility notes
docs/release_20260530/                    Upload manifest, checksum and sync-validation records
```

## Current Model Boundary

The model is a national screening framework, not a final investment model, plant-level engineering design, reservoir simulator, legal policy audit or permitting-grade siting map. It evaluates captured CO2 route choices using annualized screening margin, carbon-fate accounting, product-market ceilings, spatial transport, low-carbon electricity, hydrogen, storage and mineralization constraints, DAC fallback, EOR overlays, uncertainty and LP-based allocation.

The key claim boundary is that profitable CO2 throughput and durable climate service are not equivalent. In the current 2060 policy-supported, climate-constrained LP portfolio, the model reports:

- managed CO2: 86.204 MtCO2 yr-1
- durable CO2: 54.617 MtCO2 yr-1
- net avoided emissions: 72.157 MtCO2e yr-1
- profit: 49.716 BUSD yr-1
- selected negative-net-avoided allocation: 0.000 MtCO2 yr-1
- profitable but climate-negative selected flow: 0.000 MtCO2 yr-1

These are the audit values stored in `output/china2060_deployment_optimization/lp_deployment_summary.csv`. Manuscript text may round them for readability.

## New Model Versus Old Model

This repository is for the new 2030-2060 annual dynamic allocation model. It supersedes older static, pre-dynamic and figure-prototype model folders.

The new model includes:

- annual 2030-2060 trajectories rather than decadal-only or static outputs;
- a unified carbon-fate ledger separating managed CO2, durable retained CO2, recycled carbon, end-of-life release and net avoided CO2e;
- separate private-profit and durable-climate-service accounting;
- lower-threshold city screening, micro-source classification and DAC fallback diagnostics;
- LP allocation and durable target build-out diagnostics;
- H2, low-carbon electricity, product-market, storage and deployment constraints;
- C-grade recycled-carbon product-revenue sensitivity;
- AI/ML support-layer artifacts for proxy completion, screening, uncertainty and QA, with explicit claim boundaries;
- interactive-map data synchronized with the public map repository.

Older manuscript drafts, old figure systems, rollback figures, raw third-party archives and pre-dynamic source packages are not part of this repository. See `docs/MODEL_VERSION_AND_LINEAGE.md` and `docs/release_20260530/github_sync_validation_20260601.md`.

## Quick Start

Install the package locally:

```powershell
py -3 -m pip install -e .
```

Run a syntax and regression check:

```powershell
py -3 -m compileall -q src scripts
$env:PYTHONPATH = "src"
py -3 -m pytest -q tests
```

Typical current-model entry points:

```powershell
$env:PYTHONPATH = "src"
py -3 scripts/run_annual_optimistic_proxy_pipeline.py
py -3 scripts/run_china2060_optimistic_profitability.py
py -3 scripts/run_model_credibility_constraint_audit.py
py -3 scripts/run_c_grade_recycled_premium_sensitivity_20260516.py
py -3 scripts/validate_current_model_release.py
```

Some scripts require raw third-party data or large hourly intermediate files that are not stored in this GitHub repository. The lightweight model-ready inputs, source registries and audit outputs needed to verify the headline values are included.

## Interactive Map Linkage

The interactive-map-facing data are in `output/final_multiscenario_regression/` and are mirrored into the separate interactive map repository. The synchronized map summary reports:

- model version: `final_multiscenario_regression_2030_2060`
- years: 2030-2060 inclusive
- selected cities in 2060: 9
- managed CO2 in 2060: 86.204 MtCO2 yr-1
- durable CO2 in 2060: 54.617 MtCO2 yr-1
- profit in 2060: 49.716 BUSD yr-1
- net avoided emissions in 2060: 72.157 MtCO2e yr-1

The map layer is a public visualization layer. It should not be interpreted as the full lower-threshold aperture count used in the manuscript screening discussion.

## Data and Code Availability Statement

Suggested manuscript text:

The model code, model-ready inputs, processed source-data files, interactive-map data and lightweight reproducibility outputs are available at this repository. Large raw third-party datasets and large intermediate hourly/scenario files are not redistributed through GitHub; the repository provides processed derivatives, source registries, access notes and reproduction scripts where redistribution is restricted or impractical. A DOI-backed archival release of the repository should be created before publication and linked in the final version.

## Repository Status

Release staging date: 2026-06-01

Current status: GitHub model/data release candidate synchronized from the 20260530 reproducibility package. Before formal publication, freeze a tagged release, generate a DOI archive and record the exact commit hash in the manuscript.
